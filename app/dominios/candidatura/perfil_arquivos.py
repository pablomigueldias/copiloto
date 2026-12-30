"""O perfil editável: uma pasta com um arquivo curto por assunto.

Quem usa o perfil recebe um dicionário só (`ler`), com os nomes das colunas de
`PerfilMestre`. A forma dos arquivos é para gente: cursos por área, habilidades por
tipo, e nada que dê para deduzir (o ano sai da data de emissão).
"""
from __future__ import annotations

import os
from pathlib import Path

import yaml

from app.core.config import DATA_DIR

PASTA = DATA_DIR / "perfil"
CERTIFICADOS = "data/certificados/"
# O que cada arquivo guarda, e o recado no topo dele.
ARQUIVOS: dict[str, tuple[tuple[str, ...], str]] = {
    "1-sobre-mim.yaml": (
        ("nome", "titulo", "resumo", "tom_escrita", "contato", "o_que_procuro", "blocos_curriculo"),
        "Quem eu sou, como me achar e como eu escrevo.",
    ),
    "2-experiencia-e-formacao.yaml": (
        ("experiencias", "formacao"),
        "Período sempre com mês: 04/2025 – 04/2026, ou 10/2025 – atual.",
    ),
    "3-projetos.yaml": (
        ("projetos",),
        "`prova` é o resultado em número. Sem ele o projeto perde força no currículo.",
    ),
    "4-habilidades.yaml": (("habilidades",), "Habilidade: onde eu usei."),
    "5-cursos.yaml": (
        ("certificacoes",),
        "PDF novo em data/certificados entra aqui sozinho.\n"
        "`cadastro: false` = o curso é meu, mas não vale uma linha no cadastro das vagas.",
    ),
    "6-dados-pessoais.yaml": (
        ("cadastro",),
        "Só para preencher formulário. Não vai para o currículo nem para o Claude.",
    ),
}
CURSOS = "5-cursos.yaml"
OUTROS = "Outros"


class PerfilInvalido(ValueError):
    """O arquivo tem um erro que eu preciso corrigir à mão."""


class _Escritor(yaml.SafeDumper):
    pass


_Escritor.add_representer(str, lambda d, t: d.represent_scalar(
    "tag:yaml.org,2002:str", t, style=">" if len(t) > 90 and "\n" not in t else None))

# Lista de palavras ("stack") numa linha só.
_Escritor.add_representer(list, lambda d, itens: d.represent_sequence(
    "tag:yaml.org,2002:seq", itens, flow_style=bool(itens) and all(isinstance(x, str) for x in itens)))


def _curso(item: dict) -> dict:
    """Do arquivo para o perfil."""
    c = {k: v for k, v in item.items() if k != "arquivo"}
    if item.get("emissao") and not c.get("ano"):
        c["ano"] = int(str(item["emissao"])[-4:])
    if item.get("arquivo"):
        c["prova"] = CERTIFICADOS + item["arquivo"]
    return c


def _curso_para_arquivo(c: dict) -> dict:
    emissao = str(c.get("emissao") or "")
    item = {k: c[k] for k in ("nome", "instituicao", "tema", "carga", "emissao", "numero") if c.get(k)}
    item |= {k: v for k, v in c.items() if k not in item and k not in ("prova", "ano") and v not in ("", None)}
    if c.get("ano") and emissao[-4:] != str(c["ano"]):
        item["ano"] = c["ano"]
    if c.get("prova"):
        item["arquivo"] = c["prova"].removeprefix(CERTIFICADOS)
    return item


def _abrir(caminho: Path) -> dict:
    try:
        dados = yaml.safe_load(caminho.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as e:
        linha = getattr(getattr(e, "problem_mark", None), "line", None)
        raise PerfilInvalido(f"{caminho.name}: erro de escrita" + (f" perto da linha {linha + 1}" if linha is not None else "")) from e
    aceitas = ARQUIVOS[caminho.name][0]
    if not isinstance(dados, dict) or (errada := next((k for k in dados if k not in aceitas), None)):
        raise PerfilInvalido(f"{caminho.name}: só aceita {', '.join(aceitas)}" + (f", e não '{errada}'" if isinstance(dados, dict) else ""))
    return dados


def ler(pasta: Path | None = None) -> dict:
    """O perfil inteiro. Arquivo que falta é erro: importar sem ele apagaria aquela parte."""
    pasta = pasta or PASTA
    dados: dict = {}
    for nome in ARQUIVOS:
        if not (pasta / nome).is_file():
            raise PerfilInvalido(f"Não achei {pasta / nome}.")
        dados |= _abrir(pasta / nome)
    try:
        dados["habilidades"] = [
            {"nome": str(h), "onde_usou": onde}
            for grupo in (dados.get("habilidades") or {}).values() for h, onde in (grupo or {}).items()
        ]
        dados["certificacoes"] = [_curso(c) for grupo in (dados.get("certificacoes") or {}).values() for c in grupo or []]
    except (AttributeError, TypeError, ValueError) as e:
        raise PerfilInvalido("Habilidades ou cursos fora do formato: tudo fica dentro de um grupo.") from e
    # CEP e RG sem aspas viram número.
    dados["cadastro"] = {k: str(v) for k, v in (dados.get("cadastro") or {}).items()}
    return dados


def _texto(nome: str, dados: dict) -> str:
    topo = "".join(f"# {linha}\n" for linha in ARQUIVOS[nome][1].split("\n"))
    corpo = yaml.dump(dados, Dumper=_Escritor, allow_unicode=True, sort_keys=False, width=100)
    # Uma linha em branco entre um assunto e outro, e entre um item e outro.
    linhas = corpo.splitlines()
    saida = []
    for i, linha in enumerate(linhas):
        solta = linha.lstrip()
        recuo = len(linha) - len(solta)
        novo = (recuo == 0 and i > 0 and not solta.startswith("- ")) or (
            nome in (CURSOS, "4-habilidades.yaml") and recuo == 2 and linha.endswith(":")
        ) or (solta.startswith("- ") and solta.split(":")[0] in ("- nome", "- empresa", "- instituicao") and not linhas[i - 1].endswith(":"))
        saida += ["", linha] if novo else [linha]
    return topo + "\n" + "\n".join(saida) + "\n"


def _gravar(caminho: Path, texto: str) -> None:
    """Troca de uma vez: queda no meio não deixa arquivo pela metade."""
    novo = caminho.with_suffix(".tmp")
    novo.touch(mode=0o600)
    novo.write_text(texto, encoding="utf-8")
    os.replace(novo, caminho)


def gravar_cursos(certificacoes: list[dict], pasta: Path | None = None) -> None:
    """Reescreve só o arquivo de cursos; o curso novo vai para a área dos do mesmo tema."""
    caminho = (pasta or PASTA) / CURSOS
    grupos = _abrir(caminho).get("certificacoes") or {}
    por_nome = {c["nome"]: area for area, cursos in grupos.items() for c in cursos or []}
    por_tema = {c["tema"]: area for area, cursos in grupos.items() for c in cursos or [] if c.get("tema")}
    novos: dict[str, list] = {area: [] for area in grupos}
    for c in certificacoes:
        area = por_nome.get(c["nome"]) or por_tema.get(c.get("tema")) or OUTROS
        novos.setdefault(area, []).append(_curso_para_arquivo(c))
    _gravar(caminho, _texto(CURSOS, {"certificacoes": novos}))
