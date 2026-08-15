# langchain_nim.py — LangChain model adapter + grounded chains over NVIDIA NIM
#
# Architecture tier: SERVICE (orchestration only; no UI, no strategy logic)
#
#   deterministic Python facts
#         -> LangChain (this module: prompt + model + output parser)
#         -> NVIDIA NIM (the model; reasons, never computes)
#         -> structured, grounded response
#         -> deterministic Python output
#
# LangChain orchestrates. NIM reasons. Deterministic Python computes.
# No function here reads, writes, or influences any trading score, rank,
# threshold or decision. Every call is FAIL-SAFE: on any error (missing deps,
# missing key, network timeout, bad output) the helpers return None and the
# caller falls back to its deterministic path.

from __future__ import annotations

import logging
import os
from typing import Optional, Type, TypeVar

logger = logging.getLogger(__name__)

# Never emit traces/keys to LangSmith. Tracing only activates when this is
# "true" AND an API key is present; we force it off and defensively so.
os.environ.setdefault("LANGCHAIN_TRACING_V2", "false")
os.environ.setdefault("LANGCHAIN_TRACING", "false")

# The model, endpoint, key-reader and fail-fast timeout are OWNED by nvidia_nim.
# We reuse them so there is exactly ONE NIM client configuration in the repo.
import nvidia_nim

# ── Model providers: NIM (default) + GLM (optional) ─────────────────────────
# NIM is the DEFAULT provider. GLM (Zhipu / BigModel) is an OPTIONAL second
# provider that auto-activates only when credentials.GLM_KEY is present; NIM
# stays the default and every GLM path falls back to NIM on any issue. Both use
# the same OpenAI-compatible ChatOpenAI adapter (different base_url + key).
PROVIDER_NIM = "nim"
PROVIDER_GLM = "glm"
# Global default provider; override without code via env LC_MODEL_PROVIDER=glm
# (still requires a GLM key, else it falls back to NIM).
DEFAULT_PROVIDER = (os.environ.get("LC_MODEL_PROVIDER", "") or PROVIDER_NIM).strip().lower() or PROVIDER_NIM

# GLM / Zhipu BigModel — OpenAI-compatible endpoint + models (overridable in credentials).
GLM_BASE_URL = "https://open.bigmodel.cn/api/paas/v4/"
GLM_DEFAULT_CHAT_MODEL = "glm-4-plus"
GLM_FAST_CHAT_MODEL = "glm-4-flash"

# GLM models (esp. via OpenRouter) are HYBRID-REASONING. For grounded fact
# extraction we do NOT want chain-of-thought: reasoning tokens burn the max_tokens
# budget (-> empty `content`) and add multi-second latency that lets TLS-inspecting
# proxies drop the connection. Disable it by default; override with
# credentials.GLM_DISABLE_REASONING = False if you ever want reasoning on.
GLM_DISABLE_REASONING = True
# Small retry budget for GLM only (resilience to intermittent proxy TLS EOFs).
GLM_MAX_RETRIES = 2


def _get_glm_key() -> str:
    """Return credentials.GLM_KEY, or '' if absent (GLM is optional)."""
    try:
        import credentials as cr
        return (getattr(cr, "GLM_KEY", "") or "").strip()
    except Exception:
        return ""


def _glm_cfg():
    """GLM base URL + model ids, with optional overrides from credentials."""
    base, dflt, fast = GLM_BASE_URL, GLM_DEFAULT_CHAT_MODEL, GLM_FAST_CHAT_MODEL
    try:
        import credentials as cr
        base = (getattr(cr, "GLM_BASE_URL", "") or base)
        dflt = (getattr(cr, "GLM_DEFAULT_MODEL", "") or dflt)
        fast = (getattr(cr, "GLM_FAST_MODEL", "") or fast)
    except Exception:
        pass
    return base, dflt, fast


