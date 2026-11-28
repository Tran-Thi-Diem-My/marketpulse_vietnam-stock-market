# Cloud Deployment, Recovery and Known Limitations

Google Drive API is the selected primary private object store. Use the existing personal
400 GB account through OAuth (`GDRIVE_FOLDER_ID`, `GDRIVE_CLIENT_ID`,
`GDRIVE_CLIENT_SECRET`, `GDRIVE_REFRESH_TOKEN`). Empty variable names are in
`.env.example`; real values stay in local `.env` or GitHub Actions Secrets. Never put
tokens into source, manifests, screenshots or command lines. The configured OAuth Drive
scope is broader than one folder; folder confinement in this application is not an
account-level security boundary.

A service account needs a Shared Drive or an appropriate delegated human identity;
merely sharing a personal My Drive folder as Editor does not provide its own storage
quota. See [Google's storage quota guidance](https://developers.google.com/workspace/drive/api/guides/handle-errors#storagequotaexceeded).
No additional paid storage provider was created in Stage F.

GitHub uses `.github/workflows/daily_eod.yml` and locked EOD/storage/WebSocket dependencies.
Its selected regression suite is smaller than the full local Stage F suite. Follow the
[Actions guide](github_actions_daily_eod.md) for setup. Keep workflow execution success,
Provisional publication success and Verified publication success separate. A successful
run can legitimately withhold Verified publication.

Read-only local refresh:

```powershell
.venv\Scripts\python.exe -X utf8 scripts/sync_cloud_to_dashboard.py --help
.venv\Scripts\python.exe -X utf8 scripts/verify_stage_f_real_data.py --cloud-readonly
```

The second command restores into `.tmp/` and verifies actual cloud bytes. It performs
no SSI request or remote data write. Run before deleting local caches. A same-ID cache
is rechecked; corrupt existing files fail closed. Missing bootstrap outputs may be
hydrated from immutable channel bundles. Quarantine evidence may only be recovered
from a producer output with the exact expected SHA. No active pointer is advanced until
its channel contract passes. Channel errors are independent and reported as partial
sync if another channel succeeds. Last successful releases remain available on failure.

Rollback uses immutable channel revisions and ETag compare-and-swap; first inspect the
target revision, hashes and producer contract in an isolated runtime. Production
rollback is an operational change, not a regression test. Stage F tests rollback using
isolated stores and did not roll back production channel heads. Preserve raw,
checkpoint, ledger and quality evidence when investigating a failure.

Known limitations and evidence boundaries:

- Historical remains 17/11/2026 with the legacy BNW disclosure. Provisional through
  27/11 has incomplete coverage; official Market Regime is blocked. No all-market
  realtime claim is made from the 20-stock trial.
- Actual Linux cloud publication is evidenced by the Stage E run. Current Stage F code
  has full Windows regression and read-only real-cloud restore evidence; it has not
  been pushed or rerun on GitHub by this acceptance task.
- The cloud runner lease is 3,600 seconds versus a 45-minute job timeout. There is no
  lease heartbeat or cross-channel atomic transaction. Drive initial-create contention
  has no live multi-publisher stress-test evidence; CAS/lease tests use isolated stores.
- GitHub schedule execution can be delayed and requires the workflow on the default
  branch. [GitHub schedule semantics](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule)
  do not guarantee an exact 07:30 start.
- The Linux runner has no dependency on a laptop drive letter. A physical laptop-off
  trial was not performed in Stage F. A local Dashboard still needs its local server.
- Existing Windows collector and backup schedules are preserved. Publication needs a
  coordinated single-writer rollout; Stage F did not toggle scheduled tasks.
- Retention is not a quota cap. Monitor Drive capacity, refresh-token validity,
  restore duration, failed/cooldown sessions and three publication-success flags.
- `requirements-eod-lock.txt` includes version ranges for dotenv/tzdata. It is not a
  hash-locked environment. The production frontend build has a >500 kB chunk warning.

Test commands, unique counts, before/after defects and real/fixture evidence are in the
[Stage F technical acceptance report](../report/eod_stageF_acceptance_20261127/report.md).
TASK-F04 (end-term presentation and video) is excluded.
