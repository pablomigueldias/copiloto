"""Escreve questões inéditas C/E (padrão Quadrix) para um tópico cujo estoque acabou.

    .venv/bin/python scripts/simulado/gerar_ineditas.py <geracao_id> [<geracao_id> ...]

Disparado pela entrega do simulado do edital (`app/dominios/estudo/simulado_edital.py`)
ou pelo botão da tela. Roda o Claude Code sem cabeça (`claude -p`) com o
procedimento de `prompts/ineditas-coren.md` e as ferramentas travadas: ler o
repositório, escrever só o JSON do lote e o script de conferência, rodar só a
conferência e o importador.

Quem decide se deu certo é o banco: o tópico ganhou questões → 'ok'.
"""
from __future__ import annotations

import asyncio
import os
import re
import shutil
import sys
import unicodedata
import uuid
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ))

from sqlalchemy import func, select  # noqa: E402

from app.core.config import settings  # noqa: E402
from app.core.db.session import dispose_engine, get_session  # noqa: E402
from app.dominios.estudo import edital_coren as edital  # noqa: E402
from app.dominios.estudo.comum import _em_estudo  # noqa: E402
from app.dominios.estudo.modelos.questao import Modulo, Questao, Topico  # noqa: E402
from app.dominios.estudo.modelos.simulado_edital import (  # noqa: E402
    GeracaoInedita,
    SimuladoEditalItem,
)

LOGS = RAIZ / "logs" / "ineditas"
PROMPT = RAIZ / "prompts" / "ineditas-coren.md"
PASTA = "data/estudo/ineditas-coren"
PARALELO = 3
PRAZO_S = 30 * 60

FERRAMENTAS = [
    "Read", "Glob", "Grep",
    f"Edit({PASTA}/**)",
    "Edit(scripts/simulado/ineditas/**)",
    "Bash(python3 scripts/simulado/ineditas/*)",
    f"Bash(.venv/bin/python scripts/importar_questoes.py {PASTA}/*)",
]


def claude_bin() -> str:
    if settings.llm_provider == "exemplo":
        return "(desligado: LLM_PROVIDER=exemplo)"
    return (os.environ.get("COPILOTO_CLAUDE_BIN") or shutil.which("claude")
            or str(Path.home() / ".local" / "bin" / "claude"))


def _slug(texto: str) -> str:
    s = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")[:40]


def _q(q: Questao, *, com_gabarito: bool = True) -> str:
    partes = []
    if q.texto_base:
        partes.append(f"Texto: {q.texto_base}")
    if q.comando:
        partes.append(q.comando)
    partes.append(f"Item: {q.enunciado}")
    if com_gabarito:
        partes.append(f"Gabarito: {q.gabarito}")
    return "\n".join(partes)


async def _contar(s, topico_id: uuid.UUID) -> int:
    return await s.scalar(select(func.count()).select_from(Questao).where(
        Questao.topico_id == topico_id, Questao.formato == "certo_errado", _em_estudo()))


