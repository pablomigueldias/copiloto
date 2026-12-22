"""O que as partes do estudo dividem: erros, o "hoje" e o que está em estudo."""
from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo

from sqlalchemy import Select, and_, or_, select
from sqlalchemy.orm import selectinload

from app.core.config import settings
from app.dominios.estudo.modelos.questao import (
    Banca,
    Questao,
    Topico,
)


class EstudoErro(Exception):
    """Problema de uso que o chamador precisa tratar."""


class QuestaoNaoEncontrada(EstudoErro):
    pass


class RespostaInvalida(EstudoErro):
    pass


class NomeEmUso(EstudoErro):
    """Já existe módulo com esse nome, ou tópico com esse nome no módulo."""


class NaoVazio(EstudoErro):
    """Apagar levaria questões junto. Quem decide isso sou eu, explicitamente."""


class ImagemInexistente(EstudoErro):
    """A questão aponta para um arquivo que não está em `data/estudo/imagens`."""


def hoje() -> date:
    """Que dia é hoje **para quem estuda** — no fuso dele, não em UTC.

    Instante é `timestamptz` e vai em UTC; isso está certo. Mas "quais questões
    voltam hoje" não é um instante, é uma data civil. Com `now(UTC).date()` a
    fila do dia virava às 21h de Brasília: às 20h59 a tela dizia "16 voltam
    hoje" e às 21h01 dizia "amanhã", sem eu ter feito nada. O projeto já
    carrega `TIMEZONE` no `.env` justamente para isto.
    """
    return datetime.now(ZoneInfo(settings.timezone)).date()


def _com_relacoes(stmt: Select) -> Select:
    return stmt.options(
        selectinload(Questao.topico).selectinload(Topico.modulo),
        selectinload(Questao.agenda),
    )


# ── Banca e tópico pausados ──────────────────────────────────────────────
#
# Uma banca pausada não sai do acervo: ela sai do **estudo**. O tópico pausado
# segue a mesma regra, um nível abaixo — é o assunto que o edital não cobra
# dentro de um concurso que eu estou fazendo. A fila do dia, o
# resumo e os contadores dos módulos deixam de contá-la; o acervo (`listar`) a
# mostra inteira, porque é lá que eu confiro gabarito e escrevo explicação, e
# esconder questão de quem foi procurá-la seria mentir sobre o que existe.
#
# Os dois predicados abaixo são subconsulta e não `join`, de propósito: eles
# entram em consultas que já têm três junções e num agregado por tópico, e um
# `outerjoin` a mais em cada uma mudaria a cardinalidade dos `count()`.


def _em_estudo():
    """A questão entra na fila de hoje: nem a banca nem o tópico dela pausados.

    `banca_id IS NULL` entra: é a questão inédita, que eu escrevi, e ela não
    pertence a concurso nenhum. O `or_` explícito existe porque `NULL NOT IN
    (...)` é `NULL` em SQL — sem ele, toda questão sem banca sumiria da fila.
    `topico_id` é obrigatório, então o tópico dispensa esse cuidado.
    """
    return and_(
        or_(
            Questao.banca_id.is_(None),
            Questao.banca_id.notin_(select(Banca.id).where(Banca.ativa.is_(False))),
        ),
        Questao.topico_id.notin_(select(Topico.id).where(Topico.ativo.is_(False))),
    )


def _pausada():
    """O contrário — o que está parado, para a tela poder dizer quanto é."""
    return or_(
        Questao.banca_id.in_(select(Banca.id).where(Banca.ativa.is_(False))),
        Questao.topico_id.in_(select(Topico.id).where(Topico.ativo.is_(False))),
    )
