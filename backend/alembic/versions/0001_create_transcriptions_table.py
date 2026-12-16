"""Create transcriptions table

Revision ID: 0001_create_transcriptions
Revises:
Create Date: 2026-12-16 20:45:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0001_create_transcriptions"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    json_type = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")
    op.create_table(
        "transcriptions",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("full_text", sa.Text(), nullable=False),
        sa.Column("primary_language", sa.String(length=16), nullable=True),
        sa.Column("detected_languages", json_type, nullable=False),
        sa.Column("segments", json_type, nullable=False),
        sa.Column("duration_seconds", sa.Float(), nullable=False),
        sa.Column("word_count", sa.Integer(), nullable=False),
        sa.Column("stt_provider", sa.String(length=50), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_transcriptions")),
    )
    op.create_index(
        op.f("ix_transcriptions_created_at"),
        "transcriptions",
        ["created_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_transcriptions_primary_language"),
        "transcriptions",
        ["primary_language"],
        unique=False,
    )
    op.create_index(
        op.f("ix_transcriptions_status"),
        "transcriptions",
        ["status"],
        unique=False,
    )
    op.create_index(
        op.f("ix_transcriptions_title"),
        "transcriptions",
        ["title"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_transcriptions_title"), table_name="transcriptions")
    op.drop_index(op.f("ix_transcriptions_status"), table_name="transcriptions")
    op.drop_index(op.f("ix_transcriptions_primary_language"), table_name="transcriptions")
    op.drop_index(op.f("ix_transcriptions_created_at"), table_name="transcriptions")
    op.drop_table("transcriptions")
