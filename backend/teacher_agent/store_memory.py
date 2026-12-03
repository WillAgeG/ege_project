"""Настройки долговременной памяти пользователя (`mem0ai`) и персональных инструкций — PostgreSQL-миксин."""

from __future__ import annotations

from typing import Any

from .store_common import _utc_iso


class _StoreMemoryMixin:
    def get_user_memory_settings(self, owner_id: str) -> dict[str, Any]:
        clean_owner = str(owner_id or "").strip() or "demo-teacher"
        with self.connection() as conn:
            row = conn.execute(
                """
                SELECT memory_enabled, custom_instructions, updated_at
                FROM ta_user_memory_settings
                WHERE owner_id = %s
                """,
                (clean_owner,),
            ).fetchone()
        if not row:
            return {
                "enabled": True,
                "customInstructions": "",
                "updatedAt": "",
            }
        return {
            "enabled": bool(row["memory_enabled"]),
            "customInstructions": str(row["custom_instructions"] or ""),
            "updatedAt": str(row["updated_at"] or ""),
        }

    def update_user_memory_settings(
        self,
        owner_id: str,
        *,
        enabled: bool | None = None,
        custom_instructions: str | None = None,
    ) -> dict[str, Any]:
        clean_owner = str(owner_id or "").strip() or "demo-teacher"
        current = self.get_user_memory_settings(clean_owner)
        next_enabled = bool(current["enabled"]) if enabled is None else bool(enabled)
        next_instr = (
            str(current["customInstructions"] or "")
            if custom_instructions is None
            else str(custom_instructions or "").strip()[:3000]
        )
        now = _utc_iso()
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO ta_user_memory_settings (owner_id, memory_enabled, custom_instructions, updated_at)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (owner_id) DO UPDATE SET
                    memory_enabled = EXCLUDED.memory_enabled,
                    custom_instructions = EXCLUDED.custom_instructions,
                    updated_at = EXCLUDED.updated_at
                """,
                (clean_owner, 1 if next_enabled else 0, next_instr, now),
            )
        return {
            "enabled": next_enabled,
            "customInstructions": next_instr,
            "updatedAt": now,
        }

    def count_user_memories(self, owner_id: str, *, collection_name: str = "ta_memories") -> int:
        clean_owner = str(owner_id or "").strip()
        if not clean_owner:
            return 0
        with self.connection() as conn:
            row = conn.execute(
                """
                SELECT COUNT(*) AS cnt
                FROM ta_mem0_vectors
                WHERE collection_name = %s AND user_id = %s
                """,
                (collection_name, clean_owner),
            ).fetchone()
        return int(row["cnt"] or 0) if row else 0

    def get_user_memory_summary(self, owner_id: str) -> dict[str, Any]:
        st = self.get_user_memory_settings(owner_id)
        cnt = self.count_user_memories(owner_id)
        return {
            "enabled": bool(st["enabled"]),
            "count": cnt,
            "hasInstructions": bool(str(st.get("customInstructions") or "").strip()),
        }
