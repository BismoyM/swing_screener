#!/usr/bin/env python3
"""
intraday_alert.py — Adaptive volume spike + price surge scanner (NSE + BSE, ~3-5K stocks)

Priority tiers
  🔴 CRITICAL  vol ≥ 5×  AND  price ≥ 8%   → email immediately
  🟠 HIGH      vol ≥ 3×  AND  price ≥ 5%   → email immediately
  🟡 MEDIUM    vol ≥ 2×  AND  price ≥ 3%   → log to file only (no email)

Adaptive scan windows (avoids burning CPU on midday lulls)
  09:20–10:30  Full universe   (~3,800 stocks) — opening hour, highest opportunity
  10:30–14:30  Active watchlist only (stocks that already showed elevated vol today)
  14:30–15:20  Full universe   — late-day breakouts and momentum surges

60-minute per-symbol cooldown on emails (Medium events are always logged regardless).

Usage:
  python3 intraday_alert.py                    # run (market hours check)
  python3 intraday_alert.py --scan             # force scan now
  python3 intraday_alert.py --build-universe   # rebuild NSE+BSE universe
  python3 intraday_alert.py --stats            # show state
"""

import os
import sys
import csv
import json
import datetime
import time
import smtplib
import argparse
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

# Windows consoles/log redirects often default to cp1252, which can't encode the
# emoji/arrow characters this script prints (tier markers, "\u2192", etc.) and would
# otherwise crash the whole scan with UnicodeEncodeError. Force UTF-8 stdout/stderr
# so output is always safe regardless of what invokes this script (console, Task
# Scheduler, redirected log file).
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

import yfinance as yf
import requests

# ── Priority tiers ─────────────────────────────────────────────────────────────
TIERS = {
    "CRITICAL": {"vol": 5.0, "price": 8.0,  "emoji": "\U0001f534", "email": True},
    "HIGH":     {"vol": 3.0, "price": 5.0,  "emoji": "\U0001f7e0", "email": True},
    "MEDIUM":   {"vol": 2.0, "price": 3.0,  "emoji": "\U0001f7e1", "email": False},
}

# ── Constants ──────────────────────────────────────────────────────────────────
MIN_VOL_BASELINE  = 10_000   # Ignore stocks with 4-day avg vol < this (noise gate)
BATCH_SIZE        = 200
COOLDOWN_MINS     = 60
NSE_MIN_MONTHS    = 6
UNIVERSE_TTL_DAYS = 7

# Adaptive window times
_OPEN_FULL_END    = datetime.time(10, 30)   # 9:20–10:30 → full scan
_MIDDAY_END       = datetime.time(14, 30)   # 10:30–14:30 → active watchlist only
MARKET_OPEN       = datetime.time(9, 20)
MARKET_CLOSE      = datetime.time(15, 20)

_DIR            = os.path.dirname(os.path.abspath(__file__))
UNIVERSE_FILE   = os.path.join(_DIR, "intraday_universe.json")
COOLDOWN_FILE   = os.path.join(_DIR, "intraday_cooldown.json")
ACTIVE_FILE     = os.path.join(_DIR, "intraday_active.json")   # today's momentum watchlist
NSE_CSV         = os.path.join(_DIR, "EQUITY_L.csv")

_BSE_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    ),
    "Referer": "https://www.bseindia.com/",
}
_BSE_URL = (
    "https://api.bseindia.com/BseIndiaAPI/api/ListofScripData/w"
    "?Group={group}&Scripcode=&industry=&segment=Equity&status=Active"
)
_EXCLUDE_KW = [
    " ETF", "ETF ", "-ETF", "EXCHANGE TRADED FUND",
    "REIT", "INVIT", "INV IT",
    "INFRASTRUCTURE INVESTMENT TRUST", "REAL ESTATE INVESTMENT TRUST",
    "FUND OF FUND", "FIXED MATURITY PLAN", "CAPITAL PROTECTION",
]


# ── Priority classification ────────────────────────────────────────────────────

