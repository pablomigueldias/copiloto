"""As competências: o modelo escolhe quais, o código decide onde cada uma mora."""
from __future__ import annotations

import re

from app.dominios.candidatura import ats
from app.dominios.candidatura.extrator import Requisitos
from app.dominios.candidatura.perfil import Fatos, normalizar

# Sete e não seis: as seis categorias canônicas de `ats.py` mais o balde
# `Ferramentas`, que existe justamente para não empurrar item para a
# categoria errada. Se a taxonomia cobre tudo, o balde nem aparece.
MAX_GRUPOS_COMPETENCIA = 7
# Oito itens por categoria. Os itens já vêm ordenados com o que a vaga pediu na
# frente, então o corte tira só o que não casa — e uma linha de doze termos
# dilui os quatro que importam: numa vaga de dados, "WordPress, WHM, cPanel" na
# PRIMEIRA linha de competências fala sobre outro profissional.
MAX_ITENS_CATEGORIA = 8


def _pedido_pela_vaga(requisitos: Requisitos) -> set[str]:
    termos = {normalizar(t) for t in requisitos.stack}
    termos |= {normalizar(r) for r in requisitos.obrigatorios + requisitos.desejaveis}
    return {t for t in termos if t and t not in ("",)}


def _casa_com_a_vaga(nome: str, pedido: set[str]) -> bool:
    n = normalizar(nome)
    return any(_mesmo_termo(n, p) for p in pedido)


def _agrupar_por_taxonomia(nomes: list[str], requisitos: Requisitos) -> list[dict]:
    """Os itens escolhidos, distribuídos nas categorias canônicas de `ats.py`.

    **Quem escolhe é o modelo; onde cada um mora é tabela.** O modelo leu a
    vaga e sabe o que importa ali — mas o rótulo que ele inventa mistura
    categorias ("Agentes e Aplicações" com Next.js, Docker e Playwright
    dentro), e a triagem por skills lê o rótulo como declaração sobre o item.

    Dentro do grupo e entre os grupos, o que a vaga pediu vem primeiro:
    palavra-chave no começo da lista pesa mais que a mesma palavra enterrada no
    fim de trinta itens.
    """
    pedido = _pedido_pela_vaga(requisitos)
    grupos: dict[str, list[str]] = {}
    # `separar_pares` antes de categorizar: "React / Next.js" é um item só para
    # o casador de skills do ATS e são duas tecnologias para a triagem. Depois
    # de separadas, cada uma ainda é classificada pelo próprio nome — e as duas
    # podem cair em categorias diferentes, que é o certo.
    for nome in ats.separar_pares(nomes):
        grupos.setdefault(ats.categoria_de(nome), []).append(nome)

    ordem_canonica = {c: i for i, c in enumerate(ats.CATEGORIAS)}
    for itens in grupos.values():
        itens.sort(key=lambda i: not _casa_com_a_vaga(i, pedido))

    # A ordem das categorias é a canônica de `ats.CATEGORIAS`, que é
    # posicionamento — ver o comentário lá. Ordenar por número de itens que
    # casam parecia relevância e era sorteio: na vaga da Contoso uma
    # categoria ganhava a primeira linha por UM item, com todas as outras em
    # zero. A relevância continua mandando dentro da linha, logo acima.
    ordenados = sorted(grupos, key=lambda c: ordem_canonica.get(c, len(ordem_canonica)))
    saida = [
        {"categoria": c, "itens": grupos[c][:MAX_ITENS_CATEGORIA]} for c in ordenados
    ][:MAX_GRUPOS_COMPETENCIA]
    return saida


def _sem_categoria_orfa(grupos: list[dict], pedido: set[str], resto_do_texto: str) -> list[dict]:
    """Tira a categoria de um item só que não interessa à vaga — se o termo já
    aparece em outro lugar do currículo.

    `Ferramentas: Zoho One` é uma linha inteira, com rótulo e tudo, para um
    termo que a vaga não pediu. Um cabeçalho de categoria com um item só chama
    atenção para o que tem menos a ver com a vaga, e ocupa uma das poucas linhas
    da seção mais lida.

    **A condição do "já aparece em outro lugar" é o que torna isto seguro.**
    "Zoho One" está no bullet da Sechat ("Administrei o Zoho One de uma operação
    de 16 funcionários"), então tirá-lo daqui não some com a palavra-chave do
    documento — só com a linha fraca. Se o termo não estivesse em mais lugar
    nenhum, perder a palavra-chave seria pior que a linha feia, e a categoria
    fica.
    """
    saida = []
    for g in grupos:
        itens = g.get("itens") or []
        orfa = (
            len(itens) == 1
            and not _casa_com_a_vaga(itens[0], pedido)
            and _mencionado(itens[0], resto_do_texto)
        )
        if not orfa:
            saida.append(g)
    return saida


