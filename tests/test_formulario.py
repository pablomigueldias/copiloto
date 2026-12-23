"""O preenchimento de formulário: o que vai em cada campo, e o navegador de verdade."""
from __future__ import annotations

import asyncio
import json

import pytest

from app.core.db.session import na_sessao
from app.core.llm import gateway
from app.core.llm.tipos import RespostaCrua
from app.dominios.candidatura import formulario as f
from app.dominios.candidatura import navegador as nav
from app.dominios.candidatura import vagas
from app.dominios.candidatura.modelos import PerfilMestre
from app.dominios.candidatura.perfil import montar_fatos

PERFIL = {
    "nome": "Ana Souza Lima", "resumo": "Desenvolvedora Python.",
    "contato": {"email": "ana@exemplo.com.br", "telefone": "(11) 90000-0000",
                "linkedin": "https://linkedin.com/in/ana", "localizacao": "Campinas, SP"},
    "experiencias": [{"empresa": "Acme", "cargo": "Dev", "periodo": "10/2025 – atual"},
                     {"empresa": "Beta", "cargo": "Analista", "periodo": "04/2024 – 09/2025"}],
    "titulo": "Desenvolvedora de IA", "habilidades": [{"nome": "Terraform"}, {"nome": "Python"}, {"nome": "Docker"}],
    "certificacoes": [
        {"nome": "Python 3", "instituicao": "Escola A", "tema": "Python", "carga": "40h"}, {"nome": "Boas-vindas", "cadastro": False},
        {"nome": "SQL Avançado", "instituicao": "Escola B"}, {"nome": "Docker na prática", "instituicao": "Escola C"}],
    "formacao": [{"instituicao": "Unicamp", "curso": "ADS (concluído)", "periodo": "01/2020 – 12/2023"}],
}


class Classificador:
    nome = "falso"

    def __init__(self):
        self.prompts, self.chaves, self.respostas = [], {}, {}

    async def gerar(self, prompt, *, modelo, **_):
        self.prompts.append(prompt)
        if "## As perguntas" in prompt:
            itens = json.loads(prompt[prompt.rindex("## As perguntas") + 16:])
            r = [{"n": i["n"], "resposta": self.respostas.get(i["pergunta"], "")} for i in itens]
            return RespostaCrua(texto=json.dumps({"respostas": r}), modelo=modelo)
        itens = json.loads(prompt[prompt.rindex("\n\n") + 2:])
        campos = [{"n": i["n"], "chave": self.chaves.get(i["rotulo"], "pergunta")} for i in itens]
        return RespostaCrua(texto=json.dumps({"campos": campos}), modelo=modelo)


@pytest.fixture
def claude():
    gateway.resetar_breakers()
    p = Classificador()
    gateway.usar_provider(p)
    yield p
    gateway.usar_provider(None)
    gateway.resetar_breakers()


def fatos():
    return montar_fatos(PerfilMestre(**PERFIL))


async def resolver(*campos, site="gupy.io"):
    lista = [f.Campo(id=str(i), **c) for i, c in enumerate(campos)]
    await f.resolver(lista, site=site, fatos=fatos(), vaga=None)
    return lista


def test_a_mesma_plataforma_em_empresas_diferentes():
    assert f.plataforma("https://empresa-a.gupy.io/job/1") == f.plataforma("https://empresa-b.gupy.io/x")
    assert f.plataforma("https://www.vagas.com.br/vaga") == "vagas.com.br"


def test_formatos_que_o_perfil_nao_tem_viram_vazio():
    mes = f.Campo(id="1", rotulo="Início", tipo="month")
    dia = f.Campo(id="1", rotulo="Início", tipo="date")
    # O ano sozinho: "12/2026" num campo de quatro letras virava "1220".
    assert f.no_formato(f.Campo(id="1", rotulo="Ano de conclusão (ou previsão)", tipo="text"), "12/2026") == "2026"
    assert f.no_formato(f.Campo(id="1", rotulo="Conclusão", tipo="text", so_ano=True), "12/2026") == "2026"
    assert f.no_formato(f.Campo(id="1", rotulo="Mês e ano", tipo="text"), "12/2026") == "12/2026"
    assert f.no_formato(f.Campo(id="1", rotulo="Fim", tipo="text", exemplo="dd/mm/aaaa"), "12/2026") == ""
    assert f.no_formato(mes, "10/2025") == "2025-10"
    assert f.no_formato(dia, "10/2025") == ""
    assert f.no_formato(dia, "03/10/2025") == "2025-10-03"
    assert f.no_formato(f.Campo(id="1", rotulo="UF", tipo="select", opcoes=["RJ"]), "SP") == ""


