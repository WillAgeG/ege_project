"""События стриминга, учёт токенов/стоимости и нотификации DeepSeek Harness."""

from __future__ import annotations

import os
from pathlib import Path
import threading
import time
from typing import Any, Callable

from .activity_trace import (
    VEKTOR_MCP_TOOL_NAMES,
    WorkspaceDiffTracker,
    _ext_from_file,
    _parse_args_obj,
    build_dsh_tool_call_step,
    build_mcp_tool_step,
    strip_mcp_prefix,
)


DEFAULT_USD_RUB_RATE: float = 95.0
DEFAULT_FALLBACK_PRICE_USD: tuple[float, float, float] = (0.50, 0.05, 1.50)
DEFAULT_FALLBACK_PRICE_RUB: tuple[float, float, float] = (47.5, 4.75, 142.5)

_GIGACHAT_CANONICAL_IDS: frozenset[str] = frozenset({
    "gigachat3",
    "gigachat3-pro",
    "gigachat3.5-432b",
    "gigachat4-37b",
})

_MODEL_PRICE_ALIASES: dict[str, str] = {
    "ai-sage/gigachat3-10b-a1.8b": "gigachat3",
    "gigachat/gigachat-3-pro": "gigachat3-pro",
    "gigachat-3-pro": "gigachat3-pro",
    "ai-sage/gigachat3.5-432b-a28b": "gigachat3.5-432b",
    "gigachat3.5-432b-a28b": "gigachat3.5-432b",
    "gigachat/gigachat-4-37b-a3": "gigachat4-37b",
    "gigachat-4-37b-a3": "gigachat4-37b",
    "deepseek-harness": "deepseek-v4-pro",
}

MODEL_PRICE_PER_1M_USD: dict[str, tuple[float, float, float]] = {
    # (uncached_input_usd, cache_read_usd, output_usd)
    "gigachat3": (0.0, 0.0, 0.0),
    "ai-sage/gigachat3-10b-a1.8b": (0.0, 0.0, 0.0),
    "gigachat3-pro": (0.0, 0.0, 0.0),
    "gigachat/gigachat-3-pro": (0.0, 0.0, 0.0),
    "gigachat3.5-432b": (0.0, 0.0, 0.0),
    "ai-sage/gigachat3.5-432b-a28b": (0.0, 0.0, 0.0),
    "gigachat4-37b": (0.0, 0.0, 0.0),
    "gigachat/gigachat-4-37b-a3": (0.0, 0.0, 0.0),
    "deepseek-flash": (0.225, 0.0045, 0.90),
    "deepseek-v4-pro": (0.99, 0.033, 2.97),
    "claude-haiku-5-5": (0.10, 0.01, 0.50),
    "claude-sonnet-5-5": (2.00, 0.10, 10.00),
    "claude-opus-5-5": (4.00, 0.20, 20.00),
    "claude-fable-5-2": (8.00, 0.20, 40.00),
    "gpt-6-luna": (0.10, 0.01, 0.50),
    "gpt-6.1-sol": (2.00, 0.10, 10.00),
    "gpt-6-astra": (10.00, 1.00, 50.00),
    "gemini-3.5-flash-lite": (0.30, 0.03, 2.50),
    "gemini-3.1-flash-lite": (0.25, 0.025, 1.50),
    "gemini-3.5-flash": (0.75, 0.075, 3.75),
    "gemini-3.6-flash": (0.75, 0.075, 3.75),
    "gemini-3-flash-preview": (0.75, 0.075, 3.75),
    "gemini-3.5-transcribe": (0.30, 0.03, 2.50),
    "gemini-3.8-flash-tts": (0.30, 0.03, 2.50),
    "gemma-4-31b-it": (0.10, 0.05, 0.34),
}

