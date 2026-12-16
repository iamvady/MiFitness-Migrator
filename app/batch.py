"""Offline reconciliation of classified c3 candidates. No cloud transport."""
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field, replace
from itertools import chain, groupby
from typing import Protocol

import check_global as c
import migrate as m
import batch_ledger
from batch_ledger import Ledger, exclusive

METRICS = ('heart_rate', 'sleep', 'steps')
STATES = ('eligible', 'policy_held', 'conflict', 'already_present', 'verified', 'unresolved')
FIRST, END = 946684800, 4102444800
POLICY = 1


@dataclass(frozen=True)
class Scope:
    metrics: tuple = METRICS
    start: int = FIRST
    end: int = END
    offsets: tuple = ()  # confirmed (start inclusive, end exclusive, quarter hours)
    size: int = 500
    vietnam: bool = False

    def __post_init__(self):
        if not self.metrics or not set(self.metrics) <= set(METRICS):
            raise ValueError('Invalid group')
        if not FIRST <= self.start < self.end <= END or not 1 <= self.size <= 1000:
            raise ValueError('Invalid selection')
        last = FIRST
        for a, b, q in self.offsets:
            if not last <= a < b <= END or type(q) is not int or not -48 <= q <= 56:
                raise ValueError('Invalid offset ranges')
            last = b


@dataclass(frozen=True, slots=True)
class Record:
    uid: str
    sid: str
    kind: str
    metric: str
    tag: str
    ts: int
    raw: str = field(repr=False)
    key: str = field(init=False, repr=False)
    content: str = field(init=False, repr=False)

    def __post_init__(self):
        obj = c.valid_object(self.raw)
        identity = [self.kind, self.uid, self.sid, self.metric, self.tag, self.ts]
        object.__setattr__(self, 'key', m.digest(m.canonical(identity)))
        object.__setattr__(self, 'content', m.digest(m.canonical(obj)))


@dataclass(frozen=True)
class Page:
    uid: str
    sid: str
    region: str
    offset: int
    total: int
    rows: tuple
    next_offset: int | None


class Reader(Protocol):
    def page(self, offset: int) -> Page: ...


class FakeStore:
    """Full simulated destination, including other SIDs and daily sleep evidence."""

    def __init__(self, uid, sid, rows=(), page_size=1000):
        self.uid, self.sid = uid, sid
        self.rows = list(rows)
        self.page_size = page_size

    def page(self, offset):
        rows = tuple(self.rows[offset:offset + self.page_size])
        end = offset + len(rows)
        return Page(self.uid, self.sid, 'sgp2', offset, len(self.rows), rows,
                    end if end < len(self.rows) else None)

    def add(self, records, ledger):
        # Commit the simulated destination independently of the reservation and read-back.
        ledger.add_fake(records)
        self.rows.extend(records)


def read_all(reader, uid, sid):
    offset = 0
    total = None
    for _ in range(10000):
        page = reader.page(offset)
        c.require((page.uid, page.sid, page.region) == (uid, sid, 'sgp2'), 'WRONG_OWNER')
        c.require(type(page.total) is int and (total is None or total == page.total)
                  and type(page.offset) is int and page.offset == offset
                  and type(page.rows) is tuple and len(page.rows) <= 1000, 'PARTIAL_READ')
        total = page.total
        for row in page.rows:
            c.require(isinstance(row, Record) and row.uid == uid and type(row.sid) is str
                      and row.sid and type(row.ts) is int, 'READ_SHAPE')
            c.stamp(row.ts)
            yield row
        offset += len(page.rows)
        if page.next_offset is None:
            c.require(offset == total, 'PARTIAL_READ')
            return
        c.require(page.rows and offset < total and type(page.next_offset) is int
                  and page.next_offset == offset, 'PAGING_STALLED')
    raise c.Stop('READ_LIMIT')


def confirm_vietnam(paths):
    """Record the owner's UTC+7 decision for exactly these two snapshots."""
    fingerprint = m.canonical([m.VERSION, *(m.filehash(p) for p in paths)])
    with exclusive('offsets.sqlite') as db, db:
        db.execute('CREATE TABLE IF NOT EXISTS vietnam(pair TEXT PRIMARY KEY)')
        db.execute('INSERT OR IGNORE INTO vietnam VALUES(?)', (m.digest(fingerprint),))


