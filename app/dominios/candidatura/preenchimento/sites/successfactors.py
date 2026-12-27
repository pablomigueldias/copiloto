"""SAP SuccessFactors (EY): seções que nascem fechadas, anexo em caixinha com "+" e
uma linha a adicionar para cada experiência e formação, sem "Salvar" em cada uma.
"""
from __future__ import annotations

import asyncio
import re

from app.dominios.candidatura.perfil import Fatos, normalizar

LISTAS = {"combo"}
CURRICULO_PRIMEIRO = True
# O que clicar antes de ler: abrir as seções e, com o currículo já anexado (o site pode
# preencher as linhas a partir dele), criar as linhas de uma seção vazia.
A_CLICAR = """(faltam) => {
  const ids = [...document.querySelectorAll('button.rcmFormSectionTopBar[aria-expanded="false"]')].map((b) => b.id);
  const cv = document.querySelector('[id$=":_attachDownloadLabel"]');
  if (ids.length || !cv || cv.classList.contains("displayNone")) return ids;
  for (const s of document.querySelectorAll(".rcmFormSection")) {
    const titulo = s.querySelector("h2")?.textContent || "", vazia = s.querySelector(".noItemsInSection");
    const parte = /experi[eê]nc/i.test(titulo) ? "exp" : /forma[cç]/i.test(titulo) ? "form" : "";
    const botao = s.querySelector(".addRowButton");
    if (parte && botao && vazia?.checkVisibility()) ids.push(...Array(faltam[parte]).fill(botao.id));
  }
  return ids;
}"""

# O que o leitor geral não vê, no formato dele: as caixinhas de anexo e o calendário, que é
# um componente à parte. Data bloqueada muda de nome para eu notar quando for liberada.
CAMPOS = """() => [...[...document.querySelectorAll('[id$=":_attachWrapper"]')].filter((e) => e.checkVisibility()).map((e) => {
  const mais = e.querySelector('[id$=":_attachIcon"]'), pronto = e.querySelector('[id$=":_attachDownloadLabel"]');
  const rotulo = (e.closest(".RCMFormField")?.querySelector("label")?.textContent || "").replace(/\\s+/g, " ").trim();
  return mais && pronto && rotulo && {
    id: (mais.dataset.copiloto ??= String(++window.__copiloto)), rotulo, tipo: "file", opcoes: [],
    obrigatorio: rotulo.startsWith("*"), secao: "Meus documentos",
    atual: pronto.classList.contains("displayNone") ? "" : pronto.textContent.trim() || "anexado",
  };
}), ...[...document.querySelectorAll("[ui5-date-picker]")].filter((e) => e.checkVisibility()).map((e) => {
  const secao = e.closest(".rcmFormSection")?.querySelector("h2")?.textContent.trim() || "";
  const presa = e.disabled || e.readonly;
  return { id: (e.dataset.copiloto ??= String(++window.__copiloto)), rotulo: e.title + (presa ? " (bloqueada)" : ""), tipo: "data",
    opcoes: [], obrigatorio: !!e.required, secao, atual: e.value || (presa ? "não se aplica" : "") };
})].filter(Boolean)"""

_DO_COMPUTADOR = re.compile(
    r"^\s*(carregar|enviar|procurar|escolher|upload|browse|choose)\b.{0,20}\b(dispositivo|computador|arquivo|device|computer|file)\b.{0,12}$", re.I
)
_UFS = dict(x.split("=") for x in (
    "AC=Acre;AL=Alagoas;AP=Amapá;AM=Amazonas;BA=Bahia;CE=Ceará;DF=Distrito Federal;ES=Espírito Santo;GO=Goiás;"
    "MA=Maranhão;MT=Mato Grosso;MS=Mato Grosso do Sul;MG=Minas Gerais;PA=Pará;PB=Paraíba;PR=Paraná;PE=Pernambuco;"
    "PI=Piauí;RJ=Rio de Janeiro;RN=Rio Grande do Norte;RS=Rio Grande do Sul;RO=Rondônia;RR=Roraima;"
    "SC=Santa Catarina;SP=São Paulo;SE=Sergipe;TO=Tocantins"
).split(";"))
_COR = {"branca": "Branco/a", "preta": "Preto/a ou afro americano/a", "parda": "Pardo/a",
        "amarela": "Asiático/a", "indigena": "Indígena"}