# Базовый единый прайс в рублях за 1M токенов (uncached_input_rub, cache_read_rub, output_rub) при 95 ₽/$
MODEL_PRICE_PER_1M_RUB: dict[str, tuple[float, float, float]] = {
    "gigachat3": (0.0, 0.0, 0.0),
    "ai-sage/gigachat3-10b-a1.8b": (0.0, 0.0, 0.0),
    "gigachat3-pro": (0.0, 0.0, 0.0),
    "gigachat/gigachat-3-pro": (0.0, 0.0, 0.0),
    "gigachat3.5-432b": (0.0, 0.0, 0.0),
    "ai-sage/gigachat3.5-432b-a28b": (0.0, 0.0, 0.0),
    "gigachat4-37b": (0.0, 0.0, 0.0),
    "gigachat/gigachat-4-37b-a3": (0.0, 0.0, 0.0),
    "gemma-4-31b-it": (9.5, 4.75, 32.3),
    "claude-haiku-5-5": (9.5, 0.95, 47.5),
    "gpt-6-luna": (9.5, 0.95, 47.5),
    "deepseek-flash": (21.38, 0.43, 85.5),
    "gemini-3.1-flash-lite": (23.75, 2.38, 142.5),
    "gemini-3.5-flash-lite": (28.5, 2.85, 237.5),
    "gemini-3.5-transcribe": (28.5, 2.85, 237.5),
    "gemini-3.8-flash-tts": (28.5, 2.85, 237.5),
    "gemini-3.6-flash": (71.25, 7.13, 356.25),
    "gemini-3-flash-preview": (71.25, 7.13, 356.25),
    "gemini-3.5-flash": (71.25, 7.13, 356.25),
    "deepseek-v4-pro": (94.05, 3.14, 282.15),
    "deepseek-harness": (94.05, 3.14, 282.15),
    "claude-sonnet-5-5": (190.0, 9.5, 950.0),
    "gpt-6.1-sol": (190.0, 9.5, 950.0),
    "claude-opus-5-5": (380.0, 19.0, 1900.0),
    "claude-fable-5-2": (760.0, 19.0, 3800.0),
    "gpt-6-astra": (950.0, 95.0, 4750.0),
}


def get_usd_rub_rate() -> float:
    """Возвращает курс USD/RUB из переменной окружения с безопасным fallback."""
    try:
        val = float(os.environ.get("USD_RUB_RATE", str(DEFAULT_USD_RUB_RATE)) or str(DEFAULT_USD_RUB_RATE))
        return val if val > 0.0 else DEFAULT_USD_RUB_RATE
    except ValueError:
        return DEFAULT_USD_RUB_RATE


def normalize_model_price_id(model_id: str | None) -> str:
    """Нормализует идентификатор модели к каноническому ключу единого прайса."""
    clean = str(model_id or "").strip().lower()
    if not clean:
        return ""
    if clean in _MODEL_PRICE_ALIASES:
        return _MODEL_PRICE_ALIASES[clean]
    if clean in _GIGACHAT_CANONICAL_IDS:
        return clean
    if clean.startswith("gigachat") or clean.startswith("ai-sage/gigachat"):
        return "gigachat3"
    return clean


ANTHROPIC_CACHE_WRITE_MULTIPLIER: float = 1.25


def get_cache_write_multiplier(model_id: str | None) -> float:
    """Возвращает множитель стоимости записи в кэш: 1.25× для Claude/Anthropic, 1.0× для остальных."""
    clean = str(model_id or "").strip().lower()
    if not clean:
        return 1.0
    canon = normalize_model_price_id(clean)
    core = clean.split("/")[-1].strip() if "/" in clean else clean
    if clean.startswith("anthropic/") or canon.startswith("claude") or core.startswith("claude"):
        return ANTHROPIC_CACHE_WRITE_MULTIPLIER
    return 1.0


def _candidate_price_keys(model_id: str | None) -> tuple[list[str], str, str]:
    exact = str(model_id or "").strip().lower()
    canon = normalize_model_price_id(exact)
    core = exact.split("/")[-1].strip() if "/" in exact else ""
    core_canon = normalize_model_price_id(core) if core else ""
    keys: list[str] = []
    for k in (exact, canon, core, core_canon):
        if k and k not in keys:
            keys.append(k)
    return keys, exact, canon


def _has_price_override(model_id: str | None, price_overrides: dict[str, Any] | None) -> bool:
    if not isinstance(price_overrides, dict) or not price_overrides:
        return False
    keys, _, _ = _candidate_price_keys(model_id)
    return any(k in price_overrides for k in keys)


def _effective_usd_rub_rate(usd_rub_rate: float | None = None) -> float:
    if usd_rub_rate is not None:
        try:
            cand = float(usd_rub_rate)
            if cand > 0.0:
                return cand
        except (TypeError, ValueError):
            pass
    return get_usd_rub_rate()


