"""Умное хранилище API-ключей ИИ в PostgreSQL: 3 пула (бесплатные / платные / Decision 1),
автоопределение провайдера и эндпоинта по вставке, zero-token проверка и авто-свалка исчерпанных ключей.
"""

from __future__ import annotations

import base64
from datetime import datetime, timezone
import hashlib
import hmac
import json
import os
import re
import threading
import time
from typing import Any
from urllib.parse import urlparse
import uuid

import httpx

VALID_KEY_POOLS: tuple[str, ...] = ("free", "paid", "decision")

POOL_LABELS: dict[str, str] = {
    "free": "Бесплатные модели",
    "paid": "Платные модели",
    "decision": "Gemini Decision 1",
}

PROVIDER_LABELS: dict[str, str] = {
    "gemini": "Google Gemini",
    "openai": "OpenAI",
    "anthropic": "Anthropic Claude",
    "openrouter": "OpenRouter",
    "deepseek": "DeepSeek",
    "onekey": "OneKey AI",
    "teamorouter": "TeamoRouter",
    "groq": "Groq",
    "xai": "xAI Grok",
    "gigachat": "GigaChat",
    "new_api": "New-API Шлюз",
    "openai_compatible": "OpenAI-Compatible",
}

_DEFAULT_BASE_URLS: dict[str, str] = {
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai",
    "openai": "https://api.openai.com/v1",
    "anthropic": "https://api.anthropic.com/v1",
    "openrouter": "https://openrouter.ai/api/v1",
    "deepseek": "https://api.deepseek.com/v1",
    "onekey": "https://api.onekey-ai.lol/v1",
    "teamorouter": "https://api.teamorouter.com/v1",
    "groq": "https://api.groq.com/openai/v1",
    "xai": "https://api.x.ai/v1",
    "gigachat": "https://contest.ctai.dev/v1",
}

_DECISION_BASE_URL = "https://generativelanguage.googleapis.com/v1beta"

_POOL_DEFAULT_MODELS: dict[tuple[str, str], tuple[str, ...]] = {
    ("decision", "gemini"): ("gemini-decision-1",),
    ("free", "gigachat"): ("gigachat3", "gigachat3-pro", "gigachat3.5-432b", "gigachat4-37b"),
    ("free", "gemini"): ("gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemma-4-31b-it"),
    ("paid", "onekey"): (
        "claude-opus-5-5",
        "claude-sonnet-5-5",
        "claude-haiku-5-5",
        "gpt-6-astra",
        "gpt-6.1-sol",
        "gpt-6-luna",
        "deepseek-v4-pro",
        "deepseek-flash",
    ),
    ("paid", "anthropic"): ("claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5"),
    ("paid", "openai"): ("gpt-6-astra", "gpt-6.1-sol", "gpt-6-luna"),
    ("paid", "deepseek"): ("deepseek-v4-pro", "deepseek-flash"),
    ("paid", "gemini"): (
        "gemini-3.6-flash",
        "gemini-3.5-flash",
        "gemini-3.5-flash-lite",
        "gemini-3.1-flash-lite",
        "gemini-3-flash-preview",
        "gemma-4-31b-it",
    ),
}

_QUOTA_EXHAUSTION_PHRASES: tuple[str, ...] = (
    "insufficient_quota",
    "quota_exceeded",
    "exceeded your current quota",
    "resource_exhausted",
    "billing_hard_limit_reached",
    "billing",
    "out of credits",
    "insufficient credit",
    "credit balance is too low",
    "balance",
    "exhausted",
    "hard limit",
    "spend limit",
    "account deactivated",
    "expired api key",
    "api key expired",
    "квота",
    "баланс",
    "закончил",
    "исчерпан",
)

_MODEL_ACCESS_DENIED_PHRASES: tuple[str, ...] = (
    "model_not_allowed",
    "model not allowed",
    "not allowed to use model",
    "not allowed for model",
    "do not have access to",
    "does not have access to",
    "access to model",
    "unsupported model",
    "model_not_found",
    "not subscribed to this model",
    "plan does not include",
    "unavailable for your plan",
)

_ENV_LINE_RE = re.compile(r"^(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.+)$")
_URL_RE = re.compile(r"https?://[^\s'\",;<>]+", re.IGNORECASE)
_BEARER_RE = re.compile(r"(?:authorization\s*:\s*)?bearer\s+([A-Za-z0-9._:/~+=-]{12,})", re.IGNORECASE)
_JSON_KV_RE = re.compile(
    r'"?(api_key|apikey|apiKey|key|token|base_url|baseUrl|url|label|name|provider|model)"?\s*:\s*"([^"]+)"',
    re.IGNORECASE,
)


def _utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def normalize_pool(raw: str | None) -> str:
    clean = str(raw or "paid").strip().lower()
    if clean in VALID_KEY_POOLS:
        return clean
    if clean in {"бесплатные", "free_models"}:
        return "free"
    if clean in {"платные", "paid_models"}:
        return "paid"
    if clean in {"decision1", "gemini_decision", "gemini-decision-1", "router"}:
        return "decision"
    return "paid"


def key_sha256(raw_key: str) -> str:
    return hashlib.sha256(str(raw_key or "").strip().encode("utf-8")).hexdigest()


def mask_api_key(raw_key: str) -> str:
    clean = str(raw_key or "").strip()
    n = len(clean)
    if n <= 4:
        return "****"
    if n <= 10:
        return f"{clean[:2]}...{clean[-4:]}"
    if clean.startswith("sk-teamo-"):
        return f"sk-teamo-...{clean[-4:]}"
    if clean.startswith("sk-ant-"):
        return f"sk-ant-...{clean[-4:]}"
    if clean.startswith("sk-or-v1-"):
        return f"sk-or-...{clean[-4:]}"
    if clean.startswith("sk-proj-"):
        return f"sk-proj-...{clean[-4:]}"
    if clean.startswith("AIza"):
        return f"AIza...{clean[-4:]}"
    if clean.startswith("AQ."):
        return f"AQ....{clean[-4:]}"
    if clean.startswith("gsk_"):
        return f"gsk_...{clean[-4:]}"
    return f"{clean[:4]}...{clean[-4:]}"


def _derive_vault_keys(secret: str) -> tuple[bytes, bytes]:
    raw_secret = (secret or "").strip() or "vektor-ai-vault-default-secret"
    dk = hashlib.pbkdf2_hmac(
        "sha256",
        raw_secret.encode("utf-8"),
        b"vektor-ai-key-vault-v1",
        10_000,
        dklen=64,
    )
    return dk[:32], dk[32:]


def _keystream(enc_key: bytes, nonce: bytes, length: int) -> bytes:
    blocks: list[bytes] = []
    counter = 0
    total = 0
    while total < length:
        digest = hashlib.sha256(enc_key + nonce + counter.to_bytes(4, "big")).digest()
        blocks.append(digest)
        total += len(digest)
        counter += 1
    return b"".join(blocks)[:length]


