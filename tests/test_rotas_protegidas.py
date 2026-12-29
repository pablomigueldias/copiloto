"""Toda rota da API exige sessão, inclusive a que ainda vai ser escrita.

O webhook do Chatwoot entra: sem o segredo dele, também é 401.

Percorre as rotas registradas em vez de uma lista à mão: rota nova sem
`UsuarioLogado` quebra aqui, e não no dia em que alguém a achar aberta.
"""
from __future__ import annotations

import re
import uuid

import pytest
from fastapi.routing import APIRoute

from app.api.main import app

# Abertas de propósito, cada uma com o motivo.
PUBLICAS = {
    ("GET", "/"),  # leva ao front
    ("GET", "/api/health"),
    ("POST", "/api/auth/login"),
    ("POST", "/api/auth/logout"),  # sair com a sessão vencida não pode falhar
}
ROTAS = sorted(
    (metodo, r.path) for r in app.routes if isinstance(r, APIRoute) for metodo in r.methods
)


def test_as_publicas_ainda_existem():
    assert set(ROTAS) >= PUBLICAS


@pytest.mark.parametrize("metodo,caminho", [r for r in ROTAS if r not in PUBLICAS])
async def test_sem_sessao_da_401(client, metodo, caminho):
    url = re.sub(r"\{[^}]+\}", str(uuid.uuid4()), caminho)
    assert (await client.request(metodo, url)).status_code == 401
