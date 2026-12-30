"""Que dado cada campo pede: o rótulo do site vira uma chave, só com regras."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from app.dominios.candidatura.perfil import normalizar

# Rótulo → dado. A primeira que casar vence: do mais específico ao mais geral.
REGRAS: tuple[tuple[str, str], ...] = (
    (r"^codigo (telefonico )?d[oe] pais$|^country code$|^ddi$", "ignorar"),
    (r"cidade e (o |seu )?(estado|uf)", "localizacao"),
    (r"^qual (e )?(o )?seu nome( completo)?$", "nome"),
    (r"primeiro nome|first name|^nome proprio", "primeiro_nome"),
    (r"sobrenome|ultimo nome|last name|surname", "sobrenome"),
    (r"^nome( completo)?( do candidato)?$|^(full )?name$|^seu nome|^nome e sobrenome", "nome"),
    (r"(como|onde|por onde) .*(soube|sabendo|conheceu|encontrou) .*(nos|vaga|empresa)$|^how did you hear about us$", "fonte"),
    (r"linkedin", "linkedin"),
    (r"github", "github"),
    (r"portfolio|site pessoal|^(web)?site$", "portfolio"),
    (r"^(seu |seu melhor |confirme (o |seu )?)?e-?mail( pessoal| de contato)?$|^email address$", "email"),
    (r"^(seu )?(telefone|celular|whatsapp|phone)( celular| de contato| number| com ddd)?$", "telefone"),
    (r"^cidade( onde (voce )?mora)?$|^city$", "cidade"),
    (r"^(estado|uf|state)$", "estado"),
    (r"^(empresa|company|nome da empresa)$", "exp_empresa"),
    (r"^(cargo|job title|nome do cargo)$", "exp_cargo"),
    (r"^(instituicao( de ensino)?|escola|faculdade|universidade|school)$", "form_instituicao"),
    (r"^(curso|nome do curso)$", "form_curso"),
    (r"^(ano|mes|data) (de |da )?(conclusao|formatura)$", "form_fim"),
)
# O arquivo perfil/6-dados-pessoais.yaml, que o importar_perfil guarda como resposta
# minha. Não vai para o currículo nem para o Claude: só para o campo que casar aqui.
CADASTRO: tuple[tuple[str, str], ...] = (
    (r"^(numero do )?cpf\b", "cpf"), (r"^(numero do )?rg$", "rg"),
    (r"^(data de )?nascimento$|^date of birth$", "data de nascimento"),
    (r"^(qual (e )?(o )?)?(seu )?estado civil$", "estado civil"),
    (r"^cep$", "cep"), (r"^bairro$", "bairro"), (r"^(rua|logradouro)$", "rua"),
    (r"^linha de endereco 1$|^address line 1$", "endereco"), (r"^linha de endereco 2$|^address line 2$", "complemento"),
    (r"^(num|numero)( da (casa|residencia))?$", "numero"), (r"^complemento$", "complemento"),
    (r"^categoria (da )?(sua )?cnh$|^qual a categoria da sua cnh$", "categoria da cnh"),
    (r"^(voce )?(possui|tem) (cnh|carteira de motorista|habilitacao)$", "possui cnh"),
    (r"^((voce )?(possui|tem) (alguma )?deficiencia|(voce )?e (uma )?(pcd|pessoa com deficiencia))$", "possui deficiencia"),
    (r"^deseja se candidatar .*pessoa com deficiencia$", "possui deficiencia"),
    (r"^(qual (e )?(a )?)?(sua )?(raca|cor|etnia)(( ?/ ?| ou )(raca|cor|etnia))?$", "raca"),
    (r"^(qual (e )?(a )?)?(sua )?orientacao sexual$|^como (voce )?descreveria (a )?sua orientacao sexual$", "orientacao sexual"),
    (r"^(qual (e )?(o )?)?(seu )?sexo$", "sexo"),
    (r"^(qual (e )?(a )?)?(sua )?identidade de genero$|^como (voce )?descreveria (a )?sua identidade de genero$", "identidade de genero"),
    (r"^(qual (e )?(o )?)?(seu )?genero$", "genero"),
    (r"^nao pertenco a nenhum dos grupos$", "fora dos grupos de diversidade"),
    (r"^pais( de (origem|residencia|nascimento))?$|^country$", "pais"),
    (r"disponibilidade .*\bhibrido\b.*\bsao paulo\b", "hibrido em sao paulo"),
)
# Cada site chama de um jeito: sem o dado, ou se ele não é uma das opções, vale o seguinte.
PARECIDOS = {"genero": ("sexo",), "identidade de genero": ("genero", "sexo")}
CHAVES = {
    "nome": "nome completo", "primeiro_nome": "primeiro nome", "sobrenome": "sobrenome",
    "email": "e-mail", "telefone": "telefone", "linkedin": "link do LinkedIn",
    "github": "link do GitHub", "portfolio": "site ou portfólio", "cidade": "cidade onde moro",
    "localizacao": "cidade e estado juntos",
    "estado": "estado onde moro", "titulo": "título profissional", "resumo": "resumo profissional",
    "exp_empresa": "empresa de uma experiência", "exp_cargo": "cargo de uma experiência",
    "exp_descricao": "atividades de uma experiência", "exp_inicio": "início de uma experiência",
    "exp_fim": "fim de uma experiência", "form_instituicao": "instituição de ensino",
    "form_curso": "curso da formação", "form_inicio": "início da formação",
    "form_fim": "conclusão da formação", "salario": "pretensão salarial",
    "curso_nome": "nome de um curso livre ou certificação",
    "curso_instituicao": "quem emitiu o curso livre ou certificação",
    "curso_carga": "carga horária do curso livre ou certificação",
    "curso_ano": "ano do curso livre ou certificação",
    "habilidades": "lista das minhas habilidades ou tecnologias",
    "aberta": "pergunta aberta sobre mim, minha experiência ou motivação, que pede um texto",
    "pergunta": "qualquer outra coisa: documento, sim ou não, escolha, dado que não está acima",
    "ignorar": "não é do candidato: busca, filtro, cupom, newsletter",
}
# Nunca se deduz nem se pergunta ao modelo: só entra resposta que eu já dei.
SENSIVEL = re.compile(
    r"\b(cpf|rg|passaporte|nascimento|idade|genero|sexo|raca|cor|etnia|racial|orientacao sexual|"
    r"deficiencia|pcd|cid|laudo|estado civil|filhos|religiao|pronomes?|trans\w*|lgbt\w*|"
    r"mae|pai|gender|race|disability|veteran|birth|condenacao|antecedentes|origem cultural|primeira geracao|"
    r"descreveria a si mesmo\S*|politicamente exposta|pep|agente publico)\b"
)
SALARIO = re.compile(r"pretens|salari|remunera|salary")
SENHA = re.compile(r"senha|password|captcha|codigo de verificacao|cartao|cvv")
ACEITE = re.compile(r"\b(aceito|concordo|autorizo|li e|termos|politica de privacidade|consent\w*|agree)\b")
DIVULGACAO = re.compile(r"\b(receber|newsletter|novidades|ofertas|promoc\w*|compartilh\w*|declaro)\b")
_CV = re.compile(r"curricul|\bcv\b|resume|curriculum")
_FOTO = re.compile(r"\bfotos?\b|avatar|photo|picture|imagem de perfil")
_CERTIFICADO = re.compile(r"certificad|diploma")
_CARTA = re.compile(r"\bcarta\b|cover letter")
# (o que o título da seção diz, prefixo da chave)
_SECOES = (
    (re.compile(r"certifica|cursos"), "curso"),
    (re.compile(r"\bformac|academic|escolar|graduac|educa"), "form"),
    (re.compile(r"experienc|profission|(?<!vaga de )emprego"), "exp"),
)
_TROCAS = {
    ("form_curso", "curso"): "curso_nome", ("form_instituicao", "curso"): "curso_instituicao",
    ("form_fim", "curso"): "curso_ano", ("exp_fim", "curso"): "curso_ano",
    ("exp_inicio", "form"): "form_inicio", ("exp_fim", "form"): "form_fim",
    ("form_inicio", "exp"): "exp_inicio", ("form_fim", "exp"): "exp_fim",
    ("curso_nome", "form"): "form_curso", ("curso_instituicao", "form"): "form_instituicao",
    ("curso_ano", "form"): "form_fim",
    ("exp_descricao", "curso"): "curso_descricao", ("exp_descricao", "form"): "form_descricao",
}


@dataclass(slots=True)
class Campo:
    """Um campo lido da página, com a decisão do que fazer com ele."""

    id: str
    rotulo: str
    tipo: str  # text, textarea, select, combo, radio, checkbox, file, date, month…
    opcoes: list[str] = field(default_factory=list)
    obrigatorio: bool = False
    atual: str = ""
    secao: str = ""
    so_imagem: bool = False  # anexo que só aceita imagem
    exemplo: str = ""  # o texto cinza: "dd/mm/aaaa"
    so_ano: bool = False  # cabem só quatro letras
    cartao: bool = False  # num item já salvo, que o site deixa editar ali mesmo
    caixas: bool = False  # um grupo de caixas de marcar, lido como uma pergunta só
    max: int = 0  # em "varios", quantas escolhas o site aceita
    dado: str = ""  # o que o perfil diz, quando não é uma das opções do campo
    item: int | None = None  # de qual experiência, formação ou curso do perfil; -1: de um que não está lá
    chave: str = "pergunta"
    valor: str = ""
    # pronto | perguntar | conferir | diferente | preenchido | falhou | ignorado
    situacao: str = "perguntar"
    origem: str = ""
    avisos: list[str] = field(default_factory=list)


def plataforma(url: str) -> str:
    """`empresa-a.gupy.io` e `empresa-b.gupy.io` são a mesma interface."""
    partes = (urlsplit(url).hostname or "").lower().split(".")
    n = 3 if len(partes) > 2 and len(partes[-1]) == 2 and partes[-2] in ("com", "org", "net", "gov") else 2
    return ".".join(partes[-n:])


def rotulo_limpo(texto: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"\d+\s*/\s*\d+|[.*?:()]|\b(obrigatorio|required|opcional)\b", " ", normalizar(texto))).strip()[:300]


def parte_da_secao(secao: str) -> str:
    """"exp", "form" ou "curso", pelo título da seção."""
    s = normalizar(secao)
    return next((parte for padrao, parte in _SECOES if padrao.search(s)), "")


def na_secao(chave: str, secao: str) -> str:
    """"Data de início" é do emprego ou da faculdade? Quem diz é o título da seção."""
    return _TROCAS.get((chave, parte_da_secao(secao)), chave)


def do_cadastro(rotulo: str) -> str:
    """O nome do dado em `cadastro` que este rótulo pede, ou vazio."""
    r = rotulo_limpo(rotulo)
    return next((nome for padrao, nome in CADASTRO if re.search(padrao, r)), "")


def chave_por_regra(campo: Campo) -> str | None:
    r = rotulo_limpo(campo.rotulo)
    if SENHA.search(r):
        return "ignorar"
    if campo.tipo == "file":
        if _FOTO.search(r) or (campo.so_imagem and not _CERTIFICADO.search(r)):
            return "foto"
        if _CARTA.search(r):
            return "carta"
        if _CV.search(r) or _CERTIFICADO.search(r):
            return "curriculo" if _CV.search(r) else "certificado"
        # "Selecionar arquivo" não diz qual: quem diz é o título da parte da página.
        titulo = "" if re.search(r"\b(outr[oa]s?|adiciona\w*|complementar\w*|other|additional)\b", r) else rotulo_limpo(campo.secao)
        return "carta" if _CARTA.search(titulo) else "curriculo" if _CV.search(titulo) else "arquivo"
    if campo.tipo == "checkbox" and re.search(r"(trabalho|emprego|cargo) atual|atualmente|trabalho aqui", r):
        return "exp_atual"
    if campo.tipo == "varios" and re.search(r"habilidade|competencia|skill|tecnologia", r):
        return "habilidades"
    # O "nível" de um certificado é o tipo dele; o da formação está no perfil.
    if re.fullmatch(r"(nivel|tipo)( do curso| da formacao)?|escolaridade", r):
        parte = parte_da_secao(campo.secao)
        if parte in ("curso", "form"):
            return f"{parte}_nivel"
    if do_cadastro(r) or SENSIVEL.search(r) or ACEITE.search(r) or campo.tipo == "checkbox":
        return "pergunta"
    if SALARIO.search(r):
        # O que ganho hoje não é o que peço.
        return "pergunta" if re.search(r"\b(atual|atualmente|ultim[oa]|current)\b", r) and "pretens" not in r else "salario"
    return next((c for padrao, c in REGRAS if re.search(padrao, r)), None)


def e_pergunta(c: Campo) -> bool:
    """Obrigatório ou de marcar é pergunta para mim, mesmo que o Claude mande ignorar."""
    return c.tipo == "radio" or c.obrigatorio or c.rotulo.rstrip().endswith("*")
