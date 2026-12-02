"""Единый слой умного LLM-шлюза Вектора поверх New-API и пула ключей Decision 1.

Обеспечивает:
- строгую верность выбранной модели (без скрытой подмены на более слабую модель);
- повторы на той же модели при 429/5xx и сбоях соединения (ротация каналов в New-API);
- бесшовную доклейку ответа (`Stream Continuation Stitch`) при обрыве стрима на той же модели;
- собственный пул API-ключей с ротацией и cooldown для `Gemini Decision 1` (`/v1beta/decisions`);
- мониторинг остатков/каналов New-API с алертами в Telegram при исчерпании пула.
"""

from __future__ import annotations

import asyncio
from collections import deque
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field
import math
import os
import random
import re
import threading
import time
from typing import Any
import weakref

import httpx

from . import fast_json as json

_SHARED_ASYNC_CLIENTS: "weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, httpx.AsyncClient]" = weakref.WeakKeyDictionary()
_SHARED_ASYNC_LIMITS = httpx.Limits(max_connections=32, max_keepalive_connections=16, keepalive_expiry=60.0)


def _get_shared_async_client(timeout: httpx.Timeout) -> httpx.AsyncClient:
    """Возвращает переиспользуемый `httpx.AsyncClient` с пулом соединений для текущего event loop."""
    loop = asyncio.get_running_loop()
    client = _SHARED_ASYNC_CLIENTS.get(loop)
    if client is None or client.is_closed:
        client = httpx.AsyncClient(timeout=timeout, limits=_SHARED_ASYNC_LIMITS)
        _SHARED_ASYNC_CLIENTS[loop] = client
    return client

RETRYABLE_HTTP_STATUSES = frozenset({429, 500, 502, 503, 504})
_KEY_ROTATE_HTTP_STATUSES = frozenset({401, 402, 403, 429, 500, 502, 503, 504})
_CACHE_KEY_PART_RE = re.compile(r"[^A-Za-z0-9:_-]+")
_RATE_HEADER_KEYS = (
    "retry-after",
    "x-ratelimit-limit-requests",
    "x-ratelimit-remaining-requests",
    "x-ratelimit-reset-requests",
    "x-ratelimit-limit-tokens",
    "x-ratelimit-remaining-tokens",
    "x-ratelimit-reset-tokens",
    "anthropic-ratelimit-requests-remaining",
    "anthropic-ratelimit-tokens-remaining",
    "anthropic-ratelimit-input-tokens-remaining",
    "anthropic-ratelimit-output-tokens-remaining",
)


def parse_api_keys_csv(*raw_values: str | None) -> tuple[str, ...]:
    """Разбирает строку/несколько строк API-ключей (через `,`, `;` или перевод строки) в кортеж без дублей."""
    out: list[str] = []
    seen: set[str] = set()
    for raw in raw_values:
        if not raw:
            continue
        for token in re.split(r"[,;\r\n]+", str(raw)):
            clean = token.strip()
            if clean and clean not in seen:
                seen.add(clean)
                out.append(clean)
    return tuple(out)


def normalize_new_api_v1_base(raw: str | None) -> str | None:
    """Нормализует базовый URL New-API к формату `.../v1` без завершающего слэша."""
    clean = str(raw or "").strip().rstrip("/")
    if not clean:
        return None
    if clean.lower().endswith("/v1"):
        return clean
    return f"{clean}/v1"


def normalize_new_api_root(raw: str | None) -> str | None:
    """Нормализует корневой URL New-API (без `/v1`) для админских вызовов `/api/channel/`."""
    clean = str(raw or "").strip().rstrip("/")
    if not clean:
        return None
    if clean.lower().endswith("/v1"):
        clean = clean[:-3].rstrip("/")
    return clean or None


def _parse_retry_after_sec(headers: httpx.Headers | None, *, cap_sec: float = 300.0) -> float | None:
    if not headers:
        return None
    raw = (headers.get("retry-after") or "").strip()
    if not raw:
        return None
    try:
        val = float(raw)
    except ValueError:
        return None
    if val <= 0:
        return None
    return min(cap_sec, val)


def _extract_rate_headers(headers: httpx.Headers | None) -> dict[str, str]:
    if not headers:
        return {}
    out: dict[str, str] = {}
    for hdr in _RATE_HEADER_KEYS:
        val = headers.get(hdr)
        if val is not None and str(val).strip():
            out[hdr] = str(val).strip()
    return out


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(float(v) for v in values)
    idx = max(0, min(len(ordered) - 1, int(math.ceil(pct * len(ordered))) - 1))
    return round(ordered[idx], 1)


def _route_key_from_url(url: str, fallback: str = "gateway") -> str:
    try:
        host = str(httpx.URL(url).host or "").strip().lower()
        if host:
            return host
    except Exception:
        pass
    return fallback


