"""Workday: uma página que imita a "Minha experiência", com painéis, datas em pedaços e buscas."""
from __future__ import annotations

import asyncio

import pytest

from app.core.db.session import na_sessao
from app.dominios.candidatura.preenchimento import formulario as f
from app.dominios.candidatura.preenchimento import navegador as nav
from app.dominios.candidatura.preenchimento import regras, sessao, sites
from app.dominios.candidatura.preenchimento.sites import workday
from tests.test_formulario import claude, esperar, fatos, janela  # noqa: F401

PAGINA = """<!doctype html><style>.data input{opacity:0;width:1px;position:absolute}</style>
<div data-automation-id=applyFlowMyExpPage></div><button id=segue onclick="document.title='AVANCOU'">Salvar e continuar</button><script>
const pagina = document.querySelector('[data-automation-id=applyFlowMyExpPage]');
const campo = (id, rotulo, dentro) => `<div data-automation-id="formField-${id}"><label>${rotulo}</label>${dentro}</div>`;
const texto = (rotulo, n) => `<div data-automation-id="formField-x"><label for=${n}>${rotulo}</label><input id=${n}></div>`;
const pedaco = (nome, vazio) => `<div data-automation-id="dateSection${nome}-display">${vazio}</div><input data-automation-id="dateSection${nome}-input" data-n=${nome === 'Year' ? 4 : 2}
  oninput="const d=this.previousElementSibling;this.value=this.value.slice(-this.dataset.n);d.textContent=this.value">`;
const data = (rotulo, soAno, dia) => campo('data', rotulo, `<div class=data data-automation-id=dateInputWrapper>${dia ? pedaco('Day', 'DD') : ''}${soAno ? '' : pedaco('Month', 'MM')}${pedaco('Year', 'AAAA')}</div>`);
const NOMES = { school: ['Unicamp', 'Other'], skills: ['Python', 'Docker', 'Docker Swarm'], certification: ['SQL Avançado - Escola B', 'Docker Outro Curso', 'Zebra'] };
const tira = (e) => e.closest('li').remove();
const pesquisa = (nome, rotulo) => campo(nome, rotulo, `<div data-automation-id=multiSelectContainer><ul></ul><input id="${nome}--${nome}" placeholder=Pesquisar
  onkeydown="if(event.key==='Enter')busca(this,'${nome}')"><div>0 items selected</div></div>`);
const busca = (e, nome) => setTimeout(() => { document.querySelector('#pop')?.remove();
  // Sem resultado, o site mostra a lista inteira; com um só, escolhe sozinho, mesmo que o nome seja outro.
  const achados = NOMES[nome].filter((n) => n.toLowerCase().includes(e.value.toLowerCase()) || (nome === 'certification' && e.value.startsWith('Docker') && n.startsWith('Docker')));
  const poe = (n) => e.previousElementSibling.insertAdjacentHTML('beforeend', `<li role=option data-automation-id=selectedItem><b data-automation-id=DELETE_charm onclick="tira(this)" style="display:inline-block;width:9px;height:9px"></b><span data-automation-id=promptOption>${n}</span></li>`);
  if (achados.length === 1 && nome === 'certification') return poe(achados[0]);
  const p = document.createElement('div'); p.id = 'pop';
  const r = e.getBoundingClientRect(); p.style = `position:absolute;left:0;right:0;top:${r.bottom + scrollY}px;height:300px;background:#fff`; for (const n of achados.length ? achados : NOMES[nome]) { const o = document.createElement('div'); o.dataset.automationId = 'promptOption'; o.textContent = n;
    o.onclick = () => { poe(n); p.remove(); }; p.append(o); }
  document.body.append(p); }, 1200);
// A lista aberta cobre os campos de baixo, e só fecha com um clique fora dela.
addEventListener('mousedown', (e) => { if (!e.target.closest('#pop,[data-automation-id=multiSelectContainer]')) document.querySelector('#pop')?.remove(); });
// Lista desenhada: as opções só existem enquanto está aberta.
const lista = (id, rotulo, itens) => campo(id, rotulo, `<button type=button aria-haspopup=listbox aria-label="${rotulo} Selecione uma opção" onclick="abre(this,'${itens}')" onkeydown="if(event.key==='Escape')fecha(this)">Selecione uma opção</button>`);
const fecha = (b) => { document.getElementById(b.getAttribute('aria-controls'))?.remove(); b.setAttribute('aria-expanded', 'false'); };
const abre = (b, itens) => { if (b.getAttribute('aria-expanded') === 'true') return fecha(b); const u = document.createElement('ul'); u.id = 'l' + Math.random(); u.setAttribute('role', 'listbox');
  b.setAttribute('aria-controls', u.id); b.setAttribute('aria-expanded', 'true');
  for (const t of ['Selecione uma opção', ...itens.split(',')]) { const o = document.createElement('li'); o.setAttribute('role', 'option'); o.textContent = t; o.onclick = () => { b.textContent = t; fecha(b); }; u.append(o); }
  setTimeout(() => document.body.append(u), 100); };
let n = 0;
const painel = { 'Experiência profissional': () => texto('Título do cargo*', 'cargo' + n) + texto('Empresa*', 'empresa' + n) +
    `<fieldset><legend>Experiência profissional</legend><label>Trabalhando aqui <input type=checkbox onchange="this.closest('[role=group]').querySelectorAll('[data-automation-id=formField-data]')[1].hidden=this.checked"></label></fieldset>` + data('De*') + data('Até*'),
  'Formação': () => pesquisa('school', 'Escola ou Universidade*') + data('De', true) + data('Até (efetivo ou esperado)', true),
  'Certificações': () => pesquisa('certification', 'Certificação*') + texto('Número da certificação', 'num' + n) + data('Data de emissão', false, true) + data('Data de vencimento', false, true) + '<div data-automation-id=formField-anexo><label>Anexos</label><input type=file></div>',
  'Idiomas': () => lista('language', 'Idioma*', 'Alemão,Inglês,Português') + `<div><input type=checkbox id=fl${n}><label for=fl${n}>Sou fluente neste idioma.</label></div>` + lista('prof', 'Geral*', 'Básico,Intermediário,Nativo') };
for (const nome of ['Experiência profissional', 'Formação', 'Certificações', 'Idiomas', 'Habilidades']) {
  const s = document.createElement('div'); s.setAttribute('role', 'group'); s.setAttribute('aria-labelledby', nome[0] + '-section'); s.innerHTML = `<h4>${nome}</h4>`; pagina.append(s);
  if (nome === 'Habilidades') { s.insertAdjacentHTML('beforeend', pesquisa('skills', 'Digite as habilidades que quer adicionar')); continue; }
  // O site troca o botão a cada clique.
  const botao = (t) => { const b = document.createElement('button'); b.dataset.automationId = 'add-button'; b.textContent = t; b.onclick = () => { n++; b.remove();
    s.insertAdjacentHTML('beforeend', `<div role=group class=painel aria-labelledby=p${n}-panel><h5>${nome} ${n}</h5><button onclick="this.closest('.painel').remove()">Excluir</button>${painel[nome]()}</div>`); botao('Adicionar outro'); }; s.append(b); };
  botao('Adicionar'); }
</script>"""


