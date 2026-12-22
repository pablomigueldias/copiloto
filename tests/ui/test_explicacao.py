"""A explicação da questão sai dividida em seções, e não num bloco só."""
from __future__ import annotations

import os

import pytest
from sqlalchemy import update

from app.core.db.session import get_session
from app.dominios.estudo import servico
from app.dominios.estudo.modelos.questao import Questao
from tests.apoio import na_sessao
from tests.test_simulado_edital import _topico

pytestmark = pytest.mark.ui

TEXTO = """**Errado.** "Múltiplos valores" descreve o atributo **multivalorado**.

### Entenda
Um atributo **composto** se divide em partes. Um atributo **multivalorado** guarda vários valores.

A questão trocou os dois nomes.

### Exemplo
Ficha da paciente Maria:

| Atributo | Conteúdo | Tipo |
|---|---|---|
| Endereço | Rua das Flores, 10 | composto |
| Telefone | 9999-1111 e 9999-2222 | multivalorado |

1. Endereço se divide em rua e número.
2. `telefone` se repete.

```
SELECT telefone
FROM paciente
```

### Pegadinha
São **partes** de uma informação ou **várias** do mesmo tipo?

### Para lembrar
Composto se divide; multivalorado se repete."""


async def test_explicacao_em_secoes(painel):
    topico = await _topico("Matemática e raciocínio lógico", "MMC e MDC", 1)
    q = (await na_sessao(servico.listar, topico_id=topico))[1][0]
    async with get_session() as s:
        await s.execute(update(Questao).where(Questao.id == q.id).values(explicacao=TEXTO))
        await s.commit()

    base = "/".join(painel.url.split("/")[:3])
    await painel.goto(f"{base}/revisar?questao={q.id}")
    await painel.click('button:has-text("Certo")')
    confirmar = painel.locator('button:has-text("Conferir"), button:has-text("Responder")')
    if await confirmar.count():
        await confirmar.first.click()
    # Errei a primeira: a tela pode pedir outra tentativa antes de revelar.
    revelar = painel.locator('button:has-text("resposta")')
    titulo = painel.locator("h3", has_text="Entenda")
    await titulo.or_(revelar).first.wait_for()
    if not await titulo.count():
        await revelar.first.click()
    await titulo.wait_for()

    assert await painel.locator("h3").all_inner_texts() == [
        "Entenda", "Exemplo", "Pegadinha", "Para lembrar"]
    exemplo = painel.locator("section", has=painel.locator("h3", has_text="Exemplo"))
    assert await exemplo.locator("tbody tr").count() == 2
    assert await exemplo.locator("ol li").count() == 2
    assert "SELECT telefone" in await exemplo.locator("pre").inner_text()
    corpo = await painel.locator("main").inner_text()
    assert "###" not in corpo and "**" not in corpo and "```" not in corpo
    if destino := os.environ.get("FOTO"):
        await painel.locator("section").last.scroll_into_view_if_needed()
        await painel.screenshot(path=destino, full_page=True)