async def montar_prompt(g: GeracaoInedita) -> tuple[str, str]:
    async with get_session() as s:
        topico = await s.get(Topico, g.topico_id)
        modulo = await s.get(Modulo, topico.modulo_id)
        materia = edital.POR_MODULO[modulo.nome]
        base = select(Questao).where(Questao.topico_id == topico.id,
                                     Questao.formato == "certo_errado")
        exemplos = (await s.scalars(
            base.where(Questao.banca_id.is_not(None)).order_by(func.random()).limit(8)
        )).unique().all()
        ineditas = (await s.scalars(base.where(Questao.banca_id.is_(None)))).unique().all()
        errados_ids = (await s.scalars(
            select(SimuladoEditalItem.questao_id).where(
                SimuladoEditalItem.topico_id == topico.id,
                SimuladoEditalItem.resposta.is_not(None),
                SimuladoEditalItem.acertou.is_(False))
            .order_by(SimuladoEditalItem.respondida_em.desc()).limit(10)
        )).all()
        errados = (await s.scalars(
            select(Questao).where(Questao.id.in_(errados_ids)))).unique().all()

    agora = datetime.now(ZoneInfo(settings.timezone))
    lote = agora.strftime("%Y%m%d-%H%M") + f"-{str(g.id)[:4]}"
    arquivo = f"{PASTA}/{_slug(topico.nome)}-{lote}.json"
    valores = {
        "quantidade": g.pedidas,
        "blocos": max(1, g.pedidas // 5),
        "materia": materia.nome,
        "modulo": modulo.nome,
        "topico": topico.nome,
        "edital": materia.edital_de(topico.nome),
        "exemplos": "\n\n".join(_q(q) for q in exemplos) or "(nenhum)",
        "erros": "\n\n".join(_q(q) for q in errados) or "(nenhum erro registrado ainda)",
        "ja_existem": "\n".join(f"- {q.enunciado[:160]}" for q in ineditas) or "(nenhuma)",
        "lote": lote,
        "arquivo_json": arquivo,
    }
    texto = PROMPT.read_text(encoding="utf-8")
    # {{ e }} são chaves literais do exemplo de JSON.
    texto = re.sub(r"(?<!\{)\{(\w+)\}(?!\})",
                   lambda m: str(valores.get(m.group(1), m.group(0))), texto)
    return texto.replace("{{", "{").replace("}}", "}"), arquivo


async def _finalizar(geracao_id: uuid.UUID, log: str) -> str:
    async with get_session() as s:
        g = await s.get(GeracaoInedita, geracao_id)
        depois = await _contar(s, g.topico_id)
        g.criadas = max(0, depois - g.antes)
        g.estado = "ok" if g.criadas > 0 else "erro"
        g.erro = None if g.criadas else (log.strip()[-1500:] or "terminou sem importar questões")
        g.pid = None
        g.concluido_em = datetime.now(UTC)
        await s.commit()
        return f"{g.estado} ({g.criadas} nova(s))"


async def gerar_um(geracao_id: uuid.UUID, vaga: asyncio.Semaphore) -> str:
    async with vaga:
        async with get_session() as s:
            g = await s.get(GeracaoInedita, geracao_id)
            if g is None or g.estado != "gerando":
                return "ignorado"
            g.pid = os.getpid()
            await s.commit()
        prompt, _ = await montar_prompt(g)
        LOGS.mkdir(parents=True, exist_ok=True)
        caminho_log = LOGS / f"{geracao_id}.log"
        cmd = [claude_bin(), "-p", prompt, "--model", settings.claude_modelo,
               "--allowedTools", *FERRAMENTAS,
               "--output-format", "text", "--no-session-persistence"]
        with caminho_log.open("w", encoding="utf-8") as saida:
            try:
                proc = await asyncio.create_subprocess_exec(
                    *cmd, cwd=RAIZ, stdout=saida, stderr=asyncio.subprocess.STDOUT,
                    stdin=asyncio.subprocess.DEVNULL)
                await asyncio.wait_for(proc.wait(), timeout=PRAZO_S)
            except TimeoutError:
                proc.kill()
                saida.write(f"\n[passou de {PRAZO_S // 60} minutos e foi interrompido]\n")
            except FileNotFoundError:
                saida.write(f"\n[não achei o Claude Code em {cmd[0]}]\n")
        return await _finalizar(geracao_id, caminho_log.read_text(encoding="utf-8", errors="replace"))


async def main(ids: list[str]) -> int:
    vaga = asyncio.Semaphore(PARALELO)
    try:
        resultados = await asyncio.gather(*(gerar_um(uuid.UUID(i), vaga) for i in ids))
    finally:
        await dispose_engine()
    for i, r in zip(ids, resultados, strict=True):
        print(f"{datetime.now(UTC).isoformat()} {i}: {r}")
    return 0 if all(r.startswith("ok") for r in resultados) else 1


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        raise SystemExit(2)
    raise SystemExit(asyncio.run(main(sys.argv[1:])))
