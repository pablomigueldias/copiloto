"""O ponto único de LLM do sistema.

Nenhum agente fala com um modelo direto: todo mundo passa por `gerar()`. Foi a
ausência disso no repo antigo que produziu quatro caminhos diferentes de
chamada, dos quais só um gravava observabilidade — justamente o pago, deixando
cego o caminho que mais erra.

Quatro responsabilidades, nesta ordem:

1. roteamento por tarefa      — o modelo certo, sem o chamador saber o nome dele
2. JSON com retry e reprompt  — devolve dict válido ou erro explícito
3. circuit breaker por modelo — serviço caído não vira 200 timeouts em fila
4. observabilidade sempre     — sucesso e falha, um registro por chamada

## Quem atende

O Claude, pelo `claude -p` (login da assinatura, sem chave): Haiku no leve,
Sonnet no geral, Opus só nos agentes de `CLAUDE_DETALHADO`. O Ollama ficou só
com o embedding da busca. LLM local e Gemini saíram em 17/12/2026.

Currículo e texto (`LIVRE_AGENTES`) tentam antes os modelos gratuitos do
FreeLLMAPI, para poupar o limite do Claude, que fica de reserva.
"""
from __future__ import annotations

import asyncio
import json
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

from app.config import settings
from app.db.observability import AiCallRecord, registrar_ai_call
from app.llm.json_extract import extrair_json
from app.llm.providers.claude_cli import ClaudeCliProvider
from app.llm.providers.livre import LivreProvider
from app.llm.providers.ollama import OllamaProvider
from app.llm.tipos import (
    JSONInvalido,
    LLMCircuitoAberto,
    LLMErro,
    LLMIndisponivel,
    LLMResult,
    Provider,
    Rota,
    Tarefa,
)
from app.utils.logger import get_logger

logger = get_logger()

# Um lote de embedding por vez: é o único modelo que ainda disputa a placa, e
# com o Whisper. Chamada de API não entra aqui — não usa VRAM.
_semaforo = asyncio.Semaphore(1)

_providers: dict[str, Provider] = {
    "ollama": OllamaProvider(),
    "claude": ClaudeCliProvider(),
    "livre": LivreProvider(),
}
_forcado: Provider | None = None


def usar_provider(p: Provider | None) -> None:
    """Manda tudo para este provider — usado pelos testes e pelo bake-off.

    `None` devolve o normal. Um teste que troca o provider quer que **nenhuma**
    chamada escape para a rede.
    """
    global _forcado
    _forcado = p


def _obter(nome: str) -> Provider:
    return _forcado if _forcado is not None else _providers[nome]


def rota(tarefa: Tarefa, agente: str | None = None) -> Rota:
    """Qual modelo do Claude atende cada tarefa, e em que forma ela responde.

    Lida do settings a cada chamada, e não congelada no import: trocar de modelo
    é editar o `.env` e reiniciar, nunca mexer em código.
    """
    if tarefa in ("classificar", "extrair"):
        # Saída estruturada, temperatura baixa: aqui criatividade é defeito.
        r = Rota(modelo=settings.claude_modelo_extracao, json_mode=True, temperatura=0.1)
    elif tarefa == "compreender":
        # Também devolve JSON, mas "extrair" é achar o que está escrito, e isto
        # é ler 3.000 palavras e dizer do que elas tratam: leva o modelo maior.
        r = Rota(modelo=settings.claude_modelo, json_mode=True, temperatura=0.1)
    else:
        r = Rota(modelo=settings.claude_modelo, temperatura=0.7)

    # O agente entra porque a tarefa sozinha não separa: `redigir` é tanto o
    # bloco da aula quanto uma mensagem curta de prospecção.
    if agente and any(agente.startswith(p) for p in settings.claude_detalhado_list):
        r.modelo = settings.claude_modelo_detalhado
    return r


def usa_livre(agente: str) -> bool:
    """Se este agente tenta o modelo gratuito antes do Claude."""
    return bool(settings.livre_chave) and any(
        agente.startswith(p) for p in settings.livre_agentes_list
    )


# ── Circuit breaker ───────────────────────────────────────────────
# Por minutos, e não pelo dia: rede que piscou não justifica mais que isso.


