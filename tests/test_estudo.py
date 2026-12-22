"""Agendamento e resposta — a parte que eu não quero descobrir quebrada na prova.

O grosso testa `app.dominios.estudo.agendamento`, que é função pura: a data de hoje entra
por parâmetro, então dá para verificar o comportamento de seis meses sem esperar
seis meses. O resto exercita o serviço contra o Postgres de verdade, porque o
que interessa ali é o que fica gravado — data e acerto — e isso é banco.
"""
from __future__ import annotations

import uuid
from datetime import date, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import func, select

from app.core.config import settings
from app.core.db.session import get_session
from app.dominios.estudo import agendamento, servico
from app.dominios.estudo.modelos.agenda import (
    INTERVALO_ACERTO,
    INTERVALO_ADIAR,
    INTERVALO_ERRO,
    INTERVALO_MAX,
    Agenda,
    Tentativa,
)
from app.dominios.estudo.modelos.questao import Banca, Modulo, Questao, Topico
from tests.apoio import na_sessao

HOJE = date(2026, 8, 21)


# ── A função pura ────────────────────────────────────────────────────────

def test_questao_nova_vence_hoje():
    """Cadastrar e só ver semana que vem é o jeito de parar de cadastrar."""
    e = agendamento.inicial(HOJE)
    assert e.proxima_em == HOJE
    assert e.estado == "nova"


def test_primeiro_acerto_da_sete_dias():
    e = agendamento.proximo_estado(agendamento.inicial(HOJE), acertou=True, hoje=HOJE)
    assert e.intervalo_dias == INTERVALO_ACERTO
    assert e.proxima_em == HOJE + timedelta(days=INTERVALO_ACERTO)
    assert e.total_acertos == 1


def test_erro_devolve_em_dois_dias():
    e = agendamento.proximo_estado(agendamento.inicial(HOJE), acertou=False, hoje=HOJE)
    assert e.intervalo_dias == INTERVALO_ERRO
    assert e.proxima_em == HOJE + timedelta(days=INTERVALO_ERRO)
    assert e.total_erros == 1


def test_intervalo_cresce_a_cada_acerto_seguido():
    e = agendamento.inicial(HOJE)
    intervalos = []
    for _ in range(5):
        e = agendamento.proximo_estado(e, acertou=True, hoje=e.proxima_em)
        intervalos.append(e.intervalo_dias)
    assert intervalos == sorted(intervalos), "o intervalo tem que crescer"
    assert intervalos[0] == INTERVALO_ACERTO
    assert intervalos[-1] <= INTERVALO_MAX


def test_intervalo_tem_teto():
    """Sem teto, seis acertos seguidos sumiriam com a questão por dois anos."""
    e = agendamento.inicial(HOJE)
    for _ in range(20):
        e = agendamento.proximo_estado(e, acertou=True, hoje=e.proxima_em)
    assert e.intervalo_dias == INTERVALO_MAX


def test_errar_zera_a_sequencia_e_nao_recua_um_degrau():
    """Quem errou depois de 35 dias não sabia há 35 dias — sabia há 7."""
    e = agendamento.inicial(HOJE)
    for _ in range(3):
        e = agendamento.proximo_estado(e, acertou=True, hoje=e.proxima_em)
    assert e.intervalo_dias > INTERVALO_ACERTO
    assert e.acertos_seguidos == 3

    e = agendamento.proximo_estado(e, acertou=False, hoje=e.proxima_em)
    assert e.intervalo_dias == INTERVALO_ERRO
    assert e.acertos_seguidos == 0
    assert e.estado == "aprendendo"


def test_tres_acertos_seguidos_dominam():
    e = agendamento.inicial(HOJE)
    for n in range(3):
        e = agendamento.proximo_estado(e, acertou=True, hoje=e.proxima_em)
        esperado = "dominada" if n == 2 else "aprendendo"
        assert e.estado == esperado