def classify(vol_ratio, price_chg):
    """Return tier name ('CRITICAL'/'HIGH'/'MEDIUM'/None) for a given vol_ratio and price_chg."""
    abs_price = abs(price_chg)
    for tier, cfg in TIERS.items():
        if vol_ratio >= cfg["vol"] and abs_price >= cfg["price"]:
            return tier
    return None


# ── Universe ───────────────────────────────────────────────────────────────────

def _nse_tickers():
    if not os.path.exists(NSE_CSV):
        print("[alert] EQUITY_L.csv not found — NSE universe unavailable", file=sys.stderr)
        return []
    cutoff = datetime.date.today() - datetime.timedelta(days=NSE_MIN_MONTHS * 30)
    tickers = []
    with open(NSE_CSV, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        for row in reader:
            sym    = row.get("SYMBOL", "").strip()
            series = row.get(" SERIES", "").strip()
            name   = row.get("NAME OF COMPANY", "").strip().upper()
            date_s = row.get(" DATE OF LISTING", "").strip()
            if not sym or series != "EQ":
                continue
            if any(kw in name for kw in _EXCLUDE_KW):
                continue
            try:
                listed = datetime.datetime.strptime(date_s, "%d-%b-%Y").date()
                if listed > cutoff:
                    continue
            except ValueError:
                continue
            tickers.append(sym + ".NS")
    return tickers


def _bse_tickers(nse_set):
    all_rows = []
    for group in ("A", "B", "M", "X"):
        try:
            resp = requests.get(
                _BSE_URL.format(group=group),
                headers=_BSE_HEADERS,
                timeout=30,
            )
            resp.raise_for_status()
            all_rows.extend(resp.json())
        except Exception as e:
            print(f"[alert] BSE Group {group} failed: {e}", file=sys.stderr)
    tickers = []
    for row in all_rows:
        sym  = str(row.get("scrip_id", "") or "").strip()
        name = str(row.get("Scrip_Name", "") or "").strip().upper()
        if not sym:
            continue
        if any(kw in name for kw in _EXCLUDE_KW):
            continue
        if sym + ".NS" in nse_set:
            continue
        tickers.append(sym + ".BO")
    return tickers


def build_alert_universe():
    print("[alert] Building alert universe...")
    nse = _nse_tickers()
    print(f"[alert]   NSE: {len(nse)} tickers (≥6-month listings)")
    nse_set = set(nse)
    bse = _bse_tickers(nse_set)
    print(f"[alert]   BSE: {len(bse)} additional tickers (Group A+B+M+X, not in NSE)")
    all_tickers = nse + bse
    print(f"[alert]   Total: {len(all_tickers)} tickers")
    cache = {
        "built_at":    datetime.datetime.now().isoformat(timespec="seconds"),
        "nse_count":   len(nse),
        "bse_count":   len(bse),
        "total_count": len(all_tickers),
        "tickers":     all_tickers,
    }
    with open(UNIVERSE_FILE, "w") as f:
        json.dump(cache, f)
    print(f"[alert]   Cached → {UNIVERSE_FILE}")
    return all_tickers


def get_alert_universe(force_refresh=False):
    if not force_refresh and os.path.exists(UNIVERSE_FILE):
        try:
            with open(UNIVERSE_FILE) as f:
                c = json.load(f)
            age = (datetime.datetime.now() - datetime.datetime.fromisoformat(c["built_at"])).days
            if age < UNIVERSE_TTL_DAYS:
                return c["tickers"]
        except Exception:
            pass
    return build_alert_universe()


# ── Adaptive watchlist ─────────────────────────────────────────────────────────

def _load_active():
    """Load today's momentum watchlist. Returns set of tickers."""
    today = datetime.date.today().isoformat()
    try:
        with open(ACTIVE_FILE) as f:
            data = json.load(f)
        file_date = data.get("date")
        if file_date:
            try:
                age_days = (datetime.date.today() - datetime.date.fromisoformat(file_date)).days
            except ValueError:
                age_days = None
            if age_days is not None and age_days > 2:
                _save_active(set())
                return set()
        if data.get("date") == today:
            return set(data.get("tickers", []))
    except Exception:
        pass
    return set()


def _save_active(tickers_set):
    data = {
        "date":    datetime.date.today().isoformat(),
        "tickers": sorted(tickers_set),
        "count":   len(tickers_set),
    }
    with open(ACTIVE_FILE, "w") as f:
        json.dump(data, f)


def current_scan_window():
    """
    Return the scan mode for the current time:
      'full'    — 9:20–10:30 and 14:30–15:20
      'active'  — 10:30–14:30 (momentum watchlist only)
    """
    now = datetime.datetime.now().time()
    if now < _OPEN_FULL_END or now >= _MIDDAY_END:
        return "full"
    return "active"


def get_scan_tickers(all_tickers, force_full=False):
    """Return tickers to scan this cycle based on current window."""
    if force_full:
        return all_tickers, "full (forced)"

    window = current_scan_window()
    if window == "full":
        label = ("09:20–10:30 open window" if datetime.datetime.now().time() < _OPEN_FULL_END
                 else "14:30–15:20 late-day window")
        return all_tickers, f"full ({label})"

    # Midday: active watchlist only
    active = _load_active()
    if not active:
        return all_tickers, "full (active watchlist empty — fallback)"

    tickers = [t for t in all_tickers if t in active]
    return tickers, f"active watchlist ({len(tickers)} stocks)"


# ── Cooldown ───────────────────────────────────────────────────────────────────

def _load_cooldown():
    try:
        with open(COOLDOWN_FILE) as f:
            return json.load(f)
    except Exception:
        return {}


def _save_cooldown(cd):
    cutoff = (datetime.datetime.now() - datetime.timedelta(hours=24)).isoformat()
    pruned = {k: v for k, v in cd.items() if v > cutoff}
    with open(COOLDOWN_FILE, "w") as f:
        json.dump(pruned, f)


def _is_fresh_alert(ticker, cooldown):
    last = cooldown.get(ticker)
    if not last:
        return True
    try:
        elapsed = (datetime.datetime.now() - datetime.datetime.fromisoformat(last)).total_seconds()
        return elapsed > COOLDOWN_MINS * 60
    except Exception:
        return True


# ── Scanner ────────────────────────────────────────────────────────────────────

def _batch_download(tickers):
    try:
        raw = yf.download(
            tickers,
            period="5d",
            interval="1d",
            progress=False,
            auto_adjust=True,
            group_by="ticker",
        )
    except Exception:
        return {}
    result = {}
    multi = len(tickers) > 1
    for tk in tickers:
        try:
            df = raw[tk] if multi else raw
            if df is not None and not df.empty:
                df = df.dropna(subset=["Close", "Volume"])
                if len(df) >= 2:
                    result[tk] = df
        except Exception:
            pass
    return result


def scan_intraday(tickers):
    """
    Download 5d daily data in batches.
    Returns (alerts, momentum_set) where:
      alerts       = list of dicts for stocks meeting at least MEDIUM threshold
      momentum_set = tickers meeting at least MEDIUM (for active watchlist)
    """
    today = datetime.date.today()
    batches = [tickers[i:i + BATCH_SIZE] for i in range(0, len(tickers), BATCH_SIZE)]

    alerts       = []
    momentum_set = set()
    t0 = time.monotonic()

    for batch in batches:
        data = _batch_download(batch)
        for tk, df in data.items():
            if len(df) < 2:
                continue

            last_date = df.index[-1].date() if hasattr(df.index[-1], "date") else None
            if last_date != today:
                continue

            today_row = df.iloc[-1]
            hist      = df.iloc[:-1]

            avg_vol = float(hist["Volume"].mean())
            if avg_vol < MIN_VOL_BASELINE:
                continue

            today_vol  = float(today_row["Volume"])
            vol_ratio  = today_vol / avg_vol if avg_vol > 0 else 0.0
            prev_close = float(hist.iloc[-1]["Close"])
            cur_price  = float(today_row["Close"])
            if prev_close <= 0:
                continue
            price_chg = (cur_price - prev_close) / prev_close * 100

            tier = classify(vol_ratio, price_chg)
            if tier is None:
                continue

            momentum_set.add(tk)
            alerts.append({
                "ticker":    tk,
                "symbol":    tk.replace(".NS", "").replace(".BO", ""),
                "exchange":  "BSE" if tk.endswith(".BO") else "NSE",
                "tier":      tier,
                "price":     round(cur_price, 2),
                "price_chg": round(price_chg, 1),
                "prev_close": round(prev_close, 2),
                "vol_ratio": round(vol_ratio, 1),
                "volume":    int(today_vol),
                "avg_vol":   int(avg_vol),
            })

    elapsed = time.monotonic() - t0
    n_email = sum(1 for a in alerts if TIERS[a["tier"]]["email"])
    print(
        f"[alert] Scanned {len(tickers)} tickers in {elapsed:.0f}s → "
        f"{len(alerts)} hit(s): {n_email} email / {len(alerts)-n_email} log-only"
    )
    # Sort: CRITICAL first, then by abs price move
    tier_order = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2}
    alerts.sort(key=lambda x: (tier_order[x["tier"]], -abs(x["price_chg"])))
    return alerts, momentum_set