@dataclass(slots=True)
class _Breaker:
    falhas: int = 0
    aberto_ate: datetime | None = None


_breakers: dict[str, _Breaker] = {}


def _checar_breaker(modelo: str) -> None:
    b = _breakers.get(modelo)
    if b and b.aberto_ate and datetime.now(UTC) < b.aberto_ate:
        raise LLMCircuitoAberto(
            f"Circuito aberto para '{modelo}' até {b.aberto_ate:%H:%M:%S} "
            f"({b.falhas} falhas seguidas)"
        )


def _registrar_falha(modelo: str) -> None:
    b = _breakers.setdefault(modelo, _Breaker())
    b.falhas += 1
    if b.falhas >= settings.llm_breaker_falhas:
        b.aberto_ate = datetime.now(UTC) + timedelta(minutes=settings.llm_breaker_minutos)
        logger.warning(
            f"Circuito ABERTO para '{modelo}' por {settings.llm_breaker_minutos} min "
            f"após {b.falhas} falhas seguidas"
        )


def _registrar_sucesso(modelo: str) -> None:
    _breakers.pop(modelo, None)


def resetar_breakers() -> None:
    _breakers.clear()


# ── Validação do JSON ─────────────────────────────────────────────


def _validar_schema(dado: dict | list, schema: dict) -> str | None:
    """Checagem mínima de forma. Devolve a queixa, ou None se está bom.

    Não é JSON Schema completo de propósito: o que o retry precisa saber é
    "faltou chave" ou "veio do tipo errado". Sem isso, `{"erro": "não sei"}`
    passa como sucesso — que era exatamente o buraco do repo antigo.
    """
    obrigatorias = schema.get("required") or list((schema.get("properties") or {}).keys())
    if not isinstance(dado, dict):
        return "a resposta precisa ser um objeto JSON, não uma lista"

    faltando = [k for k in obrigatorias if k not in dado]
    if faltando:
        return f"faltam as chaves obrigatórias: {', '.join(faltando)}"

    tipos = {
        "string": str,
        "number": (int, float),
        "integer": int,
        "boolean": bool,
        "array": list,
        "object": dict,
    }
    for chave, regra in (schema.get("properties") or {}).items():
        esperado = tipos.get(regra.get("type", ""))
        if esperado and chave in dado and not isinstance(dado[chave], esperado):
            return f"a chave '{chave}' deveria ser {regra['type']}"
    return None


def _desembrulhar(dado: dict | list, schema: dict) -> dict | list:
    """Tira o envelope que o modelo pequeno adora inventar.

    Pedido `{senioridade, requisitos}`, o phi4-mini devolve
    `{"vaga": {"senioridade": ..., "requisitos": ...}}` com teimosia — e
    reprompt não resolve, porque com temperatura baixa ele repete a mesma
    resposta. É regra, não julgamento: se o objeto tem uma única chave e lá
    dentro estão as chaves pedidas, o envelope some aqui mesmo.
    """
    if not isinstance(dado, dict) or len(dado) != 1:
        return dado
    obrigatorias = schema.get("required") or list((schema.get("properties") or {}).keys())
    (interno,) = dado.values()
    if isinstance(interno, dict) and any(k in interno for k in obrigatorias):
        return interno
    return dado


def _reprompt(prompt: str, saida: str, queixa: str, schema: dict | None) -> str:
    partes = [
        prompt,
        "\n\n---\nSua resposta anterior foi rejeitada.",
        f"Você respondeu:\n{saida[:1500]}",
        f"Problema: {queixa}",
        "Responda AGORA apenas com o JSON válido, com as chaves pedidas no nível "
        "raiz (sem envelope), sem texto antes ou depois, sem cerca de código e "
        "sem comentários.",
    ]
    if schema:
        partes.insert(-1, f"O formato exigido é:\n{json.dumps(schema, ensure_ascii=False)}")
    return "\n".join(partes)


# ── Gateway ───────────────────────────────────────────────────────


@dataclass(slots=True)
class _Tentativa:
    texto: str = ""
    queixa: str = ""
    modelo: str = ""
    campos: dict = field(default_factory=dict)


