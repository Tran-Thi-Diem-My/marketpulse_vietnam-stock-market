# Vercel + Supabase deployment

Production: https://marketpulse-blush.vercel.app

Vercel team: `stock-ai4`, project: `marketpulse` (`prj_0llpS5MOjBEowjjEeq60WBHZLL9g`).
Supabase project: `marketpulse` (`sqxgdtynlkqivpntrtaq`), Singapore (`ap-southeast-1`).

## Runtime

Vercel builds `Dashboard/` with Vite and runs `api/market.py` on Python 3.12.
The API reuses the same financial adapters as the local Express dashboard.
CSV data is absent from Git and the deployment source. Supabase stores a compressed,
immutable dashboard dataset in `dashboard_releases` / `dashboard_chunks`;
`dashboard_current` switches only after upload completes. The API checks that pointer
every 60 seconds, verifies SHA-256, and extracts into its temporary filesystem.
First access on a new function instance downloads the dataset and takes longer.

The dataset contains confirmed data, provisional releases, the latest preview
candidate, intraday CSVs, reference/configuration files, and a consistent SQLite news
backup. It excludes credentials and request headers. Hosted release manifests retain
hashes for included inputs and record the source manifest digest. Full original
manifests stay in the original pipeline. Older preview candidates are not packaged.

All three Supabase tables enable RLS. Anonymous and signed-in API clients have
SELECT access only: these tables contain the dashboard's published financial data.
The public API rejects snapshot mutation and collector trigger requests. SSI,
Google Drive, and Supabase write credentials are absent from the frontend and Vercel.

Production is public at https://marketpulse-blush.vercel.app with no Vercel login.
Vercel Authentication uses Standard Protection
(`prod_deployment_urls_and_all_previews`), so preview deployments and generated
deployment URLs still require authorization. Anonymous HTTP checks returned 200
for the production homepage and health API, and a Vercel login redirect for the
generated deployment URL.

## Environment

Vercel has these server-side variables for production and preview:

```text
SUPABASE_URL=https://sqxgdtynlkqivpntrtaq.supabase.co
SUPABASE_PUBLISHABLE_KEY=<publishable key from Supabase>
```

`api/requirements.txt` pins the API dependencies. The existing local start command
and Express server remain available. The hosted API does not launch collectors,
maintain a WebSocket connection, or run the local server's timers.

## Publish updated data

Run after the existing pipeline finishes collecting and validating data:

```powershell
.venv/Scripts/python.exe scripts/build_hosted_dataset.py
.venv/Scripts/python.exe scripts/publish_hosted_dataset.py .tmp/hosted/dataset.zip
```

The second command requires `SUPABASE_URL` and `SUPABASE_SECRET_KEY` in the publisher
environment. Set the secret directly in your local environment or GitHub Actions
Secrets; never put it in a Vite variable, source file, chat, or Vercel frontend.
Use a Supabase secret key, or a legacy service-role key if required for compatibility.
The publisher uploads all chunks before switching the current release pointer.

The first deployed dataset is a snapshot of the local data at deployment time.
The existing Google Drive EOD workflow is independent; automatic publication from
that workflow to Supabase is not configured. Intraday and news likewise update on
the hosted site only when a new dataset is published. The API retains original
observation times and confirmation status rather than representing old data as live.

## Redeploy source

Use the repository root as Vercel's Root Directory. `vercel.json` supplies the install,
build, output, function, and routing settings. `api/requirements.txt` is used by the
Python function builder. Source was deployed from the working tree through the
Vercel connection; this does not commit or push local changes to GitHub.

To reproduce the upload allowlist, run `scripts/prepare_vercel_source.py`. It emits
source file contents for the deployment API and excludes local market data and secrets.

## Verification

```powershell
npm.cmd --prefix Dashboard run lint
npm.cmd --prefix Dashboard test
npm.cmd --prefix Dashboard run build
.venv/Scripts/python.exe -m unittest tests.test_hosted_api -v
```

Check `/api/market/health`, `/api/market/overview?board=HOSE`,
`/api/market/provisional`, `/api/market/technical/history?symbol=FPT`,
`/api/market/news`, and `/api/market/intraday?date=2026-12-01` on the deployment.
Check Supabase's Security Advisor after schema changes.
