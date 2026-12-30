"""Vaga × Perfil Mestre: o que eu tenho, o que falta, quanto bate.

O teste *isso é regra ou julgamento?*, aplicado item a item:

| Pergunta | Quem responde |
|---|---|
| "Python" está no perfil? | **código** (comparação normalizada, com sinônimos) |
| "3+ anos com Python" está coberto? | **código** — contém "python" |
| "vivência com arquitetura de dados" está coberto? | **LLM** — é julgamento sobre linguagem |

O código resolve a maioria e é de graça. O que sobra vai numa **única** chamada
de LLM, classificando tudo de uma vez — não uma chamada por requisito.

Quando o LLM não responde (Claude fora, JSON inválido), o item vira **falta**.
Conservador de propósito: alegar competência que não dá para provar é o erro
caro; deixar de alegar uma que eu tenho é só um currículo mais modesto.
"""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field

from app.core.llm import gateway
from app.core.llm.tipos import LLMErro
from app.core.logger import get_logger
from app.dominios.candidatura.extrator import Requisitos
from app.dominios.candidatura.perfil import Fatos, normalizar

logger = get_logger()

# Obrigatório é o que reprova; desejável é o que desempata.
PESO_OBRIGATORIO = 0.75
PESO_DESEJAVEL = 0.25

SCHEMA = {
    "type": "object",
    "required": ["cobertos"],
    "properties": {
        "cobertos": {"type": "array"},
        "estudados": {"type": "array"},
        "comportamentais": {"type": "array"},
    },
}

PROMPT = """\
Abaixo está o que uma pessoa sabe fazer, e uma lista de requisitos de vaga.
Diga quais requisitos o perfil cobre. Responda só com JSON.

O QUE A PESSOA TEM:
{perfil}

O QUE ELA ESTUDOU EM CURSOS (sem prática profissional):
{estudos}

REQUISITOS A AVALIAR:
{requisitos}

Regras:
- "cobertos": lista com o texto EXATO dos requisitos que o perfil cobre.
- Cobre = o perfil tem a competência, mesmo com outro nome.
- NÃO cobre = precisa de ferramenta, área ou tempo de experiência que não
  aparece no perfil. Na dúvida, não cubra.
- Idioma só é coberto se o perfil disser o idioma e o nível.
- Curso de tecnólogo concluído é ensino superior completo.
- "estudados": os que ela não cobre pelo que tem, mas o tema está no que ela
  estudou. Só vale para requisito de conhecimento, noção, familiaridade ou
  formação no tema. Se ele pede experiência ou anos de prática, não entra.
- "comportamentais": os que são jeito de trabalhar, e não competência técnica
  (colaborar com o time, comunicação, perfil analítico, proatividade). Esses não
  se provam no currículo e ficam fora da conta.
- Não invente requisito que não está na lista.

JSON:"""


@dataclass(slots=True)
class Item:
    requisito: str
    tenho: bool
    como: str | None = None      # 'perfil' | 'llm' | 'estudo'
    evidencia: str | None = None  # o item do perfil que sustenta


@dataclass(slots=True)
class Match:
    score: int = 0
    obrigatorios: list[Item] = field(default_factory=list)
    desejaveis: list[Item] = field(default_factory=list)
    gaps: list[str] = field(default_factory=list)
    destaques: list[str] = field(default_factory=list)  # projetos mais aderentes

    @property
    def veredito(self) -> str:
        if self.score >= 70:
            return "forte"
        if self.score >= 45:
            return "vale tentar"
        return "fraco"

    def como_json(self) -> dict:
        return {
            "score": self.score,
            "veredito": self.veredito,
            "obrigatorios": [asdict(i) for i in self.obrigatorios],
            "desejaveis": [asdict(i) for i in self.desejaveis],
            "gaps": self.gaps,
            "destaques": self.destaques,
        }


# Idioma é nível, e nível não se prova por a palavra aparecer numa descrição:
# "documentação em inglês" virava "inglês avançado: tenho".
_IDIOMAS = {"ingles", "espanhol", "frances", "alemao", "english", "spanish"}


def _sei_pelo_perfil(fatos: Fatos, requisito: str) -> tuple[bool, str | None]:
    """Só o que dá para apontar no perfil. O resto é julgamento, e vai ao modelo.

    `conheco()` sozinho é largo demais aqui: ele existe para não acusar bullet
    honesto, e por isso aceita palavra solta ("desenvolvimento") como prova.
    """
    n = normalizar(requisito)
    if _IDIOMAS & set(n.split()) or not fatos.conheco(requisito):
        return False, None
    # Nome curto de produto tem que bater inteiro: "React Native" não é React,
    # nem "AWS Glue" é AWS. Frase longa ("Python para dados") continua livre.
    if _e_nome_de_produto(n) and n not in fatos.entidades:
        return False, None
    evidencia = _evidencia(fatos, requisito)
    return evidencia is not None or n in fatos.entidades, evidencia


