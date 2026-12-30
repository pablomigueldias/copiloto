"""Lê a caixa de e-mail atrás de resposta de candidatura.

Só leitura: a pasta é aberta em modo `readonly` e a mensagem continua não lida.
O que não parece processo seletivo é descartado aqui, sem ser guardado nem
mandado a modelo nenhum.
"""
from __future__ import annotations

import asyncio
import email
import email.policy
import email.utils
import html
import imaplib
import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from urllib.parse import urlsplit

from sqlalchemy import select, text

from app.core.config import DATA_DIR, settings
from app.core.db.session import get_session
from app.core.llm.tipos import LLMErro
from app.core.logger import get_logger
from app.dominios.candidatura import acompanhamento
from app.dominios.candidatura.modelos.vaga import Vaga
from app.dominios.candidatura.perfil import normalizar

logger = get_logger()

DIAS_PARA_TRAS = 30       # na primeira leitura
MAX_POR_VEZ = 200
MAX_BYTES = 200_000       # anexo não interessa
_TRAVA = 820_020          # advisory lock: API e worker não leem ao mesmo tempo

# Palavra de empresa que não distingue uma da outra.
_GENERICAS = {
    "brasil", "brazil", "consulting", "consultoria", "tecnologia", "tech", "ltda",
    "grupo", "group", "solucoes", "servicos", "sistemas", "digital", "software",
    "company", "the", "labs", "vagas", "dados", "banco",
}
# Fim de endereço que não é nome de site.
_FINAIS = {"com", "br", "app", "io", "net", "org", "co", "ai", "jobs", "dev", "tech", "work"}
_PROCESSO = re.compile(
    r"candidatur|processo seletivo|entrevista|recrutament|recruit|sua inscricao|"
    r"interview|your application|teste tecnico|desafio tecnico"
)
_PROPAGANDA = re.compile(
    r"newsletter|alerta de vaga|vagas (para voce|recomendad|semelhant|parecid|novas)|"
    r"novas vagas|job alert|jobs? (for you|recommend)"
)


class EmailErro(Exception):
    """Mensagem pronta para a tela."""


@dataclass(slots=True)
class Recebido:
    uid: int
    ref: str
    de: str
    assunto: str
    texto: str
    em: datetime


def configurado() -> bool:
    return bool(settings.email_usuario and settings.email_senha)


def _corpo(msg: EmailMessage) -> str:
    parte = msg.get_body(preferencelist=("plain", "html"))
    if parte is None:
        return ""
    try:
        bruto = parte.get_content()
    except (LookupError, ValueError):  # charset que o Python não conhece
        bruto = (parte.get_payload(decode=True) or b"").decode("utf-8", "replace")
    if parte.get_content_type() == "text/html":
        bruto = re.sub(r"(?is)<(style|script|head)\b.*?</\1>", " ", bruto)
        bruto = re.sub(r"(?i)<(br|/p|/div|/tr|/li)\b[^>]*>", "\n", bruto)
        bruto = html.unescape(re.sub(r"<[^>]+>", " ", bruto))
    bruto = re.sub(r"[ \t\xa0\u200c\u200b]+", " ", bruto)
    return re.sub(r"\s*\n\s*(\n\s*)*", "\n", bruto).strip()


def interpretar(uid: int, bruto: bytes) -> Recebido:
    msg = email.message_from_bytes(bruto, policy=email.policy.default)
    try:
        em = email.utils.parsedate_to_datetime(str(msg["Date"]))
        em = em if em.tzinfo else em.replace(tzinfo=UTC)
    except (TypeError, ValueError):
        em = datetime.now(UTC)
    return Recebido(
        uid=uid,
        ref=str(msg["Message-ID"] or f"uid:{uid}").strip(),
        de=str(msg["From"] or ""),
        assunto=str(msg["Subject"] or ""),
        texto=_corpo(msg),
        em=min(em, datetime.now(UTC)),
    )


# ── De qual vaga é ────────────────────────────────────────────────


def _tem(termo: str, texto: str) -> bool:
    return bool(re.search(rf"(?<![a-z0-9]){re.escape(termo)}(?![a-z0-9])", texto))


def sites_da_vaga(v: Vaga) -> list[str]:
    """Os sites por onde me candidatei: o do link e o "onde achei".

    `carreiras-datanova.inhire.app` → `inhire`: é ele quem costuma mandar o
    e-mail do processo, e não a empresa.
    """
    nomes = []
    partes = (urlsplit(v.link or "").hostname or "").split(".")
    while len(partes) > 1 and partes[-1] in _FINAIS:
        partes.pop()
    if partes[-1]:
        nomes.append(partes[-1])
    if v.fonte:
        nomes.append(normalizar(v.fonte))
    return [n for n in dict.fromkeys(nomes) if len(n) > 3]


