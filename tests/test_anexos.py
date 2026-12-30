"""Anexos: cada site pede e recusa de um jeito, e só vale o que ele aceitou."""
from __future__ import annotations

import asyncio

import pytest

from app.dominios.candidatura.preenchimento import anexos, escrita, regras, sessao
from app.dominios.candidatura.preenchimento import navegador as nav
from tests.test_formulario import claude, janela  # noqa: F401


def test_nome_curto_corta_entre_palavras_e_guarda_a_extensao():
    longo = "certificado-fundamentos-da-ia-moderna-machine-learning-llms-e-agentes.pdf"
    assert anexos.nome_curto(longo) == "certificado-fundamentos-da-ia-moderna-machine.pdf"
    assert anexos.nome_curto("curriculo-ana.pdf") == "curriculo-ana.pdf"
    assert len(anexos.nome_curto("a" * 90 + ".pdf")) == 50
    assert anexos.nome_curto("curriculo-ana-souza.pdf", 17) == "curriculo-ana.pdf"


@pytest.mark.parametrize(("accept", "serve"), [
    ("", True), (".docx, .doc, .pdf, .txt", True), ("application/pdf", True), ("pdf,doc", True), ("*/*", True),
    (".doc,.docx", False), ("image/*", False),
])
def test_formatos_que_o_campo_aceita(accept, serve):
    assert anexos.aceita(accept, "Curriculo.PDF", "application/pdf") is serve


@pytest.mark.parametrize(("rotulo", "secao", "chave"), [
    ("Selecionar arquivo", "Carregue o seu currículo", "curriculo"), ("Selecionar arquivo", "Cover letter", "carta"),
    ("Anexar outros documentos", "Currículo/CV", "arquivo"), ("Selecionar arquivo", "Documentos", "arquivo"),
])
def test_o_titulo_da_secao_diz_qual_e_o_anexo(rotulo, secao, chave):
    assert regras.chave_por_regra(regras.Campo(id="1", rotulo=rotulo, tipo="file", secao=secao)) == chave


# `recebe(arquivo)` é o site: guarda o nome ou mostra o erro do jeito dele.
BASE = """<!doctype html><h2>Carregue o seu currículo</h2><div id=caixa>CAMPO</div><h2>Contato</h2>
<label>Nome completo <input id=nome></label><script>window.tentativas = 0; window.aceito = "";
const recebe = (f) => { tentativas++; setTimeout(() => { REGRA }, 300); };</script>"""
CAMPO = """<label class=envio><input type=file ACCEPT style="display:none" onchange="recebe(this.files[0])"><span role=button>Carregar</span></label>DICA<p id=e class=upload-error></p>"""
BOTAO = """<button type=button onclick="const i=document.createElement('input');i.type='file';i.onchange=()=>recebe(i.files[0]);caixa.append(i);i.click()">Selecionar arquivo</button>"""
CURTO = "if (f.name.length > 30) e.textContent = '* O nome do arquivo não pode ultrapassar 30 caracteres.'; else { e.textContent = ''; aceito = f.name; }"
AVISO = "const a = document.createElement('div'); a.className = 'toast'; a.textContent = 'Formato de arquivo inválido'; document.body.append(a); setTimeout(() => a.remove(), 4000);"

CASOS = {  # página, o que o site aceitou, quantas tentativas, o que aparece no painel
    "nome comprido": (BASE.replace("CAMPO", CAMPO).replace("REGRA", CURTO), "curriculo-ana-souza-lima.pdf", 1, ""),
    "limite menor": (BASE.replace("CAMPO", CAMPO).replace("REGRA", CURTO.replace("30", "20")), "curriculo-ana.pdf", 2, ""),
    "recusa ao lado": (BASE.replace("CAMPO", CAMPO).replace("REGRA", "e.textContent = 'Arquivo corrompido'"), "", 1, "Arquivo corrompido"),
    "recusa solta": (BASE.replace("CAMPO", CAMPO).replace("REGRA", AVISO), "", 1, "Formato de arquivo inválido"),
    "dica em vermelho": (BASE.replace("CAMPO", CAMPO.replace("DICA", "<p class=error>Tamanho máximo: 5 MB</p>")).replace("REGRA", "aceito = f.name"),
                         "curriculo-ana-souza-lima.pdf", 1, ""),
    "outro formato": (BASE.replace("CAMPO", CAMPO.replace("ACCEPT", 'accept=".doc,.docx"')).replace("REGRA", ""), "", 0, "O site só aceita .doc,.docx"),
    "botão que cria o campo": (BASE.replace("CAMPO", BOTAO).replace("REGRA", "aceito = f.name"), "curriculo-ana-souza-lima.pdf", 1, ""),
}


@pytest.mark.ui
@pytest.mark.parametrize("caso", CASOS)
async def test_anexa_uma_vez_e_conta_a_recusa(caso, janela, claude, monkeypatch, tmp_path):  # noqa: F811
    corpo, aceito, tentativas, recado = CASOS[caso]
    base, _ = janela
    monkeypatch.setattr("tests.test_formulario.PAGINA", corpo.replace("DICA", "").replace("ACCEPT", ""))
    arquivo = tmp_path / "a.pdf"
    arquivo.write_bytes(b"%PDF-1.4")

    async def pdf(session, vaga_id):
        return arquivo, "curriculo-ana-souza-lima-especialista-em-engenharia-de-dados-acme.pdf"

    monkeypatch.setattr(escrita.servico, "pdf_da_vaga", pdf)

    class ComCurriculo:
        id, titulo, empresa, descricao, fonte = "x", "Dev", "Acme", "Python", ""
        curriculo_json, salario_json, analise_json = {"titulo": "Dev"}, {"pedir": 1}, None

    async def obter(session, vaga_id):
        return ComCurriculo()

    monkeypatch.setattr(nav.vagas, "obter", obter)
    await nav.abrir(f"{base}/vaga", vaga_id="x")
    pagina = sessao.pagina_de(nav._sessao())
    situacao = "falhou" if recado else "preenchido"

    def anexo():
        return next((c for c in nav.estado()["campos"] if c["tipo"] == "file"), {"situacao": "", "avisos": []})

    for _ in range(200):
        if anexo()["situacao"] == situacao and nav.estado()["fase"] == "esperando" and await pagina.input_value("#nome"):
            break
        await asyncio.sleep(0.1)
    await asyncio.sleep(2)  # mais algumas leituras: não pode anexar de novo nem mudar de ideia
    assert await pagina.evaluate("[aceito, tentativas]") == [aceito, tentativas], nav.estado()
    assert anexo()["situacao"] == situacao and recado in " ".join(anexo()["avisos"]), anexo()