async def test_regras_nao_chamam_o_claude_e_repetido_e_a_segunda_experiencia(claude):
    r = await resolver(
        {"rotulo": "Nome completo *", "tipo": "text"}, {"rotulo": "E-mail", "tipo": "email"},
        {"rotulo": "Empresa", "tipo": "text"}, {"rotulo": "Empresa", "tipo": "text"},
        {"rotulo": "Empresa", "tipo": "text"},
    )
    assert [c.valor for c in r] == ["Ana Souza Lima", "ana@exemplo.com.br", "Acme", "Beta", ""]
    assert r[4].situacao == "perguntar"
    assert claude.prompts == []


async def test_um_formulario_por_vez_usa_a_proxima_experiencia(claude):
    usados = f.ja_na_pagina(fatos(), "Experiências\nDEV\nAcme\n10/2025 até hoje\nAdicionar experiência")
    assert usados == {"exp": [0], "form": [], "curso": []}
    campos = [f.Campo(id=str(i), rotulo=r, tipo=t) for i, (r, t) in enumerate(
        [("Empresa", "text"), ("Cargo", "text"), ("Trabalho atual", "checkbox")])]
    await f.resolver(campos, site="x.com", fatos=fatos(), vaga=None, usados=usados)
    assert [c.valor for c in campos] == ["Beta", "Analista", ""]
    # Só a empresa, sem o cargo, pode ser outra passagem pela mesma empresa.
    assert f.ja_na_pagina(fatos(), "Acme")["exp"] == []


def test_nao_cadastra_sozinho_o_que_pode_ser_repetido():
    usados = f.ja_na_pagina(fatos(), "Acme\nEngenheira")
    assert f.talvez_repetido(fatos(), "exp", usados, "Acme\nEngenheira")
    assert not f.talvez_repetido(fatos(), "exp", usados, "Nenhuma experiência")


def test_a_secao_diz_de_quem_e_a_data():
    assert f.valor_da_chave("form_curso", fatos()) == "ADS"
    assert f.valor_da_chave("curso_descricao", fatos()) == "Python. Carga horária: 40h."
    assert f.valor_da_chave("curso_nivel", fatos()) == "Certificação"
    assert f.na_secao("exp_inicio", "Quais são suas formações") == "form_inicio"
    assert f.na_secao("form_curso", "Cursos e certificações") == "curso_nome"
    assert f.na_secao("exp_inicio", "Experiências") == "exp_inicio"
    assert f.rotulo_limpo("Descrição das atividades 146/2000") == "descricao das atividades"


async def test_aprende_a_interface_e_nao_pergunta_de_novo(claude):
    claude.chaves = {"Onde você reside hoje": "cidade"}
    campo = {"rotulo": "Onde você reside hoje", "tipo": "text"}
    assert (await resolver(campo))[0].valor == "Campinas"
    de_novo = (await resolver(campo))[0]
    assert (de_novo.valor, de_novo.origem, len(claude.prompts)) == ("Campinas", "memória", 1)


@pytest.mark.parametrize("opcoes, certa", [
    (["Até R$ 3.000,00", "De R$ 3.000,01 a R$ 4.500,00", "Acima de R$ 4.500,00"], 1),
    (["R$ 1.000", "R$ 3.000", "R$ 5.000"], 1),
    (["A partir de 2 mil", "A partir de 4 mil", "A partir de 6 mil"], 1),
    (["1.000 - 2.000", "2.000 - 3.000"], None),
])
def test_salario_escolhe_a_faixa(opcoes, certa):
    assert f.faixa(4200, opcoes) == ("" if certa is None else opcoes[certa])


async def test_sensivel_nunca_vai_ao_claude_nem_e_deduzido(claude):
    r = await resolver(
        {"rotulo": "Raça/cor", "tipo": "select", "opcoes": ["Branca", "Parda"]},
        {"rotulo": "CPF", "tipo": "text"},
        {"rotulo": "Pretensão salarial", "tipo": "text"},
        {"rotulo": "Aceito os termos", "tipo": "checkbox", "opcoes": ["Sim", "Não"]},
    )
    assert {c.situacao for c in r} == {"perguntar"} and claude.prompts == []
    await na_sessao(f.guardar_resposta, "Raça/cor", "Parda")
    r = await resolver({"rotulo": "Raça/cor *", "tipo": "select", "opcoes": ["Branca", "Parda"]})
    assert (r[0].valor, r[0].situacao) == ("Parda", "pronto")