# ── Logging ────────────────────────────────────────────────────────────────────

def _log_alerts(alerts):
    """Append all alerts (including Medium) to today's daily log file."""
    date_str  = datetime.date.today().isoformat()
    log_file  = os.path.join(_DIR, f"intraday_log_{date_str}.json")
    now_str   = datetime.datetime.now().isoformat(timespec="seconds")
    try:
        existing = []
        if os.path.exists(log_file):
            with open(log_file) as f:
                existing = json.load(f)
        # Dedup: skip symbols already logged within last 60 minutes
        now_dt = datetime.datetime.now()
        recent = set()
        for e in existing:
            try:
                age_secs = (now_dt - datetime.datetime.fromisoformat(e["logged_at"])).total_seconds()
                if age_secs <= 3600:
                    recent.add(e["symbol"])
            except Exception:
                pass
        for a in alerts:
            if a["symbol"] not in recent:
                existing.append({"logged_at": now_str, **a})
        with open(log_file, "w") as f:
            json.dump(existing, f, indent=2)
    except Exception as e:
        print(f"[alert] Log write failed: {e}", file=sys.stderr)


# ── Email ──────────────────────────────────────────────────────────────────────

def _tier_row_color(tier):
    return {"CRITICAL": "#1a0505", "HIGH": "#0d0d00", "MEDIUM": "#00050a"}.get(tier, "#141428")


