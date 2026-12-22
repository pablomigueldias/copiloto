"""Enche o banco do modo demo com os dados fictícios de `exemplos/`.

    python scripts/seed_demo.py      # quem chama é o `copiloto.sh demo`

Recusa rodar fora do demo: o banco tem de terminar em `_demo`, e as pastas de
dados e do vault têm de ficar dentro de uma `copiloto-demo`. Rodar de novo não duplica nem
desfaz o que a pessoa mexeu.
"""
from __future__ import annotations

import asyncio
import json
import shutil
import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.engine import make_url

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

from app.core.config import DATA_DIR, REPO_DATA_DIR, settings  # noqa: E402
from app.core.db.session import dispose_engine, get_session, na_sessao  # noqa: E402
from app.dominios.blog import servico as blog  # noqa: E402
from app.dominios.blog.modelos import BlogPost  # noqa: E402
from app.dominios.candidatura import acompanhamento, servico, vagas  # noqa: E402
from app.dominios.candidatura.modelos.vaga import Vaga  # noqa: E402
from app.dominios.comercial.crm import cadastro, leads  # noqa: E402
from app.dominios.comercial.modelos.crm import Empresa, Estagio  # noqa: E402
from app.dominios.estudo import respostas  # noqa: E402
from app.dominios.estudo.modelos.agenda import Tentativa  # noqa: E402
from app.dominios.estudo.modelos.questao import Questao  # noqa: E402
from scripts import importar_perfil, importar_questoes  # noqa: E402

EXEMPLOS = RAIZ / "exemplos"
RESPONDIDAS = 24  # o bastante para os números da tela de estudo


def motivo_para_recusar(banco: str, *pastas: Path) -> str | None:
    """Por que isto não é o demo, ou None. É o que protege os dados de verdade."""
    nome = make_url(banco).database or ""
    if not nome.endswith("_demo"):
        return f"o banco é '{nome}', e o do demo termina em '_demo'"
    for p in pastas:
        if "copiloto-demo" not in p.parts:
            return f"a pasta {p} não é do demo"
    return None


def _ler(nome: str):
    return json.loads((EXEMPLOS / nome).read_text(encoding="utf-8"))


async def _vaga(v: dict) -> None:
    async with get_session() as s:
        if await s.scalar(select(Vaga.id).where(Vaga.empresa == v["empresa"]).limit(1)):
            return
        campos = ("descricao", "titulo", "empresa", "link", "fonte", "localizacao", "contato_email")
        vaga = await vagas.criar(s, **{c: v.get(c) for c in campos})
    agora = datetime.now(UTC)
    if v.get("analisar"):
        await servico.analisar(vaga.id)
    if v.get("curriculo"):
        await servico.gerar_curriculo(vaga.id)
    for e in v.get("eventos", []):
        await na_sessao(vagas.registrar_evento, vaga.id, e["evento"],
                        ocorreu_em=agora - timedelta(days=e["dias_atras"]))
    if m := v.get("mensagem"):
        await acompanhamento.receber(
            await na_sessao(vagas.obter, vaga.id), m["texto"], canal=m["canal"],
            recebida_em=agora - timedelta(days=m["dias_atras"]),
            remetente=m["remetente"], assunto=m.get("assunto"),
        )


async def _post(p: dict) -> None:
    async with get_session() as s:
        if await s.scalar(select(BlogPost.id).where(BlogPost.titulo == p["titulo"])):
            return
        corpo = (EXEMPLOS / p["arquivo"]).read_text(encoding="utf-8") if "arquivo" in p else ""
        post = await blog.criar(s, titulo=p["titulo"], pilar=p["pilar"], origem=p["origem"], corpo=corpo)
        campos = {c: p[c] for c in ("slug", "descricao", "tags") if c in p}
        if p["estado"] == "pronto":
            campos["data_publicacao"] = date.today().isoformat()
        await blog.salvar(s, post.id, campos)
        await blog.mudar_estado(s, post.id, p["estado"])


async def _cliente(c: dict) -> None:
    async with get_session() as s:
        if await s.scalar(select(Empresa.id).where(Empresa.nome == c["empresa"]["nome"])):
            return
        empresa = await cadastro.criar(s, "empresa", c["empresa"])
        contato = await cadastro.criar(s, "contato", {**c["contato"], "empresa_id": empresa})
        amanha = (date.today() + timedelta(days=1)).isoformat()
        lead = await cadastro.criar(s, "negocio", {
            **c["negocio"], "empresa_id": empresa, "contato_id": contato, "proxima_em": amanha,
        })
        for estagio in c["estagios"]:
            await leads.mover(s, lead, Estagio(estagio))
        if a := c.get("atividade"):
            vence = (date.today() + timedelta(days=a["dias"])).isoformat()
            await cadastro.criar(s, "atividade", {
                "tipo": a["tipo"], "descricao": a["descricao"], "lead_id": lead, "vence_em": vence,
            })


async def _questoes(arquivos: list[Path]) -> None:
    for arquivo in arquivos:
        await importar_questoes._importar(arquivo)
    async with get_session() as s:
        if await s.scalar(select(func.count()).select_from(Tentativa)):
            return
        algumas = (await s.scalars(select(Questao).order_by(Questao.origem).limit(RESPONDIDAS))).unique().all()
        for i, q in enumerate(algumas):
            # Uma errada a cada quatro: sem erro, metade da tela fica vazia.
            letras = [a["letra"] for a in q.alternativas] or ["C", "E"]
            errada = next(x for x in letras if x != q.gabarito)
            await respostas.responder(
                s, q.id, resposta=errada if i % 4 == 3 else q.gabarito, segundos=40 + i
            )


def acervo() -> list[Path]:
    """Os arquivos de questões do repositório; os outros JSON da pasta são mapas."""
    return [
        a for a in sorted((REPO_DATA_DIR / "estudo").glob("*.json"))
        if "questoes" in json.loads(a.read_text(encoding="utf-8"))
    ]


async def semear(arquivos_de_questoes: list[Path]) -> None:
    if not settings.vault_dir.exists():
        shutil.copytree(EXEMPLOS / "vault", settings.vault_dir)
    # A análise e o currículo saem do fluxo de verdade, com as respostas prontas,
    # mesmo quando o demo está ligado ao Claude: semear não gasta a cota de ninguém.
    settings.llm_provider = "exemplo"
    await importar_perfil.importar(_ler("perfil.json"))
    for v in _ler("vagas.json"):
        await _vaga(v)
    for p in _ler("posts.json"):
        await _post(p)
    for c in _ler("crm.json"):
        await _cliente(c)
    await _questoes(arquivos_de_questoes)


async def main() -> int:
    if motivo := motivo_para_recusar(settings.database_url, DATA_DIR, settings.vault_dir):
        print(f"Parei sem mexer em nada: {motivo}. Use ./scripts/copiloto.sh demo")
        return 1
    try:
        await semear(acervo())
    finally:
        await dispose_engine()
    print("Dados de exemplo prontos.")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