class GatewayTelemetry:
    """Потокобезопасные счётчики ретраев, склеек стрима, живой TTFT/SLA и мягкой деприоритизации маршрутов."""

    def __init__(
        self,
        *,
        window_sec: float | None = None,
        slow_ttft_ms: float | None = None,
        min_samples_for_demotion: int = 3,
        demotion_ttl_sec: float | None = None,
    ) -> None:
        self._lock = threading.Lock()
        self.total_requests: int = 0
        self.same_model_retries: int = 0
        self.stream_continuations: int = 0
        self.rate_limited_count: int = 0
        self.upstream_errors: int = 0
        self.last_rate_limit_headers: dict[str, str] = {}
        self.last_model: str = ""

        env_window = float(os.getenv("VEKTOR_AI_TELEMETRY_WINDOW_SEC", "900") or "900")
        env_slow = float(os.getenv("VEKTOR_AI_SLOW_TTFT_MS", "5000") or "5000")
        env_ttl = float(os.getenv("VEKTOR_AI_SLOW_DEMOTION_TTL_SEC", "180") or "180")

        self.window_sec: float = max(10.0, float(window_sec if window_sec is not None else env_window))
        self.slow_ttft_ms: float = max(200.0, float(slow_ttft_ms if slow_ttft_ms is not None else env_slow))
        self.min_samples_for_demotion: int = max(1, int(min_samples_for_demotion))
        self.demotion_ttl_sec: float = max(5.0, float(demotion_ttl_sec if demotion_ttl_sec is not None else env_ttl))

        self._ttft_events: deque[tuple[float, str, float]] = deque(maxlen=4000)
        self._outcome_events: deque[tuple[float, str, bool]] = deque(maxlen=4000)
        self._route_ttft: dict[str, deque[tuple[float, float]]] = {}
        self._route_consecutive_failures: dict[str, int] = {}
        self._demoted_until: dict[str, float] = {}
        self.slow_demotions_total: int = 0

    def _prune_locked(self, now_ts: float) -> None:
        cutoff = now_ts - self.window_sec
        while self._ttft_events and self._ttft_events[0][0] < cutoff:
            self._ttft_events.popleft()
        while self._outcome_events and self._outcome_events[0][0] < cutoff:
            self._outcome_events.popleft()
        for rk in list(self._route_ttft.keys()):
            dq = self._route_ttft[rk]
            while dq and dq[0][0] < cutoff:
                dq.popleft()
            if not dq:
                self._route_ttft.pop(rk, None)
        for rk in list(self._demoted_until.keys()):
            if self._demoted_until[rk] <= now_ts:
                self._demoted_until.pop(rk, None)

    def record_request(self, model: str = "") -> None:
        with self._lock:
            self.total_requests += 1
            if model:
                self.last_model = model

    def record_retry(self) -> None:
        with self._lock:
            self.same_model_retries += 1

    def record_continuation(self) -> None:
        with self._lock:
            self.stream_continuations += 1

    def record_response(self, status_code: int, headers: httpx.Headers | None = None) -> None:
        rl = _extract_rate_headers(headers)
        with self._lock:
            if status_code == 429:
                self.rate_limited_count += 1
            elif status_code >= 500:
                self.upstream_errors += 1
            if rl:
                self.last_rate_limit_headers = rl

    def record_route_outcome(
        self,
        route_key: str,
        *,
        ok: bool,
        ttft_ms: float | None = None,
        status_code: int | None = None,
        now: float | None = None,
    ) -> None:
        """Записывает исход запроса и TTFT по маршруту; при высоком p95 или серии сбоев мягко выводит маршрут."""
        ts = float(now if now is not None else time.monotonic())
        rk = str(route_key or "default").strip().lower() or "default"
        with self._lock:
            self._prune_locked(ts)
            self._outcome_events.append((ts, rk, bool(ok)))
            if ok:
                self._route_consecutive_failures[rk] = 0
                if ttft_ms is not None and float(ttft_ms) > 0:
                    val = float(ttft_ms)
                    self._ttft_events.append((ts, rk, val))
                    dq = self._route_ttft.setdefault(rk, deque(maxlen=250))
                    dq.append((ts, val))
                    # Быстрый ответ автоматически реабилитирует маршрут
                    if rk in self._demoted_until and val <= 0.85 * self.slow_ttft_ms:
                        self._demoted_until.pop(rk, None)
                    elif len(dq) >= self.min_samples_for_demotion:
                        p95 = _percentile([item[1] for item in dq], 0.95)
                        if p95 > self.slow_ttft_ms:
                            if self._demoted_until.get(rk, 0.0) <= ts:
                                self.slow_demotions_total += 1
                            self._demoted_until[rk] = ts + self.demotion_ttl_sec
            else:
                if status_code is None or status_code >= 500 or status_code == 429:
                    fails = self._route_consecutive_failures.get(rk, 0) + 1
                    self._route_consecutive_failures[rk] = fails
                    if fails >= 2:
                        if self._demoted_until.get(rk, 0.0) <= ts:
                            self.slow_demotions_total += 1
                        self._demoted_until[rk] = ts + self.demotion_ttl_sec

    def is_route_slow_demoted(self, route_key: str, *, now: float | None = None) -> bool:
        ts = float(now if now is not None else time.monotonic())
        rk = str(route_key or "").strip().lower()
        if not rk:
            return False
        with self._lock:
            exp = self._demoted_until.get(rk, 0.0)
            if exp <= ts:
                self._demoted_until.pop(rk, None)
                return False
            return True

    def route_p95_ttft_ms(self, route_key: str, *, now: float | None = None) -> float:
        ts = float(now if now is not None else time.monotonic())
        rk = str(route_key or "").strip().lower()
        if not rk:
            return 0.0
        with self._lock:
            self._prune_locked(ts)
            dq = self._route_ttft.get(rk)
            if not dq:
                return 0.0
            return _percentile([item[1] for item in dq], 0.95)

    def snapshot(self, *, now: float | None = None) -> dict[str, Any]:
        ts = float(now if now is not None else time.monotonic())
        with self._lock:
            self._prune_locked(ts)
            outcomes = list(self._outcome_events)
            ttfts = [item[2] for item in self._ttft_events]
            win_total = len(outcomes)
            win_ok = sum(1 for _, _, ok in outcomes if ok)
            avail_pct = round(100.0 * win_ok / win_total, 2) if win_total > 0 else None
            avg_ttft = round(sum(ttfts) / len(ttfts), 1) if ttfts else 0.0
            route_p95 = {
                rk: _percentile([item[1] for item in dq], 0.95)
                for rk, dq in self._route_ttft.items()
                if dq
            }
            return {
                "totalRequests": self.total_requests,
                "sameModelRetries": self.same_model_retries,
                "streamContinuations": self.stream_continuations,
                "rateLimitedCount": self.rate_limited_count,
                "upstreamErrors": self.upstream_errors,
                "lastModel": self.last_model,
                "lastRateLimitHeaders": dict(self.last_rate_limit_headers),
                "windowSec": int(self.window_sec),
                "windowRequests": win_total,
                "windowOk": win_ok,
                "availabilityPct": avail_pct,
                "ttftSamples": len(ttfts),
                "avgTtftMs": avg_ttft,
                "p50TtftMs": _percentile(ttfts, 0.50),
                "p95TtftMs": _percentile(ttfts, 0.95),
                "slowTtftThresholdMs": round(self.slow_ttft_ms, 1),
                "slowDemotionsTotal": self.slow_demotions_total,
                "demotedRoutes": sorted(self._demoted_until.keys()),
                "routeP95TtftMs": route_p95,
            }


