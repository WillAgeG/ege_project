"""Таблица белого списка телефонов администраторов admin_phone_whitelist / oltp.admin_phone_whitelist."""

from __future__ import annotations

from datetime import datetime, timezone
import os
import re

from alembic import op
import sqlalchemy as sa

revision = "20261201_0017"
down_revision = "20261128_0016"
branch_labels = None
depends_on = None


def _parse_env_admin_phones() -> list[str]:
    raw = os.environ.get("ADMIN_ALLOWED_PHONES", "")
    out: list[str] = []
    seen: set[str] = set()
    for part in re.split(r"[,;\r\n]+", raw):
        digits = re.sub(r"\D+", "", part)
        if len(digits) == 11 and digits.startswith("8"):
            digits = "7" + digits[1:]
        elif len(digits) == 10:
            digits = "7" + digits
        if 7 <= len(digits) <= 15 and digits not in seen:
            seen.add(digits)
            out.append(digits)
    return out


def upgrade() -> None:
    bind = op.get_bind()
    env_phones = _parse_env_admin_phones()
    if bind.dialect.name == "postgresql":
        op.execute(
            sa.text(
                """
                CREATE TABLE IF NOT EXISTS oltp.admin_phone_whitelist (
                    phone_digits TEXT PRIMARY KEY,
                    label TEXT NOT NULL DEFAULT '',
                    added_by TEXT NOT NULL DEFAULT 'system',
                    active BOOLEAN NOT NULL DEFAULT TRUE,
                    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                )
                """
            )
        )
        cnt = bind.execute(sa.text("SELECT COUNT(*) FROM oltp.admin_phone_whitelist")).scalar() or 0
        if int(cnt) == 0 and env_phones:
            for phone_digits in env_phones:
                bind.execute(
                    sa.text(
                        """
                        INSERT INTO oltp.admin_phone_whitelist (phone_digits, label, added_by, active)
                        VALUES (:phone, :label, 'env_seed', TRUE)
                        ON CONFLICT (phone_digits) DO NOTHING
                        """
                    ),
                    {"phone": phone_digits, "label": "Администратор (env)"},
                )
    else:
        op.execute(
            sa.text(
                """
                CREATE TABLE IF NOT EXISTS admin_phone_whitelist (
                    phone_digits TEXT PRIMARY KEY,
                    label TEXT NOT NULL DEFAULT '',
                    added_by TEXT NOT NULL DEFAULT 'system',
                    active INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
        )
        cnt = bind.execute(sa.text("SELECT COUNT(*) FROM admin_phone_whitelist")).scalar() or 0
        if int(cnt) == 0 and env_phones:
            now_iso = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
            for phone_digits in env_phones:
                bind.execute(
                    sa.text(
                        """
                        INSERT OR IGNORE INTO admin_phone_whitelist (
                            phone_digits, label, added_by, active, created_at, updated_at
                        ) VALUES (:phone, :label, 'env_seed', 1, :ts, :ts)
                        """
                    ),
                    {"phone": phone_digits, "label": "Администратор (env)", "ts": now_iso},
                )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute(sa.text("DROP TABLE IF EXISTS oltp.admin_phone_whitelist"))
    else:
        op.execute(sa.text("DROP TABLE IF EXISTS admin_phone_whitelist"))
