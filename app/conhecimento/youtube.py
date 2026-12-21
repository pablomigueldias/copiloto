"""Link do YouTube → o que foi dito no vídeo, com o segundo de cada pedaço.

Gravar o som do sistema exige assistir à aula inteira, em tempo real. Quando o
vídeo tem legenda, o texto já existe: baixá-lo leva segundos. Sem legenda, baixa
só o áudio e o Whisper faz o resto, na GPU, sem o vídeo precisar tocar.

**Quem fala com o YouTube é o `yt-dlp`**, num processo separado: ele muda toda
semana junto com o site, e um travamento dele não pode levar a API junto.

**Só link do YouTube entra.** O `yt-dlp` aceita qualquer endereço, inclusive de
rede interna; o `id` de 11 caracteres é extraído aqui e a URL é remontada, então
o que chega ao processo nunca é o texto que veio da tela.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import signal
import sys
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from app.utils.logger import get_logger

logger = get_logger()

DURACAO_MAXIMA_S = 4 * 3600
_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com"}


class YoutubeErro(RuntimeError):
    """Mensagem pronta para a tela: diz o que houve e o que fazer."""


@dataclass(slots=True)
class Video:
    id: str
    titulo: str
    canal: str
    duracao: int
    # Código curto ("pt", "en"); `None` quando o YouTube não informa.
    idioma: str | None
    # `(idioma, automatica)` da legenda escolhida, ou `None` se não há.
    legenda: tuple[str, bool] | None

    @property
    def url(self) -> str:
        return f"https://www.youtube.com/watch?v={self.id}"


def extrair_id(link: str) -> str:
    """O id do vídeo, ou `YoutubeErro` se o link não for de um vídeo do YouTube."""
    texto = link.strip()
    partes = urlparse(texto if "://" in texto else f"https://{texto}")
    host = (partes.hostname or "").lower()
    pedacos = [p for p in partes.path.split("/") if p]
    candidato = ""
    if partes.scheme in ("http", "https"):
        if host == "youtu.be" and pedacos:
            candidato = pedacos[0]
        elif host in _HOSTS:
            if pedacos[:1] == ["watch"]:
                candidato = parse_qs(partes.query).get("v", [""])[0]
            elif len(pedacos) > 1 and pedacos[0] in ("shorts", "live", "embed"):
                candidato = pedacos[1]
    if not _ID.match(candidato):
        raise YoutubeErro("Este não parece ser o link de um vídeo do YouTube.")
    return candidato


def _curto(codigo: str | None) -> str | None:
    return codigo.split("-")[0].lower() if codigo else None


def escolher_legenda(info: dict) -> tuple[str, bool] | None:
    """A melhor legenda: feita por gente antes da automática, português antes de inglês.

    Das automáticas, só vale a do idioma falado. O YouTube oferece dezenas de
    traduções de máquina da legenda de máquina, e o erro de uma soma com o da outra.
    """
    ordem = ("pt", "en", "es")
    falado = _curto(info.get("language"))

    manuais = [c for c in info.get("subtitles") or {} if c != "live_chat"]
    preferidos = ([falado] if falado in ordem else []) + list(ordem)
    for alvo in preferidos:
        for codigo in sorted(manuais, key=len):
            if _curto(codigo) == alvo:
                return codigo, False

    # Vídeo dublado pelo YouTube traz a legenda da dublagem marcada como "-orig" ao
    # lado da verdadeira. Por isso o idioma falado manda, quando se sabe qual é.
    automaticas = {
        codigo: _curto(codigo)
        for codigo, formatos in (info.get("automatic_captions") or {}).items()
        if not any("tlang=" in (f.get("url") or "") for f in formatos or [])
    }
    for codigo in sorted(automaticas, key=lambda c: (not c.endswith("-orig"), len(c))):
        idioma = automaticas[codigo]
        if idioma in ordem and (idioma == falado or falado is None and codigo.endswith("-orig")):
            return codigo, True
    return None


def ler_json3(bruto: str, *, janela: int = 20) -> list[tuple[int, str]]:
    """Legenda `json3` → `[(segundo, texto)]` em pedaços de ~`janela` segundos.

    O mesmo tamanho do pedaço gravado, para a tela e os blocos não saberem a
    diferença. Evento com `aAppend` é a quebra de linha da legenda automática.
    """
    pedacos: dict[int, list[str]] = {}
    for evento in json.loads(bruto).get("events") or []:
        if evento.get("aAppend"):
            continue
        texto = "".join(s.get("utf8", "") for s in evento.get("segs") or [])
        texto = re.sub(r"\[[^\]]{1,30}\]", " ", texto)      # [Música], [Applause]
        texto = " ".join(texto.replace(">>", " ").split())    # ">>" = troca de falante
        if texto:
            inicio = int(evento.get("tStartMs", 0)) // 1000 // janela * janela
            pedacos.setdefault(inicio, []).append(texto)
    return [(s, " ".join(ts)) for s, ts in sorted(pedacos.items())]


# ── o processo ────────────────────────────────────────────────────


def _traduzir(stderr: str) -> str:
    e = stderr.lower()
    if "not a bot" in e or "sign in to confirm" in e or "429" in e:
        return ("O YouTube bloqueou o acesso automático agora. Tente mais tarde, "
                "ou use “Gravar o som” com o vídeo tocando.")
    if "private video" in e or "members-only" in e or "sign in" in e:
        return "Este vídeo é privado ou exige login no YouTube."
    if "unavailable" in e or "removed" in e or "does not exist" in e:
        return "Este vídeo não está disponível."
    return ("Não consegui ler este vídeo. Se outros também falharem, atualize o "
            "yt-dlp; enquanto isso, use “Gravar o som”.")


async def _rodar(programa: list[str], *, prazo: int) -> str:
    """Roda e devolve o stdout. Cancelar a tarefa mata o processo e os filhos."""
    proc = await asyncio.create_subprocess_exec(
        *programa,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        start_new_session=True,
    )
    try:
        saida, erro = await asyncio.wait_for(proc.communicate(), timeout=prazo)
    except TimeoutError as e:
        raise YoutubeErro("O YouTube demorou demais para responder. Tente de novo.") from e
    finally:
        if proc.returncode is None:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            await proc.wait()
    if proc.returncode != 0:
        texto = erro.decode(errors="replace")
        logger.warning(f"{Path(programa[0]).name} falhou: {texto.strip()[-400:]}")
        raise YoutubeErro(_traduzir(texto))
    return saida.decode(errors="replace")


def _ytdlp(*args: str) -> list[str]:
    js = ["--js-runtimes", "node"] if not shutil.which("deno") and shutil.which("node") else []
    return [sys.executable, "-m", "yt_dlp", "--ignore-config", "--no-warnings",
            "--no-playlist", *js, *args]


async def consultar(link: str) -> Video:
    """Título, duração e qual legenda usar. Não baixa nada ainda."""
    video_id = extrair_id(link)
    url = f"https://www.youtube.com/watch?v={video_id}"
    saida = await _rodar(_ytdlp("--skip-download", "--dump-json", "--", url), prazo=90)
    try:
        info = json.loads(saida.strip().splitlines()[-1])
    except (IndexError, json.JSONDecodeError) as e:
        raise YoutubeErro("O YouTube respondeu algo que não entendi. Tente de novo.") from e

    if info.get("live_status") in ("is_live", "is_upcoming", "post_live"):
        raise YoutubeErro("Transmissão ao vivo ainda não dá para ler. Espere terminar, "
                          "ou use “Gravar o som”.")
    duracao = int(info.get("duration") or 0)
    if duracao > DURACAO_MAXIMA_S:
        raise YoutubeErro("Vídeo com mais de 4 horas. Use um trecho menor.")

    legenda = escolher_legenda(info)
    return Video(
        id=video_id,
        titulo=str(info.get("title") or "Vídeo do YouTube")[:200],
        canal=str(info.get("channel") or info.get("uploader") or "")[:120],
        duracao=duracao,
        idioma=_curto(info.get("language")) or (_curto(legenda[0]) if legenda else None),
        legenda=legenda,
    )


async def baixar_legenda(video: Video, pasta: Path) -> list[tuple[int, str]]:
    if video.legenda is None:
        return []
    codigo, automatica = video.legenda
    pasta.mkdir(parents=True, exist_ok=True)
    await _rodar(
        _ytdlp(
            "--skip-download",
            "--write-auto-subs" if automatica else "--write-subs",
            "--sub-langs", re.escape(codigo), "--sub-format", "json3",
            "-o", str(pasta / "legenda"), "--", video.url,
        ),
        prazo=120,
    )
    arquivo = next(iter(sorted(pasta.glob("legenda*.json3"))), None)
    if arquivo is None:
        return []
    try:
        return ler_json3(arquivo.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, AttributeError, TypeError, ValueError):
        logger.warning(f"Legenda de {video.id} veio ilegível; vai pelo áudio.")
        return []


async def baixar_audio(video: Video, pasta: Path, *, segundos: int) -> None:
    """Deixa `p00000.wav`, `p00001.wav`… na pasta, como a gravação ao vivo deixa."""
    pasta.mkdir(parents=True, exist_ok=True)
    await _rodar(
        _ytdlp("-f", "bestaudio/best", "-o", str(pasta / "audio.%(ext)s"), "--", video.url),
        prazo=1800,
    )
    audio = next(iter(pasta.glob("audio.*")), None)
    if audio is None:
        raise YoutubeErro("O áudio do vídeo não veio. Tente de novo.")
    await _rodar(
        ["ffmpeg", "-nostdin", "-v", "error", "-i", str(audio), "-vn", "-ac", "1",
         "-ar", "16000", "-f", "segment", "-segment_time", str(segundos),
         str(pasta / "p%05d.wav")],
        prazo=1800,
    )
    audio.unlink(missing_ok=True)