def get_model_price_usd(
    model_id: str | None,
    *,
    price_overrides: dict[str, Any] | None = None,
    usd_rub_rate: float | None = None,
) -> tuple[float, float, float]:
    """Возвращает тариф модели в долларах за 1M токенов `(inputUsd, cacheReadUsd, outputUsd)`."""
    keys, _, canon = _candidate_price_keys(model_id)
    eff_rate = _effective_usd_rub_rate(usd_rub_rate)
    if isinstance(price_overrides, dict) and price_overrides:
        for key in keys:
            if key in price_overrides:
                ov = price_overrides[key]
                if isinstance(ov, dict):
                    cur_tag = str(ov.get("priceCurrency") or "").strip().lower()
                    has_usd_cols = any(ov.get(k) is not None for k in ("inputUsd", "cacheReadUsd", "outputUsd"))
                    if cur_tag == "usd" or (has_usd_cols and cur_tag != "rub"):
                        try:
                            return (
                                round(max(0.0, float(ov.get("inputUsd") or 0.0)), 6),
                                round(max(0.0, float(ov.get("cacheReadUsd") or 0.0)), 6),
                                round(max(0.0, float(ov.get("outputUsd") or 0.0)), 6),
                            )
                        except (TypeError, ValueError):
                            pass
                break
        if _has_price_override(model_id, price_overrides):
            in_r, cr_r, out_r = get_model_price_rub(
                model_id,
                price_overrides=price_overrides,
                usd_rub_rate=eff_rate,
            )
            return (
                round(in_r / eff_rate, 6),
                round(cr_r / eff_rate, 6),
                round(out_r / eff_rate, 6),
            )
    if any(k.endswith(":free") for k in keys) or canon in _GIGACHAT_CANONICAL_IDS:
        return (0.0, 0.0, 0.0)
    for key in keys:
        if key in MODEL_PRICE_PER_1M_USD:
            return MODEL_PRICE_PER_1M_USD[key]
    return DEFAULT_FALLBACK_PRICE_USD


def get_model_price_rub(
    model_id: str | None,
    *,
    price_overrides: dict[str, Any] | None = None,
    usd_rub_rate: float | None = None,
) -> tuple[float, float, float]:
    """Возвращает тариф модели в рублях за 1M токенов `(inputRub, cacheReadRub, outputRub)`."""
    keys, exact, canon = _candidate_price_keys(model_id)
    if isinstance(price_overrides, dict) and price_overrides:
        for key in keys:
            if key in price_overrides:
                ov = price_overrides[key]
                if isinstance(ov, dict):
                    cur_tag = str(ov.get("priceCurrency") or "").strip().lower()
                    has_usd_cols = any(ov.get(k) is not None for k in ("inputUsd", "cacheReadUsd", "outputUsd"))
                    if cur_tag == "usd" or (has_usd_cols and cur_tag != "rub"):
                        try:
                            eff_rate = _effective_usd_rub_rate(usd_rub_rate)
                            in_u = max(0.0, float(ov.get("inputUsd") or 0.0))
                            cr_u = max(0.0, float(ov.get("cacheReadUsd") or 0.0))
                            out_u = max(0.0, float(ov.get("outputUsd") or 0.0))
                            return (
                                round(in_u * eff_rate, 4),
                                round(cr_u * eff_rate, 4),
                                round(out_u * eff_rate, 4),
                            )
                        except (TypeError, ValueError):
                            pass
                    try:
                        return (
                            max(0.0, float(ov.get("inputRub") or 0.0)),
                            max(0.0, float(ov.get("cacheReadRub") or 0.0)),
                            max(0.0, float(ov.get("outputRub") or 0.0)),
                        )
                    except (TypeError, ValueError):
                        pass
                elif isinstance(ov, (tuple, list)) and len(ov) >= 3:
                    try:
                        return (
                            max(0.0, float(ov[0] or 0.0)),
                            max(0.0, float(ov[1] or 0.0)),
                            max(0.0, float(ov[2] or 0.0)),
                        )
                    except (TypeError, ValueError):
                        pass

    if any(k.endswith(":free") for k in keys) or canon in _GIGACHAT_CANONICAL_IDS:
        return (0.0, 0.0, 0.0)

    usd_rub = _effective_usd_rub_rate(usd_rub_rate)
    if abs(usd_rub - DEFAULT_USD_RUB_RATE) < 1e-6:
        for key in keys:
            if key in MODEL_PRICE_PER_1M_RUB:
                return MODEL_PRICE_PER_1M_RUB[key]
        return DEFAULT_FALLBACK_PRICE_RUB

    in_u = cr_u = out_u = None
    for key in keys:
        if key in MODEL_PRICE_PER_1M_USD:
            in_u, cr_u, out_u = MODEL_PRICE_PER_1M_USD[key]
            break
    if in_u is None:
        in_u, cr_u, out_u = DEFAULT_FALLBACK_PRICE_USD
    return (
        round(in_u * usd_rub, 4),
        round(cr_u * usd_rub, 4),
        round(out_u * usd_rub, 4),
    )


