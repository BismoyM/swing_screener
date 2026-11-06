from bt import *
IS = ("2021-01-01", "2023-12-31"); rows = []
for B, P, Vm, ex in itertools.product([20, 40], [20, 35], [1.5, 2.0], ["dma10", "atr2", "atr3"]):
    sig, sc = signals(B, P, Vm); tr_, eq, _ = sim(sig, sc, ex)
    rows.append(dict(B=B, P=P, V=Vm, ex=ex, **stats(tr_, eq, *IS)))
r = pd.DataFrame(rows); r.to_csv("is_grid.csv", index=False); print(r.to_string())
