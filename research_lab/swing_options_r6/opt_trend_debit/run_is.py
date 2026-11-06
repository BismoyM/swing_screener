import json, sys; sys.path.insert(0, "."); import engine as E, optkit as ok
IS = ok.IS_RANGE; rows = []
for c in E.GRID:
    tr, daily, _ = E.run_alloc(E.sims_for(c, *IS), *IS)
    s = E.stats(tr, daily, *IS); s["config"] = E.cid(c); rows.append(s); print(s, flush=True)
by = {r["config"]: r for r in rows}
for c in E.GRID:
    nb = [by[E.cid(n)]["pct_yr"] for n in E.neighbours(c)]
    r = by[E.cid(c)]; r["score"] = 0.5 * r["pct_yr"] + 0.5 * sum(nb) / len(nb)
el = [r for r in rows if r["trades"] >= 30]
pick = max(el, key=lambda r: r["score"])
import pandas as pd; pd.DataFrame(rows).to_csv("is_results.csv", index=False)
json.dump(pick, open("selection.json", "w"), indent=1); print("PICK", pick)
