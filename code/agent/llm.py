"""Provider abstraction: Gemini (primary, text+vision+video) -> optional second Gemini model -> Groq (text fallback).

Features: retries with full-jitter backoff honouring Retry-After/retryDelay, client-side
RPM token bucket per provider, SQLite response cache, JSON repair, JSONL usage ledger.
Offline/mock: ``LLMClient(mode="mock", responder=callable)``.
"""

from __future__ import annotations

import hashlib
import json
import mimetypes
import random
import re
import sqlite3
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .config import Settings, load_settings

# --------------------------------------------------------------------------- errors


class LLMError(Exception):
    """Base class for LLM layer failures."""


class LLMConfigError(LLMError):
    """No usable provider is configured (missing API keys)."""


class LLMQuotaError(LLMError):
    """Provider quota exhausted (daily); retrying will not help."""


class LLMJSONError(LLMError):
    """Model reply could not be parsed/validated as JSON."""


class LLMUnavailableError(LLMError):
    """All providers failed for this request."""


# --------------------------------------------------------------------------- helpers

_RETRYABLE_STATUS = {408, 429, 500, 502, 503, 504}
_DAILY_RE = re.compile(r"per\s*day|perday|daily|\bTPD\b|\bRPD\b", re.I)
_DELAY_RES = [
    re.compile(r'retryDelay["\']?\s*[:=]\s*["\']?(\d+(?:\.\d+)?)s', re.I),
    re.compile(r"retry (?:in|after)\s*(\d+(?:\.\d+)?)\s*s", re.I),
    re.compile(r"try again in\s*(?:(\d+)m)?\s*(\d+(?:\.\d+)?)s", re.I),
]


def error_status(exc: BaseException) -> int | None:
    for attr in ("status_code", "code", "status"):
        val = getattr(exc, attr, None)
        if isinstance(val, int) and 100 <= val < 600:
            return val
    return None


def error_retry_after(exc: BaseException) -> float | None:
    hint = getattr(exc, "retry_after", None)
    if isinstance(hint, (int, float)):
        return float(hint)
    resp = getattr(exc, "response", None)
    headers = getattr(resp, "headers", None)
    if headers:
        try:
            raw = headers.get("retry-after")
            if raw is not None:
                return float(raw)
        except (TypeError, ValueError):
            pass
    text = str(exc)
    m = _DELAY_RES[0].search(text) or _DELAY_RES[1].search(text)
    if m:
        return float(m.group(1))
    m = _DELAY_RES[2].search(text)
    if m:
        return float(m.group(1) or 0) * 60 + float(m.group(2))
    return None


def is_timeout(exc: BaseException) -> bool:
    name = type(exc).__name__.lower()
    return (
        isinstance(exc, TimeoutError)
        or "timeout" in name
        or "connecterror" in name
        or ("connection" in name and "error" in name)
    )


def _model_list(value: str | None) -> list[str]:
    """Comma-separated model names (env-configurable model pools)."""
    return [m.strip() for m in (value or "").split(",") if m.strip()]


def is_daily_quota(exc: BaseException) -> bool:
    return error_status(exc) == 429 and bool(_DAILY_RE.search(str(exc)))


def is_retryable(exc: BaseException) -> bool:
    if is_daily_quota(exc):
        return False
    status = error_status(exc)
    if status is not None:
        return status in _RETRYABLE_STATUS
    return is_timeout(exc)


def strip_fences(text: str) -> str:
    t = text.strip()
    m = re.match(r"^```(?:json|JSON)?\s*\n?(.*?)\n?```\s*$", t, re.S)
    return m.group(1).strip() if m else t


def parse_json_text(text: str) -> Any:
    t = strip_fences(text)
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        start, end = t.find("{"), t.rfind("}")
        if start != -1 and end > start:
            return json.loads(t[start : end + 1])
        raise


