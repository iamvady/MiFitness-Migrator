"""Private, single-writer SQLite state for offline simulations only."""
from contextlib import closing, contextmanager
import os
from pathlib import Path
import sqlite3
from uuid import uuid4

import check_global as c


def local_folder():
    root = Path(os.environ['LOCALAPPDATA']) if os.name == 'nt' else Path.home()/'.local'/'state'
    path = root/'MiFitnessBatch'
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    if path.is_symlink() or not path.is_absolute():
        raise ValueError('Unsafe ledger folder')
    return path


@contextmanager
def exclusive(name=None):
    path = ':memory:'
    if name:
        path = local_folder()/name
        if path.is_symlink():
            raise ValueError('Unsafe ledger')
        if not path.exists():
            os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
    with closing(sqlite3.connect(path, timeout=0)) as db:
        db.execute('PRAGMA locking_mode=EXCLUSIVE')
        db.execute('PRAGMA synchronous=FULL')
        db.execute('BEGIN EXCLUSIVE')
        yield db


@contextmanager
def Ledger(binding, resume):
    with exclusive('offline.sqlite' if resume else None) as db:
        with db:
            db.execute('CREATE TABLE IF NOT EXISTS binding (digest TEXT PRIMARY KEY)')
            old = db.execute('SELECT digest FROM binding').fetchone()
            c.require(old is None or old == (binding,), 'BATCH_SCOPE')
            db.execute('INSERT OR IGNORE INTO binding VALUES (?)', (binding,))
            db.execute('''CREATE TABLE IF NOT EXISTS items (
                id TEXT PRIMARY KEY, content TEXT, state TEXT, reason TEXT,
                attempts INTEGER DEFAULT 0, tx TEXT, known INTEGER DEFAULT 0)''')
            db.execute('CREATE TABLE IF NOT EXISTS fake (id TEXT PRIMARY KEY, content TEXT)')
        yield State(db)


class State:
    def __init__(self, db):
        self.db = db

    def history(self):
        return {k: (a, known) for k, a, known in self.db.execute(
            'SELECT id,attempts,known FROM items WHERE attempts>0 OR known=1')}

    def save(self, records, decisions):
        with self.db:
            self.db.executemany('''INSERT INTO items(id,content,state,reason,known)
                VALUES(?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET
                state=excluded.state, reason=excluded.reason, known=max(known,excluded.known)
                WHERE content=excluded.content''',
                ((r.key, r.content, *decisions[r.key], int(decisions[r.key][1] == 'exact'))
                 for r in records))

    def reserve(self, records):
        tx = uuid4().hex
        with self.db:
            changed = self.db.executemany('''UPDATE items SET state='unresolved',
                attempts=1,tx=?,reason='reserved' WHERE id=? AND content=?
                AND state='eligible' AND attempts=0 AND known=0''',
                ((tx, r.key, r.content) for r in records))
            c.require(changed.rowcount == len(records), 'PREVIOUS_ATTEMPT')

    def add_fake(self, records):
        with self.db:
            self.db.executemany('INSERT INTO fake VALUES(?,?)',
                                ((r.key, r.content) for r in records))

    def restore(self, store, records):
        added = dict(self.db.execute('SELECT id,content FROM fake'))
        present = {(r.key, r.content) for r in store.rows}
        for r in records:
            if r.key in added:
                c.require(added.pop(r.key) == r.content, 'BATCH_SCOPE')
                if (r.key, r.content) not in present:
                    store.rows.append(r)
        c.require(not added, 'BATCH_SCOPE')