GATEWAY_TELEMETRY = GatewayTelemetry()


@dataclass
class _KeySlotState:
    requests: int = 0
    rate_limited: int = 0
    consecutive_errors: int = 0
    cooldown_until: float = 0.0
    last_error: str = ""


class DecisionKeyPool:
    """Пул Gemini API-ключей для `Gemini Decision 1` (`/v1beta/decisions`) с ротацией и cooldown."""

    def __init__(self, keys: tuple[str, ...] | list[str] = ()) -> None:
        self._lock = threading.Lock()
        self._keys: tuple[str, ...] = parse_api_keys_csv(*keys)
        self._states: dict[str, _KeySlotState] = {k: _KeySlotState() for k in self._keys}
        self._cursor: int = 0

    @property
    def keys(self) -> tuple[str, ...]:
        return self._keys

    def sync_keys(self, keys: tuple[str, ...] | list[str]) -> None:
        norm = parse_api_keys_csv(*keys)
        with self._lock:
            if norm == self._keys:
                return
            self._keys = norm
            self._states = {k: self._states.get(k, _KeySlotState()) for k in norm}
            if self._cursor >= len(norm):
                self._cursor = 0

    def has_available_key(self) -> bool:
        now = time.monotonic()
        with self._lock:
            if not self._keys:
                return False
            return any(now >= self._states[k].cooldown_until for k in self._keys)

    def pick_key(self, exclude: set[str] | None = None) -> str | None:
        now = time.monotonic()
        blocked = exclude or set()
        with self._lock:
            n = len(self._keys)
            if n == 0:
                return None
            for offset in range(n):
                idx = (self._cursor + offset) % n
                cand = self._keys[idx]
                if cand in blocked:
                    continue
                if now >= self._states[cand].cooldown_until:
                    self._cursor = (idx + 1) % n
                    self._states[cand].requests += 1
                    return cand
            return None

    def mark_success(self, key: str) -> None:
        with self._lock:
            st = self._states.get(key)
            if st is None:
                return
            st.consecutive_errors = 0
            st.cooldown_until = 0.0
            st.last_error = ""

    def mark_failure(
        self,
        key: str,
        *,
        status_code: int | None = None,
        retry_after_sec: float | None = None,
        reason: str = "",
    ) -> None:
        now = time.monotonic()
        with self._lock:
            st = self._states.get(key)
            if st is None:
                return
            st.consecutive_errors += 1
            if status_code == 429:
                st.rate_limited += 1
                cd = max(15.0, min(300.0, retry_after_sec or 60.0))
            elif status_code in (401, 403):
                cd = 300.0
            else:
                cd = 30.0
            st.cooldown_until = max(st.cooldown_until, now + cd)
            st.last_error = reason or (f"http_{status_code}" if status_code else "error")

    def status(self) -> dict[str, Any]:
        now = time.monotonic()
        with self._lock:
            total = len(self._keys)
            available = sum(1 for k in self._keys if now >= self._states[k].cooldown_until)
            total_req = sum(self._states[k].requests for k in self._keys)
            total_429 = sum(self._states[k].rate_limited for k in self._keys)
            slots = [
                {
                    "keySuffix": f"...{k[-4:]}" if len(k) > 4 else "****",
                    "available": now >= self._states[k].cooldown_until,
                    "cooldownRemainingSec": max(0, int(round(self._states[k].cooldown_until - now))),
                    "requests": self._states[k].requests,
                    "rateLimited": self._states[k].rate_limited,
                    "lastError": self._states[k].last_error,
                }
                for k in self._keys
            ]
            return {
                "totalKeys": total,
                "availableKeys": available,
                "cooledDownKeys": total - available,
                "totalRequests": total_req,
                "totalRateLimited": total_429,
                "slots": slots,
            }


