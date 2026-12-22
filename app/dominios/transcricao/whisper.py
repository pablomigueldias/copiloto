"""Onde o Whisper roda, e com qual precisão.

## Dois modelos, porque são duas situações

- **Ao vivo**, `large-v3-turbo` em `int8_float16`: ~1,2 GB de VRAM, e acompanha a
  aula com folga. É o `large-v3` destilado, bem melhor em português que o `small`.
- **Arquivo**, `large-v3` em `float16`: ~3,9 GB. Não há ninguém esperando, então
  vale a qualidade.

A qualidade importa porque erro de número não tem conserto adiante: ouvir "15% de
30% é igual a 45%" no lugar de "15% de 30 é 4,5" passa direto pelo glossário, que
substitui palavra e não reconstrói conta.

Se o `large-v3` não couber na placa, `WHISPER_MODELO_ARQUIVO=large-v3-turbo`
resolve.

## Por que o preload de biblioteca existe

O `ctranslate2` abre o cuBLAS e o cuDNN com `dlopen` na primeira inferência — não
no `WhisperModel(...)`. O sintoma é cruel: o modelo **carrega** na GPU e só
quebra ao transcrever, com `Library libcublas.so.12 is not found`.

As bibliotecas vêm dos pacotes `nvidia-*-cu12` dentro da venv, que o carregador
dinâmico não procura sozinho. Exportar `LD_LIBRARY_PATH` resolveria, mas exigiria
lembrar disso em todo ponto de entrada (painel, CLI, worker, teste). Carregar com
`ctypes` no processo resolve de dentro: uma vez abertas, o `dlopen` seguinte
encontra pelo soname.
"""
from __future__ import annotations

import ctypes
import glob
import sysconfig
from functools import lru_cache
from pathlib import Path

from app.core.config import settings
from app.core.logger import get_logger

logger = get_logger()

# Os dois pacotes que o ctranslate2 4.8 procura para falar com a CUDA 12.
_PACOTES_CUDA = ("cublas", "cudnn")


@lru_cache(maxsize=1)
def _preparar_cuda() -> bool:
    """Abre cuBLAS e cuDNN no processo. `False` = não dá para usar a GPU.

    O cuDNN 9 é dividido em sub-bibliotecas (`ops`, `cnn`, `engines_*`) que a
    principal abre por conta, então carregamos o diretório inteiro em vez de
    escolher arquivo — errar a lista dá o mesmo `dlopen` falhando, três camadas
    abaixo, na primeira inferência.
    """
    raiz = Path(sysconfig.get_paths()["purelib"]) / "nvidia"
    arquivos: list[str] = []
    for pacote in _PACOTES_CUDA:
        arquivos += sorted(glob.glob(str(raiz / pacote / "lib" / "lib*.so.*")))

    if not arquivos:
        logger.warning(
            "Bibliotecas CUDA ausentes na venv; o Whisper fica na CPU. "
            "Para a GPU: pip install -e '.[transcricao-gpu]'"
        )
        return False

    for caminho in arquivos:
        try:
            ctypes.CDLL(caminho, mode=ctypes.RTLD_GLOBAL)
        except OSError as e:
            logger.warning(f"CUDA: não abriu {Path(caminho).name} ({e}); o Whisper fica na CPU.")
            return False
    return True


def _tem_gpu() -> bool:
    try:
        import ctranslate2
    except ImportError:
        return False
    return ctranslate2.get_cuda_device_count() > 0 and _preparar_cuda()


def escolher(
    *, folgado: bool = False, modelo: str | None = None, dispositivo: str | None = None
) -> tuple[str, str, str]:
    """`(modelo, dispositivo, precisão)` para a situação.

    `folgado` = não é ao vivo (arquivo, reprocessamento): dá para usar o modelo
    maior. Ver o cabeçalho do módulo.

    `modelo` e `dispositivo` existem para as flags da CLI mandarem mais que o
    `.env` numa rodada, e comparar dois modelos na mesma aula sem editá-lo.
    """
    modelo = modelo or (
        settings.whisper_modelo_arquivo if folgado else settings.whisper_modelo
    )
    pedido = dispositivo or settings.whisper_dispositivo

    if pedido == "cpu" or (pedido == "auto" and not _tem_gpu()):
        # `int8` na CPU: metade da RAM e praticamente a mesma qualidade.
        return modelo, "cpu", "int8"
    if pedido == "cuda" and not _tem_gpu():
        raise RuntimeError(
            "WHISPER_DISPOSITIVO=cuda mas a GPU não está utilizável "
            "(sem placa, ou sem as bibliotecas de '.[transcricao-gpu]')."
        )
    return modelo, "cuda", "float16" if folgado else "int8_float16"


def carregar(
    *, folgado: bool = False, modelo: str | None = None, dispositivo: str | None = None
):
    """O `WhisperModel` pronto. Import tardio: `faster_whisper` custa ~3 s."""
    try:
        from faster_whisper import WhisperModel
    except ImportError as e:
        raise RuntimeError(
            "faster-whisper não instalado. Rode: pip install -e '.[transcricao]'"
        ) from e

    modelo, dispositivo, precisao = escolher(
        folgado=folgado, modelo=modelo, dispositivo=dispositivo
    )
    logger.info(f"Carregando Whisper '{modelo}' ({dispositivo}/{precisao})...")
    # `cpu_threads=0` deixa o ctranslate2 usar todos os núcleos; na GPU o
    # parâmetro é ignorado, e passá-lo sempre evita dois caminhos de construção.
    return WhisperModel(modelo, device=dispositivo, compute_type=precisao, cpu_threads=0)


def idioma() -> str | None:
    """`None` = o Whisper detecta sozinho."""
    return None if settings.whisper_idioma == "auto" else settings.whisper_idioma