def parse_raw_llm_usage(raw_u: Any) -> dict[str, int]:
    """Нормализует `usage` из OpenAI/New-API (`prompt_tokens`) и Anthropic (`input_tokens`) без двойного списания кэша."""
    if not isinstance(raw_u, dict):
        return {
            "inputTokens": 0,
            "cacheReadTokens": 0,
            "cacheWriteTokens": 0,
            "outputTokens": 0,
            "totalTokens": 0,
        }
    p_det = raw_u.get("prompt_tokens_details") or raw_u.get("input_tokens_details") or {}
    det_cr = p_det.get("cached_tokens") if isinstance(p_det, dict) else 0
    det_cw = p_det.get("cache_creation_tokens") if isinstance(p_det, dict) else 0
    cr = max(0, int(raw_u.get("cache_read_input_tokens") or raw_u.get("cache_read_tokens") or raw_u.get("cacheReadTokens") or det_cr or 0))
    cw = max(0, int(raw_u.get("cache_creation_input_tokens") or raw_u.get("cache_write_tokens") or raw_u.get("cacheWriteTokens") or det_cw or 0))
    if "prompt_tokens" in raw_u and raw_u.get("prompt_tokens") is not None:
        p_tot = max(0, int(raw_u.get("prompt_tokens") or 0))
        if p_tot >= cr + cw:
            uncached = p_tot - cr - cw
        elif p_tot >= cr:
            uncached = p_tot - cr
        else:
            uncached = p_tot
    else:
        # В нативном Anthropic (`input_tokens`) и внутреннем camelCase `uncached` уже без cache_read/cache_write
        uncached = max(0, int(raw_u.get("input_tokens") or raw_u.get("inputTokens") or 0))
    out_t = max(0, int(raw_u.get("completion_tokens") or raw_u.get("output_tokens") or raw_u.get("outputTokens") or 0))
    raw_tot = max(0, int(raw_u.get("total_tokens") or raw_u.get("totalTokens") or 0))
    tot_t = max(raw_tot, uncached + cr + cw + out_t)
    return {
        "inputTokens": uncached,
        "cacheReadTokens": cr,
        "cacheWriteTokens": cw,
        "outputTokens": out_t,
        "totalTokens": tot_t,
    }


def _normalize_usage_dict(raw: dict[str, Any] | None, *, default_steps: int = 1) -> dict[str, Any]:
    u = raw if isinstance(raw, dict) else {}
    inp = max(0, int(u.get("inputTokens") or u.get("input_tokens") or 0))
    cread = max(0, int(u.get("cacheReadTokens") or u.get("cache_read_tokens") or 0))
    cwrite = max(0, int(u.get("cacheWriteTokens") or u.get("cache_write_tokens") or 0))
    out = max(0, int(u.get("outputTokens") or u.get("output_tokens") or 0))
    tot = max(0, int(u.get("totalTokens") or u.get("total_tokens") or (inp + cread + cwrite + out)))
    steps = max(0, int(u.get("steps") or (default_steps if tot > 0 else 0)))
    denom = inp + cread + cwrite
    hit_pct = round((cread / denom) * 100.0, 1) if denom > 0 else 0.0
    return {
        "steps": steps,
        "inputTokens": inp,
        "cacheReadTokens": cread,
        "cacheWriteTokens": cwrite,
        "outputTokens": out,
        "totalTokens": tot,
        "cacheHitPct": hit_pct,
    }


