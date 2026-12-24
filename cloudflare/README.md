# CourseGate on Cloudflare Pages + D1

This directory is the Cloudflare deployment of the same app. The Python tree at the repo root
(`app.py`, `logic/`, `data/`, `ui/`, `web/`, `api/index.py`) is the specification: the JavaScript
in `functions/api/[[path]].js` implements the same 27 JSON actions over D1 and returns the same
bodies. `public/` is `web/` copied unchanged, so the front-end is identical.

## How it deploys

Pages builds this project from git. Pushing to `main` deploys the site; nobody needs a token on a laptop.

- Pages project: root directory `cloudflare`, no build command, output directory `public`.
- Functions are picked up from `cloudflare/functions/` automatically.
- D1: one database named `coursegate`, id `3bf78001-4a95-4ace-87b6-7cf26895d05f`, bound as `DB` through
  `wrangler.toml` in this directory (Pages reads it on every build)
  (Settings -> Functions -> D1 database bindings). Set `SESSION_SECRET` as an encrypted
  environment variable so visitor cookies stay valid across deployments; without it each
  isolate falls back to a fixed development secret.
- First-time data load, both guarded by `SEED_KEY` and both refusing to run twice:
  `GET /api/_schema?key=<SEED_KEY>` creates the tables (`functions/schema-data.js`, from `data/schema.sql`),
  then `GET /api/_seed?key=<SEED_KEY>` loads the demo data. `functions/seed-data.js` carries the app's own seed as 1,250 statements;
  `GET /api/_seed?key=<SEED_KEY>` inserts them in batches of 40 (a batch counts as one query, so it stays
  well inside the 1,000-per-invocation limit). It refuses unless `SEED_KEY` matches, and it refuses once
  the students table has rows, so it cannot run twice.

## What it costs

Nothing, on the Workers Free plan. No card is attached to the account.

## Limits this deployment relies on

Read from Cloudflare's own documentation on 2026-12-24:

- D1 limits: https://developers.cloudflare.com/d1/platform/limits/
- D1 pricing and free quotas: https://developers.cloudflare.com/d1/platform/pricing/
- Pages limits: https://developers.cloudflare.com/pages/platform/limits/

D1 on Workers Free:

- 5,000,000 rows read per day, 100,000 rows written per day. Over either limit, queries fail until
  the daily counters reset at 00:00 UTC. That is a hard wall, not a bill.
- 5 GB of storage across the account, 500 MB per database.
- 10 databases per account.
- 1,000 queries per Worker invocation; 100 KB per SQL statement; 100 bound parameters per query;
  50-byte LIKE pattern; 30-second query ceiling; 2 MB per row; 7 days of point-in-time recovery.

Pages on Free:

- 500 builds per month, one at a time, 20 minutes each.
- 20,000 files per site; deployments kept for 30 days or the 100 most recent.

The seed database is about 200 KB, so storage is not the constraint. The daily row limits are: a
single school's traffic is far below them, and one database serving many schools at once is where
they would start to matter.

## Known gap

Identity is a signed per-browser cookie (`cg_v`). It is enough to keep one visitor's records apart
from another's, and it survives a reload because the row lives in D1. It does not survive a second
device: a new browser is a new visitor with its own sandbox. A real student signing in on a phone
and a laptop needs accounts - a login table, a password or magic-link flow, and a session cookie
pointing at a student row instead of a random visitor id. Not built.
