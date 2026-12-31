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
4. Create an R2 API token limited to the bucket and add `R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID` and `R2_SECRET_ACCESS_KEY` to `.env.cloud`; `pip install boto3`
5. `./scripts/deploy-cloudflare.sh`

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

## Daily schedule

`./scripts/install-scheduler.sh` installs the job `7daystv-fetch` in the local
scheduler on this Mac (the `schedule` command from `~/d/develop/sched`, which
runs jobs through launchd; `schedule ui` opens its web page). The job runs
`scripts/scheduled-fetch.sh` every day at 07:00 (on wake when the Mac is asleep
then; a day the Mac is switched off at 07:00 is skipped). The run fetches today (and
yesterday when its file is missing) and retries twice on failure.

After a good run it sends the daily Oscar email (`scripts/oscar_mail.py`):
today's Oscar films, where each can be streamed, and which of them are in the
OscarEight list and already watched. Watched status comes from the OscarEight
helper of the `oscareight` skill (`~/.claude/skills/oscareight`, linked once
with its `login` command; another path goes in `OSCAREIGHT_CLI`). Without it
the email is one list with no watched status. The fetch report email is sent
only when the fetch failed or the Oscar email could not be sent.

| Task | Command |
|---|---|
| Run it now | `./scripts/scheduled-fetch.sh --force` (without `--force` a day that already succeeded is skipped) |
| See status, last and next run | `schedule` |
| Preview the Oscar email | `source scripts/cloud-env.sh && python scripts/oscar_mail.py --out /tmp/oscar.html` (sends nothing; `--date YYYY-MM-DD` for another day) |
| Read the log | `~/Library/Logs/7daystv/fetch-YYYY-MM-DD.log` |
| Remove | `./scripts/uninstall-scheduler.sh` |

Email needs `SMTP_USER` and `SMTP_APP_PASSWORD` (a Google app password) in
`.env.mail` in the repo root; `MAIL_TO` is optional and defaults to
`SMTP_USER`. The email is sent after the fetch has finished and saved, and a
missing file, wrong password or network error only skips the email.

## Storage

The R2 bucket is the only copy of the cloud data. `scripts/cloud-env.sh` sets
`ENVIRONMENT=r2`, so the scripts read and write it directly through the
`R2_*` keys in `.env.cloud` (needs `boto3`).

## Local testing

```
python publish_cloudflare.py --out-dir /some/folder     # write the files locally
npx wrangler r2 object put 7daystv-data/<key> --file /some/folder/<key> --local
npx wrangler dev
```
