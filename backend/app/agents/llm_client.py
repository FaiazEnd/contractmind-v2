"""LLM gateway: models assigned to roles, structured JSON output, logged failures.

Each role is an ordered list of "provider:model" candidates taken from settings:

    reasoning  finds risks in contract text, drafts redlines, answers copilot questions
    verifier   independently checks each AI-only risk finding against its quoted evidence
    fast       short narrative text (agent statements, summaries)

The first candidate that answers wins; failures are logged and returned on the
result (`errors`), never silently swallowed. If every candidate fails, the caller's
deterministic fallback text is used and the result is marked `is_fallback=True`, so
telemetry and the UI can show that no model ran.

Providers: gemini, openai, anthropic, ollama (local, privacy mode) and "compat", any
OpenAI-compatible endpoint (Groq, GitHub Models, OpenRouter, ...) configured with
OPENAI_COMPAT_BASE_URL and OPENAI_COMPAT_API_KEY.
"""
from __future__ import annotations

import asyncio
import base64
import json
import logging
import re
import time
from dataclasses import dataclass, field
from typing import Any

import httpx

from app.config import settings
from app.models.audit import calculate_cost_usd

logger = logging.getLogger(__name__)

ROLES = ("reasoning", "verifier", "fast")
RETRY_DELAY_SECONDS = 1.5


def _parse_candidates(spec: str) -> list[tuple[str, str]]:
    out = []
    for item in (spec or "").split(","):
        item = item.strip()
        if ":" in item:
            prov, model = item.split(":", 1)
            out.append((prov.strip().lower(), model.strip()))
    return out


@dataclass
class LLMResult:
    text: str
    provider: str
    model: str
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    latency_ms: float
    estimated_cost_usd: float
    is_fallback: bool = False
    role: str = "reasoning"
    errors: list[str] = field(default_factory=list)


