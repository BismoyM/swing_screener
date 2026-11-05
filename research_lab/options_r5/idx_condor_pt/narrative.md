<!-- ai_assisted: true -- plain-English summary written after the results; all numbers come from the frozen code -->
**Plain English.** This family does not do the job. Index monthly iron condors on NIFTY, BANKNIFTY, FINNIFTY and
MIDCPNIFTY, with or without profit-taking, do not give >=70% winners AND >=10% a year on Rs2L. They do not even
beat the live paper condor's ~2.3% a year reliably.

* **No config passed in-sample.** 0 of the 60 pre-registered configs met the in-sample bar. None made 10% a year
  (the best made 4.5% a year), and only 7 traded 20 times a year. 53 of 60 did win >=70% of trades: a high win
  rate comes almost free with this structure, the money does not. The rule therefore fell back to the best
  in-sample earner among the >=70%-win configs, `H-L-g4-s1-k0-t2`. That is essentially the live rule: hold to
  expiry, enter 4-8 sessions before the monthly expiry, gate IV_td - RV20 >= 4 vol points, shorts at 1.0 SD,
  wings +0.5 SD, stop at a loss of 2x credit.
* **Out of sample it lost money.** In 2021-23 the pick won 85.7% of 21 trades and made +Rs26.7k (4.5%/yr). In
  2024-01..2026-09 it won 61.9% of 21 trades and lost Rs15.1k (-2.8%/yr), with a max drawdown of -Rs35.2k.
  Calendar years: +9.0k, +12.2k, +5.5k, -13.8k, -4.9k, +3.6k. At 2x slippage the OOS loss is -Rs17.5k. With
  next-day entry it is -Rs35.3k. Only 1 of its 6 one-step neighbours made money OOS.
* **Profit-taking did what it always does.** Taking profits at 50% of the credit lifted the average win rate
  from about 73-76% to 79-84%. It did not lift the money: mean net was the same or worse in both periods.
  Re-entry after a profit-take added few trades: a median of 1 in-sample and 0 out of sample per config, at most 12. Skew-aware put strikes, 1.25 SD shorts and the
  3x stop had no effect that held in both periods.
* **Why it cannot work under these rules (structure, not luck).** One condor collects about Rs2,000 against
  a maximum loss of about Rs11,600, so one bad expiry wipes out five or six good ones. The Rs15,000 max-loss
  cap and the conservative margin (in 2025-26 one NIFTY/BANKNIFTY lot reserves about Rs1.4-1.8L including
  the expiry-day ELM) allow roughly one condor at a time and about 4-22 trades a year. Even if every condor the pick
  opened had expired worthless, it would have made only 8.4%/yr in-sample and 10.7%/yr OOS
  (diag_ceiling.out). The money bar is out of reach for this structure on Rs2L, whatever the win rate.
* **Selection does not carry over.** The rank correlation between in-sample and out-of-sample net over the 60
  configs is 0.27 (win rate: -0.21). 19 of 60 configs made money OOS, and the best made +Rs19.1k (3.5%/yr). That
  config had lost Rs17.3k in-sample.
* **FINNIFTY and MIDCPNIFTY add little.** Their monthly chains are thin: most gate-passing days are dropped by
  the clean-price screens or because no liquid wing strike exists. They barely trade in-sample. Out of sample
  they lost Rs6.4k net on 8 trades, including the pick's biggest single loss (MIDCPNIFTY, -Rs10.5k). The
  NIFTY+BANKNIFTY part lost Rs8.7k on 13 trades.
* **Recommendation.** Do not allocate capital to this family. Keep the existing paper condor as data
  collection only. A win rate above 70% is not evidence of an edge for short-premium structures.

**Screens, in numbers (explore_structure.out, every gate-0 window day, shorts 1.0 SD).** Out of sample, a
FINNIFTY condor could be built on 14 of 215 days in the 9-21-session window and on 31 of 106 days in the
4-8-session window. MIDCPNIFTY could be built on 46 of 231 and 53 of 106 days. NIFTY and BANKNIFTY could be
built on almost every day. For the pick, FINNIFTY and MIDCPNIFTY lost 62 of their 90 gate-passing OOS days to
the screens:

| index | vol/OI floor | price screens | no liquid wing / strike far from target |
|---|---|---|---|
| FINNIFTY | 1 | 11 | 18 |
| MIDCPNIFTY | 2 | 17 | 13 |

(screens_drops.csv). In-sample, 22 of their 23 gate-passing days were dropped.

**If it were paper-traded anyway (not recommended).** A live engine would need the front-monthly chains of all
four indices once a day at ~15:00-15:10: every listed strike within about +/-2.5 SD, CE and PE, with LTP,
volume and OI, so that the no-arbitrage and parity screens can run. That is about 400-700 quotes a day
(Angel getMarketData at ~1 request/s, about 10-15 batched calls). It would also need the trading-session
calendar, 20-session RV from official index closes, and one close check per day at ~15:25 for stops. Risk
limits: max loss <= Rs15,000 per condor, one condor per index, and a projected peak margin <= Rs1.8L that
includes the expiry-day ELM. Expect roughly one condor at a time and about 7 trades a year.