async def post_decision_with_pool(
    pool: DecisionKeyPool,
    *,
    url: str,
    payload: dict[str, Any],
    timeout: httpx.Timeout,
    http_transport: httpx.AsyncBaseTransport | None = None,
    max_attempts: int = 3,
    on_key_result: Callable[[str, bool, int | None, str], None] | None = None,
) -> dict[str, Any] | None:
    """Вызывает `POST /v1beta/decisions` с ротацией по пулу Gemini-ключей при 429/ошибках."""
    if not pool.keys:
        return None
    attempts = max(1, min(max_attempts, len(pool.keys)))
    tried: set[str] = set()
    own_client = http_transport is not None
    client = (
        httpx.AsyncClient(timeout=timeout, transport=http_transport)
        if own_client
        else _get_shared_async_client(timeout)
    )
    try:
        for _ in range(attempts):
            key = pool.pick_key(exclude=tried)
            if not key:
                break
            tried.add(key)
            headers = {"x-goog-api-key": key, "Content-Type": "application/json"}
            try:
                resp = await client.post(url, headers=headers, json=payload, timeout=timeout)
            except (httpx.HTTPError, ValueError) as exc:
                pool.mark_failure(key, reason=type(exc).__name__)
                if on_key_result is not None:
                    on_key_result(key, False, None, type(exc).__name__)
                continue

            if resp.status_code == 200:
                try:
                    data = resp.json()
                except ValueError:
                    pool.mark_failure(key, status_code=502, reason="invalid_json")
                    if on_key_result is not None:
                        on_key_result(key, False, 502, "invalid_json")
                    continue
                if isinstance(data, dict) and isinstance(data.get("answers"), dict):
                    pool.mark_success(key)
                    if on_key_result is not None:
                        on_key_result(key, True, 200, "")
                    return data
                pool.mark_failure(key, status_code=502, reason="missing_answers")
                if on_key_result is not None:
                    on_key_result(key, False, 502, "missing_answers")
                continue

            if resp.status_code in _KEY_ROTATE_HTTP_STATUSES:
                retry_after = _parse_retry_after_sec(resp.headers)
                try:
                    err_snip = resp.text[:400]
                except Exception:
                    err_snip = ""
                pool.mark_failure(
                    key,
                    status_code=resp.status_code,
                    retry_after_sec=retry_after,
                    reason=f"http_{resp.status_code}",
                )
                if on_key_result is not None:
                    on_key_result(key, False, resp.status_code, err_snip)
                continue
            return None
    finally:
        if own_client:
            await client.aclose()
    return None


async def post_chat_completions_same_model(
    client: httpx.AsyncClient,
    *,
    url: str,
    headers: dict[str, str],
    payload: dict[str, Any],
    max_retries: int = 2,
    timeout: httpx.Timeout | None = None,
    telemetry: GatewayTelemetry | None = GATEWAY_TELEMETRY,
    sleep_fn: Callable[[float], Awaitable[None]] = asyncio.sleep,
    strip_cache_key_on_400: bool = True,
) -> httpx.Response:
    """Отправляет запрос `/chat/completions`, повторяя на той же самой модели при 429/5xx/сбое сети."""
    model_name = str(payload.get("model") or "")
    attempts = max(1, 1 + max(0, int(max_retries)))
    cur_payload = dict(payload)
    stripped_cache_key = not strip_cache_key_on_400
    last_exc: Exception | None = None
    last_resp: httpx.Response | None = None

    attempt = 0
    while attempt < attempts:
        if telemetry is not None:
            telemetry.record_request(model_name)
        try:
            if timeout is not None:
                resp = await client.post(url, headers=headers, json=cur_payload, timeout=timeout)
            else:
                resp = await client.post(url, headers=headers, json=cur_payload)
        except (httpx.ConnectError, httpx.ReadError, httpx.RemoteProtocolError) as exc:
            last_exc = exc
            if attempt + 1 < attempts:
                if telemetry is not None:
                    telemetry.record_retry()
                await sleep_fn(0.25 * (attempt + 1) + random.uniform(0.02, 0.12))
                attempt += 1
                continue
            raise

        last_resp = resp
        if telemetry is not None:
            telemetry.record_response(resp.status_code, resp.headers)

        if resp.status_code in (400, 422) and not stripped_cache_key and "prompt_cache_key" in cur_payload:
            cur_payload = {k: v for k, v in cur_payload.items() if k != "prompt_cache_key"}
            stripped_cache_key = True
            continue

        if resp.status_code in RETRYABLE_HTTP_STATUSES and attempt + 1 < attempts:
            if telemetry is not None:
                telemetry.record_retry()
            ra = _parse_retry_after_sec(resp.headers, cap_sec=2.0)
            delay = ra if ra is not None else (0.25 * (attempt + 1) + random.uniform(0.02, 0.12))
            await sleep_fn(delay)
            attempt += 1
            continue
        return resp

    if last_exc is not None:
        raise last_exc
    assert last_resp is not None
    return last_resp