def test_adiar_nao_conta_como_acerto():
    """"Está fácil" não é "respondi certo" — a taxa de acerto mede resposta."""
    e = agendamento.proximo_estado(agendamento.inicial(HOJE), acertou=True, hoje=HOJE)
    antes = (e.total_acertos, e.total_erros, e.acertos_seguidos)

    a = agendamento.adiada(e, hoje=HOJE)
    assert (a.total_acertos, a.total_erros, a.acertos_seguidos) == antes
    assert a.estado == "adiada"
    assert a.proxima_em == HOJE + timedelta(days=INTERVALO_ADIAR)


# ── O serviço, contra o banco ────────────────────────────────────────────

async def _semear(*, gabarito: str = "C", formato: str = "certo_errado") -> Questao:
    async with get_session() as s:
        modulo = Modulo(nome="Matemática e raciocínio lógico", trilha="concurso")
        s.add(modulo)
        await s.flush()
        topico = Topico(modulo_id=modulo.id, nome="Lógica proposicional")
        s.add(topico)
        await s.flush()
        await s.commit()
        topico_id = topico.id

    return await na_sessao(servico.criar_questao,
        {
            "topico_id": topico_id,
            "formato": formato,
            "enunciado": "A negação de “se p então q” é “p e não q”.",
            "alternativas": [
                {"letra": letra, "texto": letra} for letra in "ABCDE"
            ]
            if formato != "certo_errado"
            else [],
            "afirmacoes": [],
            "gabarito": gabarito,
            "dificuldade": 2,
        }
    )


async def _semear_bloco() -> tuple[Questao, list[Questao]]:
    """Uma questão solta e um bloco de três itens sobre o mesmo texto de apoio.

    Os três entram fora de ordem e com a dificuldade contra: o 18 é o mais
    fácil, e sem agrupamento seria ele a abrir a leitura, com o 16 e o 17 caindo
    em outros dias. É o caso real do COREN-PR.
    """
    solta = await _semear(gabarito="C")
    async with get_session() as s:
        topico_id = (await s.scalars(select(Topico))).one().id

    texto = "Na pré-história, desenvolveram-se as primeiras práticas de saúde."
    itens = {}
    for n, dificuldade in ((18, 1), (16, 3), (17, 3)):
        itens[n] = await na_sessao(servico.criar_questao,
            {
                "topico_id": topico_id,
                "formato": "certo_errado",
                "texto_base": texto,
                "comando": "Julgue o item a seguir.",
                "enunciado": f"Afirmação do item {n}.",
                "origem": f"Quadrix 2024 · COREN-PR · Analista de TI · item {n}",
                "alternativas": [],
                "afirmacoes": [],
                "gabarito": "C",
                "dificuldade": dificuldade,
            }
        )
    return solta, [itens[16], itens[17], itens[18]]


async def test_responder_grava_data_e_acerto():
    """O que o histórico precisa guardar, e é dele que sai a próxima data."""
    q = await _semear(gabarito="C")

    r = await na_sessao(servico.responder, q.id, resposta="C")
    assert r["acertou"] is True
    assert r["proxima_em"] == servico.hoje() + timedelta(days=INTERVALO_ACERTO)

    async with get_session() as s:
        t = (await s.scalars(select(Tentativa))).one()
        assert t.acertou is True
        assert t.resposta == "C"
        # O carimbo é `timestamptz` em UTC — comparar `.date()` dele direto com
        # o "hoje" do estudo dá errado das 21h à meia-noite de Brasília. É o
        # fuso que faz a ponte, e este assert existe para não perder isso de novo.
        local = t.respondida_em.astimezone(ZoneInfo(settings.timezone)).date()
        assert local == servico.hoje()


def test_hoje_segue_o_fuso_do_estudante_e_nao_utc():
    """Às 21h de Brasília o UTC já virou. A fila do dia não pode virar junto.

    Com `datetime.now(UTC).date()` a tela dizia "16 voltam hoje" às 20h59 e
    "amanhã" às 21h01, sem eu ter tocado em nada.
    """
    from datetime import UTC, datetime

    local = datetime.now(ZoneInfo(settings.timezone)).date()
    assert servico.hoje() == local
    # E o fuso configurado é mesmo um que difere de UTC parte do dia.
    agora = datetime.now(UTC)
    assert agora.astimezone(ZoneInfo(settings.timezone)).utcoffset().total_seconds() != 0