def validate_required(data: Any, schema: dict | None) -> None:
    if not schema:
        return
    if schema.get("type", "object") == "object" and not isinstance(data, dict):
        raise LLMJSONError("expected a JSON object")
    missing = [k for k in schema.get("required", []) if isinstance(data, dict) and k not in data]
    if missing:
        raise LLMJSONError(f"missing required keys: {missing}")


# --------------------------------------------------------------------------- rate limiter


class RateLimiter:
    """Thread-safe token bucket: ``rpm`` requests/minute, burst capacity = rpm."""

    def __init__(
        self,
        rpm: int,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self.rpm = max(1, int(rpm))
        self.capacity = float(self.rpm)
        self.rate = self.rpm / 60.0
        self._clock, self._sleep = clock, sleep
        self._tokens = self.capacity
        self._last = clock()
        self._blocked_until = 0.0
        self._lock = threading.Lock()

    def penalize(self, seconds: float) -> None:
        with self._lock:
            self._blocked_until = max(self._blocked_until, self._clock() + max(0.0, seconds))

    def acquire(self) -> float:
        """Block until a request may be sent; returns total seconds waited."""
        waited = 0.0
        while True:
            with self._lock:
                now = self._clock()
                self._tokens = min(self.capacity, self._tokens + (now - self._last) * self.rate)
                self._last = now
                wait = max(0.0, self._blocked_until - now)
                if wait == 0.0:
                    if self._tokens >= 1.0:
                        self._tokens -= 1.0
                        return waited
                    wait = (1.0 - self._tokens) / self.rate
            self._sleep(wait)
            waited += wait


# --------------------------------------------------------------------------- request/response


@dataclass
class MediaImage:
    data: bytes
    mime: str

    @property
    def sha(self) -> str:
        return hashlib.sha256(self.data).hexdigest()


@dataclass
class Request:
    task: str
    system: str
    user: str
    json_mode: bool
    schema: dict | None
    images: list[MediaImage]
    video_path: Path | None
    max_output_tokens: int
    temperature: float

    @property
    def has_media(self) -> bool:
        return bool(self.images) or self.video_path is not None


@dataclass
class RawResult:
    text: str
    input_tokens: int = 0
    output_tokens: int = 0


_FILE_HASHES: dict[tuple[str, float, int], str] = {}


def file_sha256(path: Path) -> str:
    st = path.stat()
    key = (str(path.resolve()), st.st_mtime, st.st_size)
    if key not in _FILE_HASHES:
        h = hashlib.sha256()
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
        _FILE_HASHES[key] = h.hexdigest()
    return _FILE_HASHES[key]


def _to_image(item: Any) -> MediaImage:
    if isinstance(item, MediaImage):
        return item
    if isinstance(item, tuple):
        data, mime = item
        return MediaImage(bytes(data), mime)
    if isinstance(item, (bytes, bytearray)):
        data = bytes(item)
        mime = (
            "image/png" if data[:4] == b"\x89PNG" else "image/webp" if data[8:12] == b"WEBP" else "image/jpeg"
        )
        return MediaImage(data, mime)
    p = Path(item)
    return MediaImage(p.read_bytes(), mimetypes.guess_type(p.name)[0] or "image/jpeg")


# --------------------------------------------------------------------------- backends


class Backend:
    name = "base"
    supports_media = False

    def __init__(self, model: str):
        self.model = model

    @property
    def key(self) -> str:
        """Unique id per (provider, model): separate rate limiter and quota state per model."""
        return f"{self.name}:{self.model}"

    def generate(self, req: Request) -> RawResult:  # pragma: no cover - interface
        raise NotImplementedError


class MockBackend(Backend):
    name = "mock"
    supports_media = True

    def __init__(self, responder: Callable[[dict], Any]):
        super().__init__("mock")
        self.responder = responder

    def generate(self, req: Request) -> RawResult:
        out = self.responder(
            {
                "task": req.task,
                "system": req.system,
                "user": req.user,
                "schema": req.schema,
                "json_mode": req.json_mode,
                "images": req.images,
                "video_path": req.video_path,
            }
        )
        text = out if isinstance(out, str) else json.dumps(out)
        return RawResult(text, (len(req.system) + len(req.user)) // 4, len(text) // 4)


class GeminiBackend(Backend):
    name = "gemini"
    supports_media = True

    def __init__(self, settings: Settings, model_override: str | None = None):
        super().__init__(model_override or settings.gemini_model)
        self._model_override = model_override
        from google import genai
        from google.genai import types

        self._types = types
        self.settings = settings
        self.client = genai.Client(
            api_key=settings.gemini_api_key,
            http_options=types.HttpOptions(timeout=int(settings.llm_timeout_s * 1000)),
        )
        self._uploads: dict[tuple[str, float], str] = {}
        self._upload_lock = threading.Lock()

    def model_for(self, req: Request) -> str:
        if self._model_override:
            return self._model_override
        return self.settings.gemini_vision_model if req.has_media else self.settings.gemini_model

    def _video_file(self, path: Path) -> Any:
        key = (str(path.resolve()), path.stat().st_mtime)
        with self._upload_lock:
            name = self._uploads.get(key)
            if name:
                try:
                    f = self.client.files.get(name=name)
                    if f.state and f.state.name == "ACTIVE":
                        return f
                except Exception:  # noqa: BLE001 - re-upload on any lookup failure
                    pass
            f = self.client.files.upload(file=str(path))
            deadline = time.monotonic() + max(60, self.settings.llm_timeout_s)
            while f.state and f.state.name == "PROCESSING":
                if time.monotonic() > deadline:
                    raise TimeoutError(f"video processing timeout for {path.name}")
                time.sleep(2)
                f = self.client.files.get(name=f.name)
            if not f.state or f.state.name != "ACTIVE":
                raise LLMError(f"video upload not ACTIVE for {path.name}: {f.state}")
            self._uploads[key] = f.name
            return f

    def generate(self, req: Request) -> RawResult:
        t = self._types
        parts: list[Any] = []
        for img in req.images:
            parts.append(t.Part.from_bytes(data=img.data, mime_type=img.mime))
        if req.video_path is not None:
            parts.append(self._video_file(req.video_path))
        parts.append(req.user)
        kwargs: dict[str, Any] = {
            "system_instruction": req.system or None,
            "temperature": req.temperature,
            "max_output_tokens": req.max_output_tokens,
        }
        if req.json_mode:
            kwargs["response_mime_type"] = "application/json"
            # Gemini rejects schemas that list `required` keys without `properties`; such
            # schemas are still enforced locally by validate_required().
            if req.schema and req.schema.get("properties"):
                kwargs["response_json_schema"] = req.schema
        if self.settings.gemini_thinking_budget >= 0:
            kwargs["thinking_config"] = t.ThinkingConfig(thinking_budget=self.settings.gemini_thinking_budget)
        resp = self.client.models.generate_content(
            model=self.model_for(req), contents=parts, config=t.GenerateContentConfig(**kwargs)
        )
        text = resp.text
        if not text:
            reason = getattr(getattr(resp, "prompt_feedback", None), "block_reason", None)
            raise LLMError(f"Gemini returned no text (block_reason={reason})")
        um = resp.usage_metadata
        in_tok = int(getattr(um, "prompt_token_count", 0) or 0)
        out_tok = int(getattr(um, "candidates_token_count", 0) or 0) + int(
            getattr(um, "thoughts_token_count", 0) or 0
        )
        return RawResult(text, in_tok, out_tok)


class GroqBackend(Backend):
    name = "groq"
    supports_media = False

    def __init__(self, settings: Settings, model_override: str | None = None):
        super().__init__(model_override or settings.groq_model)
        from groq import Groq

        self.settings = settings
        self.client = Groq(
            api_key=settings.groq_api_key, timeout=float(settings.llm_timeout_s), max_retries=0
        )

    def generate(self, req: Request) -> RawResult:
        system = req.system
        if req.json_mode:
            system += "\nRespond with a single valid JSON object only."
            if req.schema:
                system += f"\nThe JSON must follow this schema: {json.dumps(req.schema)}"
        kwargs: dict[str, Any] = {}
        if req.json_mode:
            kwargs["response_format"] = {"type": "json_object"}
        resp = self.client.chat.completions.create(
            model=self.model,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": req.user}],
            temperature=req.temperature,
            max_tokens=req.max_output_tokens,
            **kwargs,
        )
        text = resp.choices[0].message.content or ""
        if not text:
            raise LLMError("Groq returned empty content")
        u = resp.usage
        return RawResult(
            text, int(getattr(u, "prompt_tokens", 0) or 0), int(getattr(u, "completion_tokens", 0) or 0)
        )


# --------------------------------------------------------------------------- cache


class ResponseCache:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._db = sqlite3.connect(str(path), check_same_thread=False)
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS cache (key TEXT PRIMARY KEY, value TEXT NOT NULL, created TEXT NOT NULL)"
        )
        self._db.commit()

    def get(self, key: str) -> dict | None:
        with self._lock:
            row = self._db.execute("SELECT value FROM cache WHERE key=?", (key,)).fetchone()
        return json.loads(row[0]) if row else None

    def put(self, key: str, value: dict) -> None:
        with self._lock:
            self._db.execute(
                "INSERT OR REPLACE INTO cache VALUES (?,?,?)",
                (key, json.dumps(value, ensure_ascii=False), datetime.now(UTC).isoformat()),
            )
            self._db.commit()

    def close(self) -> None:
        with self._lock:
            self._db.close()


# --------------------------------------------------------------------------- client


@dataclass
class _Attempt:
    retries: int = 0
    in_tok: int = 0
    out_tok: int = 0
    errors: list[str] = field(default_factory=list)


class LLMClient:
    def __init__(
        self,
        settings: Settings | None = None,
        mode: str = "live",
        responder: Callable[[dict], Any] | None = None,
        backends: list[Backend] | None = None,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
        rng: random.Random | None = None,
        use_cache: bool = True,
    ):
        self.settings = settings or load_settings()
        self.mode = mode
        self._sleep, self._clock = sleep, clock
        self._rng = rng or random.Random()
        self._ledger_lock = threading.Lock()
        self.cache = ResponseCache(self.settings.llm_cache_path) if use_cache else None
        self._backends: list[Backend] | None = backends
        if mode == "mock":
            if responder is None:
                raise LLMConfigError("mock mode requires a responder callable")
            self._backends = [MockBackend(responder)]
        self._limiters: dict[str, RateLimiter] = {}
        self.run_id: str | None = None  # stamped on every usage-ledger row when set
        self._exhausted: set[str] = set()  # backend keys whose daily quota ran out during this run

    # ---- backend setup
    def _get_backends(self) -> list[Backend]:
        if self._backends is None:
            s = self.settings
            if not (s.has_gemini or s.has_groq):
                raise LLMConfigError(
                    "No LLM API key configured. Set GEMINI_API_KEY (and optionally GROQ_API_KEY) in .env "
                    "(see code/.env.example), or use --offline."
                )
            built: list[Backend] = []
            if s.has_gemini:
                built.append(GeminiBackend(s))
                for m in _model_list(s.gemini_fallback_model):
                    if m != s.gemini_model:
                        built.append(GeminiBackend(s, model_override=m))
            if s.has_groq:
                for m in _model_list(s.groq_model):
                    built.append(GroqBackend(s, model_override=m))
            self._backends = built
        return self._backends

    def _limiter(self, backend: Backend) -> RateLimiter:
        key = getattr(backend, "key", backend.name)
        if key not in self._limiters:
            rpm = {"gemini": self.settings.gemini_rpm, "groq": self.settings.groq_rpm}.get(backend.name, 600)
            self._limiters[key] = RateLimiter(rpm, self._clock, self._sleep)
        return self._limiters[key]

    # ---- public API
    def complete_json(
        self,
        task: str,
        system: str,
        user: str,
        schema: dict | None = None,
        images: list[Any] | None = None,
        video_path: str | Path | None = None,
        max_output_tokens: int = 4096,
    ) -> tuple[dict, dict]:
        data, meta = self._run(task, system, user, True, schema, images, video_path, max_output_tokens)
        return data, meta

    def complete_text(
        self,
        task: str,
        system: str,
        user: str,
        images: list[Any] | None = None,
        video_path: str | Path | None = None,
        max_output_tokens: int = 4096,
    ) -> tuple[str, dict]:
        return self._run(task, system, user, False, None, images, video_path, max_output_tokens)

    # ---- internals
    def _cache_key(self, req: Request) -> str:
        parts = {
            "task": req.task,
            "model": self.settings.gemini_vision_model if req.has_media else self.settings.gemini_model,
            "system": req.system,
            "user": req.user,
            "json": req.json_mode,
            "schema": req.schema,
            "images": [i.sha for i in req.images],
            "video": file_sha256(req.video_path) if req.video_path else None,
            "temperature": req.temperature,
        }
        blob = json.dumps(parts, sort_keys=True, ensure_ascii=False, default=str)
        return hashlib.sha256(blob.encode("utf-8")).hexdigest()

    def _run(self, task, system, user, json_mode, schema, images, video_path, max_tokens):
        req = Request(
            task=task,
            system=system or "",
            user=user,
            json_mode=json_mode,
            schema=schema,
            images=[_to_image(i) for i in (images or [])],
            video_path=Path(video_path) if video_path else None,
            max_output_tokens=max_tokens,
            temperature=self.settings.llm_temperature,
        )
        t0 = self._clock()
        key = self._cache_key(req) if self.cache else None
        if key:
            hit = self.cache.get(key)
            if hit is not None:
                meta = self._meta(req, hit["provider"], hit["model"], 0, 0, True, 0, False, t0)
                self._ledger(meta, None)
                return hit["data"], meta

        backends = self._get_backends()
        chain = [b for b in backends if b.supports_media or not req.has_media]
        live = [b for b in chain if getattr(b, "key", b.name) not in self._exhausted]
        chain = live or chain
        if not chain:
            raise LLMConfigError(
                "Vision/video tasks require GEMINI_API_KEY (Gemini is the only vision provider)."
            )
        att = _Attempt()
        last_exc: Exception | None = None
        for idx, backend in enumerate(chain):
            try:
                data, model = self._call_backend(backend, req, att)
            except LLMError as exc:
                last_exc = exc
                if isinstance(exc, LLMQuotaError):
                    self._exhausted.add(getattr(backend, "key", backend.name))
                att.errors.append(f"{backend.name}: {exc}")
                continue
            except Exception as exc:  # noqa: BLE001 - provider SDK errors are heterogeneous
                last_exc = exc
                att.errors.append(f"{backend.name}: {type(exc).__name__}: {self._scrub(str(exc))}")
                continue
            fallback = idx > 0
            meta = self._meta(
                req, backend.name, model, att.in_tok, att.out_tok, False, att.retries, fallback, t0
            )
            if key:
                self.cache.put(key, {"data": data, "provider": backend.name, "model": model})
            self._ledger(meta, None)
            return data, meta

        err = "; ".join(att.errors)
        meta = self._meta(
            req,
            chain[-1].name,
            chain[-1].model,
            att.in_tok,
            att.out_tok,
            False,
            att.retries,
            len(chain) > 1,
            t0,
        )
        self._ledger(meta, err)
        if req.has_media:
            raise LLMUnavailableError(
                f"Vision/video task '{task}' failed (Gemini only, no fallback): {err}"
            ) from last_exc
        raise LLMUnavailableError(f"All providers failed for task '{task}': {err}") from last_exc

    def _call_backend(self, backend: Backend, req: Request, att: _Attempt) -> tuple[Any, str]:
        model = backend.model_for(req) if hasattr(backend, "model_for") else backend.model
        raw = self._with_retries(backend, req, att)
        if not req.json_mode:
            return raw.text, model
        try:
            data = parse_json_text(raw.text)
            validate_required(data, req.schema)
            return data, model
        except (json.JSONDecodeError, LLMJSONError) as exc:
            repair = replace(
                req,
                user=(
                    f"{req.user}\n\nYour previous reply was invalid ({exc}). "
                    "Reply again with ONLY the corrected JSON object, no prose or code fences."
                ),
            )
            raw2 = self._with_retries(backend, repair, att)
            try:
                data = parse_json_text(raw2.text)
                validate_required(data, req.schema)
            except (json.JSONDecodeError, LLMJSONError) as exc2:
                raise LLMJSONError(f"invalid JSON after repair: {exc2}") from exc2
            return data, model

    def _with_retries(self, backend: Backend, req: Request, att: _Attempt) -> RawResult:
        limiter = self._limiter(backend)
        max_retries = max(0, self.settings.llm_max_retries)
        for attempt in range(max_retries + 1):
            limiter.acquire()
            try:
                res = backend.generate(req)
            except Exception as exc:  # noqa: BLE001
                if is_daily_quota(exc):
                    raise LLMQuotaError(f"{backend.name}:{backend.model} daily quota exhausted") from exc
                if not is_retryable(exc) or attempt == max_retries:
                    raise
                hint = error_retry_after(exc)
                backoff = self._rng.uniform(0, min(60.0, 2.0**attempt))  # full jitter
                delay = min(
                    120.0, max(hint + self._rng.uniform(0, 0.5), backoff) if hint is not None else backoff
                )
                att.retries += 1
                if error_status(exc) == 429:
                    limiter.penalize(delay)
                self._sleep(delay)
                continue
            att.in_tok += res.input_tokens
            att.out_tok += res.output_tokens
            return res
        raise LLMError("retry loop exhausted")  # pragma: no cover

    @staticmethod
    def _scrub(text: str) -> str:
        return re.sub(r"(AIza[0-9A-Za-z_\-]{10,}|gsk_[0-9A-Za-z]{10,})", "***", text)[:500]

    def _meta(self, req, provider, model, in_tok, out_tok, cache_hit, retries, fallback, t0) -> dict:
        s = self.settings
        price = {
            "gemini": (
                s.gemini_input_price_per_m,
                s.gemini_output_price_per_m,
                s.gemini_list_input_price_per_m,
                s.gemini_list_output_price_per_m,
            ),
            "groq": (
                s.groq_input_price_per_m,
                s.groq_output_price_per_m,
                s.groq_list_input_price_per_m,
                s.groq_list_output_price_per_m,
            ),
        }.get(provider, (0.0, 0.0, 0.0, 0.0))
        return {
            "task": req.task,
            "provider": provider,
            "model": model,
            "input_tokens": in_tok,
            "output_tokens": out_tok,
            "cache_hit": cache_hit,
            "latency_ms": int((self._clock() - t0) * 1000),
            "retries": retries,
            "fallback_used": fallback,
            "cost_usd": (in_tok * price[0] + out_tok * price[1]) / 1e6,
            "list_cost_usd": (in_tok * price[2] + out_tok * price[3]) / 1e6,
        }

    def _ledger(self, meta: dict, error: str | None) -> None:
        row = {"timestamp": datetime.now(UTC).isoformat(timespec="seconds"), **meta, "error": error}
        if self.run_id:
            row["run_id"] = self.run_id
        path = self.settings.usage_ledger_path
        with self._ledger_lock:
            path.parent.mkdir(parents=True, exist_ok=True)
            with open(path, "a", encoding="utf-8", newline="\n") as fh:
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")
