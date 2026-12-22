"""A questão — o conteúdo, separado do meu desempenho nela.

Duas tabelas onde parece caber uma. O motivo é operacional: a questão nasce de
um PDF de prova e vai ser **re-importada** — gabarito que a banca alterou,
enunciado que o OCR cortou, explicação que eu escrevo meses depois. Se o meu
agendamento morasse na mesma linha, todo re-import seria um risco de zerar o
histórico. Conteúdo aqui, agendamento em `estudo_agenda`, tentativa a tentativa
em `estudo_tentativa`.

`origem` não é enfeite: é o que me deixa desconfiar do gabarito. "COFFITO 2023,
item 29, gabarito definitivo" é conferível; "achei na internet" não é.

`Banca` é a terceira tabela e nasceu de um fato de calendário: eu estudo para
uma banca por vez. A `origem` já dizia quem aplicou a prova, mas em texto livre
— não dá para pedir ao banco "tire a Quadrix da fila enquanto eu faço o Avança
SP" a partir de uma string. A banca vira linha própria justamente para ter onde
guardar esse `ativa`, e ela fica na **questão**, não no módulo: o mesmo tópico
recebe questão de banca diferente desde o primeiro dia do acervo.
"""
from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:  # a relação resolve pelo registry do SQLAlchemy, por nome
    from app.dominios.estudo.modelos.agenda import Agenda

# Os formatos que a tela sabe montar. Os dois primeiros são os que as provas do
# meu concurso de fato usam — Quadrix aplica "julgue o item" e múltipla escolha
# de cinco alternativas. O resto existe porque a tela de Formatos os documenta e
# eu vou cadastrar questão própria: cada um muda o que é obrigatório abaixo.
FORMATOS = (
    "multipla_escolha",  # A a E, uma correta
    "certo_errado",      # julgue o item: gabarito 'C' ou 'E'
    "afirmacoes",        # I, II, III + pergunta final + A a E
    "negativa",          # o NÃO em maiúsculas, quatro certas e uma fora
    "texto_base",        # trecho de apoio + pergunta sobre ele
    "codigo",            # SQL/Python + pergunta sobre o que devolve
    "calculo",           # números no enunciado, número na resposta
    "flashcard",         # frente/verso, sem alternativa
)

# Ordem fixa, sempre. Quem revisa reconhece a posição antes do conteúdo, e para
# memória isso é ganho, não vício: o que varia entre revisões é a questão.
LETRAS = ("A", "B", "C", "D", "E")

# Onde o módulo aparece na sidebar. São dois porque são dois os motivos de eu
# estudar: a prova que tem data e o assunto que tem carreira.
TRILHAS = ("concurso", "especializacao")


# Onde as imagens de prova ficam, relativo a `data/estudo/imagens/`. O acervo
# guarda o **nome do arquivo**, nunca uma URL: link de PDF de prefeitura morre
# em um ano, e questão que depende da internet para ser lida é questão que some
# na véspera. O arquivo entra no repositório junto com o JSON que o cita.
IMAGENS_DIR = "data/estudo/imagens"


