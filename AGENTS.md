# Codex instructions for Mi Fitness Migrator

## Current state

The user works on Windows in VS Code. Communicate with the owner in Vietnamese unless asked otherwise. Write project documentation in English Markdown. Keep user-facing Windows prompts in Vietnamese.

Read README.md, docs/HANDOFF.md and docs/BATCH-PLAN.md. The owner confirmed the single historical sleep record in the Global app after the 0.6.1 run. The live pilot has already succeeded. Do not repeat it as a smoke test. The next engineering task is an offline, resumable batch planner with simulated remote reads.

## Work boundaries

- Default to `py -3 -I -S -B -X utf8 run.py test` on Windows or `python3 -I -S -B -X utf8 run.py test` elsewhere. The offline runner uses synthetic data. Do not run the live launcher to verify a change.
- Keep personal exports, health content, QR images, signed URLs, login responses, raw HTTP traces and passwords out of Codex context, Git, logs, uploads and issue reports. Never ask for tokens or cookies. Let the owner handle sign-in locally.
- Do not open private/ or logs/ for routine development. Work on synthetic fixtures in a temporary directory. A user-authorized local offline run may process their exports without printing measurements, identifiers or raw records.
- Separate offline planning, live comparison and cloud writes. Prior authorization concerned a single pilot. Ask for the owner's explicit scope before new live writes. A plan, run log, checkpoint or successful QR login does not grant broader scope.
- Never delete target records, auto-retry a mutation, remove a receipt, or change a source ID to force reconciliation. Preserve the exact read-back check, account and region checks, pagination guards, TLS and redirect restrictions.
- Treat `app/vendor` as third-party code. Preserve license notices and record any changes. Do not upload local project contents to a remote repository without a request from the owner.

## Change checklist

1. Explain which path changed and whether it can send data. Keep offline entry points free of cloud side effects.
2. Add regression tests for success, wrong account, partial reads, interrupted writes, restart, and logging privacy as relevant. Run the complete offline suite.
3. Use an allowlist for log events. Avoid copying stdout because the fallback QR renderer can display a login code there.
4. Keep logs within the project under logs/. Keep the existing pilot receipt in its original per-user directory. Logs and durable replay protection have separate roles.
5. Update the relevant English Markdown file and the expected test count. Separate observed results, static evidence, simulated results and future proposals.
6. For distribution, inspect the actual ZIP contents, extract to a clean directory, and run the offline suite from that copy.
