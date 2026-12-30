"""Como vai o blog, e o que eu faço agora.

1. **O que eu faço agora?** — `proximos_passos()`: uma lista curta, em ordem,
   cada item com o post e o botão que resolve. Primeiro o que já está quase no
   ar (PR verde), por último o que ainda é ideia.
2. **Como vai o blog?** — cadência, meta de posts, cobertura por pilar, calendário
   das próximas terças, o que está parado.

Tudo sai do banco da redação. Nada aqui chama o GitHub ou o Claude: a
tela abre em milissegundos, e o que depende de rede (checks do PR) continua no
editor de cada post.

As regras de publicação moram aqui como constantes: um post por semana, na
terça; divulgação ativa só com 5 posts no ar; LinkedIn na quarta seguinte.
"""
from __future__ import annotations

from collections.abc import Iterator
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import select

from app.core.db.session import get_session
from app.dominios.blog import camadas as camadas_mod
from app.dominios.blog import geracao, servico, taxonomia, vault
from app.dominios.blog.modelos import ESTADOS, BlogPost

DIA_DE_PUBLICAR = 1  # terça (segunda = 0)
M4_MINIMO = 5
M4_COMPLETO = 10
PARADO_DIAS = 7
SEMANAS_NO_CALENDARIO = 8


@dataclass(slots=True)
class Passo:
    tipo: str  # publicar | pr | linkedin | escrever | gerar | origem | pauta | calendario
    titulo: str
    detalhe: str
    post_id: str | None = None
    acao: str | None = None  # o rótulo do botão


def proxima_terca(hoje: date) -> date:
    return hoje + timedelta(days=(DIA_DE_PUBLICAR - hoje.weekday()) % 7)


def _semana(d: date) -> date:
    """A terça que "é dona" do dia: o post de sexta vale pela terça seguinte."""
    return proxima_terca(d)


def _diag(p: BlogPost) -> tuple[list[str], list[str]]:
    cs = camadas_mod.analisar(
        corpo=p.corpo or "",
        descricao=p.descricao,
        tags=list(p.tags or []),
        origem=list(p.origem or []),
        pilar=p.pilar,
    )
    return camadas_mod.o_que_falta(cs), camadas_mod.faltas(p.corpo or "")


def _por_data(p: BlogPost) -> tuple[int, date]:
    """Com data primeiro (a mais próxima), sem data depois."""
    return (0, p.data_publicacao) if p.data_publicacao else (1, date.max)


def _pr_aberto(posts: list[BlogPost]) -> Iterator[Passo]:
    """Quase no ar: PR esperando o merge, de post novo ou de atualização."""
    for p in posts:
        if p.estado == "publicado" and p.branch:
            yield Passo(
                "publicar",
                f"Publicar a atualização de “{p.titulo}”",
                f"PR #{p.pr_numero} aberto com a correção. Com os checks verdes, "
                "o merge é um clique.",
                str(p.id),
                "abrir e publicar",
            )
        if p.estado == "pronto" and p.pr_numero:
            yield Passo(
                "publicar",
                f"Publicar “{p.titulo}”",
                f"PR #{p.pr_numero} aberto. Com os checks verdes, o merge é um clique.",
                str(p.id),
                "abrir e publicar",
            )


def _sem_pr(posts: list[BlogPost]) -> Iterator[Passo]:
    """Pronto sem PR; depois, post no ar editado aqui e ainda não republicado."""
    for p in posts:
        if p.estado == "pronto" and not p.pr_numero:
            yield Passo(
                "pr",
                f"Abrir o PR de “{p.titulo}”",
                "As cinco camadas fecharam. Falta o PR — o CI leva uns 2 minutos.",
                str(p.id),
                "abrir o PR",
            )
    for p in posts:
        if not p.branch and servico.alteracoes_nao_publicadas(p):
            yield Passo(
                "pr",
                f"Atualização de “{p.titulo}” guardada, mas não publicada",
                "O site ainda mostra a versão anterior. Publicar a atualização abre um "
                "PR com a data de correção.",
                str(p.id),
                "abrir o post",
            )