def encrypt_secret(plaintext: str, *, enc_key: bytes, mac_key: bytes) -> str:
    data = str(plaintext or "").encode("utf-8")
    nonce = os.urandom(16)
    stream = _keystream(enc_key, nonce, len(data))
    ct = bytes(a ^ b for a, b in zip(data, stream))
    tag = hmac.new(mac_key, nonce + ct, hashlib.sha256).digest()
    token = base64.urlsafe_b64encode(nonce + tag + ct).decode("ascii")
    return f"v1:{token}"


def decrypt_secret(payload: str, *, enc_key: bytes, mac_key: bytes) -> str:
    raw = str(payload or "").strip()
    if not raw.startswith("v1:"):
        raise ValueError("Unsupported encrypted payload version")
    blob = base64.urlsafe_b64decode(raw[3:].encode("ascii"))
    if len(blob) < 48:
        raise ValueError("Corrupted encrypted payload")
    nonce = blob[:16]
    tag = blob[16:48]
    ct = blob[48:]
    expected = hmac.new(mac_key, nonce + ct, hashlib.sha256).digest()
    if not hmac.compare_digest(tag, expected):
        raise ValueError("MAC verification failed")
    stream = _keystream(enc_key, nonce, len(ct))
    pt = bytes(a ^ b for a, b in zip(ct, stream))
    return pt.decode("utf-8")


def _strip_quotes(val: str) -> str:
    s = val.strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in {"'", '"'}:
        return s[1:-1].strip()
    return s


def _normalize_base_url(raw_url: str | None, provider: str, pool: str) -> str:
    url = str(raw_url or "").strip().rstrip("/")
    if pool == "decision" and (not url or "googleapis.com" in url.lower()):
        return _DECISION_BASE_URL
    if not url:
        return _DEFAULT_BASE_URLS.get(provider, "")
    if provider == "gemini" and pool != "decision" and "generativelanguage.googleapis.com" in url.lower():
        if url.lower().endswith("/v1beta"):
            return f"{url}/openai"
    return url


def _detect_key_prefix_provider(raw_key: str) -> str:
    s = str(raw_key or "").strip()
    if s.startswith("sk-teamo-"):
        return "teamorouter"
    if s.startswith(("AIza", "AQ.")):
        return "gemini"
    if s.startswith("sk-ant-"):
        return "anthropic"
    if s.startswith("sk-or-"):
        return "openrouter"
    if s.startswith("gsk_"):
        return "groq"
    if s.startswith("xai-"):
        return "xai"
    return ""


def _url_domain_provider(url: str) -> str:
    low = str(url or "").lower()
    if not low:
        return ""
    if "teamorouter" in low or "teamo" in low:
        return "teamorouter"
    if "onekey" in low:
        return "onekey"
    if "contest.ctai.dev" in low or "gigachat" in low:
        return "gigachat"
    if "generativelanguage.googleapis.com" in low or "aiplatform.googleapis.com" in low:
        return "gemini"
    if "anthropic.com" in low:
        return "anthropic"
    if "openrouter.ai" in low:
        return "openrouter"
    if "api.deepseek.com" in low:
        return "deepseek"
    if "groq.com" in low:
        return "groq"
    if "x.ai" in low:
        return "xai"
    if "api.openai.com" in low:
        return "openai"
    if "new-api" in low or "new_api" in low or ":3000" in low:
        return "new_api"
    return ""


def _env_name_provider(env_hint: str) -> str:
    low = str(env_hint or "").lower()
    if not low:
        return ""
    if "teamo" in low:
        return "teamorouter"
    if "onekey" in low:
        return "onekey"
    if "gemini" in low or "google_api" in low:
        return "gemini"
    if "anthropic" in low or "claude" in low:
        return "anthropic"
    if "openrouter" in low:
        return "openrouter"
    if "deepseek" in low:
        return "deepseek"
    if "groq" in low:
        return "groq"
    if "grok" in low or "xai" in low:
        return "xai"
    if "gigachat" in low:
        return "gigachat"
    if "new_api" in low or "new-api" in low:
        return "new_api"
    if "openai" in low:
        return "openai"
    return ""


def _detect_provider(
    raw_key: str,
    *,
    pool: str,
    url_hint: str = "",
    env_hint: str = "",
    provider_override: str = "",
) -> str:
    if provider_override:
        clean_p = provider_override.strip().lower()
        if clean_p == "teamo":
            clean_p = "teamorouter"
        if clean_p in PROVIDER_LABELS or clean_p == "openai_compatible":
            return clean_p

    if pool == "decision":
        return "gemini"

    url_low = str(url_hint or "").lower()
    env_low = str(env_hint or "").lower()

    prefix_prov = _detect_key_prefix_provider(raw_key)
    if prefix_prov:
        return prefix_prov

    if "teamorouter" in url_low or "teamo" in url_low or "teamorouter" in env_low or "teamo" in env_low:
        return "teamorouter"
    if "onekey" in url_low or "onekey" in env_low:
        return "onekey"
    if "contest.ctai.dev" in url_low or "gigachat" in env_low or "gigachat" in url_low:
        return "gigachat"
    if "generativelanguage.googleapis.com" in url_low or "gemini" in env_low:
        return "gemini"
    if "anthropic.com" in url_low or "anthropic" in env_low or "claude" in env_low:
        return "anthropic"
    if "openrouter.ai" in url_low or "openrouter" in env_low:
        return "openrouter"
    if "api.deepseek.com" in url_low or "deepseek" in env_low or "dsh_" in env_low:
        return "deepseek"
    if "groq.com" in url_low or "groq" in env_low:
        return "groq"
    if "x.ai" in url_low or "grok" in env_low:
        return "xai"
    if "new_api" in env_low or "new-api" in env_low or ":3000" in url_low:
        return "new_api"
    if raw_key.startswith("sk-proj-") or raw_key.startswith("sk-svcacct-"):
        return "openai_compatible" if (url_low and "openai.com" not in url_low) else "openai"
    if "api.openai.com" in url_low or "openai" in env_low:
        return "openai"
    if url_low:
        return "openai_compatible"
    if raw_key.startswith("sk-"):
        return "openai"
    return "openai_compatible"


def _looks_like_api_key(token: str) -> bool:
    s = _strip_quotes(token).strip(",;")
    if not s or len(s) < 12 or len(s) > 320:
        return False
    if s.startswith(("http://", "https://")):
        return False
    low = s.lower()
    if low in {"bearer", "authorization", "api_key", "apikey", "key", "token", "true", "false", "null"}:
        return False
    if s.startswith(("AIza", "AQ.", "sk-", "gsk_", "xai-", "hf_", "rk_", "vk_")):
        return True
    has_alpha = any(c.isalpha() for c in s)
    has_digit = any(c.isdigit() for c in s)
    return has_alpha and has_digit and len(s) >= 16 and re.fullmatch(r"[A-Za-z0-9._:/~+=-]+", s) is not None


