# Pre-registration: index mean-reversion swing (written 2026-11-06 before any P&L computed)
Data: daily index close for NIFTY and BANKNIFTY from research_lab/short_vol_variants/_cache_v4_<SYM>.pkl
(2021-23 put-call-parity derived from bhavcopy, 2024+ published underlying). No futures rows or ETF bars exist offline,
so spot close is the proxy for near-month futures (basis drift ignored; it is small and roughly cancels over 1-10 day holds).
Only closes exist -> trades enter and exit AT THE CLOSE (MOC-style, futures traded in last minutes).
Robustness (reported, not used for selection): enter at the next day's close (t+1), which removes any benefit from
parity-noise in the signal-day close.

Rules: trend filter close > SMA200 on signal day. Signal (one of): S1 = 3+ consecutive down closes; S2 = RSI(2)<5; S3 = RSI(2)<10 (Wilder-style RSI(2)).
Exit (one of): E1 first up close; E2 close > SMA5. Plus time stop N in {5,10} trading days. One position per index at a time.
Grid: 3 signals x 2 exits x 2 N x 2 indices = 24 configs.
Sizing: Rs10L notional per trade (= ~ 0.5 NIFTY lot or ETF equivalent, unlevered); %/yr = sum of net trade returns / years.
Costs: 0.03%/side for futures (brokerage+STT+exchange+1-tick slippage) primary; also report 0.2%/side (ETF/delivery-like).
IS 2021-01..2023-12, OOS 2024-01..2026-09. Select ONE config by IS net %/yr, preferring plateau centre (neighbours = configs differing in one dimension, same index).
Controls: random-entry permutation (500 draws: same number of entries on random days with close>SMA200, identical exits), plateau = share of neighbours positive OOS.
Pass bar as per task: OOS >=10%/yr, PF>=1.3, win>=55%, >=30 OOS trades, p<0.05 vs random, IS positive, plateau>=60%. NEAR_MISS if positive OOS with >=3 met.
