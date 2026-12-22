"""Experiências e projetos: só os do perfil, com bullet conferido."""
from __future__ import annotations

import re

from app.dominios.candidatura import ats
from app.dominios.candidatura.curriculo.modelo import Curriculo
from app.dominios.candidatura.curriculo.verificacao import verificar
from app.dominios.candidatura.perfil import Fatos, normalizar
from app.dominios.candidatura.pessoa import primeira_pessoa

MAX_BULLETS = 3
MAX_PROJETOS = 3


def _com_periodo(entrada: dict) -> dict:
    """A mesma entrada com a data no formato único: `MM/AAAA – MM/AAAA`.

    O ATS calcula tempo de casa e procura lacunas; "abr/2025" numa entrada e
    "08/2024" na outra faz ele errar a conta ou desistir da entrada.
    """
    saida = dict(entrada)
    if saida.get("periodo"):
        saida["periodo"] = ats.periodo(saida["periodo"])
    return saida


def _bullets_limpos(
    bruto, fatos: Fatos, curriculo: Curriculo, extras: frozenset[str], origem: str
) -> list[str]:
    bullets: list[str] = []
    for b in bruto or []:
        texto = str(b).strip(" -•\t")
        if not texto:
            continue
        inventada = verificar(texto, fatos, extras=extras)
        if inventada:
            curriculo.rejeitados.append(f"{origem}: citou {inventada}")
            continue
        # Depois da verificação, não antes: a conversão mexe só no verbo, e
        # trocar o texto antes de conferir os fatos seria conferir outra coisa.
        bullets.append(primeira_pessoa(texto))
    return bullets[:MAX_BULLETS]


def _bullets_do_perfil(descricao: str | None) -> list[str]:
    """A descrição do perfil virando bullets — quando o modelo não entregou nada.

    Uma frase por bullet, e cada uma passa pela conversão de voz. Antes o
    fallback era a descrição INTEIRA num bullet só: um parágrafo de quatro
    linhas com um marcador na frente, que o recrutador pula e o parser conta
    como uma realização única — na seção que mais pesa.
    """
    frases = [f.strip() for f in re.split(r"(?<=[.!?])\s+", str(descricao or "")) if f.strip()]
    return [primeira_pessoa(f) for f in frases][:MAX_BULLETS]


def _empresa_conhecida(escrita: str, por_empresa: dict[str, dict]) -> str | None:
    """A chave do perfil que esta empresa escrita pelo modelo designa.

    Casamento exato primeiro; depois, o nome do perfil **contido** no que o
    modelo escreveu. O segundo caminho existe porque o modelo junta cargo e
    empresa quando o nome da empresa não parece nome de empresa: com a entrada
    "Desenvolvedor — Projetos de IA e Automação | Autônomo", ele devolveu
    `empresa: "Projetos de IA e Automação na Autônomo"`, e a experiência inteira
    era rejeitada por não bater string com string.

    Rejeitar aqui não protege de invenção — empresa, cargo e período vêm do
    perfil de qualquer jeito, algumas linhas abaixo. O único efeito era perder
    os bullets e cair para o texto cru da descrição.
    """
    n = normalizar(escrita)
    if not n:
        return None
    if n in por_empresa:
        return n
    return next(
        (chave for chave in por_empresa if chave and ats.contem_termo(chave, n)),
        None,
    )


def _experiencias_limpas(
    bruto, fatos: Fatos, curriculo: Curriculo, extras: frozenset[str]
) -> list[dict]:
    """Experiência é fato: empresa, cargo e período vêm do perfil, sempre.

    O modelo só escreve os bullets — e é a única parte que pode ser rejeitada.
    """
    por_empresa = {normalizar(e.get("empresa", "")): e for e in fatos.experiencias}
    gerados: dict[str, list[str]] = {}

    for item in bruto if isinstance(bruto, list) else []:
        if not isinstance(item, dict):
            continue
        chave = _empresa_conhecida(item.get("empresa", ""), por_empresa)
        if chave is None:
            curriculo.rejeitados.append(f"experiência inexistente: {item.get('empresa')}")
            continue
        gerados[chave] = _bullets_limpos(
            item.get("bullets"), fatos, curriculo, extras, por_empresa[chave]["empresa"]
        )

    saida = []
    for e in fatos.experiencias:
        bullets = gerados.get(normalizar(e.get("empresa", "")), [])
        saida.append(
            {
                "empresa": e.get("empresa"),
                "cargo": e.get("cargo"),
                "periodo": ats.periodo(e.get("periodo")),
                # Sem bullets aprovados, o texto do perfil é melhor que nada.
                "bullets": bullets or _bullets_do_perfil(e.get("descricao")),
            }
        )
    return saida


def _projetos_limpos(
    bruto, fatos: Fatos, curriculo: Curriculo, extras: frozenset[str]
) -> list[dict]:
    reais = {normalizar(p.get("nome", "")): p for p in fatos.projetos}
    saida: list[dict] = []

    for item in bruto if isinstance(bruto, list) else []:
        if not isinstance(item, dict):
            continue
        projeto = reais.get(normalizar(item.get("nome", "")))
        if projeto is None:
            # Projeto que não existe no perfil: o pior tipo de invenção.
            curriculo.rejeitados.append(f"projeto inexistente: {item.get('nome')}")
            continue

        bullets = _bullets_limpos(
            item.get("bullets"), fatos, curriculo, extras, projeto["nome"]
        )
        if bullets:
            saida.append(
                {
                    "nome": projeto["nome"],
                    "stack": projeto.get("stack") or [],
                    "link": projeto.get("link"),
                    "bullets": bullets,
                }
            )

    if not saida:
        # Tudo rejeitado: melhor o texto do perfil que página em branco.
        saida = [
            {
                "nome": p.get("nome"),
                "stack": p.get("stack") or [],
                "link": p.get("link"),
                # A prova é a linha com número — entra sempre, e o que sobra de
                # espaço fica para a descrição, uma frase por bullet.
                "bullets": (
                    _bullets_do_perfil(p.get("descricao"))[: MAX_BULLETS - 1]
                    + ([p["prova"]] if p.get("prova") else [])
                ),
            }
            for p in fatos.projetos[:MAX_PROJETOS]
        ]
    return saida[:MAX_PROJETOS]
