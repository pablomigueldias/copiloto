"""O simulado do edital do COREN-SP 2026 — itens C/E, nota líquida da Quadrix.

Três tabelas:

1. `estudo_simulado_edital` — uma prova. Ela cresce com o estudo: entra só a
   matéria em que já fiz questão, e cada matéria entra com a quantidade de
   itens que tem na prova de verdade. Quando todas as matérias tiverem tópico
   estudado, o simulado é a prova completa (120 itens).
2. `estudo_simulado_edital_item` — cada item, com o tópico copiado no momento
   da montagem (o desempenho de uma semana antiga não muda porque eu mudei a
   questão de tópico depois).
3. `estudo_geracao_inedita` — o pedido de questões inéditas para um tópico cujo
   estoque acabou: quem pediu, se está rodando, se deu certo.

Nada aqui escreve em `estudo_tentativa` nem mexe em `estudo_agenda`: o simulado
mede, não agenda revisão.
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db.base import Base, UUIDPrimaryKeyMixin

ESTADOS = ("em_andamento", "finalizado")
RESPOSTAS = ("C", "E")


class SimuladoEdital(Base, UUIDPrimaryKeyMixin):
    __tablename__ = "estudo_simulado_edital"

    numero: Mapped[int] = mapped_column(Integer, nullable=False, unique=True)
    estado: Mapped[str] = mapped_column(String(20), nullable=False, default="em_andamento")
    iniciado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    finalizado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # O quadro do dia: [{materia, itens, topicos: [{nome, itens}]}]. Guardado
    # porque o quadro muda quando eu estudo tópico novo.
    composicao: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    # Preenchidos ao entregar. Líquido = certos − erros (edital, 11.4.3).
    certos: Mapped[int | None] = mapped_column(Integer)
    erros: Mapped[int | None] = mapped_column(Integer)
    brancos: Mapped[int | None] = mapped_column(Integer)
    liquido: Mapped[int | None] = mapped_column(Integer)

    itens: Mapped[list[SimuladoEditalItem]] = relationship(
        back_populates="simulado",
        cascade="all, delete-orphan",
        order_by="SimuladoEditalItem.ordem",
        lazy="selectin",
    )

    def __repr__(self) -> str:
        return f"<SimuladoEdital nº {self.numero} {self.estado}>"


class SimuladoEditalItem(Base, UUIDPrimaryKeyMixin):
    __tablename__ = "estudo_simulado_edital_item"

    simulado_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("estudo_simulado_edital.id", ondelete="CASCADE"),
        nullable=False,
    )
    questao_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("estudo_questao.id", ondelete="CASCADE"),
        nullable=False,
    )
    topico_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("estudo_topico.id", ondelete="SET NULL"),
    )
    ordem: Mapped[int] = mapped_column(Integer, nullable=False)
    materia: Mapped[str] = mapped_column(String(10), nullable=False)
    topico: Mapped[str] = mapped_column(String(160), nullable=False)
    # Voltou porque eu errei (ou deixei em branco) esta questão no último
    # simulado em que ela caiu. Só para a correção dizer isso.
    revisao: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # C, E ou nulo (em branco — vale 0, e é uma decisão de prova, não um erro).
    resposta: Mapped[str | None] = mapped_column(String(1))
    respondida_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Nulo até entregar; continua nulo no item em branco.
    acertou: Mapped[bool | None] = mapped_column(Boolean)

    simulado: Mapped[SimuladoEdital] = relationship(back_populates="itens")

    __table_args__ = (
        Index("ux_estudo_simulado_edital_item_ordem", "simulado_id", "ordem", unique=True),
        Index("ix_estudo_simulado_edital_item_questao", "questao_id"),
        Index("ix_estudo_simulado_edital_item_topico", "topico_id"),
    )


class GeracaoInedita(Base, UUIDPrimaryKeyMixin):
    __tablename__ = "estudo_geracao_inedita"

    topico_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("estudo_topico.id", ondelete="CASCADE"),
        nullable=False,
    )
    # gerando | ok | erro
    estado: Mapped[str] = mapped_column(String(10), nullable=False, default="gerando")
    pedidas: Mapped[int] = mapped_column(Integer, nullable=False)
    # Questões do tópico antes da geração: quem decide se deu certo é a contagem
    # depois, não a resposta do modelo.
    antes: Mapped[int] = mapped_column(Integer, nullable=False)
    criadas: Mapped[int | None] = mapped_column(Integer)
    pid: Mapped[int | None] = mapped_column(Integer)
    erro: Mapped[str | None] = mapped_column(String(2000))
    criado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    concluido_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (Index("ix_estudo_geracao_inedita_topico", "topico_id", "criado_em"),)
