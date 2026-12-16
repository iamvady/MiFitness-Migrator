"""Local audit trail. No free-form input, no HTTP bodies and no stdout capture."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
from secrets import token_hex

EVENTS = frozenset("""
GPS_RECONNECT GPS_SOURCE GPS_TARGET GPS_MISSING
GPS_READY GPS_PROMPT GPS_TICKET GPS_SENT GPS_UNCERTAIN GPS_VERIFIED
GPS_SG GPS_PLAN CN_READY GPS_AVAILABLE GPS_DONE GPS_STOP SLEEP_REVIEW MANUAL_PROMPT
START SPORT_READY SPORT_SAMPLE SPORT_DONE SLEEP_PROMPT SLEEP_DONE HELD REQUEST_STOP RECONCILED SAMPLE_PROMPT BULK_PROMPT SG_READY BATCH_READY ZIP_READY PLAN_READY TEST_PASS TEST_FAIL PILOT_PROMPT AUTH_START AUTH_OK
MARKERS_OK ALREADY_PRESENT RESERVED POST_ACK POST_UNCONFIRMED POST_OTHER
VERIFIED_RAW NOT_VERIFIED CANCELLED STOP FINISH
""".split())
from remainder import FAMILIES, FIELDS, SPORT_FIELDS, SLEEP_FIELDS
EVENTS = EVENTS | {'SHAPE_'+name.upper() for name in ('sport','sleep',*FAMILIES)}
MODES = {'route','routes','recover','finish','remainder','test', 'plan', 'batch', 'compare', 'import', 'metrics', 'pilot'}
COUNTS = {'references','available','exported','blocked','invalid_gps','download_failed','daily','empty','fitness', 'sport', 'simulated_batches', 'tests', 'failed', 'candidates',
          'eligible', 'verified', 'already_present', 'policy_held', 'conflict',
          'unresolved', 'missing_offsets', 'assigned_offsets', 'reserved', 'incomplete', 'source_line'}
COUNTS.update((*SPORT_FIELDS,*SLEEP_FIELDS,'matching_time','matching_start','matching_end'))
COUNTS.update(prefix+name for name in FIELDS for prefix in ('field_','numeric_'))
STAGES = {'ZIP','QR','SG','LOCAL'}
REASONS = frozenset("""
GPS_METHOD GPS_HOST GPS_OBJECT GPS_ABSENCE GPS_BYTES ApiError AuthError
READ_ROUTE BODY_SIZE RATE_LIMIT HTTP_REJECTED API_REJECTED SCOPE PILOT_MISSING BATCH_INPUT BATCH_SCOPE WRONG_ACCOUNT WRONG_OWNER API_70016 API_70036 XIAOMI_EXTRA_CONFIRMATION
QR_CANCELLED TK_DISPLAY LOGIN_DOMAIN CANCELLED INTERRUPTED SG_MARKERS
PREVIOUS_ATTEMPT CONFLICT DAILY_PRESENT REGION AUTH READ_SHAPE READ_LIMIT
READ_RESPONSE PAGING_STALLED PARTIAL_READ TOMBSTONE ZIP_CONFLICT select_zip_paths
LOCAL_CONSOLE INPUT_FOLDER RuntimeError BadZipFile TimeoutError ConnectionError
ReadTimeout SSLError PermissionError ValueError INVALID_ROWS OTHER ZIP
TypeError OverflowError KeyError MemoryError OperationalError DatabaseError
UnicodeDecodeError JSONDecodeError NotImplementedError AttributeError IndexError
OSError Error error FileNotFoundError RuntimeError IntegrityError ProgrammingError
unexpected_header malformed_csv duplicate_json_key bad_json bad_time timestamp_units
different_account ambiguous_registry band_not_unique invalid_marker uncertain_sleep_interval
no_isolated_sleep markers_not_distinct duplicate_marker ambiguous_markers no_sg_markers
""".split())

class RunLog:
    def __init__(self, folder, mode):
        if mode not in MODES:
            raise ValueError('Invalid mode')
        self.mode=mode
        self.failed=False
        folder=Path(folder)
        folder.mkdir(exist_ok=True,parents=True)
        self.path=folder/(datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+mode+'-'+token_hex(4)+'.log')
        fd=os.open(self.path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        self.stream=os.fdopen(fd,'w',encoding='utf-8')
        self.record('START')

    def record(self,event,*,stage=None,reason=None,**counts):
        if event not in EVENTS or (stage is not None and stage not in STAGES):
            raise ValueError('Unknown event')
        if not counts.keys() <= COUNTS or any(type(n) is not int or n<0 for n in counts.values()):
            raise ValueError('Invalid counters')
        row={'utc':datetime.now(timezone.utc).isoformat(timespec='seconds'),
             'mode':self.mode,'event':event,**counts}
        if stage:row['stage']=stage
        if reason:row['reason']=reason if reason in REASONS else 'OTHER'
        try:
            self.stream.write(json.dumps(row,separators=(',',':'))+'\n')
            self.stream.flush()
        except OSError:
            if not self.failed:print('Could not write to the log. Keep the lock file.')
            self.failed=True

    def close(self):
        try:self.stream.close()
        except OSError:pass