def _achar(r: Recebido, abertas: list[Vaga]) -> tuple[Vaga | None, bool]:
    """A vaga de que o e-mail fala, só quando não há dúvida de qual é.

    O segundo valor diz se é palpite: só o site do remetente bateu, e o mesmo
    site manda e-mail de muitas empresas.
    """
    tudo = normalizar(f"{r.de} {r.assunto} {r.texto[:6000]}")
    de = r.de.lower()
    processo = parece_processo(r)
    pontos: list[tuple[int, Vaga]] = []
    for v in abertas:
        p = 0
        if v.contato_email and v.contato_email.lower() in de:
            p += 4
        empresa = normalizar(v.empresa or "")
        marcantes = [x for x in empresa.split() if len(x) > 2 and x not in _GENERICAS]
        if empresa and (_tem(empresa, tudo) or any(_tem(x, tudo) for x in marcantes)):
            p += 3
        if len(v.titulo) > 10 and _tem(normalizar(v.titulo), tudo):
            p += 2
        if processo and any(_tem(x, de) for x in sites_da_vaga(v)):
            p += 1
        if p:
            pontos.append((p, v))
    if not pontos:
        return None, False
    melhor = max(p for p, _ in pontos)
    ganhadoras = [v for p, v in pontos if p == melhor]
    return (ganhadoras[0], melhor == 1) if len(ganhadoras) == 1 else (None, False)


def parece_processo(r: Recebido) -> bool:
    assunto = normalizar(r.assunto)
    if _PROPAGANDA.search(assunto):
        return False
    return bool(_PROCESSO.search(f"{assunto} {normalizar(r.texto[:1500])}"))


# ── IMAP ──────────────────────────────────────────────────────────


def _arquivo():
    return DATA_DIR / "email_candidatura.json"


def _ponto() -> dict:
    try:
        return json.loads(_arquivo().read_text())
    except (OSError, ValueError):
        return {}


def conectar(usuario: str, senha: str) -> imaplib.IMAP4_SSL:
    try:
        caixa = imaplib.IMAP4_SSL(settings.email_host, 993, timeout=30)
    except OSError as e:
        raise EmailErro("Não consegui falar com o servidor de e-mail.") from e
    try:
        caixa.login(usuario, senha)
        caixa.select("INBOX", readonly=True)
    except (imaplib.IMAP4.error, UnicodeEncodeError) as e:
        caixa.shutdown()
        raise EmailErro("O e-mail recusou o usuário ou a senha.") from e
    return caixa


def _baixar(desde_uid: int, validade: int | None) -> tuple[int, list[Recebido]]:
    """As mensagens novas. Devolve também a validade dos UIDs da caixa."""
    caixa = conectar(settings.email_usuario, settings.email_senha)
    try:
        atual = int((caixa.response("UIDVALIDITY")[1] or [b"0"])[0] or 0)
        if atual != validade:
            desde_uid = 0  # a caixa renumerou: os UIDs antigos não valem
        if desde_uid:
            criterio = f"UID {desde_uid + 1}:*"
        else:
            # O IMAP quer o mês em inglês, seja qual for o idioma da máquina.
            d = datetime.now(UTC) - timedelta(days=DIAS_PARA_TRAS)
            mes = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"][d.month - 1]
            criterio = f"SINCE {d.day:02d}-{mes}-{d.year}"
        _, achados = caixa.uid("search", None, criterio)
        # `N:*` sempre devolve a última, mesmo já lida.
        uids = [u for u in map(int, (achados[0] or b"").split()) if u > desde_uid]
        saida = []
        for uid in uids[:MAX_POR_VEZ]:
            _, partes = caixa.uid("fetch", str(uid), f"(BODY.PEEK[]<0.{MAX_BYTES}>)")
            bruto = next((p[1] for p in partes if isinstance(p, tuple)), None)
            if bruto:
                saida.append(interpretar(uid, bruto))
        return atual, saida
    except (imaplib.IMAP4.error, OSError) as e:
        raise EmailErro("A leitura do e-mail caiu no meio. Tente de novo.") from e
    finally:
        try:
            caixa.logout()
        except (imaplib.IMAP4.error, OSError):
            pass


async def verificar() -> int:
    """Lê o que chegou e atualiza as vagas. Devolve quantas mensagens entraram."""
    if not configurado():
        return 0
    async with get_session() as trava:
        if not await trava.scalar(text(f"SELECT pg_try_advisory_lock({_TRAVA})")):
            return 0  # o outro processo já está lendo
        try:
            return await _verificar()
        finally:
            await trava.execute(text(f"SELECT pg_advisory_unlock({_TRAVA})"))


async def _verificar() -> int:
    ponto = _ponto()
    ultimo = int(ponto.get("uid") or 0)
    validade, recebidos = await asyncio.to_thread(_baixar, ultimo, ponto.get("validade"))
    if validade != ponto.get("validade"):
        ultimo = 0

    async with get_session() as s:
        todas = list(await s.scalars(select(Vaga)))
    novas = 0
    for r in recebidos:
        if settings.email_usuario.lower() not in r.de.lower():
            vaga, palpite = _achar(r, todas)
            if vaga or parece_processo(r):
                try:
                    novas += await acompanhamento.receber(
                        vaga, r.texto, canal="email", recebida_em=r.em, ref=r.ref,
                        remetente=r.de, assunto=r.assunto, palpite=palpite,
                    ) is not None
                except LLMErro as e:
                    # Para aqui: a próxima leitura recomeça desta mensagem.
                    logger.warning(f"E-mail de candidatura sem leitura: {type(e).__name__}")
                    break
        ultimo = r.uid
    _arquivo().write_text(json.dumps({"uid": ultimo, "validade": validade}))
    return novas
