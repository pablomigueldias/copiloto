"""SuccessFactors: a mesma estrutura de página da EY, com dados fictícios."""
from __future__ import annotations

import pytest

from app.core.db.session import na_sessao
from app.dominios.candidatura.preenchimento import escrita, regras, respostas, sessao, sites
from app.dominios.candidatura.preenchimento import formulario as f
from app.dominios.candidatura.preenchimento import navegador as nav
from app.dominios.candidatura.preenchimento.sites import successfactors
from tests.test_formulario import PERFIL, claude, esperar, fatos, janela  # noqa: F401

PAGINA = """<h1>Vaga</h1><style>.displayNone{display:none} .c{display:none} .o{display:block}</style>
<div class="rcmFormSection"><h2><button id="50:topBar" class="rcmFormSectionTopBar" aria-expanded="true">Meus documentos</button></h2>
<div class="o">ANEXO_CV ANEXO_CARTA</div></div>
<div class="rcmFormSection"><h2><button id="1:topBar" class="rcmFormSectionTopBar" aria-expanded="false" onclick="abre(this)">Informações do perfil</button></h2><div class="c">
<label for=n><span>*</span>&nbsp;Nome</label><input id=n><br><label for=m>Nome do meio</label><input id=m><br>
<label for=s><span>*</span>&nbsp;Sobrenome</label><input id=s><br><label for=s2>Segundo sobrenome</label><input id=s2><br>
<label for=en>Endereço</label><input id=en><br><label for=t>* Número de telefone (Incluir o código do país se não houver um campo separado para o código do país)</label><input id=t><br>
<label for=uf>Estado</label>COMBO_uf</div></div>
<div class="rcmFormSection"><h2><button id="2:topBar" class="rcmFormSectionTopBar" aria-expanded="false" onclick="abre(this)">Experiência profissional</button></h2><div class="c">
<div class="noItemsInSection">Não há itens nesta seção.</div><div id=linhas></div><div role=button tabindex=0 id="2:_addRowBtn" class="addRowButton" onclick="linha()">Adicionar</div></div></div>
<div class="rcmFormSection"><h2><button id="3:topBar" class="rcmFormSectionTopBar" aria-expanded="false" onclick="abre(this)">Informações específicas da posição</button></h2><div class="c">
<label for=g>* Gênero</label>COMBO_g<br><label for=cor>* Como você descreveria a si mesmo/a?</label>COMBO_cor<br><label for=dv>Detalhe da deficiência visual.</label>COMBO_dv<br><div id=pep>* Você é um agente público, conforme o conceito definido abaixo?</div><div role=radiogroup aria-labelledby=pep>
<span role=radio aria-checked=false aria-labelledby=ps tabindex=0>( )</span><label id=ps>Sim</label><span role=radio aria-checked=false aria-labelledby=pn tabindex=0>( )</span><label id=pn>Não</label></div></div></div>
<button onclick="window.enviou = true">Inscrever-se</button>
<script>
const abre = (b) => { b.setAttribute("aria-expanded", "true"); b.closest("h2").nextElementSibling.className = "o"; };
// A lista demora a abrir e a fechar, como no site: a anterior ainda está lá quando a próxima abre.
const LISTAS = { uf: ["Espírito Santo", "Rio de Janeiro", "São Paulo"], g: ["Feminino", "Masculino"], cor: ["Asiático/a", "Branco/a", "Pardo/a"],
  dv: ["Bilateral", "Não Aplicável", "Unilateral"], at1: ["Não", "Sim"], at2: ["Não", "Sim"] };
const filtra = (e) => setTimeout(() => { const l = document.getElementById("l_" + e.id); l.innerHTML = "";
  for (const u of ["Sem seleção", ...LISTAS[e.id]].filter((u) => u.toLowerCase().includes(e.value.toLowerCase()))) {
    const o = document.createElement("div"); o.setAttribute("role", "option"); o.textContent = u;
    o.onmousedown = (x) => x.preventDefault(); o.onclick = () => { e.value = u; l.innerHTML = ""; }; l.append(o); } }, 300);
const fecha = (e) => setTimeout(() => { document.getElementById("l_" + e.id).innerHTML = ""; }, 900);
let n = 0;
const linha = () => { document.querySelector(".noItemsInSection").style.display = "none"; n++;
  linhas.insertAdjacentHTML("beforeend", `<div><label for=e${n}>Nome da empresa</label><input id=e${n} class=emp><label for=at${n}>Empregador atual?</label><input id=at${n} class=at role=combobox aria-controls=l_at${n}
    onclick="filtra(this)" oninput="filtra(this)" onblur="fecha(this)"><div id=l_at${n} role=listbox></div>
    <x-data ui5-date-picker title="Data inicial"></x-data><x-data ui5-date-picker title="Data final"></x-data></div>`); };
// O calendário do site guarda o campo dentro dele, fora do alcance do leitor geral.
customElements.define("x-data", class extends HTMLElement {
  connectedCallback() { this.value = ""; this.style.display = "inline-block"; const r = this.attachShadow({ mode: "open" }); r.innerHTML = "<input>";
    r.firstChild.onchange = () => { this.value = r.firstChild.value; }; }
  get disabled() { return this.title === "Data final" && this.parentElement.querySelector(".at").value === "Sim"; } });
const recebe = (id, arquivo) => { const l = document.getElementById(id + ":_attachDownloadLabel"); l.textContent = arquivo.name; l.classList.remove("displayNone"); };
const direto = (id) => { const i = document.createElement("input"); i.type = "file"; i.onchange = () => recebe(id, i.files[0]); i.click(); };
const janelinha = (id) => { const d = document.createElement("div"); d.innerHTML = "<a href='#'>Carregar do dispositivo</a>";
  d.firstChild.onclick = (e) => { e.preventDefault(); d.remove(); direto(id); }; document.body.append(d); };
</script>"""


