"""candidatura — a faixa salarial pesquisada para cada vaga

Revision ID: 0021_vaga_salario
Revises: 0020_candidatura_mensagem
Create Date: 2026-12-20
"""
from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0021_vaga_salario"
down_revision: str | None = "0020_candidatura_mensagem"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("pessoal_vagas", sa.Column("salario_json", postgresql.JSONB()))


def downgrade() -> None:
    op.drop_column("pessoal_vagas", "salario_json")