def pair_scope(scope, fingerprint):
    if scope.offsets or not (batch_ledger.local_folder()/'offsets.sqlite').is_file():
        return scope
    with exclusive('offsets.sqlite') as db:
        if db.execute('SELECT 1 FROM vietnam WHERE pair=?',(m.digest(fingerprint),)).fetchone():
            return replace(scope,vietnam=True)
    return scope


def draft(row, scope):
    """Keep the source JSON and epoch intact. Offset metadata travels outside Value."""
    obj = c.valid_object(row.raw)
    item = m.profile.draft(row.kind,row.sid,row.metric,row.tag,row.ts,row.raw)
    if row.kind == 'fitness':
        if 'timezone' in obj:
            q = obj['timezone']
            c.require(type(q) is int and -48 <= q <= 56,'INVALID_ROWS')
            item['zone_offset'] = q * 900
        elif scope.vietnam:
            item['zone_offset'] = 25200
        else:
            reason, _, offset = validate(row,scope)
            if not reason:
                item['zone_offset'] = offset
    return item


def interval(row, obj):
    c.require(type(obj.get('bedtime')) is int and type(obj.get('wake_up_time')) is int,
              'bad_time')
    start, end = c.sleep_interval(row.ts, obj)
    c.require(end - start <= c.DAY, 'bad_time')
    return start


def validate(row, scope):
    """Return a hold reason or a validated interval start and UTC offset in seconds."""
    if row.kind != 'fitness' or row.metric not in METRICS or row.tag:
        return 'unsupported', None, None
    obj = c.valid_object(row.raw)
    start = row.ts
    if row.metric == 'sleep':
        try:
            start = interval(row, obj)
        except c.Stop:
            return 'interval', None, None
        items = obj.get('items')
        if (obj.get('is_uncomplete', False) is not False or not isinstance(items, list)
                or not items or not all(isinstance(x, dict) and x for x in items)):
            return 'segments', None, None
    else:
        value = obj.get('bpm' if row.metric == 'heart_rate' else 'steps')
        if (type(value) is not int or value < (1 if row.metric == 'heart_rate' else 0)
                or type(obj.get('time')) is not int or obj['time'] != row.ts):
            return 'metric', None, None
    if 'timezone' in obj:
        q = obj['timezone']
        if type(q) is not int or not -48 <= q <= 56:
            return 'invalid_offset', None, None
        for a, b, confirmed in scope.offsets:
            if a <= row.ts and start < b and q != confirmed:
                return 'offset_conflict', None, None
    else:
        q = next((q for a, b, q in scope.offsets if a <= start and row.ts < b),
                 28 if scope.vietnam else None)
        if q is None:
            return 'missing_offset', None, None
    return None, start, q * 900


