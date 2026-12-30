"""Reescreve as notas do vault em formato didático, com o Claude.

    python scripts/embelezar_notas.py                     # lista o que faria
    python scripts/embelezar_notas.py --saida /tmp/x -n 3 # amostra, fora do vault
    python scripts/embelezar_notas.py --aplicar           # reescreve no vault

Pode parar e rodar de novo: nota pronta fica anotada em `data/embelezar.json` e
não é refeita. Nada é gravado quando a versão nova perde link ou imagem, encolhe
demais, ou quando o Claude falha no meio — a nota original
continua como estava e entra na lista da próxima rodada.

Só o conteúdo muda. Nome do arquivo, pasta, frontmatter e, nas notas de aula,
tudo que vem antes de `## Conteúdo` (resumo, para lembrar, teste-se) e depois dele
(relacionados) ficam como estão. A única exceção são as marcações `⏱`, que saem.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
from pathlib import Path

from app.core.config import DATA_DIR, settings
from app.core.db.session import dispose_engine
from app.core.llm import gateway
from app.core.llm.tipos import LLMErro, LLMIndisponivel
from app.core.vault import _frontmatter
from app.dominios.transcricao import nota_md, reescrita

ESTADO = DATA_DIR / "embelezar.json"
AGENTE = "conhecimento.transcricao.nota"  # o prefixo é o que leva o Opus
# Banco de questões tem gabarito oficial; o resto é sistema ou foi pedido fora.
PASTAS_FORA = {"Portugues", "Concurso", "_Sistema-Estudos", "Projeto"}
PARALELO = 3
MINIMO = 0.65

PROMPT = """\
Abaixo está uma nota de estudo do meu Obsidian, sobre "{titulo}". Reescreva-a para
ficar DIDÁTICA e BONITA de rever, como um bom livro-texto: o mesmo conteúdo,
melhor explicado e melhor diagramado. Não é resumo.

DIDÁTICA:
- abra cada assunto dizendo em uma frase o que é e para que serve; depois o
  detalhe, depois o exemplo;
- tire muleta de fala, repetição e narração de tela ("vou clicar aqui"), ficando
  com o passo e o resultado;
- ligue as ideias para o texto ensinar em sequência; parágrafos curtos.

FORMATO (Markdown do Obsidian; use quando ajudar, nunca à força):
- subtítulos {nivel} quando o assunto vira;
- definição em caixa `> [!definicao] Termo`, exemplo ou analogia em
  `> [!exemplo] Título`, alerta em `> [!atenção] Título`; TODA linha da caixa
  começa com `> `;
- comparação, versões e fatos paralelos em tabela;
- código e comando em bloco cercado com a linguagem, uma instrução por linha;
- processo ou decisão em ```mermaid simples (`flowchart LR`, até 7 nós, rótulo
  entre aspas);
- termo em **negrito** na primeira vez em que é definido.

REGRAS DURAS:
- NÃO corte informação, exemplo, exercício, fórmula nem código.
- NÃO acrescente fato, número, nome ou versão que não está na nota. Se algo
  parecer errado, mantenha como está.
- Copie EXATAMENTE, sem mudar um caractere: [[links]], ![[imagens]] e URLs.
- Responda só com a nota reescrita, sem comentário seu e sem cerca em volta.

NOTA:
{corpo}

NOTA REESCRITA:"""

_MAPA_COM_TEMPO = "| ⏱ | Assunto | Prova |\n|---|---|---|"
_LINK = re.compile(r"!?\[\[[^\]\n]+\]\]")
_URL = re.compile(r"https?://[^\s)\]>\"'`]+")
_CONTEUDO = "\n## Conteúdo\n"
_RODAPE = re.compile(
    r"^(?=## Relacionado$|---\n\n## Revisão da transcrição$)", re.MULTILINE
)
_FM = re.compile(r"\A---\n.*?\n---\n", re.DOTALL)


class Recusada(Exception):
    """A versão nova perdeu algo; a original fica."""


def problemas(antes: str, depois: str) -> list[str]:
    p = []
    for nome, padrao in (("links", _LINK), ("endereços", _URL)):
        if faltam := set(padrao.findall(antes)) - set(padrao.findall(depois)):
            p.append(f"sumiram {nome}: {', '.join(sorted(faltam)[:8])}")
    if depois.count("```") % 2:
        p.append("há bloco de código sem fechar")
    a, d = len(antes.split()), len(depois.split())
    if d < a * MINIMO:
        p.append(f"a nota encolheu de {a} para {d} palavras: não corte conteúdo")
    return p