def conheco_agora(fatos: Fatos, termo: str) -> bool:
    """O perfil de hoje, ou o que eu estudei, cobre este termo? Só código, sem LLM."""
    return _sei_pelo_perfil(fatos, termo)[0] or fatos.estudos.nota_sobre(termo) is not None


def _e_nome_de_produto(n: str) -> bool:
    palavras = n.split()
    return 1 < len(palavras) <= 3 and not (
        {"e", "ou", "and", "or", "para", "com", "de", "em"} & set(palavras) or "," in n
    )


def _alternativas(requisito: str) -> list[str]:
    """"TensorFlow e/ou PyTorch" → as duas. Barra solta fica: CI/CD é um termo só."""
    partes = re.split(r"\s+(?:e/ou|ou|or)\s+|\s*,\s*", requisito)
    return [p.strip() for p in partes if p.strip()] if len(partes) > 1 else []


def _pede_pratica(requisito: str) -> bool:
    """"3 anos com X" e "experiência em X" não se cobrem estudando."""
    return bool(re.search(r"\b(anos?|experiencia|vivencia|experience|years?)\b", normalizar(requisito)))


def _aparece(termo: str, texto: str) -> bool:
    """Palavra inteira: "render" não está em "aprender", nem "git" em "digital"."""
    return bool(
        termo and re.search(rf"(?<![a-z0-9]){re.escape(termo)}(?![a-z0-9])", texto)
    )


def _evidencia(fatos: Fatos, requisito: str) -> str | None:
    """Qual item do perfil sustenta este requisito — para eu poder conferir."""
    n = normalizar(requisito)
    for h in fatos.habilidades:
        alvo = normalizar(h.get("nome", ""))
        if _aparece(alvo, n):
            return f"habilidade: {h.get('nome')}"
    for p in fatos.projetos:
        for t in p.get("stack") or []:
            if _aparece(normalizar(t), n):
                return f"projeto {p.get('nome')} ({t})"
    for c in fatos.certificacoes:
        if _aparece(normalizar(c.get("nome", "")), n):
            return f"certificação: {c.get('nome')}"
    return None


def _resumo_do_perfil(fatos: Fatos) -> str:
    """O perfil comprimido para caber no prompt sem virar 4 mil tokens."""
    hab = ", ".join(h.get("nome", "") for h in fatos.habilidades)
    proj = "; ".join(
        # A descrição entra: é nela que está "ETL", "API de predição"… Só com o
        # nome e a stack, "pipelines ETL" saía como falta de quem fez um.
        f"{p.get('nome')} ({', '.join((p.get('stack') or [])[:8])}): "
        f"{(p.get('descricao') or '')[:220]}"
        for p in fatos.projetos
    )
    exp = "; ".join(
        f"{e.get('cargo')} na {e.get('empresa')} ({e.get('periodo')}): {e.get('descricao') or ''}"
        for e in fatos.experiencias
    )
    cert = ", ".join(c.get("nome", "") for c in fatos.certificacoes[:15])
    # Sem isto, "ensino superior completo" saía como falta de quem é formado.
    form = "; ".join(
        f"{f.get('curso')} na {f.get('instituicao')} ({f.get('periodo')})"
        for f in fatos.perfil.formacao or []
    )
    return (
        f"Formação: {form or 'não informada'}\nHabilidades: {hab}\nProjetos: {proj}\nExperiência: {exp}\nCertificações: {cert}"
    )


async def _classificar_restantes(fatos: Fatos, pendentes: list[str]) -> dict[str, str]:
    """Uma chamada só para tudo que o código não resolveu: `{requisito: como}`."""
    if not pendentes:
        return {}

    try:
        r = await gateway.gerar(
            PROMPT.format(
                perfil=_resumo_do_perfil(fatos),
                estudos=", ".join(fatos.estudos.temas[:60]) or "nada registrado",
                requisitos=json.dumps(pendentes, ensure_ascii=False, indent=1),
            ),
            tarefa="classificar",
            agente="candidatura.match",
            json_schema=SCHEMA,
        )
    except LLMErro as e:
        # Sem julgamento disponível, tudo vira gap: modéstia custa menos que
        # alegar o que não dá para provar numa entrevista técnica.
        logger.warning(f"Match sem LLM ({type(e).__name__}); pendentes viram gap")
        return {}

    def lista(chave: str) -> set[str]:
        return {normalizar(c) for c in (r.json or {}).get(chave) or [] if isinstance(c, str)}

    cobertos, estudados = lista("cobertos"), lista("estudados")
    comportamentais = lista("comportamentais")
    # O modelo às vezes devolve requisito que não estava na lista.
    saida = {
        p: "llm" if normalizar(p) in cobertos else "estudo"
        for p in pendentes
        if normalizar(p) in cobertos | estudados
    }
    saida |= {
        p: "comportamental" for p in pendentes
        if normalizar(p) in comportamentais and p not in saida
    }
    return saida


