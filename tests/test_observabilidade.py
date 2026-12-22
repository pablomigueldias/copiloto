"""Observabilidade: grava sempre, e nunca derruba quem chamou."""

from app.core.db.observability import (
    AiCallRecord,
    registrar_ai_call,
    registrar_evento,
    stats,
)


async def test_registra_chamada_e_soma_nas_stats():
    await registrar_ai_call(
        AiCallRecord(
            agente="candidatura",
            tarefa="redigir",
            provider="claude",
            modelo="sonnet",
            prompt="p",
            resposta="r",
            tokens_input=100,
            tokens_output=50,
            latencia_ms=1200,
            alvo_ref="vaga:abc",
        )
    )
    s = await stats()
    assert s["ai_calls_total"] == 1
    assert s["tokens_total"] == 150
    assert s["latencia_media_ms"] == 1200


async def test_registra_falha():
    await registrar_ai_call(
        AiCallRecord(provider="ollama", modelo="qwen3:8b", sucesso=False, erro="timeout")
    )
    s = await stats()
    assert s["ai_calls_falhas"] == 1


async def test_registra_evento_de_pipeline():
    await registrar_evento("ingestao", status="ok", duracao_ms=42, alvo_ref="obsidian:nota.md")
    assert (await stats())["pipeline_events_total"] == 1


async def test_nao_guarda_payload_quando_desligado(monkeypatch):
    from app.core.config import settings
    from app.core.db.models.ai_call import AiCall
    from app.core.db.session import get_session

    monkeypatch.setattr(settings, "observ_store_payloads", False)
    await registrar_ai_call(
        AiCallRecord(provider="ollama", modelo="qwen3:4b", prompt="segredo", resposta="segredo")
    )

    async with get_session() as session:
        from sqlalchemy import select

        call = await session.scalar(select(AiCall))
    assert call.prompt is None
    assert call.resposta is None
    # As métricas continuam: o que se perde é só o conteúdo.
    assert call.prompt_chars == len("segredo")


# ── Custo ─────────────────────────────────────────────────────────


async def test_chamada_da_assinatura_nao_vira_custo_zero():
    await registrar_ai_call(
        AiCallRecord(provider="claude", modelo="sonnet", tokens_input=1000, tokens_output=500)
    )
    s = await stats()
    # O painel diz "não sei", não "custou nada".
    assert s["custo_usd_estimado"] is None
    assert s["ai_calls_sem_preco"] == 1
