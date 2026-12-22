"""Rota do painel — `/api/painel`.

Um endpoint que devolve tudo que a tela pinta. Seis `fetch` em paralelo para
montar uma página seriam seis conexões, seis autenticações e seis chances de a
tela mostrar números de momentos diferentes.

Cada bloco degrada sozinho: se um quebrar, ele vem com `erro` e o resto da tela
continua funcionando. Painel que não abre porque uma parte do
sistema caiu é painel inútil justamente na hora em que ele seria útil.
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select

from app.core.auth.dependencia import usuario_atual
from app.core.db.models.ai_call import AiCall
from app.core.db.models.auth.usuario import Usuario
from app.core.db.session import get_session, na_sessao
from app.core.logger import get_logger
from app.dominios.candidatura import metricas as painel_candidatura
from app.worker import vida

logger = get_logger()

UsuarioLogado = Annotated[Usuario, Depends(usuario_atual)]

router = APIRouter(prefix="/api/painel", tags=["painel"])


async def _saude() -> dict:
    """Está tudo de pé? A pergunta que se faz antes de olhar qualquer número."""
    async with get_session() as session:
        ultima_atividade = await session.scalar(select(func.max(AiCall.created_at)))

    # O worker está vivo? Ver `app/worker/vida.py` para o porquê de o batimento
    # morar no Redis.
    worker_visto_em = await vida.visto_em()

    return {
        "worker": worker_visto_em is not None,
        "worker_visto_em": worker_visto_em,
        "ultima_atividade": ultima_atividade.isoformat() if ultima_atividade else None,
    }


async def _modelo() -> dict:
    """Uso do LLM nas últimas 24 h — e as últimas chamadas, com o desfecho."""
    desde = datetime.now(UTC) - timedelta(hours=24)

    async with get_session() as session:
        agregado = (
            await session.execute(
                select(
                    func.count(AiCall.id),
                    func.sum(func.coalesce(AiCall.tokens_input, 0) + func.coalesce(AiCall.tokens_output, 0)),
                    func.avg(AiCall.latencia_ms),
                    func.count(AiCall.id).filter(AiCall.sucesso.is_(False)),
                ).where(AiCall.created_at >= desde)
            )
        ).one()
        ultimas = (
            await session.scalars(
                select(AiCall).order_by(AiCall.created_at.desc()).limit(6)
            )
        ).all()

    chamadas, tokens, latencia, falhas = agregado
    return {
        "chamadas_24h": int(chamadas or 0),
        "tokens_24h": int(tokens or 0),
        "latencia_media_ms": int(latencia) if latencia else None,
        "falhas_24h": int(falhas or 0),
        "ultimas": [
            {
                "agente": c.agente,
                "tarefa": c.tarefa,
                "modelo": c.modelo,
                "latencia_ms": c.latencia_ms,
                "sucesso": c.sucesso,
                "created_at": c.created_at.isoformat(),
            }
            for c in ultimas
        ],
    }


async def _candidaturas() -> dict:
    m = await na_sessao(painel_candidatura.calcular)
    return {
        "funil": m.funil,
        "por_status": m.por_status,
        "taxa_resposta": m.taxa_resposta,
        "dias_ate_resposta": m.dias_ate_resposta,
        "followup_vencido": m.followup_vencido,
        "para_fazer": m.para_fazer,
        "score_medio": m.score_medio,
        "paradas": m.paradas[:5],
        "gaps_frequentes": m.gaps_frequentes[:8],
    }


BLOCOS: tuple[str, ...] = ("saude", "candidaturas", "modelo")


def _bloco(nome: str):
    """A função do bloco, resolvida **na hora da chamada**.

    Guardar a função direto num dicionário congelaria a referência no import:
    trocar `_modelo` por um duplo (é o que o teste do bloco quebrado faz)
    não teria efeito nenhum, e o painel deixaria de ser testável justamente na
    parte que existe para mostrar defeito.
    """
    return globals()[f"_{nome}"]


@router.get("", summary="Tudo que a tela mostra, num request")
async def get_painel(usuario: UsuarioLogado, blocos: str | None = None) -> dict:
    """Os blocos do painel. `?blocos=saude,modelo` traz só os pedidos.

    O filtro existe desde que as candidaturas ganharam página própria: cada
    bloco custa consulta ao banco, e `/candidaturas/` não tem onde pintar
    o modelo. Buscar todos a cada 15 s para jogar fora o que não aparece é
    trabalho que ninguém vê.

    Sem o parâmetro vêm todos — o contrato antigo continua valendo para quem
    chama a API de fora da tela.
    """
    pedidos = [n.strip() for n in (blocos or "").split(",") if n.strip()]
    desconhecidos = [n for n in pedidos if n not in BLOCOS]
    if desconhecidos:
        raise HTTPException(
            status_code=422,
            detail=f"Bloco desconhecido: {', '.join(desconhecidos)}. "
            f"Conhecidos: {', '.join(BLOCOS)}.",
        )
    escolhidos = pedidos or list(BLOCOS)

    saida: dict = {"usuario": {"nome": usuario.nome, "email": usuario.email}}

    # Um bloco quebrado não pode derrubar a tela inteira: o painel é o que se
    # olha justamente quando alguma coisa está errada.
    for nome in escolhidos:
        try:
            saida[nome] = await _bloco(nome)()
        except Exception as e:  # noqa: BLE001
            logger.warning(f"Painel: bloco '{nome}' falhou ({type(e).__name__}: {e})")
            saida[nome] = {"erro": f"{type(e).__name__}: {e}"}

    return saida