_NAO_PREENCHER = re.compile(r"^(prefixo|nome social|segundo sobrenome|em caso afirmativo,? em qual pais.*)$")


async def anexar(pagina, quadro, mais, arquivo: dict) -> None:
    """O "+" abre a escolha do arquivo, direto ou por uma janelinha. Só vale com o site confirmando."""
    from playwright.async_api import TimeoutError as Demorou

    async def pelo_clique(alvo) -> None:
        async with pagina.expect_file_chooser(timeout=4000) as escolha:
            await alvo.click(timeout=3000)
        await (await escolha.value).set_files(arquivo)

    try:
        await pelo_clique(mais)
    except Demorou:
        campo = quadro.locator('input[type="file"]')
        if await campo.count():
            await campo.last.set_input_files(arquivo, timeout=8000)
        else:
            await pelo_clique(quadro.get_by_text(_DO_COMPUTADOR).locator("visible=true").last)
    pronto = await mais.evaluate("""e => e.closest('[id$=":_attachWrapper"]').querySelector('[id$=":_attachDownloadLabel"]').id""")
    await quadro.wait_for_function(
        "(id) => !document.getElementById(id)?.classList.contains('displayNone')", arg=pronto, timeout=20_000
    )
    # O site lê o currículo e recria a página inteira: espero ela parar de mudar.
    await quadro.evaluate("""() => new Promise((fim) => {
      let quieto = setTimeout(acabou, 2500);
      const limite = setTimeout(acabou, 30000);
      const olho = new MutationObserver(() => { clearTimeout(quieto); quieto = setTimeout(acabou, 2500); });
      function acabou() { olho.disconnect(); clearTimeout(quieto); clearTimeout(limite); fim(); }
      olho.observe(document.body, { childList: true, subtree: true });
    })""")


def arrumar(campos: list[dict], fatos: Fatos) -> list[dict]:
    """O que o site escreveu sozinho ao ler o PDF não é resposta minha."""
    certos, linhas = [], 0
    for c in campos:
        if c["atual"] in ("UNSPECIFIED", "Sem seleção") or (c["secao"].startswith("Experiência") and " | " in c["atual"]):
            c["atual"] = ""
        if c["secao"].startswith("Formação"):
            linhas += "Instituição de Ensino" in c["rotulo"]
            if linhas > len(fatos.perfil.formacao or []):
                continue  # curso que o site tomou por faculdade: a linha é para remover
        certos.append(c)
    return certos


async def _abrir(quadro, alvo):
    """Abre a lista deste campo. Outra pode continuar aberta: vale a que ele diz ser a dele."""
    minha = quadro.locator(f'[id="{await alvo.get_attribute("aria-controls")}"] [role="option"]:visible')
    if not await minha.count():
        await alvo.click(timeout=5000)
        await minha.first.wait_for(timeout=8000)
    await asyncio.sleep(0.4)
    return minha


async def _fechar(alvo, minha) -> None:
    from playwright.async_api import TimeoutError as Demorou

    await alvo.blur()
    try:
        await minha.first.wait_for(state="hidden", timeout=2000)
    except Demorou:
        await alvo.press("Escape")


def _textos(lidos: list[str]) -> list[str]:
    return [t for x in lidos if (t := " ".join(x.split())) and t != "Sem seleção"]


async def opcoes(quadro, alvo) -> list[str]:
    minha = await _abrir(quadro, alvo)
    textos = _textos(await minha.all_inner_texts())
    await _fechar(alvo, minha)
    return textos


