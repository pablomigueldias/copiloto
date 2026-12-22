"""Respostas prontas, de `exemplos/llm/`: o sistema inteiro sem login nenhum.

Cada arquivo é `<agente>.<ext>` ou `<agente>@<marca>.<ext>`; o segundo só vale
quando a marca aparece no pedido (a empresa da vaga, o slug do post). Pedido sem
arquivo falha dizendo isso: uma resposta sobre outra coisa enganaria mais.
"""
from __future__ import annotations

import re

from app.core.config import BASE_DIR
from app.core.llm.tipos import LLMIndisponivel, RespostaCrua

PASTA = BASE_DIR / "exemplos" / "llm"
_URL = re.compile(r"https?://[^\s\"')>\]]+")


class ExemploProvider:
    nome = "exemplo"

    async def gerar(
        self,
        prompt: str,
        *,
        modelo: str,  # o gateway manda o agente aqui
        json_mode: bool = False,
        temperatura: float | None = None,
        opcoes: dict | None = None,
    ) -> RespostaCrua:
        pedido = prompt.lower()
        # Com marca primeiro: a resposta específica ganha da geral.
        for arquivo in sorted(PASTA.glob("*"), key=lambda a: "@" not in a.name):
            agente, _, marca = arquivo.stem.partition("@")
            if agente == modelo and marca in pedido:
                texto = arquivo.read_text(encoding="utf-8")
                return RespostaCrua(texto=texto, modelo=modelo, links=_URL.findall(texto))
        raise LLMIndisponivel(
            f"modo demo: não há resposta pronta de '{modelo}' para isto. "
            "Com o Claude Code logado, use LLM_PROVIDER=claude"
        )