async def test_resposta_errada_agenda_para_dois_dias():
    q = await _semear(gabarito="C")
    r = await na_sessao(servico.responder, q.id, resposta="E")
    assert r["acertou"] is False
    assert r["proxima_em"] == servico.hoje() + timedelta(days=INTERVALO_ERRO)


async def test_so_a_primeira_tentativa_reagenda():
    """A tela deixa tentar de novo. Acertar na segunda não é acertar.

    Se as duas contassem igual, o intervalo cresceria com base numa memória que
    não existe — a questão sumiria por 35 dias por causa de um chute que deu
    certo na repescagem.
    """
    q = await _semear(gabarito="C")

    primeira = await na_sessao(servico.responder, q.id, resposta="E", tentativa_n=1)
    assert primeira["reagendou"] is True
    agendada = primeira["proxima_em"]

    segunda = await na_sessao(servico.responder, q.id, resposta="C", tentativa_n=2)
    assert segunda["acertou"] is True
    assert segunda["reagendou"] is False
    assert segunda["proxima_em"] == agendada, "a segunda tentativa não pode reagendar"

    # As duas ficam no log, mesmo assim.
    async with get_session() as s:
        assert await s.scalar(select(func.count(Tentativa.id))) == 2


async def test_adiar_nao_registra_tentativa():
    q = await _semear()
    await na_sessao(servico.adiar, q.id)
    async with get_session() as s:
        assert await s.scalar(select(func.count(Tentativa.id))) == 0
        agenda = (await s.scalars(select(Agenda))).one()
        assert agenda.estado == "adiada"


async def test_resposta_invalida_para_o_formato():
    q = await _semear(gabarito="C", formato="certo_errado")
    with pytest.raises(servico.RespostaInvalida):
        await na_sessao(servico.responder, q.id, resposta="B")


async def test_fila_traz_as_erradas_primeiro():
    """Deixar as erradas para o fim da sessão é deixá-las para o cansaço."""
    facil = await _semear(gabarito="C")
    async with get_session() as s:
        topico_id = (await s.scalars(select(Topico))).one().id

    dificil = await na_sessao(servico.criar_questao,
        {
            "topico_id": topico_id,
            "formato": "certo_errado",
            "enunciado": "Contrapositiva preserva o valor lógico.",
            "alternativas": [],
            "afirmacoes": [],
            "gabarito": "C",
            "dificuldade": 2,
        }
    )
    # Erra a segunda e volta as duas para hoje, para a ordem depender do erro.
    await na_sessao(servico.responder, dificil.id, resposta="E")
    async with get_session() as s:
        for a in (await s.scalars(select(Agenda))).all():
            a.proxima_em = servico.hoje()
        await s.commit()

    fila = await na_sessao(servico.fila)
    assert [q.id for q in fila][0] == dificil.id
    assert facil.id in [q.id for q in fila]


async def test_fila_nao_traz_o_que_nao_venceu():
    q = await _semear(gabarito="C")
    await na_sessao(servico.responder, q.id, resposta="C")  # vai para daqui a 7 dias
    assert await na_sessao(servico.fila) == []


async def test_todas_ignora_o_agendamento():
    """Abrir um tópico e não poder responder nada é a tela dizendo não."""
    q = await _semear(gabarito="C")
    await na_sessao(servico.responder, q.id, resposta="C")
    assert await na_sessao(servico.fila) == []
    assert [x.id for x in await na_sessao(servico.fila, todas=True)] == [q.id]


async def test_questao_avulsa_entra_mesmo_fora_da_data():
    q = await _semear(gabarito="C")
    await na_sessao(servico.responder, q.id, resposta="C")
    assert [x.id for x in await na_sessao(servico.fila, questao_id=q.id)] == [q.id]


