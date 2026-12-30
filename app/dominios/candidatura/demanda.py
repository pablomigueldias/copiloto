"""O que as vagas pedem: conhecimentos, projetos, e o que disso eu não tenho.

A análise guarda frases ("Conhecimento em Power BI", "Power BI", "Dashboards em
Power BI"). Contar frase parte o mesmo pedido em três; aqui cada frase cai num
**assunto**, e o assunto conta uma vez por vaga.

É contagem, sem LLM. O que nenhum assunto reconhece aparece com o próprio nome:
tecnologia nova entra sozinha, e falta desconhecida não some.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.dominios.candidatura import perfil
from app.dominios.candidatura.match import conheco_agora
from app.dominios.candidatura.modelos.vaga import Vaga
from app.dominios.candidatura.perfil import Fatos, PerfilAusente, normalizar


def _padrao(termos: str) -> re.Pattern[str]:
    return re.compile(rf"(?<![a-z0-9])(?:{termos})(?![a-z0-9])")


# Os termos são comparados com o texto de `normalizar()`: minúsculo, sem acento, e
# com sinônimo resolvido quando o item inteiro é um ("REST" chega como "api rest").
CONHECIMENTOS = {nome: _padrao(termos) for nome, termos in {
    "Python": r"python",
    "SQL e bancos relacionais": r"(?:t-|pl/)?sql|(?<!nao )relaciona(?:l|is)|sgbd|postgresql|mysql",
    "Bancos NoSQL": r"nosql|nao relaciona(?:l|is)|mongodb|dynamodb",
    "IA generativa e LLMs": r"llms?|ia generativa|generative ai|modelos de ia|openai(?: gpt)?|gpt|gemini",
    "RAG e bancos vetoriais": r"rag|embeddings?|pgvector|vetoria(?:l|is)|vector databases?",
    "Agentes de IA": r"agentes?|ai agents|multiagentes?|multi-agentes?|tool calling|function calling",
    "LangChain, LangGraph e CrewAI": r"langchain|langgraph|crewai|semantic kernel",
    "MCP e A2A": r"mcp|a2a",
    "Engenharia de prompts": r"prompts?|prompt engineering",
    "IA para programar (Claude Code, Cursor)": r"claude code|cursor|chatgpt|ia assistida",
    "Observabilidade e avaliação de LLM": r"langsmith|langfuse|guardrails|avaliacao de llms?|observabilidade",
    "Segurança e governança em IA": r"(?:seguranca|governanca|protecao de dados|privacidade)\b.*\bia",
    "Machine learning": r"machine learning|ml|ia/ml|scikit-learn|deep learning|redes neurais|preditiv[ao]s?|regressao logistica",
    "TensorFlow, PyTorch e JAX": r"tensorflow|pytorch|jax",
    "MLOps e modelos em produção": r"mlops|llmops|mlflow|weights biases|modelos em producao|sagemaker",
    "Estatística e experimentação": r"estatistic[ao]s?|probabilidade|experimentacao|cohort analysis",
    "Séries temporais": r"series temporais|forecasting|previsao de demanda",
    "Processamento de linguagem natural": r"nlp|linguagem natural",
    "Databricks e Spark": r"databricks|spark|pyspark",
    "Airflow e dbt": r"airflow|dbt",
    "Governança de dados": r"governanca(?: ou qualidade)? de dados|governanca regulatoria|catalogo de dados|catalogacao|metadados|data lineage|dama-dmbok|dcam",
    "Power BI e dashboards": r"power bi|dashboards?|visualizacao",
    "Excel e Pacote Office": r"excel|pacote office",
    "RPA (UiPath, Power Automate)": r"rpa|uipath|power automate|automation anywhere|blue prism",
    "APIs REST": r"apis?|rest|restful|apis? rest",
    "Swagger / OpenAPI": r"swagger|openapi",
    "Microsserviços": r"microsservicos?|microservices",
    "Mensageria": r"mensageria|rabbitmq|sqs|kafka",
    "Testes automatizados": r"pytest|testes?(?: (?:automatizados|unitarios|de software))?",
    "CI/CD e DevOps": r"ci/cd|cicd|devops|entrega continuas?",
    "Docker": r"docker|containers?",
    "Kubernetes": r"kubernetes",
    "Git": r"git|versionamento|code review",
    "AWS": r"aws|bedrock",
    "Serviços AWS (EC2, ECS, S3, SQS, Lambda…)": r"lambda|ec2|ecs|s3|rds|dynamodb|cloudwatch|sqs|codecommit|elastic beanstalk|sagemaker",
    "Azure": r"azure",
    "Google Cloud": r"google cloud|gcp|vertex ai",
    "IBM Watson": r"watson|watsonx[a-z. ]*",
    "React": r"react(?! native)|react\.js",
    "Metodologias ágeis": r"ageis|agile|scrum|kanban",
    "Inglês": r"ingles",
    "Espanhol": r"espanhol",
}.items()}

# (tipo de projeto, o que na vaga pede por ele, o que num projeto meu o comprova).
PROJETOS = [(nome, _padrao(pede), _padrao(prova)) for nome, pede, prova in (
    ("Agente de IA que usa ferramentas", r"agentes?|multiagentes?|multi-agentes?|ai agents|tool calling|mcp", r"agentes?|multiagentes?|mcp"),
    ("Aplicação com LLM integrado", r"llms?|ia generativa|openai", r"llms?|claude|bedrock|openai|gemini"),
    ("RAG sobre documentos", r"rag|embeddings?|vetoria(?:l|is)", r"rag|pgvector|embeddings?"),
    ("Chatbot ou atendimento automático", r"chatbots?|assistentes? virtua(?:l|is)|conversaciona(?:l|is)|atendimento automatizado|whatsapp", r"chatbots?|assistentes? virtua(?:l|is)|whatsapp"),
    ("API em Python", r"apis?|api rest|fastapi|django|flask", r"fastapi|django|flask"),
    ("Aplicação web com front-end", r"front-end|frontend|react(?:\.js)?|angular|vue(?:\.js)?|full ?stack", r"react|nextjs|next\.js|angular|vue"),
    ("Modelo preditivo", r"preditiv[ao]s?|machine learning|churn|score|scikit-learn", r"churn|fraude|scikit-learn|xgboost"),
    ("Previsão de demanda (série temporal)", r"series temporais|forecasting|previsao de demanda", r"series temporais|forecasting|previsao de demanda"),
    ("Recomendação ou segmentação de clientes", r"recomendacao|segmentacao", r"recomendacao|segmentacao"),
    ("Modelo em produção, com monitoramento", r"mlops|llmops|mlflow|modelos em producao|monitoramento de (?:modelos|solucoes)", r"mlops|mlflow|modelo em producao"),
    ("Análise de texto (NLP)", r"nlp|processamento de linguagem natural|conversaciona(?:l|is)", r"spacy|nlp|sentimento"),
    ("Pipeline de dados", r"databricks|py?spark|airflow|dbt|etl|engenharia de dados|grandes volumes de dados", r"databricks|py?spark|airflow|dbt|etl"),
    ("Dashboard de indicadores", r"dashboards?|power bi|visualizacao de dados", r"dashboards?|power bi|streamlit"),
    ("Automação de processos (RPA, n8n)", r"rpa|uipath|power automate|automac(?:ao|oes)", r"rpa|uipath|power automate|n8n"),
    ("Governança e qualidade de dados", r"governanca de dados|qualidade de dados|catalogo de dados|data lineage", r"governanca de dados|qualidade de dados|data lineage"),
    ("Microsserviços na nuvem", r"microsservicos?|kubernetes|google cloud run|azure functions|mensageria", r"microsservicos?|kubernetes|cloud run|azure functions"),
)]

# Falta que não é conhecimento: morar perto, estar matriculado, ter anos de casa.
_NAO_E_CONHECIMENTO = _padrao(
    r"residir|matricula|cursando|graduacao|pos-graduacao|formacao|superior|mestrado|doutorado|"
    r"disponibilidade|interesse|anos?|pleno(?:/senior)?|senior"
)


@dataclass(slots=True)
class Pedido:
    """Um assunto (ou tipo de projeto) e em quantas vagas ele aparece."""

    nome: str
    vezes: int
    das_vagas: int
    tenho: bool
    # Projeto: os meus que comprovam. Conhecimento: os termos que me faltaram.
    detalhes: list[str] = field(default_factory=list)


@dataclass(slots=True)
class Demanda:
    vagas: int = 0
    mercado: list[Pedido] = field(default_factory=list)
    projetos: list[Pedido] = field(default_factory=list)
    faltam: list[Pedido] = field(default_factory=list)


def _itens(vaga: Vaga) -> list[tuple[str, bool]]:
    """`(requisito, tenho)` do match: já inclui a stack e exclui o comportamental."""
    m = vaga.match_json or {}
    return [
        (str(i["requisito"]), bool(i.get("tenho")))
        for i in [*(m.get("obrigatorios") or []), *(m.get("desejaveis") or [])]
        if i.get("requisito")
    ]


def _assuntos(requisito: str, stack: dict[str, str]) -> list[str]:
    n = normalizar(requisito)
    achados = [nome for nome, p in CONHECIMENTOS.items() if p.search(n)]
    return achados or [nome for t, nome in stack.items() if _padrao(re.escape(t)).search(n)]


def montar(vagas: list[Vaga], fatos: Fatos | None) -> Demanda:
    total = len(vagas)
    # Tecnologia que nenhum assunto cobre vira assunto com o próprio nome.
    stack: dict[str, str] = {}
    for v in vagas:
        for t in (v.analise_json or {}).get("stack") or []:
            n = normalizar(t)
            if n and not any(p.search(n) for p in CONHECIMENTOS.values()):
                stack.setdefault(n, str(t))

    vezes: dict[str, int] = {}
    # Itens que o match deu como meus, menos os que deu como falta.
    saldo: dict[str, int] = {}
    faltas: dict[str, dict[str, str]] = {}
    for v in vagas:
        na_vaga: set[str] = set()
        for requisito, tenho in _itens(v):
            assuntos = _assuntos(requisito, stack)
            if not assuntos and not tenho and not _NAO_E_CONHECIMENTO.search(normalizar(requisito)):
                assuntos = [requisito]
            for a in assuntos:
                na_vaga.add(a)
                saldo[a] = saldo.get(a, 0) + (1 if tenho else -1)
                if not tenho:
                    faltas.setdefault(a, {}).setdefault(normalizar(requisito), requisito)
        for a in na_vaga:
            vezes[a] = vezes.get(a, 0) + 1

    def pedido(nome: str, n: int, tenho: bool, detalhes: list[str]) -> Pedido:
        return Pedido(nome, n, round(100 * n / total), tenho, detalhes)

    mercado = [
        pedido(
            a, n,
            # O perfil de hoje vale mais que a análise antiga: o que eu aprendi
            # depois sai da lista sem precisar reanalisar a vaga.
            tenho=bool(fatos and conheco_agora(fatos, a))
            or saldo[a] > 0,
            detalhes=list(faltas.get(a, {}).values()),
        )
        for a, n in vezes.items()
    ]
    mercado.sort(key=lambda p: (-p.vezes, p.nome.lower()))

    projetos = []
    meus = [
        (p.get("nome") or "", normalizar(" ".join([p.get("nome") or "", p.get("descricao") or "", *(p.get("stack") or [])])))
        for p in (fatos.projetos if fatos else [])
    ]
    for nome, pede, prova in PROJETOS:
        n = sum(
            any(pede.search(normalizar(t)) for t in [*(r for r, _ in _itens(v)), (v.analise_json or {}).get("resumo")])
            for v in vagas
        )
        if n:
            provas = [meu for meu, texto in meus if prova.search(texto)]
            projetos.append(pedido(nome, n, bool(provas), provas))
    projetos.sort(key=lambda p: (-p.vezes, p.nome))

    return Demanda(total, mercado, projetos, [p for p in mercado if not p.tenho])


async def calcular(session: AsyncSession) -> Demanda:
    vagas = (await session.scalars(select(Vaga).where(Vaga.match_json.is_not(None)))).all()
    try:
        fatos = await perfil.carregar(session)
    except PerfilAusente:
        fatos = None
    return montar(list(vagas), fatos)