def _extract_dsh_usage(events: list[Any]) -> dict[str, Any]:
    steps = 0
    inp = 0
    cread = 0
    cwrite = 0
    out = 0
    tot = 0
    for ev in events:
        if not isinstance(ev, dict) or ev.get("type") != "assistant/message":
            continue
        data = ev.get("data")
        if not isinstance(data, dict):
            continue
        u = data.get("usage")
        if not isinstance(u, dict):
            msg = data.get("message")
            u = msg.get("usage") if isinstance(msg, dict) else None
        if not isinstance(u, dict):
            continue
        steps += 1
        s_in = max(0, int(u.get("inputTokens") or 0))
        s_cr = max(0, int(u.get("cacheReadTokens") or 0))
        s_cw = max(0, int(u.get("cacheWriteTokens") or 0))
        s_out = max(0, int(u.get("outputTokens") or 0))
        s_tot = max(0, int(u.get("totalTokens") or (s_in + s_cr + s_cw + s_out)))
        inp += s_in
        cread += s_cr
        cwrite += s_cw
        out += s_out
        tot += s_tot
    denom = inp + cread + cwrite
    hit_pct = round((cread / denom) * 100.0, 1) if denom > 0 else 0.0
    return {
        "steps": steps,
        "inputTokens": inp,
        "cacheReadTokens": cread,
        "cacheWriteTokens": cwrite,
        "outputTokens": out,
        "totalTokens": tot,
        "cacheHitPct": hit_pct,
    }


def estimate_usage_cost(
    model_id: str | None,
    usage: dict[str, Any] | None,
    *,
    price_overrides: dict[str, Any] | None = None,
    usd_rub_rate: float | None = None,
) -> tuple[float, float]:
    """Оценивает стоимость запроса в USD и RUB по единому прайсу (₽ за 1M токенов)."""
    u = usage if isinstance(usage, dict) else {}
    usd_rub = _effective_usd_rub_rate(usd_rub_rate)
    in_r, cr_r, out_r = get_model_price_rub(
        model_id,
        price_overrides=price_overrides,
        usd_rub_rate=usd_rub,
    )
    inp = max(0, int(u.get("inputTokens") or u.get("input_tokens") or 0))
    cread = max(0, int(u.get("cacheReadTokens") or u.get("cache_read_tokens") or 0))
    cwrite = max(0, int(u.get("cacheWriteTokens") or u.get("cache_write_tokens") or 0))
    out = max(0, int(u.get("outputTokens") or u.get("output_tokens") or 0))
    tot = max(0, int(u.get("totalTokens") or u.get("total_tokens") or 0))
    parts_sum = inp + cread + cwrite + out
    cw_mult = get_cache_write_multiplier(model_id)
    if parts_sum > 0:
        cost_rub = ((inp + cwrite * cw_mult) * in_r + cread * cr_r + out * out_r) / 1_000_000.0
    elif tot > 0:
        cost_rub = (tot * in_r) / 1_000_000.0
    else:
        cost_rub = 0.0
    cost_usd = cost_rub / usd_rub if usd_rub > 0 else 0.0
    return round(cost_usd, 6), round(cost_rub, 4)


def _extract_dsh_error(events: list[Any], final_text: str) -> str:
    for ev in reversed(events):
        data = ev.get("data") if isinstance(ev, dict) else None
        if not isinstance(data, dict):
            continue
        reason = data.get("reason")
        if isinstance(reason, dict):
            err_obj = reason.get("error") or reason.get("failure")
            if isinstance(err_obj, dict) and err_obj.get("message"):
                return str(err_obj["message"])
    if final_text:
        return final_text
    return ""


def _tool_status_label(tool_name: str) -> str:
    clean = str(tool_name or "").strip().lower()
    if clean == "search_tools" or clean.endswith("search_tools"):
        return "Ищу подходящие инструменты…"
    if clean == "execute_code" or clean.endswith("execute_code"):
        return "Выполняю Python-скрипт (Code Mode)…"
    if clean == "list_mcp_resources":
        return "Просматриваю ресурсы MCP…"
    if clean == "list_mcp_resource_templates":
        return "Проверяю шаблоны MCP…"
    if clean == "read_mcp_resource":
        return "Читаю MCP-ресурс…"
    if "get_schedule" in clean or "show_schedule_card" in clean:
        return "Проверяю расписание…"
    if "gdrive" in clean:
        return "Обращаюсь к Google Drive…"
    if "github" in clean:
        return "Обращаюсь к GitHub…"
    if any(k in clean for k in ("rag_search", "search_materials", "search_courses", "search_course", "show_course_requirements")):
        return "Ищу в курсах…"
    if any(k in clean for k in ("prepare_assignment", "create_draft", "prepare_presentation", "publish", "announcement")):
        return "Готовлю материалы…"
    if "export_pdf" in clean:
        return "Собираю PDF…"
    if "workflow" in clean:
        return "Запускаю пайплайн…"
    if "subagent" in clean or "wait_agent" in clean or "list_agents" in clean or "send_message" in clean:
        return "Работаю через субагентов…"
    if "web_search" in clean:
        return "Ищу источники в сети…"
    if "web_fetch" in clean:
        return "Загружаю веб-страницу…"
    if "ask_user" in clean or "user_question" in clean:
        return "Жду ответа преподавателя…"
    if "office" in clean:
        return "Обрабатываю документ (LibreOffice)…"
    if any(k in clean for k in ("bash", "shell", "write", "edit", "read", "glob", "grep")):
        return "Работаю в песочнице…"
    return "Выполняю шаг…"


