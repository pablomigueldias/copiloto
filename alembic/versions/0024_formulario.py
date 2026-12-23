"""candidatura — memória dos formulários de vaga e plataformas de emprego

Revision ID: 0024_formulario
Revises: 0023_sem_conhecimento
Create Date: 2026-12-22
"""
from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision: str = "0024_formulario"
down_revision: str | None = "0023_sem_conhecimento"
branch_labels = None
depends_on = None


def _base() -> list[sa.Column]:
    agora = sa.text("now()")
    return [
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=agora, nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=agora, nullable=False),
    ]


def upgrade() -> None:
    op.create_table(
        "formulario_campo",
        *_base(),
        sa.Column("plataforma", sa.String(200), nullable=False),
        sa.Column("rotulo", sa.String(300), nullable=False),
        sa.Column("chave", sa.String(40), nullable=False),
        sa.UniqueConstraint("plataforma", "rotulo", name="uq_formulario_campo"),
    )
    op.create_table(
        "formulario_resposta",
        *_base(),
        sa.Column("pergunta", sa.String(300), nullable=False, unique=True),
        sa.Column("resposta", sa.Text(), nullable=False),
    )
    op.create_table(
        "plataforma_emprego",
        *_base(),
        sa.Column("nome", sa.String(200), nullable=False),
        sa.Column("link", sa.String(800), nullable=False, unique=True),
        sa.Column("atualizada_em", sa.DateTime(timezone=True)),
    )


def downgrade() -> None:
    op.drop_table("plataforma_emprego")
    op.drop_table("formulario_resposta")
    op.drop_table("formulario_campo")
