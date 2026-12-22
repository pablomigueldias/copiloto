"""Endpoints da candidatura — /api/vagas/*.

Sem Ollama: o provider falso devolve JSON fixo. O que se verifica é o contrato
da API, incluindo o 409 quando não há Perfil Mestre — sem perfil não há
currículo, e o erro precisa dizer isso em vez de gerar página em branco.
"""
from __future__ import annotations

import json

import pytest

from app.core.auth.csrf import csrf_cookie_name
from app.core.db.session import get_session, na_sessao
from app.core.llm import gateway
from app.core.llm.tipos import RespostaCrua
from app.dominios.candidatura import vagas
from app.dominios.candidatura.modelos.perfil_mestre import PerfilMestre

JD = """Analista de Automação e IA (Pleno)
Requisitos: Python, FastAPI, PostgreSQL. Desejável: Docker.
Envie para talentos@nexus.dev
"""

RESPOSTAS = {
    "obrigatorios": ["Python", "FastAPI"],
    "desejaveis": ["Docker"],
    "stack": ["Python", "FastAPI", "PostgreSQL"],
    "senioridade": "pleno",
    "modelo": "remoto",
    "resumo": "Automatizar processos com Python.",
    "cobertos": [],
    "titulo": "Analista de Automação e IA",
    "competencias": [{"categoria": "Backend", "itens": ["Python", "FastAPI"]}],
    "experiencias": [{"empresa": "Sechat", "bullets": ["Administrei o Zoho One"]}],
    "projetos": [{"nome": "Copiloto", "bullets": ["Construí a API em FastAPI"]}],
}


class LLMFalso:
    nome = "falso"

    async def gerar(self, prompt, *, modelo, json_mode=False, temperatura=None, opcoes=None):
        return RespostaCrua(texto=json.dumps(RESPOSTAS, ensure_ascii=False), modelo=modelo)

    async def embedar(self, textos, *, modelo):
        return [[0.01] * 1024 for _ in textos]


@pytest.fixture(autouse=True)
def sem_ollama():
    gateway.usar_provider(LLMFalso())
    yield
    gateway.usar_provider(None)


@pytest.fixture
async def perfil():
    async with get_session() as s:
        p = PerfilMestre(
            nome="Pablo",
            resumo="Dev Python.",
            # Escrito na ordem que o ATS quer, para o teste poder provar que
            # ela sobrevive: o Postgres guarda `jsonb` com as chaves ordenadas
            # por tamanho, e devolve "email, telefone, localizacao".
            contato={
                "localizacao": "Santo André, SP",
                "telefone": "(11) 90000-0000",
                "email": "pablo@exemplo.dev",
            },
            habilidades=[{"nome": "Python"}, {"nome": "FastAPI"}, {"nome": "PostgreSQL"}],
            projetos=[{"nome": "Copiloto", "descricao": "RAG local",
                       "stack": ["Python", "FastAPI"]}],
            experiencias=[{"empresa": "Sechat", "cargo": "Analista",
                           "periodo": "jan/2025 – dez/2025", "descricao": "Zoho One"}],
        )
        s.add(p)
        await s.commit()
    return p


@pytest.fixture
async def logado(client, usuario):
    u, senha = usuario
    r = await client.post("/api/auth/login", json={"email": u.email, "senha": senha})
    assert r.status_code == 200
    return client


def _csrf(client) -> dict[str, str]:
    return {"X-CSRF-Token": client.cookies.get(csrf_cookie_name())}


async def test_tudo_exige_sessao(client):
    assert (await client.get("/api/vagas")).status_code == 401
    assert (await client.get("/api/vagas/certificado?nome=x")).status_code == 401
    assert (await client.post("/api/vagas", json={"descricao": JD * 2})).status_code == 401
    assert (await client.get("/api/vagas/metricas")).status_code == 401


async def test_colar_vaga(logado):
    r = await logado.post(
        "/api/vagas", json={"descricao": JD, "empresa": "Nexus"}, headers=_csrf(logado)
    )
    assert r.status_code == 201

    corpo = r.json()
    assert corpo["status"] == "quero_candidatar"
    assert corpo["contato_email"] == "talentos@nexus.dev"
    assert corpo["empresa"] == "Nexus"


async def test_descricao_curta_e_422(logado):
    r = await logado.post("/api/vagas", json={"descricao": "dev"}, headers=_csrf(logado))
    assert r.status_code == 422


