# Installation Guide

## Requirements

- Python 3.9+
- macOS or Linux (developed on macOS)
- Internet connection for market data (yfinance, screener.in)
- Mailjet account for email delivery (free tier, no verified domain required)
- Telegram bot token for push notifications

## Dependencies

Install all Python dependencies:

```bash
pip3 install yfinance pandas numpy requests beautifulsoup4
```

Full dependency list:

| Package | Used by | Purpose |
|---|---|---|
| `yfinance` | fetch.py, regime.py, weekly_review.py, decision_engine.py | NSE price data and fundamentals via Yahoo Finance |
| `pandas` | technical.py, screener.py, most modules | DataFrame operations |
| `numpy` | technical.py | Numerical calculations |
| `requests` | screener_in.py, ipo.py | HTTP scraping |
| `beautifulsoup4` | screener_in.py, ipo.py | HTML parsing (screener.in, ipowatch.in) |

No other external dependencies. All other imports are Python standard library.

## Setup

### 1. Clone or download

```bash
cd ~/Documents/Personal
git clone <your-repo-url> swing_screener
cd swing_screener
```

Or if you have the files already, just ensure they are in a single directory.

### 2. Configure your credentials

Copy `credentials.py.example` to `credentials.py` and fill in your values:

```bash
cp credentials.py.example credentials.py
```

```python
BOT_TOKEN  = "your-telegram-bot-token"
CHAT_ID    = "your-telegram-chat-id"

# Mailjet SMTP — get from mailjet.com → Account Settings → SMTP & SEND API
SMTP_USER  = "your-mailjet-api-key"
SMTP_PASS  = "your-mailjet-secret-key"
EMAIL_FROM = "your-verified-sender@example.com"   # must be validated in Mailjet
EMAIL_TO   = "your-receiving-email@example.com"
```

`credentials.py` is gitignored and never committed.

**To get a Telegram bot token:**
1. Message `@BotFather` on Telegram
2. Send `/newbot`, follow the prompts
3. Copy the token it gives you

**To get your Telegram Chat ID:**
1. Message `@userinfobot` on Telegram
2. It replies with your numeric chat ID

**To get Mailjet credentials:**
1. Sign up at mailjet.com (free tier — 200 emails/day)
2. Go to Account Settings → API Key Management
3. Copy your API Key (SMTP_USER) and Secret Key (SMTP_PASS)
4. Validate your sender email under Sender Policy → Add a Sender

### 3. Configure capital and risk

Open `config.py` and verify these values match your situation:

```python
CAPITAL            = 300_000   # Your total swing trading capital in ₹
RISK_PER_TRADE_PCT = 1.0       # % of capital risked per trade (1% = ₹3,000)
MAX_POSITIONS      = 5         # Max concurrent open positions
```

### 4. Verify setup

```bash
# Should run without errors and show the morning brief
python3 morning_brief.py

# Should show journal stats (0 trades is fine on first run)
python3 journal_cli.py stats

# Should show the screener scoring a few stocks
python3 main.py --sector defence --fast
```

### 5. Set up automated reports (optional)

Install all 5 scheduled reports with a single command:

```bash
python3 install_schedule.py
```

This installs 5 cron jobs tagged `# swing-screener-auto`:

| Time | Report |
|---|---|
| 8:30 AM Mon–Fri | Morning Brief |
| 9:00 AM Mon–Fri | NSE Screener (full email) |
| 9:50 AM Mon–Fri | Entry Confirmation |
| 3:40 PM Mon–Fri | EOD Review |
| 9:00 AM Saturday | Weekly Review |

Output is logged to `~/swing_screener_cron.log`.

**Manage the schedule:**

```bash
python3 install_schedule.py --status   # show installed jobs
python3 install_schedule.py --remove   # uninstall all jobs
```

**Trigger any report manually:**

```bash
python3 automate.py screener
python3 automate.py morning
python3 automate.py entry
python3 automate.py eod
python3 automate.py weekly
```

## Database

The journal database is created automatically on first use at:

```
~/swing_screener_journal.db
```

You do not need to create it manually. Schema migrations run automatically — never delete the database to "reset" it; use `journal_cli.py delete` to remove individual trades.

## Troubleshooting

**`ModuleNotFoundError: No module named 'yfinance'`**
```bash
pip3 install yfinance
```

**`urllib3 NotOpenSSLWarning`** (macOS with LibreSSL)
This is a warning, not an error. It does not affect functionality. Safe to ignore.

**`No data found for SYMBOL.NS`**
The ticker may be delisted, suspended, or spelled incorrectly. NSE tickers use the format `SYMBOL` (no `.NS` in config — the `.NS` suffix is added automatically by `fetch.py`).

**`yfinance calendar returns empty`**
Expected for small-cap and recently listed stocks. `pretrade_check.py` will show "verify manually" instead of a false PASS.

**Telegram message not delivered**
Check `BOT_TOKEN` and `CHAT_ID` in `credentials.py`. Send `/start` to your bot on Telegram first — bots cannot message users who haven't started a conversation.
