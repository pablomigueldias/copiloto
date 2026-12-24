"""A geração: dois pedidos ao LLM e a limpeza do que voltou."""
from __future__ import annotations

import re

from app.core.llm import gateway
from app.core.llm.tipos import LLMErro
from app.core.logger import get_logger
from app.dominios.candidatura import ats
from app.dominios.candidatura.curriculo.avisos import _avisos_de_ats
from app.dominios.candidatura.curriculo.certificacoes import _selecionar_certificacoes
from app.dominios.candidatura.curriculo.competencias import (
    _competencias_limpas,
    _pedido_pela_vaga,
    _sem_categoria_orfa,
)
from app.dominios.candidatura.curriculo.entradas import (
    MAX_PROJETOS,
    _com_periodo,
    _experiencias_limpas,
    _projetos_limpos,
)
from app.dominios.candidatura.curriculo.modelo import Curriculo
from app.dominios.candidatura.curriculo.verificacao import verificar
from app.dominios.candidatura.extrator import Requisitos
from app.dominios.candidatura.match import Match
from app.dominios.candidatura.perfil import Fatos, normalizar
from app.dominios.candidatura.pessoa import primeira_pessoa, tem_terceira_pessoa

logger = get_logger()
# Duas chamadas, não uma: pedidas as quatro estruturas de uma vez, modelo pequeno
# atende as duas primeiras e para. Duas tarefas delimitadas valem mais que uma
# que cai no fallback.

SCHEMA_TOPO = {
    "type": "object",
    "required": ["resumo", "competencias"],
    "properties": {
        "resumo": {"type": "string"},
        "competencias": {"type": "array"},
    },
}
SCHEMA_BULLETS = {
    "type": "object",
    "required": ["projetos"],
    "properties": {
        "experiencias": {"type": "array"},
        "projetos": {"type": "array"},
    },
}
_CABECALHO = """\
Você adapta o currículo do Pablo para uma vaga. Responda só com JSON.

REGRA ABSOLUTA: use SOMENTE o que está no perfil abaixo. Não acrescente
tecnologia, empresa, número ou resultado que não esteja escrito ali. Se a vaga
pede algo que o perfil não tem, ignore — não invente.

ESPELHE OS TERMOS DA VAGA quando o perfil sustentar: se a vaga escreve
"React.js", escreva "React.js" e não "React"; se ela diz "APIs REST", use
"APIs REST". O filtro ranqueia por casamento exato de palavra. Espelhar o termo
de algo que você tem NÃO é inventar. Nunca crie seção de palavras-chave.

VOZ: quem escreve é o Pablo, sobre o Pablo. PRIMEIRA PESSOA do singular,
sempre — "Desenvolvi", "Implementei", "Reduzi", "Construo", "Tenho". NUNCA
terceira pessoa: "desenvolveu", "implementou", "possui", "o candidato".
Não escreva o pronome "eu"; a conjugação já diz quem é.

PERFIL (a única verdade disponível):
{perfil}

VAGA:
{vaga}
"""
PROMPT_TOPO = _CABECALHO + """
Produza EXATAMENTE este JSON, com as duas chaves:

{{
  "resumo": "<2 ou 3 frases, NA PRIMEIRA PESSOA, ligando o que eu já fiz ao que
              esta vaga pede. Comece pelo que eu faço ('Desenvolvo...',
              'Trabalho com...'), não por 'Experiência em' nem 'Possui'.
              Sem escrever o pronome 'eu', sem adjetivo de venda,
              sem frase de efeito>",
  "competencias": [
    {{"categoria": "<uma das categorias da lista abaixo>",
      "itens": ["<habilidades DO PERFIL>"]}}
  ]
}}

O RESUMO É LIDO COLADO NO TÍTULO DO ANÚNCIO, que aparece impresso logo acima
dele. Duas consequências:

1. A primeira frase tem que responder àquele título. Se o anúncio diz
   "Engenheiro de Dados - IA/ML", abrir com "Desenvolvedor com foco em Python e
   FastAPI" faz as duas linhas discordarem na hora — o recrutador lê as duas
   juntas. Não copie o título como rótulo; escreva o que eu faço que É aquilo.
2. Os NOMES PRÓPRIOS de tecnologia que a vaga pede e o perfil sustenta
   (AWS Bedrock, AWS Step Functions, pgvector…) vão no resumo. São os termos
   mais raros do documento e esta é a posição de maior peso da página; deixá-los
   só lá embaixo é jogar fora o lugar onde eles valem mais.

CATEGORIAS PERMITIDAS, exatamente com estes nomes e nenhum outro:
IA e Machine Learning; Dados e Pipelines; Linguagens; Frameworks e Arquitetura;
DevOps e Infraestrutura; Testes, Qualidade e Processo; Ferramentas.

Um rótulo que mistura categorias ("Agentes e Aplicações" com Next.js, Docker e
Playwright dentro) faz a triagem por skills classificar os três errado. Ponha
primeiro os grupos que a vaga mais pede.

JSON:"""
PROMPT_BULLETS = _CABECALHO + """
Produza EXATAMENTE este JSON, com as duas chaves:

{{
  "experiencias": [
    {{"empresa": "<nome exato do perfil>",
      "bullets": ["<2 ou 3 realizações. Comece com verbo na PRIMEIRA PESSOA do
                   passado: 'Administrei', 'Implementei', 'Reduzi'. Jamais
                   'Administrou', 'Implementou', 'Reduziu'>"]}}
  ],
  "projetos": [
    {{"nome": "<nome exato do perfil>",
      "bullets": ["<2 ou 3 linhas do que EU construí e com quê, também na
                   primeira pessoa: 'Construí', 'Integrei', 'Obtive'>"]}}
  ]
}}

Escreva bullets para TODAS as experiências do perfil e para os 3 projetos mais
relevantes. Em cada projeto, o PRIMEIRO bullet é o que mais toca o que a vaga
pede — se o projeto faz ingestão e indexação de documentos e a vaga fala de
pipelines de dados, é isso que abre, não a arquitetura interna. Escreva os 3
bullets; parar em 2 é jogar fora uma linha que já está paga. Se um projeto tem resultado medido no perfil, o número aparece num
bullet — é a informação mais valiosa da página.

Cada bullet diz uma coisa NOVA. Não repita em bullet o que já está na linha de
stack do projeto: "Utilizei FastAPI, SQLAlchemy e PostgreSQL" não é realização,
é a stack escrita duas vezes. Prefira o que o sistema faz, para quem, e o
resultado.

Todos os bullets da MESMA entrada ficam no mesmo tempo verbal — passado.
Misturar "Administrei" com "Mantenho" na mesma experiência é erro de revisão, e
é a primeira coisa que um recrutador nota.

JSON:"""