def _uma_alternativa(fatos: Fatos, requisito: str) -> tuple[str, str] | None:
    """Quando a vaga aceita uma de várias, saber uma basta."""
    if _pede_pratica(requisito) and not re.search(r"\b(e/ou|ou|or)\b", normalizar(requisito)):
        return None
    for parte in _alternativas(requisito):
        tenho, evidencia = _sei_pelo_perfil(fatos, parte)
        if tenho:
            return "perfil", evidencia or f"habilidade: {parte}"
        if not _pede_pratica(requisito) and (nota := fatos.estudos.nota_sobre(parte)):
            return "estudo", f"Second Brain: {nota}"
    return None


async def calcular(requisitos: Requisitos, fatos: Fatos) -> Match:
    """Cruza os requisitos com o perfil e devolve score, evidências e gaps."""
    todos = [(r, True) for r in requisitos.obrigatorios] + [
        (r, False) for r in requisitos.desejaveis
    ]
    # A stack citada na vaga também é requisito, mesmo sem estar nas listas.
    ja_ditos = {normalizar(r) for r, _ in todos}
    for t in requisitos.stack:
        n = normalizar(t)
        if n in ja_ditos:
            continue
        donos = [(normalizar(r), o) for r, o in todos if _aparece(n, normalizar(r))]
        # "React, Angular ou Vue": saber um cobre o pedido, e a frase inteira já
        # está na lista. Cobrar os outros dois era inventar falta.
        if any(" ou " in r or " or " in r for r, _ in donos):
            continue
        # Citada só entre os diferenciais, continua sendo diferencial. E a que
        # não aparece em requisito nenhum também: costuma ser "nós usamos Node,
        # Flutter… você não precisa conhecer", e cobrar seria inventar falta.
        todos.append((t, bool(donos) and any(o for _, o in donos)))
        ja_ditos.add(n)

    itens: list[tuple[Item, bool]] = []
    pendentes: list[str] = []
    for requisito, obrigatorio in todos:
        tenho, evidencia = _sei_pelo_perfil(fatos, requisito)
        if tenho:
            itens.append(
                (
                    Item(
                        requisito=requisito,
                        tenho=True,
                        como="perfil",
                        evidencia=evidencia,
                    ),
                    obrigatorio,
                )
            )
        elif not _pede_pratica(requisito) and (
            nota := fatos.estudos.nota_sobre(requisito)
        ):
            itens.append((Item(requisito, True, "estudo", f"Second Brain: {nota}"), obrigatorio))
        elif (alt := _uma_alternativa(fatos, requisito)) is not None:
            itens.append((Item(requisito, True, alt[0], alt[1]), obrigatorio))
        else:
            pendentes.append(requisito)

    cobertos = await _classificar_restantes(fatos, pendentes)
    for requisito in pendentes:
        if cobertos.get(requisito) == "comportamental":
            logger.info(f"Fora da conta (comportamental): {requisito}")
            continue
        obrigatorio = next(o for r, o in todos if r == requisito)
        itens.append(
            (
                Item(
                    requisito=requisito,
                    tenho=requisito in cobertos,
                    como=cobertos.get(requisito, "llm"),
                    evidencia="Second Brain: estudei em curso"
                    if cobertos.get(requisito) == "estudo" else None,
                ),
                obrigatorio,
            )
        )

    match = Match(
        obrigatorios=[i for i, o in itens if o],
        desejaveis=[i for i, o in itens if not o],
        gaps=[i.requisito for i, _ in itens if not i.tenho],
    )
    match.score = _score(match)
    match.destaques = _destaques(fatos, requisitos)
    logger.info(f"Match {match.score}/100 ({match.veredito}) · {len(match.gaps)} gaps")
    return match


def _score(match: Match) -> int:
    def taxa(itens: list[Item]) -> float | None:
        return sum(i.tenho for i in itens) / len(itens) if itens else None

    obr, des = taxa(match.obrigatorios), taxa(match.desejaveis)
    if obr is None and des is None:
        return 0
    if des is None:
        return round(obr * 100)
    if obr is None:
        return round(des * 100)
    return round((obr * PESO_OBRIGATORIO + des * PESO_DESEJAVEL) * 100)


def _destaques(fatos: Fatos, requisitos: Requisitos) -> list[str]:
    """Os projetos que mais tocam a stack da vaga — o que o currículo põe no topo."""
    pedido = {normalizar(t) for t in requisitos.stack}
    pedido |= {p for r in requisitos.obrigatorios for p in normalizar(r).split()}

    pontuados = []
    for projeto in fatos.projetos:
        stack = {normalizar(t) for t in projeto.get("stack") or []}
        acertos = len(stack & pedido)
        if acertos:
            pontuados.append((acertos, projeto.get("nome", "")))
    return [nome for _, nome in sorted(pontuados, reverse=True)]