def _linkedin(publicados: list[BlogPost], hoje: date) -> Iterator[Passo]:
    """Marcado para hoje ou antes e não postado; depois, post sem divulgação."""
    for p in publicados:
        if (
            p.linkedin_texto
            and not p.linkedin_postado_em
            and p.linkedin_em
            and p.linkedin_em <= hoje
        ):
            yield Passo(
                "linkedin",
                f"Postar no LinkedIn: “{p.titulo}”",
                f"Marcado para {p.linkedin_em.strftime('%d/%m')}. O texto está pronto — "
                "copie, cole e marque como postado.",
                str(p.id),
                "copiar o texto",
            )
    if len(publicados) < M4_MINIMO:
        return
    for p in publicados:
        if not p.linkedin_texto:
            yield Passo(
                "linkedin",
                f"Gerar o LinkedIn de “{p.titulo}”",
                "Post no ar sem divulgação. O texto sai do próprio post, na régua de voz.",
                str(p.id),
                "gerar",
            )


def _terminar(p: BlogPost) -> Passo:
    """Rascunho, com o que falta dito por extenso."""
    falta, marcadores = _diag(p)
    if marcadores:
        detalhe = f"{len(marcadores)} {{{{FALTA}}}} para preencher. O primeiro: {marcadores[0]}"
    elif falta:
        detalhe = f"{len(falta)} sinal(is) vermelho(s). " + "; ".join(falta[:2])
    else:
        detalhe = "As camadas fecharam. Confira o frontmatter e marque pronto."
    quando = f" · sai {p.data_publicacao.strftime('%d/%m')}" if p.data_publicacao else ""
    return Passo("escrever", f"Terminar “{p.titulo}”{quando}", detalhe, str(p.id), "continuar")


def _comecar(p: BlogPost, *, gerar_ok: bool) -> Passo:
    if not p.origem:
        return Passo(
            "origem",
            f"Ligar “{p.titulo}” a uma fonte",
            "Sem origem não há matéria-prima nem prova. Aponte a nota do vault "
            "ou o doc do Copiloto.",
            str(p.id),
            "abrir",
        )
    if gerar_ok:
        return Passo(
            "gerar",
            f"Gerar o rascunho de “{p.titulo}”",
            "A matéria-prima está ligada. O Claude escreve, a régua mede, e o que "
            "faltar vira {{FALTA}}.",
            str(p.id),
            "gerar rascunho",
        )
    return Passo(
        "escrever",
        f"Começar “{p.titulo}”",
        "A pauta tem fonte. Falta a primeira linha.",
        str(p.id),
        "abrir",
    )


def _fila_vazia(candidatas: int) -> Passo:
    if not candidatas:
        return Passo(
            "pauta",
            "A fila está vazia",
            "Marque uma nota do vault com `blog: ideia` nas propriedades, ou anote "
            "uma pauta aqui.",
        )
    notas = "1 nota marcada" if candidatas == 1 else f"{candidatas} notas marcadas"
    return Passo(
        "pauta",
        f"Importar uma pauta do vault ({notas})",
        "As notas com `blog: ideia` estão na aba do vault, logo abaixo.",
    )