def _emit_status_event(
    cb: Callable[[dict[str, Any]], None] | None,
    *,
    stage: str,
    label: str,
    tool_name: str = "",
) -> None:
    if cb is None:
        return
    try:
        ev: dict[str, Any] = {"type": "status", "stage": stage, "label": label}
        if tool_name:
            ev["toolName"] = tool_name
        cb(ev)
    except Exception:
        pass


def _emit_step_event(
    cb: Callable[[dict[str, Any]], None] | None,
    step: dict[str, Any] | None,
) -> None:
    if cb is None or not isinstance(step, dict):
        return
    try:
        cb({"type": "step", "step": step})
    except Exception:
        pass


def _emit_checklist_event(
    cb: Callable[[dict[str, Any]], None] | None,
    items: list[dict[str, str]] | None,
) -> None:
    if cb is None or not items:
        return
    try:
        cb({"type": "checklist", "items": items})
    except Exception:
        pass


def _clean_approval_reason(raw_reason: str) -> str:
    txt = str(raw_reason or "").strip()
    for prefix in (
        "escalate sandbox to workspace-write:",
        "escalate sandbox to danger-full-access:",
    ):
        if txt.lower().startswith(prefix):
            txt = txt[len(prefix):].strip()
    return txt[:400]


def _make_dsh_notif_handler(
    *,
    on_event: Callable[[dict[str, Any]], None] | None,
    workspace: Path,
    skip_vektor_mcp: bool = True,
    call_args_cache: dict[str, dict[str, Any]] | None = None,
    call_args_lock: threading.Lock | None = None,
) -> Callable[[Any], None] | None:
    if on_event is None and call_args_cache is None:
        return None
    ws_tracker = WorkspaceDiffTracker(workspace)
    call_steps: dict[str, dict[str, Any]] = {}
    call_t0: dict[str, float] = {}
    wf_runs: dict[str, str] = {}
    wf_agents: dict[str, dict[str, Any]] = {}
    wf_agent_t0: dict[str, float] = {}
    wf_checklist: list[dict[str, str]] = []

    def _sync_wf_phase(phase_title: str) -> None:
        clean_title = str(phase_title or "").strip()[:140]
        if not clean_title:
            return
        matched = False
        for item in wf_checklist:
            if item.get("title") == clean_title:
                item["status"] = "in_progress"
                matched = True
            elif item.get("status") == "in_progress":
                item["status"] = "done"
        if not matched:
            for item in wf_checklist:
                if item.get("status") == "in_progress":
                    item["status"] = "done"
            wf_checklist.append({
                "id": f"wf-phase-{len(wf_checklist) + 1}",
                "title": clean_title,
                "status": "in_progress",
            })

    def _on_notif(notif: Any) -> None:
        try:
            meth = str(getattr(notif, "method", "") or "")
            if on_event is not None:
                if meth == "subagent.started":
                    _emit_status_event(on_event, stage="tool", label="Запущен субагент в песочнице…", tool_name="subagent")
                    return
                if meth == "subagent.finished":
                    _emit_status_event(on_event, stage="thinking", label="Субагент завершил задачу…", tool_name="subagent")
                    return
            payload = getattr(notif, "payload", None)
            ev = payload.get("event") if isinstance(payload, dict) else None
            if not isinstance(ev, dict):
                return
            ev_type = str(ev.get("type") or "")
            low_type = ev_type.lower()
            data = ev.get("data") if isinstance(ev.get("data"), dict) else {}

            if low_type.startswith("tool-workflow/"):
                if on_event is None:
                    return
                run_id = str(data.get("runId") or "wf")
                wf_kind = low_type.split("/", 1)[1]
                if wf_kind == "run-start":
                    wf_name = str(data.get("name") or "пайплайн").strip()[:60]
                    wf_runs[run_id] = wf_name
                    _emit_status_event(
                        on_event,
                        stage="tool",
                        label=f"Пайплайн «{wf_name}»: запуск…",
                        tool_name="workflow",
                    )
                elif wf_kind == "phase":
                    ph_title = str(data.get("title") or data.get("phase") or "").strip()[:140]
                    if ph_title:
                        _sync_wf_phase(ph_title)
                        _emit_checklist_event(on_event, [dict(it) for it in wf_checklist])
                        _emit_status_event(
                            on_event,
                            stage="tool",
                            label=f"Этап пайплайна: {ph_title[:52]}…",
                            tool_name="workflow",
                        )
                elif wf_kind == "log":
                    msg_txt = str(data.get("message") or data.get("text") or "").strip()
                    if msg_txt:
                        _emit_status_event(
                            on_event,
                            stage="tool",
                            label=f"Пайплайн: {msg_txt[:60]}",
                            tool_name="workflow",
                        )
                elif wf_kind == "agent-start":
                    seq = str(data.get("seq") or len(wf_agents) + 1)
                    ag_key = f"{run_id}:{seq}"
                    ph_title = str(data.get("phase") or "").strip()
                    ag_label = str(data.get("label") or f"Шаг {seq}").strip()[:80]
                    if ph_title:
                        _sync_wf_phase(ph_title)
                        _emit_checklist_event(on_event, [dict(it) for it in wf_checklist])
                    target_txt = f"{ph_title}: {ag_label}" if ph_title else ag_label
                    ag_step = {
                        "id": f"wf-{run_id[:8]}-{seq}",
                        "kind": "mcp",
                        "status": "running",
                        "title": "Этап пайплайна",
                        "target": target_txt[:100],
                        "file": "",
                        "ext": "",
                        "lineRange": "",
                        "summary": wf_runs.get(run_id, ""),
                        "diff": [],
                        "added": 0,
                        "removed": 0,
                        "toolName": "workflow",
                    }
                    wf_agents[ag_key] = ag_step
                    wf_agent_t0[ag_key] = time.monotonic()
                    _emit_step_event(on_event, ag_step)
                    _emit_status_event(
                        on_event,
                        stage="tool",
                        label=f"Пайплайн · {ag_label[:52]}…",
                        tool_name="workflow",
                    )
                elif wf_kind == "agent-end":
                    seq = str(data.get("seq") or "")
                    ag_key = f"{run_id}:{seq}"
                    prev_ag = wf_agents.get(ag_key)
                    if prev_ag is not None:
                        dur_ms = max(1, int(round((time.monotonic() - wf_agent_t0.get(ag_key, time.monotonic())) * 1000)))
                        outcome = str(data.get("outcome") or "completed").strip().lower()
                        done_ag = dict(prev_ag)
                        done_ag["status"] = "done" if outcome == "completed" else "error"
                        done_ag["durationMs"] = dur_ms
                        wf_agents[ag_key] = done_ag
                        _emit_step_event(on_event, done_ag)
                elif wf_kind == "run-end":
                    stop_reason = str(data.get("stopReason") or "completed").strip().lower()
                    end_status = "done" if stop_reason == "completed" else "error"
                    if wf_checklist:
                        for item in wf_checklist:
                            if item.get("status") != "done":
                                item["status"] = end_status
                        _emit_checklist_event(on_event, [dict(it) for it in wf_checklist])
                    _emit_status_event(
                        on_event,
                        stage="thinking",
                        label="Пайплайн завершён…" if stop_reason == "completed" else "Пайплайн остановлен…",
                        tool_name="workflow",
                    )
                return

            if ev_type == "tool/call" or (
                not low_type.startswith("tool-workflow/") and "tool" in low_type and "result" not in low_type
            ):
                tname = str(
                    data.get("name") or data.get("toolName") or data.get("tool") or ""
                )
                call_id = str(
                    data.get("callId") or data.get("id") or data.get("subCallId") or f"dsh-{len(call_steps) + 1}"
                )
                raw_args = data.get("arguments") or data.get("input") or data.get("args")
                if call_args_cache is not None and call_id:
                    parsed_args = _parse_args_obj(raw_args)
                    if call_args_lock is not None:
                        with call_args_lock:
                            call_args_cache[call_id] = {"toolName": tname, "args": parsed_args}
                    else:
                        call_args_cache[call_id] = {"toolName": tname, "args": parsed_args}
                if on_event is None:
                    return
                stripped = strip_mcp_prefix(tname)
                if skip_vektor_mcp and stripped in VEKTOR_MCP_TOOL_NAMES:
                    return
                step, chk = build_dsh_tool_call_step(call_id, tname, raw_args, ws_tracker=ws_tracker)
                if chk:
                    if stripped == "workflow" or str(tname or "").strip().lower().endswith("workflow"):
                        wf_checklist.clear()
                        wf_checklist.extend(dict(it) for it in chk)
                    _emit_checklist_event(on_event, chk)
                if step:
                    call_steps[call_id] = step
                    call_t0[call_id] = time.monotonic()
                    _emit_step_event(on_event, step)
                    _emit_status_event(
                        on_event,
                        stage="tool",
                        label=str(step.get("label") or _tool_status_label(tname)),
                        tool_name=tname,
                    )
                else:
                    _emit_status_event(
                        on_event,
                        stage="tool",
                        label=_tool_status_label(tname),
                        tool_name=tname,
                    )
                return

            if on_event is None:
                return

            if ev_type == "step/start":
                _emit_status_event(on_event, stage="thinking", label="Думаю…")
                return

            if ev_type == "todo/write":
                raw_todos = data.get("todos") or data.get("items") or data.get("steps")
                if isinstance(raw_todos, list):
                    from .activity_trace import _extract_todos_list
                    chk = _extract_todos_list({"todos": raw_todos})
                    _emit_checklist_event(on_event, chk)
                return

            if ev_type == "tool/result" or ("tool" in low_type and "result" in low_type):
                msg = data.get("message") if isinstance(data.get("message"), dict) else {}
                src = msg.get("source") if isinstance(msg.get("source"), dict) else {}
                call_id = str(
                    src.get("callId")
                    or msg.get("toolCallId")
                    or data.get("callId")
                    or data.get("subCallId")
                    or ""
                )
                is_err = bool(msg.get("isError") or data.get("isError"))
                changes = ws_tracker.scan_changes()
                matched_files: set[str] = set()
                prev_step = call_steps.get(call_id)
                if prev_step is not None:
                    dur_ms = max(1, int(round((time.monotonic() - call_t0.get(call_id, time.monotonic())) * 1000)))
                    done_step = dict(prev_step)
                    done_step["status"] = "error" if is_err else "done"
                    done_step["durationMs"] = dur_ms
                    step_file = str(done_step.get("file") or "")
                    for ch in changes:
                        if ch["file"] == step_file or (
                            step_file and ch["file"].rsplit("/", 1)[-1] == step_file.rsplit("/", 1)[-1]
                        ):
                            matched_files.add(ch["file"])
                            if ch.get("diff"):
                                done_step["diff"] = ch["diff"]
                                done_step["added"] = ch["added"]
                                done_step["removed"] = ch["removed"]
                            if ch.get("lineRange") and not done_step.get("lineRange"):
                                done_step["lineRange"] = ch["lineRange"]
                            if ch.get("ext") and not done_step.get("ext"):
                                done_step["ext"] = ch["ext"]
                    call_steps[call_id] = done_step
                    _emit_step_event(on_event, done_step)

                for idx, ch in enumerate(changes):
                    if ch["file"] in matched_files:
                        continue
                    ws_step = {
                        "id": f"ws-{call_id or 'ch'}-{idx + 1}",
                        "kind": ch["kind"],
                        "status": "done",
                        "title": "Запись" if ch["kind"] == "write" else "Правка",
                        "target": ch["file"],
                        "file": ch["file"],
                        "ext": ch.get("ext") or _ext_from_file(ch["file"]),
                        "lineRange": ch.get("lineRange") or "",
                        "summary": "",
                        "diff": ch.get("diff") or [],
                        "added": ch.get("added") or 0,
                        "removed": ch.get("removed") or 0,
                    }
                    _emit_step_event(on_event, ws_step)
                return
        except Exception:
            pass

    return _on_notif


