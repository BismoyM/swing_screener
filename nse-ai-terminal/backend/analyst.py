"""
NSE Terminal Analyst — a grounded, deterministic research assistant.

This powers the "Chat with Terminal Analyst" experience. It is intentionally
NOT wired to any external LLM: like the rest of this terminal it runs with zero
external services and never fabricates data. It answers questions about:

  • the terminal's workflow and pages,
  • evidence boundaries (what is real vs simulated),
  • backend readiness (snapshot vs live Python API), and
  • the human-approval / risk rules that gate every action.

Grounding guarantees (mirrors the on-screen safety copy):
  • It will not invent prices, scores, signals, or research evidence.
  • It will not execute trades.
  • Human sign-off remains mandatory before any capital is committed.

All answers are grounded in this terminal's own architecture and the
`swing_screener` platform it wraps — never in made-up market data.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

DISCLAIMER = (
    "Decision-support only — not financial advice. The analyst will not invent "
    "prices, scores, signals, or research evidence, and will not execute trades. "
    "Human sign-off remains mandatory."
)

CAPABILITIES = [
    "Explain the terminal workflow and what each tab is for",
    "Clarify evidence boundaries — what is real vs simulated (DEMO DATA)",
    "Report backend readiness and how to connect the private Python API",
    "Summarise the risk rules and human sign-off gates that govern every action",
    "Describe the strategy stack (VIVEK primary · CONFLUENCE · OUR shadow · Kronos)",
]

SAFETY = [
    "Will not invent prices, scores, signals, or research evidence",
    "Will not place, modify, or execute any trade",
    "Every actionable decision requires explicit human sign-off",
]

SUGGESTIONS = [
    "How does the terminal workflow work end to end?",
    "Is the data real or simulated right now?",
    "How do I connect my Python API / backend?",
    "What are the risk rules and sign-off requirements?",
    "Explain VIVEK primary, CONFLUENCE and OUR shadow.",
    "What does the Radar tab actually claim?",
]

# ── Knowledge base ───────────────────────────────────────────────────────────
# Each topic is grounded in the actual terminal architecture / swing_screener
# modules. `keywords` are lower-cased tokens used for lightweight intent scoring.
_TOPICS: List[Dict[str, Any]] = [
    {
        "id": "overview",
        "keywords": ["what is this", "what is the terminal", "overview", "about",
                     "who are you", "what can you do", "help", "what are you",
                     "terminal analyst", "purpose"],
        "title": "What this terminal is",
        "answer": (
            "This is the NSE AI Trading Terminal — a Bloomberg/TradingView-style "
            "decision-support cockpit for NSE swing trading. It surfaces regime, "
            "breadth, a scored screener, entry zones, portfolio risk, paper-trading "
            "and research — but it is decision-support only: a human must sign off "
            "before any capital is committed. I'm the Terminal Analyst; I explain "
            "how the terminal works and where its evidence comes from. I don't give "
            "buy/sell calls and I don't invent numbers."
        ),
        "citations": [
            {"label": "Home / Overview tab", "ref": "GET /api/home"},
            {"label": "README — Pages", "ref": "nse-ai-terminal/README.md"},
        ],
    },
    {
        "id": "workflow",
        "keywords": ["workflow", "how to use", "how do i use", "end to end",
                     "steps", "process", "flow", "get started", "where do i start",
                     "daily routine", "how does it work"],
        "title": "End-to-end workflow",
        "answer": (
            "A typical session flows top-down through the sidebar:\n"
            "1. Market — read the regime score, breadth and India VIX to gauge whether "
            "to deploy capital at all.\n"
            "2. Screener — scan the 36-stock universe; sort by score and look for the "
            "'OUR EDGE' signals.\n"
            "3. Entry — only names with confirmed entry zones, sized by regime, graduate "
            "here (Ready / Wait / Watch).\n"
            "4. Stock Workspace — inspect the chart, score breakdown, trade plan and "
            "checklist for a single name.\n"
            "5. Portfolio / Paper Trading — track holdings, risk map and simulated fills.\n"
            "6. Alerts / System — exit/entry/risk notifications and service health.\n"
            "Nothing auto-executes: the terminal proposes, you dispose."
        ),
        "citations": [
            {"label": "Market → Screener → Entry", "ref": "sidebar order"},
            {"label": "Entry tab", "ref": "GET /api/entry"},
        ],
    },
    {
        "id": "evidence",
        "keywords": ["real or simulated", "demo data", "is the data real", "fake",
                     "simulated", "evidence", "grounded", "made up", "accurate",
                     "trust the data", "where does the data come from", "data source"],
        "title": "Evidence boundaries — real vs simulated",
        "answer": (
            "Out of the box every figure is deterministic DEMO DATA — reproducible "
            "simulated values so the UI is fully explorable with no external services. "
            "When the private Python API (the swing_screener platform) is reachable, the "
            "backend serves real, dynamic values instead and gracefully falls back to the "
            "baked snapshot on any failure. The header pill and the 'Backend "
            "connected/not connected' status tell you which mode you're in. I never "
            "fabricate prices or scores: if the backend isn't connected, live values are "
            "simply unavailable until you wire it up."
        ),
        "citations": [
            {"label": "_live_or() graceful fallback", "ref": "backend/server.py"},
            {"label": "Config / live status", "ref": "GET /api/config"},
        ],
    },
    {
        "id": "backend",
        "keywords": ["connect", "backend", "python api", "not connected", "wire up",
                     "live data", "go live", "connect my python api", "hook up",
                     "enable live", "integration"],
        "title": "Backend readiness & connecting the Python API",
        "answer": (
            "'Backend not connected' means the terminal is serving the baked snapshot, "
            "not your live engine. To go live, run the FastAPI backend (uvicorn on "
            ":8001) with access to the swing_screener modules; the live_bridge layer "
            "then calls the real opportunity_finder, regime, capital, portfolio, journal, "
            "paper_engine and research code. Set LIVE/VITE_BACKEND_URL appropriately and "
            "the endpoints switch from demo_data.* to live.* automatically via _live_or(). "
            "No live prices, scores or AI evidence appear until that private endpoint is "
            "connected — by design."
        ),
        "citations": [
            {"label": "live_bridge status", "ref": "GET /api/config → live_enabled"},
            {"label": "Backend setup", "ref": "README — Getting started"},
        ],
    },
    {
        "id": "safety",
        "keywords": ["safety", "human", "sign off", "signoff", "approval", "execute",
                     "auto trade", "automatic", "guardrails", "mandatory", "who decides",
                     "human decision", "boundaries"],
        "title": "Human-approval & safety model",
        "answer": (
            "Three hard rules govern everything here: (1) no fabricated financial data — "
            "the analyst and the screens never invent prices, scores, signals or evidence; "
            "(2) no automatic execution — there is a strict backend/adapter boundary and "
            "nothing places orders on your behalf; (3) human sign-off is mandatory before "
            "any capital is committed. High-conviction research candidates are explicitly "
            "queued for human review (see the Research Agent sign-off queue) rather than "
            "acted on automatically."
        ),
        "citations": [
            {"label": "Human sign-off queue", "ref": "Research Agent tab"},
            {"label": "Safety banner", "ref": "sidebar footer"},
        ],
    },
    {
        "id": "risk_rules",
        "keywords": ["risk", "capital", "position size", "how much", "max positions",
                     "stop", "atr", "1%", "rules", "sizing", "allocation", "money management"],
        "title": "Risk rules",
        "answer": (
            "The platform is tuned to a fixed, conservative risk frame: ₹3,00,000 total "
            "capital, a maximum of 5 concurrent positions, and 1% risk per trade "
            "(≈₹3,000 max loss per idea). Stops are ATR-based (entry − 1.5×ATR) and the "
            "screener's minimum qualifying score is 50. Position size follows from the "
            "stop distance and that 1% risk budget — never from a hunch. These are "
            "configuration constants, not suggestions I can override."
        ),
        "citations": [
            {"label": "config constants", "ref": "swing_screener/config.py"},
            {"label": "Capital allocation", "ref": "decision_engine.get_capital_allocation"},
        ],
    },
    {
        "id": "regime",
        "keywords": ["regime", "market", "vix", "breadth", "bull", "bear", "sideways",
                     "deploy", "sector rotation", "nifty", "how is the market"],
        "title": "Market regime & breadth",
        "answer": (
            "The Market tab computes a regime state (BULL / SIDEWAYS / BEAR) with a 0–100 "
            "score from trend, India VIX and breadth, and it drives how much capital the "
            "platform is willing to deploy. Breadth aggregates sector returns into a "
            "positive-sectors ratio. I can explain what the numbers mean, but the live "
            "values themselves come from the Market/Strategy endpoints — read them there "
            "rather than from me, so nothing is second-guessed or invented."
        ),
        "citations": [
            {"label": "Market tab", "ref": "GET /api/market"},
            {"label": "regime + breadth", "ref": "swing_screener/regime.py · breadth.py"},
        ],
    },
    {
        "id": "screener",
        "keywords": ["screener", "score", "our edge", "universe", "scan", "ranking",
                     "36 stock", "opportunity", "filter", "shortlist"],
        "title": "Screener & scoring",
        "answer": (
            "The Screener ranks the tradable universe by a composite technical score "
            "(momentum, trend, ADX/RSI, volume, pattern). Names carrying the 'OUR EDGE' "
            "tag are where the in-house model sees confluence. A score ≥ 50 qualifies; "
            "higher just means more boxes ticked, not a guarantee. Treat it as a "
            "shortlisting aid — every candidate still has to clear the Entry zone and your "
            "own sign-off."
        ),
        "citations": [
            {"label": "Screener tab", "ref": "GET /api/screener"},
            {"label": "scoring", "ref": "swing_screener/opportunity_finder.py · screener.py"},
        ],
    },
    {
        "id": "entry",
        "keywords": ["entry", "entry zone", "ready", "wait", "watch", "confirmed entry",
                     "when to enter", "entry ready", "zone"],
        "title": "Entry zones",
        "answer": (
            "The Entry tab only shows names with a confirmed entry set-up, bucketed as "
            "Ready (actionable zone now), Wait (needs a trigger) and Watch (on the radar). "
            "Each card carries the zone band, stop, first target, R:R and confidence — all "
            "sized by the current regime. It answers 'is the set-up confirmed and how "
            "large', not 'should you buy'. The Refresh control re-pulls the latest "
            "confirmation from the backend."
        ),
        "citations": [
            {"label": "Entry tab", "ref": "GET /api/entry"},
            {"label": "entry confirmation", "ref": "swing_screener/entry_report.py"},
        ],
    },
    {
        "id": "strategy",
        "keywords": ["strategy", "vivek", "confluence", "our shadow", "kronos",
                     "strategy decision", "primary", "discoveries", "shadow"],
        "title": "Strategy stack (VIVEK · CONFLUENCE · OUR · Kronos)",
        "answer": (
            "The Strategy Decision panel layers four views: VIVEK PRIMARY is the "
            "actionable golden-cross engine (only its CONFIRMED_BUY is a real signal); "
            "CONFLUENCE are names both VIVEK and the in-house 'OUR' model agree on; OUR "
            "SHADOW is research-only context that never creates a buy; and 🤖 KRONOS "
            "DISCOVERIES are forecast-model curiosities that are discovery-only — they "
            "never create a buy and never move any score. The panel also shows the run "
            "timestamp, symbol count and whether the underlying data is Fresh or Stale."
        ),
        "citations": [
            {"label": "Strategy Decision tab", "ref": "GET /api/strategy-center"},
            {"label": "phase 9 morning section", "ref": "swing_screener/phase9_morning_section.py"},
        ],
    },
    {
        "id": "radar",
        "keywords": ["radar", "multibagger", "transformation", "themes", "case studies",
                     "watchlist", "discovery"],
        "title": "Radar — multibagger watchlist",
        "answer": (
            "The Radar is explicitly RESEARCH ONLY — NOT a buy recommendation. It ranks "
            "companies that may be undergoing business transformations by transformation "
            "strength; it is not a promise of multibagger returns and its data may be "
            "incomplete or delayed. VIVEK/OUR signals shown there are read-only context. "
            "Use it to source ideas for deeper diligence, not to size positions."
        ),
        "citations": [
            {"label": "Radar tab", "ref": "GET /api/radar"},
            {"label": "research disclaimer", "ref": "Radar page banner"},
        ],
    },
    {
        "id": "paper",
        "keywords": ["paper", "paper trading", "kill switch", "killswitch", "equity curve",
                     "simulated", "positions", "fills"],
        "title": "Paper trading & kill-switch",
        "answer": (
            "Paper Trading runs the strategy against simulated fills so you can pressure-"
            "test it with no capital at risk — equity curve, open positions and a live "
            "signal feed. The kill-switch lets a human halt new paper entries instantly. "
            "It is a sandbox: nothing here touches a broker, and going from paper to real "
            "still requires your explicit sign-off."
        ),
        "citations": [
            {"label": "Paper Trading tab", "ref": "GET /api/paper-trading"},
            {"label": "kill switch", "ref": "POST /api/killswitch/toggle"},
        ],
    },
    {
        "id": "portfolio",
        "keywords": ["portfolio", "holdings", "exit", "exit signal", "risk map",
                     "allocation", "diversification", "heat", "concentration"],
        "title": "Portfolio & exits",
        "answer": (
            "The Portfolio tab shows current holdings, sector allocation and a risk map "
            "(portfolio heat, diversification, cash %, concentration). Exit context comes "
            "from the exit-signals engine, which tags each open trade EXIT NOW / WATCH / "
            "HOLD with reasons. As always these are advisories for you to action, not "
            "automatic exits."
        ),
        "citations": [
            {"label": "Portfolio tab", "ref": "GET /api/portfolio"},
            {"label": "exits", "ref": "swing_screener/exit_signals.py · holdings_advisor.py"},
        ],
    },
    {
        "id": "research_agent",
        "keywords": ["research agent", "thesis", "ts score", "conviction", "sign off queue",
                     "profiles", "diligence", "evidence quality"],
        "title": "Research Agent & thesis scoring",
        "answer": (
            "The Research Agent scores each candidate's investment thesis (a TS score from "
            "structured YES/UNKNOWN/NO checks with evidence quality tags) and routes "
            "high-conviction names into a human sign-off queue. Approvals/rejections are "
            "recorded and shared with the Streamlit dashboard. It is a diligence aid: it "
            "cites sources and flags thin evidence rather than declaring a verdict for you."
        ),
        "citations": [
            {"label": "Research Agent tab", "ref": "GET /api/research-agent/profiles"},
            {"label": "sign-off log", "ref": "data/research_signoff.json"},
        ],
    },
    {
        "id": "architecture",
        "keywords": ["architecture", "how is it built", "stack", "tiers", "modules",
                     "swing screener", "codebase", "repo", "design", "tech"],
        "title": "Architecture",
        "answer": (
            "Frontend is React 18 (Vite, Tailwind, React Query); backend is FastAPI "
            "serving either deterministic demo data or, when connected, the swing_screener "
            "Python platform. That platform is a strict four-tier design with downward-only "
            "imports: Presentation (dashboard/automate) → Decision (decision_engine, "
            "plan_engine, entry/eod/weekly reports) → Analysis (opportunity_finder, "
            "exit_signals, breadth, screener) → Data (journal, fetch, regime, technical, "
            "drawdown, ipo). The terminal is a thin, safe presentation shell over that core."
        ),
        "citations": [
            {"label": "4-tier architecture", "ref": "swing_screener/AGENTS.md"},
            {"label": "live bridge", "ref": "backend/live_bridge.py"},
        ],
    },
]

# ── Refusal handling ─────────────────────────────────────────────────────────
# Requests that would require inventing market data or executing trades are
# declined on principle — this is the core grounding guarantee.
_REFUSE_PATTERNS = [
    (r"\b(should i|shall i|do i|can i|would you)\s+(buy|sell|short|enter|exit|book)\b",
     "recommendation"),
    (r"\b(buy|sell|short|book profit|book loss|square off|place|execute|order)\b.*"
     r"\b(now|order|shares?|qty|quantity|lots?|for me|it|this)\b", "execution"),
    (r"\b(price\s*target|target\s*price|tp\b|entry\s*price|stop\s*loss\s*price)\b",
     "price"),
    (r"\b(what|where|how high|how low)\s+will\s+\w+\s+(go|reach|hit|be|move|trade)\b",
     "prediction"),
    (r"\b(will|is|are|would|does|gonna|going to)\b[\w\s]{0,24}\b(go up|go down|rise|fall|"
     r"crash|rally|double|soar|tank|moon|surge|plunge|jump|drop)\b", "prediction"),
    (r"\b(going to|gonna)\s+(rise|fall|crash|rally|double|soar|tank|moon|surge|plunge|"
     r"jump|drop|go up|go down|reach|hit)\b", "prediction"),
    (r"\b(guarantee|guaranteed|sure shot|sure-shot|multibagger tip|hot tip|jackpot)\b",
     "guarantee"),
    (r"\b(how much (will|can) i (make|earn|profit)|when should i (buy|sell))\b",
     "recommendation"),
    (r"\bplace (an? )?(order|trade)\b", "execution"),
]

_REFUSAL_REPLIES = {
    "recommendation": (
        "I can't tell you whether to buy or sell a specific name — that's a human "
        "decision the terminal deliberately reserves for you. What I can do is explain "
        "the set-up: check the Screener score and 'OUR EDGE' tag, confirm the Entry zone "
        "(Ready/Wait/Watch), size it against the 1% risk rule, and take it to sign-off."
    ),
    "execution": (
        "I don't and can't place, modify, or execute any trade — there is a hard "
        "backend/adapter boundary and no auto-execution anywhere in this terminal. "
        "Order placement stays with you and your broker after explicit sign-off."
    ),
    "price": (
        "I won't invent a price target, entry or stop figure. Those come from the live "
        "engine (Entry tab / Stock Workspace) when the backend is connected, and are "
        "ATR-based rather than guessed. I can explain how the levels are derived, not "
        "fabricate a number."
    ),
    "prediction": (
        "I don't forecast where a stock will go — I won't invent signals or outcomes. "
        "The terminal surfaces regime, scores and research evidence to inform your "
        "judgement; the call, and the risk, remain yours."
    ),
    "guarantee": (
        "There are no guarantees or 'tips' here. Even the Radar is explicitly research-"
        "only, not a buy recommendation, and past transformation strength is not a promise "
        "of returns. Treat everything as decision-support requiring your own diligence."
    ),
}

# --- Conversational handling (greetings / small-talk / acknowledgements) ---------
# These keep the analyst friendly without ever fabricating market data. They are only
# consulted AFTER a real topic fails to match, so "hi, how does entry work?" still
# answers the Entry topic rather than just greeting.
_GREETING_WORDS = {
    "hi", "hii", "hey", "heyy", "hello", "helloo", "hiya", "heya", "yo", "yoo",
    "sup", "wassup", "whatsup", "hola", "howdy", "namaste", "namaskar",
    "greetings", "gm", "hi there", "hey there", "hello there", "hi analyst",
    "hello analyst", "hi team", "hey team", "hi bot",
}
_GREETING_PREFIXES = ("good morning", "good afternoon", "good evening", "good day")

_SMALLTALK_RE = re.compile(
    r"^(?:how\s*(?:'?s|is|are|r)\s*(?:it\s*going|you|u|things|everything|ya)"
    r"|what'?s\s*up|how\s*do\s*you\s*do|how\s*have\s*you\s*been)"
    r"[\s,.!?]*$"
)
_THANKS_RE = re.compile(
    r"^(?:thank(?:s|\s*you)?|thanx|thnx|thx|ty|tysm|cheers|"
    r"appreciate(?:\s*it)?|much\s*appreciated|got\s*it|understood|"
    r"ok(?:ay)?|k+|cool|nice|great|awesome|perfect|"
    r"makes\s*sense|that\s*helps|helpful)"
    r"[\s,.!?]*$"
)

_GREETING_REPLY = (
    "Hi — I'm the NSE Terminal Analyst, a grounded assistant for this terminal. "
    "I can walk you through the workflow (Market -> Screener -> Entry -> Strategy -> "
    "sign-off), explain whether the data is live or a snapshot and how to connect the "
    "Python backend, and lay out the risk and human-approval rules. I won't invent "
    "prices, scores or signals, and I don't place trades. What would you like to start with?"
)
_SMALLTALK_REPLY = (
    "Running and grounded, thanks. I stick to what this terminal can source — the "
    "workflow, evidence boundaries, backend readiness and the sign-off rules. Ask me any "
    "of those and I'll point you to exactly where it lives in the app."
)
_THANKS_REPLY = (
    "Glad it helped. Ask anytime about the workflow, the Screener/Entry/Strategy tabs, "
    "backend readiness, or the risk rules — and remember the final call always stays with you."
)


def _normalise(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip().lower())


def _refusal(msg: str) -> Optional[str]:
    for pattern, kind in _REFUSE_PATTERNS:
        if re.search(pattern, msg):
            return kind
    return None


def _greeting(msg: str) -> bool:
    """True when the whole message is essentially a greeting (not a real question)."""
    bare = re.sub(r"[^\w\s']", "", msg).strip()
    bare = re.sub(r"(.)\1{2,}", r"\1", bare)  # 'hiiii' -> 'hi', 'heyyy' -> 'hey'
    if bare in _GREETING_WORDS:
        return True
    return any(bare == p or bare.startswith(p + " ") for p in _GREETING_PREFIXES)


def _score_topic(msg: str, topic: Dict[str, Any]) -> int:
    score = 0
    for kw in topic["keywords"]:
        if kw in msg:
            # Longer, multi-word keyword hits are stronger intent signals.
            score += 2 + kw.count(" ")
    return score


def _match(msg: str) -> Optional[Dict[str, Any]]:
    best = None
    best_score = 0
    for topic in _TOPICS:
        s = _score_topic(msg, topic)
        if s > best_score:
            best, best_score = topic, s
    return best if best_score > 0 else None


def _backend_state() -> Dict[str, Any]:
    """Report whether the live Python backend is connected, without ever failing."""
    try:
        import live_bridge as live  # local import: keeps analyst importable standalone
        st = live.status() or {}
        connected = bool(st.get("live_enabled"))
    except Exception:  # noqa: BLE001 — status must degrade gracefully
        connected = False
    return {
        "connected": connected,
        "label": "Backend connected" if connected else "Backend not connected",
        "mode": "live" if connected else "snapshot",
    }


def intro() -> Dict[str, Any]:
    """Static intro payload for the analyst landing card."""
    return {
        "title": "NSE Terminal Analyst",
        "subtitle": "AI Research Agent",
        "description": (
            "A grounded assistant for explaining the terminal workflow, evidence "
            "boundaries, backend readiness, and human approval requirements."
        ),
        "capabilities": CAPABILITIES,
        "safety": SAFETY,
        "suggestions": SUGGESTIONS,
        "backend": _backend_state(),
        "disclaimer": DISCLAIMER,
        "banner": (
            "The analyst will not invent prices, scores, signals, or research "
            "evidence. It will not execute trades. Human sign-off remains mandatory."
        ),
        "source": "grounded",
    }


def answer(message: str, history: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    """Return a grounded reply to a user message.

    The response is deterministic and never contains fabricated market data. Each
    reply carries citations (which tab/module it is grounded in), the resolved
    category, and follow-up suggestions.
    """
    msg = _normalise(message)
    backend = _backend_state()
    base = {
        "backend": backend,
        "disclaimer": DISCLAIMER,
        "suggestions": SUGGESTIONS,
    }

    if not msg:
        return {
            **base,
            "reply": (
                "Ask me about how the terminal works, whether the data is real or "
                "simulated, how to connect your Python backend, the risk and sign-off "
                "rules, or the strategy stack."
            ),
            "citations": [],
            "refused": False,
            "category": "empty",
        }

    # Grounding guarantee first: decline anything that needs invented data/execution.
    kind = _refusal(msg)
    if kind:
        return {
            **base,
            "reply": _REFUSAL_REPLIES[kind],
            "citations": [{"label": "Human sign-off model", "ref": "sidebar footer · Research Agent"}],
            "refused": True,
            "category": "refusal:" + kind,
        }

    topic = _match(msg)
    if topic is not None:
        return {
            **base,
            "reply": topic["answer"],
            "citations": topic.get("citations", []),
            "refused": False,
            "category": topic["id"],
            "title": topic["title"],
        }

    # No grounded topic matched. Handle friendly conversation before the fallback so a
    # bare "hi" / "thanks" doesn't dead-end on the scope message.
    if _greeting(msg):
        return {
            **base,
            "reply": _GREETING_REPLY,
            "citations": [{"label": "Terminal workflow", "ref": "Sidebar · Home -> Strategy Decision"}],
            "refused": False,
            "category": "greeting",
        }
    if _SMALLTALK_RE.match(msg):
        return {
            **base,
            "reply": _SMALLTALK_REPLY,
            "citations": [],
            "refused": False,
            "category": "smalltalk",
        }
    if _THANKS_RE.match(msg):
        return {
            **base,
            "reply": _THANKS_REPLY,
            "citations": [],
            "refused": False,
            "category": "ack",
        }

    return {
        **base,
        "reply": (
            "I'm scoped to this NSE terminal — its workflow, the Screener/Entry/Strategy "
            "tabs, evidence boundaries, backend readiness and the human-approval rules. I "
            "couldn't map that to a topic I can ground (things like other exchanges, "
            "commodities, or live quotes aren't something I can source here). Try asking "
            "how the workflow runs, how to connect the backend, or what the risk rules are "
            "— I won't guess at data I can't source."
        ),
        "citations": [],
        "refused": False,
        "category": "unknown",
    }