def build_session_cache_key(
    owner_id: str | int | None,
    session_id: str | None = None,
    scope: str = "",
) -> str:
    """Строит стабильный ключ сессии для New-API Channel Affinity и провайдерного Prompt Cache."""
    clean_owner = _CACHE_KEY_PART_RE.sub("-", str(owner_id or "anon").strip()).strip("-:") or "anon"
    clean_sid = _CACHE_KEY_PART_RE.sub("-", str(session_id or "default").strip()).strip("-:") or "default"
    clean_scope = _CACHE_KEY_PART_RE.sub("-", str(scope or "").strip()).strip("-:")
    raw = f"vektor:{clean_scope}:{clean_owner}:{clean_sid}" if clean_scope else f"vektor:{clean_owner}:{clean_sid}"
    return raw[:96]


def apply_session_cache_routing(
    headers: dict[str, str],
    payload: dict[str, Any],
    *,
    session_key: str | None,
    provider: str | None = None,
    model: str | None = None,
    via_gateway: bool = False,
) -> str | None:
    """Проставляет заголовок `X-Session-ID` и поля `user`/`prompt_cache_key` без перезаписи уже заданных."""
    del model
    clean = _CACHE_KEY_PART_RE.sub("-", str(session_key or "").strip()).strip("-:")[:96]
    if not clean:
        return None
    headers.setdefault("X-Session-ID", clean)
    prov = str(provider or "").strip().lower()
    if via_gateway or prov != "gigachat":
        payload.setdefault("user", clean)
        payload.setdefault("prompt_cache_key", clean)
    return clean


def is_anthropic_claude_model(provider: str | None = None, model: str | None = None) -> bool:
    """Проверяет, относится ли модель к семейству Anthropic Claude."""
    prov = str(provider or "").strip().lower()
    mid = str(model or "").strip().lower()
    return prov == "anthropic" or "claude" in mid


def apply_anthropic_prompt_cache_markers(
    messages: list[dict[str, Any]],
    *,
    provider: str | None = None,
    model: str | None = None,
    min_system_chars: int = 800,
    min_turn_chars: int = 200,
) -> tuple[list[dict[str, Any]], bool]:
    """Добавляет `cache_control: ephemeral` для Claude в длинный `system` и предпоследний ход."""
    if not is_anthropic_claude_model(provider, model) or not messages:
        return messages, False

    out = list(messages)
    changed = False

    first = out[0]
    if (
        isinstance(first, dict)
        and str(first.get("role") or "").strip().lower() == "system"
        and isinstance(first.get("content"), str)
        and len(first["content"]) >= min_system_chars
    ):
        out[0] = {
            **first,
            "content": [{"type": "text", "text": first["content"], "cache_control": {"type": "ephemeral"}}],
        }
        changed = True

    if len(out) >= 4:
        idx = len(out) - 2
        penult = out[idx]
        if (
            isinstance(penult, dict)
            and str(penult.get("role") or "").strip().lower() in ("user", "assistant")
            and not penult.get("tool_calls")
            and isinstance(penult.get("content"), str)
            and len(penult["content"]) >= min_turn_chars
        ):
            out[idx] = {
                **penult,
                "content": [{"type": "text", "text": penult["content"], "cache_control": {"type": "ephemeral"}}],
            }
            changed = True

    return (out, True) if changed else (messages, False)