def _email_html(alerts):
    now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    counts  = {t: sum(1 for a in alerts if a["tier"] == t) for t in TIERS}

    rows = ""
    for a in alerts:
        sign   = "+" if a["price_chg"] > 0 else ""
        mclr   = "#10B981" if a["price_chg"] > 0 else "#EF4444"
        tclr   = {"CRITICAL": "#EF4444", "HIGH": "#F59E0B", "MEDIUM": "#10B981"}.get(a["tier"], "#94A3B8")
        emoji  = TIERS[a["tier"]]["emoji"]
        rows += (
            f"<tr style='border-bottom:1px solid #1E1E38;background:{_tier_row_color(a['tier'])}'>"
            f"<td style='padding:10px 14px;font-weight:700;color:#E2E8F0;font-size:14px'>"
            f"{emoji} {a['symbol']}</td>"
            f"<td style='padding:10px 14px;color:{tclr};font-size:11px;font-weight:600;letter-spacing:.06em'>"
            f"{a['tier']}</td>"
            f"<td style='padding:10px 14px;color:#64748B;font-size:12px'>{a['exchange']}</td>"
            f"<td style='padding:10px 14px;font-family:monospace;color:#CBD5E1'>&#8377;{a['price']:,.2f}</td>"
            f"<td style='padding:10px 14px;font-family:monospace;font-weight:700;color:{mclr};font-size:15px'>"
            f"{sign}{a['price_chg']:.1f}%</td>"
            f"<td style='padding:10px 14px;font-family:monospace;color:#F59E0B;font-weight:700'>"
            f"{a['vol_ratio']:.1f}&times;</td>"
            f"<td style='padding:10px 14px;font-family:monospace;color:#64748B;font-size:11px'>"
            f"{a['volume']:,} / avg {a['avg_vol']:,}</td>"
            f"</tr>"
        )

    summary_chips = "".join(
        f"<span style='background:{c};color:{tc};padding:3px 10px;border-radius:20px;"
        f"font-size:11px;font-weight:600;margin-right:6px'>"
        f"{TIERS[t]['emoji']} {counts[t]} {t}</span>"
        for t, c, tc in [
            ("CRITICAL", "rgba(239,68,68,.2)", "#EF4444"),
            ("HIGH",     "rgba(245,158,11,.2)", "#F59E0B"),
        ]
        if counts[t] > 0
    )

    return f"""<html>
<head><style>
  body  {{background:#0D0D1A;color:#E2E8F0;font-family:'Inter',sans-serif;padding:24px;margin:0}}
  h2   {{color:#00D4AA;margin:0 0 6px}}
  .sub {{color:#64748B;font-size:12px;margin:0 0 16px}}
  table{{border-collapse:collapse;width:100%;background:#141428;border-radius:10px;overflow:hidden}}
  th   {{background:#1E1E38;padding:10px 14px;text-align:left;color:#64748B;
         font-size:10px;letter-spacing:.1em;text-transform:uppercase}}
</style></head>
<body>
<h2>&#128680; Volume Spike Alert</h2>
<div class="sub">{now_str} &nbsp;&#183;&nbsp; {len(alerts)} alert(s) &nbsp;&#183;&nbsp; {summary_chips}</div>
<table>
<thead><tr>
<th>Symbol</th><th>Priority</th><th>Exch</th>
<th>Price</th><th>Move</th><th>Vol Ratio</th><th>Volume</th>
</tr></thead>
<tbody>{rows}</tbody>
</table>
<p style='margin-top:16px;font-size:11px;color:#374151'>
Scan data: yfinance (~15 min delay) &nbsp;&#183;&nbsp; Pretrade check: Angel One (live) &nbsp;&#183;&nbsp; Run pretrade check before acting.
</p>
</body></html>"""