def perfil_para_prompt(fatos: Fatos, destaques: list[str]) -> str:
    """O perfil, com os projetos mais aderentes primeiro."""
    ordem = {nome: i for i, nome in enumerate(destaques)}
    projetos = sorted(fatos.projetos, key=lambda p: ordem.get(p.get("nome", ""), len(ordem)))

    linhas = [f"Habilidades: {', '.join(h.get('nome', '') for h in fatos.habilidades)}", ""]
    for p in projetos[: MAX_PROJETOS + 2]:
        linhas.append(f"PROJETO {p.get('nome')}")
        linhas.append(f"  o que é: {p.get('descricao', '')}")
        linhas.append(f"  stack: {', '.join(p.get('stack') or [])}")
        if p.get("prova"):
            linhas.append(f"  resultado medido: {p['prova']}")
    for e in fatos.experiencias:
        linhas.append(f"EXPERIÊNCIA {e.get('cargo')} na {e.get('empresa')} ({e.get('periodo')})")
        linhas.append(f"  {e.get('descricao', '')}")
    return "\n".join(linhas)


async def _chamar(prompt: str, schema: dict, etapa: str) -> dict:
    """Uma etapa do currículo. Falhar aqui degrada a seção, não o documento."""
    try:
        r = await gateway.gerar(
            prompt,
            tarefa="redigir",
            agente=f"candidatura.curriculo.{etapa}",
            json_schema=schema,
            temperatura=0.4,
        )
        return r.json or {}
    except LLMErro as e:
        logger.warning(f"Currículo/{etapa} sem LLM ({type(e).__name__}); cai para o perfil")
        return {}