async def test_o_claude_responde_pelo_perfil_sem_inventar(claude):
    claude.respostas = {
        "Seu nível?": "Pleno", "Seu inglês?": "Nativo", "Conte um projeto": "Fiz 97 sistemas em Kubernetes.",
    }
    campos = await resolver(
        {"rotulo": "Seu nível?", "tipo": "radio", "opcoes": ["Júnior", "Pleno"]},
        {"rotulo": "Seu inglês?", "tipo": "radio", "opcoes": ["Básico"]},
        {"rotulo": "Conte um projeto", "tipo": "textarea"},
        {"rotulo": "CPF", "tipo": "text"}, {"rotulo": "Pretensão salarial", "tipo": "text"},
        {"rotulo": "Possui deficiência?", "tipo": "radio", "opcoes": ["Sim", "Não"]},
    )
    pode = [c for c in campos if f.da_para_responder(c)]
    assert [c.rotulo for c in pode] == ["Seu nível?", "Seu inglês?", "Conte um projeto"]
    r = await f.responder(pode, fatos=fatos(), vaga=None)
    assert r["0"] == ("Pleno", []) and "1" not in r  # opção que não existe não entra
    assert len(r["2"][1]) == 2  # número e tecnologia fora do perfil: avisa


async def test_o_que_ja_esta_escrito_nao_e_trocado_sozinho(claude):
    r = await resolver(
        {"rotulo": "Cidade", "tipo": "text", "atual": "São Paulo"},
        {"rotulo": "Telefone", "tipo": "text", "atual": "+55 11 90000-0000"},
    )
    assert [c.situacao for c in r] == ["diferente", "preenchido"]


def test_link_que_nao_abre():
    for link in (None, "", "file:///etc/passwd", "javascript:1", "https://www.linkedin.com/jobs/1"):
        with pytest.raises(nav.NavegadorErro):
            nav.validar_link(link)