@pytest.mark.ui
async def test_minha_experiencia_inteira(janela, claude, monkeypatch):  # noqa: F811
    monkeypatch.setattr("app.dominios.candidatura.perfil.idiomas", lambda _: "Português nativo, inglês intermediário")
    monkeypatch.setattr("app.dominios.candidatura.preenchimento.cadastro.certificados_da_vaga",
                        lambda _: ["Python 3", "SQL Avançado", "Docker na prática"])
    base, _ = janela
    monkeypatch.setitem(sites.SITES, regras.plataforma(base), workday)
    monkeypatch.setattr("tests.test_formulario.PAGINA", PAGINA)
    await nav.abrir(f"{base}/vaga")
    pagina = sessao.pagina_de(nav._sessao())
    await pagina.wait_for_selector('[data-automation-id="add-button"]')
    lido = """() => [...document.querySelectorAll('.painel')].map((p) => [...p.querySelectorAll('input:not([data-automation-id]):not([type=checkbox])')].map((i) => i.value)
      .concat([...p.querySelectorAll('[data-automation-id=selectedItem]')].map((e) => e.lastChild.textContent))
      .concat([...p.querySelectorAll('[data-automation-id=dateInputWrapper]')].filter((e) => e.checkVisibility()).map((e) => [...e.querySelectorAll('div')].map((d) => d.textContent).join('/')).filter((t) => !t.endsWith('MM/AAAA'))))"""
    certo = [["Dev", "Acme", "10/2025"], ["Analista", "Beta", "04/2024", "09/2025"], ["", "Unicamp", "2020", "2023"], ["", "", "", "SQL Avançado - Escola B"], [], []]
    idiomas = """() => [...document.querySelectorAll('.painel')].filter((p) => /^Idiomas/.test(p.innerText))
      .map((p) => [...[...p.querySelectorAll('[aria-haspopup]')].map((b) => b.textContent), p.querySelector('[type=checkbox]').checked])"""
    falados = [["Português", "Nativo", True], ["Inglês", "Intermediário", False]]
    habilidades = "[...document.querySelectorAll('[id=\"skills--skills\"]')].map((e) => [...e.parentElement.querySelectorAll('li')].map((x) => x.lastChild.textContent)).flat()"
    for _ in range(700):
        if await pagina.evaluate(lido) == certo and await pagina.evaluate(idiomas) == falados and len(await pagina.evaluate(habilidades)) == 2 and nav.estado()["fase"] == "esperando":
            break
        await asyncio.sleep(0.1)
    assert await pagina.evaluate(lido) == certo, nav.estado()
    assert await pagina.evaluate(idiomas) == falados
    assert sorted(await pagina.evaluate(habilidades)) == ["Docker", "Python"]  # Terraform o site não tem
    await asyncio.sleep(1)
    assert await pagina.locator(".painel").count() == 6  # o painel de certificação que sobrou vazio saiu
    assert await pagina.title() == ""  # sem avançar
    await esperar("esperando")