def _glm_client_kwargs() -> dict:
    """Extra ChatOpenAI kwargs for GLM: disable reasoning (grounded extraction
    doesn't need chain-of-thought) + a small retry budget. All overridable."""
    disable = GLM_DISABLE_REASONING
    try:
        import credentials as cr
        disable = bool(getattr(cr, "GLM_DISABLE_REASONING", disable))
    except Exception:
        pass
    kwargs: dict = {"max_retries": GLM_MAX_RETRIES}
    if disable:
        kwargs["extra_body"] = {"reasoning": {"enabled": False}}
    return kwargs


def resolve_provider(provider: Optional[str]) -> str:
    """Which provider to actually USE. NIM is default; GLM only when explicitly
    requested AND a GLM key exists, otherwise fall back to NIM."""
    p = (provider or DEFAULT_PROVIDER or PROVIDER_NIM).strip().lower()
    if p == PROVIDER_GLM and _get_glm_key():
        return PROVIDER_GLM
    return PROVIDER_NIM


def _provider_config(provider: str, fast: bool):
    """Return (base_url, api_key, model_id) for a provider, or None if unusable."""
    if provider == PROVIDER_GLM:
        key = _get_glm_key()
        if not key:
            return None
        base, dflt, fastm = _glm_cfg()
        return base, key, (fastm if fast else dflt)
    # NIM (default)
    try:
        key = nvidia_nim._get_key()
    except Exception:
        return None
    model_id = nvidia_nim.FAST_CHAT_MODEL if fast else nvidia_nim.DEFAULT_CHAT_MODEL
    return nvidia_nim._BASE_URL, key, model_id


# Grounding contract shared by every LangChain->NIM call in this module.
GROUNDING_SYSTEM = (
    "You are a careful analysis assistant embedded in a deterministic software "
    "system. You will be given a FACTS block that was computed by trusted Python "
    "code. Rules you must never break:\n"
    "1. Use ONLY the information in the FACTS block. Do not invent numbers, "
    "names, dates, file paths, metrics, or events that are not present.\n"
    "2. If the facts are insufficient to answer, say so plainly rather than "
    "guessing.\n"
    "3. Do not give financial advice, price targets, or buy/sell "
    "recommendations.\n"
    "4. You are explaining or summarising facts, never changing them. You have "
    "no authority over any score, ranking, threshold or decision.\n"
    "5. Be concise and specific. Prefer the exact identifiers from the facts."
)

_SchemaT = TypeVar("_SchemaT")

# Cache the cheap availability check per-provider (imports + key presence, no network).
_available_cache: dict = {}


def available(force: bool = False, provider: Optional[str] = None) -> bool:
    """
    True when the LangChain stack + the requested provider are usable: langchain
    -openai imports AND that provider's key is configured. Deliberately does NOT
    hit the network (cheap + deterministic + test-friendly); network failures are
    handled per-call by the fail-fast timeout in get_chat_model().

    provider=None checks DEFAULT_PROVIDER (NIM unless overridden). Note this checks
    the RAW provider (no fallback) so available("glm") answers "is GLM usable?".
    """
    p = (provider or DEFAULT_PROVIDER or PROVIDER_NIM).strip().lower()
    if p not in (PROVIDER_NIM, PROVIDER_GLM):
        p = PROVIDER_NIM
    if not force and p in _available_cache:
        return _available_cache[p]
    ok = True
    try:
        import langchain_openai  # noqa: F401
    except Exception as e:
        logger.debug("langchain-openai unavailable: %s", e)
        ok = False
    if ok and _provider_config(p, fast=False) is None:
        ok = False
    _available_cache[p] = ok
    return ok


