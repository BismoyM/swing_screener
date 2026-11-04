"""
replay_postfix.py -- re-run the 2026-11-03 skeptic harness against the FIXED runner.

Pushes every backtest trade through the real intraday_paper_runner exit code
(_manage_open_positions / _apply_trailing_stop / _intrabar_extremes / run_squareoff)
polling on the cron schedule, with:
  * the feed emulated as 5-min bars completed by each poll (what the fixed runner asks for)
  * the engine clock simulated, so stop_updated_at matches the simulated session
Variants:
  ratchet_on  : the lab's chosen config (with ratchet) and intraday_v2.USE_RATCHET=True
                -> proves the stop-window fix alone reproduces the backtest
  ratchet_off : the lab's no-trail neighbour (t1015_pc_all_k3_atr3) with USE_RATCHET=False
                -> the configuration that will actually trade
OFFLINE (reuses ../verify_live_fidelity/replay_exits.py, which blocks sockets). Writes only here.
"""
import os
import sys
import json
import sqlite3

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "verify_live_fidelity"))
import replay_exits as R          # blocks sockets, stubs the feed, imports engine + runner
sys.path.insert(0, R.LAB)
import pandas as pd
import intraday_v2
import early_strength_lab as L

eng, runner = R.eng, R.runner
CLOCK = {"t": None}


class _SimDatetime(R.datetime):
    @classmethod
    def now(cls, tz=None):
        return CLOCK["t"].to_pydatetime() if CLOCK["t"] is not None else R.datetime.now(tz)


eng.datetime = _SimDatetime        # engine timestamps (entry, stop_updated_at, exits) follow the replay


def bars5_visible(db, t):
    done = db[db.index + pd.Timedelta(minutes=5) <= t]
    if done.empty:
        return None
    out = done.copy()
    out.index = out.index.tz_localize("Asia/Kolkata").tz_convert("UTC")   # the feed stamps UTC
    return out


def fresh_db(name):
    path, k = os.path.join(HERE, name), 0
    while os.path.exists(path):
        k += 1
        path = os.path.join(HERE, name.replace(".db", "_%d.db" % k))
    eng.DB_PATH, eng._DB_INITIALIZED = path, False
    eng.ensure_db()
    return path


def replay(tr, label, entry_sec=30):
    dbp = fresh_db("scratch_%s.db" % label)
    polls = [pd.Timestamp("10:20") + pd.Timedelta(minutes=5 * i) for i in range(59)]   # 10:20 .. 15:10
    out = []
    for _, r in tr.iterrows():
        day, dts = r["date"], pd.Timestamp(r["date"])
        db = R.day_bars(r["sym"], day)
        et = dts + pd.Timedelta(hours=10, minutes=15, seconds=entry_sec)
        CLOCK["t"] = et
        con = sqlite3.connect(dbp); con.execute("UPDATE id_portfolio SET cash = 1e9 WHERE id = 1"); con.commit(); con.close()
        pid = eng.open_position(symbol=r["sym"], entry_price=float(r["entry"]), shares=int(r["shares"]),
                                stop_loss=float(r["stop0"]), target=round(float(r["entry"]) * 10, 2),
                                ics=None, decision="BUY NOW", setup_type="V2:early_strength",
                                entry_reason="replay")
        runner._ltp = lambda sym, fallback=None: (R.ltp_at(db, CLOCK["t"]) or fallback)
        runner.get_candles = lambda symbol, interval="5m", days=5: bars5_visible(db, CLOCK["t"])
        closed, n_trail = False, 0
        for p in polls:
            CLOCK["t"] = dts + pd.Timedelta(hours=p.hour, minutes=p.minute, seconds=2)
            s = {"entered": [], "exited": [], "squared_off": [], "skipped": [], "errors": [], "signals_seen": 0}
            runner._manage_open_positions(False, s)
            n_trail += len(s.get("trailed", []))
            if s["exited"]:
                closed = True
                break
        if not closed:
            CLOCK["t"] = dts + pd.Timedelta(hours=15, minutes=15, seconds=2)
            s = {"entered": [], "exited": [], "squared_off": [], "skipped": [], "errors": [], "signals_seen": 0}
            runner.run_squareoff(dry_run=False, summary=s)
        con = sqlite3.connect(dbp)
        exit_px, reason = con.execute("SELECT exit_price, exit_reason FROM id_positions WHERE id = ?", (pid,)).fetchone()
        con.close()
        out.append(dict(split=r["split"], date=day, sym=r["sym"], entry=r["entry"], stop0=r["stop0"],
                        shares=int(r["shares"]), bt_exit=r["exit"], bt_reason=r["reason"], bt_net=r["net"],
                        live_exit=float(exit_px), live_reason=reason,
                        live_net=R.net_of(float(r["entry"]), float(exit_px), int(r["shares"])), n_trail=n_trail))
    CLOCK["t"] = None
    return pd.DataFrame(out)


def main():
    chosen = pd.concat([pd.read_csv(os.path.join(R.LAB, "trades_IS_t1015_pc_all_k3_atr3_ratchet.csv")).assign(split="IS"),
                        pd.read_csv(os.path.join(R.LAB, "trades_OOS_t1015_pc_all_k3_atr3_ratchet.csv")).assign(split="OOS")],
                       ignore_index=True)
    data = L.Data()
    c = L.parse_name("t1015_pc_all_k3_atr3")
    notrail = pd.concat([L.run(data, c, L.day_index(data, L.IS_RANGE)).assign(split="IS"),
                         L.run(data, c, L.day_index(data, L.OOS_RANGE)).assign(split="OOS")], ignore_index=True)
    sums = []
    for label, tr, ratchet in (("ratchet_on", chosen, True), ("ratchet_off", notrail, False)):
        intraday_v2.USE_RATCHET = ratchet
        df = replay(tr, label)
        df.to_csv(os.path.join(HERE, "postfix_%s.csv" % label), index=False)
        sm = R.summarize(df, label)
        sums.append(sm)
        print(sm.to_string(index=False), flush=True)
        print(label, "live exit reasons:", df.live_reason.value_counts().to_dict(), flush=True)
    pd.concat(sums).to_csv(os.path.join(HERE, "postfix_summary.csv"), index=False)


if __name__ == "__main__":
    main()