@pytest.mark.ui
async def test_certificado_fora_da_lista_vira_outro_com_numero_data_e_anexo(janela, claude, monkeypatch, tmp_path):  # noqa: F811
    monkeypatch.setattr("app.dominios.candidatura.preenchimento.cadastro.certificados_da_vaga",
                        lambda _: ["SQL Avançado", "Docker na prática", "Python 3"])

    def pdf_de(_, nome):
        arquivo = tmp_path / f"{nome}.pdf"
        arquivo.write_bytes(b"%PDF-1.4")
        return arquivo, arquivo.name

    monkeypatch.setattr(f, "arquivo_do_certificado", pdf_de)
    monkeypatch.setattr("app.dominios.candidatura.perfil.arquivo_do_certificado", pdf_de)
    base, _ = janela
    monkeypatch.setitem(sites.SITES, regras.plataforma(base), workday)
    monkeypatch.setattr("tests.test_formulario.PAGINA", PAGINA.replace("'Zebra'", "'Zebra', 'Outro', 'Outros idiomas'"))
    await nav.abrir(f"{base}/vaga")
    pagina = sessao.pagina_de(nav._sessao())
    await pagina.wait_for_selector('[data-automation-id="add-button"]')
    lido = """() => [...document.querySelectorAll('.painel')].filter((p) => /^Certifica/.test(p.innerText))
      .map((p) => [p.querySelector('[data-automation-id=selectedItem]')?.lastChild.textContent, p.querySelector('[id^=num]').value,
        [...p.querySelectorAll('[data-automation-id=dateInputWrapper]')].map((e) => [...e.querySelectorAll('div')].map((d) => d.textContent).join('/')).join(' '),
        p.querySelector('[type=file]').files[0]?.name])"""
    vazia = "DD/MM/AAAA"
    certo = [["SQL Avançado - Escola B", "", f"{vazia} {vazia}", "SQL Avançado.pdf"],
             ["Outro", "ABC123XY", f"13/08/2026 {vazia}", "Docker na prática.pdf"], ["Outro", "", f"{vazia} {vazia}", "Python 3.pdf"]]
    for _ in range(700):
        if await pagina.evaluate(lido) == certo and nav.estado()["fase"] == "esperando":
            break
        await asyncio.sleep(0.1)
    assert await pagina.evaluate(lido) == certo, nav.estado()
    # Um painel que eu abri à mão também vira "Outro", com os dados do certificado dele.
    await pagina.evaluate("""() => { document.querySelectorAll('.painel').forEach((p) => /^Certifica/.test(p.innerText) && p.remove());
      [...document.querySelectorAll('[role=group]')].find((s) => /^Certifica/.test(s.innerText)).querySelector('[data-automation-id=add-button]').click(); }""")
    certo = [["Outro", "", f"{vazia} {vazia}", "Python 3.pdf"]]
    for _ in range(300):
        if await pagina.evaluate(lido) == certo and nav.estado()["fase"] == "esperando":
            break
        await asyncio.sleep(0.1)
    assert await pagina.evaluate(lido) == certo, nav.estado()
    assert await pagina.title() == ""  # sem avançar