def _combo(n: str) -> str:
    return (f'<input id={n} role=combobox aria-controls=l_{n} placeholder="Sem seleção" oninput="filtra(this)" onclick="filtra(this)" '
            f'onblur="fecha(this)"><div id=l_{n} role=listbox></div>')


def _anexo(n: int, rotulo: str, abre: str) -> str:
    return (f'<div class="RCMFormField"><label>{rotulo}</label><div id="{n}:_attachWrapper"><div id="{n}:_attachDownloadLabel" '
            f'class="displayNone">Carregar</div><span role=button tabindex=0 id="{n}:_attachIcon" onclick="{abre}({n})">+</span></div></div>')


def test_responde_como_o_site_pede():
    def r(rotulo, secao="Informações do perfil"):
        return successfactors.resposta(regras.rotulo_limpo(rotulo), secao, fatos(), {"rua": "Rua A", "numero": "10"})

    assert [r(x) for x in ("* Nome", "Nome do meio", "* Sobrenome", "Estado", "Endereço")] == [
        ("site", "Ana"), ("site", "Souza"), ("site", "Lima"), ("site", "São Paulo"), ("site", "Rua A, 10")]
    assert r("* Número de telefone (Incluir o código do país)") == ("site", "+5511900000000")
    assert r("Segundo sobrenome") == r("Em caso afirmativo, em qual país foi alocado/a na última vez?") == ("ignorar", "")
    # A cidade de uma experiência é a da empresa; o que não é deste site segue a regra geral.
    assert r("Cidade", "Experiência profissional") == ("pergunta", "")
    assert r("Data final (bloqueada)", "Experiência profissional") == ("exp_fim", "")
    assert r("Data de início", "Formação Acadêmica") == ("form_inicio", "")
    assert r("E-mail") is None and sites.do_site("gupy.io", "resposta") is None


def test_o_que_o_site_tirou_do_pdf_nao_vale_como_resposta():
    def c(rotulo, secao, atual):
        return {"rotulo": rotulo, "secao": secao, "atual": atual}

    lidos = [c("* Nome da empresa", "Experiência profissional", "UNSPECIFIED"),
             c("* Cargo", "Experiência profissional", "Analista | Beta"), c("* Cargo", "Experiência profissional", "Dev"),
             c("* Instituição de Ensino", "Formação Acadêmica", "Unicamp"), c("* Nível de instrução", "Formação Acadêmica", ""),
             c("* Instituição de Ensino", "Formação Acadêmica", "Escola A"), c("* Nível de instrução", "Formação Acadêmica", "None")]
    assert [x["atual"] for x in successfactors.arrumar(lidos, fatos())] == ["", "", "Dev", "Unicamp", ""]