async def test_fila_traz_o_bloco_inteiro_na_ordem_da_prova():
    """Item que divide texto de apoio com outro não aparece sozinho.

    O agendamento trata cada item como questão independente e espalhava os três
    por dias diferentes — cobrando a leitura do mesmo texto três vezes, semanas
    separadas. Basta um vencer para o bloco inteiro vir junto, e vir na ordem
    da prova: 16, 17, 18, não a ordem que a dificuldade quiser.
    """
    solta, bloco = await _semear_bloco()

    # Só o item 18 vence hoje; 16 e 17 estão adiantados uma semana.
    async with get_session() as s:
        for a in (await s.scalars(select(Agenda))).all():
            if a.questao_id in {bloco[0].id, bloco[1].id}:
                a.proxima_em = servico.hoje() + timedelta(days=7)
        await s.commit()

    ids = [q.id for q in await na_sessao(servico.fila)]
    esperado = [q.id for q in bloco]

    assert bloco[0].id in ids, "o irmão que não venceu tem que vir junto"
    onde = ids.index(esperado[0])
    assert ids[onde : onde + 3] == esperado, "o bloco vem seguido, na ordem da prova"
    assert solta.id in ids and len(ids) == 4


async def test_fila_nao_corta_bloco_no_meio():
    """`limite` é piso, não teto: ele para de abrir blocos, não fecha o aberto."""
    _, bloco = await _semear_bloco()
    fila = await na_sessao(servico.fila, limite=1)
    assert [q.id for q in fila] == [q.id for q in bloco]


async def test_fila_junta_itens_do_mesmo_comando_sem_texto_de_apoio():
    """Quadrix põe a situação no comando ("Um baralho comum..."), sem texto_base.

    Os itens dela são um bloco igual: o 25 depende do 24. Mas um comando
    genérico de OUTRA prova não entra junto.
    """
    solta = await _semear(gabarito="C")
    async with get_session() as s:
        topico_id = solta.topico_id
    comando = "Um baralho comum tem 52 cartas. Com base nessa situação, julgue os itens."
    itens = {}
    for n, dificuldade in ((26, 1), (24, 3), (25, 3)):
        itens[n] = await na_sessao(servico.criar_questao, {
            "topico_id": topico_id, "formato": "certo_errado", "comando": comando,
            "enunciado": f"Item {n}.", "alternativas": [], "afirmacoes": [],
            "origem": f"Quadrix 2023 · COFFITO · Analista · prova de 27/08/2023 · item {n}",
            "gabarito": "C", "dificuldade": dificuldade,
        })
    outra = await na_sessao(servico.criar_questao, {
        "topico_id": topico_id, "formato": "certo_errado", "comando": comando,
        "enunciado": "De outra prova.", "alternativas": [], "afirmacoes": [],
        "origem": "Quadrix 2024 · CRA · Analista · item 3", "gabarito": "C", "dificuldade": 1,
    })
    async with get_session() as s:
        for a in (await s.scalars(select(Agenda))).all():
            if a.questao_id in {itens[24].id, itens[25].id, outra.id}:
                a.proxima_em = servico.hoje() + timedelta(days=7)
        await s.commit()

    ids = [q.id for q in await na_sessao(servico.fila)]
    esperado = [itens[24].id, itens[25].id, itens[26].id]
    onde = ids.index(esperado[0])
    assert ids[onde : onde + 3] == esperado
    assert outra.id not in ids


async def test_questao_avulsa_nao_puxa_o_bloco():
    """O botão "responder" do acervo pediu aquela questão, não a leitura toda."""
    _, bloco = await _semear_bloco()
    assert [q.id for q in await na_sessao(servico.fila, questao_id=bloco[1].id)] == [bloco[1].id]


async def test_responder_fora_da_data_conta_e_reagenda():
    """Treinar adiantado não é ensaio: entra no log e mexe no intervalo."""
    q = await _semear(gabarito="C")
    await na_sessao(servico.responder, q.id, resposta="C")

    r = await na_sessao(servico.responder, q.id, resposta="E")
    assert r["reagendou"] is True
    assert r["proxima_em"] == servico.hoje() + timedelta(days=INTERVALO_ERRO)
    async with get_session() as s:
        assert await s.scalar(select(func.count(Tentativa.id))) == 2


