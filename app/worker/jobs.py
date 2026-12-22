"""O que o worker faz. Cada job é uma função async normal.

Regra de job neste projeto: **função fina que chama serviço**. A lógica mora em
`app/dominios/candidatura/`, e o job só orquestra e mede. Assim o mesmo trabalho roda
pela CLI, pelo teste e pelo worker sem três implementações.
"""
from __future__ import annotations

from datetime import UTC, datetime

from app.core.db.observability import registrar_evento
from app.core.db.session import na_sessao
from app.core.logger import get_logger
from app.dominios.candidatura import caixa, certificados, vagas
from app.worker import vida

logger = get_logger()


async def bater_ponto(ctx: dict) -> str:
    """"Estou aqui." O batimento que faz o painel saber que o worker existe.

    A periodicidade dele é escolhida pela tela (quero saber rápido que o worker
    caiu). Ver `app/worker/vida.py`.
    """
    agora = datetime.now(UTC).isoformat()
    await vida.marcar_vivo(agora)
    return agora


async def ler_emails(ctx: dict) -> int:
    """As respostas das empresas entram sozinhas nas candidaturas."""
    try:
        novas = await caixa.verificar()
    except caixa.EmailErro as e:
        await registrar_evento("worker.email", status="erro", detalhe=str(e))
        logger.warning(f"E-mail: {e}")
        return 0
    if novas:
        await registrar_evento("worker.email", status="ok", detalhe=f"{novas} mensagem(ns)")
    return novas


async def cadastrar_certificados(ctx: dict) -> int:
    """PDF novo em data/certificados entra sozinho no perfil."""
    entraram = await certificados.cadastrar_novos()
    if entraram:
        await registrar_evento(
            "worker.certificados", status="ok", detalhe=", ".join(entraram)[:300]
        )
    return len(entraram)


async def marcar_followup(ctx: dict) -> int:
    """Candidatura enviada e esquecida vira item de lista, uma vez por dia.

    É a coisa que o sistema faz e eu nunca faria: currículo dá para escrever à
    mão em uma hora; lembrar da vaga de três semanas atrás, não.
    """
    marcadas = await na_sessao(vagas.marcar_sem_retorno)
    if marcadas:
        await registrar_evento(
            "worker.followup", status="ok", detalhe=f"{marcadas} candidatura(s) sem retorno"
        )
        logger.info(f"{marcadas} candidatura(s) entraram no follow-up")
    return marcadas
