"""Bancas, módulos e tópicos: criar, renomear, pausar e apagar."""
from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logger import get_logger
from app.dominios.estudo.comum import (
    NaoVazio,
    NomeEmUso,
    QuestaoNaoEncontrada,
    RespostaInvalida,
    hoje,
)
from app.dominios.estudo.modelos.agenda import Agenda
from app.dominios.estudo.modelos.questao import (
    TRILHAS,
    Banca,
    Modulo,
    Questao,
    Topico,
)

logger = get_logger()


# ── Bancas ───────────────────────────────────────────────────────────────
#
# Nascem pelo `scripts/importar_questoes.py`, que cria a banca do arquivo que
# está entrando. O que a tela faz é o que o import não sabe fazer: decidir qual
# delas eu estou estudando agora.


async def bancas(session: AsyncSession) -> list[dict]:
    """Quem aplica prova no acervo, com quanto cada uma pesa.

    Ordenadas com a ativa na frente: a tela de Módulos usa isto como filtro, e
    a banca do concurso que eu estou fazendo tem de ser a primeira coisa ali.
    """
    h = hoje()
    linhas = (
        await session.execute(
            select(
                Banca.id,
                Banca.nome,
                Banca.ativa,
                Banca.ordem,
                func.count(Questao.id),
                func.count(Questao.id).filter(Agenda.proxima_em <= h),
                func.count(Questao.id).filter(Agenda.estado == "dominada"),
                func.count(Questao.id).filter(Agenda.total_erros > 0),
            )
            .select_from(Banca)
            .outerjoin(Questao, Questao.banca_id == Banca.id)
            .outerjoin(Agenda, Agenda.questao_id == Questao.id)
            .group_by(Banca.id, Banca.nome, Banca.ativa, Banca.ordem)
            .order_by(Banca.ativa.desc(), Banca.ordem, Banca.nome)
        )
    ).all()

    # As questões sem banca não somem da tela: são as inéditas, e elas nunca
    # são pausadas. Aparecem como uma linha própria, sem id — a tela usa a
    # ausência do id para não oferecer os botões de pausar e renomear.
    sem_banca = (
        await session.execute(
            select(
                func.count(Questao.id),
                func.count(Questao.id).filter(Agenda.proxima_em <= h),
                func.count(Questao.id).filter(Agenda.estado == "dominada"),
                func.count(Questao.id).filter(Agenda.total_erros > 0),
            )
            .select_from(Questao)
            .outerjoin(Agenda, Agenda.questao_id == Questao.id)
            .where(Questao.banca_id.is_(None))
        )
    ).one()

    saida = [
        {
            "id": str(bid),
            "nome": nome,
            "ativa": ativa,
            "ordem": ordem,
            "questoes": n,
            "hoje": venc,
            "dominadas": dom,
            "com_erro": erradas,
        }
        for bid, nome, ativa, ordem, n, venc, dom, erradas in linhas
    ]
    if sem_banca[0]:
        saida.append(
            {
                "id": None,
                "nome": "Sem banca (inéditas)",
                "ativa": True,
                "ordem": 999,
                "questoes": sem_banca[0],
                "hoje": sem_banca[1],
                "dominadas": sem_banca[2],
                "com_erro": sem_banca[3],
            }
        )
    return saida


async def criar_banca(session: AsyncSession, *, nome: str, ativa: bool = True, ordem: int = 0) -> Banca:
    nome = (nome or "").strip()
    if not nome:
        raise RespostaInvalida("A banca precisa de um nome.")
    if await session.scalar(
        select(Banca).where(func.lower(Banca.nome) == nome.lower())
    ):
        raise NomeEmUso(f"Já existe uma banca chamada '{nome}'.")
    banca = Banca(nome=nome, ativa=ativa, ordem=ordem)
    session.add(banca)
    try:
        await session.commit()
    except IntegrityError as e:
        raise NomeEmUso(f"Já existe uma banca chamada '{nome}'.") from e
    return banca


async def atualizar_banca(session: AsyncSession, banca_id: uuid.UUID, campos: dict) -> Banca:
    """Renomeia, reordena e — o que importa — pausa e retoma.

    `ativa` é o único campo aqui que muda o que eu vou ver amanhã de manhã, e é
    reversível: pausar não encosta em questão, agenda nem tentativa.
    """
    banca = await session.scalar(select(Banca).where(Banca.id == banca_id))
    if banca is None:
        raise QuestaoNaoEncontrada(f"Banca {banca_id} não existe.")
    for k, v in campos.items():
        if v is not None:
            setattr(banca, k, v.strip() if isinstance(v, str) else v)
    try:
        await session.commit()
    except IntegrityError as e:
        raise NomeEmUso("Já existe uma banca com esse nome.") from e
    logger.info(
        f"Estudo: banca '{banca.nome}' agora está "
        f"{'ativa' if banca.ativa else 'pausada'}"
    )
    return banca