def _mencionado(termo: str, texto: str) -> bool:
    """O termo aparece neste texto, por palavra inteira?"""
    n = normalizar(termo)
    return bool(n) and bool(re.search(rf"(?<![\w+#]){re.escape(n)}(?![\w+#])", normalizar(texto)))


def _agrupar_por_padrao(fatos: Fatos, requisitos: Requisitos) -> list[dict]:
    """Fallback sem modelo: todas as habilidades do perfil, na mesma taxonomia."""
    nomes = [h.get("nome", "") for h in fatos.habilidades if h.get("nome")]
    return _agrupar_por_taxonomia(nomes, requisitos) or [
        {"categoria": "Competências", "itens": nomes[:14]}
    ]


def _mesmo_termo(a: str, b: str) -> bool:
    """Um destes dois termos normalizados é o outro escrito por extenso?

    A comparação é **por palavra inteira**, não por substring, e a diferença é
    a que separa um filtro útil de um que apaga palavra-chave:

        "scikit-learn" ⊂ "machine learning (scikit-learn)"  → mesmo termo ✓
        "sql"          ⊂ "sqlalchemy 2.0 async"             → termos DIFERENTES

    Na primeira versão isto era `a in b`, e "SQL" — requisito obrigatório da
    vaga — sumia do currículo por ser prefixo de "SQLAlchemy".
    """
    curto, longo = sorted((a, b), key=len)
    if curto == longo:
        return True
    return bool(re.search(rf"(?<![\w+#.]){re.escape(curto)}(?![\w+#.])", longo))


def _itens_aprovados(bruto, fatos: Fatos) -> list[str]:
    """As habilidades que o modelo escolheu, sem repetição e sem nome de projeto.

    Três filtros que o `conheco()` sozinho não faz, porque a lista branca da
    anti-alucinação é deliberadamente generosa — ela responde *"isto é verdade?"*,
    e aqui a pergunta é outra: *"isto é uma competência?"*.

    1. **Nome de projeto não é habilidade.** "Churn Prediction" na linha de
       Ciência de Dados faz o recrutador procurar uma tecnologia que não existe.
       O projeto tem seção própria, com bullets.
    2. **Sem repetir.** O mesmo termo em dois grupos não dobra a chance no ATS:
       parece revisão malfeita. Como a categoria passou a ser decidida por
       código, a lista sai plana daqui e a repetição morre na origem.
    3. **Sem o mesmo termo escrito de dois jeitos.** "Machine Learning
       (scikit-learn)" e "scikit-learn" lado a lado é o mesmo termo duas vezes —
       fica o mais informativo, que é o mais longo.
    """
    projetos = {normalizar(p.get("nome", "")) for p in fatos.projetos}
    escolhidos: dict[str, str] = {}      # normalizado → como foi escrito

    for g in bruto:
        if not isinstance(g, dict):
            continue
        for item in g.get("itens") or []:
            nome = str(item.get("nome") if isinstance(item, dict) else item or "").strip()
            n = normalizar(nome)
            # Competência é a mais fácil de inventar e a mais lida pelo ATS.
            if not nome or not n or not fatos.conheco(nome) or n in projetos:
                continue
            colisao = next((visto for visto in escolhidos if _mesmo_termo(visto, n)), None)
            if colisao:
                if len(n) > len(colisao):
                    # Troca preservando a posição: a ordem é a relevância que o
                    # modelo leu na vaga, e reordenar aqui a jogaria fora.
                    escolhidos = {
                        (n if k == colisao else k): (nome if k == colisao else v)
                        for k, v in escolhidos.items()
                    }
                continue
            escolhidos[n] = nome

    return list(escolhidos.values())


def _estudados_que_a_vaga_pede(fatos: Fatos, requisitos: Requisitos, ja: list[str]) -> list[str]:
    """Temas do Second Brain que a vaga cita pelo nome — conhecimento, não experiência.

    Só entram aqui, na lista de competências, e só se a vaga pede: o bullet
    continua restrito ao Perfil Mestre, que é onde mora o que eu de fato fiz.
    """
    pedido = normalizar(" ; ".join(
        (*requisitos.stack, *requisitos.obrigatorios, *requisitos.desejaveis)
    ))
    tenho = [normalizar(n) for n in ja]
    return [
        tema for tema in fatos.estudos.temas
        if ats.contem_termo(normalizar(tema), pedido)
        and not any(_mesmo_termo(normalizar(tema), t) for t in tenho)
    ][:4]


def _competencias_limpas(bruto, fatos: Fatos, requisitos: Requisitos) -> list[dict]:
    """A seção de competências: itens do modelo, categorias do código."""
    if not isinstance(bruto, list) or not bruto:
        return _agrupar_por_padrao(fatos, requisitos)

    nomes = _itens_aprovados(bruto, fatos)
    nomes += _estudados_que_a_vaga_pede(fatos, requisitos, nomes)
    return _agrupar_por_taxonomia(nomes, requisitos) or _agrupar_por_padrao(fatos, requisitos)
