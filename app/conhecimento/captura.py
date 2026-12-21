"""De onde vem o áudio: o `ffmpeg` gravando em pedaços, no Linux e no WSL.

No Linux o "som do sistema" é o `.monitor` da saída padrão do Pulse. **No WSL
esse monitor só ouve programa do próprio WSL**: a aula tocando no navegador do
Windows gravava silêncio (-91 dB, medido em 17/12/2026) e a sessão acabava em
"Nada foi transcrito". Ali quem captura é o Windows, por
`scripts/capturar-som-windows.ps1`, e o `ffmpeg` lê o PCM por um pipe. O som do
WSL também sai pelo Windows, então nada se perde.

O microfone é Pulse nos dois casos: o WSLg já repassa o do Windows.
"""
from __future__ import annotations

import os
import shutil
import signal
import subprocess
import threading
from dataclasses import dataclass
from pathlib import Path

SCRIPT_WINDOWS = Path(__file__).resolve().parents[2] / "scripts" / "capturar-som-windows.ps1"
# Compilar o C# custa ~2 s; a folga é para a primeira vez, com antivírus olhando.
ESPERA_WINDOWS_S = 30


class CapturaErro(RuntimeError):
    """Não deu para abrir a fonte de áudio."""


def no_wsl() -> bool:
    return "microsoft" in os.uname().release.lower()


def _exige(programa: str, pacote: str | None = None) -> None:
    if not shutil.which(programa):
        raise CapturaErro(
            f"'{programa}' não está instalado (sudo apt install {pacote or programa})."
        )


def dispositivo(fonte: str) -> str:
    """`sistema` = o monitor da saída (o que eu estou ouvindo). `mic` = a entrada."""
    if fonte == "sistema" and no_wsl():
        return "som do Windows"
    _exige("pactl", "pulseaudio-utils")
    qual = "get-default-sink" if fonte == "sistema" else "get-default-source"
    try:
        nome = subprocess.check_output(["pactl", qual], text=True).strip()
    except subprocess.SubprocessError as e:
        raise CapturaErro(f"Não achei o dispositivo de áudio: {e}") from e
    return f"{nome}.monitor" if fonte == "sistema" else nome


@dataclass
class Captura:
    ffmpeg: subprocess.Popen
    windows: subprocess.Popen | None = None

    def parar(self) -> None:
        """Encerra fechando o último pedaço direito."""
        self.ffmpeg.send_signal(signal.SIGINT)
        try:
            self.ffmpeg.wait(timeout=10)
        except subprocess.TimeoutExpired:
            pass
        self.matar()

    def matar(self) -> None:
        for processo in (self.ffmpeg, self.windows):
            if processo is not None:
                if processo.poll() is None:
                    processo.kill()
                processo.wait()


def _abrir_windows() -> subprocess.Popen:
    """O capturador do Windows, já gravando quando esta função volta."""
    powershell = shutil.which("powershell.exe") or (
        "/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe"
    )
    ambiente = dict(os.environ)
    # O socket de interop é do terminal que subiu a API; fechado ele, o do
    # processo 1 continua valendo.
    if not Path(ambiente.get("WSL_INTEROP", "/inexistente")).exists():
        ambiente["WSL_INTEROP"] = "/run/WSL/1_interop"
    try:
        caminho = subprocess.check_output(
            ["wslpath", "-w", str(SCRIPT_WINDOWS)], text=True
        ).strip()
        processo = subprocess.Popen(
            [powershell, "-NoProfile", "-NonInteractive",
             "-ExecutionPolicy", "Bypass", "-File", caminho],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=ambiente,
        )
    except (OSError, subprocess.SubprocessError) as e:
        raise CapturaErro(f"Não consegui chamar o Windows para gravar o som: {e}") from e

    pronto = threading.Event()
    avisos: list[str] = []

    def ler_avisos() -> None:
        for linha in processo.stderr:
            texto = linha.decode("utf-8", "replace").strip()
            if texto == "PRONTO":
                pronto.set()
            else:
                avisos.append(texto)

    leitor = threading.Thread(target=ler_avisos, daemon=True)
    leitor.start()
    for _ in range(ESPERA_WINDOWS_S * 10):
        if pronto.wait(0.1):
            return processo
        if processo.poll() is not None:
            break
    processo.kill()
    processo.wait()
    leitor.join(timeout=1)
    raise CapturaErro(
        f"O Windows não abriu a captura do som: {' '.join(avisos)[:300] or 'sem resposta'}"
    )


def abrir(fonte: str, pasta: Path, segundos: int) -> Captura:
    """Começa a gravar `pasta/p00000.wav`, `p00001.wav`... de `segundos` cada."""
    _exige("ffmpeg")
    windows = None
    if fonte == "sistema" and no_wsl():
        windows = _abrir_windows()
        entrada = ["-f", "s16le", "-ar", "16000", "-ac", "1", "-i", "pipe:0"]
    else:
        entrada = ["-f", "pulse", "-i", dispositivo(fonte)]

    pasta.mkdir(parents=True, exist_ok=True)
    # 16 kHz mono é exatamente o que o Whisper consome; converter aqui evita que
    # ele reamostre cada pedaço depois.
    ffmpeg = subprocess.Popen(
        ["ffmpeg", "-loglevel", "error", *entrada,
         "-ac", "1", "-ar", "16000",
         "-f", "segment", "-segment_time", str(segundos),
         "-reset_timestamps", "1", str(pasta / "p%05d.wav")],
        stdin=windows.stdout if windows else subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
    )
    if windows:
        # Só o ffmpeg segura a ponta de leitura: quando ele sai, o pipe quebra
        # e o capturador termina sozinho.
        windows.stdout.close()
    return Captura(ffmpeg=ffmpeg, windows=windows)