UM_POR_VEZ = """<!doctype html><h2>Experiências</h2><div id=cartoes></div>
<form onsubmit="event.preventDefault();cartoes.innerHTML+='<p>'+cargo.value+'</p><p>'+empresa.value+'</p>';this.reset()">
<label>Empresa<input id=empresa></label><label>Cargo<input id=cargo></label>
<label>Data de início<input id=ini></label><button>Salvar</button></form>"""
CURSOS = """<!doctype html><section><h2>Cursos e certificações</h2><div id=add onclick="fx.hidden=false">Adicionar curso ou certificação +</div>
<div id=lista></div><form id=fx hidden onsubmit="event.preventDefault();lista.innerHTML+='<p>'+n.value+'</p>';this.reset();fx.hidden=true">
<label>Nome do curso<input id=n required></label><label>Instituição<input id=i></label><button>Salvar</button></form></section>
<button onclick="document.title='ENVIOU'">Salvar currículo</button><button onclick="document.title='ENVIOU'">Avançar</button>"""
DESENHADO = """<!doctype html><style>.b,.o{cursor:pointer}[hidden]{display:none}</style><section><h2>Formações</h2>
<div><p>Nível do curso</p><div class=b id=nivel onclick="ops.hidden=!ops.hidden"><span>Selecione uma opção</span></div>
<div id=ops hidden><div class=o onclick="nivel.innerText=innerText;ops.hidden=true">Médio</div>
<div class=o onclick="nivel.innerText=innerText;ops.hidden=true">Superior - Tecnólogo</div></div></div>
<label>Ano de conclusão<input id=ano maxlength=4></label>
<div><p>Data de início</p><label>Mês<select id=m><option value="">Selecione<option value=1>Janeiro<option value=2>Fevereiro</select></label>
<label>Ano<select id=a><option value="">Selecione<option>2019<option>2020</select></label></div>
<div role=checkbox aria-checked=false id=formado onclick="ariaChecked=ariaChecked=='true'?'false':'true'">Já concluí este curso</div>
<label><input type=checkbox id=py>Tenho experiência com Python</label>
<label><input type=checkbox id=news>Quero receber novidades</label>
<label><input type=checkbox id=termo>Li e aceito os termos</label></section>"""
VARIAS = """<!doctype html><style>button{cursor:pointer}.l{overflow-y:auto;max-height:0;position:absolute;z-index:2;background:#fff}
.l.aberta{max-height:200px}.l button{display:block}</style>
<section><h2>Sobre você</h2><div><label>Cargos de interesse</label><div class=x><div id=c1><input id=cargo></div></div>
<div class=l id=l1></div><span id=n1>0/2 Cargos</span></div>
<div><p>Adicione uma nova habilidade</p><div class=x><div><input id=hab placeholder="Pesquise uma habilidade"></div></div>
<div id=l2></div></div><div id=c2></div>
<label>Competências<select multiple id=m><option>Java<option>Python<option>SQL</select></label></section>
<section><h2>Cursos e certificações</h2><button type=button id=mais hidden onclick="d.hidden=false"><i class="icon icon-plus"></i>&nbsp;</button><div id=lista></div></section>
<section><h2>Documentos</h2><button type=button onclick="document.title='ERRADO'"><i class="icon-plus"></i>&nbsp;</button></section>
<div role=dialog id=d hidden><h2>Adicionar curso ou certificação</h2><label>Curso<input id=n></label>
<label>Nível<select id=niv><option value="">Nível do curso<option>Certificação<option>Curso</select></label>
<label>Descrição das atividades<textarea id=desc></textarea></label>
<button type=button onclick="if(!niv.value)return;lista.innerHTML+='<p>'+n.value+' - '+niv.value+desc.value+'</p>';n.value=niv.value=desc.value='';d.hidden=true">Salvar</button></div>
<script>
function monta(campo,lista,caixa,nomes,conta){
  nomes.forEach(o=>{const b=document.createElement('button');b.type='button';b.textContent=o;b.onclick=()=>{
    const e=document.createElement('span');e.className='chip';e.textContent=o;caixa.insertBefore(e,campo);campo.value='';
    lista.classList.remove('aberta');if(conta)conta.textContent=caixa.querySelectorAll('.chip').length+'/2 Cargos'};lista.append(b)});
  campo.onfocus=()=>lista.classList.add('aberta');campo.onclick=campo.onfocus;
  campo.onblur=()=>setTimeout(()=>lista.classList.remove('aberta'),50);
  lista.onmousedown=(e)=>e.preventDefault();
  campo.oninput=()=>{lista.classList.add('aberta');for(const b of lista.children)b.hidden=!b.textContent.toLowerCase().includes(campo.value.toLowerCase())};
}
monta(cargo,l1,c1,[...Array(300).keys()].map(i=>'Advogado '+i).concat(['Desenvolvedor(a) de IA','Desenvolvedor(a) Python']),n1);
// Como no site real: ao focar vem só sugestão, a busca demora e a escolha aparece longe do campo.
const mostra=(nomes)=>{l2.innerHTML='';nomes.forEach(o=>{const b=document.createElement('button');b.type='button';b.textContent=o;
  b.onclick=()=>{c2.innerHTML+='<span class=chip>'+o+'</span>';hab.value='';l2.innerHTML=''};l2.append(b)})};
hab.onfocus=()=>mostra(['Autoconfiança','Empatia']);l2.onmousedown=(e)=>e.preventDefault();hab.onblur=()=>setTimeout(()=>l2.innerHTML='',50);
hab.oninput=()=>{const q=hab.value;setTimeout(()=>q&&q===hab.value&&mostra(['Excel','Python','PostgreSQL','Docker'].filter(x=>x.toLowerCase().includes(q.toLowerCase()))),400)};
</script>"""
PAGINA = """<!doctype html><title>Vaga</title><form action="/enviado">
<label>Nome completo <input id=nome></label>
<label for=e>E-mail</label><input id=e type=email value="outro@exemplo.com.br">
<label>Estado <select id=uf><option value="">Escolha<option value=1>RJ<option value=2>SP</select></label>
<fieldset><legend>Aceita viajar?</legend>
<label><input type=radio name=v value=s>Sim</label><label><input type=radio name=v value=n>Não</label></fieldset>
<input id=isca name=nome_completo style="display:none">
<div><p>CPF</p><div><input placeholder="000.000.000-00"></div></div>
<div><p>Seu inglês?</p><div><label><input type=radio name=i>Básico</label><label><input type=radio name=i>Fluente</label></div></div>
<div><p>Anexe seu currículo</p><label>Escolha um arquivo<input type=file style="display:none"></label></div>
<label>Pretensão salarial <select id=sal><option value=0>Selecione<option value=1>Até R$ 3.000<option value=2>De R$ 3.001 a R$ 5.000</select></label>
<p id=l>Escolaridade</p><button type=button id=lista aria-haspopup=listbox aria-labelledby=l
 onclick="ops.hidden=!ops.hidden" onkeydown="if(event.key=='Escape')ops.hidden=true">Selecione</button>
<ul id=ops role=listbox hidden><li role=option onclick="lista.innerText=innerText;ops.hidden=true">Médio</li>
<li role=option onclick="lista.innerText=innerText;ops.hidden=true">Superior</li></ul>
<label>Sua imagem <input type=file id=foto accept="image/*" onchange="window.vezes=(window.vezes||0)+1"></label>
<label>Crie uma senha <input type=password id=senha></label>
<label>Por que esta vaga? <textarea id=porque></textarea></label>
<button>Enviar</button></form>"""


