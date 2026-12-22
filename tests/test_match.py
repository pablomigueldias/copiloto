"""Match e lista branca — o coração da regra anti-alucinação.

O que se protege aqui: o sistema alegar competência que o perfil não tem. Todo
teste de "não cobre" vale mais que os de "cobre" — o erro caro é o falso
positivo, que só aparece na entrevista técnica.
"""
from __future__ import annotations

import json
from dataclasses import replace

import pytest

from app.core.llm import gateway
from app.core.llm.tipos import LLMIndisponivel, RespostaCrua
from app.dominios.candidatura import match as m
from app.dominios.candidatura.estudos import Estudos
from app.dominios.candidatura.extrator import Requisitos
from app.dominios.candidatura.modelos.perfil_mestre import PerfilMestre
from app.dominios.candidatura.perfil import montar_fatos, normalizar

PERFIL = PerfilMestre(
    nome="Pablo",
    habilidades=[
        {"nome": "Python", "nivel": "avançado"},
        {"nome": "FastAPI", "nivel": "avançado"},
        {"nome": "PostgreSQL", "nivel": "avançado"},
        {"nome": "pgvector", "nivel": "intermediário"},
    ],
    projetos=[
        {"nome": "Copiloto", "stack": ["Python", "FastAPI", "PostgreSQL", "pgvector", "Docker"]},
        {"nome": "Churn Prediction", "stack": ["pandas", "scikit-learn", "FastAPI"]},
    ],
    experiencias=[{"empresa": "Sechat", "cargo": "Analista de Sistemas"}],
    certificacoes=[{"nome": "SQL 2016 - Programação em T-SQL", "tema": "banco de dados"}],
)
FATOS = montar_fatos(PERFIL)


class LLMFalso:
    nome = "falso"

    def __init__(self, cobertos: list[str] | None = None, quebrado: bool = False) -> None:
        self.cobertos = cobertos or []
        self.quebrado = quebrado
        self.chamadas = 0
        self.prompts: list[str] = []

    async def gerar(self, prompt, *, modelo, json_mode=False, temperatura=None, opcoes=None):
        self.chamadas += 1
        self.prompts.append(prompt)
        if self.quebrado:
            raise LLMIndisponivel("Ollama fora do ar")
        return RespostaCrua(
            texto=json.dumps({"cobertos": self.cobertos}, ensure_ascii=False), modelo=modelo
        )

    async def embedar(self, textos, *, modelo):
        return [[0.01] * 1024 for _ in textos]


def usar(**kw) -> LLMFalso:
    p = LLMFalso(**kw)
    gateway.usar_provider(p)
    return p


@pytest.fixture(autouse=True)
def restaura():
    yield
    gateway.usar_provider(None)


# ── Lista branca ──────────────────────────────────────────────────


def test_normaliza_acento_e_caixa():
    assert normalizar("Automação") == "automacao"
    assert normalizar("  PostgreSQL ") == "postgresql"


def test_sinonimo_resolve():
    assert normalizar("Postgres") == "postgresql"
    assert normalizar("bancos vetoriais") == "pgvector"


def test_conheco_o_que_esta_no_perfil():
    assert FATOS.conheco("Python") and FATOS.conheco("postgres")
    assert FATOS.conheco("3+ anos com Python")  # requisito com ruído em volta
    assert FATOS.conheco("Docker")              # veio da stack de um projeto


def test_nao_conheco_o_que_nao_esta():
    # O caso do plano: um 4B quer escrever "Kubernetes" porque combina.
    assert not FATOS.conheco("Kubernetes")
    assert not FATOS.conheco("Salesforce")


def test_palavra_de_ruido_nao_libera_tudo():
    # Se "experiência" contasse, qualquer requisito seria coberto.
    assert not FATOS.conheco("experiência")
    assert not FATOS.conheco("conhecimento avançado")


# ── Match ─────────────────────────────────────────────────────────


async def test_tudo_resolvido_pelo_codigo_nao_chama_llm():
    p = usar()
    req = Requisitos(obrigatorios=["Python", "FastAPI"], stack=["PostgreSQL"])

    r = await m.calcular(req, FATOS)
    assert r.score == 100 and r.gaps == []
    # Comparação normalizada é de graça; inferência não.
    assert p.chamadas == 0


async def test_o_que_o_codigo_nao_resolve_vai_numa_chamada_so():
    p = usar(cobertos=["vivência com arquitetura de dados"])
    req = Requisitos(
        obrigatorios=["Python", "vivência com arquitetura de dados", "Kubernetes em produção"]
    )

    r = await m.calcular(req, FATOS)
    assert p.chamadas == 1
    assert r.gaps == ["Kubernetes em produção"]


async def test_llm_fora_do_ar_vira_gap_e_nao_erro():
    usar(quebrado=True)
    req = Requisitos(obrigatorios=["Python", "vivência com dados"])

    r = await m.calcular(req, FATOS)
    # Modéstia custa menos que alegar o que não dá para provar.
    assert r.gaps == ["vivência com dados"]
    assert r.score == 50


async def test_llm_inventando_requisito_e_ignorado():
    usar(cobertos=["Rust", "Kubernetes"])  # nada disso foi perguntado
    req = Requisitos(obrigatorios=["Terraform"])

    r = await m.calcular(req, FATOS)
    assert r.gaps == ["Terraform"]


async def test_obrigatorio_pesa_mais_que_desejavel():
    usar()
    tenho_o_obrigatorio = await m.calcular(
        Requisitos(obrigatorios=["Python"], desejaveis=["Kubernetes"]), FATOS
    )
    tenho_o_desejavel = await m.calcular(
        Requisitos(obrigatorios=["Kubernetes"], desejaveis=["Python"]), FATOS
    )
    # 0,75 contra 0,25: ter o obrigatório e faltar o desejável é uma vaga
    # que vale tentar; o contrário é perder tempo.
    assert tenho_o_obrigatorio.score == 75 and tenho_o_obrigatorio.veredito == "forte"
    assert tenho_o_desejavel.score == 25 and tenho_o_desejavel.veredito == "fraco"