async def _tentar(
    prompt: str,
    *,
    r: Rota,
    destino: str,
    modelo_usado: str,
    agente: str,
    tarefa: Tarefa,
    json_schema: dict | None,
    tentativas_max: int,
    temperatura: float | None,
) -> tuple[LLMResult | None, Exception | None, _Tentativa]:
    """O laço de tentativas. Não grava observabilidade: quem grava é `gerar`.
    """
    quer_json = json_schema is not None
    t0 = time.perf_counter()
    ultimo = _Tentativa()
    resultado: LLMResult | None = None
    erro: Exception | None = None
    tentativa = 0
    prompt_atual = prompt
    provider = _obter(destino)

    while tentativa < tentativas_max:
        tentativa += 1
        base = temperatura if temperatura is not None else r.temperatura
        try:
            cru = await provider.gerar(
                prompt_atual,
                modelo=modelo_usado,
                json_mode=quer_json or r.json_mode,
                # Sobe a cada retentativa: com temperatura 0.1 o modelo
                # devolve exatamente a mesma resposta errada, e o retry vira
                # três vezes o mesmo custo pelo mesmo erro.
                temperatura=(
                    None if base is None else min(base + 0.2 * (tentativa - 1), 0.9)
                ),
                opcoes=r.opcoes or None,
            )
        except LLMIndisponivel as e:
            # Servidor fora não melhora com reprompt: falha na hora.
            erro = e
            break

        ultimo = _Tentativa(
            texto=cru.texto,
            campos={
                "tokens_input": cru.tokens_input,
                "tokens_output": cru.tokens_output,
                "finish_reason": cru.finish_reason,
                "thinking_chars": len(cru.thinking),
                "links": cru.links,
            },
        )
        if destino == "livre":
            modelo_usado = ultimo.modelo = cru.modelo

        if not quer_json:
            if not cru.texto.strip():
                ultimo.queixa = "resposta vazia"
                continue
            resultado = LLMResult(
                texto=cru.texto,
                modelo=modelo_usado,
                latencia_ms=int((time.perf_counter() - t0) * 1000),
                tentativas=tentativa,
                **ultimo.campos,
            )
            break

        dado = extrair_json(cru.texto)
        if dado is not None:
            dado = _desembrulhar(dado, json_schema)
        queixa = "não veio JSON válido" if dado is None else _validar_schema(dado, json_schema)
        if queixa:
            ultimo.queixa = queixa
            logger.warning(
                f"[{agente}/{tarefa}] JSON rejeitado na tentativa {tentativa}: {queixa}"
            )
            prompt_atual = _reprompt(prompt, cru.texto, queixa, json_schema)
            continue

        resultado = LLMResult(
            texto=cru.texto,
            json=dado,
            modelo=modelo_usado,
            latencia_ms=int((time.perf_counter() - t0) * 1000),
            tentativas=tentativa,
            **ultimo.campos,
        )
        break

    if resultado is None and erro is None:
        erro = JSONInvalido(
            f"{tentativas_max} tentativas sem JSON válido ({ultimo.queixa}). "
            f"Última saída: {ultimo.texto[:300]!r}"
        )

    if resultado is not None:
        resultado.latencia_ms = int((time.perf_counter() - t0) * 1000)
    return resultado, erro, ultimo