@pytest.fixture
async def janela(claude, monkeypatch, tmp_path):
    pytest.importorskip("playwright")
    pedidos = []

    async def atender(leitor, escritor):
        pedidos.append((await leitor.readline()).decode().split(" ")[1])
        corpo = ("<input type=password>" if "entrar" in pedidos[-1]
                 else VARIAS if "varias" in pedidos[-1] else DESENHADO if "desenhado" in pedidos[-1] else CURSOS if "cursos" in pedidos[-1] else UM_POR_VEZ if "umporvez" in pedidos[-1] else PAGINA).encode()
        escritor.write(b"HTTP/1.1 200 OK\r\nContent-Type: text/html; charset=utf-8\r\nConnection: close\r\n"
                       + f"Content-Length: {len(corpo)}\r\n\r\n".encode() + corpo)
        await escritor.drain()
        escritor.close()

    servidor = await asyncio.start_server(atender, "127.0.0.1", 0)
    base = f"http://127.0.0.1:{servidor.sockets[0].getsockname()[1]}"
    monkeypatch.setattr(nav, "SEM_JANELA", True)
    monkeypatch.setattr(nav, "INTERVALO", 0.1)
    monkeypatch.setattr(nav, "SESSAO", tmp_path / "navegador")
    monkeypatch.setattr(nav, "TELA", tmp_path / "tela")

    async def criar(session):
        session.add(PerfilMestre(ativo=True, **PERFIL))
        await session.commit()

    await na_sessao(criar)
    yield base, pedidos
    await nav.fechar()
    servidor.close()


async def esperar(fase):
    for _ in range(150):
        if nav.estado()["fase"] == fase:
            return {c["rotulo"]: c for c in nav.estado()["campos"]}
        await asyncio.sleep(0.1)
    raise AssertionError(nav.estado())


