"""O preenchimento de formulário: o que vai em cada campo, e o navegador de verdade."""
from __future__ import annotations

import asyncio
import json

import pytest

from app.core.db.session import na_sessao
from app.core.llm import gateway
from app.core.llm.tipos import RespostaCrua
from app.dominios.candidatura import vagas
from app.dominios.candidatura.modelos import PerfilMestre
from app.dominios.candidatura.modelos.vaga import Vaga
from app.dominios.candidatura.perfil import montar_fatos
from app.dominios.candidatura.preenchimento import conexao, leitura, regras, respostas, sessao
from app.dominios.candidatura.preenchimento import formulario as f
from app.dominios.candidatura.preenchimento import navegador as nav
from app.dominios.candidatura.preenchimento.escrita import escrever

PERFIL = {
    "nome": "Ana Souza Lima", "resumo": "Desenvolvedora Python.",
    "contato": {"email": "ana@exemplo.com.br", "telefone": "(11) 90000-0000",
                "linkedin": "https://linkedin.com/in/ana", "localizacao": "Campinas, SP"},
    "experiencias": [{"empresa": "Acme", "cargo": "Dev", "periodo": "10/2025 – atual"},
                     {"empresa": "Beta", "cargo": "Analista", "periodo": "04/2024 – 09/2025"}],
    "titulo": "Desenvolvedora de IA", "habilidades": [{"nome": "Terraform"}, {"nome": "Python"}, {"nome": "Docker"}],
    "certificacoes": [
        {"nome": "Python 3", "instituicao": "Escola A", "tema": "Python", "carga": "40h"}, {"nome": "Boas-vindas", "cadastro": False},
        {"nome": "SQL Avançado", "instituicao": "Escola B"}, {"nome": "Docker na prática", "instituicao": "Escola C",
                                                                 "numero": "ABC123XY", "emissao": "13/08/2026"}],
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
    lista = [regras.Campo(id=str(i), **c) for i, c in enumerate(campos)]
    await f.resolver(lista, site=site, fatos=fatos(), vaga=None)
    return lista


def test_a_mesma_plataforma_em_empresas_diferentes():
    assert regras.plataforma("https://empresa-a.gupy.io/job/1") == regras.plataforma("https://empresa-b.gupy.io/x")
    assert regras.plataforma("https://www.vagas.com.br/vaga") == "vagas.com.br"


def test_formatos_que_o_perfil_nao_tem_viram_vazio():
    mes = regras.Campo(id="1", rotulo="Início", tipo="month")
    dia = regras.Campo(id="1", rotulo="Início", tipo="date")
    # O ano sozinho: "12/2026" num campo de quatro letras virava "1220".
    assert f.no_formato(regras.Campo(id="1", rotulo="Ano de conclusão (ou previsão)", tipo="text"), "12/2026") == "2026"
    assert f.no_formato(regras.Campo(id="1", rotulo="Conclusão", tipo="text", so_ano=True), "12/2026") == "2026"
    assert f.no_formato(regras.Campo(id="1", rotulo="Mês e ano", tipo="text"), "12/2026") == "12/2026"
    assert f.no_formato(regras.Campo(id="1", rotulo="Fim", tipo="text", exemplo="dd/mm/aaaa"), "12/2026") == ""
    assert f.no_formato(mes, "10/2025") == "2025-10"
    assert f.no_formato(dia, "10/2025") == ""
    assert f.no_formato(dia, "03/10/2025") == "2025-10-03"
    assert f.no_formato(regras.Campo(id="1", rotulo="UF", tipo="select", opcoes=["RJ"]), "SP") == ""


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
    campos = [regras.Campo(id=str(i), rotulo=r, tipo=t) for i, (r, t) in enumerate(
        [("Empresa", "text"), ("Cargo", "text"), ("Trabalho atual", "checkbox")])]
    await f.resolver(campos, site="x.com", fatos=fatos(), vaga=None, usados=usados)
    assert [c.valor for c in campos] == ["Beta", "Analista", ""]
    # Só a empresa, sem o cargo, pode ser outra passagem pela mesma empresa.
    assert f.ja_na_pagina(fatos(), "Acme")["exp"] == []


async def test_cada_linha_recebe_os_dados_do_seu_item(claude):
    def c(rotulo, atual=""):
        return {"rotulo": rotulo, "tipo": "text", "secao": "Experiência", "atual": atual}

    claude.chaves = {"Entrada": "exp_inicio", "Saída": "exp_fim"}
    # A que ainda trabalha não mostra a saída, e a segunda da página é a primeira do perfil.
    r = await resolver(c("Empresa", "Beta"), c("Entrada"), c("Saída"), c("Empresa", "Acme"), c("Entrada"))
    assert [x.valor for x in r] == ["Beta", "04/2024", "09/2025", "Acme", "10/2025"]
    r = await resolver(c("Empresa", "Acme"), c("Entrada"), c("Empresa"), c("Entrada"), c("Saída"))
    assert [x.valor for x in r] == ["Acme", "10/2025", "Beta", "04/2024", "09/2025"]
    # Uma que o perfil não tem fica como está, sem dado de outra.
    r = await resolver(c("Empresa", "Outra SA"), c("Entrada"))
    assert [(x.valor, x.situacao) for x in r] == [("", "preenchido"), ("", "perguntar")]


def test_nao_cadastra_sozinho_o_que_pode_ser_repetido():
    usados = f.ja_na_pagina(fatos(), "Acme\nEngenheira")
    assert f.talvez_repetido(fatos(), "exp", usados, "Acme\nEngenheira")
    assert not f.talvez_repetido(fatos(), "exp", usados, "Nenhuma experiência")


def test_a_secao_diz_de_quem_e_a_data():
    assert f.valor_da_chave("form_curso", fatos()) == "ADS"
    assert f.valor_da_chave("curso_descricao", fatos()) == "Python. Carga horária: 40h."
    assert f.valor_da_chave("curso_nivel", fatos()) == "Certificação"
    assert regras.na_secao("exp_inicio", "Quais são suas formações") == "form_inicio"
    assert regras.na_secao("form_curso", "Cursos e certificações") == "curso_nome"
    assert regras.na_secao("exp_inicio", "Experiências") == "exp_inicio"
    assert regras.na_secao("exp_inicio", "Outras informações") == "exp_inicio"
    assert regras.rotulo_limpo("Descrição das atividades 146/2000") == "descricao das atividades"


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


async def test_cadastro_do_perfil_vale_com_outro_rotulo_e_nao_vai_ao_claude(claude):
    for k, v in {"CPF": "000.000.000-00", "Número": "10", "Sexo": "Feminino", "Gênero": "Cisgênero",
                 "Possui CNH": "Sim", "Raça": "Parda", "Possui deficiência": "Não"}.items():
        await na_sessao(f.guardar_resposta, k, v)
    r = await resolver(
        {"rotulo": "CPF * Pedimos o CPF para evitar candidatura duplicada", "tipo": "text"},
        {"rotulo": "Num. Opcional", "tipo": "text"},
        {"rotulo": "Gênero", "tipo": "select", "opcoes": ["Masculino", "Feminino"]},
        {"rotulo": "Qual o seu gênero? Opcional", "tipo": "select", "opcoes": ["Cisgênero", "Transgênero"]},
        {"rotulo": "Você possui CNH?", "tipo": "radio", "opcoes": ["Sim", "Não"]},
        {"rotulo": "Qual a sua raça/cor? Opcional", "tipo": "select", "opcoes": ["Branca", "Parda"]},
        {"rotulo": "Você possui alguma deficiência?", "tipo": "radio", "opcoes": ["Sim", "Não"]},
        {"rotulo": "RG do responsável", "tipo": "text"},
    )
    assert [c.valor for c in r] == ["000.000.000-00", "10", "Feminino", "Cisgênero", "Sim", "Parda", "Não", ""]
    assert claude.prompts == []


async def test_hibrido_so_em_sao_paulo_e_genero_como_o_site_chama(claude):
    for pergunta, resposta in {"Híbrido em São Paulo": "Sim", "Gênero": "Cisgênero", "Sexo": "Masculino",
                               "Identidade de gênero": "Homem Cisgênero", "Fora dos grupos de diversidade": "Sim"}.items():
        await na_sessao(f.guardar_resposta, pergunta, resposta)
    hibrido = "Você tem disponibilidade para trabalhar no modelo híbrido em {}, Brasil, 1x por semana?*"
    r = await resolver(
        *({"rotulo": hibrido.format(c), "tipo": "radio", "opcoes": ["Sim", "Não"]} for c in ("São Paulo, São Paulo", "Recife, Pernambuco")),
        {"rotulo": "Identidade de gênero", "tipo": "select", "opcoes": ["Cisgênero", "Transgênero"]},
        {"rotulo": "Gênero", "tipo": "select", "opcoes": ["Feminino", "Masculino"]},
        {"rotulo": "Não pertenço a nenhum dos grupos", "tipo": "checkbox", "opcoes": ["Sim", "Não"]},
    )
    assert [c.valor for c in r] == ["Sim", "", "Cisgênero", "Masculino", "Sim"]


async def test_rotulos_da_workday(claude):
    await na_sessao(f.guardar_resposta, "Rua", "Rua das Flores")
    await na_sessao(f.guardar_resposta, "Número", "10")
    claude.chaves = {"Have you ever worked for Acme?*": "ignorar", "Buscar vagas": "ignorar"}
    r = await resolver(
        {"rotulo": "Sobrenome da mãe", "tipo": "text"}, {"rotulo": "Linha de endereço 1*", "tipo": "text"},
        {"rotulo": "Código telefônico do país*", "tipo": "text"}, {"rotulo": "Buscar vagas", "tipo": "text"},
        {"rotulo": "Have you ever worked for Acme?*", "tipo": "radio", "opcoes": ["Sim", "Não"]},
    )
    assert [c.valor for c in r] == ["", "Rua das Flores, 10", "", "", ""]
    assert [c.situacao for c in r] == ["perguntar", "pronto", "ignorado", "ignorado", "perguntar"]
    assert not respostas.da_para_responder(r[0]) and respostas.da_para_responder(r[4])


def test_como_ficou_sabendo_e_a_fonte_da_vaga():
    vaga = Vaga(fonte="Linkedin")
    campos = [regras.Campo(id="0", rotulo="Como você ficou sabendo sobre nós?*", tipo="select", opcoes=["Gupy", "LinkedIn"]),
              regras.Campo(id="1", rotulo="Como você ficou sabendo sobre nós?*", tipo="text", exemplo="Pesquisar")]
    for c in campos:
        c.chave = regras.chave_por_regra(c)
        f.decidir(c, fatos=fatos(), vaga=vaga, respostas={})
    assert [(c.valor, c.situacao) for c in campos] == [("LinkedIn", "pronto"), ("Linkedin", "perguntar")]


async def test_telefone_com_codigo_do_pais(claude):
    campo = {"rotulo": "Celular*", "tipo": "tel", "exemplo": "55 (00) 00000-0000"}
    r = await resolver(campo, {**campo, "atual": "1 (19) 00000-000"}, {**campo, "atual": "55 (11) 90000-0000"})
    assert r[0].valor == "5511900000000"
    assert [c.situacao for c in r[1:]] == ["diferente", "preenchido"]
    (c,) = await resolver({**campo, "exemplo": "+55"})
    assert (c.valor, c.situacao) == ("+5511900000000", "pronto")


async def test_habilidades_de_comportamento_saem_da_lista_do_site(claude):
    lista = ["Comunicação", "Organização", "Liderança", "Proatividade", "Flexibilidade", "Empatia",
             "Foco no cliente", "Autoconfiança", "Falar em público", "Trabalho em equipe"]
    (c,) = await resolver({"rotulo": "Pesquise uma habilidade", "tipo": "varios", "opcoes": lista})
    assert (c.valor, c.situacao, c.opcoes) == ("", "perguntar", lista) and respostas.da_para_responder(c)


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
    pode = [c for c in campos if respostas.da_para_responder(c)]
    assert [c.rotulo for c in pode] == ["Seu nível?", "Seu inglês?", "Conte um projeto"]
    r = await respostas.responder(pode, fatos=fatos(), vaga=None)
    assert r["0"] == ("Pleno", []) and "1" not in r  # opção que não existe não entra
    assert len(r["2"][1]) == 2  # número e tecnologia fora do perfil: avisa


async def test_rascunho_vem_sem_embrulho_e_o_que_falta_nao_e_tecnologia(monkeypatch):
    async def gerar(*a, **k):
        return RespostaCrua(texto='{"resposta": "{{FALTA: qual adaptação}}"}', modelo="x")

    monkeypatch.setattr(f.gateway, "gerar", gerar)
    assert await respostas.rascunho("Precisa de adaptação?", fatos=fatos(), vaga=None) == ("{{FALTA: qual adaptação}}", [])


async def test_o_que_ja_esta_escrito_nao_e_trocado_sozinho(claude):
    r = await resolver(
        {"rotulo": "Cidade", "tipo": "text", "atual": "São Paulo"},
        {"rotulo": "Telefone", "tipo": "text", "atual": "+55 11 90000-0000"},
    )
    assert [c.situacao for c in r] == ["diferente", "preenchido"]


def test_link_que_nao_abre():
    for link in (None, "", "file:///etc/passwd", "javascript:1", "https://www.linkedin.com/jobs/1"):
        with pytest.raises(sessao.NavegadorErro):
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
CNH = """<!doctype html><style>label{cursor:pointer}</style><section><h2>Outras informações</h2>
<div tabindex=0><p>Qual a categoria da sua CNH?*</p><div id=chips><input id=inputField placeholder="Selecione..."></div>
<div id=ops></div></div></section><script>
// Como no site real: as opções só existem na página com a lista aberta.
const mostra=()=>{ops.innerHTML=['Selecionar todos','ACC','A','B','C'].filter((o)=>o.toLowerCase().includes(inputField.value.toLowerCase()))
  .map((o)=>`<div><label><input type=checkbox id="${o}"></label><label for="${o}"><span>${o}</span></label></div>`).join('')};
inputField.onclick=inputField.oninput=mostra;
inputField.onblur=()=>setTimeout(()=>{ops.innerHTML=''},80);ops.onmousedown=(e)=>e.preventDefault();
ops.onchange=(e)=>{chips.insertAdjacentHTML('afterbegin',`<div class=chip><div role=tooltip>${e.target.id}</div><p>${e.target.id}</p>
<button type=button data-testid=close-button><span data-icon=cancel></span></button></div>`);inputField.placeholder=''};
</script>"""
INHIRE = """<!doctype html><style>.react-dropdown-select{cursor:pointer}</style><section><h2>Seus dados</h2>
<div><label for=tel>Celular com DDD</label><div><div class=react-dropdown-select aria-label="Dropdown select"><div class=react-dropdown-select-content><svg width=20 height=20></svg></div>
<input name=ddi style="opacity:0;width:0;position:absolute"></div><input id=tel type=tel value="+55"></div></div><div id=resto></div></section><script>
// Como no inHire: a caixa tem um campo invisível dentro, e a cidade só abre depois do país.
const caixa=(nome,rotulo,vazio,ops,depois)=>{const d=document.createElement('div');d.id='c_'+nome;
  d.innerHTML=`<label for=${nome}>${rotulo}</label><div id=${nome}><div class=react-dropdown-select aria-label="Dropdown select"><div class=react-dropdown-select-content>${vazio}</div>
  <input name=${nome} tabindex=-1 style="opacity:0;width:0;position:absolute"></div></div>`;
  const b=d.querySelector('.react-dropdown-select');b.onclick=()=>{const aberta=b.querySelector('.ops');if(aberta)return aberta.remove();
    const l=document.createElement('div');l.className='ops';
    if(ops.length>9){const q=document.createElement('input');q.placeholder='Pesquisar';q.onclick=(e)=>e.stopPropagation();l.append(q);
      q.oninput=()=>setTimeout(()=>mostra(ops.filter((o)=>o.toLowerCase().includes(q.value.toLowerCase()))),1500)}
    const mostra=(quais)=>{l.querySelectorAll('[role=option]').forEach((x)=>x.remove());for(const o of quais.slice(0,10)){const s=document.createElement('div');s.setAttribute('role','option');const [titulo,sobre]=o.split('|');s.innerHTML=`<div>${titulo}</div>`+(sobre?`<div>${sobre}</div>`:'');
      s.onclick=(e)=>{e.stopPropagation();b.firstElementChild.textContent=titulo;l.remove();depois?.()};l.append(s)}};mostra(ops);b.append(l)};return d};
resto.append(caixa('pais','País de origem*','Selecione o país',['Argentina (AR)','Brasil (BR)'],()=>{
  if(!window.cidade)resto.append(caixa('cidade','Cidade*','Informe sua cidade',[...Array.from({length:30},(_,i)=>'Outra '+i+' - AC'),'Campinas - AC','Campinas - SP','Campinas do Sul - SP']))}));
resto.append(caixa('id','Qual é a sua identidade de gênero?','Selecione',['Homem Transgênero|Não se identifica com o sexo do nascimento.','Homem Cisgênero|Se identifica com o sexo do nascimento.']));
resto.append(caixa('cor','Qual é a sua cor ou raça?','Selecione',['Branca|Tem a pele clara.','Parda|Tem mistura de raças.']));
resto.append(caixa('pcd','Deseja se candidatar para a vaga como pessoa com deficiência?','Selecione',['Sim','Não']));
</script>"""
RECRIA = """<!doctype html><section><h2>Minhas informações</h2>
<label>Como você ficou sabendo sobre nós?*<input id=fonte placeholder=Pesquisar onclick="ops.hidden=false"></label>
<div id=ops role=listbox hidden><div role=option><label><input type=radio name=o>Agency</label></div></div>
<fieldset><legend>Have you ever worked for Acme?*</legend>
<label><input type=radio name=t>Sim</label><label><input type=radio name=t>Não</label></fieldset>
<div id=campos><p><label>Nome(s)*<input id=nome></label></p><p><label>Sobrenome da mãe<input id=mae></label></p>
<p><label>Sobrenome*<input id=sobrenome></label></p><p><label>Linha de endereço 1*<input id=rua></label></p>
<p><label>Código telefônico do país*<input id=pais placeholder=Pesquisar></label></p>
<p><label>Cidade*<input id=cidade></label></p><p><label>Celular*<input id=cel></label></p></div>
<div style="height:3000px"></div></section><script>
// Como na Workday: cada escrita recria os outros campos, com o mesmo valor.
window.focos=0;
const liga=(e)=>{e.onfocus=()=>window.focos++;e.onblur=()=>{for(const x of campos.querySelectorAll('input')){
  if(x===e)continue;const n=document.createElement('input');n.id=x.id;n.placeholder=x.placeholder;n.value=x.value;liga(n);x.replaceWith(n)}}};
campos.querySelectorAll('input').forEach(liga);
// Este campo nunca aceita: o clique é tampado.
cidade.parentElement.style.position='relative';
cidade.parentElement.insertAdjacentHTML('beforeend','<i style="position:absolute;inset:0;z-index:9"></i>');
</script>"""
CELULAR = """<!doctype html><label>Celular com DDD<input id=livre type=tel value="+55"></label>
<label>Telefone<input id=fixo type=tel value="+55"></label><script>
fixo.oninput=()=>{if(!fixo.value.startsWith('+55'))fixo.value='+55'};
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


# inHire: a segunda aba só destrava com a primeira completa.
ABAS = """<!doctype html><form onsubmit="document.title='ENVIOU';return false"><button type=button data-id=informationForm onclick="info.hidden=!(div.hidden=true)">1. Informações</button>
<button type=button id=aba data-id=diversityForm data-disabled=true onclick="if(aba.dataset.disabled!=='true'){div.hidden=!(info.hidden=true);document.title+='aba'}">2. Diversidade</button>
<div id=info><label>Nome completo*<input id=nome oninput="ve()"></label><label>Pretensão salarial como CLT*<input id=sal oninput="ve()"></label><button type=button onclick="document.title='AVANCOU'">Avançar</button></div>
<div id=div hidden><label>Qual é a sua cor ou raça?<select id=cor><option value="">Selecione<option>Branca<option>Parda</select></label><button>Continuar inscrição</button></div></form>
<script>const ve=()=>{aba.dataset.disabled=String(!(nome.value&&sal.value))}</script>"""
# Catho: cargo e empresa são texto livre, com sugestões que não têm o que escrevi.
CATHO = """<div id=v><h2>Experiência profissional</h2><div id=lista></div><button id=add type=button ADD onclick="d.hidden=!(v.hidden=true)">adicionar experiência</button></div>
<form id=d hidden onsubmit="return false"><h1>Experiência profissional</h1><label for=cargo>Qual era o seu cargo *</label><input id=cargo role=combobox aria-autocomplete=list oninput="sugere()" onblur="sug.innerHTML=''"><br>
<label for=company>Qual é o nome da empresa *</label><input id=company role=combobox aria-autocomplete=list oninput="sugere()" onblur="sug.innerHTML=''"><div id=sug></div>
<button type=button onclick="if(!company.value||!cargo.value)return;lista.innerHTML+='<p>'+company.value+' - '+(MUDA?'Outro cargo':cargo.value)+'</p>';company.value=cargo.value='';v.hidden=!(d.hidden=true)">Salvar</button>
<button type=button onclick="document.title='VOLTOU'">Voltar</button></form>
<script>if(DEMORA){v.append('Aguarde, carregando!');setTimeout(()=>{v.lastChild.remove();lista.innerHTML='<p>Acme - Dev</p>'},1500)}
const sugere=()=>{sug.innerHTML='<div role=option>Outra Ltda</div><div role=option>Mais uma SA</div>'}</script>"""


# JobBol: cada item é um cartão que se edita ali mesmo e grava sozinho, sem "Salvar".
CARTOES = """<!doctype html><section><h2>Cargos que você procura</h2><label>Adicionar cargo<input id=novo></label></section>
<section><h2>Experiência profissional</h2><div id=exps></div><button type=button onclick="exp()">Adicionar experiência</button></section>
<section><h2>Cursos e certificações</h2><div id=cursos></div><button type=button onclick="curso()">Adicionar curso</button></section>
<section><h2>Idiomas</h2><label><span style="text-transform:uppercase">Idioma</span> <input id=idioma></label></section>
<section><h2>Voluntariado e conquistas</h2><div><label>Ano <input id=premio maxlength=4></label></div>
<button type=button onclick="document.title='ERRADO'">Adicionar</button></section>
<p>Quer em arquivo? <a href="/vaga">Escolha o modelo e o que incluir</a></p><script>
const cartao=(onde,campos)=>{const a=document.createElement('article');a.className='jb-cv-item';a.innerHTML=campos.map(([r,v])=>`<label>${r} <input value="${v||''}"></label>`).join('')
  +'<button type=button aria-label="Remover este item">Remover</button>';onde.append(a)};
const exp=(c,e,i,f)=>cartao(exps,[['Cargo',c],['Empresa',e],['Entrada',i],...(f===null?[]:[['Saída',f]])]);
const curso=(n,i)=>cartao(cursos,[['Curso',n],['Instituição',i],['Vence em']]);
exp('Desenvolvedora','Acme','10/2025',null);exp('Analista','Beta','');curso('SQL Avançado','');curso('Curso de fora','Outra');
</script>"""


# BTG: a lista já está na página, escondida, e "Adicionar curso" é outra faculdade.
BTG = """<!doctype html><style>.fechada{display:none}</style><h2>Candidatar-se a essa vaga de emprego</h2><app-input-autocomplete title="Nome da Universidade (caso não encontre)"></app-input-autocomplete><app-input-autocomplete title=Disciplina></app-input-autocomplete>
<btg-select><label for=g>Grau *</label><input id=g readonly placeholder=Grau onclick="lg.className=''"><div id=lg class=fechada><ul role=listbox>
<li role=option>Ensino Médio</li><li role=option>Graduação</li></ul></div></btg-select>
<btg-select><label for=v>Precisa de visto? *</label><input id=v readonly placeholder="Precisa de visto?" onclick="lv.className=''"><div id=lv class=fechada><ul role=listbox>
<li role=option>Sim</li><li role=option>Não</li></ul></div></btg-select>
<label>Ano de conclusão<input id=ano maxlength=4></label><label>Mês de conclusão<input id=mes maxlength=2></label>
<button type=button onclick="document.title='ERRADO'">Adicionar curso</button><script>
document.querySelectorAll('li').forEach((l)=>l.onclick=()=>{const s=l.closest('btg-select');s.querySelector('input').value=l.textContent;s.querySelector('div').className='fechada'});
// A busca demora, e as sugestões ficam dentro do componente.
const NOMES={Disciplina:['Análise de Sistemas','ADS e afins']};
customElements.define('app-input-autocomplete',class extends HTMLElement{connectedCallback(){const r=this.attachShadow({mode:'open'});
  r.innerHTML=`<label>${this.title} <span>*</span></label><input><ul></ul>`;const [i,u]=[r.querySelector('input'),r.querySelector('ul')];
  i.oninput=()=>setTimeout(()=>{u.innerHTML=(NOMES[this.title]||['Unicamp','Outra']).filter((n)=>n.toLowerCase().includes(i.value.toLowerCase())).map((n)=>`<li role=option>${n}</li>`).join('');
    u.querySelectorAll('li').forEach((l)=>l.onclick=()=>{i.value=l.textContent;u.innerHTML=''})},300)}});
</script>"""


@pytest.fixture
async def janela(claude, monkeypatch, tmp_path):
    pytest.importorskip("playwright")
    pedidos = []

    async def atender(leitor, escritor):
        pedidos.append((await leitor.readline()).decode().split(" ")[1])
        corpo = ("<input type=password>" if "entrar" in pedidos[-1]
                 else INHIRE if "inhire" in pedidos[-1] else RECRIA if "recria" in pedidos[-1] else CELULAR if "celular" in pedidos[-1] else CNH if "cnh" in pedidos[-1] else VARIAS if "varias" in pedidos[-1] else DESENHADO if "desenhado" in pedidos[-1] else ABAS if "abas" in pedidos[-1] else CATHO.replace("ADD", "disabled" * ("cathomao" in pedidos[-1])).replace("MUDA", "true" if "cathomuda" in pedidos[-1] else "false").replace("DEMORA", "true" if "cathocheia" in pedidos[-1] else "false") if "catho" in pedidos[-1] else BTG if "btg" in pedidos[-1] else CARTOES if "cartoes" in pedidos[-1] else CURSOS if "cursos" in pedidos[-1] else UM_POR_VEZ if "umporvez" in pedidos[-1] else PAGINA).encode()
        escritor.write(b"HTTP/1.1 200 OK\r\nContent-Type: text/html; charset=utf-8\r\nConnection: close\r\n"
                       + f"Content-Length: {len(corpo)}\r\n\r\n".encode() + corpo)
        await escritor.drain()
        escritor.close()

    servidor = await asyncio.start_server(atender, "127.0.0.1", 0)
    base = f"http://127.0.0.1:{servidor.sockets[0].getsockname()[1]}"
    monkeypatch.setattr(conexao, "SEM_JANELA", True)
    monkeypatch.setattr(nav.settings, "chrome_perfil", "")
    monkeypatch.setattr(sessao, "INTERVALO", 0.1)
    monkeypatch.setattr(sessao, "MINHA_VEZ", 0.5)
    monkeypatch.setattr(sessao, "PAUSA", 0)
    monkeypatch.setattr(conexao, "SESSAO", tmp_path / "navegador")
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
        if await sessao.pagina_de(nav._sessao()).input_value("#sal") == "2":
            break
        await asyncio.sleep(0.1)
    campos = await esperar("esperando")
    pagina = sessao.pagina_de(nav._sessao())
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
    with pytest.raises(sessao.NavegadorErro):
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
    pagina = sessao.pagina_de(nav._sessao())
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
    pagina = sessao.pagina_de(nav._sessao())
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
    pagina = sessao.pagina_de(nav._sessao())
    assert (await pagina.inner_text("#lista")).split("\n\n") == ["Python 3", "SQL Avançado", "Docker na prática"]
    assert "cadastrei 3" in nav.estado()["aviso"]
    assert await pagina.title() != "ENVIOU"


@pytest.mark.ui
@pytest.mark.parametrize("eu_abro", [False, True])
async def test_salva_uma_por_uma_quando_o_formulario_esconde_a_lista(janela, claude, eu_abro):
    base, _ = janela
    claude.chaves.update({"Qual era o seu cargo *": "exp_cargo", "Qual é o nome da empresa *": "exp_empresa"})
    await nav.abrir(f"{base}/catho{'mao' * eu_abro}")
    pagina = sessao.pagina_de(nav._sessao())
    if eu_abro:  # o clique dele não pegou, e eu mesmo abri
        while "Parei" not in nav.estado()["aviso"]:
            await asyncio.sleep(0.2)
        await pagina.evaluate("add.disabled = false; add.click()")
    try:
        await pagina.wait_for_function("document.querySelectorAll('#lista p').length === 2", timeout=50000)
    except Exception as e:
        raise AssertionError(nav.estado()) from e
    assert await pagina.evaluate("lista.innerText.split('\\n').filter(Boolean)") == ["Acme - Dev", "Beta - Analista"]
    assert await pagina.title() != "VOLTOU"


@pytest.mark.ui
@pytest.mark.parametrize(("pagina_", "ficou"), [("cathocheia", ["Acme - Dev", "Beta - Analista"]),
                                                ("cathomuda", ["Acme - Outro cargo", "Beta - Outro cargo"])])
async def test_nao_repete_o_que_o_site_demora_a_mostrar_ou_renomeia(janela, claude, pagina_, ficou):
    base, _ = janela
    claude.chaves.update({"Qual era o seu cargo *": "exp_cargo", "Qual é o nome da empresa *": "exp_empresa"})
    await nav.abrir(f"{base}/{pagina_}")
    pagina = sessao.pagina_de(nav._sessao())
    try:
        await pagina.wait_for_function("document.querySelectorAll('#lista p').length === 2", timeout=40000)
    except Exception as e:
        raise AssertionError(nav.estado()) from e
    await asyncio.sleep(3)  # tempo de sobra para repetir, se fosse repetir
    assert await pagina.evaluate("lista.innerText.split('\\n').filter(Boolean)") == ficou


@pytest.mark.ui
async def test_jobbol_cartoes_que_gravam_sozinhos(janela, claude, monkeypatch):
    base, _ = janela
    monkeypatch.setitem(nav.sites.SITES, regras.plataforma(base), nav.sites.jobbol)
    claude.chaves = {"Ano": "curso_ano"}
    await nav.abrir(f"{base}/cartoes")
    pagina = sessao.pagina_de(nav._sessao())
    try:
        await pagina.wait_for_function("cursos.children.length === 4 && cursos.lastChild.querySelector('input').value === 'Docker na prática'", timeout=30000)
        await asyncio.wait_for(nav._sessao().lote, 30)
    except Exception as e:
        raise AssertionError(nav.estado()) from e
    await asyncio.sleep(1)
    valores = "(d) => [...d.children].map((a) => [...a.querySelectorAll('input')].map((i) => i.value))"
    # O que já estava lá fica, cada linha completa com os dados do seu item, e só entra o que falta.
    assert await pagina.evaluate(f"({valores})(exps)") == [
        ["Desenvolvedora", "Acme", "10/2025"], ["Analista", "Beta", "04/2024", "09/2025"]]
    assert await pagina.evaluate(f"({valores})(cursos)") == [
        ["SQL Avançado", "Escola B", ""], ["Curso de fora", "Outra", ""], ["Python 3", "Escola A", ""],
        ["Docker na prática", "Escola C", ""]]
    assert await pagina.evaluate("[novo.value, premio.value, idioma.value, document.title]") == ["", "", "", ""]
    assert pagina.url.endswith("/cartoes")  # não seguiu o link "Escolha o modelo"
    assert next(c for c in nav.estado()["campos"] if c["rotulo"].lower() == "idioma")["atual"] == ""


async def test_btg_o_que_e_do_dono_fica_com_ele(claude):
    for pergunta, valor in {"Raça": "Parda", "Possui deficiência": "Não"}.items():
        await na_sessao(f.guardar_resposta, pergunta, valor)

    class Vaga:
        salario_json, curriculo_json, descricao, fonte = {"pedir": 5000}, None, "", ""

    campos = [regras.Campo(id=str(i), rotulo=r, tipo="lista", opcoes=o) for i, (r, o) in enumerate([
        ("Poderia fornecer seus dados de remuneração anterior, se houver? *", ["até R$ 4.000", "de R$ 4.001 à R$ 6.000"]),
        ("Possui parentesco com algum funcionário do BTG Pactual? *", ["Yes", "No"]),
        ("Com qual raça você se identifica? *", ["Branca", "Parda"]),
        ("Você tem algum tipo de deficiência? *", ["Não gostaria de informar", "Não sou PCD"])])]
    await f.resolver(campos, site="btgpactual.com", fatos=fatos(), vaga=Vaga())
    # A remuneração anterior não é o quanto pedir.
    assert [(c.valor, c.situacao) for c in campos] == [
        ("", "perguntar"), ("", "perguntar"), ("Parda", "pronto"), ("Não sou PCD", "pronto")]
    assert not any(respostas.da_para_responder(c) for c in campos[:2])


@pytest.mark.ui
async def test_btg_lista_escondida_e_a_data_da_faculdade(janela, claude, monkeypatch):
    base, _ = janela
    monkeypatch.setitem(nav.sites.SITES, regras.plataforma(base), nav.sites.btg)
    await na_sessao(f.guardar_resposta, "Ano de conclusão", "2025")  # respondi num curso, noutro site
    await na_sessao(f.guardar_resposta, "Grau", "Graduação")
    await na_sessao(f.guardar_resposta, "Precisa de visto?", "Não")
    claude.respostas = {"Disciplina *": "ADS e afins"}
    await nav.abrir(f"{base}/btg")
    pagina = sessao.pagina_de(nav._sessao())
    try:
        await pagina.wait_for_function("mes.value && g.value && v.value", timeout=15000)
    except Exception as e:
        raise AssertionError(nav.estado()) from e
    await esperar("esperando")
    await asyncio.sleep(1)
    assert await pagina.evaluate("[g.value, v.value, ano.value, mes.value, document.title]") == ["Graduação", "Não", "2023", "12", ""]
    busca = "[...document.querySelectorAll('app-input-autocomplete')].map((e) => e.shadowRoot.querySelector('input').value)"
    disciplina = {}
    for _ in range(100):  # "ADS" não está igual na lista: o Claude escolhe entre as parecidas
        disciplina = next(c for c in nav.estado()["campos"] if c["rotulo"].startswith("Disciplina"))
        if disciplina["situacao"] == "conferir":
            break
        await asyncio.sleep(0.1)
    assert disciplina["situacao"] == "conferir", nav.estado()
    assert await pagina.evaluate(busca) == ["Unicamp", "ADS e afins"]
    assert "Nome da Universidade" in await pagina.evaluate(leitura.ESTRUTURA)


def test_a_catho_corta_o_cargo_no_traco():
    ana = montar_fatos(PerfilMestre(nome="Ana", experiencias=[{"empresa": "Acme", "cargo": "Dev - Projetos de IA"}]))
    assert f.ja_na_pagina(ana, "Dev - Acme\n10/2025 - Atual")["exp"] == [0]
    assert f.ja_na_pagina(ana, "Analista - Acme")["exp"] == []


@pytest.mark.ui
async def test_seleciona_marca_e_poe_so_o_ano(janela, claude):
    base, _ = janela
    claude.chaves = {"Ano de conclusão": "form_fim", "Data de início Mês": "form_inicio", "Data de início Ano": "form_inicio"}
    claude.respostas = {"Nível do curso": "Superior - Tecnólogo", "Já concluí este curso": "Sim",
                        "Tenho experiência com Python": "Sim", "Quero receber novidades": "Sim", "Li e aceito os termos": "Sim"}
    await nav.abrir(f"{base}/desenhado")
    await esperar("esperando")
    pagina = sessao.pagina_de(nav._sessao())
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
    pagina = sessao.pagina_de(nav._sessao())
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


@pytest.mark.ui
async def test_categoria_da_cnh_escolhe_e_le_a_etiqueta(janela, claude):
    base, _ = janela
    await na_sessao(f.guardar_resposta, "Categoria da CNH", "B")
    await nav.abrir(f"{base}/cnh")
    pagina = sessao.pagina_de(nav._sessao())
    try:
        await pagina.wait_for_selector(".chip", timeout=15000)
    except Exception as e:
        raise AssertionError(nav.estado()) from e
    await asyncio.sleep(1)
    campos = await esperar("esperando")
    assert await pagina.evaluate("[...document.querySelectorAll('.chip p')].map((e) => e.textContent)") == ["B"]
    assert campos["Qual a categoria da sua CNH?*"]["situacao"] == "preenchido", campos
    # Página que já abre com a etiqueta: o nome do campo continua sendo a pergunta.
    await pagina.evaluate("document.querySelectorAll('[data-copiloto-escolhidos]').forEach((e) => e.removeAttribute('data-copiloto-escolhidos'))")
    lido = await pagina.evaluate(leitura.LER)
    assert [c["rotulo"] for c in lido["campos"]] == ["Qual a categoria da sua CNH?*"]


@pytest.mark.ui
async def test_listas_do_inhire(janela, claude):
    base, _ = janela
    for pergunta, resposta in {"País": "Brasil", "Identidade de gênero": "Homem Cisgênero", "Raça": "Branca",
                               "Possui deficiência": "Não"}.items():
        await na_sessao(f.guardar_resposta, pergunta, resposta)
    await nav.abrir(f"{base}/inhire")
    pagina = sessao.pagina_de(nav._sessao())
    try:
        await pagina.wait_for_function("document.querySelector('#cidade')?.innerText.includes(' - ')", timeout=20000)
    except Exception as e:
        raise AssertionError(nav.estado()) from e
    campos = await esperar("esperando")
    assert await pagina.evaluate("['pais','cidade','id','cor','pcd'].map((n) => document.getElementById(n).innerText.trim())") == [
        "Brasil (BR)", "Campinas - SP", "Homem Cisgênero", "Branca", "Não"], campos
    assert {c["situacao"] for c in campos.values()} == {"preenchido"}, campos


async def test_opcao_com_descricao_vale_pelo_titulo(claude):
    opcoes = ["Homem Cisgênero: Se identifica com o sexo.", "Homem Transgênero: Não se identifica."]
    c = regras.Campo(id="1", rotulo="Identidade de gênero", tipo="lista", opcoes=opcoes)
    assert f.no_formato(c, "homem cisgenero") == opcoes[0]
    assert f.no_formato(c, "Homem Cisgênero Se identifica com o sexo.") == opcoes[0]  # como já foi guardada
    assert f.no_formato(c, "Homem") == ""  # começo parecido não é a mesma coisa
    c.opcoes = ["Sim: física", "Sim: visual", "Não"]
    assert f.no_formato(c, "Sim") == ""  # duas servem: quem escolhe sou eu
    # Escolhida, a caixa mostra só o título: não é diferente do que respondi.
    await na_sessao(f.guardar_resposta, "Identidade de gênero", "Homem Cisgênero")
    await na_sessao(f.guardar_resposta, "Qual é a sua identidade de gênero?", "Homem Cisgênero Se identifica com o sexo.")
    r = await resolver({"rotulo": "Qual é a sua identidade de gênero?", "tipo": "lista", "atual": "Homem Cisgênero"})
    assert r[0].situacao == "preenchido"


@pytest.mark.ui
async def test_segue_para_a_aba_de_diversidade_e_nao_envia(janela, claude, monkeypatch):
    base, _ = janela
    monkeypatch.setitem(nav.sites.SITES, regras.plataforma(base), nav.sites.inhire)
    await na_sessao(f.guardar_resposta, "Raça", "Branca")
    await nav.abrir(f"{base}/abas")
    pagina = sessao.pagina_de(nav._sessao())
    await esperar("esperando")
    await asyncio.sleep(1.5)
    assert await pagina.evaluate("[nome.value, div.hidden]") == ["Ana Souza Lima", True]  # falta o salário
    await pagina.evaluate("sal.value = '1000'; ve()")
    try:
        await pagina.wait_for_function("cor.value === 'Branca'", timeout=20000)
    except Exception as e:
        raise AssertionError(nav.estado()) from e
    await pagina.evaluate("document.querySelector('[data-id=informationForm]').click()")
    await asyncio.sleep(2)
    assert await pagina.evaluate("[info.hidden, document.title]") == [False, "aba"]  # voltei, e ele não insiste


@pytest.mark.ui
async def test_site_que_recria_os_campos_nao_faz_recomecar(janela, claude):
    base, _ = janela
    claude.chaves = {"Nome(s)*": "primeiro_nome"}
    await nav.abrir(f"{base}/recria")
    campos = await esperar("esperando")
    pagina = sessao.pagina_de(nav._sessao())
    assert await pagina.evaluate("[nome.value, sobrenome.value, mae.value, pais.value, cel.value]") == [
        "Ana", "Souza Lima", "", "", "(11) 90000-0000"], campos
    assert campos["Cidade*"]["situacao"] == "falhou"
    assert campos["Have you ever worked for Acme?*"]["opcoes"] == ["Sim", "Não"]
    # Abro a lista e escolho com calma: a opção não é campo, e ele não insiste no que falhou.
    focos = await pagina.evaluate("window.focos")
    await pagina.click("#fonte")
    await pagina.evaluate("scrollTo(0, 1500)")
    await asyncio.sleep(2)
    await esperar("esperando")
    assert await pagina.evaluate("[window.focos, scrollY]") == [focos, 1500]
    assert "Agency" not in {c["rotulo"] for c in nav.estado()["campos"]}


@pytest.mark.ui
async def test_espera_enquanto_eu_mexo_na_pagina(janela):
    base, _ = janela
    await nav.abrir(f"{base}/celular")
    await esperar("esperando")
    s = nav._sessao()
    pagina = sessao.pagina_de(s)
    await pagina.mouse.move(10, 10)
    await pagina.evaluate("document.body.insertAdjacentHTML('afterbegin', '<label>Nome completo<input id=nome></label>')")
    for i in range(15):
        await pagina.mouse.move(20 + i, 10)
        await asyncio.sleep(0.1)
    assert (await pagina.input_value("#nome"), s.fase) == ("", "sua_vez")
    await pagina.wait_for_function("nome.value == 'Ana Souza Lima'", timeout=10000)
    # O meu próprio mouse e as minhas teclas não contam como dele.
    assert not await sessao.dono_mexendo(s)


@pytest.mark.ui
async def test_celular_que_ja_nasce_com_o_codigo_do_pais(janela):
    base, _ = janela
    await nav.abrir(f"{base}/celular")
    campos = await esperar("esperando")
    pagina = sessao.pagina_de(nav._sessao())
    assert await pagina.evaluate("[livre.value, fixo.value]") == ["+5511900000000"] * 2, campos


@pytest.mark.ui
async def test_no_meu_chrome_so_mexe_na_aba_que_abriu(janela, monkeypatch, tmp_path):
    from playwright.async_api import async_playwright

    base, _ = janela
    async with async_playwright() as pw:
        meu = await pw.chromium.launch_persistent_context(
            tmp_path / "chrome", headless=True, args=["--remote-debugging-port=0"])
        minha = meu.pages[0]
        await minha.goto(f"{base}/vaga")
        monkeypatch.setattr(nav.settings, "chrome_perfil", str(tmp_path / "chrome"))

        for _ in range(2):  # a segunda vaga troca a aba da primeira
            await nav.abrir(f"{base}/vaga")
            await esperar("esperando")
            assert len(meu.pages) == 2
        aba = sessao.pagina_de(nav._sessao())
        assert await aba.input_value("#nome") == "Ana Souza Lima"
        assert await minha.input_value("#nome") == ""

        async with aba.expect_popup():
            await aba.evaluate("window.open('/entrar', '_blank', 'noopener')")
        await esperar("login")  # segue a aba que o site abriu

        await nav.fechar()
        assert meu.pages == [minha] and nav.estado()["aberto"] is False

        await nav.abrir(f"{base}/vaga")
        await sessao.pagina_de(nav._sessao()).close()
        for _ in range(50):
            if not nav.estado()["aberto"]:
                break
            await asyncio.sleep(0.1)
        assert nav.estado()["aberto"] is False and meu.pages == [minha]
        await meu.close()


async def test_chrome_sem_permissao_explica_o_que_fazer(tmp_path):
    with pytest.raises(sessao.NavegadorErro, match="chrome://inspect"):
        await conexao.meu_chrome(tmp_path, None)


async def test_resposta_sem_pergunta_nao_serve_para_as_outras(claude):
    await na_sessao(f.guardar_resposta, "*", "Não")
    await na_sessao(f.guardar_resposta, "Sim", "Não")
    assert not {"", "sim"} & (await na_sessao(f._memoria, "gupy.io"))[1].keys()
    # A que já estava no banco também não vale.
    c = regras.Campo(id="1", rotulo="Você já automatizou processos?", tipo="textarea")
    f.decidir(c, fatos=fatos(), vaga=None, respostas={"": "Não"})
    assert (c.situacao, c.valor) == ("perguntar", "")


def test_o_que_ganho_hoje_nao_e_o_que_peco():
    chave = lambda r: regras.chave_por_regra(regras.Campo(id="1", rotulo=r, tipo="textarea"))  # noqa: E731
    assert chave("3. Qual é o seu pacote de remuneração atual? *") == "pergunta"
    assert chave('4. Qual é a sua pretensão salarial? (não colocar "a combinar") *') == "salario"
    assert chave("Pretensão salarial atual") == "salario"


@pytest.mark.ui
async def test_perguntas_da_gupy_tem_o_titulo_como_rotulo(janela):
    await nav.abrir(f"{janela[0]}/entrar")
    await esperar("login")
    nav.pausar(True)
    pagina = sessao.pagina_de(nav._sessao())
    await pagina.set_content("""<h1>Perguntas criadas pela empresa</h1>
      <div><div><h3>1. Você já automatizou processos?<strong> *</strong></h3><div><div>
        <textarea placeholder="Digite sua resposta aqui"></textarea><br><small>Máx. 1000 caracteres<br></small></div></div></div></div>
      <div><div><h3>2. Trabalha 100% presencial?<strong> *</strong></h3><div>
        <label><input type="checkbox" name="a"><span>Sim</span></label>
        <label><input type="checkbox" name="b"><span>Não</span></label></div></div></div>
      <div><h3>3. Como soube da vaga? *</h3><label><input type="checkbox">LinkedIn</label><label><input type="checkbox">Outros</label></div>""")
    lidos = (await pagina.evaluate(leitura.LER))["campos"]
    assert [(c["rotulo"], c["tipo"], c["opcoes"]) for c in lidos] == [
        ("1. Você já automatizou processos? *", "textarea", []),
        ("2. Trabalha 100% presencial? *", "radio", ["Sim", "Não"]),
        ("3. Como soube da vaga? *", "varios", ["LinkedIn", "Outros"]),
    ]
    # Marca só o que respondi, e trocar desmarca a anterior.
    marcadas = "[...document.querySelectorAll('input')].map((e) => e.checked)"
    s = nav._sessao()
    for valor, ficou in (("Sim", [True, False]), ("Não", [False, True])):
        c = regras.Campo(**{**lidos[1], "id": f"0-{lidos[1]['id']}"}, valor=valor)
        s.quadros[c.id] = pagina.main_frame
        await escrever(s, c)
        assert (c.situacao, c.atual) == ("preenchido", valor)
        assert (await pagina.evaluate(marcadas))[:2] == ficou
    c = regras.Campo(**{**lidos[2], "id": f"0-{lidos[2]['id']}"}, valor="LinkedIn | Outros")
    s.quadros[c.id] = pagina.main_frame
    await escrever(s, c)
    assert (await pagina.evaluate(marcadas))[2:] == [True, True]
    assert (await pagina.evaluate(leitura.LER))["campos"][2]["atual"] == "LinkedIn | Outros"


def test_grupo_de_caixas_virgula_na_opcao_e_aceite():
    c = regras.Campo(id="1", rotulo="Já trabalhou aqui? *", tipo="varios", caixas=True, opcoes=["Sim, já atuei", "Não"])
    assert f.no_formato(c, "Sim, já atuei") == "Sim, já atuei"
    assert f.no_formato(regras.Campo(id="1", rotulo="Skills", tipo="varios", opcoes=["Python", "SQL"]), "python, SQL") == "Python | SQL"
    assert respostas.da_para_responder(c)
    c.opcoes = ["Li e aceito os termos", "Não"]
    assert not respostas.da_para_responder(c)