async def escolher(quadro, alvo, valor: str, mesma) -> list[str] | None:
    """Escolhe e confere que ficou. Sem a opção, deixa vazio e devolve as que viu."""
    minha = await _abrir(quadro, alvo)
    vistas = _textos(await minha.all_inner_texts())
    cliques = 0
    for tentativa in range(12):
        textos = await minha.all_inner_texts()
        certas = [i for i, t in enumerate(textos) if mesma(t, valor)]
        if certas:
            await minha.nth(certas[0]).click(timeout=5000)
            for _ in range(6):  # o site leva um instante para mostrar a escolha
                await asyncio.sleep(0.3)
                if mesma(await alvo.input_value(), valor):
                    await _fechar(alvo, minha)
                    return None
            if cliques:
                break
            cliques += 1
            await alvo.fill("")
            await _abrir(quadro, alvo)
            continue
        if not tentativa:  # lista longa vem aos pedaços: digitar é que busca o resto
            await alvo.fill("")
            await alvo.press_sequentially(valor, delay=70)
        await asyncio.sleep(0.5)
    await alvo.fill("")
    await _fechar(alvo, minha)
    return vistas


async def escrever_data(alvo, valor: str) -> None:
    campo = alvo.locator("input").first  # dentro do componente
    await campo.click(timeout=5000)
    await campo.fill("")
    await campo.press_sequentially(valor, delay=70)
    await campo.press("Tab")
    await alvo.page.wait_for_function("([e, v]) => e.value === v", arg=[await alvo.element_handle(), valor], timeout=4000)


def resposta(rotulo: str, secao: str, fatos: Fatos, respostas: dict[str, str]) -> tuple[str, str] | None:
    """(chave, dado) do que este site pede do jeito dele; None segue a regra geral."""
    contato = fatos.perfil.contato or {}
    if rotulo == "documentos adicionais" or (rotulo == "idioma" and not secao):  # o idioma da página
        return "ignorar", ""
    if not secao.startswith("Informações do perfil"):
        # Endereço dentro de uma experiência é o da empresa, não o meu.
        if rotulo in ("cidade", "estado", "bairro", "endereco"):
            return "pergunta", ""
        parte = "exp" if secao.startswith("Experiência") else "form" if secao.startswith("Formação") else ""
        if parte and (data := re.match(r"data (de )?(inici|final|termino)", rotulo)):
            return f"{parte}_{'inicio' if data[2] == 'inici' else 'fim'}", ""
        if rotulo == "empregador atual":
            return "exp_atual", ""
        cursos = " ".join(normalizar(x.get("curso") or "") for x in fatos.perfil.formacao or [])
        if rotulo == "formacao" and "analise e desenvolvimento de sistemas" in cursos:
            return "site", "Análise de sistemas"  # a mais próxima na lista deste site
        if rotulo in ("nivel de instrucao", "formacao", "qual e a sua nacionalidade/cidadania"):
            return "so_eu", ""  # as opções do site não dizem o mesmo que o perfil
        if rotulo.startswith("como voce descreveria a si mesmo"):  # é cor ou raça
            cor = _COR.get(normalizar(respostas.get("raca") or ""))
            return ("site", cor) if cor else None
        if normalizar(respostas.get("possui deficiencia") or "") == "nao":
            if rotulo.startswith("se precisar de adaptacoes"):
                return "ignorar", ""
            if re.search(r"^(selecione o |detalhe |tipo |como a sua ).*deficiencia", rotulo):
                return "site", "Não Aplicável"
        return None
    if _NAO_PREENCHER.match(rotulo):
        return "ignorar", ""
    nomes = fatos.perfil.nome.split()
    telefone = re.sub(r"\D", "", contato.get("telefone") or "")
    uf = re.split(r"[,/]", contato.get("localizacao") or "")[-1].strip().upper()
    rua, numero = respostas.get("rua"), respostas.get("numero")
    dado = {
        "nome": nomes[0], "nome do meio": " ".join(nomes[1:-1]), "sobrenome": nomes[-1] if len(nomes) > 1 else "",
        "estado": _UFS.get(uf, ""), "endereco": f"{rua}, {numero}" if rua and numero else "",
    }.get(rotulo)
    if rotulo.startswith("numero de telefone") and telefone:
        dado = f"+55{telefone}" if len(telefone) <= 11 else f"+{telefone}"
    return ("site", dado) if dado else None
