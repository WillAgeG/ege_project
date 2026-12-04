"""Изолированный и единый агентский движок на базе `deepseek-harness-sdk` (DeepSeek Harness / Cordis)."""

from __future__ import annotations

import asyncio
import base64
from collections import OrderedDict
from dataclasses import dataclass, field
import hashlib
from importlib.metadata import PackageNotFoundError, version as pkg_version
import json
import os
from pathlib import Path
import re
import shutil
import sys
import threading
import time
from typing import Any, Callable
import uuid

from ..ai import extract_json
from .activity_trace import (
    VEKTOR_MCP_TOOL_NAMES,
    WorkspaceDiffTracker,
    _ext_from_file,
    _parse_args_obj,
    build_dsh_tool_call_step,
    build_mcp_tool_step,
    strip_mcp_prefix,
)
from .config import ModelEndpointSpec, TeacherAgentConfig, _env_or_dotenv, _read_local_dotenv
from .dsh_mcp_bridge import DshTurnContext, VektorMcpHttpBridge

try:
    from deepseek_harness import (  # type: ignore[import-not-found]
        ApprovalRequestParams,
        DeepSeekHarness,
        SdkProtocolError,
        UserQuestionRequest,
    )
    try:
        from deepseek_harness.client import JsonRpcError  # type: ignore[import-not-found]
    except ImportError:  # pragma: no cover
        JsonRpcError = SdkProtocolError  # type: ignore[assignment,misc]
    _DSH_INSTALLED = True
except ImportError:  # pragma: no cover - фоллбэк без опционального пакета
    ApprovalRequestParams = None  # type: ignore[assignment,misc]
    DeepSeekHarness = None  # type: ignore[assignment,misc]
    UserQuestionRequest = None  # type: ignore[assignment,misc]

    class SdkProtocolError(RuntimeError):  # type: ignore[no-redef]
        pass

    class JsonRpcError(RuntimeError):  # type: ignore[no-redef]
        pass

    _DSH_INSTALLED = False



from .dsh_config import (
    BUILTIN_TEACHER_SKILLS_DIR,
    DshWorkerConfig,
    _DEFAULT_SANDBOX_PERSONA,
    _MAX_POOLED_DAEMONS,
    _PendingApproval,
    _PendingQuestion,
    _PooledDaemon,
    _SAFE_ENV_KEYS,
    _dsh_sdk_version,
    _parse_bool_flag,
    _route_for_spec,
    build_sanitized_child_env,
    is_office_kit_ready,
    load_dsh_worker_config,
    normalize_reasoning_effort,
    normalize_work_tools,
    resolve_dsh_route,
    resolve_dsh_runtime_extra_env,
    write_provider_patch,
    write_unified_patch,
)
from .dsh_events import (
    MODEL_PRICE_PER_1M_USD,
    _clean_approval_reason,
    _emit_checklist_event,
    _emit_status_event,
    _emit_step_event,
    _extract_dsh_error,
    _extract_dsh_usage,
    _make_dsh_notif_handler,
    _normalize_usage_dict,
    _tool_status_label,
    estimate_usage_cost,
)
from .dsh_workspace import (
    _DATA_IMAGE_URL_RE,
    _HELPER_SCRIPT_EXTS,
    _IGNORED_WS_DIRS,
    _MAX_BINARY_FILE_BYTES,
    _MAX_BINARY_STAGED_FILES,
    _MAX_BINARY_TOTAL_BYTES,
    _MAX_FILE_BYTES,
    _MAX_GENERATED_ARTIFACT_BYTES,
    _MAX_STAGED_FILES,
    _MAX_TOTAL_BYTES,
    _MIME_TO_EXT,
    _OFFICE_DELIVERABLE_EXTS,
    _SESSION_SLUG_RE,
    _clear_persisted_dsh_session_state,
    _extract_binary_image_files,
    _has_persisted_dsh_session,
    _is_session_already_exists_error,
    _owner_slug,
    _resolve_safe_stage_path,
    _session_slug,
    build_dsh_multimodal_input,
    clear_owner_workspace,
    collect_created_workspace_files,
    session_paths,
    snapshot_workspace_files,
    stage_workspace_binary_files,
    stage_workspace_files,
)


