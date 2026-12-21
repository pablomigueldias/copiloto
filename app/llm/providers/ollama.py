"""Provider do Ollama — só embedding.

O LLM local saiu em 17/12/2026; ficou o `bge-m3`, que faz os vetores da busca.
HTTP puro, sem SDK: é um endpoint e um JSON de resposta.
"""
from __future__ import annotations

import httpx

from app.config import settings
from app.llm.tipos import LLMIndisponivel, RespostaCrua
from app.utils.logger import get_logger

logger = get_logger()

# O bge-m3 herda o OLLAMA_CONTEXT_LENGTH global (8192) e tenta reservar ~4,7 GB
# de buffer CUDA, que faltariam ao Whisper. Chunk de RAG não chega perto de 2048.
EMBED_NUM_CTX = 2048


class OllamaProvider:
    nome = "ollama"

    def __init__(self, host: str | None = None, timeout_s: float | None = None) -> None:
        self.host = host or settings.ollama_host
        self.timeout_s = timeout_s or settings.ollama_timeout_s

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(base_url=self.host, timeout=self.timeout_s)

    async def gerar(
        self,
        prompt: str,
        *,
        modelo: str,
        json_mode: bool = False,
        temperatura: float | None = None,
        opcoes: dict | None = None,
    ) -> RespostaCrua:
        raise LLMIndisponivel("O Ollama só faz embedding; quem escreve é o Claude.")

    async def embedar(self, textos: list[str], *, modelo: str) -> list[list[float]]:
        if not textos:
            return []
        try:
            async with self._client() as client:
                resp = await client.post(
                    "/api/embed",
                    json={
                        "model": modelo,
                        "input": textos,
                        "options": {"num_ctx": EMBED_NUM_CTX},
                    },
                )
        except (httpx.TimeoutException, httpx.NetworkError, httpx.ConnectError) as e:
            raise LLMIndisponivel(f"Ollama não respondeu ({type(e).__name__}): {e}") from e

        if resp.status_code != 200:
            raise LLMIndisponivel(f"Embedding falhou ({resp.status_code}): {resp.text[:300]}")

        d = resp.json()
        if "error" in d:
            raise LLMIndisponivel(f"Embedding: {d['error'][:300]}")
        return d["embeddings"]

    async def disponivel(self) -> bool:
        try:
            async with self._client() as client:
                return (await client.get("/api/version")).status_code == 200
        except Exception:
            return False