def _split_models_csv(raw: Any) -> list[str]:
    if isinstance(raw, (list, tuple)):
        parts = [str(x or "").strip() for x in raw]
    else:
        parts = [x.strip() for x in re.split(r"[,;\s]+", str(raw or ""))]
    out: list[str] = []
    seen: set[str] = set()
    for p in parts:
        clean = p.strip()
        if clean and clean not in seen:
            seen.add(clean)
            out.append(clean)
    return out


def parse_smart_key_input(
    raw_text: str,
    *,
    pool: str = "paid",
    base_url_override: str = "",
    models_override: str | list[str] = "",
    label_override: str = "",
    provider_override: str = "",
) -> list[dict[str, Any]]:
    """Интеллектуально разбирает вставку ключей из любого формата (.env, списки, URL|ключ, Bearer, JSON)."""
    eff_pool = normalize_pool(pool)
    global_base = str(base_url_override or "").strip().rstrip("/")
    global_models = _split_models_csv(models_override)
    global_label = str(label_override or "").strip()[:80]
    global_prov = str(provider_override or "").strip().lower()

    parsed_items: list[dict[str, Any]] = []
    seen_hashes: set[str] = set()

    ctx_base_url = global_base
    ctx_env_hint = ""

    def _add_candidate(
        raw_k: str,
        *,
        line_url: str = "",
        line_models: list[str] | None = None,
        line_label: str = "",
        env_hint: str = "",
        prov_hint: str = "",
    ) -> None:
        clean_k = _strip_quotes(raw_k).strip(",;")
        if not clean_k or len(clean_k) < 10:
            return
        kh = key_sha256(clean_k)
        if kh in seen_hashes:
            return
        seen_hashes.add(kh)

        prefix_prov = _detect_key_prefix_provider(clean_k)
        explicit_url = line_url or global_base
        ctx_url_for_item = ctx_base_url
        ctx_prov = _url_domain_provider(ctx_url_for_item)
        if not explicit_url and ctx_url_for_item:
            env_prov = _env_name_provider(env_hint)
            if prefix_prov and ctx_prov != prefix_prov:
                # Не переносим чужой контекстный URL (например, teamorouter) на AIza/sk-ant-/sk-or-/sk-teamo- ключ
                ctx_url_for_item = ""
            elif env_prov and ctx_prov and ctx_prov not in {"new_api", env_prov}:
                ctx_url_for_item = ""

        eff_url_hint = explicit_url or ctx_url_for_item
        eff_env_hint = env_hint or ("" if (prefix_prov or line_url) else ctx_env_hint)
        eff_prov = _detect_provider(
            clean_k,
            pool=eff_pool,
            url_hint=eff_url_hint,
            env_hint=eff_env_hint,
            provider_override=prov_hint or global_prov,
        )
        eff_base = _normalize_base_url(eff_url_hint, eff_prov, eff_pool)
        eff_models = list(line_models or []) or list(global_models)
        if not eff_models:
            eff_models = list(_POOL_DEFAULT_MODELS.get((eff_pool, eff_prov), ()))

        masked = mask_api_key(clean_k)
        prov_title = PROVIDER_LABELS.get(eff_prov, eff_prov.upper())
        eff_label = (
            line_label.strip()[:80]
            or global_label
            or f"{prov_title} ({masked})"
        )
        parsed_items.append(
            {
                "pool": eff_pool,
                "apiKey": clean_k,
                "keyHash": kh,
                "keyMasked": masked,
                "provider": eff_prov,
                "providerLabel": prov_title,
                "baseUrl": eff_base,
                "models": eff_models,
                "label": eff_label,
            }
        )

    raw_stripped = str(raw_text or "").strip()
    if raw_stripped.startswith(("[", "{")):
        try:
            loaded_json = json.loads(raw_stripped)
        except json.JSONDecodeError:
            loaded_json = None
        json_items: list[dict[str, Any]] = []
        if isinstance(loaded_json, list):
            json_items = [x for x in loaded_json if isinstance(x, dict)]
        elif isinstance(loaded_json, dict):
            if isinstance(loaded_json.get("keys"), list):
                json_items = [x for x in loaded_json["keys"] if isinstance(x, dict)]
            elif any(k in loaded_json for k in ("api_key", "apiKey", "key", "token")):
                json_items = [loaded_json]
        if json_items:
            for obj in json_items:
                jk = str(obj.get("api_key") or obj.get("apiKey") or obj.get("key") or obj.get("token") or "").strip()
                if jk:
                    _add_candidate(
                        jk,
                        line_url=str(obj.get("base_url") or obj.get("baseUrl") or obj.get("url") or "").strip(),
                        line_models=_split_models_csv(obj.get("models") or obj.get("model") or ""),
                        line_label=str(obj.get("label") or obj.get("name") or "").strip(),
                        prov_hint=str(obj.get("provider") or "").strip(),
                    )
            if parsed_items:
                return parsed_items

    lines = str(raw_text or "").splitlines()
    for raw_line in lines:
        line = raw_line.strip()
        if not line or line.startswith("#") or line.startswith("//"):
            continue

        # Убираем хвостовой inline-комментарий, если это не URL-фрагмент
        if " #" in line and not line.startswith("{"):
            line = line.split(" #", 1)[0].strip()

        # 1. Формат .env: KEY=VALUE
        env_m = _ENV_LINE_RE.match(line)
        if env_m:
            var_name = env_m.group(1).strip()
            var_upper = var_name.upper()
            val = _strip_quotes(env_m.group(2))
            if not val:
                continue
            if "BASE_URL" in var_upper or var_upper.endswith("_URL"):
                if val.startswith(("http://", "https://")):
                    ctx_base_url = val.rstrip("/")
                    ctx_env_hint = var_name
                continue
            if var_upper in {"NEW_API_MODELS", "MODELS", "MODEL"} or var_upper.endswith("_MODEL"):
                continue
            for sub in re.split(r"[,;]+", val):
                sub_clean = sub.strip()
                if _looks_like_api_key(sub_clean):
                    _add_candidate(sub_clean, env_hint=var_name)
            continue

        # 2. JSON-строка {"api_key": "...", "base_url": "..."}
        if line.startswith("{") and ":" in line:
            try:
                obj = json.loads(line.rstrip(","))
            except json.JSONDecodeError:
                obj = None
            if isinstance(obj, dict):
                jk = str(obj.get("api_key") or obj.get("apiKey") or obj.get("key") or obj.get("token") or "").strip()
                if jk:
                    _add_candidate(
                        jk,
                        line_url=str(obj.get("base_url") or obj.get("baseUrl") or obj.get("url") or "").strip(),
                        line_models=_split_models_csv(obj.get("models") or obj.get("model") or ""),
                        line_label=str(obj.get("label") or obj.get("name") or "").strip(),
                        prov_hint=str(obj.get("provider") or "").strip(),
                    )
                    continue
            kv_map: dict[str, str] = {}
            for km in _JSON_KV_RE.finditer(line):
                kv_map[km.group(1).lower()] = km.group(2).strip()
            jk = kv_map.get("api_key") or kv_map.get("apikey") or kv_map.get("key") or kv_map.get("token") or ""
            if jk:
                _add_candidate(
                    jk,
                    line_url=kv_map.get("base_url") or kv_map.get("baseurl") or kv_map.get("url") or "",
                    line_models=_split_models_csv(kv_map.get("model") or ""),
                    line_label=kv_map.get("label") or kv_map.get("name") or "",
                    prov_hint=kv_map.get("provider") or "",
                )
                continue

        # 3. Заголовок Authorization: Bearer <KEY>
        bearer_m = _BEARER_RE.search(line)
        if bearer_m:
            urls = _URL_RE.findall(line)
            _add_candidate(bearer_m.group(1), line_url=urls[0] if urls else "")
            continue

        # 4. Строка только с URL -> контекстный base_url для следующих строк
        urls_in_line = _URL_RE.findall(line)
        if urls_in_line and line.rstrip("/") == urls_in_line[0].rstrip("/"):
            ctx_base_url = urls_in_line[0].rstrip("/")
            ctx_env_hint = ""
            continue

        # 5. Табличный/разделительный формат: label | key | url | models или url key
        if "|" in line or "\t" in line:
            cols = [c.strip() for c in re.split(r"[|\t]+", line) if c.strip()]
            line_url = ""
            line_keys: list[str] = []
            line_label = ""
            line_models: list[str] = []
            for col in cols:
                if col.startswith(("http://", "https://")):
                    line_url = col.rstrip("/")
                elif _looks_like_api_key(col):
                    line_keys.append(col)
                elif "," in col and all("/" not in p for p in col.split(",")):
                    line_models.extend(_split_models_csv(col))
                elif not line_label:
                    line_label = col
                else:
                    line_models.extend(_split_models_csv(col))
            for lk in line_keys:
                _add_candidate(lk, line_url=line_url, line_models=line_models, line_label=line_label)
            continue

        # 6. Обычная строка: один ключ, несколько ключей через запятую/пробел, или пара "url key"
        parts = [p.strip() for p in re.split(r"[,;\s]+", line) if p.strip()]
        line_url = urls_in_line[0].rstrip("/") if urls_in_line else ""
        for part in parts:
            if _looks_like_api_key(part):
                _add_candidate(part, line_url=line_url)

    return parsed_items