class Banca(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Quem aplica a prova — e se eu estou estudando para ela agora.

    `ativa=False` é a razão de esta tabela existir. Quando eu troco o foco de
    concurso, a banca velha não some: as questões dela ficam no acervo, com o
    histórico inteiro, e apenas param de aparecer na fila do dia. Apagar seria
    perder meses de repetição espaçada por uma decisão que pode voltar atrás no
    mês seguinte; deixar tudo junto seria revisar uma prova que eu não vou
    fazer. Pausar é a terceira opção, e é a certa.
    """

    __tablename__ = "estudo_banca"

    nome: Mapped[str] = mapped_column(String(120), nullable=False, unique=True)
    # Entra na fila do dia? Quadrix fica `False` enquanto o foco é o Avança SP.
    ativa: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    ordem: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    def __repr__(self) -> str:
        return f"<Banca {self.nome}{'' if self.ativa else ' (pausada)'}>"


class Modulo(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Uma matéria. 'Matemática e raciocínio lógico', 'Banco de dados'."""

    __tablename__ = "estudo_modulo"

    nome: Mapped[str] = mapped_column(String(120), nullable=False, unique=True)
    # Uma de `TRILHAS` — a sidebar agrupa por isso.
    trilha: Mapped[str] = mapped_column(String(40), nullable=False, default="concurso")
    # Para ordenar a tela sem depender de ordem alfabética, que muda de sentido
    # quando entra matéria nova.
    ordem: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    topicos: Mapped[list[Topico]] = relationship(
        back_populates="modulo", cascade="all, delete-orphan", lazy="selectin"
    )

    def __repr__(self) -> str:
        return f"<Modulo {self.nome}>"


class Topico(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    """Um assunto dentro da matéria. 'Lógica proposicional', 'Normalização'.

    É o par módulo+tópico que a revisão mostra no topo, e é por ele que o
    agendamento devolve a questão — nunca por questão solta.

    `ativo=False` é a pausa da banca em escala menor: o tópico que o edital do
    concurso não cobra sai da fila sem sair do acervo. A banca não serve para
    isso porque o mesmo concurso traz tópico cobrado e tópico fora do edital.
    """

    __tablename__ = "estudo_topico"

    modulo_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("estudo_modulo.id", ondelete="CASCADE"),
        nullable=False,
    )
    nome: Mapped[str] = mapped_column(String(160), nullable=False)
    ordem: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    ativo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    modulo: Mapped[Modulo] = relationship(back_populates="topicos")

    __table_args__ = (
        Index("ux_estudo_topico_modulo_nome", "modulo_id", "nome", unique=True),
    )

    def __repr__(self) -> str:
        return f"<Topico {self.nome}>"


class Questao(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "estudo_questao"

    topico_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("estudo_topico.id", ondelete="CASCADE"),
        nullable=False,
    )
    # Nula quando a questão é minha (inédita) ou quando a procedência não deu
    # para identificar. `SET NULL` e não `CASCADE`: apagar a banca não pode
    # apagar o acervo dela — some o rótulo, ficam as questões.
    banca_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("estudo_banca.id", ondelete="SET NULL"),
        nullable=True,
    )
    formato: Mapped[str] = mapped_column(String(30), nullable=False)

    # O comando que vale para um bloco inteiro de itens: "Acerca da proposição
    # X, julgue os itens a seguir". Fica separado do enunciado porque numa prova
    # Quadrix ele é compartilhado por três itens — e na revisão cada item
    # precisa funcionar sozinho, então ele é repetido em cada questão.
    comando: Mapped[str | None] = mapped_column(Text)
    enunciado: Mapped[str] = mapped_column(Text, nullable=False)

    # Trecho de apoio (formato texto_base) e código (formato codigo). Nulos nos
    # outros, e é isso que a tela usa para decidir o que desenhar.
    texto_base: Mapped[str | None] = mapped_column(Text)
    texto_base_fonte: Mapped[str | None] = mapped_column(Text)
    codigo: Mapped[str | None] = mapped_column(Text)
    linguagem: Mapped[str | None] = mapped_column(String(30))

    # [{"letra": "A", "texto": "..."}]. Vazio em certo_errado e flashcard.
    alternativas: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    # ["I ...", "II ...", "III ..."] no formato afirmacoes.
    afirmacoes: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)

    # 'A'..'E' na múltipla escolha; 'C' ou 'E' no julgue o item. É o único campo
    # que decide certo ou errado — por isso ele é `nullable=False` e conferido
    # contra o gabarito oficial na importação.
    gabarito: Mapped[str] = mapped_column(String(1), nullable=False)

    # Nula de propósito no acervo importado: os PDFs trazem gabarito, não
    # justificativa. Escrever explicação que a banca não escreveu e apresentá-la
    # como dela seria inventar fonte. Eu preencho depois, pela tela.
    explicacao: Mapped[str | None] = mapped_column(Text)

    # "Quadrix · COFFITO 2023 · Analista de TI · item 29" — o suficiente para
    # eu reabrir o PDF e conferir quando o gabarito me parecer errado.
    origem: Mapped[str | None] = mapped_column(Text)
    # Nota do vault de onde a questão saiu, quando não veio de prova.
    fonte: Mapped[str | None] = mapped_column(Text)

    # A figura da questão — topologia de rede, diagrama UML, árvore binária. É
    # o nome do arquivo dentro de `IMAGENS_DIR` ("avanca-sp/topologia.png"), e
    # `imagem_alt` descreve o que ela mostra: serve de leitor de tela e é o que
    # sobra quando o arquivo se perde, que é o pior caso possível numa questão
    # cuja pergunta é "que tipo de topologia é a da imagem?".
    imagem: Mapped[str | None] = mapped_column(String(255))
    imagem_alt: Mapped[str | None] = mapped_column(Text)

    # 1 a 3. Só ordena a fila do dia; o agendamento não usa.
    dificuldade: Mapped[int] = mapped_column(Integer, nullable=False, default=2)

    # O assunto fino — "Trigger", "Crase" — do catálogo de
    # `app/dominios/estudo/assuntos.py`. É ele que põe a questão no simulado e que dá
    # nome ao erro no diagnóstico. Nulo = fora do simulado (julgue o item, ou
    # questão que ainda não foi etiquetada).
    assunto: Mapped[str | None] = mapped_column(String(160))

    topico: Mapped[Topico] = relationship(lazy="joined")
    banca: Mapped[Banca | None] = relationship(lazy="joined")
    agenda: Mapped[Agenda | None] = relationship(
        back_populates="questao",
        cascade="all, delete-orphan",
        uselist=False,
        lazy="selectin",
    )

    __table_args__ = (
        CheckConstraint("dificuldade between 1 and 3", name="ck_estudo_questao_dificuldade"),
        Index("ix_estudo_questao_topico", "topico_id"),
        Index("ix_estudo_questao_formato", "formato"),
        Index("ix_estudo_questao_banca", "banca_id"),
        Index("ix_estudo_questao_assunto", "assunto"),
    )

    def __repr__(self) -> str:
        return f"<Questao {self.formato} {str(self.id)[:8]}>"
