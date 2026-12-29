"""O currículo em texto, para ler e editar, e o caminho de volta."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.dominios.candidatura import ats
from app.dominios.candidatura.curriculo.modelo import Curriculo
from app.dominios.candidatura.perfil import Fatos, idiomas, normalizar


def como_texto(c: Curriculo, fatos: Fatos) -> str:
    """O currículo em texto puro — o que o ATS realmente lê.

    A ordem das seções é a que os parsers esperam em 2026: contato, resumo,
    competências, experiência, projetos, formação, certificações, idiomas.
    """
    p = fatos.perfil
    contato = p.contato or {}
    linhas = [
        p.nome,
        c.titulo,
        # Sem "https://", como o PDF já faz: o texto do editor é o que eu reviso, e
        # ele tem que ser o mesmo documento que sai impresso. Ver `pdf._montar`.
        ats.SEP_CAMPO.join(
            f"{rotulo}: {re.sub(r'^https?://', '', v).rstrip('/')}"
            for rotulo, v in ats.contato_ordenado(contato)
        ),
        "",
        "RESUMO",
        c.resumo,
        "",
        "COMPETÊNCIAS",
    ]
    linhas += [
        f"{g['categoria']}: {ats.SEP_LISTA.join(g['itens'])}" for g in c.competencias
    ]

    linhas += ["", "EXPERIÊNCIA PROFISSIONAL"]
    for e in c.experiencias:
        linhas.append(
            f"{e.get('cargo')}{ats.SEP_CAMPO}{e.get('empresa')} ({e.get('periodo')})"
        )
        linhas += [f"  - {b}" for b in e.get("bullets", [])]

    linhas += ["", "PROJETOS"]
    for projeto in c.projetos:
        linhas.append(
            f"{projeto['nome']}{ats.SEP_CAMPO}"
            f"{ats.SEP_LISTA.join(projeto.get('stack') or [])}"
        )
        linhas += [f"  - {b}" for b in projeto["bullets"]]

    linhas += ["", "FORMAÇÃO"]
    linhas += [
        f"{f.get('instituicao')}{ats.SEP_CAMPO}{f.get('curso')} ({f.get('periodo')})"
        for f in c.formacao
    ]
    if c.certificacoes:
        linhas += ["", "CERTIFICAÇÕES"]
        linhas += [
            f"{cert.get('nome')}"
            + (f"{ats.SEP_CAMPO}{cert.get('instituicao')}" if cert.get("instituicao") else "")
            + (f" ({cert.get('ano')})" if cert.get("ano") else "")
            for cert in c.certificacoes
        ]
    if linha := idiomas(fatos):
        linhas += ["", "IDIOMAS", linha]
    return "\n".join(linhas)


_SECAO_TEXTO = re.compile(
    r"^(RESUMO|COMPET[ÊE]NCIAS|EXPERI[ÊE]NCIA PROFISSIONAL|PROJETOS|FORMA[ÇC][ÃA]O|"
    r"CERTIFICA[ÇC][ÕO]ES|IDIOMAS)\s*$"
)
_BULLET_TEXTO = re.compile(r"^\s{2}-\s+(.+)$")
# O `·` fica aqui de propósito: é o separador dos currículos gravados antes, e
# eles têm que voltar a ser lidos.
_CAMPOS_TEXTO = re.compile(r"\s*[|·—]\s*")
_ITENS_TEXTO = re.compile(r"\s*[,·]\s*")


@dataclass(slots=True)
class _Lido:
    """O que deu para reconhecer no texto editado. Os bullets vão por empresa ou projeto."""

    resumo: list[str] = field(default_factory=list)
    competencias: list[dict] = field(default_factory=list)
    bullets_exp: dict[str, list[str]] = field(default_factory=dict)
    bullets_proj: dict[str, list[str]] = field(default_factory=dict)


def _ler(texto: str) -> _Lido:
    secao: str | None = None
    lido = _Lido()
    # `None` para "esta entrada não é do perfil": bullets órfãos são ignorados
    # em vez de irem parar na experiência errada.
    atual: list[str] | None = None

    for linha in (texto or "").splitlines():
        nu = linha.strip()
        if _SECAO_TEXTO.match(nu):
            secao = normalizar(nu)
            atual = None
            continue
        if not nu:
            continue

        m = _BULLET_TEXTO.match(linha)
        if m:
            if atual is not None:
                atual.append(m.group(1).strip())
            continue

        if secao == "resumo":
            lido.resumo.append(nu)
        elif secao == "competencias" and ":" in nu:
            categoria, _, itens = nu.partition(":")
            valores = [i.strip() for i in _ITENS_TEXTO.split(itens) if i.strip()]
            if categoria.strip() and valores:
                lido.competencias.append({"categoria": categoria.strip(), "itens": valores})
        elif secao == "experiencia profissional":
            # "Cargo | Empresa (período)" — a empresa é a chave.
            campos = _CAMPOS_TEXTO.split(nu)
            empresa = campos[-1].split("(")[0].strip() if len(campos) > 1 else nu
            atual = lido.bullets_exp.setdefault(normalizar(empresa), [])
        elif secao == "projetos":
            nome = _CAMPOS_TEXTO.split(nu)[0].strip()
            atual = lido.bullets_proj.setdefault(normalizar(nome), [])
    return lido


def de_texto(texto: str, base: Curriculo) -> Curriculo:
    """O texto que eu editei → `Curriculo`, sobre a base gerada.

    **Por que "sobre a base" e não do zero.** O texto não carrega tudo: `stack`
    e `link` de projeto, e o `cargo`/`periodo` de cada experiência, existem no
    JSON e não aparecem em formato reconstruível. Então só se sobrescreve o que
    o texto realmente diz — resumo, competências e bullets, que é justamente o
    que eu edito — e o resto continua vindo do gerador.

    Formato desconhecido não é erro: se eu reescrever a seção inteira à mão, a
    parte que não deu para ler fica como estava. Perder a formatação é
    reversível; jogar fora o meu texto, não.
    """
    novo = Curriculo(**base.como_json())
    lido = _ler(texto)
    if lido.resumo:
        novo.resumo = " ".join(lido.resumo)
    if lido.competencias:
        novo.competencias = lido.competencias
    for e in novo.experiencias:
        achados = lido.bullets_exp.get(normalizar(e.get("empresa", "")))
        if achados:
            e["bullets"] = achados

    reconhecidos = [p for p in novo.projetos if normalizar(p.get("nome", "")) in lido.bullets_proj]
    if reconhecidos:
        # Apagar um projeto do texto é uma decisão minha sobre esta vaga — o
        # gerador escolhe três, e às vezes o terceiro não ajuda naquela
        # candidatura. Só vale quando pelo menos um foi reconhecido: se a seção
        # inteira ficou ilegível, o certo é manter tudo, não zerar.
        novo.projetos = reconhecidos
        for p in novo.projetos:
            achados = lido.bullets_proj.get(normalizar(p.get("nome", "")))
            if achados:
                p["bullets"] = achados
    return novo
