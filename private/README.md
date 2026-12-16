# Local input directory

Leave this folder empty for development. To run the planner yourself, put one original file matching each pattern here.

- `*_c3_data_copy.zip`
- `*_sgp2_data_copy.zip`

The launcher also recognizes a pair beside run.py for compatibility. Use one location only. A duplicate filename match will stop the run. Keep the encrypted originals intact. Both files must currently share a ZIP password.

The optional `plan --resume` command creates `plan.sqlite` here. That file contains health values in plaintext. Keep it and its sidecars on a private, encrypted drive. Never commit, paste or distribute them. The cloud pilot receipt lives separately.