@pytest.mark.ui
async def test_preenche_de_verdade_e_nunca_envia(janela, claude, monkeypatch, tmp_path):
    base, pedidos = janela
    claude.respostas = {"Seu inglês?": "Básico"}
    v = await na_sessao(vagas.criar, descricao="Vaga de Python. " * 5, link=f"{base}/vaga")
    foto = tmp_path / "foto.jpg"
    foto.write_bytes(b"jpg")
    monkeypatch.setattr(f, "FOTO", foto)

    async def pesquisar(_):
        return {"pedir": 4200}

    monkeypatch.setattr(nav.salario, "pesquisar", pesquisar)
    await nav.abrir(v.link, vaga_id=str(v.id))
    await esperar("esperando")
    for _ in range(80):  # a pesquisa de salário termina depois da primeira leitura
        if await nav._pagina(nav._sessao()).input_value("#sal") == "2":
            break
        await asyncio.sleep(0.1)
    campos = await esperar("esperando")
    pagina = nav._pagina(nav._sessao())
    assert await pagina.input_value("#nome") == "Ana Souza Lima"
    assert await pagina.input_value("#uf") == "2"
    assert await pagina.input_value("#e") == "outro@exemplo.com.br"
    assert await pagina.input_value("#isca") == ""
    assert campos["E-mail"]["situacao"] == "diferente"
    assert campos["Aceita viajar?"]["opcoes"] == ["Sim", "Não"]

    assert await pagina.input_value("#sal") == "2"
    assert await pagina.evaluate("[foto.files[0].name, window.vezes]") == ["foto.jpg", 1]
    # O site esvazia o campo e muda a tela: não anexa outra vez.
    await pagina.evaluate("foto.value=''; document.forms[0].insertAdjacentHTML('afterbegin','<label>Apelido<input></label>')")
    for _ in range(50):
        if any(c["rotulo"] == "Apelido" for c in nav.estado()["campos"]):
            break
        await asyncio.sleep(0.1)
    campos = await esperar("esperando")
    assert await pagina.evaluate("window.vezes") == 1
    assert not any("senha" in r.lower() for r in campos)
    assert campos["Escolaridade"]["opcoes"] == ["Médio", "Superior"]
    await nav.responder(campos["Escolaridade"]["id"], "Superior", guardar=False)
    assert await pagina.inner_text("#lista") == "Superior"

    # Campo sem rótulo ligado a ele: vale a pergunta escrita em volta.
    assert campos["CPF"]["situacao"] == "perguntar"
    for _ in range(80):
        ingles = next(c for c in nav.estado()["campos"] if c["rotulo"] == "Seu inglês?")
        if ingles["situacao"] == "conferir":
            break
        await asyncio.sleep(0.1)
    assert ingles["atual"] == "Básico"
    assert campos["Anexe seu currículo Escolha um arquivo"]["chave"] == "curriculo"

    await nav.responder(campos["Aceita viajar?"]["id"], "Não", guardar=True)
    await nav.responder(campos["E-mail"]["id"], "ana@exemplo.com.br", guardar=False)
    assert await pagina.is_checked('input[value="n"]')
    assert await pagina.input_value("#e") == "ana@exemplo.com.br"
    with pytest.raises(nav.NavegadorErro):
        await nav.responder(campos["Aceita viajar?"]["id"], "Talvez", guardar=False)

    for _ in range(50):
        if (nav.TELA / "campos.json").exists():
            break
        await asyncio.sleep(0.1)
    assert (nav.TELA / "pagina.png").read_bytes()[:4] == b"\x89PNG"
    assert nav.TELA.stat().st_mode & 0o077 == 0

    await nav.guardar_estrutura()
    guardada = next((nav.DATA_DIR / "formularios").glob("*.html")).read_text(encoding="utf-8")
    assert "Escolaridade" in guardada and "ana@exemplo" not in guardada and "Ana Souza" not in guardada

    # O que eu escrevo na janela deixa de ser pergunta no painel.
    await pagina.fill("#porque", "Porque sim")
    for _ in range(50):
        if {c["rotulo"]: c for c in nav.estado()["campos"]}["Por que esta vaga?"]["situacao"] == "preenchido":
            break
        await asyncio.sleep(0.1)
    else:
        raise AssertionError(nav.estado())
    assert not any("enviado" in p for p in pedidos)
    await nav.fechar()
    assert not nav.TELA.exists()


@pytest.mark.ui
async def test_espera_o_login_continua_depois_e_nao_escreve_em_outro_site(janela):
    base, _ = janela
    await nav.abrir(f"{base}/entrar")
    await esperar("login")
    pagina = nav._pagina(nav._sessao())
    await pagina.goto(f"{base}/vaga")
    await esperar("esperando")
    assert await pagina.input_value("#nome") == "Ana Souza Lima"

    await pagina.goto(f"{base.replace('127.0.0.1', 'localhost')}/vaga")
    await esperar("liberar")
    assert await pagina.input_value("#nome") == ""
    nav.liberar(nav.estado()["pedir_site"])
    await esperar("esperando")
    assert await pagina.input_value("#nome") == "Ana Souza Lima"


@pytest.mark.ui
async def test_salvei_a_primeira_experiencia_e_vem_a_segunda(janela, claude):
    base, _ = janela
    claude.chaves = {"Data de início": "exp_inicio"}
    await nav.abrir(f"{base}/umporvez")
    await esperar("esperando")
    pagina = nav._pagina(nav._sessao())
    assert await pagina.input_value("#empresa") == "Acme"
    await pagina.click("button")
    await pagina.wait_for_function("empresa.value == 'Beta' && ini.value == '04/2024'", timeout=15000)
    assert await pagina.input_value("#cargo") == "Analista"