async def test_resumo_conta_o_que_vence_hoje():
    await _semear()
    r = await na_sessao(servico.resumo)
    assert r["total"] == 1
    assert r["hoje"] == 1
    assert r["novas"] == 1
    assert r["respondidas_hoje"] == 0


async def test_atualizar_explicacao_nao_mexe_no_agendamento():
    """O acervo vem dos PDFs sem justificativa; a explicação entra depois."""
    q = await _semear(gabarito="C")
    await na_sessao(servico.responder, q.id, resposta="C")

    async with get_session() as s:
        antes = (await s.scalars(select(Agenda))).one()
        proxima, acertos = antes.proxima_em, antes.total_acertos

    atualizada = await na_sessao(servico.atualizar_questao,
        q.id, {"explicacao": "A negação de p → q é p ∧ ¬q."}
    )
    assert atualizada.explicacao.startswith("A negação")

    async with get_session() as s:
        depois = (await s.scalars(select(Agenda))).one()
        assert (depois.proxima_em, depois.total_acertos) == (proxima, acertos)


# ── Módulos e tópicos ────────────────────────────────────────────────────

async def test_cria_modulo_e_topico():
    m = await na_sessao(servico.criar_modulo, nome="Estatística", trilha="especializacao")
    t = await na_sessao(servico.criar_topico, modulo_id=m.id, nome="Bayes")
    assert t.modulo_id == m.id

    mods = await na_sessao(servico.modulos)
    assert [x["nome"] for x in mods] == ["Estatística"]
    assert mods[0]["trilha"] == "especializacao"
    assert [x["nome"] for x in mods[0]["topicos"]] == ["Bayes"]
    # Módulo novo nasce vazio, e a tela precisa saber disso sem quebrar.
    assert mods[0]["questoes"] == 0
    assert mods[0]["proxima_em"] is None


async def test_modulo_com_nome_repetido_e_recusado():
    await na_sessao(servico.criar_modulo, nome="Estatística")
    with pytest.raises(servico.NomeEmUso):
        # Diferença de caixa é o mesmo módulo — senão a sidebar mostra dois.
        await na_sessao(servico.criar_modulo, nome="estatística")


async def test_topico_repetido_no_mesmo_modulo_e_recusado():
    m = await na_sessao(servico.criar_modulo, nome="Estatística")
    outro = await na_sessao(servico.criar_modulo, nome="Banco de dados")
    await na_sessao(servico.criar_topico, modulo_id=m.id, nome="Bayes")
    with pytest.raises(servico.NomeEmUso):
        await na_sessao(servico.criar_topico, modulo_id=m.id, nome="bayes")
    # O mesmo nome noutro módulo é legítimo: "Índices" existe em BD e em livros.
    assert await na_sessao(servico.criar_topico, modulo_id=outro.id, nome="Bayes")


async def test_trilha_invalida_e_recusada():
    with pytest.raises(servico.RespostaInvalida):
        await na_sessao(servico.criar_modulo, nome="X", trilha="hobby")


async def test_renomear_modulo():
    m = await na_sessao(servico.criar_modulo, nome="Estatistica")
    await na_sessao(servico.atualizar_modulo, m.id, {"nome": "Estatística"})
    assert [x["nome"] for x in await na_sessao(servico.modulos)] == ["Estatística"]


async def test_apagar_modulo_vazio():
    m = await na_sessao(servico.criar_modulo, nome="Descartável")
    assert await na_sessao(servico.apagar_modulo, m.id) == 0
    assert await na_sessao(servico.modulos) == []