class LLMGateway:
    def __init__(self) -> None:
        self.gemini_api_key: str = settings.GEMINI_API_KEY
        self.openai_api_key: str = settings.OPENAI_API_KEY
        self.anthropic_api_key: str = settings.ANTHROPIC_API_KEY
        self.compat_api_key: str = settings.OPENAI_COMPAT_API_KEY
        self.compat_base_url: str = settings.OPENAI_COMPAT_BASE_URL.rstrip("/")
        self.ollama_base_url: str = settings.OLLAMA_BASE_URL
        self.roles: dict[str, list[tuple[str, str]]] = {
            "reasoning": _parse_candidates(settings.LLM_REASONING_MODELS),
            "verifier": _parse_candidates(settings.LLM_VERIFIER_MODELS),
            "fast": _parse_candidates(settings.LLM_FAST_MODELS),
        }
        self.last_errors: list[str] = []

    # ---- configuration ------------------------------------------------------------
    @property
    def provider(self) -> str:
        return self.roles["reasoning"][0][0] if self.roles["reasoning"] else "simulation"

    @property
    def model(self) -> str:
        return self.roles["reasoning"][0][1] if self.roles["reasoning"] else "contractmind-legal-sim"

    def _has_credentials(self, provider: str) -> bool:
        return {
            "gemini": bool(self.gemini_api_key),
            "openai": bool(self.openai_api_key),
            "anthropic": bool(self.anthropic_api_key),
            "compat": bool(self.compat_api_key and self.compat_base_url),
            "ollama": True,
        }.get(provider, False)

    def get_status(self) -> dict[str, Any]:
        return {
            "active_provider": self.provider,
            "active_model": self.model,
            "roles": {
                role: [
                    {"provider": p, "model": m, "configured": self._has_credentials(p)}
                    for p, m in cands
                ]
                for role, cands in self.roles.items()
            },
            "keys_configured": {
                p: self._has_credentials(p) for p in ("gemini", "openai", "anthropic", "compat")
            },
            "compat_endpoint": settings.OPENAI_COMPAT_NAME if self.compat_base_url else None,
            "ollama_base_url": self.ollama_base_url,
            "last_errors": self.last_errors[-5:],
        }

    def update_config(
        self,
        provider: str | None = None,
        model: str | None = None,
        gemini_api_key: str | None = None,
        openai_api_key: str | None = None,
        anthropic_api_key: str | None = None,
        ollama_base_url: str | None = None,
    ) -> dict[str, Any]:
        """Admin-only (see analysis.py). Puts provider:model first for the reasoning role."""
        if provider and model:
            cand = (provider.lower().strip(), model.strip())
            self.roles["reasoning"] = [cand] + [c for c in self.roles["reasoning"] if c != cand]
        if gemini_api_key and gemini_api_key.strip():
            self.gemini_api_key = gemini_api_key.strip()
        if openai_api_key and openai_api_key.strip():
            self.openai_api_key = openai_api_key.strip()
        if anthropic_api_key and anthropic_api_key.strip():
            self.anthropic_api_key = anthropic_api_key.strip()
        if ollama_base_url and ollama_base_url.strip():
            self.ollama_base_url = ollama_base_url.strip().rstrip("/")
        return self.get_status()

    # ---- providers ----------------------------------------------------------------
    @staticmethod
    def _estimate_tokens(text: str) -> int:
        return max(1, len((text or "").split()) * 4 // 3)

    async def _call_gemini(self, prompt, system_prompt, model, json_mode, max_tokens, timeout):
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        gen: dict[str, Any] = {"temperature": 0.1 if json_mode else 0.25, "maxOutputTokens": max_tokens}
        if json_mode:
            gen["responseMimeType"] = "application/json"
        if model.startswith("gemini-3") and settings.GEMINI_THINKING_LEVEL:
            gen["thinkingConfig"] = {"thinkingLevel": settings.GEMINI_THINKING_LEVEL}
        payload: dict[str, Any] = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": gen,
        }
        if system_prompt:
            payload["systemInstruction"] = {"parts": [{"text": system_prompt}]}
        async with httpx.AsyncClient(timeout=timeout) as client:
            # Key goes in a header, not the URL, so it cannot leak into request logs.
            resp = await client.post(url, json=payload, headers={"x-goog-api-key": self.gemini_api_key})
            resp.raise_for_status()
            data = resp.json()
        candidates = data.get("candidates") or []
        if not candidates:
            raise RuntimeError(f"empty candidates ({data.get('promptFeedback', {})})")
        parts = candidates[0].get("content", {}).get("parts", [])
        text = "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()
        usage = data.get("usageMetadata") or {}
        return (
            text,
            int(usage.get("promptTokenCount") or self._estimate_tokens(prompt)),
            int(usage.get("candidatesTokenCount") or self._estimate_tokens(text)),
        )

    async def _call_gemini_vision(
        self,
        images: list[tuple[str, bytes]],
        prompt: str,
        system_prompt: str,
        model: str,
        max_tokens: int,
        timeout: float,
    ) -> tuple[str, int, int]:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        gen: dict[str, Any] = {"temperature": 0.0, "maxOutputTokens": max_tokens}
        if model.startswith("gemini-3") and settings.GEMINI_THINKING_LEVEL:
            gen["thinkingConfig"] = {"thinkingLevel": settings.GEMINI_THINKING_LEVEL}
        parts: list[dict[str, Any]] = [{"text": prompt}]
        for mime, data in images:
            parts.append({
                "inlineData": {
                    "mimeType": mime,
                    "data": base64.b64encode(data).decode("ascii"),
                }
            })
        payload: dict[str, Any] = {
            "contents": [{"role": "user", "parts": parts}],
            "generationConfig": gen,
        }
        if system_prompt:
            payload["systemInstruction"] = {"parts": [{"text": system_prompt}]}
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(url, json=payload, headers={"x-goog-api-key": self.gemini_api_key})
            resp.raise_for_status()
            data = resp.json()
        candidates = data.get("candidates") or []
        if not candidates:
            raise RuntimeError(f"empty candidates ({data.get('promptFeedback', {})})")
        resp_parts = candidates[0].get("content", {}).get("parts", [])
        text = "".join(p.get("text", "") for p in resp_parts if not p.get("thought")).strip()
        usage = data.get("usageMetadata") or {}
        return (
            text,
            int(usage.get("promptTokenCount") or self._estimate_tokens(prompt)),
            int(usage.get("candidatesTokenCount") or self._estimate_tokens(text)),
        )

    async def _call_openai_style(self, base_url, api_key, prompt, system_prompt, model, json_mode, max_tokens, timeout):
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})
        body: dict[str, Any] = {"model": model, "messages": messages, "temperature": 0.1 if json_mode else 0.25,
                                "max_tokens": max_tokens}
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(f"{base_url}/chat/completions",
                                     headers={"Authorization": f"Bearer {api_key}"}, json=body)
            resp.raise_for_status()
            data = resp.json()
        text = (data["choices"][0]["message"].get("content") or "").strip()
        usage = data.get("usage") or {}
        return (
            text,
            int(usage.get("prompt_tokens") or self._estimate_tokens(prompt)),
            int(usage.get("completion_tokens") or self._estimate_tokens(text)),
        )

    async def _call_anthropic(self, prompt, system_prompt, model, json_mode, max_tokens, timeout):
        body: dict[str, Any] = {"model": model, "max_tokens": max_tokens,
                                "messages": [{"role": "user", "content": prompt}]}
        if system_prompt:
            body["system"] = system_prompt
        headers = {"x-api-key": self.anthropic_api_key, "anthropic-version": "2023-06-01",
                   "content-type": "application/json"}
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post("https://api.anthropic.com/v1/messages", headers=headers, json=body)
            resp.raise_for_status()
            data = resp.json()
        text = "".join(c.get("text", "") for c in data.get("content") or []).strip()
        usage = data.get("usage") or {}
        return (
            text,
            int(usage.get("input_tokens") or self._estimate_tokens(prompt)),
            int(usage.get("output_tokens") or self._estimate_tokens(text)),
        )

    async def _call_ollama(self, prompt, system_prompt, model, json_mode, max_tokens, timeout):
        body: dict[str, Any] = {"model": model, "prompt": prompt, "stream": False,
                                "options": {"num_predict": max_tokens}}
        if system_prompt:
            body["system"] = system_prompt
        if json_mode:
            body["format"] = "json"
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(f"{self.ollama_base_url}/api/generate", json=body)
            resp.raise_for_status()
            data = resp.json()
        text = (data.get("response") or "").strip()
        if not text:
            raise RuntimeError("empty response")
        return (
            text,
            int(data.get("prompt_eval_count") or self._estimate_tokens(prompt)),
            int(data.get("eval_count") or self._estimate_tokens(text)),
        )

    async def _call(self, provider, model, prompt, system_prompt, json_mode, max_tokens, timeout):
        if provider == "gemini":
            return await self._call_gemini(prompt, system_prompt, model, json_mode, max_tokens, timeout)
        if provider == "openai":
            return await self._call_openai_style("https://api.openai.com/v1", self.openai_api_key,
                                                 prompt, system_prompt, model, json_mode, max_tokens, timeout)
        if provider == "compat":
            return await self._call_openai_style(self.compat_base_url, self.compat_api_key,
                                                 prompt, system_prompt, model, json_mode, max_tokens, timeout)
        if provider == "anthropic":
            return await self._call_anthropic(prompt, system_prompt, model, json_mode, max_tokens, timeout)
        if provider == "ollama":
            return await self._call_ollama(prompt, system_prompt, model, json_mode, max_tokens, timeout)
        raise RuntimeError(f"unknown provider '{provider}'")

    # ---- public API ---------------------------------------------------------------
    async def generate(
        self,
        prompt: str,
        system_prompt: str = "",
        fallback_text: str = "",
        role: str = "reasoning",
        json_mode: bool = False,
        max_tokens: int = 1024,
        timeout: float = 30.0,
    ) -> LLMResult:
        start = time.time()
        errors: list[str] = []
        for provider, model in self.roles.get(role) or self.roles["reasoning"]:
            if not self._has_credentials(provider):
                continue
            try:
                try:
                    text, p_tok, c_tok = await self._call(provider, model, prompt, system_prompt,
                                                          json_mode, max_tokens, timeout)
                except httpx.HTTPStatusError as exc:
                    if exc.response.status_code not in (429, 503):
                        raise
                    # Busy or rate-limited: wait briefly and retry this model once.
                    errors.append(f"{provider}:{model} HTTP {exc.response.status_code} (retried)")
                    await asyncio.sleep(RETRY_DELAY_SECONDS)
                    text, p_tok, c_tok = await self._call(provider, model, prompt, system_prompt,
                                                          json_mode, max_tokens, timeout)
                if not text:
                    raise RuntimeError("empty text")
                return LLMResult(
                    text=text, provider=provider, model=model, prompt_tokens=p_tok,
                    completion_tokens=c_tok, total_tokens=p_tok + c_tok,
                    latency_ms=round((time.time() - start) * 1000.0, 2),
                    estimated_cost_usd=calculate_cost_usd(model, p_tok, c_tok),
                    role=role, errors=errors,
                )
            except httpx.HTTPStatusError as exc:
                msg = f"{provider}:{model} HTTP {exc.response.status_code}"
            except Exception as exc:  # network errors, timeouts, malformed responses
                msg = f"{provider}:{model} {type(exc).__name__}: {str(exc)[:120]}"
            errors.append(msg)
            logger.warning("LLM call failed (%s role): %s", role, msg)
        self.last_errors = (self.last_errors + errors)[-20:]

        sim_text = fallback_text.strip() or "No language model was available; deterministic output used."
        p_tok = self._estimate_tokens(f"{system_prompt} {prompt}")
        c_tok = self._estimate_tokens(sim_text)
        return LLMResult(
            text=sim_text, provider="simulation", model="contractmind-legal-sim",
            prompt_tokens=p_tok, completion_tokens=c_tok, total_tokens=p_tok + c_tok,
            latency_ms=max(1.0, round((time.time() - start) * 1000.0, 2)),
            estimated_cost_usd=0.0, is_fallback=True, role=role,
            errors=errors or ["no provider with credentials configured for this role"],
        )

    async def extract_text_from_images(
        self,
        images: list[tuple[str, bytes]],
        max_tokens: int = 8192,
        timeout: float = 35.0,
    ) -> LLMResult:
        """Transcribe scanned contract page images using Gemini Vision (fast -> reasoning candidates)."""
        start = time.time()
        errors: list[str] = []
        system_prompt = (
            "You are a legal document transcription and cleanup engine. Convert photographed "
            "contract pages into a single clean, plain-text version matching direct digital PDF "
            "extraction. Strictly EXCLUDE all non-contract noise: running headers and footers, "
            "repeated document titles or confidentiality banners, page numbers (e.g. 'Page 1 of 4'), "
            "watermarks, stamps, QR codes, barcodes, decorative divider lines, handwritten initials "
            "or scribbles, and camera background elements (desk, fingers, browser/phone chrome). "
            "Strictly PRESERVE verbatim every substantive legal clause, recital, definition, "
            "numbering, punctuation, schedule, and table — do NOT summarize, paraphrase, rewrite, "
            "or omit any clause. Put section/article headings on their own plain lines "
            "(e.g. '1. Scope of Services', '2.1 Payment Terms', 'Section 3: Liability') with NO "
            "Markdown '#', '**', '*', or code fences. Rejoin hyphenated line wraps and sentences "
            "split across page breaks. Format genuine data tables as GitHub Flavored Markdown tables. "
            "Output ONLY the cleaned contract text with no commentary."
        )
        prompt = (
            "Read these scanned contract pages in order and output the clean contract body text only, "
            "with all footers, running headers, page numbers, watermarks, and background clutter removed."
        )
        seen: set[str] = set()
        candidates: list[str] = []
        for role_name in ("fast", "reasoning"):
            for prov, model in self.roles.get(role_name) or []:
                if prov == "gemini" and model not in seen:
                    seen.add(model)
                    candidates.append(model)

        if self.gemini_api_key and images:
            for model in candidates:
                try:
                    try:
                        text, p_tok, c_tok = await self._call_gemini_vision(
                            images, prompt, system_prompt, model, max_tokens, timeout
                        )
                    except httpx.HTTPStatusError as exc:
                        if exc.response.status_code not in (429, 503):
                            raise
                        errors.append(f"gemini:{model} HTTP {exc.response.status_code} (retried)")
                        await asyncio.sleep(RETRY_DELAY_SECONDS)
                        text, p_tok, c_tok = await self._call_gemini_vision(
                            images, prompt, system_prompt, model, max_tokens, timeout
                        )
                    if not text:
                        raise RuntimeError("empty OCR text")
                    return LLMResult(
                        text=text,
                        provider="gemini",
                        model=model,
                        prompt_tokens=p_tok,
                        completion_tokens=c_tok,
                        total_tokens=p_tok + c_tok,
                        latency_ms=round((time.time() - start) * 1000.0, 2),
                        estimated_cost_usd=calculate_cost_usd(model, p_tok, c_tok),
                        is_fallback=False,
                        role="ocr",
                        errors=errors,
                    )
                except httpx.HTTPStatusError as exc:
                    msg = f"gemini:{model} HTTP {exc.response.status_code}"
                except Exception as exc:
                    msg = f"gemini:{model} {type(exc).__name__}: {str(exc)[:120]}"
                errors.append(msg)
                logger.warning("Vision OCR call failed: %s", msg)
            self.last_errors = (self.last_errors + errors)[-20:]
        elif not self.gemini_api_key:
            errors.append("GEMINI_API_KEY is not configured for vision OCR")
        else:
            errors.append("no images provided for vision OCR")

        return LLMResult(
            text="",
            provider="simulation",
            model="contractmind-legal-sim",
            prompt_tokens=0,
            completion_tokens=0,
            total_tokens=0,
            latency_ms=max(1.0, round((time.time() - start) * 1000.0, 2)),
            estimated_cost_usd=0.0,
            is_fallback=True,
            role="ocr",
            errors=errors or ["vision OCR unavailable"],
        )

    async def generate_json(
        self, prompt: str, system_prompt: str = "", role: str = "reasoning",
        max_tokens: int = 4096, timeout: float = 60.0,
    ) -> tuple[Any | None, LLMResult]:
        """Ask for JSON and parse it. Returns (None, result) if no model ran or JSON was invalid."""
        res = await self.generate(prompt, system_prompt, fallback_text="", role=role,
                                  json_mode=True, max_tokens=max_tokens, timeout=timeout)
        if res.is_fallback:
            return None, res
        parsed = parse_json_loose(res.text)
        if parsed is None:
            res.errors.append(f"{res.provider}:{res.model} returned invalid JSON")
            logger.warning("Invalid JSON from %s:%s", res.provider, res.model)
        return parsed, res


def parse_json_loose(text: str) -> Any | None:
    """Parse JSON, tolerating code fences or prose around the object."""
    text = (text or "").strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    try:
        return json.loads(text)
    except Exception:
        pass
    for open_c, close_c in (("{", "}"), ("[", "]")):
        i, j = text.find(open_c), text.rfind(close_c)
        if i != -1 and j > i:
            try:
                return json.loads(text[i : j + 1])
            except Exception:
                continue
    return None


llm_gateway = LLMGateway()