@pytest.mark.ui
async def test_cadastra_todos_os_cursos_que_valem_e_nao_toca_no_resto(janela):
    base, _ = janela
    await nav.abrir(f"{base}/cursos")
    await esperar("esperando")
    await asyncio.wait_for(nav._sessao().lote, 40)  # começa sem eu pedir
    pagina = nav._pagina(nav._sessao())
    assert (await pagina.inner_text("#lista")).split("\n\n") == ["Python 3", "SQL Avançado", "Docker na prática"]
    assert "cadastrei 3" in nav.estado()["aviso"]
    assert await pagina.title() != "ENVIOU"


@pytest.mark.ui
async def test_seleciona_marca_e_poe_so_o_ano(janela, claude):
    base, _ = janela
    claude.chaves = {"Ano de conclusão": "form_fim", "Data de início Mês": "form_inicio", "Data de início Ano": "form_inicio"}
    claude.respostas = {"Nível do curso": "Superior - Tecnólogo", "Já concluí este curso": "Sim",
                        "Tenho experiência com Python": "Sim", "Quero receber novidades": "Sim", "Li e aceito os termos": "Sim"}
    await nav.abrir(f"{base}/desenhado")
    await esperar("esperando")
    pagina = nav._pagina(nav._sessao())
    try:
        await pagina.wait_for_function("py.checked && nivel.innerText.includes('Superior')", timeout=15000)
    except Exception as e:
        raise AssertionError(nav.estado()) from e
    assert await pagina.evaluate("[ano.value, m.value, a.value, formado.ariaChecked]") == ["2023", "1", "2020", "true"]
    # Aceite e divulgação são decisão minha.
    assert await pagina.evaluate("[news.checked, termo.checked]") == [False, False]
    pedido = next(p for p in claude.prompts if "## As perguntas" in p)
    assert "Unicamp" in pedido[pedido.rindex("## As perguntas"):]
    assert list((nav.DATA_DIR / "formularios").glob("*-tela*.html"))


@pytest.mark.ui
async def test_escolhe_varias_e_abre_o_mais_sem_texto(janela, claude):
    base, _ = janela
    claude.chaves = {"Descrição das atividades": "exp_descricao"}
    claude.respostas = {"Cargos de interesse": "Desenvolvedor(a) Python | Astronauta | Desenvolvedor(a) de IA"}
    await nav.abrir(f"{base}/varias")
    pagina = nav._pagina(nav._sessao())
    try:
        await pagina.wait_for_function("n1.textContent == '2/2 Cargos'", timeout=20000)
    except Exception as e:
        raise AssertionError(nav.estado()) from e
    await esperar("esperando")
    escolhas = "(q) => [...document.querySelectorAll(q)].map((e) => e.textContent)"
    assert await pagina.evaluate(escolhas, "#c1 .chip") == ["Desenvolvedor(a) Python", "Desenvolvedor(a) de IA"]
    assert await pagina.evaluate(escolhas, "#c2 .chip") == ["Python", "Docker"]  # Terraform não está na lista
    assert await pagina.evaluate("[...m.selectedOptions].map((o) => o.text)") == ["Python"]
    pedido = next(p for p in claude.prompts if "## As perguntas" in p)
    assert "Advogado" not in pedido[pedido.rindex("## As perguntas"):]

    antes = len(claude.prompts)
    await pagina.evaluate("mais.hidden = false; document.querySelector('section').insertAdjacentHTML('beforeend', '<label>Apelido<input></label>')")
    for _ in range(100):
        if nav._sessao().lote:
            break
        await asyncio.sleep(0.1)
    await asyncio.wait_for(nav._sessao().lote, 50)
    assert await pagina.evaluate(escolhas, "#lista p") == ["Python 3 - CertificaçãoPython. Carga horária: 40h.", "SQL Avançado - Certificação", "Docker na prática - Certificação"], nav.estado()
    assert await pagina.title() != "ERRADO"
    # "Apelido" (dado e resposta) e "Descrição" (dado): nada se repete a cada curso.
    assert len(claude.prompts) - antes <= 3
    assert len(await pagina.evaluate(escolhas, "#c1 .chip")) == 2
    assert len(await pagina.evaluate(escolhas, "#c2 .chip")) == 2  # a tela mudou e não escolheu de novo