async def focar_banca(session: AsyncSession, banca_id: uuid.UUID) -> dict:
    """Deixa só uma banca em estudo — pausa todas as outras de uma vez.

    Pausar uma a uma é a operação certa quando eu descarto uma prova; trocar de
    concurso é outra coisa, e são dez cliques para dizer uma frase só ("agora é
    esta"). O efeito é exatamente o de pausar cada uma à mão: nada é apagado, e
    `ativar_todas` desfaz no mesmo clique.

    Volta o que mudou, porque uma ação em massa precisa dizer o tamanho do que
    fez — "9 bancas pausadas, 32 questões fora da fila" é a diferença entre
    conferir e desconfiar.
    """
    alvo = await session.scalar(select(Banca).where(Banca.id == banca_id))
    if alvo is None:
        raise QuestaoNaoEncontrada(f"Banca {banca_id} não existe.")

    outras = list(
        (await session.scalars(select(Banca).where(Banca.id != banca_id))).all()
    )
    pausadas = [b for b in outras if b.ativa]
    for b in outras:
        b.ativa = False
    alvo.ativa = True

    questoes = int(
        await session.scalar(
            select(func.count(Questao.id)).where(
                Questao.banca_id.in_([b.id for b in pausadas])
            )
        )
        or 0
    ) if pausadas else 0

    await session.commit()
    logger.info(
        f"Estudo: foco em '{alvo.nome}' — {len(pausadas)} banca(s) pausada(s)"
    )
    return {
        "banca": alvo.nome,
        "bancas_pausadas": len(pausadas),
        "questoes_pausadas": questoes,
    }


async def ativar_todas(session: AsyncSession) -> int:
    """Devolve todas as bancas ao estudo. O desfazer de `focar_banca`."""
    pausadas = list(
        (await session.scalars(select(Banca).where(Banca.ativa.is_(False)))).all()
    )
    for b in pausadas:
        b.ativa = True
    await session.commit()
    logger.info(f"Estudo: {len(pausadas)} banca(s) de volta ao estudo")
    return len(pausadas)


async def apagar_banca(session: AsyncSession, banca_id: uuid.UUID, *, forcar: bool = False) -> int:
    """Apaga o rótulo, nunca o acervo.

    O `SET NULL` da FK deixa as questões onde estão, sem banca. Ainda assim a
    remoção recusa por padrão quando há questões: perder a procedência de 96
    itens é perder a única coisa que me deixa reabrir o PDF e desconfiar do
    gabarito. Para tirar a banca da tela sem perder nada, o caminho é pausar.
    """
    banca = await session.scalar(select(Banca).where(Banca.id == banca_id))
    if banca is None:
        raise QuestaoNaoEncontrada(f"Banca {banca_id} não existe.")
    n = int(
        await session.scalar(
            select(func.count(Questao.id)).where(Questao.banca_id == banca_id)
        )
        or 0
    )
    if n and not forcar:
        raise NaoVazio(
            f"'{banca.nome}' tem {n} questão(ões). Apagar não as apaga, mas "
            "elas perdem a procedência — para tirá-la do estudo, pause."
        )
    await session.delete(banca)
    await session.commit()
    return n


# ── Módulos e tópicos ────────────────────────────────────────────────────
#
# Até aqui os dois só nasciam pelo `scripts/importar_questoes.py`, o que fazia
# sentido enquanto o acervo vinha inteiro de PDF — e deixou de fazer no minuto
# em que cadastrar questão pela tela virou possível: dá para pôr a questão num
# tópico que existe, e não dá para criar o tópico. A tela pedia um passo que
# ela não oferecia.

async def criar_modulo(session: AsyncSession, *, nome: str, trilha: str = "concurso", ordem: int = 0) -> Modulo:
    nome = (nome or "").strip()
    if not nome:
        raise RespostaInvalida("O módulo precisa de um nome.")
    if trilha not in TRILHAS:
        raise RespostaInvalida(f"Trilha '{trilha}' desconhecida. Use uma de {list(TRILHAS)}.")

    # Checagem antes do insert para dar erro legível; a `UNIQUE` no banco é
    # que garante de verdade, contra duas abas salvando ao mesmo tempo.
    if await session.scalar(select(Modulo).where(func.lower(Modulo.nome) == nome.lower())):
        raise NomeEmUso(f"Já existe um módulo chamado '{nome}'.")
    modulo = Modulo(nome=nome, trilha=trilha, ordem=ordem)
    session.add(modulo)
    try:
        await session.commit()
    except IntegrityError as e:
        raise NomeEmUso(f"Já existe um módulo chamado '{nome}'.") from e
    return modulo


