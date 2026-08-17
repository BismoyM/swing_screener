# GitHub Actions for Swing Screener

Two workflows live here:

| File | Trigger | Purpose | Safe? |
|------|---------|---------|-------|
| `ci.yml` | push / PR / manual | Byte-compile syntax check + best-effort tests | ✅ no secrets |
| `scheduled-tasks.yml` | weekly schedule + manual | Teaching example: scheduled run, secrets pattern, artifact | ✅ demo job only |

## cron → Actions: the 3 gotchas

1. **Timezone.** Actions cron is **UTC only**. Your crontab is **IST (UTC+5:30)** —
   subtract 5h30m from every time. India has no DST, so the offset never changes.
2. **Precision.** Scheduled runs are **best-effort**: GitHub may delay them
   5–15+ minutes or skip them under load. Minimum useful interval ≈ 5 min.
3. **Ephemeral runners.** Each run starts on a **fresh, empty VM** that is
   destroyed afterwards. Your local SQLite DBs (journal / paper / phase9) do
   **not** exist there. Stateful cloud jobs need a cloud DB (Postgres / Turso /
   Supabase) or must commit their output back to the repo.

## Which of your crons should move?

| Cron (IST) | Keep on Mac/VM | Move to Actions | Why |
|-----------|:--:|:--:|-----|
| `* 9-15` paper_monitor | ✅ | | every-minute, latency-sensitive |
| `*/5 · */10 · */15` intraday_* | ✅ | | high-frequency, needs precision |
| `paper_scan` · `paper_eod` · `entry` | ✅ | | live intraday state |
| `morning` email (09:00) | | ⚠️ maybe | daily, but needs secrets + email + DB |
| `universe` (Sat 07:00) | | ✅ | weekly, mostly stateless |
| `weekly` (Sat 09:00) | | ✅ | weekly report |
| `health` (Sun 09:30) | | ✅ | weekly check |

Rule of thumb: **latency-sensitive or stateful → keep local; daily/weekly batch → Actions.**

## IST → UTC quick table

| Job | IST | UTC cron |
|-----|-----|----------|
| universe | Sat 07:00 | `30 1 * * 6` |
| weekly | Sat 09:00 | `30 3 * * 6` |
| health | Sun 09:30 | `0 4 * * 0` |
| morning | Mon–Fri 09:00 | `30 3 * * 1-5` |

## Adding secrets (before enabling any trading job)

Repo → **Settings → Secrets and variables → Actions → New repository secret**.
Add e.g. `ANGEL_API_KEY`, `ANGEL_CLIENT_ID`, `ANGEL_MPIN`, `ANGEL_TOTP_SECRET`,
`SMTP_USER`, `SMTP_PASS`. Never commit `credentials.py` (already gitignored).

## Try it now (to learn)

1. Push, then open the **Actions** tab → `CI` runs automatically.
2. `Scheduled Tasks` → **Run workflow** → pick `health-summary` → open the run →
   download the **scheduled-output** artifact.
3. When ready for a real scheduled job: add secrets, uncomment the install step
   and the task template in `scheduled-tasks.yml`, and uncomment the schedule you want.
