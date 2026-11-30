"""Изолированный пакет ИИ-помощника преподавателя вуза (Кейс №3 GigaChat)."""

from .chunk_uploads import ChunkUploadManager, get_upload_runtime_config
from .config import ModelEndpointSpec, TeacherAgentConfig, load_teacher_agent_config
from .course_advisor import (
    apply_course_proposal,
    apply_publish_assignment,
    build_announcement_proposal,
    build_assignment_proposal,
    build_publish_assignment_proposal,
    build_search_enrichment_proposal,
    detect_command_intent,
    is_announcement_query,
    is_publish_assignment_query,
    select_mcp_tool_for_query,
    send_announcement_to_group_chat,
)
from .dsh_worker import DshSandboxWorker, DshWorkerConfig, load_dsh_worker_config
from .homework_grader import (
    AUTO_REVIEW_MODELS,
    DEFAULT_AUTO_REVIEW_MODEL_ID,
    build_auto_review_models,
    parse_rubric_items,
    run_homework_autocheck,
)
from .mcp_registry import MCP_TOOL_DEFINITIONS, handle_mcp_jsonrpc, list_mcp_tools
from .orchestrator import TeacherAgentOrchestrator
from .pdf_export import PDF_ENGINE_NAME, build_course_pdf
from .pptx_export import build_course_pptx, build_presentation_pptx, extract_course_hierarchy
from .rag_search import run_system_rag_search
from .semantic_router import RouteDecision, VectorSemanticRouter
from .seed import (
    ensure_demo_hw_submissions,
    seed_demo_stand,
    set_pdf_conflict,
    set_prompt_injection,
    set_schedule_outage,
)
from .sql_review import analyze_submission, inspect_sql_ast
from .store import TeacherAgentStore
from .subscriptions import (
    MODEL_REQUIRED_PLAN,
    PAID_PLAN_ORDER,
    SUBSCRIPTION_PLANS,
    build_quota_summary,
    decorate_available_models,
    get_plan,
    is_model_unlocked,
    list_paid_plans_public,
    normalize_plan_id,
    required_plan_for_model,
)
from .temporal import TemporalSpan, resolve_temporal_expressions
from .tools import OPENAI_TOOL_SCHEMAS, TeacherAgentTools

__all__ = [
    "AUTO_REVIEW_MODELS",
    "ChunkUploadManager",
    "DEFAULT_AUTO_REVIEW_MODEL_ID",
    "DshSandboxWorker",
    "DshWorkerConfig",
    "MCP_TOOL_DEFINITIONS",
    "MODEL_REQUIRED_PLAN",
    "ModelEndpointSpec",
    "OPENAI_TOOL_SCHEMAS",
    "PAID_PLAN_ORDER",
    "PDF_ENGINE_NAME",
    "RouteDecision",
    "SUBSCRIPTION_PLANS",
    "TeacherAgentConfig",
    "TeacherAgentOrchestrator",
    "TeacherAgentStore",
    "TeacherAgentTools",
    "TemporalSpan",
    "VectorSemanticRouter",
    "analyze_submission",
    "apply_course_proposal",
    "apply_publish_assignment",
    "build_announcement_proposal",
    "build_assignment_proposal",
    "build_auto_review_models",
    "build_course_pdf",
    "build_course_pptx",
    "build_presentation_pptx",
    "build_publish_assignment_proposal",
    "build_quota_summary",
    "build_search_enrichment_proposal",
    "decorate_available_models",
    "detect_command_intent",
    "ensure_demo_hw_submissions",
    "extract_course_hierarchy",
    "get_plan",
    "get_upload_runtime_config",
    "handle_mcp_jsonrpc",
    "inspect_sql_ast",
    "is_announcement_query",
    "is_model_unlocked",
    "is_publish_assignment_query",
    "list_mcp_tools",
    "list_paid_plans_public",
    "load_dsh_worker_config",
    "load_teacher_agent_config",
    "normalize_plan_id",
    "parse_rubric_items",
    "required_plan_for_model",
    "resolve_temporal_expressions",
    "run_homework_autocheck",
    "run_system_rag_search",
    "seed_demo_stand",
    "select_mcp_tool_for_query",
    "send_announcement_to_group_chat",
    "set_pdf_conflict",
    "set_prompt_injection",
    "set_schedule_outage",
]