async def test_apagar_modulo_com_questoes_e_recusado():
    """Meses de repetição espaçada são a única coisa aqui que não se refaz."""
    await _semear()
    async with get_session() as s:
        modulo_id = (await s.scalars(select(Modulo))).one().id

    with pytest.raises(servico.NaoVazio) as erro:
        await na_sessao(servico.apagar_modulo, modulo_id)
    assert "1 questão" in str(erro.value)

    # Com `forcar`, vai — e a conta volta para a tela poder dizer o que sumiu.
    assert await na_sessao(servico.apagar_modulo, modulo_id, forcar=True) == 1
    async with get_session() as s:
        assert await s.scalar(select(func.count(Questao.id))) == 0
        assert await s.scalar(select(func.count(Tentativa.id))) == 0


async def test_apagar_topico_com_questoes_e_recusado():
    await _semear()
    async with get_session() as s:
        topico_id = (await s.scalars(select(Topico))).one().id
    with pytest.raises(servico.NaoVazio):
        await na_sessao(servico.apagar_topico, topico_id)
    assert await na_sessao(servico.apagar_topico, topico_id, forcar=True) == 1


async def test_apagar_uma_questao_nao_leva_as_vizinhas():
    """O motivo de existir: antes disso, tirar uma questão era apagar o tópico."""
    q = await _semear()
    outra = await na_sessao(servico.criar_questao,
        {
            "topico_id": q.topico_id,
            "formato": "certo_errado",
            "enunciado": "Toda proposição composta tem conectivo.",
            "gabarito": "C",
        }
    )

    # Duas tentativas na mesma questão: a segunda é repescagem, e a agenda só
    # conta a primeira. É por isso que o retorno conta tentativas, não acertos.
    await na_sessao(servico.responder, q.id, resposta="E")
    await na_sessao(servico.responder, q.id, resposta="C", tentativa_n=2)

    assert await na_sessao(servico.apagar_questao, q.id) == 2

    async with get_session() as s:
        assert (await s.scalars(select(Questao))).one().id == outra.id
        # O cascade leva agenda e tentativas da apagada — e só dela.
        assert await s.scalar(select(func.count(Tentativa.id))) == 0
        assert await s.scalar(select(func.count(Agenda.id))) == 1
        # O tópico continua de pé; era ele que eu tinha de sacrificar antes.
        assert await s.scalar(select(func.count(Topico.id))) == 1


async def test_apagar_questao_que_nao_existe():
    with pytest.raises(servico.QuestaoNaoEncontrada):
        await na_sessao(servico.apagar_questao, uuid.uuid4())


# ── Banca pausada ────────────────────────────────────────────────────────
#
# O caso que originou tudo: trocar o foco de concurso sem apagar o acervo da
# banca anterior. Pausar tem de mudar o que a fila devolve e **não** tocar em
# nada que não se refaça.


async def _semear_com_banca(nome: str, *, topico_id=None) -> tuple[Questao, Banca]:
    """Uma questão de banca. Sem `topico_id`, cria módulo e tópico do zero.

    Com `topico_id`, entra num tópico que já existe — o módulo tem `nome`
    único, e semear duas vezes do zero no mesmo teste esbarraria nisso.
    """
    if topico_id is None:
        q = await _semear(gabarito="C")
    else:
        q = await na_sessao(servico.criar_questao,
            {
                "topico_id": topico_id,
                "formato": "certo_errado",
                "enunciado": f"Item de {nome}.",
                "alternativas": [],
                "afirmacoes": [],
                "gabarito": "C",
                "dificuldade": 2,
            }
        )
    async with get_session() as s:
        banca = Banca(nome=nome, ativa=True)
        s.add(banca)
        await s.flush()
        questao = await s.get(Questao, q.id)
        questao.banca_id = banca.id
        await s.commit()
        return q, banca


async def test_banca_pausada_sai_da_fila():
    q, banca = await _semear_com_banca("Quadrix")
    assert [x.id for x in await na_sessao(servico.fila)] == [q.id]

    await na_sessao(servico.atualizar_banca, banca.id, {"ativa": False})
    assert await na_sessao(servico.fila) == []

    await na_sessao(servico.atualizar_banca, banca.id, {"ativa": True})
    assert [x.id for x in await na_sessao(servico.fila)] == [q.id]