def test_o_mesmo_rotulo_muda_com_a_secao():
    def r(rotulo, secao):
        return workday.resposta(regras.rotulo_limpo(rotulo), secao, fatos(), {})

    assert r("Título do cargo*", "Experiência profissional 1") == ("exp_cargo", "")
    assert r("Experiência profissional 1: Trabalhando aqui", "Experiência profissional 1") == ("exp_atual", "")
    assert r("De*", "Experiência profissional 2") == ("exp_inicio", "")
    assert r("Até (efetivo ou esperado)", "Formação 1") == ("form_fim", "")
    assert r("Departamento*", "Endereço") is None and r("De", "Certificações 1") is None
    assert r("Número da certificação", "Certificações 2") == ("curso_numero", "") and r("Data de vencimento", "Certificações 1") == ("ignorar", "")


async def test_ano_sozinho_nao_leva_o_dia(claude):  # noqa: F811
    c = regras.Campo(id="1", rotulo="Até", tipo="data", secao="Formação 1", so_ano=True)
    await na_sessao(f.guardar_resposta, "Até", "2019")
    await f.resolver([c], site="myworkdayjobs.com", fatos=fatos(), vaga=None)
    assert (c.valor, c.situacao) == ("2023", "pronto")


def test_o_painel_que_ja_tem_idioma_fica_com_o_dele(monkeypatch):
    monkeypatch.setattr("app.dominios.candidatura.perfil.idiomas", lambda _: "Português nativo, inglês intermediário")
    campos = [{"secao": f"Idiomas {n}", "rotulo": "Idioma*", "atual": a} for n, a in ((1, "Inglês"), (2, ""), (3, "Alemão"))]
    lidos = workday.arrumar([*campos, {"secao": "Formação 1", "rotulo": "De", "atual": ""}], fatos())
    assert [c["secao"] for c in lidos] == ["Idiomas: inglês", "Idiomas: Português", "Idiomas 3", "Formação 1"]
    assert workday.resposta("geral", "Idiomas: inglês", fatos(), {}) == ("idioma", "intermediário")
    assert workday.resposta("sou fluente neste idioma", "Idiomas: inglês", fatos(), {}) == ("idioma", "Não")


def test_certificado_so_leva_data_e_anexo_depois_do_nome():
    def painel(atual):
        return [{"secao": "Certificações 1", "rotulo": r, "atual": a} for r, a in (("Certificação*", atual), ("Data de emissão", ""), ("Anexos", ""))]

    assert len(workday.arrumar(painel(""), fatos())) == 1
    assert len(workday.arrumar(painel("SQL Avançado"), fatos())) == 3
    assert workday.resposta("arraste e solte os arquivos aqui ou", "Currículo/CV", fatos(), {}) == ("curriculo", "")


def test_o_site_completa_o_nome_da_faculdade():
    def linha(nome):
        return {("form_instituicao", ""): regras.Campo(id="1", rotulo="Escola", tipo="combo", atual=nome)}

    assert f.item_da_linha(fatos(), "form", linha("Unicamp Tecnologia"), set()) == 0
    assert f.item_da_linha(fatos(), "form", linha("Unicampista"), set()) == -1
    assert f.no_formato(regras.Campo(id="1", rotulo="Data de emissão", tipo="data"), "2026") == ""
