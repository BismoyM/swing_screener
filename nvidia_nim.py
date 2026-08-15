# nvidia_nim.py — NVIDIA NIM AI client (OpenAI-compatible)
#
# Endpoint: https://integrate.api.nvidia.com/v1
# Key stored in credentials.NVIDIA_NIM_KEY
#
# Usage:
#   from nvidia_nim import chat, embed, list_models
#   reply = chat("Summarise this stock signal: ...")
#   vectors = embed(["RELIANCE revenue grew 34%", "margins expanding"])
#
# Architecture tier: SERVICE (no UI, no strategy logic)

from __future__ import annotations

import logging
from typing import List, Optional

logger = logging.getLogger(__name__)

_BASE_URL = "https://integrate.api.nvidia.com/v1"

# Default models — change here to switch globally
DEFAULT_CHAT_MODEL  = "meta/llama-3.3-70b-instruct"
DEFAULT_EMBED_MODEL = "nvidia/nv-embed-v1"
FAST_CHAT_MODEL     = "meta/llama-3.1-8b-instruct"

# Fail fast so callers (e.g. the daily pipeline / morning brief) never hang on a
# cold or queued endpoint — on timeout they fall back to templated text.
DEFAULT_TIMEOUT = 25.0   # seconds per request
DEFAULT_RETRIES = 0


def _get_key() -> str:
    try:
        import credentials as cr
        key = getattr(cr, "NVIDIA_NIM_KEY", "")
        if not key:
            raise ValueError("NVIDIA_NIM_KEY is empty in credentials.py")
        return key
    except ImportError:
        raise RuntimeError("credentials.py not found — add NVIDIA_NIM_KEY")


def _client(timeout: float = DEFAULT_TIMEOUT):
    """Return an openai.OpenAI client pointed at NVIDIA NIM (fail-fast timeout)."""
    from openai import OpenAI
    return OpenAI(api_key=_get_key(), base_url=_BASE_URL,
                  timeout=timeout, max_retries=DEFAULT_RETRIES)


def chat(
    prompt: str,
    system: str = "You are a helpful financial research assistant.",
    model: str = DEFAULT_CHAT_MODEL,
    max_tokens: int = 512,
    temperature: float = 0.3,
) -> str:
    """
    Single-turn chat. Returns the reply text, or raises on failure.

    Args:
        prompt:      User message
        system:      System instruction
        model:       NIM model ID (default: llama-3.3-70b-instruct)
        max_tokens:  Max reply length
        temperature: 0.0 = deterministic, 1.0 = creative

    Returns:
        Reply string
    """
    client = _client()
    resp = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": system},
            {"role": "user",   "content": prompt},
        ],
        max_tokens=max_tokens,
        temperature=temperature,
    )
    return resp.choices[0].message.content.strip()


def chat_fast(prompt: str, **kwargs) -> str:
    """chat() with the 8B model — faster, cheaper, good for short tasks."""
    return chat(prompt, model=FAST_CHAT_MODEL, **kwargs)


def embed(texts: List[str], model: str = DEFAULT_EMBED_MODEL) -> List[List[float]]:
    """
    Embed a list of strings. Returns list of float vectors.

    Args:
        texts: List of strings to embed (max ~512 tokens each)
        model: NIM embedding model ID

    Returns:
        List of embedding vectors (one per input string)
    """
    client = _client()
    resp = client.embeddings.create(
        model=model,
        input=texts,
        encoding_format="float",
    )
    return [item.embedding for item in sorted(resp.data, key=lambda x: x.index)]


def list_models() -> List[str]:
    """Return all available NIM model IDs."""
    client = _client()
    resp = client.models.list()
    return sorted(m.id for m in resp.data)


def is_available() -> bool:
    """Return True if NVIDIA NIM key is configured and reachable."""
    try:
        _get_key()
        list_models()
        return True
    except Exception as e:
        logger.debug("NVIDIA NIM not available: %s", e)
        return False
