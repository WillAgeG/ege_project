"""FastAPI роутер ИИ-помощника преподавателя вуза (/api/teacher-agent/*)."""

from __future__ import annotations

from fastapi import APIRouter

from ..config import Settings
from .ta_admin_stand import register_admin_stand_routes
from .ta_automations import register_automation_routes
from .ta_courses import register_course_routes
from .ta_files_hw import register_file_and_homework_routes
from .ta_memory import register_memory_routes
from .ta_sessions import register_session_routes


def create_teacher_agent_router(settings: Settings) -> APIRouter:
    """Собирает роутер ИИ преподавателя из доменных подмодулей."""
    router = APIRouter(prefix="/api/teacher-agent", tags=["teacher-agent"])
    register_session_routes(router, settings)
    register_course_routes(router, settings)
    register_file_and_homework_routes(router, settings)
    register_memory_routes(router, settings)
    register_admin_stand_routes(router, settings)
    register_automation_routes(router, settings)
    return router
