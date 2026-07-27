#!/usr/bin/env python3
"""
learning.py — Daily Trading Concept Rotation

Teaches one concept per day from a library of 21 lessons.
Rotates by day-of-year so it cycles without repetition for 3 weeks.

Run standalone: python3 learning.py
Imported by:    morning_brief.py
"""

from datetime import date


CONCEPTS = [
    {
        "title": "Position Sizing Is Your Most Important Skill",
        "body": (
            "Most traders obsess over entries. The professionals obsess over how much to buy. "
            "Here is why: a 60% win rate strategy can still destroy your account if you bet 20% per trade "
            "and hit a 4-trade losing streak — that's a 60% drawdown. The same strategy with 1% risk per trade "
            "survives 20 consecutive losses with only a 20% drawdown, fully recoverable.\n\n"
            "This platform enforces 1% risk per trade (₹3,000 on ₹3L capital). That means your stop distance "
            "determines your share count — not your conviction, not your gut feeling. "
            "Even your best idea gets 1% risk. The math protects you from your emotions."
        ),
        "application": "Before any entry, run: python3 pretrade_check.py SYMBOL --entry X --stop Y --shares N",
    },
    {
        "title": "Why ADX Tells You If A Trend Is Real",
        "body": (
            "RSI tells you momentum. EMA tells you direction. ADX tells you if the market is actually trending "
            "or just oscillating sideways. ADX below 20 means the stock is chopping — breakouts fail, "
            "pullback buys get whipsawed, and every signal has low reliability.\n\n"
            "ADX above 25 means a real trend is in motion. Swing trades in trending stocks (ADX>25) have "
            "significantly higher win rates than the same setup in sideways stocks. This platform requires ADX>20 "
            "as a minimum. Think of ADX as the confidence level of the trend."
        ),
        "application": "Check the ADX row in pretrade_check.py — 'trend forming' (20-25) = smaller size. 'Trending' (>25) = full size.",
    },
    {
        "title": "Why Volume Confirms Breakouts",
        "body": (
            "Price can move on low volume due to thin liquidity or a single large order. That move is not "
            "confirmed by the market — it can reverse just as quickly. High volume on a breakout means many "
            "participants agreed at that price level. Institutions don't buy in small batches — their activity "
            "shows up as volume spikes.\n\n"
            "The rule is simple: volume on the breakout day should be at least 1.5x the 20-day average. "
            "A breakout on 0.8x volume is a trap. Wait for the volume, even if it means missing a little profit "
            "at the entry."
        ),
        "application": "pretrade_check.py Check 8 flags volume below 1.5× as a warning. Only proceed with other strong signals.",
    },
    {
        "title": "Why Relative Strength Identifies Leaders",
        "body": (
            "In any market environment, some stocks fall less than the market when it goes down and rise more "
            "when it goes up. These are the leaders. They have strong institutional ownership, strong earnings "
            "momentum, or sector tailwinds. Buying the strongest stocks in a strong sector in a bull market "
            "is the single most reliable edge in swing trading.\n\n"
            "Relative strength (RS) is simply: stock return / Nifty return. A stock with RS > 1 for the "
            "past month is outperforming. Those are the ones to focus on — not the laggards hoping for a bounce."
        ),
        "application": "In morning_brief holdings section — 'outperforming Nifty by X%' is your RS signal. ADD actions require positive RS.",
    },
    {
        "title": "Why Trailing Stops Lock In Profits Without Cutting Winners",
        "body": (
            "The hardest thing in trading is letting winners run. A fixed target at T1 forces you to exit "
            "potentially great trades too early. But holding blindly means giving back all your profits. "
            "Trailing stops solve this.\n\n"
            "This platform uses 1.5×ATR trailing stop, activated only when the trade is up 3% or more. "
            "It sits below the current price — as the price rises, the stop rises too. But it never moves down. "
            "Result: you capture most of the trend, exit automatically when momentum fades, and never give back "
            "more than 1.5 ATR from the peak."
        ),
        "application": "exit_signals.py suggests a trailing stop for each trade up >3%. Update your stop in the journal when it activates.",
    },
    {
        "title": "Why RSI 45-72 Is Your Entry Sweet Spot",
        "body": (
            "RSI below 45 means buying pressure is absent — the stock is in a downtrend or consolidation. "
            "RSI above 72 means the stock is overbought — latecomers are buying, and a pullback is likely. "
            "The 45-72 zone is where momentum is active but the stock isn't yet stretched.\n\n"
            "Entering in the 45-65 range is ideal — you're joining an uptrend before it gets crowded. "
            "The highest-quality swing trades have RSI between 50-65 at entry. Above 70, reduce size. "
            "Above 80, do not enter — that's for booking profits, not adding."
        ),
        "application": "pretrade_check.py Check 6 enforces this. RSI >72 is a warning, RSI >80 is a fail.",
    },
    {
        "title": "Why Market Regime Is the Master Variable",
        "body": (
            "You can have the perfect setup — EMA aligned, RSI ideal, volume confirming — and still lose "
            "if the market itself is in a bear regime. The tide controls all boats. In a bear market, "
            "90% of stocks fall regardless of their individual strength. The winners just fall less.\n\n"
            "This platform classifies the market as BULL, SIDEWAYS, or BEAR every morning. In BEAR, "
            "no new swing entries. In SIDEWAYS, only A-grade setups. In BULL, full deployment with discipline. "
            "Respecting regime prevents the single most common mistake: being a buyer in a seller's market."
        ),
        "application": "Section 1 of morning_brief is always read first. If regime is BEAR, nothing else matters.",
    },
    {
        "title": "Why EMA21 Is the Most Important Line on Your Chart",
        "body": (
            "The 21-period exponential moving average represents approximately one month of trading. "
            "It's the line that institutional traders use to manage positions. When price is above EMA21, "
            "the short-term trend is up and dip-buyers are active. When price crosses below EMA21, "
            "those same buyers become sellers.\n\n"
            "This platform uses EMA21 as the primary trend filter. No new entries when price is below EMA21. "
            "If price crosses below EMA21 in an open trade, that's the exit signal — the trend structure "
            "is broken. The EMA21 is also used as a dynamic trailing stop reference."
        ),
        "application": "exit_signals.py flags EMA21 crossunder as an EXIT NOW signal. pretrade_check.py requires price above EMA21.",
    },
    {
        "title": "Why Drawdown Management Matters More Than Picking Winners",
        "body": (
            "Here is a brutal mathematical fact: to recover from a 50% drawdown, you need a 100% gain. "
            "To recover from a 10% drawdown, you need only an 11% gain. Avoiding large drawdowns is "
            "more powerful than finding great winners.\n\n"
            "The platform's four-level drawdown system (NORMAL/CAUTION/DANGER/STOP_TRADING) automatically "
            "reduces position size as your account loses ground. This is the professional approach — "
            "size down when losing, size up when winning. Never add risk when you're already down."
        ),
        "application": "drawdown.py runs every morning in the brief. When alert_level is DANGER, your max risk per trade automatically halves.",
    },
    {
        "title": "Why Earnings Proximity Is a Risk Event",
        "body": (
            "Quarterly results can gap a stock 15-20% in either direction overnight. A perfect technical "
            "setup becomes irrelevant if the company reports a bad quarter — your stop cannot protect you "
            "from a gap below it. This is known as gap risk.\n\n"
            "Professional traders either close positions before earnings or hedge them. For a retail swing "
            "trader without hedging tools, the answer is simpler: don't enter a new swing trade within "
            "10 days of earnings. Wait for the results, then enter on the post-results setup."
        ),
        "application": "pretrade_check.py Check 4 flags earnings within 10 days. Within 5 days is an outright fail.",
    },
    {
        "title": "Why Sector Rotation Creates Opportunities",
        "body": (
            "Money flows between sectors based on the economic cycle, interest rates, and global events. "
            "When IT falls, banking may rise. When metals surge, FMCG may lag. This rotation is constant "
            "and creates predictable setups: the sector that was weak for 2-3 months and is now showing "
            "relative strength revival often provides the best swing entries.\n\n"
            "The breadth section shows which sector is leading today. Focus your opportunity scan on "
            "stocks within the leading sector — the institutional tailwind is already working for you."
        ),
        "application": "Section 5 (Market Breadth) shows strongest/weakest sector. Look for swing setups in the strongest sector first.",
    },
    {
        "title": "Why the First Pullback After a Breakout Is the Best Entry",
        "body": (
            "When a stock breaks out of a consolidation on high volume, the first buyers are aggressive. "
            "The price often overshoots the ideal entry. Within 2-5 days, it pulls back to test the "
            "breakout level. That pullback — to the former resistance that becomes support — is the "
            "low-risk, high-reward entry point.\n\n"
            "The setup: stock breaks above resistance on volume, you wait for pullback to EMA21 or the "
            "breakout level, RSI resets to 50-60, and you enter with stop below the base. This is the "
            "most reliable swing trade pattern and requires patience, not speed."
        ),
        "application": "opportunity_finder.py scans for stocks with recent breakout structure. Look for EMA21 retests at high volume.",
    },
    {
        "title": "Why You Need a Pre-Trade Checklist",
        "body": (
            "Aviation has a preflight checklist not because pilots are incompetent but because humans "
            "forget things when excited or under pressure. The same is true in trading — the excitement "
            "of a good-looking chart can make you forget to check earnings risk, or that you already "
            "have 4 open positions, or that the market is in a bear regime.\n\n"
            "A checklist forces deliberate thinking. It converts 'this looks great' into 'this meets "
            "10 specific criteria.' The difference between a disciplined trader and an impulsive one "
            "is not knowledge — it's the habit of following a process every time."
        ),
        "application": "Run python3 pretrade_check.py SYMBOL before every single entry. No exceptions.",
    },
    {
        "title": "Why Averaging Down on Losers Destroys Accounts",
        "body": (
            "When a stock falls after you buy, the temptation is to buy more — it's cheaper now. "
            "This feels rational but is a trap. The market is telling you the thesis was wrong. "
            "Averaging down increases your position size in a losing trade, and if the stock continues "
            "falling, your losses compound rapidly.\n\n"
            "Averaging down is how retail traders turn small losses into large ones. The rule is absolute: "
            "if you're down on a position, do not buy more. Close it if it hits your stop. Averaging down "
            "works occasionally and teaches the wrong lesson — the one time it fails, it can be catastrophic."
        ),
        "application": "The morning brief exit engine will tell you when to exit a loser. Trust the system, not the hope.",
    },
    {
        "title": "Why Booking Partial Profits Changes Your Psychology",
        "body": (
            "Holding a winner for the full move requires sitting through pullbacks of 5-10% while still "
            "in profit. Most traders cannot do this emotionally — they either exit too early or hold until "
            "the trade turns into a loss. Partial booking solves this.\n\n"
            "At T1 (1.5R), book 40% of your position. Now you have locked in a guaranteed profit and "
            "your remaining position is partially free. The psychological effect: you stop worrying about "
            "the trade. You can hold the rest through pullbacks because you already won. This is exactly "
            "how the platform is designed — 40% at T1, 40% at T2, trail the last 20%."
        ),
        "application": "exit_signals.py WATCH verdict with 'T1 reached' means book 40%, move stop to breakeven immediately.",
    },
    {
        "title": "Why Time Stops Matter — The Cost of Dead Capital",
        "body": (
            "A trade that goes sideways for 20 days at +1% is not a harmless situation — it has an "
            "opportunity cost. That capital could have been in a different setup earning 8-10% in the "
            "same period. Holding a stock that doesn't move is still a losing decision.\n\n"
            "The platform enforces a time stop: if a trade is held for more than 15 days with less than "
            "3% gain, it triggers an EXIT NOW signal. This frees capital for new opportunities and prevents "
            "the psychological trap of holding something 'just to get back to even.'"
        ),
        "application": "exit_signals.py 'Time stop' is a genuine exit signal — not optional. Free the capital and find a better trade.",
    },
    {
        "title": "Why the Morning Brief Routine Is Your Edge",
        "body": (
            "Professional traders do not trade from live screens reacting to every tick. They spend "
            "the first hour of each morning assessing what they already hold, what the market is doing, "
            "and what they plan to do — before the market opens. Then they execute their plan calmly.\n\n"
            "The morning brief is your institutional-grade routine. It answers every question before "
            "the opening bell: exit these positions, watch these, these sectors are leading, deploy "
            "X% of capital, max Y trades. You are not reacting — you are executing a pre-decided plan. "
            "That is the edge."
        ),
        "application": "Run python3 morning_brief.py every trading day before 9:15 AM. Never trade without it.",
    },
    {
        "title": "Why Fundamentals Matter Even in Swing Trading",
        "body": (
            "Swing trading is primarily technical — you're trading price patterns, momentum, and volume. "
            "But fundamentals act as a filter. A fundamentally strong company (high ROE, low debt, "
            "strong promoter holding) that has a technical buy signal is a higher-probability trade than "
            "the same technical signal in a fundamentally weak company.\n\n"
            "The reason: institutions hold fundamentally strong companies. When they dip, institutions buy "
            "more — creating the support levels swing traders rely on. In weak companies, there are no "
            "institutional buyers to cushion the fall. The platform scores fundamentals at 25/100 points."
        ),
        "application": "Holdings advisor shows fundamental note per stock. Prefer ADD signals in stocks with PE <40x and promoter >50%.",
    },
    {
        "title": "Why Your Stop Loss Must Be Set Before Entry",
        "body": (
            "A stop loss set after entry is not a stop loss — it is a hope. Before entering any trade, "
            "you must know exactly where you are wrong. If the stock reaches that level, your thesis is "
            "invalidated and you exit. No 'let me see how it closes.' No 'it might recover tomorrow.'\n\n"
            "The platform calculates stops using 1.5×ATR below entry (market noise cannot randomly "
            "hit this). The stop goes into the journal at trade entry. The exit engine monitors it "
            "every morning. This is not optional — it is the foundation of capital preservation."
        ),
        "application": "When using journal_cli.py add — enter stop_loss before completing the entry. Never leave it blank.",
    },
    {
        "title": "Why Patience Is the Rarest Skill in Trading",
        "body": (
            "The market offers good setups perhaps 2-4 times per month in your preferred style. "
            "The rest of the time, there is nothing to do — which feels unbearable. The urge to trade "
            "is not based on opportunity, it's based on boredom. Trades taken from boredom almost "
            "always lose because they don't meet your criteria.\n\n"
            "A screener is not a mandate to trade every stock it finds — it's a filter to help you find "
            "the opportunities worth waiting for. Not trading is a valid decision. 'I am waiting for a "
            "better entry' is a professional response. 'I am entering because I haven't traded in a week' "
            "is how accounts are destroyed."
        ),
        "application": "If morning_brief says SIDEWAYS regime or AVOID — don't trade. Run it again tomorrow. The market will still be there.",
    },
    {
        "title": "Why Journaling Every Trade Accelerates Learning",
        "body": (
            "You will make the same mistakes repeatedly until you see them in writing. A trading journal "
            "forces you to articulate why you entered, what you expected, and — most importantly — "
            "what actually happened and what you learned. Over 20-30 trades, patterns emerge: you exit "
            "winners too early, you hold losers too long, you overtrade in sideways markets.\n\n"
            "The platform's journal tracks setup_notes and lesson fields for every trade. Weekly review "
            "surfaces your biggest mistake each week. This feedback loop — enter, exit, review, learn — "
            "is how amateur traders become professionals over 12-24 months."
        ),
        "application": "After every closed trade: python3 journal_cli.py close <id> with a lesson note. No exceptions.",
    },
]


# ─────────────────────────────────────────────────────────────
# PUBLIC API
# ─────────────────────────────────────────────────────────────

def get_todays_lesson():
    """
    Returns today's concept dict (title, body, application).
    Rotates by day-of-year so it changes daily without repetition for 21 days.
    """
    idx = date.today().timetuple().tm_yday % len(CONCEPTS)
    return CONCEPTS[idx]


def print_lesson(lesson=None):
    if lesson is None:
        lesson = get_todays_lesson()

    W = 72
    print(f"\n{'─' * W}")
    print(f"  SECTION 9 — DAILY LEARNING")
    print(f"{'─' * W}")
    print(f"\n  Today's concept: {lesson['title']}\n")

    # Wrap body text at 68 chars
    for paragraph in lesson['body'].split('\n\n'):
        words = paragraph.split()
        line  = "  "
        for word in words:
            if len(line) + len(word) + 1 > 70:
                print(line)
                line = "  " + word + " "
            else:
                line += word + " "
        if line.strip():
            print(line)
        print()

    print(f"  Apply it today: {lesson['application']}")


# ─────────────────────────────────────────────────────────────
# ENTRY POINT
# ─────────────────────────────────────────────────────────────

if __name__ == '__main__':
    print_lesson()
    print()