async def criar_topico(session: AsyncSession, *, modulo_id: uuid.UUID, nome: str, ordem: int = 0) -> Topico:
    nome = (nome or "").strip()
    if not nome:
        raise RespostaInvalida("O tópico precisa de um nome.")

    if await session.scalar(select(Modulo).where(Modulo.id == modulo_id)) is None:
        raise QuestaoNaoEncontrada(f"Módulo {modulo_id} não existe.")
    existente = await session.scalar(
        select(Topico).where(
            Topico.modulo_id == modulo_id, func.lower(Topico.nome) == nome.lower()
        )
    )
    if existente is not None:
        raise NomeEmUso(f"'{nome}' já é um tópico desse módulo.")
    topico = Topico(modulo_id=modulo_id, nome=nome, ordem=ordem)
    session.add(topico)
    try:
        await session.commit()
    except IntegrityError as e:
        raise NomeEmUso(f"'{nome}' já é um tópico desse módulo.") from e
    return topico


async def atualizar_modulo(session: AsyncSession, modulo_id: uuid.UUID, campos: dict) -> Modulo:
    modulo = await session.scalar(select(Modulo).where(Modulo.id == modulo_id))
    if modulo is None:
        raise QuestaoNaoEncontrada(f"Módulo {modulo_id} não existe.")
    if (t := campos.get("trilha")) and t not in TRILHAS:
        raise RespostaInvalida(f"Trilha '{t}' desconhecida. Use uma de {list(TRILHAS)}.")
    for k, v in campos.items():
        if v is not None:
            setattr(modulo, k, v.strip() if isinstance(v, str) else v)
    try:
        await session.commit()
    except IntegrityError as e:
        raise NomeEmUso("Já existe um módulo com esse nome.") from e
    return modulo


async def atualizar_topico(session: AsyncSession, topico_id: uuid.UUID, campos: dict) -> Topico:
    topico = await session.scalar(select(Topico).where(Topico.id == topico_id))
    if topico is None:
        raise QuestaoNaoEncontrada(f"Tópico {topico_id} não existe.")
    for k, v in campos.items():
        if v is not None:
            setattr(topico, k, v.strip() if isinstance(v, str) else v)
    try:
        await session.commit()
    except IntegrityError as e:
        raise NomeEmUso("Esse nome já é um tópico do módulo.") from e
    return topico


async def _contar_questoes(session, *, modulo_id=None, topico_id=None) -> int:
    stmt = select(func.count(Questao.id)).join(Topico, Topico.id == Questao.topico_id)
    if modulo_id:
        stmt = stmt.where(Topico.modulo_id == modulo_id)
    if topico_id:
        stmt = stmt.where(Questao.topico_id == topico_id)
    return int(await session.scalar(stmt) or 0)


async def apagar_modulo(session: AsyncSession, modulo_id: uuid.UUID, *, forcar: bool = False) -> int:
    """Apaga o módulo. Recusa se houver questões, salvo `forcar`.

    O `ON DELETE CASCADE` leva tópicos, questões, agendas e **todo o histórico
    de tentativas** junto. Deixar isso acontecer por um clique distraído seria
    perder meses de repetição espaçada — que é a única coisa aqui que não se
    refaz. Por isso o padrão é recusar dizendo quantas questões seriam perdidas.
    """
    modulo = await session.scalar(select(Modulo).where(Modulo.id == modulo_id))
    if modulo is None:
        raise QuestaoNaoEncontrada(f"Módulo {modulo_id} não existe.")
    n = await _contar_questoes(session, modulo_id=modulo_id)
    if n and not forcar:
        raise NaoVazio(
            f"'{modulo.nome}' tem {n} questão(ões), e apagá-lo leva junto o "
            "histórico de respostas delas."
        )
    await session.delete(modulo)
    await session.commit()
    return n


async def apagar_topico(session: AsyncSession, topico_id: uuid.UUID, *, forcar: bool = False) -> int:
    topico = await session.scalar(select(Topico).where(Topico.id == topico_id))
    if topico is None:
        raise QuestaoNaoEncontrada(f"Tópico {topico_id} não existe.")
    n = await _contar_questoes(session, topico_id=topico_id)
    if n and not forcar:
        raise NaoVazio(
            f"'{topico.nome}' tem {n} questão(ões), e apagá-lo leva junto o "
            "histórico de respostas delas."
        )
    await session.delete(topico)
    await session.commit()
    return n