async def gerar(
    prompt: str,
    *,
    tarefa: Tarefa,
    agente: str,
    json_schema: dict | None = None,
    max_tentativas: int | None = None,
    alvo_ref: str | None = None,
    modelo: str | None = None,
    temperatura: float | None = None,
    web: bool = False,
    arquivo: Path | None = None,
) -> LLMResult:
    """Gera texto (ou JSON) com o modelo da tarefa.

    Levanta `JSONInvalido` se pediram JSON e o modelo não entregou depois dos
    reprompts, e `LLMIndisponivel` se nenhum destino respondeu. Nunca devolve
    resultado meio-válido: quem chama trata a exceção ou confia no retorno.

    `web` deixa o Claude pesquisar na internet. Só para prompt montado aqui: texto
    de terceiro não entra numa chamada que fala com a rede.

    `arquivo` deixa o Claude ler aquele arquivo (um PDF, por exemplo), e só ele.
    O modelo gratuito não lê arquivo, por isso a chamada vai direto ao Claude.

    Os agentes de `LIVRE_AGENTES` tentam o modelo gratuito e, se ele falhar, o
    Claude. Depois do Claude não há outro destino: a exceção sobe e quem chamou
    decide (a transcrição, por exemplo, guarda o texto limpo).
    """
    # Antes de tudo: o texto de um agente bloqueado não chega a processo nenhum.
    # Com provider forçado (teste) nada sai da máquina, então não há o que barrar.
    if _forcado is None and any(agente.startswith(p) for p in settings.claude_bloqueado_list):
        raise LLMIndisponivel(f"'{agente}' não usa o Claude: dados de clientes (CLAUDE_BLOQUEADO)")

    r = rota(tarefa, agente)
    if web:
        r.opcoes = {**(r.opcoes or {}), "web": True}
    if arquivo:
        r.opcoes = {**(r.opcoes or {}), "arquivo": str(arquivo)}
    pedido = {
        "prompt": prompt, "r": r, "agente": agente, "tarefa": tarefa,
        "json_schema": json_schema, "temperatura": temperatura, "alvo_ref": alvo_ref,
    }
    tentativas = max_tentativas or settings.llm_max_tentativas

    # Modelo pedido pelo nome, ou provider forçado por teste: um destino só.
    if modelo is None and _forcado is None and not arquivo and usa_livre(agente):
        try:
            return await _chamar(
                destino="livre",
                alvo=settings.livre_modelo,
                # Uma correção e chega: insistir custa mais que passar ao Claude.
                tentativas_max=min(tentativas, 2),
                **pedido,
            )
        except LLMErro as e:
            logger.warning(f"[{agente}] modelo gratuito falhou, vai ao Claude: {e}")

    return await _chamar(
        destino="claude", alvo=modelo or r.modelo, tentativas_max=tentativas, **pedido
    )


async def _chamar(
    *,
    destino: str,
    alvo: str,
    prompt: str,
    r: Rota,
    agente: str,
    tarefa: Tarefa,
    json_schema: dict | None,
    tentativas_max: int,
    temperatura: float | None,
    alvo_ref: str | None,
) -> LLMResult:
    """Uma ida a um destino, com breaker e registro."""
    _checar_breaker(alvo)

    t0 = time.perf_counter()
    resultado, erro, ultimo = await _tentar(
        prompt,
        r=r,
        destino=destino,
        modelo_usado=alvo,
        agente=agente,
        tarefa=tarefa,
        json_schema=json_schema,
        tentativas_max=tentativas_max,
        temperatura=temperatura,
    )

    # Grava em todo desfecho. Uma falha de LLM que não deixa rastro é uma hora
    # de depuração depois.
    await registrar_ai_call(
        AiCallRecord(
            agente=agente,
            tarefa=tarefa,
            # Quem de fato atendeu: com o provider forçado por um teste, os dois
            # divergem.
            provider=getattr(_obter(destino), "nome", destino),
            modelo=ultimo.modelo or alvo,
            prompt=prompt,
            resposta=ultimo.texto or None,
            tokens_input=ultimo.campos.get("tokens_input"),
            tokens_output=ultimo.campos.get("tokens_output"),
            latencia_ms=int((time.perf_counter() - t0) * 1000),
            sucesso=erro is None,
            finish_reason=ultimo.campos.get("finish_reason"),
            erro=f"{type(erro).__name__}: {erro}" if erro else None,
            alvo_ref=alvo_ref,
        )
    )

    if erro is not None:
        _registrar_falha(alvo)
        raise erro
    _registrar_sucesso(alvo)
    assert resultado is not None
    return resultado


async def embedar(textos: list[str], *, modelo: str | None = None) -> list[list[float]]:
    """Vetores para o RAG. Em lote — uma chamada por texto seria absurdo.

    Sempre local: o índice é bge-m3 de 1024 dimensões, e trocar o embedder
    significaria reindexar 2.099 chunks e migrar a coluna do pgvector.
    """
    async with _semaforo:
        provider = _obter("ollama")
        return await provider.embedar(textos, modelo=modelo or settings.ollama_model_embedding)


__all__ = [
    "JSONInvalido",
    "LLMErro",
    "LLMIndisponivel",
    "LLMResult",
    "embedar",
    "gerar",
    "rota",
    "usar_provider",
]
