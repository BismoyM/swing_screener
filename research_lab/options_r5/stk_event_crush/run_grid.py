"""
run_grid.py -- modes: is | oos_pick | postpick | report.   ai_assisted: true
is:       simulate every IS signal (all structures/exits), allocate each of the 36 configs, select on IS.
oos_pick: run OOS ONCE for the pick (1x and 2x slippage).
postpick: whole grid on OOS (labelled post-pick diagnostic), neighbours, rank correlation.
"""
import os, sys, json, pickle, gc
import numpy as np, pandas as pd
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import sec_lib as L
ok = L.ok
ISR, OOSR = ok.IS_RANGE, ok.OOS_RANGE


def sims_for(win, slip=1.0):
    p = os.path.join(HERE, f"sims_{win}_s{slip:g}.pkl")
    if os.path.exists(p):
        return pickle.load(open(p, 'rb'))
    a, b = ISR if win == 'IS' else OOSR
    syms = L.all_symbols_in_window(a, b)
    sims, tails = [], []
    for i, s in enumerate(syms):
        o, t = L.run_symbol(s, a, b, slip)
        for r in o:
            r.pop('path_d_unused', None)
        sims += o; tails += t
        gc.collect()
        print(win, i, s, len(o), flush=True)
    pickle.dump((sims, tails), open(p, 'wb'))
    return sims, tails


def cfg_stats(sims, cfg, win):
    a, b = ISR if win == 'IS' else OOSR
    tr, dl, skip = L.allocate_cfg(sims, cfg, a, b)
    st = ok.stats(tr, dl, a, b)
    return tr, dl, st


def row(cfg, st, tr):
    yrs = tr.groupby(tr.exit_date.str[:4]).net.sum() if len(tr) else pd.Series(dtype=float)
    return dict(id=cfg['id'], trades=st['trades'], win_pct=st['win_pct'], net=st['net'], pct_per_year=st['pct_per_year'],
                max_dd=st['max_dd'], worst_month=min(st['worst_month_mtm'], st['worst_month_realized']),
                tpy=st['trades_per_year'], pf=st['pf'], prof_years=int((yrs > 0).sum()), n_years=len(yrs),
                exit_reasons=json.dumps(st['exit_reasons']))


def main(mode):
    G = L.grid()
    if mode == 'is':
        sims, tails = sims_for('IS')
        res = []
        for c in G:
            tr, dl, st = cfg_stats(sims, c, 'IS'); res.append(row(c, st, tr))
        df = pd.DataFrame(res); df.to_csv(os.path.join(HERE, 'is_results.csv'), index=False)
        # selection (pre-registered)
        full = df[(df.win_pct >= 70) & (df.pct_per_year >= 10) & (df.max_dd <= 40000) & (df.worst_month >= -20000)
                  & (df.tpy >= 20) & (df.prof_years == 3)]
        tier = 'a_all_IS_criteria'
        cand = full
        if cand.empty:
            cand = df[(df.win_pct >= 70) & (df.net > 0)]; tier = 'b_win70_net_pos'
        if cand.empty:
            cand = df; tier = 'c_max_net'
        pick = cand.sort_values(['net', 'id'], ascending=[False, True]).iloc[0]['id']
        json.dump(dict(pick=pick, tier=tier), open(os.path.join(HERE, 'selection.json'), 'w'), indent=1)
        print(df.sort_values('net', ascending=False).to_string()); print('PICK', pick, tier)
    elif mode == 'oos_pick':
        flag = os.path.join(HERE, 'oos_pass.started')
        if os.path.exists(flag):
            raise SystemExit('OOS pass already run once')
        open(flag, 'w').write('started\n')
        pick = json.load(open(os.path.join(HERE, 'selection.json')))['pick']
        c = [g for g in G if g['id'] == pick][0]
        out = {}
        for slip in (1.0, 2.0):
            for win in ('IS', 'OOS'):
                sims, _ = sims_for(win, slip)
                tr, dl, st = cfg_stats(sims, c, win)
                tr['period'] = win
                tr.to_csv(os.path.join(HERE, f'pick_{win}_s{slip:g}_trades.csv'), index=False)
                dl.to_csv(os.path.join(HERE, f'pick_{win}_s{slip:g}_daily.csv'), index=False)
                out[f'{win}_s{slip:g}'] = {k: (v if not isinstance(v, (np.floating, np.integer)) else float(v)) for k, v in st.items()}
        json.dump(out, open(os.path.join(HERE, 'oos_pick.json'), 'w'), indent=1, default=str)
        print(json.dumps(out, indent=1, default=str))
    elif mode == 'postpick':
        sims, tails = sims_for('OOS')
        res = []
        for c in G:
            tr, dl, st = cfg_stats(sims, c, 'OOS'); res.append(row(c, st, tr))
        df = pd.DataFrame(res); df.to_csv(os.path.join(HERE, 'oos_grid_postpick.csv'), index=False)
        isr = pd.read_csv(os.path.join(HERE, 'is_results.csv')).set_index('id')
        m = df.set_index('id').join(isr, lsuffix='_oos', rsuffix='_is')
        rc = ok.spearman(m.net_is.values, m.net_oos.values)
        pick = json.load(open(os.path.join(HERE, 'selection.json')))['pick']
        pc = [g for g in G if g['id'] == pick][0]
        S = L.STRUCTS; T = L.THRS
        nb = []
        for g in G:
            diff = [(g['thr'] != pc['thr']) and abs(T.index(g['thr']) - T.index(pc['thr'])) == 1,
                    (g['struct'] != pc['struct']) and abs(S.index(g['struct']) - S.index(pc['struct'])) == 1,
                    g['rexit'] != pc['rexit'], g['hold'] != pc['hold']]
            same = [g['thr'] == pc['thr'], g['struct'] == pc['struct'], g['rexit'] == pc['rexit'], g['hold'] == pc['hold']]
            if sum(diff) == 1 and sum(same) == 3:
                nb.append(g['id'])
        nbd = m.loc[nb, ['net_is', 'net_oos', 'win_pct_is', 'win_pct_oos']]
        nbd.to_csv(os.path.join(HERE, 'neighbours_postpick.csv'))
        # tail diagnostic (all signals, both windows)
        tl = pd.DataFrame(sims_for('IS')[1] + tails)
        tl['period'] = np.where(tl.date <= ISR[1], 'IS', 'OOS')
        tl['exceed_end'] = tl.end_abs_move_pct > tl.implied_move_pct
        tl['exceed_max'] = tl.max_abs_move_pct > tl.implied_move_pct
        tl['Rbin'] = pd.cut(tl.R, [1.1, 1.2, 1.3, 99], right=False)
        tdiag = tl.groupby(['period', 'Rbin'], observed=True).agg(n=('R', 'size'), exceed_end=('exceed_end', 'mean'),
                                                                  exceed_max=('exceed_max', 'mean'))
        tdiag.to_csv(os.path.join(HERE, 'tail_diagnostic.csv'))
        out = dict(rank_corr=rc, neighbours=nb, nb_oos_positive=int((nbd.net_oos > 0).sum()), n_nb=len(nb),
                   grid_oos_positive=int((df.net > 0).sum()), grid_is_positive=int((isr.net > 0).sum()))
        json.dump(out, open(os.path.join(HERE, 'postpick.json'), 'w'), indent=1, default=float)
        print(m[['net_is', 'net_oos', 'win_pct_is', 'win_pct_oos']].to_string()); print(out); print(tdiag)


if __name__ == '__main__':
    main(sys.argv[1])