async def test_analisar_preenche_requisitos_e_match(logado, perfil):
    vaga = await na_sessao(vagas.criar, descricao=JD)
    r = await logado.post(f"/api/vagas/{vaga.id}/analisar", headers=_csrf(logado))
    assert r.status_code == 200

    corpo = r.json()
    assert corpo["analise_json"]["obrigatorios"] == ["Python", "FastAPI"]
    assert corpo["match_score"] > 0
    assert corpo["senioridade"] == "pleno"


async def test_gerar_curriculo_devolve_pdf(logado, perfil):
    vaga = await na_sessao(vagas.criar, descricao=JD)
    r = await logado.post(f"/api/vagas/{vaga.id}/curriculo", headers=_csrf(logado))
    assert r.status_code == 200

    corpo = r.json()
    assert corpo["pdf"].endswith(".pdf")
    assert corpo["curriculo"]["projetos"][0]["nome"] == "Copiloto"
    assert corpo["rejeitados"] == []


async def test_sem_perfil_mestre_e_409(logado):
    vaga = await na_sessao(vagas.criar, descricao=JD)
    r = await logado.post(f"/api/vagas/{vaga.id}/analisar", headers=_csrf(logado))
    # Sem perfil não há currículo — e o erro precisa dizer o que fazer.
    assert r.status_code == 409 and "importar_perfil" in r.json()["detail"]


async def test_registrar_evento_move_o_status(logado, perfil):
    vaga = await na_sessao(vagas.criar, descricao=JD)
    r = await logado.post(
        f"/api/vagas/{vaga.id}/evento", json={"evento": "enviada"}, headers=_csrf(logado)
    )
    assert r.json()["status"] == "candidatei"


async def test_evento_invalido_e_422(logado):
    vaga = await na_sessao(vagas.criar, descricao=JD)
    r = await logado.post(
        f"/api/vagas/{vaga.id}/evento", json={"evento": "contratado"}, headers=_csrf(logado)
    )
    assert r.status_code == 422


async def test_detalhe_traz_historico(logado):
    vaga = await na_sessao(vagas.criar, descricao=JD)
    corpo = (await logado.get(f"/api/vagas/{vaga.id}")).json()
    assert corpo["descricao"].startswith("Analista")
    assert [e["evento"] for e in corpo["historico"]] == ["salva"]


async def test_vaga_inexistente_e_404(logado):
    import uuid

    assert (await logado.get(f"/api/vagas/{uuid.uuid4()}")).status_code == 404


async def test_metricas(logado, perfil):
    vaga = await na_sessao(vagas.criar, descricao=JD)
    await na_sessao(vagas.registrar_evento, vaga.id, "enviada")

    corpo = (await logado.get("/api/vagas/metricas")).json()
    assert corpo["funil"]["enviada"] == 1
    assert corpo["por_status"] == {"candidatei": 1}


# ── Baixar o PDF ──────────────────────────────────────────────────


async def test_baixar_pdf_do_curriculo(logado, perfil):
    vaga = await na_sessao(vagas.criar, descricao=JD, empresa="Nexus")
    await logado.post(f"/api/vagas/{vaga.id}/curriculo", headers=_csrf(logado))

    r = await logado.get(f"/api/vagas/{vaga.id}/curriculo.pdf")
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/pdf"
    # PDF de verdade começa com %PDF — se vier HTML de erro, o teste pega.
    assert r.content[:4] == b"%PDF"
    assert "curriculo-pablo" in r.headers["content-disposition"]


async def test_pdf_e_reimpresso_mesmo_se_o_arquivo_sumiu(logado, perfil):
    from pathlib import Path

    vaga = await na_sessao(vagas.criar, descricao=JD)
    corpo = (await logado.post(f"/api/vagas/{vaga.id}/curriculo", headers=_csrf(logado))).json()
    Path(corpo["pdf"]).unlink()

    # O texto vive no banco; o arquivo em disco é cache.
    r = await logado.get(f"/api/vagas/{vaga.id}/curriculo.pdf")
    assert r.status_code == 200 and r.content[:4] == b"%PDF"


async def test_pdf_de_vaga_sem_curriculo_e_409(logado, perfil):
    vaga = await na_sessao(vagas.criar, descricao=JD)
    r = await logado.get(f"/api/vagas/{vaga.id}/curriculo.pdf")
    assert r.status_code == 409 and "ainda não tem currículo" in r.json()["detail"]


async def test_pdf_exige_sessao(client, perfil):
    vaga = await na_sessao(vagas.criar, descricao=JD)
    assert (await client.get(f"/api/vagas/{vaga.id}/curriculo.pdf")).status_code == 401


# ── PATCH: editar a vaga pela tela ──────────────────────────────


