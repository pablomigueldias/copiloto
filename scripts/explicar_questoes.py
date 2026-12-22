"""Reescreve a explicação das questões de um jeito didático, com o Claude.

    .venv/bin/python scripts/explicar_questoes.py --topico "Modelo entidade"           # lista
    .venv/bin/python scripts/explicar_questoes.py --topico "Modelo entidade" --aplicar

Pode parar e rodar de novo: a explicação que já tem as seções é pulada. A
original fica em `data/estudo/explicacoes-originais.json` antes de ser trocada.
Só a coluna `explicacao` muda; gabarito, agenda e tentativas não.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select, update  # noqa: E402
from sqlalchemy.orm import selectinload  # noqa: E402

from app.core.config import REPO_DATA_DIR  # noqa: E402
from app.core.db.session import dispose_engine, get_session  # noqa: E402
from app.core.llm import gateway  # noqa: E402
from app.core.llm.tipos import LLMErro, LLMIndisponivel  # noqa: E402
from app.dominios.estudo.modelos.questao import Modulo, Questao, Topico  # noqa: E402

ORIGINAIS = REPO_DATA_DIR / "estudo" / "explicacoes-originais.json"
PARALELO = 6
OBRIGATORIAS = ("### Entenda", "### Exemplo", "### Para lembrar")

PROMPT = """\
Você é um professor paciente explicando uma questão de concurso a um aluno que
acabou de respondê-la e talvez tenha errado. Ele precisa ENTENDER o assunto, não
só saber o gabarito. Escreva em português simples, como quem explica ao lado.

ASSUNTO: {modulo} / {topico}
QUESTÃO:
{questao}

GABARITO OFICIAL: {gabarito}
EXPLICAÇÃO CURTA QUE JÁ EXISTE (correta, mas vaga): {explicacao}

Responda EXATAMENTE neste formato:

{abertura} em uma ou duas frases, o motivo, apontando em **negrito** a palavra
ou ideia da questão que decide a resposta.

### Entenda
O conceito do zero, em 2 a 4 parágrafos de até 3 linhas. Diga o que é cada termo
técnico na primeira vez que ele aparece. Depois ligue o conceito ao que a questão
afirma.

### Exemplo
Um caso concreto, pequeno e do dia a dia (hospital, escola, loja), que MOSTRA a
ideia. Use tabela, lista numerada com os passos ou bloco de código quando isso
deixar a ideia visível. Em conta ou lógica, resolva passo a passo, uma conta por
linha.

### Pegadinha
A confusão que a banca explorou ou costuma explorar aqui e como não cair nela.
Omita esta seção inteira se não houver uma de verdade.

### Para lembrar
Uma frase curta que resolve questões parecidas.

REGRAS:
- O gabarito oficial manda: nunca o contradiga. Se ele for discutível, diga isso
  em uma frase na Pegadinha.
- Não invente lei, artigo, número, autor nem citação da banca. Na dúvida, fique no
  que a questão e a explicação curta sustentam.
- Só estas marcas: `###`, **negrito**, `código`, lista com `- ` ou `1. `, tabela
  com | e bloco ```. Nada de HTML, LaTeX, itálico, citação com > ou lista aninhada.
- Entre 150 e 320 palavras. Sem saudação e sem comentário seu."""


def _questao(q: Questao) -> str:
    partes = [q.comando, q.texto_base, q.codigo, q.enunciado]
    partes += list(q.afirmacoes or [])
    partes += [f"{a['letra']}) {a['texto']}" for a in q.alternativas or []]
    if q.imagem_alt:
        partes.append(f"[Figura: {q.imagem_alt}]")
    return "\n".join(p for p in partes if p)


def abertura(q: Questao) -> str:
    if not q.alternativas:
        return "**Certo.**" if q.gabarito == "C" else "**Errado.**"
    return f"**Letra {q.gabarito}.**"


def problemas(texto: str, inicio: str) -> list[str]:
    p = [f"falta a seção {s}" for s in OBRIGATORIAS if s not in texto]
    if not texto.startswith(inicio):
        p.append(f"a primeira linha precisa começar com {inicio}")
    if texto.count("```") % 2:
        p.append("há bloco de código sem fechar")
    if len(texto.split()) < 110:
        p.append("ficou curta demais")
    return p