async def _reescrever(corpo: str, *, titulo: str, nivel: str) -> str:
    prompt = PROMPT.format(titulo=titulo, nivel=nivel, corpo=corpo)
    pedido = prompt
    for _ in range(2):
        r = await gateway.gerar(pedido, tarefa="redigir", agente=AGENTE)
        texto = reescrita.consertar_caixas(r.texto.strip())
        ruins = problemas(corpo, texto)
        if not ruins:
            return texto
        pedido = prompt + "\n\nSua versão anterior foi recusada: " + "; ".join(ruins) + "."
    raise Recusada("; ".join(ruins))


async def nova_versao(caminho: Path, original: str) -> str:
    fm, _ = _frontmatter(original)
    m = _FM.match(original)
    frente, corpo = (m.group(0), original[m.end():]) if m else ("", original)
    titulo, nivel, resto = str(fm.get("titulo") or fm.get("tema") or caminho.stem), "`##` e `###`", ""

    if _CONTEUDO in corpo:  # nota de aula: o topo e o rodapé são intocáveis
        topo, corpo = corpo.split(_CONTEUDO, 1)
        if _MAPA_COM_TEMPO in topo:
            topo = topo.replace(_MAPA_COM_TEMPO, "| Assunto | Prova |\n|---|---|")
            topo = re.sub(r"^\| `\d+:\d\d` \| ", "| ", topo, flags=re.MULTILINE)
        partes = _RODAPE.split(corpo, maxsplit=1)
        corpo, resto = partes[0], "".join(partes[1:])
        frente, nivel = frente + topo + _CONTEUDO, "`###` e `####`"

    novo = await _reescrever(nota_md.sem_carimbos(corpo).strip(), titulo=titulo, nivel=nivel)
    return f"{frente.rstrip()}\n\n{novo}\n".lstrip("\n") + (f"\n{resto.strip()}\n" if resto else "")


def candidatas(vault: Path, feitas: dict) -> list[Path]:
    saida = []
    for p in sorted(vault.rglob("*.md")):
        rel = p.relative_to(vault)
        if any(x.startswith(".") for x in rel.parts) or PASTAS_FORA & set(rel.parts):
            continue
        if p.name.startswith("_") or str(rel) in feitas or len(p.read_text().split()) < 60:
            continue
        saida.append(p)
    return saida


async def main() -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    ap.add_argument("--aplicar", action="store_true")
    ap.add_argument("--saida", type=Path, help="grava aqui em vez de no vault")
    ap.add_argument("-n", type=int, help="no máximo N notas")
    ap.add_argument("--so", help="só caminhos que contêm este texto")
    args = ap.parse_args()

    vault = settings.vault_dir
    feitas = json.loads(ESTADO.read_text()) if ESTADO.exists() else {}
    lista = [p for p in candidatas(vault, feitas) if not args.so or args.so in str(p)][: args.n]
    palavras = sum(len(p.read_text().split()) for p in lista)
    print(f"{len(lista)} nota(s), {palavras} palavras; {len(feitas)} já feita(s)", flush=True)
    if not (args.aplicar or args.saida):
        for p in lista:
            print("  ", p.relative_to(vault))
        return 0

    settings.claude_timeout_s = 900.0  # a nota inteira sai numa chamada só
    ESTADO.parent.mkdir(exist_ok=True)
    vagas, parar, recusadas = asyncio.Semaphore(PARALELO), asyncio.Event(), []

    async def uma(p: Path) -> None:
        async with vagas:
            if parar.is_set():
                return
            rel, original = str(p.relative_to(vault)), p.read_text(encoding="utf-8")
            try:
                novo = await nova_versao(p, original)
            except LLMIndisponivel as e:
                parar.set()
                print(f"PAROU em {rel}: {e}", flush=True)
                return
            except (Recusada, LLMErro) as e:
                recusadas.append(rel)
                print(f"recusada {rel}: {str(e)[:300]}", flush=True)
                return
            if args.saida:
                destino = args.saida / p.name
                destino.parent.mkdir(parents=True, exist_ok=True)
                destino.write_text(novo, encoding="utf-8")
            else:
                if not p.exists() or p.read_text(encoding="utf-8") != original:
                    recusadas.append(rel)
                    print(f"mudou enquanto eu reescrevia, não toquei: {rel}", flush=True)
                    return
                p.write_text(novo, encoding="utf-8")
                feitas[rel] = len(novo.split())
                ESTADO.write_text(json.dumps(feitas, ensure_ascii=False, indent=1))
            print(f"ok {len(original.split())}→{len(novo.split())} {rel}", flush=True)

    try:
        await asyncio.gather(*(uma(p) for p in lista))
    finally:
        await dispose_engine()
    print(f"FIM: {len(feitas)} feitas no total, {len(recusadas)} recusada(s), "
          f"{'interrompido' if parar.is_set() else 'completo'}")
    return 1 if parar.is_set() else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