_NIVEIS = r"(?:j[uú]nior|jr\.?|pleno|pl\.?|s[eê]nior|sr\.?)"
_VARIOS_NIVEIS = re.compile(rf"\b{_NIVEIS}(?:\s*(?:,|/|\be\b|\bou\b)\s*{_NIVEIS})+", re.I)
_NOME_DO_NIVEL = {"junior": "Júnior", "pleno": "Pleno", "senior": "Sênior", "estagio": "Estágio"}

_CARGO = re.compile(
    r"\b(desenvolvedor|dev\b|developer|program|engenh|engineer|analista|analyst|cientista|scientist|arquitet|architect|"
    r"especialista|specialist|consultor|consultant|tecnic|estagi|intern\b|trainee|assistente|auxiliar|administrador|"
    r"lider|lead\b|coordenador|supervisor|gerente|manager|gestor|diretor|head\b|product owner|scrum master|"
    r"pesquisador|professor|instrutor|designer|tester|suporte)"
)


def titulo_de_um_nivel(titulo: str | None, senioridade: str | None) -> str:
    """"Cientista de Dados Júnior, Pleno e Sênior" → "Cientista de Dados Júnior".

    O título continua o do anúncio, mas o currículo é de uma pessoa, com um nível: sem o
    "(a)", sem parêntese aberto e com um cargo ("Agentes de IA" é o assunto da vaga).
    """
    titulo = re.sub(r"\s*\((?:o/)?as?\)|(?<=or|ro)/a\b", "", str(titulo or ""), flags=re.I).strip()
    if titulo.rfind("(") > titulo.rfind(")"):  # o anúncio foi copiado pela metade
        titulo = f"{titulo})" if titulo[-1] != "(" else titulo[:-1].strip()
    if titulo and not _CARGO.search(normalizar(titulo)):
        titulo = f"Desenvolvedor - {titulo}"
    m = _VARIOS_NIVEIS.search(titulo)
    if not m:
        return titulo
    nivel = _NOME_DO_NIVEL.get(normalizar(senioridade or ""))
    if not nivel:
        nivel = re.match(_NIVEIS, m[0], re.I)[0]
    return re.sub(r"\s+", " ", titulo[: m.start()] + nivel + titulo[m.end():]).strip()


async def gerar(
    *,
    fatos: Fatos,
    requisitos: Requisitos,
    match: Match,
    titulo_vaga: str,
    descricao_vaga: str,
    empresa_vaga: str | None = None,

) -> Curriculo:
    """Gera o currículo adaptado e derruba o que o modelo inventou."""
    vaga = (
        f"{titulo_vaga}" + (f" — {empresa_vaga}" if empresa_vaga else "") + "\n"
        f"Requisitos: {', '.join(requisitos.obrigatorios) or '—'}\n"
        f"Desejáveis: {', '.join(requisitos.desejaveis) or '—'}\n"
        f"Stack (use estes termos exatos quando o perfil sustentar): "
        f"{', '.join(requisitos.stack) or '—'}\n"
        f"O que a pessoa vai fazer: {requisitos.resumo or '—'}"
    )
    contexto = {"perfil": perfil_para_prompt(fatos, match.destaques), "vaga": vaga}

    # O nome da empresa da vaga é verdade, só não está no perfil.
    extras = frozenset({normalizar(empresa_vaga)} if empresa_vaga else set())

    curriculo = Curriculo(
        # O título é o do anúncio, com as palavras dele — não o que o modelo acha
        # que o cargo é. "Desenvolvedor de IA" e "Engenheiro de IA" são a mesma
        # vaga para mim e strings diferentes para o filtro, e quem decide qual
        # das duas ranqueia é quem escreveu o anúncio.
        titulo=titulo_de_um_nivel(titulo_vaga, requisitos.senioridade)[:120],
        formacao=[_com_periodo(f) for f in fatos.perfil.formacao or []],
        certificacoes=_selecionar_certificacoes(fatos, requisitos, titulo=titulo_vaga or ""),
    )

    topo = await _chamar(PROMPT_TOPO.format(**contexto), SCHEMA_TOPO, "topo")
    bullets = await _chamar(
        PROMPT_BULLETS.format(**contexto), SCHEMA_BULLETS, "bullets"
    )

    curriculo.resumo = _resumo_limpo(topo.get("resumo"), fatos, curriculo, extras)
    curriculo.competencias = _competencias_limpas(topo.get("competencias"), fatos, requisitos)
    curriculo.experiencias = _experiencias_limpas(
        bullets.get("experiencias"), fatos, curriculo, extras
    )
    curriculo.projetos = _projetos_limpos(bullets.get("projetos"), fatos, curriculo, extras)
    # Depois dos bullets, e não junto das competências: a regra da categoria
    # órfã só é segura se souber o que o resto do documento já diz, e o resto
    # do documento só existe agora.
    curriculo.competencias = _sem_categoria_orfa(
        curriculo.competencias,
        _pedido_pela_vaga(requisitos),
        _texto_de_apoio(curriculo),
    )
    curriculo.avisos = _avisos_de_ats(fatos, curriculo, requisitos)
    _expandir_siglas(curriculo)

    if curriculo.rejeitados:
        logger.warning(
            f"Anti-alucinação derrubou {len(curriculo.rejeitados)}: "
            f"{', '.join(curriculo.rejeitados[:5])}"
        )
    return curriculo