async def explicar(q: Questao) -> str:
    inicio = abertura(q)
    prompt = PROMPT.format(
        modulo=q.topico.modulo.nome, topico=q.topico.nome, questao=_questao(q),
        gabarito=inicio.strip("*."), explicacao=q.explicacao or "(nenhuma)", abertura=inicio,
    )
    pedido = prompt
    for _ in range(2):
        r = await gateway.gerar(pedido, tarefa="redigir", agente="estudo.explicacao")
        texto = r.texto.strip()
        ruins = problemas(texto, inicio)
        if not ruins:
            return texto
        pedido = f"{prompt}\n\nSua versão anterior foi recusada: {'; '.join(ruins)}."
    raise ValueError("; ".join(ruins))


async def main() -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    ap.add_argument("--topico", help="só tópicos que contêm este texto")
    ap.add_argument("--modulo", help="só módulos que contêm este texto")
    ap.add_argument("-n", type=int, help="no máximo N questões")
    ap.add_argument("--aplicar", action="store_true")
    args = ap.parse_args()

    stmt = (
        select(Questao).join(Topico, Topico.id == Questao.topico_id)
        .join(Modulo, Modulo.id == Topico.modulo_id)
        .options(selectinload(Questao.topico).selectinload(Topico.modulo))
        .where(Questao.formato != "flashcard").order_by(Modulo.nome, Topico.nome, Questao.origem)
    )
    if args.topico:
        stmt = stmt.where(Topico.nome.ilike(f"%{args.topico}%"))
    if args.modulo:
        stmt = stmt.where(Modulo.nome.ilike(f"%{args.modulo}%"))
    async with get_session() as s:
        todas = (await s.scalars(stmt)).unique().all()
    lista = [q for q in todas if "### Entenda" not in (q.explicacao or "")][: args.n]
    print(f"{len(lista)} questão(ões) por explicar, {len(todas) - len(lista)} fora", flush=True)
    if not args.aplicar:
        return 0

    originais = json.loads(ORIGINAIS.read_text()) if ORIGINAIS.exists() else {}
    vagas, parar, falhas = asyncio.Semaphore(PARALELO), asyncio.Event(), 0

    async def uma(q: Questao) -> None:
        nonlocal falhas
        async with vagas:
            if parar.is_set():
                return
            try:
                novo = await explicar(q)
            except LLMIndisponivel as e:
                parar.set()
                print(f"PAROU: {e}", flush=True)
                return
            except (LLMErro, ValueError) as e:
                falhas += 1
                print(f"recusada {q.origem}: {str(e)[:200]}", flush=True)
                return
            originais.setdefault(str(q.id), q.explicacao)
            ORIGINAIS.write_text(json.dumps(originais, ensure_ascii=False, indent=1))
            async with get_session() as s:
                # Se eu editei a explicação enquanto isto rodava, vale a minha.
                await s.execute(update(Questao).where(
                    Questao.id == q.id, Questao.explicacao.is_not_distinct_from(q.explicacao)
                ).values(explicacao=novo))
                await s.commit()
            print(f"ok {q.origem}", flush=True)

    await asyncio.gather(*(uma(q) for q in lista))
    print(f"FIM: {falhas} recusada(s){', interrompido' if parar.is_set() else ''}")
    return 1 if parar.is_set() else 0


async def _rodar() -> int:
    try:
        return await main()
    finally:
        await dispose_engine()


if __name__ == "__main__":
    sys.exit(asyncio.run(_rodar()))