async def test_pausar_nao_encosta_no_historico():
    """O ponto da pausa: ela é reversível, e apagar não é."""
    q, banca = await _semear_com_banca("Quadrix")
    await na_sessao(servico.responder, q.id, resposta="C")

    await na_sessao(servico.atualizar_banca, banca.id, {"ativa": False})

    async with get_session() as s:
        agenda = await s.scalar(select(Agenda).where(Agenda.questao_id == q.id))
        assert agenda is not None
        assert agenda.total_acertos == 1
        assert (
            await s.scalar(
                select(func.count(Tentativa.id)).where(Tentativa.questao_id == q.id)
            )
            == 1
        )


async def test_questao_sem_banca_nunca_e_pausada():
    """`banca_id IS NULL` é a questão inédita, e ela não é de concurso nenhum.

    Guarda contra a regressão do `NOT IN` com nulo, em que `NULL NOT IN (...)`
    é `NULL` em SQL e a questão sumiria da fila junto com a banca pausada.
    """
    inedita = await _semear(gabarito="C")
    _, banca = await _semear_com_banca("Quadrix", topico_id=inedita.topico_id)
    await na_sessao(servico.atualizar_banca, banca.id, {"ativa": False})

    assert [x.id for x in await na_sessao(servico.fila)] == [inedita.id]


async def test_acervo_continua_mostrando_banca_pausada():
    """Pausar tira do estudo, não do acervo — é lá que eu confiro o gabarito."""
    q, banca = await _semear_com_banca("Quadrix")
    await na_sessao(servico.atualizar_banca, banca.id, {"ativa": False})

    total, itens = await na_sessao(servico.listar)
    assert total == 1
    assert itens[0].id == q.id


async def test_resumo_separa_o_que_esta_pausado():
    _, banca = await _semear_com_banca("Quadrix")
    await na_sessao(servico.atualizar_banca, banca.id, {"ativa": False})

    r = await na_sessao(servico.resumo)
    assert r["total"] == 0
    assert r["pausadas"] == 1
    assert r["hoje"] == 0


async def test_modulos_contam_pausadas_a_parte():
    _, banca = await _semear_com_banca("Quadrix")
    await na_sessao(servico.atualizar_banca, banca.id, {"ativa": False})

    modulo = (await na_sessao(servico.modulos))[0]
    assert modulo["questoes"] == 0
    assert modulo["pausadas"] == 1
    assert modulo["topicos"][0]["pausadas"] == 1


async def test_apagar_banca_com_questoes_e_recusado():
    """Apagar não apaga a questão, mas custa a procedência. A saída é pausar."""
    _, banca = await _semear_com_banca("Quadrix")
    with pytest.raises(servico.NaoVazio):
        await na_sessao(servico.apagar_banca, banca.id)


async def test_apagar_banca_forcado_deixa_a_questao_de_pe():
    q, banca = await _semear_com_banca("Quadrix")
    assert await na_sessao(servico.apagar_banca, banca.id, forcar=True) == 1

    async with get_session() as s:
        questao = await s.get(Questao, q.id)
        assert questao is not None
        assert questao.banca_id is None


async def test_focar_pausa_todas_as_outras():
    """Trocar de concurso é uma frase só; dez cliques fazem a pessoa não dizê-la."""
    alvo, banca_alvo = await _semear_com_banca("Instituto Avança SP")
    outra, _ = await _semear_com_banca("Quadrix", topico_id=alvo.topico_id)
    terceira, _ = await _semear_com_banca("FCC", topico_id=alvo.topico_id)

    r = await na_sessao(servico.focar_banca, banca_alvo.id)
    assert r["banca"] == "Instituto Avança SP"
    assert r["bancas_pausadas"] == 2
    assert r["questoes_pausadas"] == 2

    assert [x.id for x in await na_sessao(servico.fila)] == [alvo.id]
    assert {outra.id, terceira.id}.isdisjoint({x.id for x in await na_sessao(servico.fila)})