async def test_evidencia_diz_de_onde_saiu():
    usar()
    r = await m.calcular(Requisitos(obrigatorios=["Python", "Docker"]), FATOS)

    porta = {i.requisito: i.evidencia for i in r.obrigatorios}
    assert porta["Python"] == "habilidade: Python"
    assert "Copiloto" in porta["Docker"]


async def test_destaques_ordenam_os_projetos_pela_vaga():
    usar()
    r = await m.calcular(
        Requisitos(obrigatorios=["Python"], stack=["pandas", "scikit-learn"]), FATOS
    )
    # Vaga de ML: o projeto de ML vem primeiro.
    assert r.destaques[0] == "Churn Prediction"


async def test_vaga_sem_requisito_nao_da_score_falso():
    usar()
    r = await m.calcular(Requisitos(), FATOS)
    assert r.score == 0 and r.veredito == "fraco"


# ── O que a análise afirmava ou negava errado ─────────────────────


async def test_formacao_e_estudos_chegam_a_quem_julga():
    p = usar()
    p.gerar = _com_estudados(p, ["Noções de governança de TI"])
    fatos = replace(FATOS, estudos=Estudos(temas=["ITIL v4"]))
    r = await m.calcular(Requisitos(obrigatorios=[
        "Noções de governança de TI", "3 anos de experiência com ITIL v4",
    ]), fatos)
    assert "Formação:" in p.prompts[0] and "ITIL v4" in p.prompts[0]
    assert (r.obrigatorios[0].tenho, r.obrigatorios[0].como) == (True, "estudo")
    # Estudar não dá anos de prática.
    assert r.gaps == ["3 anos de experiência com ITIL v4"]


def _com_estudados(p, estudados):
    async def gerar(prompt, *, modelo, **_):
        p.prompts.append(prompt)
        return RespostaCrua(
            texto=json.dumps({"cobertos": [], "estudados": estudados}), modelo=modelo
        )
    return gerar


async def test_alternativas_da_vaga_nao_viram_falta():
    usar()
    r = await m.calcular(Requisitos(
        obrigatorios=["Python"],
        desejaveis=["Conhecimento em Python, Ruby ou Elixir", "Kubernetes em produção"],
        stack=["Ruby", "Elixir", "Kubernetes"],
    ), FATOS)
    assert "Ruby" not in r.gaps and "Elixir" not in r.gaps
    # Citado só nos diferenciais, continua diferencial.
    assert [i.requisito for i in r.obrigatorios] == ["Python"]


async def test_idioma_nao_se_prova_por_palavra_solta():
    usar()
    fatos = replace(FATOS, entidades=FATOS.entidades | {"ingles"})
    r = await m.calcular(Requisitos(obrigatorios=["Inglês avançado"]), fatos)
    assert r.gaps == ["Inglês avançado"]


# ── Erros vistos nas vagas da Fabrikam e da Contoso ───────────────


def _responde(p, **listas):
    async def gerar(prompt, *, modelo, **_):
        p.prompts.append(prompt)
        return RespostaCrua(texto=json.dumps({"cobertos": [], **listas}), modelo=modelo)
    p.gerar = gerar
    return p


async def test_stack_que_a_empresa_so_usa_nao_vira_exigencia():
    usar()
    r = await m.calcular(Requisitos(
        obrigatorios=["Experiência com APIs"], stack=["Flutter", "Python"]
    ), FATOS)
    assert {i.requisito for i in r.desejaveis} == {"Flutter", "Python"}
    assert [i.requisito for i in r.obrigatorios] == ["Experiência com APIs"]


async def test_nome_composto_nao_se_prova_pela_metade():
    usar()
    fatos = montar_fatos(PerfilMestre(nome="x", habilidades=[{"nome": "React"}, {"nome": "AWS"}]))
    r = await m.calcular(Requisitos(obrigatorios=["React Native", "AWS Glue", "React"]), fatos)
    assert r.gaps == ["React Native", "AWS Glue"]


async def test_saber_uma_das_alternativas_basta():
    usar()
    fatos = replace(FATOS, estudos=Estudos(notas=["frameworks tensorflow pytorch keras"]))
    r = await m.calcular(Requisitos(obrigatorios=[
        "TensorFlow e/ou PyTorch", "FastAPI ou Django", "Go ou Rust",
    ]), fatos)
    assert [(i.requisito, i.como) for i in r.obrigatorios if i.tenho] == [
        ("TensorFlow e/ou PyTorch", "estudo"), ("FastAPI ou Django", "perfil"),
    ]
    assert r.gaps == ["Go ou Rust"]


async def test_jeito_de_trabalhar_fica_fora_da_conta_e_projeto_vai_inteiro():
    p = _responde(usar(), comportamentais=["Trabalho colaborativo com o time"])
    fatos = montar_fatos(PerfilMestre(nome="x", projetos=[
        {"nome": "Fraude", "stack": ["Python"], "descricao": "Detecção de fraude: ETL e API"}
    ]))
    r = await m.calcular(Requisitos(obrigatorios=[
        "Trabalho colaborativo com o time", "Construção de pipelines ETL",
    ]), fatos)
    assert "Detecção de fraude: ETL e API" in p.prompts[0]
    assert [i.requisito for i in r.obrigatorios] == ["Construção de pipelines ETL"]
    assert r.gaps == ["Construção de pipelines ETL"]
