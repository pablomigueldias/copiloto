"""O currículo em texto, para ler e editar, e o caminho de volta."""
from __future__ import annotations

import re

from app.dominios.candidatura import ats
from app.dominios.candidatura.curriculo.modelo import Curriculo
from app.dominios.candidatura.perfil import Fatos, normalizar


def como_texto(c: Curriculo, fatos: Fatos) -> str:
    """O currículo em texto puro — o que o ATS realmente lê.

    A ordem das seções é a que os parsers esperam em 2026: contato, resumo,
    competências, experiência, projetos, formação, certificações.
    """
    p = fatos.perfil
    contato = p.contato or {}
    linhas = [
        p.nome,
        c.titulo,
        # Sem "https://", como o PDF já faz: o texto da fila é o que eu reviso, e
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
    return "\n".join(linhas)


_SECAO_TEXTO = re.compile(
    r"^(RESUMO|COMPET[ÊE]NCIAS|EXPERI[ÊE]NCIA PROFISSIONAL|PROJETOS|FORMA[ÇC][ÃA]O|"
    r"CERTIFICA[ÇC][ÕO]ES)\s*$"
)
_BULLET_TEXTO = re.compile(r"^\s{2}-\s+(.+)$")
# O `·` continua aqui de propósito: currículo gravado antes da troca de
# separador tem que voltar a ser lido. Ler o formato antigo é de graça;
# perder o texto que eu editei, não.
_CAMPOS_TEXTO = re.compile(r"\s*[|·—]\s*")
_ITENS_TEXTO = re.compile(r"\s*[,·]\s*")


def de_texto(texto: str, base: Curriculo) -> Curriculo:
    """O texto que eu aprovei na fila → `Curriculo`, sobre a base gerada.

    **Por que existe.** Eu editava o currículo no textarea da fila, aprovava, e
    o PDF continuava saindo do `curriculo_json` original — o texto do modelo, não
    o meu. A correção era gravada e o documento que eu ia mandar não mudava.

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
    secao: str | None = None
    resumo: list[str] = []
    competencias: list[dict] = []
    # `None` para "esta entrada não é do perfil": bullets órfãos são ignorados
    # em vez de irem parar na experiência errada.
    bullets_exp: dict[str, list[str]] = {}
    bullets_proj: dict[str, list[str]] = {}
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
            resumo.append(nu)
        elif secao == "competencias" and ":" in nu:
            categoria, _, itens = nu.partition(":")
            valores = [i.strip() for i in _ITENS_TEXTO.split(itens) if i.strip()]
            if categoria.strip() and valores:
                competencias.append({"categoria": categoria.strip(), "itens": valores})
        elif secao == "experiencia profissional":
            # "Cargo | Empresa (período)" — a empresa é a chave.
            campos = _CAMPOS_TEXTO.split(nu)
            empresa = campos[-1].split("(")[0].strip() if len(campos) > 1 else nu
            atual = bullets_exp.setdefault(normalizar(empresa), [])
        elif secao == "projetos":
            nome = _CAMPOS_TEXTO.split(nu)[0].strip()
            atual = bullets_proj.setdefault(normalizar(nome), [])

    if resumo:
        novo.resumo = " ".join(resumo)
    if competencias:
        novo.competencias = competencias
    for e in novo.experiencias:
        achados = bullets_exp.get(normalizar(e.get("empresa", "")))
        if achados:
            e["bullets"] = achados

    reconhecidos = [p for p in novo.projetos if normalizar(p.get("nome", "")) in bullets_proj]
    if reconhecidos:
        # Apagar um projeto do texto é uma decisão minha sobre esta vaga — o
        # gerador escolhe três, e às vezes o terceiro não ajuda naquela
        # candidatura. Só vale quando pelo menos um foi reconhecido: se a seção
        # inteira ficou ilegível, o certo é manter tudo, não zerar.
        novo.projetos = reconhecidos
        for p in novo.projetos:
            achados = bullets_proj.get(normalizar(p.get("nome", "")))
            if achados:
                p["bullets"] = achados
    return novo
