"""Modelos gratuitos, pelo FreeLLMAPI desta máquina (`docker-compose.yml`).

Ele fala o formato da OpenAI e escolhe, entre os serviços que eu cadastrei no
painel (:3001), um que ainda tenha cota. Aqui só chegam os agentes de
`LIVRE_AGENTES`; se ele falhar, o gateway manda o mesmo pedido ao Claude.
"""
from __future__ import annotations

import httpx

from app.config import settings
from app.llm.providers.claude_cli import _SISTEMA, _SISTEMA_JSON
from app.llm.tipos import LLMIndisponivel, RespostaCrua


class LivreProvider:
    nome = "livre"

    def __init__(self, transporte: httpx.AsyncBaseTransport | None = None) -> None:
        self._transporte = transporte  # só os testes passam

    async def gerar(
        self,
        prompt: str,
        *,
        modelo: str,
        json_mode: bool = False,
        temperatura: float | None = None,
        opcoes: dict | None = None,
    ) -> RespostaCrua:
        corpo: dict = {
            "model": modelo,
            "messages": [
                {"role": "system", "content": _SISTEMA + (_SISTEMA_JSON if json_mode else "")},
                {"role": "user", "content": prompt},
            ],
        }
        if temperatura is not None:
            corpo["temperature"] = temperatura
        try:
            async with httpx.AsyncClient(
                base_url=settings.livre_url,
                timeout=settings.livre_timeout_s,
                transport=self._transporte,
            ) as client:
                resp = await client.post(
                    "/v1/chat/completions",
                    json=corpo,
                    headers={"Authorization": f"Bearer {settings.livre_chave}"},
                )
        except httpx.HTTPError as e:
            raise LLMIndisponivel(f"FreeLLMAPI não respondeu ({type(e).__name__})") from e

        try:
            d = resp.json()
            if resp.status_code != 200:
                raise LLMIndisponivel(
                    f"FreeLLMAPI recusou ({resp.status_code}): {str(d.get('error'))[:300]}"
                )
            escolha = d["choices"][0]
            texto = escolha["message"].get("content") or ""
        except (ValueError, KeyError, IndexError, TypeError, AttributeError) as e:
            raise LLMIndisponivel(
                f"FreeLLMAPI devolveu resposta ilegível ({resp.status_code})"
            ) from e

        # Texto cortado no limite do modelo parece pronto e não está.
        if escolha.get("finish_reason") == "length":
            raise LLMIndisponivel("o modelo gratuito cortou a resposta no meio")

        uso = d.get("usage") or {}
        return RespostaCrua(
            texto=texto,
            # Quem de fato escreveu ("groq/…"), e não o "auto" que foi pedido.
            modelo=resp.headers.get("x-routed-via") or d.get("model") or modelo,
            tokens_input=uso.get("prompt_tokens"),
            tokens_output=uso.get("completion_tokens"),
            finish_reason=escolha.get("finish_reason"),
        )

    async def embedar(self, textos: list[str], *, modelo: str) -> list[list[float]]:
        raise LLMIndisponivel("Embedding é sempre local (bge-m3).")