def send_email(alerts):
    """Send email for HIGH + CRITICAL alerts."""
    if not alerts:
        return False
    try:
        from credentials import SMTP_USER, SMTP_PASS, EMAIL_FROM, EMAIL_TO
    except ImportError:
        print("[alert] credentials.py not found — cannot send email", file=sys.stderr)
        return False

    criticals = [a for a in alerts if a["tier"] == "CRITICAL"]
    highs     = [a for a in alerts if a["tier"] == "HIGH"]
    top3 = (criticals + highs)[:3]
    syms = ", ".join(
        f"{TIERS[a['tier']]['emoji']}{a['symbol']} {'+' if a['price_chg']>0 else ''}{a['price_chg']:.1f}%"
        for a in top3
    )
    subject = f"\U0001f6a8 Vol Alert: {syms}" + (f" +{len(alerts)-3} more" if len(alerts) > 3 else "")

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"]    = EMAIL_FROM
    msg["To"]      = EMAIL_TO
    msg.attach(MIMEText(_email_html(alerts), "html"))

    try:
        import time as _time
        last_err = None
        for attempt in range(1, 4):
            try:
                with smtplib.SMTP("in-v3.mailjet.com", 587, timeout=20) as s:
                    s.starttls()
                    s.login(SMTP_USER, SMTP_PASS)
                    s.sendmail(EMAIL_FROM, [EMAIL_TO], msg.as_string())
                print(f"[alert] Email sent: {subject}")
                return True
            except Exception as e:
                last_err = e
                print(f"[alert] Email attempt {attempt}/3 failed: {e}", file=sys.stderr)
                if attempt < 3:
                    _time.sleep(10)
        print(f"[alert] Email permanently failed after 3 attempts: {last_err}", file=sys.stderr)
        return False
    except Exception:
        print("[alert] Unexpected email error", file=sys.stderr)
        return False


# ── Market hours ───────────────────────────────────────────────────────────────

def is_market_hours():
    now = datetime.datetime.now().time()
    return MARKET_OPEN <= now <= MARKET_CLOSE


# ── Main ───────────────────────────────────────────────────────────────────────

