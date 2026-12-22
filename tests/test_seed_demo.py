"""O seed do modo demo: só roda no demo, e o que ele grava faz sentido."""
from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import func, select

from app.core.config import settings
from app.core.db.session import get_session
from app.core.llm import gateway
from app.dominios.blog.modelos import BlogPost
from app.dominios.candidatura.modelos.vaga import Vaga
from app.dominios.comercial.modelos.crm import Lead
from app.dominios.estudo.modelos.agenda import Tentativa
from scripts import seed_demo

DEMO = Path("/home/x/.local/share/copiloto-demo")


@pytest.mark.parametrize(
    ("banco", "pasta"),
    [("copiloto", DEMO), ("copiloto_demo2", DEMO), ("copiloto_demo", Path("/home/x/.local/share/copiloto"))],
)
def test_recusa_o_que_nao_e_demo(banco, pasta):
    assert seed_demo.motivo_para_recusar(f"postgresql+asyncpg://u:s@h/{banco}", DEMO, pasta)


def test_aceita_o_demo():
    assert not seed_demo.motivo_para_recusar("postgresql+asyncpg://u:s@h/copiloto_demo", DEMO)


async def test_main_nao_toca_em_banco_que_nao_e_demo():
    assert await seed_demo.main() == 1
    async with get_session() as s:
        assert not await s.scalar(select(func.count()).select_from(Vaga))


async def test_semeia_tudo_e_de_novo_nao_duplica(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "vault", str(tmp_path / "vault"))
    monkeypatch.setattr(settings, "llm_provider", "claude")  # o seed troca sozinho
    questoes = seed_demo.acervo()[:2]
    try:
        await seed_demo.semear(questoes)
        await seed_demo.semear(questoes)
    finally:
        gateway.resetar_breakers()

    async with get_session() as s:
        vagas = {v.empresa.split()[0]: v for v in await s.scalars(select(Vaga))}
        posts = list(await s.scalars(select(BlogPost)))
        leads = list(await s.scalars(select(Lead)))
        tentativas = await s.scalar(select(func.count()).select_from(Tentativa))
    assert {n: v.status for n, v in vagas.items()} == {
        "Aurora": "quero_candidatar", "Boreal": "candidatei", "Cumbuca": "entrevista",
        "Delta": "fim", "Estrela": "quero_candidatar",
    }
    # As respostas prontas combinam com o perfil: nada caiu na anti-alucinação.
    for nome in ("Aurora", "Boreal", "Cumbuca"):
        assert vagas[nome].curriculo_json["rejeitados"] == []
    assert vagas["Aurora"].match_score >= 70
    assert sorted(p.estado for p in posts) == ["pauta", "pronto"]
    assert sorted(x.estagio for x in leads) == ["contatado", "prospect", "reuniao"]
    assert tentativas
    assert (tmp_path / "vault" / "Pessoal").is_dir()