def proximos_passos(
    posts: list[BlogPost], *, hoje: date, gerar_ok: bool, candidatas: int
) -> list[Passo]:
    """Do que está quase no ar até o que ainda é ideia. A ordem é a da tela."""
    rascunhos = sorted((p for p in posts if p.estado == "rascunho"), key=_por_data)
    pautas = sorted((p for p in posts if p.estado == "pauta"), key=_por_data)

    passos = [
        *_pr_aberto(posts),
        *_sem_pr(posts),
        *_linkedin([p for p in posts if p.estado == "publicado"], hoje),
        *(_terminar(p) for p in rascunhos[:2]),
    ]
    if pautas and len(rascunhos) < 2:
        passos.append(_comecar(pautas[0], gerar_ok=gerar_ok))
    if not pautas and not rascunhos:
        passos.append(_fila_vazia(candidatas))

    terca = proxima_terca(hoje)
    if not any(
        p.estado != "arquivado" and p.data_publicacao and _semana(p.data_publicacao) == terca
        for p in posts
    ):
        passos.append(
            Passo(
                "calendario",
                f"Nada marcado para terça, {terca.strftime('%d/%m')}",
                "Dê uma data de publicação à pauta que vem a seguir. Semana perdida não acumula.",
            )
        )
    return passos


def _dias(de: datetime | None, hoje: date) -> int | None:
    return None if de is None else (hoje - de.astimezone(UTC).date()).days


async def resumo(*, hoje: date | None = None) -> dict:
    hoje = hoje or date.today()
    async with get_session() as session:
        posts = list((await session.scalars(select(BlogPost))).all())

    gerar = await geracao.situacao()
    try:
        n_candidatas = sum(1 for c in await vault.candidatas() if not c.post_id)
    except OSError:
        n_candidatas = 0

    publicados = sorted(
        (p for p in posts if p.estado == "publicado" and p.publicado_em),
        key=lambda p: p.publicado_em,
        reverse=True,
    )
    ultimo = publicados[0] if publicados else None
    limite_30 = datetime.now(UTC) - timedelta(days=30)

    pilares = []
    for pilar in taxonomia.PILARES:
        do_pilar = [p for p in publicados if p.pilar == pilar]
        pilares.append(
            {
                "pilar": pilar,
                "publicados": len(do_pilar),
                "na_fila": sum(
                    1
                    for p in posts
                    if p.pilar == pilar and p.estado in ("pauta", "rascunho", "pronto")
                ),
                "dias_sem_post": _dias(do_pilar[0].publicado_em, hoje) if do_pilar else None,
            }
        )

    primeira = proxima_terca(hoje)
    calendario = []
    for i in range(SEMANAS_NO_CALENDARIO):
        terca = primeira + timedelta(weeks=i)
        da_semana = [
            p
            for p in posts
            if p.estado != "arquivado" and p.data_publicacao and _semana(p.data_publicacao) == terca
        ]
        calendario.append(
            {
                "terca": terca,
                "posts": [
                    {
                        "id": str(p.id),
                        "titulo": p.titulo,
                        "estado": p.estado,
                        "data": p.data_publicacao,
                    }
                    for p in da_semana
                ],
            }
        )

    parados = [
        {
            "id": str(p.id),
            "titulo": p.titulo,
            "dias": _dias(p.updated_at, hoje),
        }
        for p in posts
        if p.estado == "rascunho" and (_dias(p.updated_at, hoje) or 0) >= PARADO_DIAS
    ]

    return {
        "hoje": hoje,
        "funil": {e: sum(1 for p in posts if p.estado == e) for e in ESTADOS},
        "m4": {"publicados": len(publicados), "minimo": M4_MINIMO, "completo": M4_COMPLETO},
        "cadencia": {
            "ultimos_30_dias": sum(1 for p in publicados if p.publicado_em >= limite_30),
            "dias_desde_ultimo": _dias(ultimo.publicado_em, hoje) if ultimo else None,
            "ultimo": ultimo.titulo if ultimo else None,
        },
        "pilares": pilares,
        "calendario": calendario,
        "parados": parados,
        "divulgacao_ativa": len(publicados) >= M4_MINIMO,
        "gerar": gerar,
        "candidatas_vault": n_candidatas,
        "proximos": [
            asdict(p)
            for p in proximos_passos(
                posts, hoje=hoje, gerar_ok=gerar["disponivel"], candidatas=n_candidatas
            )
        ],
    }