def run(force_scan=False, force_full=False):
    if not force_scan and not is_market_hours():
        print(f"[alert] Outside market hours ({MARKET_OPEN}–{MARKET_CLOSE} IST) — skipping")
        return

    all_tickers = get_alert_universe()
    if not all_tickers:
        print("[alert] Universe empty — run: python3 intraday_alert.py --build-universe")
        return

    scan_tickers, window_label = get_scan_tickers(all_tickers, force_full=force_full)
    print(f"[alert] Window: {window_label}")

    alerts, momentum_set = scan_intraday(scan_tickers)

    # Update active watchlist for midday adaptive scans
    if window_label.startswith("full"):
        existing_active = _load_active()
        _save_active(existing_active | momentum_set)

    if not alerts:
        print("[alert] No spikes detected")
        return

    # Log everything (Medium + High + Critical)
    _log_alerts(alerts)

    # Email only High + Critical, with per-ticker cooldown
    email_alerts = [a for a in alerts if TIERS[a["tier"]]["email"]]
    if not email_alerts:
        print(f"[alert] {len(alerts)} Medium alert(s) logged — no email (below HIGH threshold)")
        return

    cooldown = _load_cooldown()
    fresh    = [a for a in email_alerts if _is_fresh_alert(a["ticker"], cooldown)]
    suppressed = len(email_alerts) - len(fresh)
    if suppressed:
        print(f"[alert] {suppressed} email alert(s) suppressed by {COOLDOWN_MINS}-min cooldown")

    if fresh:
        # Email alerts disabled — signals visible in dashboard only
        # send_email(fresh)
        now_str = datetime.datetime.now().isoformat(timespec="seconds")
        for a in fresh:
            cooldown[a["ticker"]] = now_str
        _save_cooldown(cooldown)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Adaptive intraday volume spike alert — NSE + BSE",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            "  python3 intraday_alert.py --build-universe   # first-time / weekly rebuild\n"
            "  python3 intraday_alert.py --scan             # force scan now\n"
            "  python3 intraday_alert.py --scan --full      # force full universe scan\n"
            "  python3 intraday_alert.py --stats            # show current state\n"
        ),
    )
    parser.add_argument("--build-universe", action="store_true",
                        help="Rebuild NSE+BSE universe cache and exit")
    parser.add_argument("--scan",  action="store_true",
                        help="Force scan (bypass market hours check)")
    parser.add_argument("--full",  action="store_true",
                        help="Force full universe scan (ignore adaptive window)")
    parser.add_argument("--stats", action="store_true",
                        help="Show universe, active watchlist, and cooldown state")
    args = parser.parse_args()

    if args.stats:
        if os.path.exists(UNIVERSE_FILE):
            with open(UNIVERSE_FILE) as f:
                u = json.load(f)
            age = (datetime.datetime.now() - datetime.datetime.fromisoformat(u["built_at"])).days
            print(f"Universe   : {u['total_count']} tickers ({u['nse_count']} NSE + {u['bse_count']} BSE)")
            print(f"Built      : {u['built_at']} ({age}d ago, TTL {UNIVERSE_TTL_DAYS}d)")
        else:
            print("Universe   : not built — run --build-universe")

        active = _load_active()
        print(f"Active list: {len(active)} stocks on watchlist today")

        window = current_scan_window()
        print(f"Window now : {window} ({'full universe' if window == 'full' else 'active watchlist only'})")

        cd = _load_cooldown()
        suppressed = [k for k, v in cd.items()
                      if (datetime.datetime.now() - datetime.datetime.fromisoformat(v)).total_seconds()
                         < COOLDOWN_MINS * 60]
        print(f"Cooldown   : {len(suppressed)} ticker(s) currently suppressed")

        print(f"\nTiers:")
        for t, cfg in TIERS.items():
            action = "email" if cfg["email"] else "log only"
            print(f"  {cfg['emoji']} {t:<10} vol ≥{cfg['vol']}×  price ≥{cfg['price']}%  → {action}")
        sys.exit(0)

    if args.build_universe:
        build_alert_universe()
        sys.exit(0)

    run(force_scan=args.scan, force_full=args.full)