@pytest.mark.parametrize("pergunta", [
    "Você é um agente público, conforme o conceito definido abaixo?", "Com qual origem cultural você mais se identifica?",
    "Você é a primeira geração da sua família a cursar ensino superior?", "Como você descreveria a si mesmo/a?",
    "Se sim, exemplifique a sua condição como PEP. Se não, preencha N/A."])
def test_o_que_so_eu_posso_declarar_nao_vai_ao_claude(pergunta):
    assert not respostas.da_para_responder(regras.Campo(id="1", rotulo=pergunta, tipo="radio", opcoes=["Sim", "Não"]))


@pytest.mark.ui
async def test_abre_as_secoes_anexa_e_cria_as_linhas(janela, claude, monkeypatch, tmp_path):  # noqa: F811
    base, _ = janela
    corpo = PAGINA.replace("ANEXO_CV", _anexo(51, "* Currículo", "direto")).replace(
        "ANEXO_CARTA", _anexo(53, "Carta de apresentação", "janelinha"))
    for n in ("uf", "g", "cor", "dv"):
        corpo = corpo.replace(f"COMBO_{n}", _combo(n))
    monkeypatch.setitem(sites.SITES, regras.plataforma(base), successfactors)
    monkeypatch.setattr("tests.test_formulario.PAGINA", corpo)
    claude.chaves["Nome da empresa"] = "exp_empresa"
    for pergunta, valor in {"Rua": "Rua A", "Número": "10", "Sexo": "Masculino", "Gênero": "Cisgênero", "Raça": "Branca",
                            "Possui deficiência": "Não"}.items():
        await na_sessao(f.guardar_resposta, pergunta, valor)
    arquivo = tmp_path / "a.pdf"
    arquivo.write_bytes(b"%PDF-1.4")

    async def pdf(session, vaga_id):
        return arquivo, "curriculo.pdf"

    monkeypatch.setattr(escrita.servico, "pdf_da_vaga", pdf)
    monkeypatch.setattr(f, "carta_da_vaga", lambda *a: arquivo)

    class ComCurriculo:
        id, titulo, empresa, descricao, fonte = "x", "Dev", "Acme", "Python", ""
        curriculo_json, salario_json = {"titulo": "Dev"}, {"pedir": 1}

    async def obter(session, vaga_id):
        return ComCurriculo()

    monkeypatch.setattr(nav.vagas, "obter", obter)
    await nav.abrir(f"{base}/sf", vaga_id="x")
    pagina = sessao.pagina_de(nav._sessao())
    try:
        await pagina.wait_for_function("[...document.querySelectorAll('.emp')].filter((e) => e.value).length === 2", timeout=45000)
    except Exception as e:
        raise AssertionError(nav.estado()) from e
    try:
        await pagina.wait_for_function("[...document.querySelectorAll('x-data')].pop().value", timeout=30000)
    except Exception as e:
        raise AssertionError(nav.estado()) from e
    campos = await esperar("esperando")
    valores = await pagina.evaluate("['n','m','s','s2','en','t','uf','g','cor','dv'].map((i) => document.getElementById(i).value)")
    assert valores == ["Ana", "Souza", "Lima", "", "Rua A, 10", "+5511900000000", "São Paulo", "Masculino", "Branco/a", "Não Aplicável"], campos
    assert await pagina.evaluate("[...document.querySelectorAll('.emp')].map((e) => e.value)") == [
        x["empresa"] for x in PERFIL["experiencias"]]
    # A primeira é a atual, com a data final presa; a segunda terminou.
    assert await pagina.evaluate("[...document.querySelectorAll('.at,x-data')].map((e) => e.value)") == [
        "Sim", "01/10/2025", "", "Não", "01/04/2024", "01/09/2025"]
    assert await pagina.evaluate("[51, 53].map((n) => document.getElementById(n + ':_attachDownloadLabel').textContent)") == [
        "curriculo.pdf", "a.pdf"]
    publico = next(c for r, c in campos.items() if "agente público" in r)
    assert (publico["situacao"], publico["atual"]) == ("perguntar", "")
    assert not await pagina.evaluate("window.enviou")