def get_chat_model(
    fast: bool = False,
    temperature: float = 0.2,
    max_tokens: int = 512,
    timeout: Optional[float] = None,
    provider: Optional[str] = None,
):
    """
    Return a LangChain chat model (langchain_openai.ChatOpenAI) pointed at the
    resolved provider (NIM by default, GLM when requested + keyed), or None if
    unavailable. GLM requests fall back to NIM when GLM is not configured. Uses
    nvidia_nim's fail-fast timeout + zero retries so a cold endpoint degrades.
    """
    if timeout is None:
        timeout = nvidia_nim.DEFAULT_TIMEOUT
    resolved = resolve_provider(provider)
    cfg = _provider_config(resolved, fast)
    if cfg is None and resolved != PROVIDER_NIM:      # graceful fallback to NIM
        resolved, cfg = PROVIDER_NIM, _provider_config(PROVIDER_NIM, fast)
    if cfg is None:
        return None
    base_url, key, model_id = cfg
    # NIM: fail-fast (0 retries). GLM: reasoning off + small retry budget.
    provider_kwargs = _glm_client_kwargs() if resolved == PROVIDER_GLM else {
        "max_retries": nvidia_nim.DEFAULT_RETRIES}
    try:
        from langchain_openai import ChatOpenAI
        return ChatOpenAI(
            model=model_id,
            api_key=key,                 # stored as SecretStr — not printed in repr
            base_url=base_url,
            temperature=temperature,
            max_tokens=max_tokens,
            timeout=timeout,
            **provider_kwargs,
        )
    except Exception as e:
        logger.debug("ChatOpenAI construction failed (%s): %s", resolved, e)
        return None


def grounded_text(
    facts: str,
    instruction: str,
    fast: bool = True,
    max_tokens: int = 400,
    timeout: Optional[float] = None,
    provider: Optional[str] = None,
) -> Optional[str]:
    """
    Run a grounded free-text chain: (grounding system + facts + task) -> model ->
    plain text. Returns the stripped reply, or None on any failure.
    """
    model = get_chat_model(fast=fast, max_tokens=max_tokens, timeout=timeout, provider=provider)
    if model is None:
        return None
    try:
        from langchain_core.prompts import ChatPromptTemplate
        from langchain_core.output_parsers import StrOutputParser
        prompt = ChatPromptTemplate.from_messages([
            ("system", GROUNDING_SYSTEM),
            ("human", "FACTS (the only information you may use):\n{facts}\n\nTASK:\n{instruction}"),
        ])
        chain = prompt | model | StrOutputParser()
        out = chain.invoke({"facts": facts, "instruction": instruction})
        out = (out or "").strip()
        return out or None
    except Exception as e:
        logger.debug("grounded_text failed: %s", e)
        return None


def grounded_structured(
    facts: str,
    instruction: str,
    schema: Type[_SchemaT],
    fast: bool = False,
    max_tokens: int = 700,
    timeout: Optional[float] = None,
    provider: Optional[str] = None,
    temperature: float = 0.2,
) -> Optional[_SchemaT]:
    """
    Run a grounded structured chain: (grounding system + schema format
    instructions + facts + task) -> model -> parsed `schema` instance.

    `schema` is a pydantic BaseModel subclass. Uses PydanticOutputParser (model
    agnostic; does not require server-side function-calling), so it works across
    NIM and GLM models. Returns a validated `schema` instance, or None on any failure.

    `temperature` defaults to 0.2 (unchanged for existing callers); pass 0.0 for
    deterministic structured extraction where the same facts must yield the same
    answer every time.
    """
    model = get_chat_model(fast=fast, temperature=temperature, max_tokens=max_tokens,
                           timeout=timeout, provider=provider)
    if model is None:
        return None
    try:
        from langchain_core.prompts import ChatPromptTemplate
        from langchain_core.output_parsers import PydanticOutputParser
        parser = PydanticOutputParser(pydantic_object=schema)
        prompt = ChatPromptTemplate.from_messages([
            ("system", GROUNDING_SYSTEM + "\n\nReturn ONLY the requested "
                       "structured output.\n{format_instructions}"),
            ("human", "FACTS (the only information you may use):\n{facts}\n\nTASK:\n{instruction}"),
        ]).partial(format_instructions=parser.get_format_instructions())
        chain = prompt | model | parser
        return chain.invoke({"facts": facts, "instruction": instruction})
    except Exception as e:
        logger.debug("grounded_structured failed: %s", e)
        return None