class Index:
    """Index by metric/time across devices. Sleep comparisons also cover the full interval."""

    def __init__(self, records, *, source=False):
        self.points = defaultdict(list)
        self.sleeps = []
        self.daily = []
        self.uncertain_sleep = False
        for row in records:
            if row.kind == 'aggregate' and row.metric == 'sleep' and row.tag:
                self.daily.append(row.ts)
                continue
            c.require(row.kind == 'fitness' and row.metric in METRICS and not row.tag, 'READ_SHAPE')
            if row.metric == 'sleep':
                try:
                    start = interval(row, c.valid_object(row.raw))
                except c.Stop:
                    if not source:
                        raise
                    self.uncertain_sleep = True
                else:
                    self.sleeps.append((start, row))
            else:
                if not source:
                    reason, _, _ = validate(row, Scope())
                    c.require(reason in (None, 'missing_offset'), 'READ_SHAPE')
                self.points[row.metric, row.ts].append(row)

    def matches(self, row, start, offset):
        if row.metric != 'sleep':
            return self.points.get((row.metric, row.ts), ())
        wake_day = (row.ts + offset) // c.DAY
        return [other for a, other in self.sleeps
                if (a < row.ts and other.ts > start) or (other.ts + offset) // c.DAY == wake_day]

    def nearby_daily(self, start, end, offset):
        first = ((start + offset) // c.DAY - 1) * c.DAY - offset
        last = ((end + offset) // c.DAY + 2) * c.DAY - offset
        return any(first <= t < last for t in self.daily)


def decide(row, source, target, scope, previous):
    if row.kind != 'fitness' or row.metric not in METRICS:
        return 'policy_held', 'unsupported'
    if row.metric not in scope.metrics or not scope.start <= row.ts < scope.end:
        return 'policy_held', 'scope'
    reason, start, offset = validate(row, scope)
    if reason:
        return 'policy_held', reason
    if target is None:
        return 'unresolved', 'read_failed'
    if row.metric == 'sleep' and source.uncertain_sleep:
        return 'policy_held', 'uncertain_sleep'
    matches = target.matches(row, start, offset)
    attempted, known = previous
    if len(source.matches(row, start, offset)) != 1:
        return 'conflict', 'source_overlap'
    if len(matches) == 1 and (matches[0].key, matches[0].content) == (row.key, row.content):
        return ('verified' if attempted else 'already_present'), 'exact'
    if attempted or known:
        return 'unresolved', 'changed' if matches else 'absent'
    if matches:
        return 'conflict', 'target_overlap'
    if row.metric == 'sleep' and target.nearby_daily(start, row.ts, offset):
        return 'conflict', 'daily'
    return 'eligible', 'absent'


def reconcile(records, source, reader, uid, sid, scope, ledger):
    try:
        target = Index(read_all(reader, uid, sid))
    except Exception:
        # Partial or untrusted pages cannot establish absence. Discard all page data.
        target = None
    previous = ledger.history()
    decisions = {}
    for row in records:
        decisions[row.key] = decide(row, source, target, scope, previous.get(row.key, (0, 0)))
    ledger.save(records, decisions)
    return decisions, target is not None


def batches(records, decisions, size):
    eligible = (r for r in records if decisions[r.key][0] == 'eligible')
    for _, group in groupby(eligible, key=lambda r: r.metric):
        batch = []
        for record in group:
            batch.append(record)
            if len(batch) == size:
                yield batch
                batch = []
        if batch:
            yield batch


def run(paths, password, *, scope=Scope(), resume=False, simulate=False, reader=None):
    """Always rebuild classified inputs in memory. Persist only opaque simulation state."""
    with m.classified_pair(*paths, password) as (db, _, uid, sid, fingerprint):
        c.require(not db.execute('SELECT 1 FROM checkpoints WHERE invalid>0').fetchone(),
                  'INVALID_ROWS')
        def records(query):
            for fields in db.execute('SELECT sid,kind,metric,tag,ts,value ' + query):
                yield Record(uid, *fields)

        scope = pair_scope(scope, fingerprint)
        candidates = list(records("""FROM classified WHERE status='candidate'
                                     ORDER BY metric,ts,identity"""))
        source = Index(chain((r for r in candidates if r.kind == 'fitness' and r.metric in METRICS),
                             records("""FROM classified WHERE status<>'candidate' AND kind='fitness'
                                        AND metric IN ('heart_rate','sleep','steps')""")), source=True)
        if reader is None:
            reader = FakeStore(uid, sid, records("""FROM records WHERE region='sgp2' AND
                ((kind='fitness' AND metric IN ('heart_rate','sleep','steps'))
                  OR (kind='aggregate' AND metric='sleep'))"""))
        if simulate and not isinstance(reader, FakeStore):
            raise ValueError('Simulation requires a fake destination')
        assigned = 0
        if scope.vietnam:
            for row in candidates:
                if row.kind == 'fitness' and 'timezone' not in c.valid_object(row.raw):
                    c.require(draft(row,scope).get('zone_offset') == 25200,'INVALID_ROWS')
                    assigned += 1
    binding = m.digest(m.canonical([fingerprint, POLICY, asdict(scope)]))
    with Ledger(binding, resume) as ledger:
        if isinstance(reader, FakeStore):
            ledger.restore(reader, candidates)
        decisions, complete = reconcile(candidates, source, reader, uid, sid, scope, ledger)
        reserved = 0
        if simulate and complete and all(s != 'unresolved' for s, _ in decisions.values()):
            for group in batches(candidates, decisions, scope.size):
                ledger.reserve(group)
                reserved += len(group)
                failed = False
                try:
                    reader.add(group, ledger)
                except Exception:
                    failed = True
                checked, complete = reconcile(group, source, reader, uid, sid, scope, ledger)
                decisions.update(checked)
                if failed or not complete or any(s != 'verified' for s, _ in checked.values()):
                    break
        counts = Counter(state for state, _ in decisions.values())
        return {**{state: counts[state] for state in STATES}, 'candidates': len(candidates),
                'missing_offsets': sum(r == 'missing_offset' for _, r in decisions.values()),
                'assigned_offsets': assigned, 'reserved': reserved, 'incomplete': int(not complete)}
