# 7DaysTV on Cloudflare (read-only public site)

The public site only views data. Fetching and admin actions run locally and
publish their results here.

| Part | What it is |
|---|---|
| `dist/` | The React app built with `REACT_APP_READ_ONLY=true` (no admin pages), served as static assets |
| `src/index.ts` | Worker for `/api/*`: returns JSON files from R2, computes nothing |
| R2 bucket `7daystv-data` | `api/...` precomputed responses and a `data/...` mirror of the raw files |

## One-time setup

1. `cd cloudflare && npm install && npx wrangler login`
2. Enable R2 in the Cloudflare dashboard, then `npx wrangler r2 bucket create 7daystv-data`
3. Add `R2_BUCKET_NAME=7daystv-data` to `.env.cloud`. This switches publishing on.
4. First full copy of the data: `python publish_cloudflare.py --full` (with `.env.cloud` loaded and `ENVIRONMENT=cloud`)
5. `./scripts/deploy-cloudflare.sh`

Uploads use the wrangler login by default, so there are no keys to store. To
upload through the R2 S3 API instead (faster, and required for running the app
with `ENVIRONMENT=r2`), create an R2 API token limited to the bucket, add
`R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID` and `R2_SECRET_ACCESS_KEY` to `.env.cloud`,
and `pip install boto3`.

## Day to day

All cloud scripts load `scripts/cloud-env.sh`, which reads `.env.cloud`.

| Task | Command |
|---|---|
| Fetch today / yesterday | `./scripts/fetch-to-cloud.sh [today\|yesterday\|both]` |
| Admin (channels, Oscar exclusions) | `./scripts/run-admin.sh`, then http://localhost:8000/channels or `/oscars?admin=true` |
| Monthly summary | `./scripts/generate-monthly-summary.sh [YEAR] [MONTH]` |
| Monthly archive | `./scripts/archive-month.sh` |
| Republish by hand | `source scripts/cloud-env.sh && python publish_cloudflare.py` |
| Deploy a frontend or Worker change | `./scripts/deploy-cloudflare.sh` |

Each of these publishes to R2 when it changes data, so the public site follows
within about a minute.

## Which storage is the master copy

`CLOUD_PRIMARY` in `.env.cloud` decides where the scripts read and write:

- `gcs` (default): Google Cloud Storage is the master; R2 receives a copy
  after every change. Used while the Google site is still running.
- `r2`: the R2 bucket is the master and Google is no longer written. Needs the
  `R2_*` keys and `boto3` (see setup).

Before switching to `r2`, run `./scripts/sync-gcs-to-r2.sh` once more so R2
has everything, and check with
`python scripts/compare-cloudflare.py <google-url> <cloudflare-url>`.

## Local testing

```
python publish_cloudflare.py --out-dir /some/folder     # write the files locally
npx wrangler r2 object put 7daystv-data/<key> --file /some/folder/<key> --local
npx wrangler dev
```