def strip_anthropic_prompt_cache_markers(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Удаляет `cache_control` из сообщений (для безопасного отката при 400/422 на строгих шлюзах)."""
    cleaned: list[dict[str, Any]] = []
    for msg in messages:
        if not isinstance(msg, dict):
            cleaned.append(msg)
            continue
        content = msg.get("content")
        if not isinstance(content, list):
            cleaned.append(msg)
            continue
        new_blocks: list[Any] = []
        for blk in content:
            if isinstance(blk, dict):
                new_blocks.append({k: v for k, v in blk.items() if k != "cache_control"})
            else:
                new_blocks.append(blk)
        if (
            len(new_blocks) == 1
            and isinstance(new_blocks[0], dict)
            and set(new_blocks[0].keys()) == {"type", "text"}
            and new_blocks[0].get("type") == "text"
            and isinstance(new_blocks[0].get("text"), str)
        ):
            cleaned.append({**msg, "content": new_blocks[0]["text"]})
        else:
            cleaned.append({**msg, "content": new_blocks})
    return cleaned


def dedupe_continuation_overlap(existing: str, incoming: str, *, max_check: int = 180) -> str:
    """Удаляет дублирующийся стык в начале продолжения стрима, если модель повторила хвост предыдущего текста."""
    if not existing or not incoming:
        return incoming

    tail = existing[-max_check:]

    def _is_valid_overlap(prefix_len: int) -> bool:
        if prefix_len >= 4:
            return True
        if prefix_len >= 2:
            return len(tail) == prefix_len or not tail[-prefix_len - 1].isalnum()
        return False

    # 1. Прямое совпадение суффикса tail с префиксом incoming
    max_len = min(len(tail), len(incoming))
    for k in range(max_len, 1, -1):
        if _is_valid_overlap(k) and tail.endswith(incoming[:k]):
            return incoming[k:]

    # 2. Если incoming начинается с пробелов/переводов строки перед повтором хвоста tail
    stripped = incoming.lstrip()
    if len(stripped) != len(incoming) and stripped:
        max_len2 = min(len(tail), len(stripped))
        for k in range(max_len2, 1, -1):
            if _is_valid_overlap(k) and tail.endswith(stripped[:k]):
                return stripped[k:]

    return incoming


async def _iter_openai_sse_events(resp: httpx.Response) -> AsyncIterator[dict[str, Any]]:
    async for line in resp.aiter_lines():
        if not line or not line.startswith("data:"):
            continue
        raw = line[5:].strip()
        if not raw or raw == "[DONE]":
            continue
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            continue
        if isinstance(data, dict):
            yield data


class _RetryableStreamStatusError(Exception):
    def __init__(self, status_code: int, headers: httpx.Headers | None = None) -> None:
        super().__init__(f"HTTP {status_code}")
        self.status_code = status_code
        self.headers = headers


class _FatalStreamStatusError(Exception):
    def __init__(self, status_code: int) -> None:
        super().__init__(f"HTTP {status_code}")
        self.status_code = status_code


class _MidStreamInterruptedError(Exception):
    def __init__(self, reason: str, cause: Exception | None = None) -> None:
        super().__init__(reason)
        self.reason = reason
        self.cause = cause


async def stream_openai_with_continuation(
    client: httpx.AsyncClient,
    *,
    url: str,
    headers: dict[str, str],
    model: str,
    messages: list[dict[str, Any]],
    max_pre_stream_retries: int = 2,
    max_continuations: int = 2,
    extra_payload: dict[str, Any] | None = None,
    telemetry: GatewayTelemetry | None = GATEWAY_TELEMETRY,
    sleep_fn: Callable[[float], Awaitable[None]] = asyncio.sleep,
    route_key: str = "",
) -> AsyncIterator[str]:
    """Стримит OpenAI-compatible SSE строго на `model` с pre-stream повторами и mid-stream склейкой.

    Если ключ/канал обрывается посреди ответа (или срабатывает `finish_reason == 'length'`),
    соединение с пользователем НЕ закрывается: выполняется скрытый запрос-продолжение на ту же
    модель, удаляется нахлёст на стыке и генерация плавно продолжается.
    """
    accumulated = ""
    continuations_used = 0
    base_extra = dict(extra_payload or {})
    eff_route_key = str(route_key or _route_key_from_url(url)).strip().lower()

    while True:
        is_continuation = continuations_used > 0
        if is_continuation:
            turn_messages = list(messages) + [
                {"role": "assistant", "content": accumulated},
                {
                    "role": "user",
                    "content": (
                        "Продолжи предыдущий ответ строго со следующего символа без повторений, "
                        "извинений и вводных фраз."
                    ),
                },
            ]
        else:
            turn_messages = list(messages)

        req_payload: dict[str, Any] = {
            **base_extra,
            "model": model,
            "messages": turn_messages,
            "stream": True,
        }

        emitted_this_attempt = False
        need_continuation = False
        pre_attempts = max(1, 1 + max(0, int(max_pre_stream_retries)))
        head_buffer = ""
        head_flushed = not is_continuation

        pre_idx = 0
        stripped_cache_key = False
        while pre_idx < pre_attempts:
            if telemetry is not None:
                telemetry.record_request(model)
            finish_reason: str | None = None
            t_attempt_start = time.perf_counter()
            first_ttft_ms: float | None = None
            try:
                async with client.stream("POST", url, headers=headers, json=req_payload) as resp:
                    if telemetry is not None:
                        telemetry.record_response(resp.status_code, resp.headers)
                    if resp.status_code >= 400:
                        if resp.status_code in (400, 422) and not stripped_cache_key and "prompt_cache_key" in req_payload:
                            await resp.aread()
                            base_extra.pop("prompt_cache_key", None)
                            req_payload = {k: v for k, v in req_payload.items() if k != "prompt_cache_key"}
                            stripped_cache_key = True
                            continue
                        if resp.status_code in RETRYABLE_HTTP_STATUSES:
                            raise _RetryableStreamStatusError(resp.status_code, resp.headers)
                        raise _FatalStreamStatusError(resp.status_code)

                    async for event in _iter_openai_sse_events(resp):
                        if event.get("error"):
                            err_msg = str(
                                (event["error"].get("message") if isinstance(event["error"], dict) else event["error"])
                                or "stream_error"
                            )
                            if not emitted_this_attempt and not accumulated:
                                raise _RetryableStreamStatusError(502)
                            raise _MidStreamInterruptedError(f"sse_error:{err_msg}")

                        for choice in event.get("choices") or []:
                            if not isinstance(choice, dict):
                                continue
                            delta = choice.get("delta") or {}
                            if (
                                first_ttft_ms is None
                                and not is_continuation
                                and (delta.get("content") or delta.get("reasoning_content") or delta.get("tool_calls"))
                            ):
                                first_ttft_ms = (time.perf_counter() - t_attempt_start) * 1000.0
                            txt = delta.get("content")
                            if txt:
                                chunk = str(txt)
                                emitted_this_attempt = True
                                if not head_flushed:
                                    head_buffer += chunk
                                    if len(head_buffer) >= 64:
                                        deduped = dedupe_continuation_overlap(accumulated, head_buffer)
                                        head_buffer = ""
                                        head_flushed = True
                                        if deduped:
                                            accumulated += deduped
                                            yield deduped
                                else:
                                    accumulated += chunk
                                    yield chunk
                            fr = choice.get("finish_reason")
                            if fr:
                                finish_reason = str(fr)

                    if not head_flushed and head_buffer:
                        deduped = dedupe_continuation_overlap(accumulated, head_buffer)
                        head_buffer = ""
                        head_flushed = True
                        if deduped:
                            accumulated += deduped
                            yield deduped

                if telemetry is not None and not is_continuation:
                    telemetry.record_route_outcome(
                        eff_route_key,
                        ok=True,
                        ttft_ms=first_ttft_ms,
                        status_code=200,
                    )
                if finish_reason == "length" and accumulated.strip() and continuations_used < max_continuations:
                    need_continuation = True
                break

            except _FatalStreamStatusError as exc:
                if telemetry is not None:
                    telemetry.record_route_outcome(eff_route_key, ok=False, status_code=exc.status_code)
                raise httpx.HTTPStatusError(
                    f"HTTP {exc.status_code}",
                    request=httpx.Request("POST", url),
                    response=httpx.Response(exc.status_code),
                ) from exc

            except (_RetryableStreamStatusError, httpx.HTTPError, httpx.TimeoutException) as exc:
                if not head_flushed and head_buffer:
                    deduped = dedupe_continuation_overlap(accumulated, head_buffer)
                    head_buffer = ""
                    head_flushed = True
                    if deduped:
                        accumulated += deduped
                        yield deduped

                # Если текст уже пошёл пользователю, переключаемся в режим доклейки продолжения
                if accumulated.strip() and (emitted_this_attempt or is_continuation):
                    if continuations_used < max_continuations:
                        need_continuation = True
                        break
                    if telemetry is not None:
                        telemetry.record_route_outcome(
                            eff_route_key,
                            ok=False,
                            status_code=exc.status_code if isinstance(exc, _RetryableStreamStatusError) else None,
                        )
                    raise

                # Pre-stream фаза (ещё ни байта ответа не отдали пользователю): честно повторяем
                if pre_idx + 1 < pre_attempts:
                    if telemetry is not None:
                        telemetry.record_retry()
                    hdrs = exc.headers if isinstance(exc, _RetryableStreamStatusError) else None
                    ra = _parse_retry_after_sec(hdrs, cap_sec=2.0)
                    delay = ra if ra is not None else (0.25 * (pre_idx + 1) + random.uniform(0.02, 0.12))
                    await sleep_fn(delay)
                    pre_idx += 1
                    continue

                if telemetry is not None:
                    telemetry.record_route_outcome(
                        eff_route_key,
                        ok=False,
                        status_code=exc.status_code if isinstance(exc, _RetryableStreamStatusError) else None,
                    )
                if isinstance(exc, _RetryableStreamStatusError):
                    raise httpx.HTTPStatusError(
                        f"HTTP {exc.status_code}",
                        request=httpx.Request("POST", url),
                        response=httpx.Response(exc.status_code),
                    ) from exc
                raise

            except _MidStreamInterruptedError as exc:
                if not head_flushed and head_buffer:
                    deduped = dedupe_continuation_overlap(accumulated, head_buffer)
                    head_buffer = ""
                    head_flushed = True
                    if deduped:
                        accumulated += deduped
                        yield deduped
                if accumulated.strip() and continuations_used < max_continuations:
                    need_continuation = True
                    break
                raise httpx.ReadError(exc.reason) from exc

        if need_continuation and continuations_used < max_continuations:
            continuations_used += 1
            if telemetry is not None:
                telemetry.record_continuation()
            await sleep_fn(0.15)
            continue
        return


@dataclass
class NewApiChannelMonitor:
    """Мониторинг каналов, остатков и здоровья New-API с алертами в Telegram."""

    base_url: str | None
    admin_token: str | None
    user_id: str = "1"
    min_healthy_ratio: float = 0.15
    alert_cooldown_sec: float = 1800.0
    http_transport: httpx.AsyncBaseTransport | None = None
    _last_alert_monotonic: float = field(default=0.0, init=False, repr=False)
    _last_summary: dict[str, Any] | None = field(default=None, init=False, repr=False)

    @property
    def root_url(self) -> str | None:
        return normalize_new_api_root(self.base_url)

    @property
    def configured(self) -> bool:
        return bool(self.root_url and (self.admin_token or "").strip())

    async def fetch_summary(self, *, client: httpx.AsyncClient | None = None) -> dict[str, Any]:
        root = self.root_url
        tok = (self.admin_token or "").strip()
        if not root or not tok:
            return {
                "configured": False,
                "ok": False,
                "totalChannels": 0,
                "enabledChannels": 0,
                "disabledChannels": 0,
                "autoDisabledChannels": 0,
                "healthyRatio": 0.0,
                "models": {},
                "channels": [],
                "error": "New-API не настроен (NEW_API_BASE_URL / NEW_API_ADMIN_TOKEN).",
            }

        url = f"{root}/api/channel/"
        headers = {
            "Authorization": f"Bearer {tok}",
            "New-Api-User": str(self.user_id or "1").strip() or "1",
        }
        try:
            if client is not None and self.http_transport is None:
                resp = await client.get(url, params={"p": 0, "page_size": 200}, headers=headers, timeout=8.0)
            else:
                kw: dict[str, Any] = {"timeout": httpx.Timeout(8.0, connect=3.0)}
                if self.http_transport is not None:
                    kw["transport"] = self.http_transport
                async with httpx.AsyncClient(**kw) as local_client:
                    resp = await local_client.get(url, params={"p": 0, "page_size": 200}, headers=headers)
            if resp.status_code != 200:
                return {
                    "configured": True,
                    "ok": False,
                    "statusCode": resp.status_code,
                    "totalChannels": 0,
                    "enabledChannels": 0,
                    "disabledChannels": 0,
                    "autoDisabledChannels": 0,
                    "healthyRatio": 0.0,
                    "models": {},
                    "channels": [],
                    "error": f"New-API вернул статус {resp.status_code}.",
                }
            raw_json = resp.json()
        except (httpx.HTTPError, ValueError) as exc:
            return {
                "configured": True,
                "ok": False,
                "totalChannels": 0,
                "enabledChannels": 0,
                "disabledChannels": 0,
                "autoDisabledChannels": 0,
                "healthyRatio": 0.0,
                "models": {},
                "channels": [],
                "error": f"Ошибка запроса New-API: {type(exc).__name__}",
            }

        data_node = raw_json.get("data") if isinstance(raw_json, dict) else None
        if isinstance(data_node, dict) and isinstance(data_node.get("items"), list):
            raw_channels = data_node["items"]
        elif isinstance(data_node, list):
            raw_channels = data_node
        elif isinstance(raw_json, dict) and isinstance(raw_json.get("items"), list):
            raw_channels = raw_json["items"]
        else:
            raw_channels = []

        total = 0
        enabled = 0
        disabled = 0
        auto_disabled = 0
        models_acc: dict[str, dict[str, int]] = {}
        safe_channels: list[dict[str, Any]] = []

        for ch in raw_channels:
            if not isinstance(ch, dict):
                continue
            total += 1
            st = int(ch.get("status") or 0)
            if st == 1:
                enabled += 1
            elif st == 3:
                auto_disabled += 1
            else:
                disabled += 1

            raw_models = str(ch.get("models") or "")
            m_list = [m.strip() for m in raw_models.split(",") if m.strip()]
            for m_name in m_list:
                bucket = models_acc.setdefault(m_name, {"total": 0, "enabled": 0, "autoDisabled": 0})
                bucket["total"] += 1
                if st == 1:
                    bucket["enabled"] += 1
                elif st == 3:
                    bucket["autoDisabled"] += 1

            safe_channels.append(
                {
                    "id": ch.get("id"),
                    "name": str(ch.get("name") or f"channel-{ch.get('id') or total}"),
                    "type": ch.get("type"),
                    "status": st,
                    "statusLabel": "enabled" if st == 1 else ("auto_disabled" if st == 3 else "disabled"),
                    "models": m_list,
                    "balance": ch.get("balance"),
                    "usedQuota": ch.get("used_quota"),
                    "responseTimeMs": ch.get("response_time"),
                    "priority": ch.get("priority"),
                    "weight": ch.get("weight"),
                }
            )

        ratio = round(enabled / total, 3) if total > 0 else 0.0
        models_out: dict[str, dict[str, Any]] = {}
        for m_name, cnt in models_acc.items():
            m_tot = cnt["total"]
            m_en = cnt["enabled"]
            m_ratio = round(m_en / m_tot, 3) if m_tot > 0 else 0.0
            models_out[m_name] = {
                "total": m_tot,
                "enabled": m_en,
                "autoDisabled": cnt["autoDisabled"],
                "healthyRatio": m_ratio,
                "lowStock": bool(m_tot > 0 and (m_en == 0 or (m_tot >= 2 and m_ratio < self.min_healthy_ratio))),
            }

        summary = {
            "configured": True,
            "ok": True,
            "totalChannels": total,
            "enabledChannels": enabled,
            "disabledChannels": disabled,
            "autoDisabledChannels": auto_disabled,
            "healthyRatio": ratio,
            "minHealthyRatio": self.min_healthy_ratio,
            "models": models_out,
            "channels": safe_channels,
        }
        self._last_summary = summary
        return summary

    async def check_and_alert(
        self,
        telegram: Any | None,
        *,
        client: httpx.AsyncClient | None = None,
    ) -> dict[str, Any]:
        summary = await self.fetch_summary(client=client)
        if not summary.get("configured") or not summary.get("ok"):
            return summary
        total = int(summary.get("totalChannels") or 0)
        if total <= 0:
            return summary

        ratio = float(summary.get("healthyRatio") or 0.0)
        low_models = [
            f"{m}: {info['enabled']}/{info['total']}"
            for m, info in (summary.get("models") or {}).items()
            if isinstance(info, dict) and info.get("lowStock")
        ]
        should_alert = ratio < self.min_healthy_ratio or bool(low_models)
        if not should_alert:
            return summary

        now = time.monotonic()
        if now - self._last_alert_monotonic < self.alert_cooldown_sec:
            return summary

        if telegram is not None and hasattr(telegram, "notify_admin_alert"):
            lines = [
                f"Живых каналов New-API: {summary.get('enabledChannels', 0)}/{total} ({int(round(ratio * 100))}%)",
                f"Авто-отключено (429/баланс): {summary.get('autoDisabledChannels', 0)}",
            ]
            if low_models:
                lines.append("Модели с дефицитом ключей: " + ", ".join(low_models[:12]))
            sent = bool(await telegram.notify_admin_alert("⚠️ Низкий остаток API-ключей в New-API", "\n".join(lines)))
            if sent:
                self._last_alert_monotonic = now
                summary = {**summary, "alertSent": True}
        return summary
