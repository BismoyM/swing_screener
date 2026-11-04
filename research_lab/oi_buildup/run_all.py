"""
run_all.py -- reproduce the whole oi_buildup study end to end (local data only).

Order: data caches -> IS diagnostics -> IS grid + locked selection -> OOS reveal ->
post-selection plateau / attribution / diagnostics.  Outputs *.out / *.csv in this folder.

  HOME=/root/Bismoy_new/bismoy /root/Bismoy_new/bismoy/swing_screener/venv/bin/python3 run_all.py
"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
STEPS = [
    ("build_panel.py", [], "cache_futures_all.parquet"),
    ("build_events.py", [], "cache_events.parquet"),
    ("oi_panel.py", [], None),
    ("validate_engine.py", [], None),
    ("explore_is.py", [], None),
    ("explore_is2.py", [], None),
    ("oi_backtest.py", ["is"], None),
    ("plateau_is.py", [], None),
    ("oi_backtest.py", ["oos"], None),
    ("plateau_is.py", ["oos"], None),
    ("lo_check.py", [], None),
    ("diag_post.py", [], None),
]


def main():
    for script, args, cache in STEPS:
        if cache and os.path.exists(os.path.join(HERE, cache)):
            print(f"skip {script} (cache {cache} exists)")
            continue
        tag = "_".join([script[:-3]] + args)
        print(f"run {script} {' '.join(args)} -> run_{tag}.out", flush=True)
        with open(os.path.join(HERE, f"run_{tag}.out"), "w") as fh:
            subprocess.run([sys.executable, os.path.join(HERE, script)] + args, cwd=HERE,
                           stdout=fh, stderr=subprocess.STDOUT, check=True)


if __name__ == "__main__":
    main()