class DshSandboxWorker:
    """Единый пул DeepSeek Harness (`deepseek-harness-sdk`) для чата, песочницы и проверки ДЗ."""

    def __init__(
        self,
        config: DshWorkerConfig,
        *,
        runner_fn: Callable[..., dict[str, Any]] | None = None,
    ) -> None:
        self.config = config
        self._runner_fn = runner_fn
        self._sem_loop: asyncio.AbstractEventLoop | None = None
        self._sem: asyncio.Semaphore | None = None
        self._active_jobs = 0
        self._closed = False
        self._pool_lock = threading.Lock()
        self._session_locks: dict[str, threading.Lock] = {}
        self._daemons: OrderedDict[str, _PooledDaemon] = OrderedDict()
        self._approvals_lock = threading.Lock()
        self._pending_approvals: dict[str, _PendingApproval] = {}
        self._questions_lock = threading.Lock()
        self._pending_questions: dict[str, _PendingQuestion] = {}
        self._mcp_bridge: VektorMcpHttpBridge | None = None

    def attach_vektor_mcp(self, tools: Any, orchestrator: Any) -> None:
        """Привязывает единый MCP-мост к исполнителю инструментов оркестратора."""
        store_obj = getattr(tools, "store", None)

        def _exec(tname: str, targs: dict[str, Any], ctx: DshTurnContext) -> dict[str, Any]:
            on_ev = getattr(ctx, "on_event", None)
            step_id = f"mcp-{uuid.uuid4().hex[:8]}"
            t0 = time.monotonic()
            start_step = build_mcp_tool_step(step_id, tname, targs, status="running")
            _emit_step_event(on_ev, start_step)
            _emit_status_event(
                on_ev,
                stage="tool",
                label=str(start_step.get("label") or _tool_status_label(tname)),
                tool_name=tname,
            )
            eff_args = dict(targs or {})
            if tname == "prepare_assignment_proposal" and hasattr(orchestrator, "maybe_expand_assignment_args"):
                try:
                    eff_args = asyncio.run(
                        orchestrator.maybe_expand_assignment_args(
                            eff_args,
                            owner_id=ctx.owner_id,
                            message=ctx.message,
                            model_id=getattr(ctx, "model_id", None),
                            on_event=on_ev,
                        )
                    )
                except Exception:
                    pass
            res = orchestrator.execute_enriched_tool(
                tname,
                eff_args,
                owner_id=ctx.owner_id,
                message=ctx.message,
                selected_course=ctx.selected_course,
                active_draft_id=ctx.active_draft_id,
                agent_mode=ctx.agent_mode,
                session_memory=ctx.session_memory,
                request_id=ctx.request_id,
                trace_id=ctx.trace_id,
                now_date=ctx.now_date,
                project_context=ctx.project_context,
                attachment_text=ctx.attachment_text,
                attachment_filename=ctx.attachment_filename,
                artifacts=ctx.artifacts,
            )
            dur_ms = max(1, int(round((time.monotonic() - t0) * 1000)))
            st = "done" if (not isinstance(res, dict) or res.get("ok", True)) else "error"
            done_step = build_mcp_tool_step(
                step_id,
                tname,
                targs,
                status=st,
                result=res if isinstance(res, dict) else None,
                duration_ms=dur_ms,
            )
            _emit_step_event(on_ev, done_step)
            return res

        if self._mcp_bridge is None:
            self._mcp_bridge = VektorMcpHttpBridge(tool_executor=_exec, store=store_obj)
        else:
            self._mcp_bridge.set_tool_executor(_exec)
            self._mcp_bridge.set_store(store_obj)

    def _get_session_lock(self, key: str) -> threading.Lock:
        with self._pool_lock:
            lk = self._session_locks.get(key)
            if lk is None:
                lk = threading.Lock()
                self._session_locks[key] = lk
            return lk

    def _get_semaphore(self) -> asyncio.Semaphore:
        loop = asyncio.get_running_loop()
        if self._sem is None or self._sem_loop is not loop:
            self._sem = asyncio.Semaphore(self.config.max_concurrency)
            self._sem_loop = loop
        return self._sem

    def is_unified_ready(
        self,
        ta_cfg: TeacherAgentConfig | None = None,
        model_id: str | None = None,
        *,
        model_spec_override: Any = None,
    ) -> bool:
        """Проверяет, готов ли DeepSeek Harness обслуживать данный запрос и модель."""
        if self._closed or not self.config.enabled:
            return False
        if not _DSH_INSTALLED and self._runner_fn is None:
            return False
        _, _, _, _, key, _, _ = resolve_dsh_route(
            ta_cfg, self.config, model_id, model_spec_override=model_spec_override
        )
        return bool(key)

    def has_persisted_session(self, owner_id: str, session_id: str) -> bool:
        try:
            sess_root, _, _, _ = session_paths(self.config.root_dir, owner_id, session_id)
        except ValueError:
            return False
        return (sess_root / ".dsh_session_ready").exists()

    def status(self) -> dict[str, Any]:
        with self._pool_lock:
            warm_daemons = len(self._daemons)
        return {
            "installed": _DSH_INSTALLED,
            "sdkVersion": _dsh_sdk_version(),
            "enabled": self.config.enabled,
            "ready": bool((_DSH_INSTALLED or self._runner_fn is not None) and self.config.enabled and self.config.api_key),
            "unifiedHarness": True,
            "mcpAttached": self._mcp_bridge is not None,
            "officeKitReady": is_office_kit_ready(),
            "warmDaemons": warm_daemons,
            "profile": self.config.profile,
            "provider": self.config.provider,
            "model": self.config.model,
            "baseUrlConfigured": bool(self.config.base_url),
            "maxConcurrency": self.config.max_concurrency,
            "activeJobs": self._active_jobs,
            "rootDir": str(self.config.root_dir),
        }

    def _has_warm_daemon(self, key: str) -> bool:
        with self._pool_lock:
            return key in self._daemons

    def _drop_daemon(self, key: str) -> None:
        with self._pool_lock:
            daemon = self._daemons.pop(key, None)
        if daemon is not None:
            if self._mcp_bridge is not None and daemon.mcp_channel:
                self._mcp_bridge.unregister_channel(daemon.mcp_channel)
            try:
                daemon.harness.close()
            except Exception:
                pass

    def list_pending_approvals(
        self,
        *,
        owner_id: str,
        session_id: str | None = None,
    ) -> list[dict[str, Any]]:
        """Возвращает активные запросы на подтверждение команд, принадлежащие owner_id."""
        clean_owner = str(owner_id or "").strip()
        clean_sid = str(session_id or "").strip() if session_id else ""
        with self._approvals_lock:
            items = [
                ap.to_public_dict()
                for ap in self._pending_approvals.values()
                if not ap.resolved
                and ap.owner_id == clean_owner
                and (not clean_sid or ap.session_id == clean_sid)
            ]
        items.sort(key=lambda it: float(it.get("createdAt") or 0.0))
        return items

    def resolve_approval(
        self,
        *,
        approval_id: str,
        owner_id: str,
        decision: str,
    ) -> dict[str, Any]:
        """Подтверждает или отклоняет заблокированный `approval/request` от пользователя."""
        raw_dec = str(decision or "").strip().lower()
        mapping = {
            "allow": "allowed-once",
            "allowed": "allowed-once",
            "allowed-once": "allowed-once",
            "approve": "allowed-once",
            "reject": "rejected",
            "rejected": "rejected",
            "deny": "rejected",
            "cancel": "cancelled",
            "cancelled": "cancelled",
        }
        outcome = mapping.get(raw_dec)
        if not outcome:
            raise ValueError(f"Недопустимое решение подтверждения: {decision}")

        clean_id = str(approval_id or "").strip()
        clean_owner = str(owner_id or "").strip()
        with self._approvals_lock:
            pending = self._pending_approvals.get(clean_id)
            if pending is None or pending.resolved:
                raise LookupError(f"Запрос подтверждения «{clean_id}» не найден или уже завершён.")
            if pending.owner_id != clean_owner:
                raise PermissionError("Нет прав для подтверждения этого действия.")
            pending.outcome = outcome
            pending.resolved = True
            pub = pending.to_public_dict(status_override=outcome)
            pending.event.set()
        return pub

    def cancel_session_approvals(self, *, owner_id: str, session_id: str) -> int:
        """Отменяет все ожидающие подтверждения команды указанной сессии и снимает блокировку."""
        clean_owner = str(owner_id or "").strip()
        clean_sid = str(session_id or "").strip()
        cancelled_count = 0
        with self._approvals_lock:
            for ap in self._pending_approvals.values():
                if not ap.resolved and ap.owner_id == clean_owner and ap.session_id == clean_sid:
                    ap.outcome = "cancelled"
                    ap.resolved = True
                    ap.event.set()
                    cancelled_count += 1
        return cancelled_count

    def _cancel_all_approvals(self) -> None:
        with self._approvals_lock:
            for ap in self._pending_approvals.values():
                if not ap.resolved:
                    ap.outcome = "cancelled"
                    ap.resolved = True
                    ap.event.set()

    def list_pending_questions(
        self,
        *,
        owner_id: str,
        session_id: str | None = None,
    ) -> list[dict[str, Any]]:
        """Возвращает активные карточки уточняющих вопросов (`ask_user_question`), принадлежащие owner_id."""
        clean_owner = str(owner_id or "").strip()
        clean_sid = str(session_id or "").strip() if session_id else ""
        with self._questions_lock:
            items = [
                q.to_public_dict()
                for q in self._pending_questions.values()
                if not q.resolved
                and q.owner_id == clean_owner
                and (not clean_sid or q.session_id == clean_sid)
            ]
        items.sort(key=lambda it: float(it.get("createdAt") or 0.0))
        return items

    def answer_user_question(
        self,
        *,
        question_id: str,
        owner_id: str,
        answers: list[dict[str, Any]] | None = None,
        cancelled: bool = False,
    ) -> dict[str, Any]:
        """Принимает ответ преподавателя или отмену на нативный `user-question/ask`."""
        clean_qid = str(question_id or "").strip()
        clean_owner = str(owner_id or "").strip()
        with self._questions_lock:
            pending = self._pending_questions.get(clean_qid)
            if pending is None or pending.resolved:
                raise LookupError(f"Уточняющий вопрос «{clean_qid}» не найден или уже завершён.")
            if pending.owner_id != clean_owner:
                raise PermissionError("Нет прав для ответа на этот вопрос.")

            if cancelled:
                pending.cancelled = True
                pending.answers = []
            else:
                ans_by_id: dict[str, dict[str, Any]] = {}
                for raw in (answers or []):
                    if isinstance(raw, dict) and str(raw.get("id") or "").strip():
                        ans_by_id[str(raw["id"]).strip()] = raw
                norm_answers: list[dict[str, Any]] = []
                for idx, orig in enumerate(pending.questions):
                    oid = str((orig.get("id") if isinstance(orig, dict) else "") or f"q-{idx + 1}")
                    supplied = ans_by_id.get(oid) or {}
                    raw_sel = supplied.get("selected") if isinstance(supplied.get("selected"), list) else []
                    sel = [str(x).strip() for x in raw_sel if str(x).strip()]
                    entry: dict[str, Any] = {"id": oid, "selected": sel}
                    custom_txt = str(supplied.get("custom") or "").strip()
                    if custom_txt:
                        entry["custom"] = custom_txt[:500]
                    norm_answers.append(entry)
                pending.cancelled = False
                pending.answers = norm_answers

            pending.resolved = True
            pub = pending.to_public_dict(status_override="cancelled" if pending.cancelled else "answered")
            pending.event.set()
        return pub

    def cancel_session_questions(self, *, owner_id: str, session_id: str) -> int:
        """Отменяет все ожидающие вопросы (`ask_user_question`) для указанной сессии."""
        clean_owner = str(owner_id or "").strip()
        clean_sid = str(session_id or "").strip()
        cancelled_count = 0
        with self._questions_lock:
            for q in self._pending_questions.values():
                if not q.resolved and q.owner_id == clean_owner and q.session_id == clean_sid:
                    q.cancelled = True
                    q.answers = []
                    q.resolved = True
                    q.event.set()
                    cancelled_count += 1
        return cancelled_count

    def _cancel_all_questions(self) -> None:
        with self._questions_lock:
            for q in self._pending_questions.values():
                if not q.resolved:
                    q.cancelled = True
                    q.answers = []
                    q.resolved = True
                    q.event.set()

    def _make_turn_question_handler(
        self,
        *,
        owner_id: str,
        session_id: str,
        on_event: Callable[[dict[str, Any]], None] | None,
        wait_timeout_sec: float,
    ) -> Callable[[Any, threading.Event], dict[str, Any]]:
        def _handle_question(req: Any, cancel_ev: threading.Event) -> dict[str, Any]:
            req_id = str(getattr(req, "request_id", "") or f"uq-{uuid.uuid4().hex[:8]}")
            raw_qs = list(getattr(req, "questions", ()) or ())
            question_id = f"uqd-{uuid.uuid4().hex[:10]}"
            pending = _PendingQuestion(
                question_id=question_id,
                request_id=req_id,
                owner_id=str(owner_id or ""),
                session_id=str(session_id or ""),
                questions=[dict(q) for q in raw_qs if isinstance(q, dict)],
                created_at=time.time(),
                event=threading.Event(),
            )
            with self._questions_lock:
                self._pending_questions[question_id] = pending

            if on_event is not None:
                try:
                    on_event({"type": "user_question", "question": pending.to_public_dict()})
                except Exception:
                    pass
                _emit_status_event(
                    on_event,
                    stage="question",
                    label="Жду ответа преподавателя…",
                    tool_name="ask_user_question",
                )

            deadline = time.monotonic() + max(5.0, float(wait_timeout_sec or 180.0))
            while not pending.event.is_set() and not cancel_ev.is_set():
                if time.monotonic() >= deadline:
                    break
                pending.event.wait(timeout=0.15)

            with self._questions_lock:
                self._pending_questions.pop(question_id, None)
                was_answered = pending.resolved and not pending.cancelled and not cancel_ev.is_set()
                answers_out = list(pending.answers or []) if was_answered else []

            status_final = "answered" if was_answered else "cancelled"
            if on_event is not None:
                try:
                    on_event({
                        "type": "user_question_resolved",
                        "question": pending.to_public_dict(status_override=status_final),
                    })
                except Exception:
                    pass
                _emit_status_event(
                    on_event,
                    stage="thinking",
                    label="Продолжаю с учётом ответа…" if was_answered else "Уточнение пропущено…",
                    tool_name="ask_user_question",
                )

            if not was_answered:
                return {"cancelled": True}
            return {"answers": answers_out}

        return _handle_question

    def _make_turn_approval_handler(
        self,
        *,
        harness: Any,
        owner_id: str,
        session_id: str,
        call_args_cache: dict[str, dict[str, Any]],
        call_args_lock: threading.Lock,
        on_event: Callable[[dict[str, Any]], None] | None,
        wait_timeout_sec: float,
    ) -> Callable[[Any], None]:
        def _handle_request(incoming: Any) -> None:
            payload = getattr(incoming, "payload", None)
            if not isinstance(payload, dict):
                payload = {}
            tool_name = str(payload.get("toolName") or payload.get("tool") or "bash")
            call_id = str(payload.get("callId") or "")
            raw_reason = str(payload.get("reason") or "")
            if ApprovalRequestParams is not None:
                try:
                    parsed_req = ApprovalRequestParams.model_validate(payload)
                    tool_name = str(parsed_req.toolName or tool_name)
                    call_id = str(parsed_req.callId or call_id)
                    raw_reason = str(parsed_req.reason or raw_reason)
                except Exception:
                    pass

            cached: dict[str, Any] | None = None
            if call_id:
                with call_args_lock:
                    cached = call_args_cache.get(call_id)
                if cached is None:
                    time.sleep(0.02)
                    with call_args_lock:
                        cached = call_args_cache.get(call_id)
            args_dict = (cached or {}).get("args") if isinstance((cached or {}).get("args"), dict) else {}
            cmd = str(args_dict.get("command") or "")[:2000]
            fpath = str(args_dict.get("file_path") or args_dict.get("path") or "")[:300]
            desc = str(args_dict.get("description") or "")[:300]
            clean_reason = _clean_approval_reason(raw_reason)

            approval_id = f"apr-{uuid.uuid4().hex[:10]}"
            pending = _PendingApproval(
                approval_id=approval_id,
                owner_id=str(owner_id or ""),
                session_id=str(session_id or ""),
                tool_name=tool_name,
                call_id=call_id,
                reason=clean_reason or desc or "Подтвердите выполнение операции в песочнице",
                command=cmd,
                file_path=fpath,
                description=desc,
                created_at=time.time(),
                event=threading.Event(),
            )
            with self._approvals_lock:
                self._pending_approvals[approval_id] = pending

            if on_event is not None:
                try:
                    on_event({"type": "approval_request", "approval": pending.to_public_dict()})
                except Exception:
                    pass
                _emit_status_event(
                    on_event,
                    stage="approval",
                    label="Жду подтверждения команды…",
                    tool_name=tool_name,
                )

            outcome = "cancelled"
            try:
                pending.event.wait(timeout=max(5.0, float(wait_timeout_sec or 180.0)))
                with self._approvals_lock:
                    self._pending_approvals.pop(approval_id, None)
                    if pending.resolved and pending.outcome in {"allowed-once", "rejected", "cancelled"}:
                        outcome = pending.outcome
            finally:
                with self._approvals_lock:
                    self._pending_approvals.pop(approval_id, None)

            try:
                harness.client.respond(incoming.id, {"outcome": outcome})
            except Exception:
                pass

            if on_event is not None:
                try:
                    on_event({
                        "type": "approval_resolved",
                        "approval": pending.to_public_dict(status_override=outcome),
                    })
                except Exception:
                    pass
                _emit_status_event(
                    on_event,
                    stage="tool" if outcome == "allowed-once" else "thinking",
                    label="Выполняю подтверждённую команду…" if outcome == "allowed-once" else "Команда отклонена…",
                    tool_name=tool_name,
                )

        return _handle_request

    def _acquire_daemon(
        self,
        *,
        pool_key: str,
        session_slug: str,
        dsh_home: Path,
        workspace: Path,
        tmp_dir: Path,
        dsh_provider: str,
        dsh_model: str,
        reasoning_effort: str | None = None,
        api_key_env: str,
        api_key: str,
        agent_mode: str,
        patch_path: Path,
        patch_hash: str,
        mcp_channel: str,
        initialize_timeout_sec: float,
        request_timeout_sec: float,
        approval_requests: bool = False,
        enable_user_questions: bool = False,
        enable_web_search: bool = False,
    ) -> tuple[_PooledDaemon, bool]:
        """Возвращает прогретый демон из LRU-пула или поднимает новый с `resume_session` при смене модели."""
        evicted: list[_PooledDaemon] = []
        with self._pool_lock:
            existing = self._daemons.get(pool_key)
            if existing is not None:
                if (
                    existing.provider == dsh_provider
                    and existing.model == dsh_model
                    and existing.reasoning_effort == reasoning_effort
                    and existing.agent_mode == agent_mode
                    and existing.patch_hash == patch_hash
                    and existing.approval_requests == approval_requests
                    and existing.enable_user_questions == enable_user_questions
                ):
                    existing.last_used = time.monotonic()
                    self._daemons.move_to_end(pool_key)
                    return existing, False
                self._daemons.pop(pool_key, None)
                evicted.append(existing)
            while len(self._daemons) >= _MAX_POOLED_DAEMONS:
                _, old_d = self._daemons.popitem(last=False)
                evicted.append(old_d)

        for old_d in evicted:
            if self._mcp_bridge is not None and old_d.mcp_channel and old_d.mcp_channel != mcp_channel:
                self._mcp_bridge.unregister_channel(old_d.mcp_channel)
            try:
                old_d.harness.close()
            except Exception:
                pass

        child_env = build_sanitized_child_env(
            dsh_home,
            tmp_dir,
            api_key_env_name=api_key_env,
            api_key=api_key,
            extra_env=resolve_dsh_runtime_extra_env(enable_web_search=enable_web_search),
            permission_mode="read-only" if approval_requests else "workspace-write",
        )
        daemon: _PooledDaemon | None = None

        def _dispatch_user_question(req: Any, cancel_ev: threading.Event) -> dict[str, Any]:
            d_ref = daemon
            if d_ref is None:
                return {"cancelled": True}
            with d_ref.question_cb_lock:
                q_cb = d_ref.active_question_cb
            if q_cb is None:
                return {"cancelled": True}
            return q_cb(req, cancel_ev)

        harness = DeepSeekHarness(
            dsh_home=str(dsh_home),
            cwd=str(workspace),
            profile=self.config.profile,
            patches=(str(patch_path),),
            provider=dsh_provider,
            model=dsh_model,
            reasoning_effort=reasoning_effort,
            max_tokens=self.config.max_tokens,
            env=child_env,
            initialize_timeout_seconds=initialize_timeout_sec,
            request_timeout_seconds=request_timeout_sec,
            shutdown_timeout_seconds=1.5,
            approval_requests=approval_requests,
            on_user_question=_dispatch_user_question if enable_user_questions else None,
        )
        harness.start()
        daemon = _PooledDaemon(
            harness=harness,
            provider=dsh_provider,
            model=dsh_model,
            agent_mode=agent_mode,
            patch_hash=patch_hash,
            mcp_channel=mcp_channel,
            last_used=time.monotonic(),
            reasoning_effort=reasoning_effort,
            approval_requests=approval_requests,
            enable_user_questions=enable_user_questions,
        )
        if approval_requests:
            def _pump_requests() -> None:
                while True:
                    try:
                        req = harness.client.next_request()
                    except Exception:
                        break
                    try:
                        if getattr(req, "method", "") == "approval/request":
                            with daemon.approval_cb_lock:
                                cb = daemon.active_approval_cb
                            if cb is not None:
                                threading.Thread(
                                    target=cb,
                                    args=(req,),
                                    name=f"dsh-apr-{session_slug[:12]}",
                                    daemon=True,
                                ).start()
                            else:
                                harness.client.respond(req.id, {"outcome": "cancelled"})
                        else:
                            harness.client.respond_error(
                                req.id,
                                code=-32601,
                                message=f"Unsupported client request: {getattr(req, 'method', '')}",
                            )
                    except Exception:
                        continue

            t_req = threading.Thread(
                target=_pump_requests,
                name=f"dsh-req-pump-{session_slug[:12]}",
                daemon=True,
            )
            daemon.request_thread = t_req
            t_req.start()

        with self._pool_lock:
            self._daemons[pool_key] = daemon
            self._daemons.move_to_end(pool_key)
        return daemon, True

    def _run_unified_sync_turn(
        self,
        *,
        owner_id: str,
        session_id: str,
        session_root: Path,
        dsh_home: Path,
        workspace: Path,
        tmp_dir: Path,
        session_slug: str,
        prompt: str,
        system_prompt: str,
        agent_mode: str,
        dsh_provider: str,
        api_kind: str,
        base_url: str,
        api_key_env: str,
        api_key: str,
        api_model: str,
        extra_cfg: dict[str, Any],
        ta_cfg: TeacherAgentConfig | None,
        turn_ctx: DshTurnContext | None,
        timeout_sec: float,
        reasoning_effort: str | None = None,
        perm_mode: str = "turbo",
        work_tools: dict[str, bool] | None = None,
        attachment_images: list[dict[str, Any]] | None = None,
        extra_specs: tuple[Any, ...] | None = None,
        on_event: Callable[[dict[str, Any]], None] | None = None,
    ) -> dict[str, Any]:
        pool_key = f"{_owner_slug(owner_id)}:{session_slug}"
        mcp_channel = f"{_owner_slug(owner_id)}-{session_slug}"
        eff_mode = "chat" if str(agent_mode or "").strip().lower() == "chat" else "work"
        review_mode = eff_mode == "work" and str(perm_mode or "").strip().lower() == "review"
        wt = normalize_work_tools(work_tools, eff_mode)
        mcp_url: str | None = None
        mcp_auth: str | None = None
        if self._mcp_bridge is not None and turn_ctx is not None:
            mcp_url = self._mcp_bridge.register_channel(
                mcp_channel,
                eff_mode,
                owner_id=owner_id,
                code_mode=wt.get("codeMode", True),
            )
            mcp_auth = self._mcp_bridge.auth_header()

        patch_path, patch_hash = write_unified_patch(
            session_root,
            dsh_cfg=self.config,
            ta_cfg=ta_cfg,
            dsh_provider=dsh_provider,
            api_kind=api_kind,
            base_url=base_url,
            api_key_env=api_key_env,
            api_model=api_model,
            extra_cfg=extra_cfg,
            agent_mode=eff_mode,
            system_prompt=system_prompt,
            perm_mode=perm_mode,
            work_tools=wt,
            mcp_url=mcp_url,
            mcp_auth=mcp_auth,
            extra_specs=extra_specs,
        )
        marker_file = session_root / ".dsh_session_ready"
        session_input = build_dsh_multimodal_input(prompt, attachment_images)

        if self._runner_fn is not None:
            child_env = build_sanitized_child_env(
                dsh_home,
                tmp_dir,
                api_key_env_name=api_key_env,
                api_key=api_key,
                extra_env=resolve_dsh_runtime_extra_env(enable_web_search=wt["web"]),
                permission_mode="read-only" if review_mode else "workspace-write",
            )
            if self._mcp_bridge is not None and turn_ctx is not None:
                self._mcp_bridge.set_turn_context(mcp_channel, turn_ctx)
            try:
                res = self._runner_fn(
                    config=self.config,
                    session_root=session_root,
                    dsh_home=dsh_home,
                    workspace=workspace,
                    tmp_dir=tmp_dir,
                    session_slug=session_slug,
                    prompt=prompt,
                    input_blocks=session_input if isinstance(session_input, list) else None,
                    attachment_images=attachment_images,
                    system_hint=system_prompt,
                    agent_mode=eff_mode,
                    perm_mode=perm_mode,
                    work_tools=wt,
                    approval_requests=review_mode,
                    provider=dsh_provider,
                    model=api_model,
                    reasoning_effort=reasoning_effort,
                    base_url=base_url,
                    mcp_url=mcp_url,
                    mcp_auth=mcp_auth,
                    patch_path=patch_path,
                    env=child_env,
                    resume=marker_file.exists(),
                    timeout_sec=timeout_sec,
                    turn_ctx=turn_ctx,
                )
            finally:
                if self._mcp_bridge is not None:
                    self._mcp_bridge.set_turn_context(mcp_channel, None)
            if res.get("ok") and str(prompt).strip() != "/compact":
                marker_file.write_text("1", encoding="utf-8")
            if "usage" not in res:
                res["usage"] = _normalize_usage_dict(None, default_steps=0)
            else:
                res["usage"] = _normalize_usage_dict(res.get("usage"))
            return res

        if DeepSeekHarness is None:
            return {"ok": False, "error": "Пакет deepseek-harness-sdk не установлен."}

        sess_lock = self._get_session_lock(pool_key)
        t0 = time.monotonic()
        with sess_lock:
            if self._mcp_bridge is not None and turn_ctx is not None:
                self._mcp_bridge.set_turn_context(mcp_channel, turn_ctx)
            active_daemon: _PooledDaemon | None = None
            try:
                sess_req_timeout = min(45.0, timeout_sec) if dsh_provider == "vektor-gigachat" else timeout_sec
                call_args_cache: dict[str, dict[str, Any]] = {}
                call_args_lock = threading.Lock()
                _on_notif = _make_dsh_notif_handler(
                    on_event=on_event,
                    workspace=workspace,
                    skip_vektor_mcp=True,
                    call_args_cache=call_args_cache if review_mode else None,
                    call_args_lock=call_args_lock if review_mode else None,
                )
                run_res = None
                was_resumed = False
                for attempt in range(2):
                    if (
                        not marker_file.exists()
                        and not self._has_warm_daemon(pool_key)
                        and _has_persisted_dsh_session(dsh_home, session_slug)
                    ):
                        _clear_persisted_dsh_session_state(dsh_home, session_slug)

                    daemon, started_fresh = self._acquire_daemon(
                        pool_key=pool_key,
                        session_slug=session_slug,
                        dsh_home=dsh_home,
                        workspace=workspace,
                        tmp_dir=tmp_dir,
                        dsh_provider=dsh_provider,
                        dsh_model=api_model,
                        reasoning_effort=reasoning_effort,
                        api_key_env=api_key_env,
                        api_key=api_key,
                        agent_mode=eff_mode,
                        patch_path=patch_path,
                        patch_hash=patch_hash,
                        mcp_channel=mcp_channel,
                        initialize_timeout_sec=min(self.config.initialize_timeout_sec, timeout_sec),
                        request_timeout_sec=sess_req_timeout,
                        approval_requests=review_mode,
                        enable_user_questions=wt["askUser"],
                        enable_web_search=wt["web"],
                    )
                    if started_fresh and not marker_file.exists() and _has_persisted_dsh_session(dsh_home, session_slug):
                        self._drop_daemon(pool_key)
                        _clear_persisted_dsh_session_state(dsh_home, session_slug)
                        daemon, started_fresh = self._acquire_daemon(
                            pool_key=pool_key,
                            session_slug=session_slug,
                            dsh_home=dsh_home,
                            workspace=workspace,
                            tmp_dir=tmp_dir,
                            dsh_provider=dsh_provider,
                            dsh_model=api_model,
                            reasoning_effort=reasoning_effort,
                            api_key_env=api_key_env,
                            api_key=api_key,
                            agent_mode=eff_mode,
                            patch_path=patch_path,
                            patch_hash=patch_hash,
                            mcp_channel=mcp_channel,
                            initialize_timeout_sec=min(self.config.initialize_timeout_sec, timeout_sec),
                            request_timeout_sec=sess_req_timeout,
                            approval_requests=review_mode,
                            enable_user_questions=wt["askUser"],
                            enable_web_search=wt["web"],
                        )
                    active_daemon = daemon

                    was_resumed = False
                    if started_fresh and marker_file.exists():
                        try:
                            session = daemon.harness.resume_session(session_slug)
                            was_resumed = True
                        except (JsonRpcError, SdkProtocolError, RuntimeError, ValueError):
                            if attempt == 0:
                                self._drop_daemon(pool_key)
                                marker_file.unlink(missing_ok=True)
                                _clear_persisted_dsh_session_state(dsh_home, session_slug)
                                continue
                            raise
                    else:
                        session = daemon.harness.start_session(session_slug)
                        was_resumed = not started_fresh

                    if review_mode:
                        apr_cb = self._make_turn_approval_handler(
                            harness=daemon.harness,
                            owner_id=owner_id,
                            session_id=session_id,
                            call_args_cache=call_args_cache,
                            call_args_lock=call_args_lock,
                            on_event=on_event,
                            wait_timeout_sec=min(180.0, timeout_sec),
                        )
                        with daemon.approval_cb_lock:
                            daemon.active_approval_cb = apr_cb
                    if wt["askUser"]:
                        q_cb = self._make_turn_question_handler(
                            owner_id=owner_id,
                            session_id=session_id,
                            on_event=on_event,
                            wait_timeout_sec=min(180.0, timeout_sec),
                        )
                        with daemon.question_cb_lock:
                            daemon.active_question_cb = q_cb

                    try:
                        run_res = session.run(session_input, on_notification=_on_notif)
                        break
                    except (JsonRpcError, SdkProtocolError, RuntimeError) as run_exc:
                        if attempt == 0 and _is_session_already_exists_error(run_exc):
                            self._drop_daemon(pool_key)
                            marker_file.unlink(missing_ok=True)
                            _clear_persisted_dsh_session_state(dsh_home, session_slug)
                            continue
                        raise
                    finally:
                        if review_mode and active_daemon is not None:
                            with active_daemon.approval_cb_lock:
                                active_daemon.active_approval_cb = None
                            self.cancel_session_approvals(owner_id=owner_id, session_id=session_id)
                        if wt["askUser"] and active_daemon is not None:
                            with active_daemon.question_cb_lock:
                                active_daemon.active_question_cb = None
                            self.cancel_session_questions(owner_id=owner_id, session_id=session_id)

                duration_ms = max(1, int(round((time.monotonic() - t0) * 1000)))
                events = list(getattr(run_res, "events", ()) or ())
                finish_reason = getattr(run_res, "finish_reason", None)
                final_text = str(getattr(run_res, "final_response", "") or "").strip()
                usage_stats = _extract_dsh_usage(events)

                if finish_reason == "error" or not finish_reason:
                    err_msg = _extract_dsh_error(events, final_text)
                    return {
                        "ok": False,
                        "finishReason": finish_reason or "error",
                        "finalResponse": final_text,
                        "eventsCount": len(events),
                        "durationMs": duration_ms,
                        "resumed": was_resumed,
                        "usage": usage_stats,
                        "error": err_msg or "DeepSeek Harness завершился с ошибкой.",
                    }

                if str(prompt).strip() != "/compact":
                    marker_file.write_text("1", encoding="utf-8")
                return {
                    "ok": True,
                    "finishReason": finish_reason,
                    "finalResponse": final_text or "Готово.",
                    "eventsCount": len(events),
                    "durationMs": duration_ms,
                    "resumed": was_resumed,
                    "usage": usage_stats,
                    "error": "",
                }
            except Exception as exc:
                self._drop_daemon(pool_key)
                return {
                    "ok": False,
                    "finishReason": "error",
                    "finalResponse": "",
                    "eventsCount": 0,
                    "durationMs": max(1, int(round((time.monotonic() - t0) * 1000))),
                    "resumed": False,
                    "error": f"{type(exc).__name__}: {exc}",
                }
            finally:
                if self._mcp_bridge is not None:
                    self._mcp_bridge.set_turn_context(mcp_channel, None)

    def list_session_workspace_files(self, owner_id: str, session_id: str) -> list[str]:
        """Возвращает имена обычных нескрытых файлов в рабочей папке указанного чата."""
        try:
            _, _, workspace, _ = session_paths(self.config.root_dir, owner_id, session_id)
        except ValueError:
            return []
        if not workspace.is_dir():
            return []
        out: list[str] = []
        for entry in sorted(workspace.iterdir(), key=lambda p: p.name):
            if len(out) >= 30:
                break
            if entry.name.startswith(".") or entry.is_symlink():
                continue
            if entry.is_file():
                out.append(entry.name)
        return out

    async def run_agent_turn(
        self,
        *,
        owner_id: str,
        session_id: str,
        prompt: str,
        system_prompt: str = _DEFAULT_SANDBOX_PERSONA,
        agent_mode: str = "work",
        perm_mode: str = "turbo",
        work_tools: dict[str, bool] | None = None,
        model_id: str | None = None,
        reasoning_effort: str | None = None,
        ta_cfg: TeacherAgentConfig | None = None,
        files: dict[str, str] | None = None,
        seed_files: dict[str, str] | None = None,
        attachment_images: list[dict[str, Any]] | None = None,
        turn_ctx: DshTurnContext | None = None,
        timeout_sec: float | None = None,
        model_spec_override: Any = None,
        on_event: Callable[[dict[str, Any]], None] | None = None,
    ) -> dict[str, Any]:
        """Универсальный асинхронный запуск хода агента (Чат, Работа, MCP Вектора, песочница) через `dsh`."""
        if self._closed:
            return {"ok": False, "error": "Движок DeepSeek Harness остановлен."}
        if not self.config.enabled:
            return {"ok": False, "error": "Движок DeepSeek Harness отключён."}
        if not _DSH_INSTALLED and self._runner_fn is None:
            return {"ok": False, "error": "Пакет deepseek-harness-sdk не установлен."}

        clean_prompt = str(prompt or "").strip() or (
            "Проанализируй прикреплённое изображение." if attachment_images else ""
        )
        if not clean_prompt:
            return {"ok": False, "error": "Пустой запрос для DeepSeek Harness."}

        dsh_provider, api_kind, base_url, api_key_env, api_key, api_model, extra_cfg = resolve_dsh_route(
            ta_cfg, self.config, model_id, model_spec_override=model_spec_override
        )
        active_spec = model_spec_override or (ta_cfg.resolve_model_spec(model_id) if ta_cfg is not None else None)
        canonical_model = (active_spec.id if active_spec is not None and getattr(active_spec, "id", None) else api_model) or api_model
        eff_reasoning = normalize_reasoning_effort(reasoning_effort, active_spec)
        if not api_key:
            return {"ok": False, "error": f"Не задан API-ключ для модели {api_model}."}

        sess_root, dsh_home, workspace, tmp_dir = session_paths(self.config.root_dir, owner_id, session_id)
        for p in (sess_root, dsh_home, workspace, tmp_dir):
            p.mkdir(parents=True, exist_ok=True)

        if seed_files:
            stage_workspace_files(workspace, seed_files, overwrite=False)
        staged_text = stage_workspace_files(workspace, files)
        staged_images = stage_workspace_binary_files(workspace, _extract_binary_image_files(attachment_images))
        staged_files = sorted(set(staged_text) | set(staged_images))
        before_ws_snapshot = snapshot_workspace_files(workspace)
        eff_mode = "chat" if str(agent_mode or "").strip().lower() == "chat" else "work"
        eff_perm = str(perm_mode or "turbo").strip().lower() or "turbo"
        wt = normalize_work_tools(work_tools, eff_mode)
        review_mode = eff_mode == "work" and eff_perm == "review"
        long_wait = review_mode or (eff_mode == "work" and (wt["askUser"] or wt["subagent"]))
        raw_timeout = float(timeout_sec or (max(300.0, float(self.config.timeout_sec)) if long_wait else self.config.timeout_sec))
        eff_timeout = max(5.0, min(360.0 if long_wait else 240.0, raw_timeout))
        s_slug = _session_slug(session_id)

        sem = self._get_semaphore()
        async with sem:
            self._active_jobs += 1
            t0 = time.monotonic()
            try:
                raw = await asyncio.wait_for(
                    asyncio.to_thread(
                        self._run_unified_sync_turn,
                        owner_id=owner_id,
                        session_id=session_id,
                        session_root=sess_root,
                        dsh_home=dsh_home,
                        workspace=workspace,
                        tmp_dir=tmp_dir,
                        session_slug=s_slug,
                        prompt=clean_prompt,
                        system_prompt=system_prompt,
                        agent_mode=eff_mode,
                        dsh_provider=dsh_provider,
                        api_kind=api_kind,
                        base_url=base_url,
                        api_key_env=api_key_env,
                        api_key=api_key,
                        api_model=api_model,
                        extra_cfg=extra_cfg,
                        ta_cfg=ta_cfg,
                        turn_ctx=turn_ctx,
                        timeout_sec=eff_timeout,
                        reasoning_effort=eff_reasoning,
                        perm_mode=eff_perm,
                        work_tools=wt,
                        attachment_images=attachment_images,
                        extra_specs=((model_spec_override,) if model_spec_override is not None else None),
                        on_event=on_event,
                    ),
                    timeout=eff_timeout + 5.0,
                )
            except asyncio.TimeoutError:
                self._drop_daemon(f"{_owner_slug(owner_id)}:{s_slug}")
                return {
                    "ok": False,
                    "sessionId": session_id,
                    "finishReason": "timeout",
                    "finalResponse": "",
                    "durationMs": int(round((time.monotonic() - t0) * 1000)),
                    "provider": dsh_provider,
                    "model": api_model,
                    "workspaceFiles": staged_files,
                    "error": f"Таймаут DeepSeek Harness ({int(eff_timeout)} с).",
                }
            except Exception as exc:
                return {
                    "ok": False,
                    "sessionId": session_id,
                    "finishReason": "error",
                    "finalResponse": "",
                    "durationMs": int(round((time.monotonic() - t0) * 1000)),
                    "provider": dsh_provider,
                    "model": api_model,
                    "workspaceFiles": staged_files,
                    "error": f"Ошибка DeepSeek Harness: {exc}",
                }
            finally:
                self._active_jobs = max(0, self._active_jobs - 1)

        dur = int(raw.get("durationMs") or int(round((time.monotonic() - t0) * 1000)))
        usage_stats = _normalize_usage_dict(raw.get("usage"))
        cost_usd, cost_rub = estimate_usage_cost(canonical_model, usage_stats)
        final_ws_files = self.list_session_workspace_files(owner_id, session_id) or staged_files
        created_files = collect_created_workspace_files(workspace, before_ws_snapshot)
        return {
            "ok": bool(raw.get("ok")),
            "sessionId": session_id,
            "finalResponse": str(raw.get("finalResponse") or ""),
            "finishReason": raw.get("finishReason"),
            "durationMs": dur,
            "provider": dsh_provider,
            "model": api_model,
            "canonicalModel": canonical_model,
            "workspaceFiles": final_ws_files,
            "createdFiles": created_files,
            "eventsCount": int(raw.get("eventsCount") or 0),
            "compacted": bool(raw.get("compacted", False)),
            "usage": usage_stats,
            "costUsd": cost_usd,
            "costRub": cost_rub,
            "error": str(raw.get("error") or ""),
            "dshWorker": {
                "engine": "deepseek-harness",
                "sessionId": session_id,
                "provider": dsh_provider,
                "model": api_model,
                "agentMode": eff_mode,
                "durationMs": dur,
                "workspaceFiles": final_ws_files,
                "resumed": bool(raw.get("resumed", False)),
                "usage": usage_stats,
                "costUsd": cost_usd,
                "costRub": cost_rub,
            },
        }

    def _run_sync_turn(
        self,
        *,
        owner_id: str = "",
        session_id: str = "",
        session_root: Path,
        dsh_home: Path,
        workspace: Path,
        tmp_dir: Path,
        session_slug: str,
        prompt: str,
        system_hint: str,
        timeout_sec: float,
        perm_mode: str = "turbo",
        attachment_images: list[dict[str, Any]] | None = None,
        on_event: Callable[[dict[str, Any]], None] | None = None,
    ) -> dict[str, Any]:
        review_mode = str(perm_mode or "").strip().lower() == "review"
        api_key_env = "DEEPSEEK_API_KEY" if self.config.provider == "deepseek-official" else "DSH_OPENAI_API_KEY"
        child_env = build_sanitized_child_env(
            dsh_home,
            tmp_dir,
            api_key_env_name=api_key_env,
            api_key=self.config.api_key,
            extra_env=resolve_dsh_runtime_extra_env(),
            permission_mode="read-only" if review_mode else "workspace-write",
        )
        patch_path = write_provider_patch(session_root, self.config, system_hint=system_hint, perm_mode=perm_mode)
        marker_file = session_root / ".dsh_session_ready"
        session_input = build_dsh_multimodal_input(prompt, attachment_images)

        if self._runner_fn is not None:
            res = self._runner_fn(
                config=self.config,
                session_root=session_root,
                dsh_home=dsh_home,
                workspace=workspace,
                tmp_dir=tmp_dir,
                session_slug=session_slug,
                prompt=prompt,
                input_blocks=session_input if isinstance(session_input, list) else None,
                attachment_images=attachment_images,
                system_hint=system_hint,
                perm_mode=perm_mode,
                approval_requests=review_mode,
                patch_path=patch_path,
                env=child_env,
                resume=marker_file.exists(),
                timeout_sec=timeout_sec,
            )
            if res.get("ok") and str(prompt).strip() != "/compact":
                marker_file.write_text("1", encoding="utf-8")
            if "usage" not in res:
                res["usage"] = _normalize_usage_dict(None, default_steps=0)
            else:
                res["usage"] = _normalize_usage_dict(res.get("usage"))
            return res

        if DeepSeekHarness is None:
            return {"ok": False, "error": "Пакет deepseek-harness-sdk не установлен."}

        t0 = time.monotonic()
        call_args_cache: dict[str, dict[str, Any]] = {}
        call_args_lock = threading.Lock()
        _on_notif = _make_dsh_notif_handler(
            on_event=on_event,
            workspace=workspace,
            skip_vektor_mcp=False,
            call_args_cache=call_args_cache if review_mode else None,
            call_args_lock=call_args_lock if review_mode else None,
        )
        run_res = None
        for attempt in range(2):
            if not marker_file.exists() and _has_persisted_dsh_session(dsh_home, session_slug):
                _clear_persisted_dsh_session_state(dsh_home, session_slug)
            retry_clean = False
            with DeepSeekHarness(
                dsh_home=str(dsh_home),
                cwd=str(workspace),
                profile=self.config.profile,
                patches=(str(patch_path),),
                provider=self.config.provider,
                model=self.config.model,
                max_tokens=self.config.max_tokens,
                env=child_env,
                initialize_timeout_seconds=min(self.config.initialize_timeout_sec, timeout_sec),
                request_timeout_seconds=timeout_sec,
                shutdown_timeout_seconds=1.5,
                approval_requests=review_mode,
            ) as harness:
                apr_handler = (
                    self._make_turn_approval_handler(
                        harness=harness,
                        owner_id=owner_id,
                        session_id=session_id,
                        call_args_cache=call_args_cache,
                        call_args_lock=call_args_lock,
                        on_event=on_event,
                        wait_timeout_sec=min(180.0, timeout_sec),
                    )
                    if review_mode
                    else None
                )
                stop_pump = threading.Event()
                if review_mode and apr_handler is not None:
                    def _sync_pump(
                        _stop: threading.Event = stop_pump,
                        _apr: Callable[[Any], Any] = apr_handler,
                        _harness: Any = harness,
                    ) -> None:
                        while not _stop.is_set():
                            try:
                                req = _harness.client.next_request()
                            except Exception:
                                break
                            if _stop.is_set():
                                break
                            try:
                                if getattr(req, "method", "") == "approval/request":
                                    threading.Thread(target=_apr, args=(req,), daemon=True).start()
                                else:
                                    _harness.client.respond_error(
                                        req.id,
                                        code=-32601,
                                        message=f"Unsupported client request: {getattr(req, 'method', '')}",
                                    )
                            except Exception:
                                continue

                    threading.Thread(target=_sync_pump, daemon=True).start()

                if marker_file.exists():
                    try:
                        session = harness.resume_session(session_slug)
                    except (JsonRpcError, SdkProtocolError, RuntimeError, ValueError):
                        if attempt == 0:
                            retry_clean = True
                        else:
                            raise
                else:
                    session = harness.start_session(session_slug)

                if not retry_clean:
                    try:
                        run_res = session.run(session_input, on_notification=_on_notif)
                    except (JsonRpcError, SdkProtocolError, RuntimeError) as run_exc:
                        if attempt == 0 and _is_session_already_exists_error(run_exc):
                            retry_clean = True
                        else:
                            raise
                    finally:
                        stop_pump.set()
                        if review_mode:
                            self.cancel_session_approvals(owner_id=owner_id, session_id=session_id)
                else:
                    stop_pump.set()
            if retry_clean:
                marker_file.unlink(missing_ok=True)
                _clear_persisted_dsh_session_state(dsh_home, session_slug)
                continue
            break

        duration_ms = max(1, int(round((time.monotonic() - t0) * 1000)))
        events = list(getattr(run_res, "events", ()) or ())
        finish_reason = getattr(run_res, "finish_reason", None)
        final_text = str(getattr(run_res, "final_response", "") or "").strip()
        usage_stats = _extract_dsh_usage(events)

        if finish_reason == "error" or not finish_reason:
            err_msg = _extract_dsh_error(events, final_text)
            return {
                "ok": False,
                "finishReason": finish_reason or "error",
                "finalResponse": final_text,
                "eventsCount": len(events),
                "durationMs": duration_ms,
                "usage": usage_stats,
                "error": err_msg or "Воркер DeepSeek Harness завершился с ошибкой.",
            }

        if str(prompt).strip() != "/compact":
            marker_file.write_text("1", encoding="utf-8")
        return {
            "ok": True,
            "finishReason": finish_reason,
            "finalResponse": final_text or "Готово.",
            "eventsCount": len(events),
            "durationMs": duration_ms,
            "usage": usage_stats,
            "error": "",
        }

    async def run_session_turn(
        self,
        *,
        owner_id: str,
        session_id: str,
        prompt: str,
        files: dict[str, str] | None = None,
        seed_files: dict[str, str] | None = None,
        attachment_images: list[dict[str, Any]] | None = None,
        system_hint: str = "",
        perm_mode: str = "turbo",
        timeout_sec: float | None = None,
        on_event: Callable[[dict[str, Any]], None] | None = None,
    ) -> dict[str, Any]:
        """Запускает один шаг агента DeepSeek Harness в изолированной директории песочницы."""
        if self._closed:
            return {"ok": False, "error": "Воркер DeepSeek Harness остановлен."}
        if not self.config.enabled:
            return {
                "ok": False,
                "error": "Изолированный воркер DeepSeek Harness отключён (установите DSH_WORKER_ENABLED=1).",
            }
        if not _DSH_INSTALLED and self._runner_fn is None:
            return {"ok": False, "error": "Пакет deepseek-harness-sdk не установлен в окружении сервера."}
        if not self.config.api_key:
            return {"ok": False, "error": "Не задан API-ключ для DeepSeek Harness."}

        clean_prompt = str(prompt or "").strip() or (
            "Проанализируй прикреплённое изображение." if attachment_images else ""
        )
        if not clean_prompt:
            return {"ok": False, "error": "Пустой запрос для воркера песочницы."}

        sess_root, dsh_home, workspace, tmp_dir = session_paths(self.config.root_dir, owner_id, session_id)
        for p in (sess_root, dsh_home, workspace, tmp_dir):
            p.mkdir(parents=True, exist_ok=True)

        if seed_files:
            stage_workspace_files(workspace, seed_files, overwrite=False)
        staged_text = stage_workspace_files(workspace, files)
        staged_images = stage_workspace_binary_files(workspace, _extract_binary_image_files(attachment_images))
        staged_files = sorted(set(staged_text) | set(staged_images))
        before_ws_snapshot = snapshot_workspace_files(workspace)
        eff_perm = str(perm_mode or "turbo").strip().lower() or "turbo"
        review_mode = eff_perm == "review"
        raw_timeout = float(timeout_sec or (max(300.0, float(self.config.timeout_sec)) if review_mode else self.config.timeout_sec))
        eff_timeout = max(5.0, min(360.0 if review_mode else 240.0, raw_timeout))
        s_slug = _session_slug(session_id)

        sem = self._get_semaphore()
        async with sem:
            self._active_jobs += 1
            t0 = time.monotonic()
            try:
                raw = await asyncio.wait_for(
                    asyncio.to_thread(
                        self._run_sync_turn,
                        owner_id=owner_id,
                        session_id=session_id,
                        session_root=sess_root,
                        dsh_home=dsh_home,
                        workspace=workspace,
                        tmp_dir=tmp_dir,
                        session_slug=s_slug,
                        prompt=clean_prompt,
                        system_hint=system_hint,
                        timeout_sec=eff_timeout,
                        perm_mode=eff_perm,
                        attachment_images=attachment_images,
                        on_event=on_event,
                    ),
                    timeout=eff_timeout + 5.0,
                )
            except asyncio.TimeoutError:
                return {
                    "ok": False,
                    "sessionId": session_id,
                    "finishReason": "timeout",
                    "finalResponse": "",
                    "durationMs": int(round((time.monotonic() - t0) * 1000)),
                    "profile": self.config.profile,
                    "provider": self.config.provider,
                    "model": self.config.model,
                    "workspaceFiles": staged_files,
                    "eventsCount": 0,
                    "compacted": False,
                    "error": f"Таймаут песочницы DeepSeek Harness ({int(eff_timeout)} с).",
                }
            except Exception as exc:
                return {
                    "ok": False,
                    "sessionId": session_id,
                    "finishReason": "error",
                    "finalResponse": "",
                    "durationMs": int(round((time.monotonic() - t0) * 1000)),
                    "profile": self.config.profile,
                    "provider": self.config.provider,
                    "model": self.config.model,
                    "workspaceFiles": staged_files,
                    "eventsCount": 0,
                    "compacted": False,
                    "error": f"Ошибка песочницы DeepSeek Harness: {exc}",
                }
            finally:
                self._active_jobs = max(0, self._active_jobs - 1)

        usage_stats = _normalize_usage_dict(raw.get("usage"))
        cost_usd, cost_rub = estimate_usage_cost(self.config.model, usage_stats)
        final_ws_files = self.list_session_workspace_files(owner_id, session_id) or staged_files
        return {
            "ok": bool(raw.get("ok")),
            "sessionId": session_id,
            "finalResponse": str(raw.get("finalResponse") or ""),
            "finishReason": raw.get("finishReason"),
            "durationMs": int(raw.get("durationMs") or int(round((time.monotonic() - t0) * 1000))),
            "profile": self.config.profile,
            "provider": self.config.provider,
            "model": self.config.model,
            "workspaceFiles": final_ws_files,
            "createdFiles": collect_created_workspace_files(workspace, before_ws_snapshot),
            "eventsCount": int(raw.get("eventsCount") or 0),
            "compacted": bool(raw.get("compacted", False)),
            "usage": usage_stats,
            "costUsd": cost_usd,
            "costRub": cost_rub,
            "error": str(raw.get("error") or ""),
        }

    async def compact_session(
        self,
        *,
        owner_id: str,
        session_id: str,
        agent_mode: str = "work",
        model_id: str | None = None,
        ta_cfg: TeacherAgentConfig | None = None,
    ) -> dict[str, Any]:
        """Вызывает встроенную команду `/compact` для изолированной чат- или рабочей сессии."""
        sess_root, _, _, _ = session_paths(self.config.root_dir, owner_id, session_id)
        marker_file = sess_root / ".dsh_session_ready"
        if not marker_file.exists():
            return {
                "ok": True,
                "sessionId": session_id,
                "compacted": False,
                "message": "История DeepSeek Harness в этой сессии пока пуста — сжимать нечего.",
            }
        # Для /compact в реальном едином режиме используем выбранную модель или fallback-модель (если GigaChat недоступен)
        if ta_cfg is not None and ta_cfg.model_specs and self._runner_fn is None:
            compact_model = str(model_id or ta_cfg.default_model_id or "").strip()
            compact_spec = next((sp for sp in ta_cfg.model_specs if sp.id == compact_model), None)
            if compact_model == "gigachat3" or (compact_spec is not None and compact_spec.provider == "gigachat"):
                for sp in ta_cfg.model_specs:
                    if sp.provider != "gigachat" and sp.id != "gigachat3":
                        compact_model = sp.id
                        break
            res = await self.run_agent_turn(
                owner_id=owner_id,
                session_id=session_id,
                prompt="/compact",
                system_prompt=_DEFAULT_SANDBOX_PERSONA,
                agent_mode=agent_mode,
                model_id=compact_model,
                ta_cfg=ta_cfg,
                timeout_sec=min(45.0, self.config.timeout_sec),
            )
        else:
            res = await self.run_session_turn(
                owner_id=owner_id,
                session_id=session_id,
                prompt="/compact",
                timeout_sec=min(45.0, self.config.timeout_sec),
            )
        if not res.get("ok"):
            return {
                "ok": False,
                "sessionId": session_id,
                "compacted": False,
                "error": res.get("error") or "Не удалось сжать контекст DeepSeek Harness.",
            }
        return {
            "ok": True,
            "sessionId": session_id,
            "compacted": True,
            "message": res.get("finalResponse") or "Контекст DeepSeek Harness сжат.",
            "durationMs": res.get("durationMs", 0),
        }

    async def run_homework_sandbox_review(
        self,
        *,
        owner_id: str,
        submission: dict[str, Any],
        bundle: dict[str, Any],
        rubric: list[dict[str, Any]],
        instructions: str = "",
        model_id: str | None = None,
        ta_cfg: TeacherAgentConfig | None = None,
    ) -> dict[str, Any] | None:
        """Запускает проверку работы студента через DeepSeek Harness (для любой выбранной модели) и возвращает JSON."""
        if ta_cfg is not None and ta_cfg.model_specs:
            if not self.is_unified_ready(ta_cfg, model_id):
                return None
        elif not self.status().get("ready"):
            return None

        sub_id = str(submission.get("id") or "hw")
        temp_sid = f"hw-{_session_slug(sub_id)[:24]}-{uuid.uuid4().hex[:6]}"
        files_to_stage: dict[str, str] = {}
        filenames = [str(f) for f in (bundle.get("filenames") or []) if f]
        combined = str(bundle.get("combinedText") or "").strip()
        if filenames and combined:
            files_to_stage[filenames[0]] = combined
        elif combined:
            ext = "sql" if "join" in combined.lower() or "select " in combined.lower() else "py"
            files_to_stage[f"submission.{ext}"] = combined

        rubric_lines = "\n".join(f"- {r['name']} (макс. {r['maxPoints']} б.)" for r in rubric)
        prompt = (
            f"Проверь работу студента в текущей директории (файлы: {', '.join(files_to_stage) or 'только текст в условии'}).\n"
            f"Задание: {submission.get('assignmentTitle', '')}\n"
            f"Условие: {str(submission.get('assignmentPrompt') or '')[:1000]}\n"
            f"Критерии оценивания:\n{rubric_lines}\n"
            + (f"Инструкции преподавателя: {instructions.strip()[:500]}\n" if instructions.strip() else "")
            + "\nПри необходимости запусти код или проверь синтаксис в терминале (только внутри ./). "
            "Верни ТОЛЬКО валидный JSON-объект без пояснений вокруг: "
            '{"summary": "...", "strengths": ["..."], "issues": ["..."], '
            '"criteriaBreakdown": [{"criterion": "...", "suggestedPoints": 0, "status": "met|partial|missing", '
            '"evidence": "...", "advice": "..."}], "draftComment": "..."}.'
        )
        try:
            if ta_cfg is not None and ta_cfg.model_specs and (model_id and model_id != "deepseek-harness"):
                sys_p = _DEFAULT_SANDBOX_PERSONA
                if instructions.strip():
                    sys_p += f"\n\nИнструкции преподавателя:\n{instructions.strip()[:1500]}"
                res = await self.run_agent_turn(
                    owner_id=owner_id,
                    session_id=temp_sid,
                    prompt=prompt,
                    system_prompt=sys_p,
                    agent_mode="work",
                    model_id=model_id,
                    ta_cfg=ta_cfg,
                    files=files_to_stage,
                    timeout_sec=min(45.0, self.config.timeout_sec),
                )
            else:
                res = await self.run_session_turn(
                    owner_id=owner_id,
                    session_id=temp_sid,
                    prompt=prompt,
                    files=files_to_stage,
                    system_hint=instructions,
                    timeout_sec=min(45.0, self.config.timeout_sec),
                )
            if not res.get("ok"):
                return None
            parsed = extract_json(str(res.get("finalResponse") or ""))
            if not isinstance(parsed, dict):
                return None
            parsed["_dshMeta"] = {
                "durationMs": res.get("durationMs", 0),
                "finishReason": res.get("finishReason"),
                "workspaceFiles": res.get("workspaceFiles") or [],
                "provider": res.get("provider") or self.config.provider,
                "model": res.get("model") or model_id,
                "usage": res.get("usage") or {},
                "costUsd": float(res.get("costUsd") or 0.0),
                "costRub": float(res.get("costRub") or 0.0),
            }
            return parsed
        finally:
            self.cleanup_session(owner_id, temp_sid)

    def cleanup_session(self, owner_id: str, session_id: str) -> bool:
        """Закрывает прогретый демон (если есть) и удаляет изолированную директорию сессии с диска."""
        self.cancel_session_approvals(owner_id=owner_id, session_id=session_id)
        self.cancel_session_questions(owner_id=owner_id, session_id=session_id)
        try:
            sess_root, _, _, _ = session_paths(self.config.root_dir, owner_id, session_id)
        except ValueError:
            return False
        pool_key = f"{_owner_slug(owner_id)}:{_session_slug(session_id)}"
        self._drop_daemon(pool_key)
        if not sess_root.exists():
            return False
        shutil.rmtree(sess_root, ignore_errors=True)
        return True

    def cleanup_owner(self, owner_id: str) -> dict[str, Any]:
        """Отменяет незавершённые апрувы/вопросы, закрывает демонов и удаляет песочницу владельца."""
        clean_owner = str(owner_id or "").strip()
        if not clean_owner:
            return {
                "cancelledApprovals": 0,
                "cancelledQuestions": 0,
                "closedDaemons": 0,
                "workspaceRemoved": False,
            }

        cancelled_approvals = 0
        with self._approvals_lock:
            for ap in self._pending_approvals.values():
                if not ap.resolved and ap.owner_id == clean_owner:
                    ap.outcome = "cancelled"
                    ap.resolved = True
                    ap.event.set()
                    cancelled_approvals += 1

        cancelled_questions = 0
        with self._questions_lock:
            for q in self._pending_questions.values():
                if not q.resolved and q.owner_id == clean_owner:
                    q.cancelled = True
                    q.answers = []
                    q.resolved = True
                    q.event.set()
                    cancelled_questions += 1

        prefix = f"{_owner_slug(clean_owner)}:"
        with self._pool_lock:
            matching_keys = [k for k in self._daemons if k.startswith(prefix)]
        for key in matching_keys:
            self._drop_daemon(key)

        workspace_removed = clear_owner_workspace(self.config.root_dir, clean_owner)
        return {
            "cancelledApprovals": cancelled_approvals,
            "cancelledQuestions": cancelled_questions,
            "closedDaemons": len(matching_keys),
            "workspaceRemoved": workspace_removed,
        }

    def stage_session_binary_files(
        self,
        owner_id: str,
        session_id: str,
        files: dict[str, bytes] | None,
    ) -> list[str]:
        """Раскладывает бинарные вложения (изображения) в workspace сессии без запуска демона."""
        if not files:
            return []
        sess_root, dsh_home, workspace, tmp_dir = session_paths(self.config.root_dir, owner_id, session_id)
        for p in (sess_root, dsh_home, workspace, tmp_dir):
            p.mkdir(parents=True, exist_ok=True)
        return stage_workspace_binary_files(workspace, files)

    def reset_conversation_state(self, owner_id: str, session_id: str) -> None:
        """Сбрасывает прогретого демона, маркер и сохранённую историю DSH, сохраняя файлы workspace."""
        try:
            sess_root, dsh_home, _, _ = session_paths(self.config.root_dir, owner_id, session_id)
        except ValueError:
            return
        slug = _session_slug(session_id)
        pool_key = f"{_owner_slug(owner_id)}:{slug}"
        self._drop_daemon(pool_key)
        marker_file = sess_root / ".dsh_session_ready"
        try:
            marker_file.unlink(missing_ok=True)
        except OSError:
            pass
        _clear_persisted_dsh_session_state(dsh_home, slug)

    def close(self) -> None:
        self._closed = True
        self._cancel_all_approvals()
        self._cancel_all_questions()
        with self._pool_lock:
            daemons = list(self._daemons.values())
            self._daemons.clear()
        for daemon in daemons:
            try:
                daemon.harness.close()
            except Exception:
                pass
        if self._mcp_bridge is not None:
            self._mcp_bridge.close()
