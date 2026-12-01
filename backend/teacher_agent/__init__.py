"""Изолированный пакет ИИ-помощника преподавателя вуза (Кейс №3 GigaChat)."""

from .automation_runner import TeacherAgentAutomationRunner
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
from .cron_utils import (
    SCHEDULE_PRESETS,
    STARTER_TEMPLATES,
    SUPPORTED_TIMEZONES,
    compute_next_cron_utc,
    compute_once_run_utc,
    describe_cron_ru,
    parse_cron_expr,
)
from .decision_router import GeminiDecisionRouter, TurnDecision, select_tools_for_turn
from .dsh_worker import (
    DshSandboxWorker,
    DshWorkerConfig,
    build_dsh_multimodal_input,
    load_dsh_worker_config,
    normalize_work_tools,
)
from .homework_grader import (
    AUTO_REVIEW_MODELS,
    DEFAULT_AUTO_REVIEW_MODEL_ID,
    build_auto_review_models,
    parse_rubric_items,
    run_homework_autocheck,
)
from .mcp_registry import MCP_TOOL_DEFINITIONS, handle_mcp_jsonrpc, list_mcp_tools
from .mcp_resources import (
    MCP_RESOURCE_CATEGORIES,
    MCP_RESOURCE_TEMPLATES,
    list_mcp_resource_templates,
    list_mcp_resources,
    read_mcp_resource,
)
from .office_preview import (
    PREVIEWABLE_OFFICE_EXTS,
    OfficePreviewError,
    get_preview_page_path,
    is_previewable_office_file,
    render_document_preview,
)
from .orchestrator import TeacherAgentOrchestrator
from .pdf_export import PDF_ENGINE_NAME, build_course_pdf, build_document_pdf
from .pptx_export import build_course_pptx, build_presentation_pptx, extract_course_hierarchy
from .rag_search import run_system_rag_search
from .semantic_router import RouteDecision, VectorSemanticRouter
from .seed import (
    PLATFORM_OWNER_ID,
    ensure_demo_hw_submissions,
    ensure_platform_courses,
    seed_demo_stand,
    set_pdf_conflict,
    set_prompt_injection,
    set_schedule_outage,
)
from .sql_review import analyze_submission, inspect_sql_ast
from .store import TeacherAgentStore
from .subscriptions import (
    ALL_PLAN_ORDER,
    MODEL_REQUIRED_PLAN,
    PAID_PLAN_ORDER,
    SUBSCRIPTION_PLANS,
    build_quota_summary,
    decorate_available_models,
    effective_tokens_from_usage,
    get_plan,
    is_model_unlocked,
    list_paid_plans_public,
    list_plan_limits_config,
    normalize_plan_id,
    required_plan_for_model,
)
from .temporal import TemporalSpan, resolve_temporal_expressions
from .tools import OPENAI_TOOL_SCHEMAS, TeacherAgentTools
from .ui_blocks import collect_ui_blocks_and_artifacts

__all__ = [
    "ALL_PLAN_ORDER",
    "AUTO_REVIEW_MODELS",
    "ChunkUploadManager",
    "DEFAULT_AUTO_REVIEW_MODEL_ID",
    "DshSandboxWorker",
    "DshWorkerConfig",
    "GeminiDecisionRouter",
    "MCP_RESOURCE_CATEGORIES",
    "MCP_RESOURCE_TEMPLATES",
    "MCP_TOOL_DEFINITIONS",
    "MODEL_REQUIRED_PLAN",
    "ModelEndpointSpec",
    "OPENAI_TOOL_SCHEMAS",
    "OfficePreviewError",
    "PAID_PLAN_ORDER",
    "PDF_ENGINE_NAME",
    "PLATFORM_OWNER_ID",
    "PREVIEWABLE_OFFICE_EXTS",
    "RouteDecision",
    "SCHEDULE_PRESETS",
    "STARTER_TEMPLATES",
    "SUBSCRIPTION_PLANS",
    "SUPPORTED_TIMEZONES",
    "TeacherAgentAutomationRunner",
    "TeacherAgentConfig",
    "TeacherAgentOrchestrator",
    "TeacherAgentStore",
    "TeacherAgentTools",
    "TemporalSpan",
    "TurnDecision",
    "VectorSemanticRouter",
    "analyze_submission",
    "apply_course_proposal",
    "apply_publish_assignment",
    "build_announcement_proposal",
    "build_assignment_proposal",
    "build_auto_review_models",
    "build_course_pdf",
    "build_course_pptx",
    "build_document_pdf",
    "build_dsh_multimodal_input",
    "build_presentation_pptx",
    "build_publish_assignment_proposal",
    "build_quota_summary",
    "build_search_enrichment_proposal",
    "collect_ui_blocks_and_artifacts",
    "compute_next_cron_utc",
    "compute_once_run_utc",
    "decorate_available_models",
    "describe_cron_ru",
    "detect_command_intent",
    "effective_tokens_from_usage",
    "ensure_demo_hw_submissions",
    "ensure_platform_courses",
    "extract_course_hierarchy",
    "get_plan",
    "get_preview_page_path",
    "get_upload_runtime_config",
    "handle_mcp_jsonrpc",
    "inspect_sql_ast",
    "is_announcement_query",
    "is_model_unlocked",
    "is_previewable_office_file",
    "is_publish_assignment_query",
    "list_mcp_resource_templates",
    "list_mcp_resources",
    "list_mcp_tools",
    "list_paid_plans_public",
    "list_plan_limits_config",
    "load_dsh_worker_config",
    "load_teacher_agent_config",
    "normalize_plan_id",
    "normalize_work_tools",
    "parse_cron_expr",
    "parse_rubric_items",
    "read_mcp_resource",
    "render_document_preview",
    "required_plan_for_model",
    "resolve_temporal_expressions",
    "run_homework_autocheck",
    "run_system_rag_search",
    "seed_demo_stand",
    "select_mcp_tool_for_query",
    "select_tools_for_turn",
    "send_announcement_to_group_chat",
    "set_pdf_conflict",
    "set_prompt_injection",
    "set_schedule_outage",
]
