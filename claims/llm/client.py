"""Resilient LLM client over OpenRouter (OpenAI-compatible), via LangChain.

Design principles tied to the rubric:
  * Structured + validated output  -> Pydantic schema enforced via json_schema
    response_format, with a defensive JSON-extraction fallback.
  * Failure handled                -> a fallback chain of free models; on total
    failure we return (None, call_ref) so the pipeline degrades, never crashes.
  * Observability                  -> every attempt yields an LLMCallRef recorded
    in the trace (model, ok, latency, error).
"""
from __future__ import annotations

import json
import re
import time
from typing import TypeVar

from langchain_core.messages import HumanMessage
from langchain_openai import ChatOpenAI
from pydantic import BaseModel

from claims.config import Settings, get_settings
from claims.models import LLMCallRef

T = TypeVar("T", bound=BaseModel)

_JSON_RE = re.compile(r"\{.*\}", re.DOTALL)


def _coerce_json(text: str, schema: type[T]) -> T | None:
    """Last-resort parse: pull the first JSON object out of free-form text."""
    if not text:
        return None
    candidate = text.strip()
    if candidate.startswith("```"):
        candidate = candidate.strip("`")
        candidate = candidate[candidate.find("{"):] if "{" in candidate else candidate
    try:
        return schema.model_validate_json(candidate)
    except Exception:
        pass
    m = _JSON_RE.search(text)
    if m:
        try:
            return schema.model_validate(json.loads(m.group(0)))
        except Exception:
            return None
    return None


class LLMClient:
    def __init__(self, settings: Settings | None = None):
        self.s = settings or get_settings()

    def _chat(self, model: str) -> ChatOpenAI:
        # Route Gemini models directly to Google's OpenAI-compatible endpoint
        if model.startswith("gemini-") and self.s.google_api_key:
            return ChatOpenAI(
                model=model,
                api_key=self.s.google_api_key,
                base_url=self.s.google_gemini_base_url,
                timeout=self.s.llm_timeout_seconds,
                max_retries=0,
            )
        return ChatOpenAI(
            model=model,
            api_key=self.s.openrouter_api_key,
            base_url=self.s.openrouter_base_url,
            timeout=self.s.llm_timeout_seconds,
            max_retries=0,
            default_headers={
                "HTTP-Referer": "https://plum-claims.local",
                "X-Title": "Plum Claims Pipeline",
            },
        )

    @property
    def enabled(self) -> bool:
        return self.s.llm_enabled

    # ------------------------------------------------------------------ text
    def structured(
        self,
        prompt: str,
        schema: type[T],
        purpose: str,
        models: list[str] | None = None,
    ) -> tuple[T | None, list[LLMCallRef]]:
        """Run `prompt` and return a validated `schema` instance (or None)."""
        refs: list[LLMCallRef] = []
        if not self.enabled:
            refs.append(LLMCallRef(purpose=purpose, model="(disabled)", ok=False,
                                   error="OPENROUTER_API_KEY not set"))
            return None, refs

        for model in (models or self.s.text_model_chain):
            t0 = time.time()
            try:
                llm = self._chat(model)
                try:
                    structured = llm.with_structured_output(schema, method="json_schema")
                    result = structured.invoke(prompt)
                    obj = result if isinstance(result, schema) else schema.model_validate(result)
                except Exception:
                    # Fallback: ask for raw JSON and parse it ourselves.
                    msg = (f"{prompt}\n\nRespond with ONLY a valid JSON object matching this "
                           f"schema (no prose, no markdown): {json.dumps(schema.model_json_schema())}")
                    raw = llm.invoke(msg)
                    obj = _coerce_json(getattr(raw, "content", "") or "", schema)
                latency = int((time.time() - t0) * 1000)
                if obj is not None:
                    refs.append(LLMCallRef(purpose=purpose, model=model, ok=True, latency_ms=latency))
                    return obj, refs
                refs.append(LLMCallRef(purpose=purpose, model=model, ok=False,
                                       latency_ms=latency, error="unparseable output"))
            except Exception as e:  # network / 429 / provider error -> try next model
                refs.append(LLMCallRef(purpose=purpose, model=model, ok=False,
                                       latency_ms=int((time.time() - t0) * 1000),
                                       error=str(e)[:200]))
        return None, refs

    # ---------------------------------------------------------------- vision
    def vision_structured(
        self,
        prompt: str,
        image_b64: str,
        media_type: str,
        schema: type[T],
        purpose: str,
    ) -> tuple[T | None, list[LLMCallRef]]:
        refs: list[LLMCallRef] = []
        if not self.enabled:
            refs.append(LLMCallRef(purpose=purpose, model="(disabled)", ok=False,
                                   error="OPENROUTER_API_KEY not set"))
            return None, refs

        data_url = f"data:{media_type};base64,{image_b64}"
        content = [
            {"type": "text", "text": prompt},
            {"type": "image_url", "image_url": {"url": data_url}},
        ]
        for model in self.s.vision_model_chain:
            t0 = time.time()
            try:
                llm = self._chat(model)
                raw = llm.invoke([HumanMessage(content=content)])
                obj = _coerce_json(getattr(raw, "content", "") or "", schema)
                latency = int((time.time() - t0) * 1000)
                if obj is not None:
                    refs.append(LLMCallRef(purpose=purpose, model=model, ok=True, latency_ms=latency))
                    return obj, refs
                refs.append(LLMCallRef(purpose=purpose, model=model, ok=False,
                                       latency_ms=latency, error="unparseable vision output"))
            except Exception as e:
                refs.append(LLMCallRef(purpose=purpose, model=model, ok=False,
                                       latency_ms=int((time.time() - t0) * 1000),
                                       error=str(e)[:200]))
        return None, refs


_client: LLMClient | None = None


def get_llm() -> LLMClient:
    global _client
    if _client is None:
        _client = LLMClient()
    return _client
