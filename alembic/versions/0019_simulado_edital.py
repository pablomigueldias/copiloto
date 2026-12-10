"""estudo — o simulado do edital do COREN-SP (C/E, nota líquida)

O simulado antigo era do Avança SP: 60 questões de cinco alternativas, fora do
alcance do acervo de agora, que é todo C/E da Quadrix. Este é o do COREN-SP
2026: cresce com o estudo (só entra matéria com tópico já praticado), cada
matéria com a quantidade de itens da prova, e nota líquida (certo +1, errado
−1, branco 0). A terceira tabela guarda os pedidos de questões inéditas para
o tópico cujo estoque acabou.

Revision ID: 0019_simulado_edital
Revises: 0018_reforco_geracao
Create Date: 2026-12-09
"""
from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0019_simulado_edital"
down_revision: str | None = "0018_reforco_geracao"
branch_labels = None
depends_on = None

UUID = postgresql.UUID(as_uuid=True)
PK = sa.text("gen_random_uuid()")


def upgrade() -> None:
    op.create_table(
        "estudo_simulado_edital",
        sa.Column("id", UUID, primary_key=True, server_default=PK),
        sa.Column("numero", sa.Integer(), nullable=False, unique=True),
        sa.Column("estado", sa.String(20), nullable=False),
        sa.Column("iniciado_em", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("finalizado_em", sa.DateTime(timezone=True)),
        sa.Column("composicao", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("certos", sa.Integer()),
        sa.Column("erros", sa.Integer()),
        sa.Column("brancos", sa.Integer()),
        sa.Column("liquido", sa.Integer()),
    )
    op.create_table(
        "estudo_simulado_edital_item",
        sa.Column("id", UUID, primary_key=True, server_default=PK),
        sa.Column("simulado_id", UUID, sa.ForeignKey("estudo_simulado_edital.id", ondelete="CASCADE"), nullable=False),
        sa.Column("questao_id", UUID, sa.ForeignKey("estudo_questao.id", ondelete="CASCADE"), nullable=False),
        sa.Column("topico_id", UUID, sa.ForeignKey("estudo_topico.id", ondelete="SET NULL")),
        sa.Column("ordem", sa.Integer(), nullable=False),
        sa.Column("materia", sa.String(10), nullable=False),
        sa.Column("topico", sa.String(160), nullable=False),
        sa.Column("revisao", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("resposta", sa.String(1)),
        sa.Column("respondida_em", sa.DateTime(timezone=True)),
        sa.Column("acertou", sa.Boolean()),
    )
    op.create_index("ux_estudo_simulado_edital_item_ordem", "estudo_simulado_edital_item", ["simulado_id", "ordem"], unique=True)
    op.create_index("ix_estudo_simulado_edital_item_questao", "estudo_simulado_edital_item", ["questao_id"])
    op.create_index("ix_estudo_simulado_edital_item_topico", "estudo_simulado_edital_item", ["topico_id"])

    op.create_table(
        "estudo_geracao_inedita",
        sa.Column("id", UUID, primary_key=True, server_default=PK),
        sa.Column("topico_id", UUID, sa.ForeignKey("estudo_topico.id", ondelete="CASCADE"), nullable=False),
        sa.Column("estado", sa.String(10), nullable=False),
        sa.Column("pedidas", sa.Integer(), nullable=False),
        sa.Column("antes", sa.Integer(), nullable=False),
        sa.Column("criadas", sa.Integer()),
        sa.Column("pid", sa.Integer()),
        sa.Column("erro", sa.String(2000)),
        sa.Column("criado_em", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("concluido_em", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_estudo_geracao_inedita_topico", "estudo_geracao_inedita", ["topico_id", "criado_em"])


def downgrade() -> None:
    op.drop_table("estudo_geracao_inedita")
    op.drop_table("estudo_simulado_edital_item")
    op.drop_table("estudo_simulado_edital")