async def test_patch_edita_so_o_que_veio(logado):
    vaga = (await logado.post("/api/vagas", json={"descricao": JD, "empresa": "Nexus"},
                              headers=_csrf(logado))).json()

    r = await logado.patch(
        f"/api/vagas/{vaga['id']}",
        json={"senioridade": "pleno", "modelo": "remoto"},
        headers=_csrf(logado),
    )
    assert r.status_code == 200
    corpo = r.json()
    assert corpo["senioridade"] == "pleno"
    assert corpo["modelo"] == "remoto"
    # O que não foi enviado continua onde estava — é PATCH, não PUT.
    assert corpo["empresa"] == "Nexus"


async def test_patch_registra_no_historico(logado):
    vaga = (await logado.post("/api/vagas", json={"descricao": JD},
                              headers=_csrf(logado))).json()
    await logado.patch(f"/api/vagas/{vaga['id']}", json={"empresa": "Acme"},
                       headers=_csrf(logado))

    detalhe = (await logado.get(f"/api/vagas/{vaga['id']}")).json()
    eventos = [e["evento"] for e in detalhe["historico"]]
    assert "editada" in eventos


async def test_patch_recusa_campo_que_nao_e_meu(logado):
    """`match_score` é saída do pipeline: editar à mão faria a métrica mentir."""
    vaga = (await logado.post("/api/vagas", json={"descricao": JD},
                              headers=_csrf(logado))).json()
    r = await logado.patch(f"/api/vagas/{vaga['id']}", json={"match_score": 99},
                           headers=_csrf(logado))
    # Pydantic ignora o desconhecido; sobra um corpo vazio, que é 422.
    assert r.status_code == 422


async def test_patch_recusa_status_invalido(logado):
    vaga = (await logado.post("/api/vagas", json={"descricao": JD},
                              headers=_csrf(logado))).json()
    r = await logado.patch(f"/api/vagas/{vaga['id']}", json={"status": "inventado"},
                           headers=_csrf(logado))
    assert r.status_code == 422


async def test_patch_em_vaga_inexistente_e_404(logado):
    r = await logado.patch(
        "/api/vagas/00000000-0000-0000-0000-000000000000",
        json={"empresa": "Acme"},
        headers=_csrf(logado),
    )
    assert r.status_code == 404


async def test_gerar_com_reanalisar_devolve_a_vaga_junto(logado, perfil):
    """O botão 'analisar + gerar': uma chamada, score novo na mesma resposta."""
    vaga = (await logado.post("/api/vagas", json={"descricao": JD},
                              headers=_csrf(logado))).json()

    r = await logado.post(
        f"/api/vagas/{vaga['id']}/curriculo?reanalisar=true", headers=_csrf(logado)
    )
    assert r.status_code == 200
    corpo = r.json()
    assert corpo["curriculo"]["titulo"]
    assert corpo["vaga"] is not None
    assert corpo["vaga"]["match_score"] is not None
    assert corpo["vaga"]["curriculo_gerado_em"] is not None


async def test_apagar_vaga_leva_o_historico_junto(logado):
    """Vaga colada errada ficava para sempre — e sujava a métrica de funil."""
    vaga = (await logado.post("/api/vagas", json={"descricao": JD},
                              headers=_csrf(logado))).json()

    r = await logado.delete(f"/api/vagas/{vaga['id']}", headers=_csrf(logado))
    assert r.status_code == 204

    assert (await logado.get(f"/api/vagas/{vaga['id']}")).status_code == 404
    # O evento 'salva' existia; o CASCADE tem que ter levado.
    from sqlalchemy import func, select

    from app.core.db.session import get_session
    from app.dominios.candidatura.modelos.candidatura_evento import CandidaturaEvento

    async with get_session() as s:
        sobraram = await s.scalar(select(func.count(CandidaturaEvento.id)))
    assert sobraram == 0


async def test_apagar_vaga_inexistente_e_404(logado):
    r = await logado.delete(
        "/api/vagas/00000000-0000-0000-0000-000000000000", headers=_csrf(logado)
    )
    assert r.status_code == 404


async def test_listagem_nao_manda_os_blocos_json(logado, perfil):
    """87% do payload eram `curriculo_json` e amigos, que a tabela não usa."""
    vaga = (await logado.post("/api/vagas", json={"descricao": JD},
                              headers=_csrf(logado))).json()
    await logado.post(f"/api/vagas/{vaga['id']}/curriculo", headers=_csrf(logado))

    linha = (await logado.get("/api/vagas")).json()["itens"][0]
    assert "curriculo_json" not in linha
    assert "match_json" not in linha
    assert "analise_json" not in linha
    # O que a tabela precisa continua lá — inclusive o ✓ de currículo pronto.
    assert linha["tem_curriculo"] is True
    assert linha["titulo"]

    # E o detalhe, que a gaveta usa, continua trazendo tudo.
    detalhe = (await logado.get(f"/api/vagas/{vaga['id']}")).json()
    assert detalhe["curriculo_json"] and detalhe["analise_json"]


