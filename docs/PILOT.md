# Single-record pilot and recovery

## Live boundary

The historical pilot is complete. Use the offline suite to debug. The legacy pilot command is `GHI-CLOUD.cmd` or `run.py pilot`. It asks for `PILOT`, then the shared archive password and a local Xiaomi login. Once authorized, the application can write **one real sleep record** without a further prompt. There is no automated rollback. Avoid running it while the old release is active.

The pilot picks a complete, isolated segment-backed session at least seven days before the last original SG marker. The logic uses a 24-hour maximum duration, a matching wake timestamp and offset evidence for UTC+7. A different pair of ZIPs could select a different record. Never treat the launcher as a harmless login test.

See [the batch workflow](BATCH-PLAN.md) for the separate comparison and confirmed import commands.

## Login lifecycle

The program reads both ZIPs before requesting a QR challenge. Open the scanner inside Xiaomi Account settings on the phone. Wait until ready before pressing the button to create the code. The login worker starts waiting immediately. The displayed timer measures elapsed time. Only Xiaomi determines validity.

Closing the window before approval cancels local handling. Abandoning a challenge drops late callbacks. The optional web flow may leave sensitive URLs in browser history. Do not paste those URLs or JSON responses into chat. The runtime does not call the SDK's session writer. It uses a local in-memory session, disables automatic renewal and drops the pass token after login.

## Reconciliation sequence

1. Match the authenticated account UID against the source export. Use the selected SG health region.
2. Check two original marker types, body momentum and light sensitivity. The original reference supplied 14 distinct rows total. The selector excludes source collisions and requires at least three per type.
3. Read the relevant raw sleep interval with margins. Check exact identity and canonical JSON content. Hold same-day records, overlapping records from other sources, duplicate matches and nearby aggregates.
4. If absent and unreserved, create a durable exclusive lock before calling the one-record upload. Never retry the mutation automatically. The client identifier used in the pilot is randomly generated for this local client.
5. Independently read back the record after bounded waits of 2, 6 and 12 seconds. Stop early if verified or if the result is ambiguous. The owner can then check the corresponding day in Mi Fitness.

## Interpreting results

| Output | Interpretation | Action |
|---|---|---|
| `VERIFIED_RAW UNCONFIRMED` | Read-back matched, while the response did not contain the expected Boolean | Treat the record as present. The owner confirmed this case in the UI. |
| `VERIFIED_RAW ACK` | Read-back matched and the expected response flag was present | Preserve the record. |
| `ALREADY_PRESENT` | Exact match before sending | No new write in this run. |
| `NOT_VERIFIED_*` or interruption after reservation | Remote state unresolved | Keep the receipt. Reconcile with a read-only path. Never blindly retry. |
| `PREVIOUS_ATTEMPT` | The receipt exists and an exact match has not been established | Investigate manually without deleting it. |
| `CONFLICT` or `DAILY_PRESENT` | Overlap or nearby report detected | Hold for review. |
| `SG_MARKERS`, `WRONG_ACCOUNT`, `WRONG_OWNER` | Target identity evidence failed | Check account and export pair. Do not relax validation. |
| `70016` | Login verification failed in the observed browser response | Abandon that challenge and use the account scanner. |
| `70036` | The observed phone prompt requested a short wait | Follow the phone prompt, then request a fresh challenge. |
| `STOP ZIP` | File match, password, archive structure or source issue | Check the two original archives locally. |

## State locations

- Windows pilot receipts remain in `%LOCALAPPDATA%\\MiFitness06`. On other platforms the path is `~/.local/state/MiFitness06`. A receipt contains a reservation marker. Its hashed filename represents the scope. It proves that a send was reserved, not that the server accepted it.
- The developer snapshot writes redacted events under [logs/](../logs/README.md). It cannot reconstruct old console output. A missing log is not a reason to repeat an upload.
- The optional offline planner database lives at `private/plan.sqlite`. It cannot substitute for a live receipt. Do not move it to a shared folder.
