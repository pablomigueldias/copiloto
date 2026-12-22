"""Quanto pedir de salário em uma vaga, com as fontes à vista.

O modelo só pesquisa e copia as faixas que leu. O número sugerido é conta, feita
aqui: mediana das fontes, para um site otimista não puxar o resultado. Fonte cujo
endereço não apareceu na busca é descartada — link inventado não vira salário.

Para fora vai só o cargo, o nível, o modelo e as tecnologias. Nem a descrição
colada (texto de terceiro, e esta chamada tem acesso à web), nem dado meu.
"""
from __future__ import annotations

import re
from datetime import UTC, datetime
from statistics import median
from urllib.parse import urlsplit
from uuid import UUID

from app.core.db.session import get_session, na_sessao
from app.core.llm import gateway
from app.dominios.candidatura import perfil, vagas
from app.dominios.candidatura.modelos.vaga import Vaga
from app.dominios.candidatura.perfil import normalizar

AGENTE = "salario.pesquisa"  # fora do prefixo livre: só o Claude pesquisa na web
MIN_FONTES = 2
# Sem férias, 13º, FGTS e benefícios, o PJ precisa cobrir isso sozinho.
FATOR_PJ = 1.4
PLAUSIVEL = (1_000, 60_000)

SCHEMA = {"required": ["fontes"], "properties": {"fontes": {"type": "array"}}}
PROMPT = """\
Pesquise na web quanto se paga hoje ({ano}) no Brasil, por mês, em CLT, para:
- cargo: {cargo}
- nível: {nivel}
- modelo: {modelo}
- tecnologias: {stack}

Faça no máximo 4 buscas, em português. Prefira guias salariais e sites brasileiros
de salário, um resultado por site, o mais próximo do cargo, e de sites diferentes. Se o título exato não tiver dados, use o cargo equivalente mais
próximo, do mesmo nível. Deixe de fora faixa que mistura níveis, valor anual, em
dólar ou de PJ.

Responda só com JSON:
{{"fontes": [{{"site": "", "url": "", "cargo": "", "minimo": 0, "maximo": 0}}],
 "cargo_usado": "o cargo a que os valores se referem"}}
Valores em reais por mês, inteiros. Só o que você leu nos resultados; sem dado,
devolva a lista vazia.
"""


class SemDados(vagas.VagaErro):
    pass


def _url(u: object) -> str:
    """Endereço sem protocolo, `www` e consulta — para comparar com a busca."""
    p = urlsplit(str(u or "").strip())
    if p.scheme not in ("http", "https"):
        return ""
    return p.netloc.lower().removeprefix("www.") + p.path.rstrip("/")


def _valor(v: object) -> int | None:
    if isinstance(v, bool) or not isinstance(v, int | float):
        return None
    return int(v) if PLAUSIVEL[0] <= v <= PLAUSIVEL[1] else None


def fontes_validas(brutas: list, vistos: list[str]) -> list[dict]:
    abertos = {_url(u) for u in vistos} - {""}
    boas: dict[str, dict] = {}
    for f in brutas:
        if not isinstance(f, dict) or _url(f.get("url")) not in abertos:
            continue
        minimo, maximo = _valor(f.get("minimo")), _valor(f.get("maximo"))
        if minimo is None or maximo is None or minimo > maximo:
            continue
        # Um voto por site: três páginas da mesma consultoria não são três fontes.
        boas.setdefault(_url(f["url"]).split("/")[0], {
            "site": str(f.get("site") or urlsplit(f["url"]).netloc)[:80],
            "url": f["url"], "cargo": str(f.get("cargo") or "")[:150],
            "minimo": minimo, "maximo": maximo,
        })
    return list(boas.values())


def _cem(v: float) -> int:
    return int(round(v / 100) * 100)


def calcular(fontes: list[dict], aderencia: int | None) -> dict:
    """Piso, teto e quanto pedir. Quem cobre bem a vaga pede acima do meio."""
    piso = median(f["minimo"] for f in fontes)
    teto = median(f["maximo"] for f in fontes)
    posicao = 0.65 if (aderencia or 0) >= 80 else 0.5
    pedir = piso + (teto - piso) * posicao
    return {
        "piso": _cem(piso), "teto": _cem(teto), "pedir": _cem(pedir),
        "pedir_pj": _cem(pedir * FATOR_PJ),
    }


def citado_na_vaga(descricao: str) -> str | None:
    """A linha em que a própria vaga fala de salário: vale mais que pesquisa."""
    for linha in descricao.splitlines():
        if re.search(r"R\$\s?\d", linha) and re.search(
            r"sal[aá]ri|remunera|faixa|bolsa\b", linha, re.I
        ):
            return linha.strip()[:300]
    return None


def nivel_por_experiencia(experiencias: list[dict], hoje: datetime) -> str:
    """Vaga sem nível: vale o meu tempo de carreira, e não um palpite do modelo.

    Supor pleno para quem tem dois anos faz pedir o dobro do que a vaga paga.
    """
    inicios = [
        int(m[2]) + (int(m[1]) - 1) / 12
        for e in experiencias
        if (m := re.search(r"(\d{2})/(\d{4})", str(e.get("periodo") or "")))
    ]
    anos = hoje.year + (hoje.month - 1) / 12 - min(inicios) if inicios else 0
    return "júnior" if anos < 3 else "pleno" if anos < 6 else "sênior"


async def pesquisar(vaga_id: UUID) -> dict:
    vaga = await na_sessao(vagas.obter, vaga_id)
    analise = vaga.analise_json or {}
    agora = datetime.now(UTC)
    nivel = analise.get("senioridade") or vaga.senioridade
    suposto = not nivel or normalizar(str(nivel)) not in ("junior", "pleno", "senior", "estagio")
    if suposto:
        try:
            experiencias = (await na_sessao(perfil.carregar)).experiencias
        except perfil.PerfilAusente:
            experiencias = []
        nivel = nivel_por_experiencia(experiencias, agora)
    r = await gateway.gerar(
        PROMPT.format(
            ano=agora.year,
            cargo=vaga.titulo,
            nivel=nivel,
            modelo=vaga.modelo or analise.get("modelo") or "não informado",
            stack=", ".join((analise.get("stack") or [])[:8]) or "não informadas",
        ),
        tarefa="compreender",
        agente=AGENTE,
        json_schema=SCHEMA,
        max_tentativas=1,
        alvo_ref=f"vaga:{vaga.id}",
        web=True,
    )
    fontes = fontes_validas(r.json["fontes"], r.links)
    if len(fontes) < MIN_FONTES:
        raise SemDados("Achei poucas fontes confiáveis para este cargo. Tente de novo mais tarde.")
    resultado = {
        **calcular(fontes, vaga.match_score),
        "cargo_usado": str(r.json.get("cargo_usado") or vaga.titulo)[:200],
        "nivel": nivel,
        "nivel_suposto": suposto,
        "fontes": fontes,
        "na_vaga": citado_na_vaga(vaga.descricao),
        "em": agora.isoformat(),
    }
    async with get_session() as s:
        (await s.get(Vaga, vaga_id)).salario_json = resultado
        await s.commit()
    return resultado