async def test_focar_reativa_a_banca_alvo_se_ela_estava_pausada():
    alvo, banca_alvo = await _semear_com_banca("Instituto Avança SP")
    await na_sessao(servico.atualizar_banca, banca_alvo.id, {"ativa": False})
    assert await na_sessao(servico.fila) == []

    await na_sessao(servico.focar_banca, banca_alvo.id)
    assert [x.id for x in await na_sessao(servico.fila)] == [alvo.id]


async def test_ativar_todas_desfaz_o_foco():
    alvo, banca_alvo = await _semear_com_banca("Instituto Avança SP")
    outra, _ = await _semear_com_banca("Quadrix", topico_id=alvo.topico_id)
    await na_sessao(servico.focar_banca, banca_alvo.id)

    assert await na_sessao(servico.ativar_todas) == 1
    assert {x.id for x in await na_sessao(servico.fila)} == {alvo.id, outra.id}


async def test_focar_nao_encosta_no_historico():
    """A ação em massa é reversível porque não escreve em agenda nem tentativa."""
    alvo, banca_alvo = await _semear_com_banca("Instituto Avança SP")
    outra, _ = await _semear_com_banca("Quadrix", topico_id=alvo.topico_id)
    await na_sessao(servico.responder, outra.id, resposta="C")

    await na_sessao(servico.focar_banca, banca_alvo.id)

    async with get_session() as s:
        agenda = await s.scalar(select(Agenda).where(Agenda.questao_id == outra.id))
        assert agenda.total_acertos == 1
        assert (
            await s.scalar(
                select(func.count(Tentativa.id)).where(Tentativa.questao_id == outra.id)
            )
            == 1
        )


# ── Imagem da questão ────────────────────────────────────────────────────


async def test_questao_com_imagem_inexistente_e_recusada():
    """Falhar aqui custa uma linha; falhar na tela custa uma questão sem resposta.

    "Que topologia é a da imagem?" sem a imagem não é difícil, é impossível — e
    apareceria no meio de uma sessão cronometrada.
    """
    async with get_session() as s:
        modulo = Modulo(nome="Conhecimentos específicos de TI", trilha="concurso")
        s.add(modulo)
        await s.flush()
        topico = Topico(modulo_id=modulo.id, nome="Redes")
        s.add(topico)
        await s.commit()
        topico_id = topico.id

    with pytest.raises(servico.ImagemInexistente):
        await na_sessao(servico.criar_questao,
            {
                "topico_id": topico_id,
                "formato": "multipla_escolha",
                "enunciado": "Que topologia é a da imagem?",
                "alternativas": [{"letra": letra, "texto": letra} for letra in "ABCDE"],
                "afirmacoes": [],
                "gabarito": "C",
                "imagem": "avanca-sp/nao-existe.png",
                "imagem_alt": "uma figura que não está em disco",
                "dificuldade": 2,
            }
        )


# ── Tópico pausado ───────────────────────────────────────────────────────


async def test_topico_pausado_sai_da_fila_e_dos_contadores_sem_perder_nada():
    """O assunto fora do edital sai da fila; acervo, agenda e histórico ficam."""
    q = await _semear(gabarito="C")
    await na_sessao(servico.responder, q.id, resposta="E", tentativa_n=1)  # errada: vence logo

    await na_sessao(servico.atualizar_topico, q.topico_id, {"ativo": False})

    assert await na_sessao(servico.fila, todas=True) == []
    topico = next(
        t for m in await na_sessao(servico.modulos) for t in m["topicos"] if t["id"] == str(q.topico_id)
    )
    assert (topico["questoes"], topico["pausadas"], topico["ativo"]) == (0, 1, False)
    # O acervo continua mostrando a questão — é onde eu confiro gabarito.
    assert [x.id for x in (await na_sessao(servico.listar, topico_id=q.topico_id))[1]] == [q.id]
    async with get_session() as s:
        assert await s.scalar(select(func.count(Tentativa.id))) == 1

    await na_sessao(servico.atualizar_topico, q.topico_id, {"ativo": True})
    assert [x.id for x in await na_sessao(servico.fila, todas=True)] == [q.id]