def classify_key_failure(
    status_code: int | None,
    *,
    error_body: str = "",
    consecutive_429: int = 0,
) -> tuple[bool, str]:
    """Определяет, нужно ли немедленно отправить ключ на свалку (`should_trash, reason_ru`)."""
    body_low = str(error_body or "").lower()
    if status_code == 402:
        return True, "Закончился баланс / требуется оплата (HTTP 402)"
    if status_code == 401:
        return True, "Невалидный или отозванный ключ (HTTP 401)"
    if status_code == 403:
        if any(phrase in body_low for phrase in _QUOTA_EXHAUSTION_PHRASES):
            return True, "Закончилась квота / доступ отключён (HTTP 403)"
        if any(phrase in body_low for phrase in _MODEL_ACCESS_DENIED_PHRASES):
            return False, "Ключ не имеет доступа к этой модели (HTTP 403)"
        return True, "Невалидный или отозванный ключ (HTTP 403)"
    if status_code == 429:
        if any(phrase in body_low for phrase in _QUOTA_EXHAUSTION_PHRASES):
            return True, "Закончилась квота / токены (HTTP 429)"
        if consecutive_429 >= 3:
            return True, "Ключ исчерпан — 3+ подряд ошибок 429"
        return False, "Временный лимит RPM (HTTP 429)"
    if status_code == 400 and any(phrase in body_low for phrase in ("api key not valid", "invalid api key", "api_key_invalid")):
        return True, "Невалидный API-ключ (HTTP 400)"
    if status_code is not None and status_code >= 500:
        return False, f"Временный сбой провайдера (HTTP {status_code})"
    if status_code is None:
        return False, "Сетевая ошибка соединения"
    return False, f"Ошибка HTTP {status_code}"


async def probe_key_live(
    api_key: str,
    *,
    pool: str,
    provider: str,
    base_url: str,
    http_client: httpx.AsyncClient | None = None,
    http_transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, Any]:
    """Бесплатная (zero-token) проверка ключа через GET /models без траты генерации."""
    clean_k = str(api_key or "").strip()
    prov = str(provider or "").strip().lower()
    eff_pool = normalize_pool(pool)
    base = _normalize_base_url(base_url, prov, eff_pool).rstrip("/")

    if prov == "gemini" and (not base or "generativelanguage.googleapis.com" in base.lower()):
        probe_url = f"{_DECISION_BASE_URL}/models"
        headers = {"x-goog-api-key": clean_k}
        kind = "gemini"
    elif prov == "anthropic" and "anthropic.com" in base.lower():
        probe_url = f"{base}/models"
        headers = {"x-api-key": clean_k, "anthropic-version": "2023-06-01"}
        kind = "anthropic"
    else:
        probe_url = f"{base}/models"
        headers = {"Authorization": f"Bearer {clean_k}"}
        kind = "openai"

    try:
        if http_client is not None and http_transport is None:
            resp = await http_client.get(probe_url, headers=headers, timeout=4.5)
        else:
            kw: dict[str, Any] = {"timeout": httpx.Timeout(4.5, connect=2.5)}
            if http_transport is not None:
                kw["transport"] = http_transport
            async with httpx.AsyncClient(**kw) as lc:
                resp = await lc.get(probe_url, headers=headers)
    except (httpx.HTTPError, ValueError) as exc:
        return {
            "ok": False,
            "alive": True,
            "shouldTrash": False,
            "statusCode": None,
            "discoveredModels": [],
            "reason": f"Нет ответа при проверке ({type(exc).__name__}); ключ сохранён",
        }

    sc = int(resp.status_code)
    if sc == 200:
        discovered: list[str] = []
        try:
            body = resp.json()
        except ValueError:
            body = {}
        if isinstance(body, dict):
            for item in body.get("data") or []:
                if isinstance(item, dict) and item.get("id"):
                    discovered.append(str(item["id"]).strip())
            for item in body.get("models") or []:
                if isinstance(item, dict) and item.get("name"):
                    name_val = str(item["name"]).strip()
                    if name_val.startswith("models/"):
                        name_val = name_val[7:]
                    if name_val:
                        discovered.append(name_val)
        return {
            "ok": True,
            "alive": True,
            "shouldTrash": False,
            "statusCode": 200,
            "discoveredModels": list(dict.fromkeys(discovered))[:30],
            "reason": f"Ключ рабочий (HTTP 200 · {kind})",
        }

    if sc == 404:
        return {
            "ok": True,
            "alive": True,
            "shouldTrash": False,
            "statusCode": 404,
            "discoveredModels": [],
            "reason": "Эндпоинт /models не поддерживается прокси; ключ сохранён активным",
        }

    should_trash, reason = classify_key_failure(sc, error_body=resp.text[:500], consecutive_429=1)
    return {
        "ok": False,
        "alive": not should_trash,
        "shouldTrash": should_trash,
        "transient": sc == 429 or sc >= 500,
        "statusCode": sc,
        "discoveredModels": [],
        "reason": reason,
    }


