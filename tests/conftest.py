"""Fixtures da suíte.

Os testes rodam contra um **Postgres de verdade** (banco `copiloto_test`),
migrado por `alembic upgrade head`. Não é SQLite nem mock: metade do que este
projeto faz é JSONB, schema `auth`, `timestamptz` e, em breve, pgvector — nada
disso existe em SQLite, e um teste que passa no fake mente sobre a produção.

Rodar a migration (em vez de `create_all`) faz a suíte validar de quebra que a
migration escrita à mão está completa.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

REPO_DIR = Path(__file__).resolve().parent.parent

TEST_DB_URL = os.getenv(
    "TEST_DATABASE_URL",
    "postgresql+asyncpg://copiloto:copiloto_dev@localhost:5434/copiloto_test",
)
# Precisa estar no ambiente ANTES de importar app.core.config (Settings lê no import).
os.environ["DATABASE_URL"] = TEST_DB_URL
os.environ["SESSION_COOKIE_SECURE"] = "false"
# A entrega do simulado do edital dispara a escrita de inéditas (Claude Code
# sem cabeça). Nos testes, nunca — nem na API que a suíte de navegador sobe.
os.environ["COPILOTO_INEDITAS"] = "desligado"
# Teste nunca chama o Claude de verdade: gastaria o limite da assinatura.
os.environ["CLAUDE_BIN"] = "/inexistente/claude"
# Nem para os modelos gratuitos: quem os testa liga a chave e usa rede falsa.
os.environ["LIVRE_CHAVE"] = ""
os.environ["EMAIL_SENHA"] = ""
# Os dados pessoais (currículos, certificados, estado da caixa) nunca são os
# meus: cada sessão de teste escreve numa pasta temporária.
os.environ["DADOS"] = tempfile.mkdtemp(prefix="copiloto-teste-")

TABELAS_DE_DADOS = (
    "auth.sessoes",
    "auth.tentativas_login",
    "auth.usuarios",
    "ai_calls",
    "pipeline_events",
    "agente_eventos",
    "formulario_campo",
    "formulario_resposta",
    "plataforma_emprego",
    "candidatura_mensagem",
    "candidatura_evento",
    "pessoal_candidatura_emails",
    "pessoal_vagas",
    "pessoal_perfil_mestre",
    # Filho antes do pai: a versão referencia o post.
    "blog_post_versao",
    "blog_post",
    # Ordem importa: a limpeza é feita nesta sequência e o FK aponta para trás.
    "estudo_geracao_inedita",
    "estudo_simulado_edital_item",
    "estudo_simulado_edital",
    "estudo_reforco_item",
    "estudo_reforco",
    "estudo_simulado_item",
    "estudo_simulado",
    "estudo_tentativa",
    "estudo_agenda",
    "estudo_questao",
    "estudo_topico",
    "estudo_modulo",
    "estudo_banca",
    "comercial_tarefa",
    "comercial_interacao",
    "comercial_transicao",
    "comercial_lead",
    "comercial_contato",
    "comercial_empresa",
    # A fonte fica: é cadastro da migration, não dado de teste.
    "prospeccao_origem",
    "prospeccao_canal",
    "prospeccao_atividade",
    "prospeccao_identificador",
    "prospeccao_estabelecimento",
    "prospeccao_importacao",
    "prospeccao_supressao",
)


def _psql(sql: str, *, db: str = "postgres") -> None:
    subprocess.run(
        ["docker", "exec", "copiloto-db", "psql", "-U", "copiloto", "-d", db, "-c", sql],
        check=True,
        capture_output=True,
    )


def _expulsar(db: str) -> None:
    """Derruba as conexões abertas ao banco antes de dropá-lo.

    `DROP DATABASE` falha com uma única conexão viva, e a suíte de navegador
    deixa uma sempre que o `uvicorn` de teste morre sem fechar — um Ctrl-C, um
    timeout do pytest. O erro que chegava era `CalledProcessError: exit 1` no
    setup de **todos** os testes, que não diz nada sobre a causa.
    """
    _psql(
        "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
        f"WHERE datname = '{db}' AND pid <> pg_backend_pid()"
    )


@pytest.fixture(scope="session", autouse=True)
def banco_de_teste():
    """Recria o banco de teste do zero e aplica a migration."""
    # Outro nome em TEST_DATABASE_URL (`copiloto_test_2`) deixa rodar suítes em paralelo.
    banco = TEST_DB_URL.rsplit("/", 1)[1]
    assert re.fullmatch(r"copiloto_test\w*", banco), f"não apago o banco {banco!r}"
    _expulsar(banco)
    _psql(f"DROP DATABASE IF EXISTS {banco}")
    _psql(f"CREATE DATABASE {banco}")

    env = {**os.environ, "ALEMBIC_DATABASE_URL": TEST_DB_URL}
    # Via `-m` para não depender do venv estar ativado no PATH.
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=REPO_DIR,
        env=env,
        check=True,
        capture_output=True,
    )
    yield


@pytest.fixture(autouse=True)
async def limpar_tabelas():
    """Cada teste começa com o banco vazio.

    Só as tabelas com linha entram no TRUNCATE: ele custa ~330 ms com as 42,
    mesmo vazias, e a maioria dos testes nem usa o banco. Conferir custa ~1 ms.

    Com `lock_timeout` e retry por causa da suíte de navegador: o painel faz
    polling, e uma consulta em voo no `uvicorn` de teste ainda segura
    `AccessShareLock` quando o teste seguinte pede o `AccessExclusiveLock` do
    TRUNCATE. Sem o timeout isso vira `deadlock detected` — os dois esperando
    um pelo outro — e o teste morre por uma corrida que não é sobre ele.
    """
    import asyncio

    from sqlalchemy import text

    from app.core.db.session import get_session

    com_linhas = text(
        " UNION ALL ".join(
            f"SELECT '{t}' WHERE EXISTS (SELECT 1 FROM {t})" for t in TABELAS_DE_DADOS
        )
    )
    for tentativa in range(5):
        try:
            async with get_session() as session:
                await session.execute(text("SET lock_timeout = '3s'"))
                if sujas := (await session.scalars(com_linhas)).all():
                    await session.execute(
                        text(f"TRUNCATE {', '.join(sujas)} RESTART IDENTITY CASCADE")
                    )
                    await session.commit()
            break
        except Exception:
            if tentativa == 4:
                raise
            await asyncio.sleep(0.5 * (tentativa + 1))
    yield


@pytest.fixture
async def client():
    """Cliente HTTP falando com o app em processo (sem subir servidor)."""
    from httpx import ASGITransport, AsyncClient

    from app.api.main import app

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as c:
        yield c


@pytest.fixture
async def usuario():
    """Um usuário ativo com senha conhecida."""
    from app.core.auth import senha_service
    from app.core.db.models.auth.usuario import Usuario
    from app.core.db.session import get_session

    senha = "senha-de-teste-forte-2026"
    async with get_session() as session:
        u = Usuario(
            email="teste@copiloto.local",
            nome="Teste",
            senha_hash=senha_service.hash_senha(senha),
        )
        session.add(u)
        await session.commit()
        await session.refresh(u)
    return u, senha


@pytest.fixture
async def logado(client, usuario):
    """O mesmo cliente, já com a sessão aberta."""
    u, senha = usuario
    r = await client.post("/api/auth/login", json={"email": u.email, "senha": senha})
    assert r.status_code == 200
    return client
