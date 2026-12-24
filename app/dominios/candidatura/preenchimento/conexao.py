"""Onde a vaga abre: uma aba do meu Chrome ou uma janela própria."""
from __future__ import annotations

import asyncio
from pathlib import Path

from app.core.config import DATA_DIR
from app.core.logger import get_logger
from app.dominios.candidatura.preenchimento.sessao import Error, NavegadorErro

logger = get_logger(__name__)


# Fora da pasta de dados: os logins ficam no cache e não entram no backup. O nome
# vem da pasta de dados para o demo não usar os meus logins.
SESSAO = Path("~/.cache/copiloto").expanduser() / f"navegador-{'-'.join(DATA_DIR.parts[-2:])}"
SEM_JANELA = False  # os testes ligam
# O mouse do Playwright não aparece na tela: este ponto mostra onde ele está.
CURSOR = """() => {
  if (window !== top) return;
  addEventListener("mousemove", (e) => {
    let p = document.getElementById("copiloto-cursor");
    if (!p) {
      p = document.createElement("div");
      p.id = "copiloto-cursor";
      p.style.cssText = "position:fixed;z-index:2147483647;width:18px;height:18px;margin:-9px 0 0 -9px;" +
        "border-radius:50%;background:#7c5cff99;border:2px solid #7c5cff;pointer-events:none";
      document.documentElement.append(p);
    }
    p.style.left = e.clientX + "px";
    p.style.top = e.clientY + "px";
  }, true);
}"""
# O WSL não enxerga o 127.0.0.1 do Windows: um PowerShell leva e traz os bytes.
PONTE = """$c=[Net.Sockets.TcpClient]::new('127.0.0.1',%d);$s=$c.GetStream();
$a=[Console]::OpenStandardInput().CopyToAsync($s);$b=$s.CopyToAsync([Console]::OpenStandardOutput());
[void][Threading.Tasks.Task]::WaitAny($a,$b)"""


async def _copiar(de, para) -> None:
    while dados := await de.read(65536):
        para.write(dados)
        await para.drain()


async def _ponte(porta: int) -> asyncio.Server:
    async def atender(leitor, escritor) -> None:
        ps = await asyncio.create_subprocess_exec(
            "powershell.exe", "-NoProfile", "-NonInteractive", "-Command", PONTE % porta,
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
        )
        lados = [asyncio.create_task(_copiar(leitor, ps.stdin)), asyncio.create_task(_copiar(ps.stdout, escritor))]
        try:
            await asyncio.wait(lados, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for t in lados:
                t.cancel()
            await asyncio.gather(*lados, return_exceptions=True)
            escritor.close()
            ps.stdin.close()  # sem entrada, o PowerShell termina
            await ps.wait()

    return await asyncio.start_server(atender, "127.0.0.1", 0)


async def meu_chrome(pasta: Path, ao_fechar):
    """Liga no Chrome que já está aberto. Ele me pergunta antes de deixar."""
    from playwright.async_api import async_playwright

    try:
        porta, caminho = (pasta / "DevToolsActivePort").read_text(encoding="utf-8").split()
    except (OSError, ValueError) as e:
        raise NavegadorErro(
            "O seu Chrome não está liberado. Com ele aberto, entre em "
            "chrome://inspect/#remote-debugging, marque a permissão de depuração remota e tente de novo."
        ) from e
    ponte = await _ponte(int(porta)) if pasta.is_relative_to("/mnt") else None
    if ponte:
        porta = ponte.sockets[0].getsockname()[1]
    pw = await async_playwright().start()
    try:
        # Menos que os 30 s em que o painel desiste de esperar a API.
        navegador = await pw.chromium.connect_over_cdp(f"ws://127.0.0.1:{porta}{caminho}", timeout=25_000)
    except Error as e:
        await pw.stop()
        logger.warning(f"Formulário: não liguei no Chrome ({type(e).__name__})")
        raise NavegadorErro(
            "Não consegui ligar no seu Chrome. Veja se ele está aberto e clique em Permitir quando ele perguntar. "
            "Se ele não perguntar, marque de novo a permissão em chrome://inspect/#remote-debugging."
        ) from e
    finally:
        if ponte:
            ponte.close()  # só para de aceitar: a conexão feita continua
    contexto = navegador.contexts[0]
    # Sem ninguém ouvindo, o Playwright fecharia os avisos (alert, confirm) das minhas outras abas.
    contexto.on("dialog", lambda _: None)
    contexto.on("close", lambda *_: ao_fechar(contexto))
    navegador.on("disconnected", lambda *_: ao_fechar(contexto))
    return contexto, pw


async def janela(largura: int, altura: int, ao_fechar):
    from playwright.async_api import async_playwright

    SESSAO.mkdir(parents=True, exist_ok=True, mode=0o700)
    pw = await async_playwright().start()
    try:
        contexto = await pw.chromium.launch_persistent_context(
            SESSAO, headless=SEM_JANELA, no_viewport=True, locale="pt-BR",
            args=[f"--window-position={largura},0", f"--window-size={largura},{altura}"],
        )
    except Error as e:
        await pw.stop()
        logger.warning(f"Formulário: o navegador não abriu ({e})")
        raise NavegadorErro(
            "O navegador não abriu. Confira se o Chromium está instalado "
            "(playwright install chromium) e se há uma tela disponível."
        ) from e
    await contexto.add_init_script(f"({CURSOR})()")
    contexto.on("close", lambda *_: ao_fechar(contexto))
    return contexto, pw
