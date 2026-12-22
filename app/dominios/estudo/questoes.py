"""O acervo: listar, cadastrar, corrigir e apagar questão."""
from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import BASE_DIR
from app.dominios.estudo import agendamento
from app.dominios.estudo.comum import (
    ImagemInexistente,
    QuestaoNaoEncontrada,
    RespostaInvalida,
    _com_relacoes,
    hoje,
)
from app.dominios.estudo.modelos.agenda import Agenda, Tentativa
from app.dominios.estudo.modelos.questao import (
    FORMATOS,
    IMAGENS_DIR,
    Questao,
    Topico,
)
from app.dominios.estudo.respostas import _como_colunas


async def listar(
    session: AsyncSession,
    *,
    topico_id: uuid.UUID | None = None,
    modulo_id: uuid.UUID | None = None,
    banca_id: uuid.UUID | None = None,
    busca: str | None = None,
    limite: int = 50,
    offset: int = 0,
) -> tuple[int, list[Questao]]:
    """O acervo — e aqui banca pausada **aparece**.

    É a única consulta que não filtra pela pausa, e de propósito: esta é a tela
    onde eu confiro gabarito e escrevo explicação. Sumir com a questão de quem
    foi procurá-la seria mentir sobre o que existe no banco. Quem quiser separar
    passa `banca_id`.
    """
    stmt = _com_relacoes(select(Questao)).join(
        Topico, Topico.id == Questao.topico_id
    )
    conta = select(func.count(Questao.id)).join(
        Topico, Topico.id == Questao.topico_id
    )
    if topico_id:
        stmt = stmt.where(Questao.topico_id == topico_id)
        conta = conta.where(Questao.topico_id == topico_id)
    if modulo_id:
        stmt = stmt.where(Topico.modulo_id == modulo_id)
        conta = conta.where(Topico.modulo_id == modulo_id)
    if banca_id:
        stmt = stmt.where(Questao.banca_id == banca_id)
        conta = conta.where(Questao.banca_id == banca_id)
    if busca:
        alvo = f"%{busca.strip()}%"
        stmt = stmt.where(Questao.enunciado.ilike(alvo))
        conta = conta.where(Questao.enunciado.ilike(alvo))

    total = await session.scalar(conta) or 0
    itens = (
        await session.scalars(
            stmt.order_by(Questao.created_at.desc()).limit(limite).offset(offset)
        )
    ).unique().all()
    return int(total), list(itens)


def _confere_imagem(nome: str | None) -> None:
    """A figura tem de existir em disco antes de a questão existir no banco.

    Falhar aqui é barato; falhar na tela é caro. A questão "que tipo de
    topologia é a da imagem?" sem a imagem não é uma questão difícil, é uma
    questão impossível — e ela apareceria no meio de uma sessão cronometrada,
    quando não há o que fazer a respeito.
    """
    if not nome:
        return
    caminho = BASE_DIR / IMAGENS_DIR / nome
    if not caminho.is_file():
        raise ImagemInexistente(
            f"A imagem '{nome}' não está em {IMAGENS_DIR}/. "
            "Ponha o arquivo lá antes de cadastrar a questão."
        )


async def criar_questao(session: AsyncSession, dados: dict) -> Questao:
    """Cadastra a questão e já a coloca vencendo hoje.

    Questão nova nasce na fila. O contrário — nascer agendada para daqui a uma
    semana — significaria cadastrar hoje e só ver na tela semana que vem, que é
    o jeito mais rápido de eu parar de cadastrar.
    """
    if dados["formato"] not in FORMATOS:
        raise RespostaInvalida(
            f"Formato '{dados['formato']}' desconhecido. Use um de {list(FORMATOS)}."
        )
    _confere_imagem(dados.get("imagem"))
    questao = Questao(**dados)
    session.add(questao)
    await session.flush()
    session.add(
        Agenda(questao_id=questao.id, **_como_colunas(agendamento.inicial(hoje())))
    )
    await session.commit()
    return await session.scalar(
        _com_relacoes(select(Questao)).where(Questao.id == questao.id)
    )


async def apagar_questao(session: AsyncSession, questao_id: uuid.UUID) -> int:
    """Apaga uma questão só, e devolve quantas tentativas foram junto.

    Sem `forcar`, ao contrário de módulo e tópico. Lá o alvo é um contêiner: o
    clique apaga um acervo cujo tamanho eu não estou vendo, e por isso a API
    recusa até eu confirmar com o número na mão. Aqui o alvo é a questão que
    está aberta na gaveta, com o histórico dela na tela logo abaixo — o número
    já está à vista antes do clique. A conta volta mesmo assim, para o aviso
    poder dizer o que sumiu.

    O que se perde é o histórico de tentativas: o `ON DELETE CASCADE` leva
    agenda e tentativas. Questão errada de importação é para **reimportar** —
    `scripts/importar_questoes.py` atualiza pela `origem` sem tocar no
    agendamento. Apagar é para a questão que não devia existir.
    """
    questao = await session.scalar(select(Questao).where(Questao.id == questao_id))
    if questao is None:
        raise QuestaoNaoEncontrada(f"Questão {questao_id} não existe.")
    n = int(
        await session.scalar(
            select(func.count(Tentativa.id)).where(
                Tentativa.questao_id == questao_id
            )
        )
        or 0
    )
    await session.delete(questao)
    await session.commit()
    return n


async def atualizar_questao(session: AsyncSession, questao_id: uuid.UUID, campos: dict) -> Questao:
    """Corrige a questão sem tocar no agendamento.

    É por aqui que a explicação entra depois: o acervo importado dos PDFs vem
    sem justificativa da banca, e eu escrevo a minha quando errar a questão e
    entender por quê.
    """
    _confere_imagem(campos.get("imagem"))
    questao = await session.scalar(select(Questao).where(Questao.id == questao_id))
    if questao is None:
        raise QuestaoNaoEncontrada(f"Questão {questao_id} não existe.")
    for k, v in campos.items():
        if v is not None:
            setattr(questao, k, v)
    await session.commit()
    return await session.scalar(
        _com_relacoes(select(Questao)).where(Questao.id == questao_id)
    )
