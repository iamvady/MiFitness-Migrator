# Local logs

Each invocation of run.py creates an exclusive UTF-8 file here. Look for `YYYYMMDDTHHMMSSZ-mode-random.log`. Each line is one JSON object with a UTC execution timestamp, mode, event and optionally a fixed stage, reason code or counts. A separate run creates a separate file.

A run may end without a terminal event after a crash. Missing lines do not prove that no write happened. Preserve the pilot lock and reconcile by reading the target. These files are diagnostic only. The project does not upload them. The old 0.6.1 copy had no persistent event log, so there is no retroactive log.

Only share a redacted status code when needed. Keep logs private because the timestamps and counts can reveal usage patterns. Never redirect the entire console into a log.
