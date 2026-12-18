"""Configurable LLM provider adapter (OpenAI-compatible HTTP via httpx).

No key is configured by default: the agent then runs in grounded_fallback
mode and says so. When LLM_PROVIDER/LLM_API_KEY/LLM_MODEL are set, the LLM
only rephrases the grounded answer built from tool results — it never
supplies numbers of its own. Any failure falls back to the grounded text.
"""
import logging

import httpx

from app.core.config import settings

log = logging.getLogger("hisabai.ai.llm")


def llm_configured() -> bool:
    return bool(settings.llm_provider and settings.llm_api_key
                and settings.llm_model)


def rephrase(*, grounded_answer: str, language: str) -> str | None:
    if not llm_configured():
        return None
    try:
        resp = httpx.post(
            f"{settings.llm_base_url.rstrip('/')}/chat/completions",
            headers={"Authorization": f"Bearer {settings.llm_api_key}"},
            json={
                "model": settings.llm_model,
                "temperature": 0,
                "messages": [
                    {"role": "system", "content":
                     "Rephrase the grounded answer using only its facts. "
                     "Preserve every customer, invoice, amount and date "
                     "exactly. Do not add facts. Reply in language: "
                     f"{language}."},
                    {"role": "user", "content":
                     grounded_answer},
                ],
            }, timeout=45)
        resp.raise_for_status()
        text = resp.json()["choices"][0]["message"]["content"].strip()
        return text or None
    except httpx.TimeoutException as exc:
        log.warning("LLM request timed out (%s); using grounded answer.",
                    type(exc).__name__)
        return None
    except httpx.HTTPStatusError as exc:
        log.warning("LLM provider returned HTTP %s; using grounded answer.",
                    exc.response.status_code)
        return None
    except (httpx.RequestError, ValueError, KeyError, IndexError,
            TypeError, AttributeError) as exc:
        log.warning("LLM rephrase failed (%s); using grounded answer.",
                    type(exc).__name__)
        return None