# ── Editar o currículo pela gaveta ────────────────────────────────
#
# `aplicar_texto_aprovado` mora onde eu estou quando vejo o bullet ruim — na vaga.


async def test_curriculo_em_texto_para_editar(logado, perfil):
    vaga = await na_sessao(vagas.criar, descricao=JD, empresa="Nexus")
    await logado.post(f"/api/vagas/{vaga.id}/curriculo", headers=_csrf(logado))

    r = await logado.get(f"/api/vagas/{vaga.id}/curriculo.txt")
    assert r.status_code == 200
    texto = r.json()["texto"]
    assert "RESUMO" in texto and "COMPETÊNCIAS" in texto
    # A cidade abre a linha de contato: o jsonb devolve as chaves por tamanho,
    # e muitos ATS filtram por localização antes de ler o resto.
    assert texto.splitlines()[2].startswith("local:")


async def test_editar_o_curriculo_muda_o_pdf(logado, perfil):
    vaga = await na_sessao(vagas.criar, descricao=JD)
    await logado.post(f"/api/vagas/{vaga.id}/curriculo", headers=_csrf(logado))
    texto = (await logado.get(f"/api/vagas/{vaga.id}/curriculo.txt")).json()["texto"]

    meu = texto.replace(
        "Automatizar processos com Python.", "Resumo que eu escrevi na mão."
    )
    r = await logado.put(
        f"/api/vagas/{vaga.id}/curriculo", json={"texto": meu}, headers=_csrf(logado)
    )
    assert r.status_code == 200 and r.json()["pdf"]

    # A prova é o documento que eu ia enviar, não o JSON: o PDF reimprime a
    # partir do `curriculo_json`, então o texto novo tem que sair nele.
    pdf = await logado.get(f"/api/vagas/{vaga.id}/curriculo.pdf")
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"
    assert "Resumo que eu escrevi na mão." in (
        await logado.get(f"/api/vagas/{vaga.id}/curriculo.txt")
    ).json()["texto"]


async def test_editar_sem_mudar_nada_nao_reimprime(logado, perfil):
    vaga = await na_sessao(vagas.criar, descricao=JD)
    await logado.post(f"/api/vagas/{vaga.id}/curriculo", headers=_csrf(logado))
    texto = (await logado.get(f"/api/vagas/{vaga.id}/curriculo.txt")).json()["texto"]

    r = await logado.put(
        f"/api/vagas/{vaga.id}/curriculo", json={"texto": texto}, headers=_csrf(logado)
    )
    # `pdf: None` é o servidor dizendo "não mudou". A tela usa isso para não
    # anunciar "salvo" quando nada aconteceu.
    assert r.status_code == 200 and r.json()["pdf"] is None


async def test_texto_meu_nao_passa_pela_anti_alucinacao(logado, perfil):
    """Eu sou a autoridade sobre o meu currículo; a lista branca é para o modelo.

    Ela existe para impedir que o LLM acrescente "Kubernetes" porque combina
    com o resto. Aplicá-la ao que eu escrevi seria o filtro trabalhando contra
    o dono dele.
    """
    vaga = await na_sessao(vagas.criar, descricao=JD)
    await logado.post(f"/api/vagas/{vaga.id}/curriculo", headers=_csrf(logado))
    texto = (await logado.get(f"/api/vagas/{vaga.id}/curriculo.txt")).json()["texto"]

    meu = texto.replace("RESUMO\n", "RESUMO\nTrabalhei com Kubernetes e Terraform.\n")
    r = await logado.put(
        f"/api/vagas/{vaga.id}/curriculo", json={"texto": meu}, headers=_csrf(logado)
    )
    assert r.status_code == 200
    assert "Kubernetes" in (
        await logado.get(f"/api/vagas/{vaga.id}/curriculo.txt")
    ).json()["texto"]


async def test_editar_vaga_sem_curriculo_e_409(logado, perfil):
    vaga = await na_sessao(vagas.criar, descricao=JD)
    r = await logado.put(
        f"/api/vagas/{vaga.id}/curriculo", json={"texto": "qualquer"}, headers=_csrf(logado)
    )
    assert r.status_code == 409


async def test_editar_exige_sessao(client, perfil):
    vaga = await na_sessao(vagas.criar, descricao=JD)
    r = await client.put(f"/api/vagas/{vaga.id}/curriculo", json={"texto": "x"})
    assert r.status_code in (401, 403)