def _expandir_siglas(curriculo: Curriculo) -> None:
    """Escreve o extenso de cada sigla na primeira vez que ela aparece.

    Na ORDEM EM QUE O DOCUMENTO É IMPRESSO — resumo, experiência, projetos. Um
    ATS não semântico procura a string "Retrieval-Augmented Generation" e não
    acha "RAG"; um semântico casa os dois. Escrever as duas formas atende os
    dois, e o custo é uma linha mais longa no resumo.

    Uma vez cada, e no topo: repetir o extenso em todo bullet é exatamente o
    padrão de repetição que os sistemas de 2026 marcam como manipulação.

    **Competência fica de fora.** Ali o item não é prosa, é um termo — e
    "Ollama / LLM (Large Language Model) local" parte o termo no meio,
    destruindo o casamento exato que é a razão de a seção existir. O extenso
    entra no resumo, que o parser lê do mesmo jeito.
    """
    expandir = ats.expansor()
    curriculo.resumo = expandir(curriculo.resumo)
    for entrada in curriculo.experiencias + curriculo.projetos:
        entrada["bullets"] = [expandir(b) for b in entrada.get("bullets") or []]


def _resumo_limpo(bruto, fatos: Fatos, curriculo: Curriculo, extras: frozenset[str]) -> str:
    texto = str(bruto or "").strip()
    if not texto:
        return fatos.perfil.resumo or ""
    inventada = verificar(texto, fatos, extras=extras)
    if inventada:
        # Resumo é o topo da página: com fato falso ali, o documento inteiro
        # fica suspeito. Cai para o resumo do próprio perfil.
        curriculo.rejeitados.append(f"resumo (citou {inventada})")
        return fatos.perfil.resumo or ""

    texto = primeira_pessoa(texto)
    if tem_terceira_pessoa(texto):
        # O resumo é prosa, não bullet: aqui a 3ª pessoa pode estar no meio da
        # frase, onde a conversão não entra. O resumo do perfil já está na voz
        # certa e foi escrito pelo Pablo — é melhor que um remendo.
        curriculo.rejeitados.append("resumo (3ª pessoa)")
        return fatos.perfil.resumo or ""
    return texto


def _texto_de_apoio(c: Curriculo) -> str:
    """Tudo que o currículo diz FORA da seção de competências.

    É contra isto que a categoria órfã é conferida: se o termo já está num
    bullet, tirá-lo da lista de competências não custa a palavra-chave.
    """
    partes = [c.resumo]
    for entrada in (*c.experiencias, *c.projetos):
        partes += entrada.get("bullets") or []
        partes += [entrada.get("empresa", ""), entrada.get("nome", "")]
        partes += entrada.get("stack") or []
    return " ".join(str(p) for p in partes if p)
