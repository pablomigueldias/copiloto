"""A nota em Markdown e a gravação dela no vault."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from app.core.logger import get_logger
from app.dominios.transcricao.camada_estudo import Estudo
from app.dominios.transcricao.fichamento import Fichamento
from app.dominios.transcricao.limpeza import sem_acento

logger = get_logger()


@dataclass(slots=True)
class Plano:
    """O que a nota de projeto tem no lugar da camada de estudo."""

    objetivo: str = ""
    requisitos: list[str] = field(default_factory=list)
    ferramentas: list[str] = field(default_factory=list)
    # `{etapa, tarefas}`, na ordem de execução.
    etapas: list[dict] = field(default_factory=list)
    prazos: list[str] = field(default_factory=list)
    cuidados: list[str] = field(default_factory=list)
    duvidas: list[str] = field(default_factory=list)


@dataclass(slots=True)
class Nota:
    fichamento: Fichamento
    corpo: str
    corrigidos: list[str] = field(default_factory=list)
    # Vai para a nota: filtro que apaga em silêncio não é confiável.
    ruido: list[str] = field(default_factory=list)
    caminho: Path | None = None
    # `None` quando a chamada falhou: a nota sai sem a camada, não sai errada.
    estudo: Estudo | None = None
    formato: str = "estudo"         # estudo | projeto
    plano: Plano | None = None


# ── 4. A nota no disco ────────────────────────────────────────────


def nome_de_arquivo(titulo: str) -> str:
    """`titulo-da-nota.md` — previsível, sem data no nome.

    Sem timestamp de propósito: o nome do arquivo é o que aparece no wikilink e
    no resultado de busca, e `2026-08-16-1432` ali não ajuda ninguém a decidir
    se é a nota certa. A data mora no frontmatter, que é onde se filtra.
    """
    nu = sem_acento(titulo)
    nu = re.sub(r"[^a-z0-9]+", "-", nu).strip("-")
    return (nu[:80] or "transcricao") + ".md"


def escapar(texto: str) -> str:
    """Escapa `<` e `[` soltos, fora de crase; `[[link]]` fica como está.

    Um `<>` ou `<=` solto faz o editor do Obsidian perder a formatação do resto
    da nota, e `[UAI]` vira link.
    """
    partes = re.split(r"(`[^`]*`|\[\[[^\]]*\]\])", texto)
    partes[::2] = [re.sub(r"(?<!\\)([<\[])", r"\\\1", p) for p in partes[::2]]
    return "".join(partes)


def caixa_dobravel(tipo: str, titulo: str, corpo: str) -> list[str]:
    """Caixa fechada do Obsidian. `<details>` aparece como tag crua na edição."""
    return [
        f"> [!{tipo}]- {' '.join(titulo.split())}",
        *[f"> {linha}".rstrip() for linha in corpo.strip().split("\n")],
        "",
    ]


def _secoes_de_estudo(e: Estudo | None) -> list[str]:
    """Mapa, definições, pegadinhas e teste — a superfície de revisão.

    Fica **antes** do `## Conteúdo` e o deixa intacto: abrir a nota cai na
    camada de estudo, e a transcrição continua inteira logo abaixo para quando
    a camada não bastar. Seção sem conteúdo não é desenhada — cabeçalho vazio
    dá a impressão de que faltou algo.
    """
    if e is None:
        return []
    p: list[str] = []

    if e.mapa:
        p += [
            "## Mapa da aula",
            "",
            "| Assunto | Prova |",
            "|---|---|",
            *[f"| {escapar(i['assunto'])} | {i['peso']} |" for i in e.mapa],
            "",
            "> [!nota] `▪▪▪` a aula disse que cai · `▪▪` dá para cobrar · `▪` contexto",
            "",
        ]

    if e.definicoes:
        p += [
            "## Quadro de definições",
            "",
            "| Termo | Como a aula definiu |",
            "|---|---|",
            # O pipe dentro da célula fecharia a coluna no meio da definição.
            *[
                f"| **{escapar(d['termo']).replace('|', '/')}** "
                f"| {escapar(d['definicao']).replace('|', '/')} |"
                for d in e.definicoes
            ],
            "",
        ]

    if e.pegadinhas or e.pegadinhas_suspeitas:
        p += ["## Pegadinhas", ""]
        p += [f"- {escapar(x)}" for x in e.pegadinhas]
        p += [f"- ⚠ {escapar(x)}" for x in e.pegadinhas_suspeitas]
        p.append("")

    if e.teste:
        # Fechada porque pergunta com a resposta à vista não é recall, é leitura.
        p += ["## Teste-se", ""]
        for t in e.teste:
            p += caixa_dobravel("question", escapar(t["pergunta"]), escapar(t["resposta"]))

    return p


def _secoes_do_projeto(plano: Plano | None) -> list[str]:
    """O plano antes do conteúdo, com as tarefas em checkbox para eu ir marcando."""
    if plano is None:
        return []
    p: list[str] = []
    if plano.objetivo:
        p += ["## Objetivo", "", escapar(plano.objetivo), ""]

    def lista(titulo: str, itens: list[str], marca: str = "-") -> None:
        if itens:
            p.extend([f"## {titulo}", "", *[f"{marca} {escapar(i)}" for i in itens], ""])

    lista("Requisitos", plano.requisitos)
    lista("Ferramentas", plano.ferramentas)
    if plano.etapas:
        p += ["## Passo a passo", ""]
        for n, e in enumerate(plano.etapas, start=1):
            p += [f"### {n}. {escapar(e['etapa'])}", ""]
            p += [f"- [ ] {escapar(t)}" for t in e["tarefas"]]
            p.append("")
    lista("Prazos e valores", plano.prazos)
    lista("Cuidados", plano.cuidados)
    lista("A confirmar", plano.duvidas, "- [ ]")
    return p


_LINHA_CARIMBO = re.compile(r"^`⏱ \d+:\d\d`[ \t]*\n*", re.MULTILINE)


def sem_carimbos(texto: str) -> str:
    """Tira os `⏱ 08:20`. Eles servem por dentro, para ordenar o mapa da aula; na
    nota, o Pablo pediu para não aparecerem (17/12/2026)."""
    return _LINHA_CARIMBO.sub("", texto)


def montar_markdown(nota: Nota, *, fonte: str, duracao_min: float | None = None) -> str:
    """A nota inteira: frontmatter + resumo + conceitos + corpo + o que revisar.

    O frontmatter é lido pelo indexador (`fontes._frontmatter`), então tudo que
    está aqui vira metadado de busca sem código novo.
    """
    f = nota.fichamento
    fm = [
        "---",
        f'titulo: "{f.titulo}"',
        f"tags: [{', '.join(f.tags)}]",
        f"data: {date.today().isoformat()}",
        f'fonte: "{fonte}"',
        f"tipo: {'projeto' if nota.formato == 'projeto' else 'transcricao'}",
    ]
    if duracao_min:
        fm.append(f"duracao_min: {duracao_min:.0f}")
    if f.conceitos:
        # Vírgula dentro do conceito ("AND, OR e NOT") partiria o item em dois.
        itens = [
            '"' + c.replace('"', "'") + '"' if re.search(r"[,:#\[\]{}\"]", c) else c
            for c in f.conceitos
        ]
        fm.append(f"conceitos: [{', '.join(itens)}]")
    fm.append("---")

    partes = ["\n".join(fm), "", f"# {f.titulo}", ""]

    if f.resumo:
        partes += ["> [!resumo] Do que se trata", f"> {f.resumo}", ""]

    if f.destaques or f.suspeitos:
        partes += ["## Para lembrar", ""]
        partes += [f"- **{d}**" if d.endswith((".", "!", "?")) else f"- **{d}.**"
                   for d in map(escapar, f.destaques)]
        # Marcados, não escondidos: o modelo pode estar certo e o corpo
        # incompleto. O `⚠` é o que me faz conferir só estes, em vez de reler
        # os cinco — ou, pior, confiar nos cinco.
        partes += [
            f"- ⚠ **{d}**" if d.endswith((".", "!", "?")) else f"- ⚠ **{d}.**"
            for d in map(escapar, f.suspeitos)
        ]
        if f.suspeitos:
            partes += [
                "",
                "> [!atenção] Confira os marcados com ⚠",
                "> Citam um número ou fórmula que não aparece na transcrição. "
                "Pode ser erro do modelo, ou pode ser a aula tendo dito e o "
                "Whisper não ter ouvido.",
            ]
        partes.append("")

    if f.perguntas:
        partes += ["## O que esta nota responde", ""]
        partes += [f"- {escapar(p)}" for p in f.perguntas]
        partes.append("")

    if f.conceitos:
        partes += [
            "## Conceitos",
            "",
            " · ".join(f"**{c}**" for c in f.conceitos),
            "",
        ]

    partes += _secoes_de_estudo(nota.estudo)
    partes += _secoes_do_projeto(nota.plano)

    partes += ["## Conteúdo", "", sem_carimbos(nota.corpo).strip(), ""]

    # Os wikilinks entram no corpo, não no frontmatter: é assim que o Obsidian
    # monta o grafo e mostra "mencionada em" na nota do outro lado.
    if f.relacionadas:
        partes += ["## Relacionado", ""]
        partes += [f"- {link}" for link in f.relacionadas]
        partes.append("")

    if nota.corrigidos or nota.ruido:
        partes += ["---", "", "## Revisão da transcrição", ""]

    if nota.corrigidos:
        partes += [
            "Termos que o Whisper errou e o glossário corrigiu — confira se algum "
            "ficou errado e ajuste `data/glossario.json`:",
            "",
        ]
        partes += [f"- `{c}`" for c in nota.corrigidos]
        partes.append("")

    if nota.ruido:
        # Filtro que apaga em silêncio é filtro em que não dá para confiar: um
        # dia ele vai comer uma explicação que começava com "no próximo vídeo".
        partes += caixa_dobravel(
            "quote",
            f"{len(nota.ruido)} frase(s) descartadas como ruído de vídeo "
            "(inscrição, saudação, despedida)",
            "\n".join(f"- {escapar(r)}" for r in nota.ruido),
        )

    return "\n".join(partes)


def salvar(
    nota: Nota,
    *,
    raiz: Path,
    fonte: str,
    duracao_min: float | None = None,
    nome: str | None = None,
) -> Path:
    """Escreve na pasta escolhida, sem nunca sobrescrever nota existente."""
    pasta = raiz / (nota.fichamento.pasta or "Inbox")
    pasta.mkdir(parents=True, exist_ok=True)

    destino = pasta / (nome or nome_de_arquivo(nota.fichamento.titulo))
    n = 2
    while destino.exists():
        # Sobrescrever nota antiga é a única perda irreversível deste caminho.
        destino = pasta / f"{destino.stem.rstrip('-0123456789') or 'nota'}-{n}.md"
        n += 1

    destino.write_text(
        montar_markdown(nota, fonte=fonte, duracao_min=duracao_min), encoding="utf-8"
    )
    nota.caminho = destino
    logger.info(f"Nota salva: {destino}")
    _anotar_no_indice(pasta, destino, nota.fichamento)
    return destino


# O vault já tem 7 arquivos `_Índice <assunto>.md` — é a porta de entrada de cada
# matéria, escrita à mão. Uma nota que não entra ali existe mas não é encontrada
# por quem navega, só por quem busca.
_SECAO_TRANSCRICOES = "## Transcrições"


def _anotar_no_indice(pasta: Path, nota: Path, ficha: Fichamento) -> None:
    """Acrescenta a nota ao `_Índice ....md` da pasta, se houver um.

    **Só acrescenta, nunca reescreve.** O índice é um arquivo que o Pablo
    escreveu à mão, com ordem e comentários pensados; um programa que o
    reorganiza destrói trabalho. A linha entra numa seção própria, no fim, e é
    trivial de remover.
    """
    indices = sorted(pasta.glob("_Índice*.md")) or sorted(pasta.glob("_indice*.md"))
    if not indices:
        return

    alvo = indices[0]
    linha = f"- [[{nota.stem}]]" + (f" — {ficha.resumo.split('.')[0]}." if ficha.resumo else "")
    try:
        texto = alvo.read_text(encoding="utf-8")
        if f"[[{nota.stem}]]" in texto:
            return
        if _SECAO_TRANSCRICOES in texto:
            texto = texto.replace(_SECAO_TRANSCRICOES, f"{_SECAO_TRANSCRICOES}\n\n{linha}", 1)
        else:
            texto = f"{texto.rstrip()}\n\n{_SECAO_TRANSCRICOES}\n\n{linha}\n"
        alvo.write_text(texto, encoding="utf-8")
        logger.info(f"Nota anotada em {alvo.name}")
    except OSError as e:
        logger.warning(f"Não consegui anotar em {alvo.name}: {e}")