def _extract_domain(base_url: str) -> str:
    raw = str(base_url or "").strip()
    if not raw:
        return ""
    try:
        return (urlparse(raw).netloc or raw).strip()
    except ValueError:
        return raw


class AiKeyVault:
    """PostgreSQL-хранилище и авто-ротация API-ключей для 3 пулов (бесплатные / платные / Decision 1)."""

    def __init__(self, store: Any, *, secret: str = "") -> None:
        self.store = store
        self._enc_key, self._mac_key = _derive_vault_keys(
            secret
            or str(getattr(store, "database_url", "") or "")
            or os.environ.get("SESSION_SECRET", "")
        )
        self._lock = threading.Lock()
        self._rr_cursors: dict[str, int] = {}
        self._session_pins: dict[str, str] = {}

    @staticmethod
    def _parse_models(raw_json: Any) -> list[str]:
        if isinstance(raw_json, list):
            return [str(x).strip() for x in raw_json if str(x).strip()]
        try:
            data = json.loads(str(raw_json or "[]"))
            return [str(x).strip() for x in data if str(x).strip()] if isinstance(data, list) else []
        except (ValueError, TypeError):
            return []

    @classmethod
    def _row_to_public(cls, row: dict[str, Any], *, now_ts: float | None = None) -> dict[str, Any]:
        ts = now_ts if now_ts is not None else time.time()
        st = str(row["status"] or "active")
        cd_until = float(row.get("cooldown_until") or 0.0)
        if st == "cooldown" and cd_until <= ts:
            st = "active"
            cd_rem = 0
        elif st == "cooldown":
            cd_rem = max(0, int(round(cd_until - ts)))
        else:
            cd_rem = 0

        pool = normalize_pool(row.get("pool"))
        prov = str(row.get("provider") or "openai_compatible")
        base_url = str(row.get("base_url") or "")
        return {
            "id": str(row["id"]),
            "pool": pool,
            "poolLabel": POOL_LABELS.get(pool, pool),
            "label": str(row.get("label") or row.get("key_masked") or ""),
            "provider": prov,
            "providerLabel": PROVIDER_LABELS.get(prov, prov.upper()),
            "baseUrl": base_url,
            "domain": _extract_domain(base_url),
            "models": cls._parse_models(row.get("models_json")),
            "keyHash": str(row.get("key_hash") or ""),
            "keyMasked": str(row.get("key_masked") or "****"),
            "status": st,
            "trashReason": str(row.get("trash_reason") or ""),
            "requests": int(row.get("requests") or 0),
            "successCount": int(row.get("success_count") or 0),
            "errorCount": int(row.get("error_count") or 0),
            "rateLimitedCount": int(row.get("rate_limited_count") or 0),
            "consecutiveErrors": int(row.get("consecutive_errors") or 0),
            "consecutive429": int(row.get("consecutive_429") or 0),
            "cooldownRemainingSec": cd_rem,
            "lastError": str(row.get("last_error") or ""),
            "lastUsedAt": row.get("last_used_at"),
            "trashedAt": row.get("trashed_at"),
            "createdAt": row.get("created_at"),
            "updatedAt": row.get("updated_at"),
        }

    def preview_keys(
        self,
        raw_text: str,
        *,
        pool: str = "paid",
        base_url: str = "",
        models: str | list[str] = "",
        label: str = "",
        provider: str = "",
    ) -> list[dict[str, Any]]:
        parsed = parse_smart_key_input(
            raw_text,
            pool=pool,
            base_url_override=base_url,
            models_override=models,
            label_override=label,
            provider_override=provider,
        )
        if not parsed:
            return []
        eff_pool = parsed[0]["pool"]
        existing_by_hash: dict[str, dict[str, Any]] = {}
        with self.store.connection() as conn:
            rows = conn.execute(
                "SELECT id, key_hash, status, trash_reason FROM ta_ai_key_vault WHERE pool = %s",
                (eff_pool,),
            ).fetchall()
            for r in rows:
                existing_by_hash[str(r["key_hash"])] = dict(r)
        out: list[dict[str, Any]] = []
        for item in parsed:
            ex = existing_by_hash.get(item["keyHash"])
            out.append(
                {
                    "pool": item["pool"],
                    "poolLabel": POOL_LABELS.get(item["pool"], item["pool"]),
                    "keyMasked": item["keyMasked"],
                    "provider": item["provider"],
                    "providerLabel": item["providerLabel"],
                    "baseUrl": item["baseUrl"],
                    "models": item["models"],
                    "label": item["label"],
                    "duplicate": ex is not None,
                    "existingStatus": str(ex["status"]) if ex else None,
                }
            )
        return out

    async def add_keys(
        self,
        raw_text: str,
        *,
        pool: str = "paid",
        base_url: str = "",
        models: str | list[str] = "",
        label: str = "",
        provider: str = "",
        probe: bool = False,
        http_client: httpx.AsyncClient | None = None,
        http_transport: httpx.AsyncBaseTransport | None = None,
    ) -> dict[str, Any]:
        parsed = parse_smart_key_input(
            raw_text,
            pool=pool,
            base_url_override=base_url,
            models_override=models,
            label_override=label,
            provider_override=provider,
        )
        if not parsed:
            return {"added": 0, "trashedOnAdd": 0, "duplicates": 0, "items": []}

        eff_pool = parsed[0]["pool"]
        existing_hashes: set[str] = set()
        with self.store.connection() as conn:
            for r in conn.execute(
                "SELECT key_hash FROM ta_ai_key_vault WHERE pool = %s",
                (eff_pool,),
            ).fetchall():
                existing_hashes.add(str(r["key_hash"]))

        duplicates = 0
        to_insert: list[dict[str, Any]] = []
        for item in parsed:
            if item["keyHash"] in existing_hashes:
                duplicates += 1
                continue
            existing_hashes.add(item["keyHash"])
            to_insert.append(item)

        added_items: list[dict[str, Any]] = []
        trashed_on_add = 0

        for item in to_insert:
            status_val = "active"
            trash_reason = ""
            last_error_val = ""
            cooldown_until_val = 0.0
            trashed_at: str | None = None
            models_list = list(item["models"])

            if probe:
                pr = await probe_key_live(
                    item["apiKey"],
                    pool=item["pool"],
                    provider=item["provider"],
                    base_url=item["baseUrl"],
                    http_client=http_client,
                    http_transport=http_transport,
                )
                if pr.get("shouldTrash"):
                    status_val = "trash"
                    trash_reason = str(pr.get("reason") or "Проверка при добавлении не пройдена")
                    last_error_val = trash_reason[:200]
                    trashed_at = _utc_iso()
                elif not pr.get("ok"):
                    last_error_val = str(pr.get("reason") or "")[:200]
                    if pr.get("statusCode") == 429:
                        status_val = "cooldown"
                        cooldown_until_val = time.time() + 30.0
                elif not models_list and pr.get("discoveredModels"):
                    models_list = list(pr["discoveredModels"])[:12]

            kid = f"kv-{uuid.uuid4().hex[:12]}"
            now_iso = _utc_iso()
            enc_val = encrypt_secret(item["apiKey"], enc_key=self._enc_key, mac_key=self._mac_key)

            with self.store.transaction() as conn:
                conn.execute(
                    """
                    INSERT INTO ta_ai_key_vault (
                        id, pool, label, provider, base_url, models_json,
                        key_hash, key_masked, key_encrypted,
                        status, trash_reason, last_error, cooldown_until,
                        trashed_at, created_at, updated_at
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (pool, key_hash) DO NOTHING
                    """,
                    (
                        kid,
                        item["pool"],
                        item["label"],
                        item["provider"],
                        item["baseUrl"],
                        json.dumps(models_list, ensure_ascii=False),
                        item["keyHash"],
                        item["keyMasked"],
                        enc_val,
                        status_val,
                        trash_reason,
                        last_error_val,
                        cooldown_until_val,
                        trashed_at,
                        now_iso,
                        now_iso,
                    ),
                )
                saved = conn.execute(
                    "SELECT * FROM ta_ai_key_vault WHERE id = %s",
                    (kid,),
                ).fetchone()
                if saved:
                    added_items.append(self._row_to_public(dict(saved)))
                    if status_val == "trash":
                        trashed_on_add += 1
                else:
                    duplicates += 1

        return {
            "added": len(added_items) - trashed_on_add,
            "trashedOnAdd": trashed_on_add,
            "duplicates": duplicates,
            "items": added_items,
        }

    def list_keys(
        self,
        *,
        pool: str | None = None,
        status: str | None = None,
    ) -> list[dict[str, Any]]:
        sql = "SELECT * FROM ta_ai_key_vault WHERE 1=1"
        params: list[Any] = []
        if pool is not None and str(pool).strip().lower() not in {"", "all"}:
            sql += " AND pool = %s"
            params.append(normalize_pool(pool))
        if status is not None and str(status).strip().lower() not in {"", "all"}:
            sql += " AND status = %s"
            params.append(str(status).strip().lower())
        sql += " ORDER BY CASE status WHEN 'active' THEN 0 WHEN 'cooldown' THEN 1 ELSE 2 END, updated_at DESC, id DESC"
        now_ts = time.time()
        with self.store.connection() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [self._row_to_public(dict(r), now_ts=now_ts) for r in rows]

    def list_active_keys(self, *, pool: str | None = None) -> list[dict[str, Any]]:
        return [x for x in self.list_keys(pool=pool) if x["status"] != "trash"]

    def list_unused_keys(self, *, pool: str | None = None) -> list[dict[str, Any]]:
        return self.list_keys(pool=pool, status="trash")

    def pool_summary(self) -> dict[str, Any]:
        all_keys = self.list_keys()
        out: dict[str, dict[str, Any]] = {}
        for p in VALID_KEY_POOLS:
            subset = [k for k in all_keys if k["pool"] == p]
            act = sum(1 for k in subset if k["status"] == "active")
            cd = sum(1 for k in subset if k["status"] == "cooldown")
            tr = sum(1 for k in subset if k["status"] == "trash")
            out[p] = {
                "pool": p,
                "label": POOL_LABELS[p],
                "total": len(subset),
                "usable": act + cd,
                "active": act,
                "cooldown": cd,
                "trash": tr,
            }
        tot_act = sum(v["active"] for v in out.values())
        tot_cd = sum(v["cooldown"] for v in out.values())
        tot_tr = sum(v["trash"] for v in out.values())
        return {
            **out,
            "totals": {
                "total": len(all_keys),
                "usable": tot_act + tot_cd,
                "active": tot_act,
                "cooldown": tot_cd,
                "trash": tot_tr,
            },
        }

    def get_decision_pool_snapshot(self) -> tuple[tuple[str, ...], set[str]]:
        """Возвращает `(живые_ключи_decision, хеши_выброшенных_в_свалку_ключей)`."""
        with self.store.connection() as conn:
            rows = conn.execute(
                "SELECT id, status, key_hash, key_encrypted FROM ta_ai_key_vault WHERE pool = 'decision' ORDER BY created_at ASC, id ASC"
            ).fetchall()
        active_raw: list[str] = []
        trashed_hashes: set[str] = set()
        for r in rows:
            kh = str(r["key_hash"] or "")
            if str(r["status"]) == "trash":
                if kh:
                    trashed_hashes.add(kh)
                continue
            try:
                raw_k = decrypt_secret(str(r["key_encrypted"]), enc_key=self._enc_key, mac_key=self._mac_key)
                if raw_k:
                    active_raw.append(raw_k)
            except ValueError:
                continue
        return tuple(active_raw), trashed_hashes

    def pick_key_for_model(
        self,
        model_id: str | None,
        *,
        pool: str = "paid",
        exclude_ids: set[str] | None = None,
        session_key: str = "",
        deprioritize_domains: set[str] | None = None,
        route_telemetry: Any = None,
    ) -> dict[str, Any] | None:
        eff_pool = normalize_pool(pool)
        clean_model = str(model_id or "").strip().lower()
        blocked = exclude_ids or set()
        deprioritized = {str(d or "").strip().lower() for d in (deprioritize_domains or set()) if str(d or "").strip()}
        now_ts = time.time()

        with self.store.connection() as conn:
            rows = conn.execute(
                """
                SELECT * FROM ta_ai_key_vault
                WHERE pool = %s AND status != 'trash'
                ORDER BY created_at ASC, id ASC
                """,
                (eff_pool,),
            ).fetchall()

        matched: list[dict[str, Any]] = []
        for r in rows:
            kid = str(r["id"])
            if kid in blocked:
                continue
            models_list = [m.lower() for m in self._parse_models(r.get("models_json"))]
            if models_list and not (clean_model and clean_model in models_list):
                continue
            try:
                raw_k = decrypt_secret(
                    str(r["key_encrypted"]),
                    enc_key=self._enc_key,
                    mac_key=self._mac_key,
                )
            except ValueError:
                continue

            row_d = dict(r)
            base_url = str(row_d.get("base_url") or "")
            domain = _extract_domain(base_url).lower()
            st = str(row_d.get("status") or "active")
            cd_until = float(row_d.get("cooldown_until") or 0.0)
            is_cooldown = st == "cooldown" and cd_until > now_ts
            is_slow = bool(
                route_telemetry is not None
                and domain
                and hasattr(route_telemetry, "is_route_slow_demoted")
                and route_telemetry.is_route_slow_demoted(domain)
            )
            p95_ms = (
                float(route_telemetry.route_p95_ttft_ms(domain) or 0.0)
                if (route_telemetry is not None and domain and hasattr(route_telemetry, "route_p95_ttft_ms"))
                else 0.0
            )
            is_exact = bool(models_list)
            matched.append(
                {
                    "row": row_d,
                    "raw_k": raw_k,
                    "id": kid,
                    "domain": domain,
                    "is_exact": is_exact,
                    "is_cooldown": is_cooldown,
                    "is_deprioritized": bool(domain and domain in deprioritized),
                    "is_slow": is_slow,
                    "p95_ms": p95_ms,
                }
            )

        if not matched:
            return None

        # Tier 1: активный ключ на здоровом быстром домене (сначала exact, затем wildcard)
        tier1_exact = [c for c in matched if c["is_exact"] and not c["is_cooldown"] and not c["is_deprioritized"] and not c["is_slow"]]
        tier1_wild = [c for c in matched if not c["is_exact"] and not c["is_cooldown"] and not c["is_deprioritized"] and not c["is_slow"]]
        # Tier 2: активный ключ на деприоритизированном по TTFT домене (Last-Route Protection для скорости)
        tier2_exact = [c for c in matched if c["is_exact"] and not c["is_cooldown"] and not c["is_deprioritized"] and c["is_slow"]]
        tier2_wild = [c for c in matched if not c["is_exact"] and not c["is_cooldown"] and not c["is_deprioritized"] and c["is_slow"]]
        # Tier 3: запасной активный ключ на домене, где текущий запрос уже словил сбой
        tier3_exact = [c for c in matched if c["is_exact"] and not c["is_cooldown"] and c["is_deprioritized"]]
        tier3_wild = [c for c in matched if not c["is_exact"] and not c["is_cooldown"] and c["is_deprioritized"]]
        # Tier 4: Last-Route Protection — если живых активных маршрутов больше нет, не оставляем модель без ключа
        tier4_cd = [c for c in matched if c["is_cooldown"]]

        allow_sticky = False
        if tier1_exact:
            bucket = tier1_exact
            allow_sticky = True
        elif tier1_wild:
            bucket = tier1_wild
            allow_sticky = True
        elif tier2_exact:
            bucket = tier2_exact
        elif tier2_wild:
            bucket = tier2_wild
        elif tier3_exact:
            bucket = tier3_exact
        elif tier3_wild:
            bucket = tier3_wild
        else:
            tier4_healthy_dom = [c for c in tier4_cd if not c["is_deprioritized"]]
            bucket = tier4_healthy_dom or tier4_cd

        rr_key = f"{eff_pool}:{clean_model or '*'}"
        clean_sess = str(session_key or "").strip()
        pin_key = f"{clean_sess}:{rr_key}" if clean_sess else ""

        picked: dict[str, Any] | None = None
        if allow_sticky and pin_key:
            with self._lock:
                pinned_id = self._session_pins.get(pin_key)
            if pinned_id:
                picked = next((c for c in bucket if c["id"] == pinned_id), None)

        if picked is None:
            eff_bucket = bucket
            measured_domains = {c["domain"] for c in bucket if c["p95_ms"] > 0}
            if len(measured_domains) >= 2:
                min_p95 = min(c["p95_ms"] for c in bucket if c["p95_ms"] > 0)
                fast_enough = [c for c in bucket if c["p95_ms"] <= 0.0 or c["p95_ms"] <= min_p95 + 350.0]
                if fast_enough:
                    eff_bucket = fast_enough

            with self._lock:
                chosen_idx = self._rr_cursors.get(rr_key, 0) % len(eff_bucket)
                picked = eff_bucket[chosen_idx]
                self._rr_cursors[rr_key] = (chosen_idx + 1) % len(eff_bucket)

        if pin_key and picked is not None:
            with self._lock:
                if len(self._session_pins) >= 2000 and pin_key not in self._session_pins:
                    self._session_pins.pop(next(iter(self._session_pins)), None)
                self._session_pins[pin_key] = picked["id"]

        picked_row = picked["row"]
        return {
            "id": picked["id"],
            "pool": eff_pool,
            "apiKey": picked["raw_k"],
            "baseUrl": str(picked_row.get("base_url") or ""),
            "domain": picked["domain"],
            "provider": str(picked_row.get("provider") or "openai_compatible"),
            "models": self._parse_models(picked_row.get("models_json")),
            "keyMasked": str(picked_row.get("key_masked") or "****"),
            "label": str(picked_row.get("label") or ""),
        }

    def _find_row(self, conn: Any, key_id_or_raw: str, *, pool: str | None = None) -> dict[str, Any] | None:
        val = str(key_id_or_raw or "").strip()
        if not val:
            return None
        row = conn.execute("SELECT * FROM ta_ai_key_vault WHERE id = %s", (val,)).fetchone()
        if row:
            return dict(row)
        kh = key_sha256(val)
        if pool:
            row = conn.execute(
                "SELECT * FROM ta_ai_key_vault WHERE pool = %s AND key_hash = %s",
                (normalize_pool(pool), kh),
            ).fetchone()
        else:
            row = conn.execute(
                "SELECT * FROM ta_ai_key_vault WHERE key_hash = %s LIMIT 1",
                (kh,),
            ).fetchone()
        return dict(row) if row else None

    def record_success(self, key_id_or_raw: str, *, pool: str | None = None) -> None:
        now_iso = _utc_iso()
        with self.store.transaction() as conn:
            row = self._find_row(conn, key_id_or_raw, pool=pool)
            if not row:
                return
            conn.execute(
                """
                UPDATE ta_ai_key_vault
                SET status = CASE WHEN status = 'trash' THEN 'trash' ELSE 'active' END,
                    requests = requests + 1,
                    success_count = success_count + 1,
                    consecutive_errors = 0,
                    consecutive_429 = 0,
                    cooldown_until = 0.0,
                    last_error = '',
                    last_used_at = %s,
                    updated_at = %s
                WHERE id = %s
                """,
                (now_iso, now_iso, row["id"]),
            )

    def record_failure(
        self,
        key_id_or_raw: str,
        *,
        status_code: int | None = None,
        error_body: str = "",
        retry_after_sec: float | None = None,
        pool: str | None = None,
    ) -> dict[str, Any]:
        now_iso = _utc_iso()
        now_ts = time.time()
        with self.store.transaction() as conn:
            row = self._find_row(conn, key_id_or_raw, pool=pool)
            if not row:
                return {"found": False, "trashed": False, "reason": ""}

            prev_429 = int(row.get("consecutive_429") or 0)
            new_429 = prev_429 + 1 if status_code == 429 else 0
            should_trash, reason = classify_key_failure(
                status_code,
                error_body=error_body,
                consecutive_429=new_429,
            )
            if should_trash:
                conn.execute(
                    """
                    UPDATE ta_ai_key_vault
                    SET status = 'trash',
                        trash_reason = %s,
                        requests = requests + 1,
                        error_count = error_count + 1,
                        rate_limited_count = rate_limited_count + %s,
                        consecutive_errors = consecutive_errors + 1,
                        consecutive_429 = %s,
                        cooldown_until = 0.0,
                        last_error = %s,
                        last_used_at = %s,
                        trashed_at = COALESCE(trashed_at, %s),
                        updated_at = %s
                    WHERE id = %s
                    """,
                    (
                        reason[:200],
                        1 if status_code == 429 else 0,
                        new_429,
                        reason[:200],
                        now_iso,
                        now_iso,
                        now_iso,
                        row["id"],
                    ),
                )
                return {"found": True, "id": row["id"], "trashed": True, "reason": reason}

            model_restricted = status_code == 403 and not should_trash
            if model_restricted:
                conn.execute(
                    """
                    UPDATE ta_ai_key_vault
                    SET requests = requests + 1,
                        error_count = error_count + 1,
                        last_error = %s,
                        last_used_at = %s,
                        updated_at = %s
                    WHERE id = %s
                    """,
                    (reason[:200], now_iso, now_iso, row["id"]),
                )
                return {
                    "found": True,
                    "id": row["id"],
                    "trashed": False,
                    "modelRestricted": True,
                    "reason": reason,
                }

            cd_sec = max(15.0, min(300.0, float(retry_after_sec or 45.0))) if status_code == 429 else 20.0
            next_status = "cooldown" if (status_code == 429 or int(row.get("consecutive_errors") or 0) + 1 >= 3) else "active"
            cd_until = now_ts + cd_sec if next_status == "cooldown" else 0.0
            conn.execute(
                """
                UPDATE ta_ai_key_vault
                SET status = %s,
                    requests = requests + 1,
                    error_count = error_count + 1,
                    rate_limited_count = rate_limited_count + %s,
                    consecutive_errors = consecutive_errors + 1,
                    consecutive_429 = %s,
                    cooldown_until = %s,
                    last_error = %s,
                    last_used_at = %s,
                    updated_at = %s
                WHERE id = %s
                """,
                (
                    next_status,
                    1 if status_code == 429 else 0,
                    new_429,
                    cd_until,
                    reason[:200],
                    now_iso,
                    now_iso,
                    row["id"],
                ),
            )
            return {"found": True, "id": row["id"], "trashed": False, "modelRestricted": False, "reason": reason}

    async def probe_stored_key(
        self,
        key_id: str,
        *,
        http_client: httpx.AsyncClient | None = None,
        http_transport: httpx.AsyncBaseTransport | None = None,
    ) -> dict[str, Any]:
        with self.store.connection() as conn:
            row = conn.execute("SELECT * FROM ta_ai_key_vault WHERE id = %s", (key_id,)).fetchone()
        if not row:
            raise LookupError(f"Ключ «{key_id}» не найден.")
        row_d = dict(row)
        raw_k = decrypt_secret(str(row_d["key_encrypted"]), enc_key=self._enc_key, mac_key=self._mac_key)
        pr = await probe_key_live(
            raw_k,
            pool=str(row_d["pool"]),
            provider=str(row_d["provider"]),
            base_url=str(row_d["base_url"]),
            http_client=http_client,
            http_transport=http_transport,
        )
        now_iso = _utc_iso()
        if pr.get("shouldTrash"):
            reason = str(pr.get("reason") or "Проверка не пройдена")
            with self.store.transaction() as conn:
                conn.execute(
                    """
                    UPDATE ta_ai_key_vault
                    SET status = 'trash', trash_reason = %s, last_error = %s,
                        cooldown_until = 0.0, trashed_at = COALESCE(trashed_at, %s), updated_at = %s
                    WHERE id = %s
                    """,
                    (reason[:200], reason[:200], now_iso, now_iso, key_id),
                )
        elif pr.get("ok"):
            existing_models = self._parse_models(row_d.get("models_json"))
            merged_models = existing_models or list(pr.get("discoveredModels") or [])[:12]
            with self.store.transaction() as conn:
                conn.execute(
                    """
                    UPDATE ta_ai_key_vault
                    SET status = 'active', trash_reason = '', trashed_at = NULL,
                        consecutive_errors = 0, consecutive_429 = 0, cooldown_until = 0.0,
                        last_error = '', models_json = %s, updated_at = %s
                    WHERE id = %s
                    """,
                    (json.dumps(merged_models, ensure_ascii=False), now_iso, key_id),
                )
        else:
            reason = str(pr.get("reason") or "Временная ошибка проверки")
            with self.store.transaction() as conn:
                conn.execute(
                    """
                    UPDATE ta_ai_key_vault
                    SET last_error = %s, updated_at = %s
                    WHERE id = %s
                    """,
                    (reason[:200], now_iso, key_id),
                )
        with self.store.connection() as conn:
            updated = conn.execute("SELECT * FROM ta_ai_key_vault WHERE id = %s", (key_id,)).fetchone()
        return {
            "probe": pr,
            "item": self._row_to_public(dict(updated)) if updated else None,
        }

    def trash_key(self, key_id: str, reason: str = "") -> dict[str, Any]:
        now_iso = _utc_iso()
        clean_reason = str(reason or "").strip() or "Перемещён в свалку вручную"
        with self.store.transaction() as conn:
            row = conn.execute("SELECT * FROM ta_ai_key_vault WHERE id = %s", (key_id,)).fetchone()
            if not row:
                raise LookupError(f"Ключ «{key_id}» не найден.")
            conn.execute(
                """
                UPDATE ta_ai_key_vault
                SET status = 'trash', trash_reason = %s, last_error = %s,
                    cooldown_until = 0.0, trashed_at = COALESCE(trashed_at, %s), updated_at = %s
                WHERE id = %s
                """,
                (clean_reason[:200], clean_reason[:200], now_iso, now_iso, key_id),
            )
            updated = conn.execute("SELECT * FROM ta_ai_key_vault WHERE id = %s", (key_id,)).fetchone()
            assert updated is not None
            return self._row_to_public(dict(updated))

    def restore_key(self, key_id: str) -> dict[str, Any]:
        now_iso = _utc_iso()
        with self.store.transaction() as conn:
            row = conn.execute("SELECT * FROM ta_ai_key_vault WHERE id = %s", (key_id,)).fetchone()
            if not row:
                raise LookupError(f"Ключ «{key_id}» не найден.")
            conn.execute(
                """
                UPDATE ta_ai_key_vault
                SET status = 'active', trash_reason = '', trashed_at = NULL,
                    consecutive_errors = 0, consecutive_429 = 0, cooldown_until = 0.0,
                    last_error = '', updated_at = %s
                WHERE id = %s
                """,
                (now_iso, key_id),
            )
            updated = conn.execute("SELECT * FROM ta_ai_key_vault WHERE id = %s", (key_id,)).fetchone()
            assert updated is not None
            return self._row_to_public(dict(updated))

    def delete_key(self, key_id: str) -> bool:
        with self.store.transaction() as conn:
            res = conn.execute("DELETE FROM ta_ai_key_vault WHERE id = %s", (key_id,))
            return int(getattr(res, "rowcount", 0) or 0) > 0

    def clear_trash(self, *, pool: str | None = None) -> int:
        with self.store.transaction() as conn:
            if pool and str(pool).strip().lower() not in {"", "all"}:
                res = conn.execute(
                    "DELETE FROM ta_ai_key_vault WHERE status = 'trash' AND pool = %s",
                    (normalize_pool(pool),),
                )
            else:
                res = conn.execute("DELETE FROM ta_ai_key_vault WHERE status = 'trash'")
            return int(getattr(res, "rowcount", 0) or 0)
