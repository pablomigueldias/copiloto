"""O que as vagas pedem: o mesmo pedido escrito de três jeitos conta uma vez."""
from __future__ import annotations

from app.core.db.session import get_session
from app.dominios.candidatura import demanda
from app.dominios.candidatura.estudos import Estudos
from app.dominios.candidatura.modelos.perfil_mestre import PerfilMestre
from app.dominios.candidatura.modelos.vaga import Vaga
from app.dominios.candidatura.perfil import montar_fatos


def vaga(*itens: tuple[str, bool], stack=(), resumo="") -> Vaga:
    return Vaga(
        titulo="Vaga",
        descricao="x",
        analise_json={"stack": list(stack), "resumo": resumo},
        match_json={
            "obrigatorios": [{"requisito": r, "tenho": t} for r, t in itens],
            "desejaveis": [],
        },
    )


def fatos(habilidades=("Python",), projetos=(), temas=()):
    f = montar_fatos(
        PerfilMestre(
            nome="P", habilidades=[{"nome": h} for h in habilidades], projetos=list(projetos)
        )
    )
    f.estudos = Estudos(temas=list(temas))
    return f


def nomes(pedidos) -> dict[str, int]:
    return {p.nome: p.vezes for p in pedidos}


def test_frases_diferentes_do_mesmo_assunto_contam_uma_vez_por_vaga():
    d = demanda.montar(
        [
            vaga(("Power BI", False), ("Conhecimento em Power BI", False), ("Python 3", True)),
            vaga(("Experiência com dashboards", False), ("Domínio de Python", True)),
        ],
        fatos(),
    )
    assert nomes(d.mercado) == {"Power BI e dashboards": 2, "Python": 2}
    assert nomes(d.faltam) == {"Power BI e dashboards": 2}
    assert d.faltam[0].das_vagas == 100


def test_o_que_aprendi_depois_da_analise_sai_das_faltas():
    vagas = [vaga(("Kubernetes", False))]
    assert nomes(demanda.montar(vagas, fatos()).faltam) == {"Kubernetes": 1}
    assert demanda.montar(vagas, fatos(("Kubernetes",))).faltam == []
    assert demanda.montar(vagas, fatos(temas=("Kubernetes",))).faltam == []


def test_falta_desconhecida_aparece_e_a_que_nao_se_estuda_nao():
    d = demanda.montar(
        [
            vaga(
                ("React Native", False),
                ("Fluxos contábeis", False),
                ("Residir em São Paulo", False),
                ("1 a 3 anos em ciência de dados", False),
                stack=("React.js", "React Native"),
            )
        ],
        fatos(),
    )
    assert nomes(d.faltam) == {"React Native": 1, "Fluxos contábeis": 1}


def test_nao_relacional_nao_e_sql():
    d = demanda.montar([vaga(("Bancos não relacionais", False))], fatos())
    assert nomes(d.mercado) == {"Bancos NoSQL": 1}


def test_projeto_diz_qual_dos_meus_ja_serve():
    churn = {"nome": "Churn", "descricao": "Previsão de churn", "stack": ["scikit-learn"]}
    d = demanda.montar(
        [vaga(("Modelos preditivos", True), resumo="Criar agentes de IA")], fatos(projetos=[churn])
    )
    por_nome = {p.nome: p for p in d.projetos}
    assert por_nome["Modelo preditivo"].detalhes == ["Churn"]
    assert not por_nome["Agente de IA que usa ferramentas"].tenho


async def test_rota(client, logado):
    async with get_session() as s:
        s.add(vaga(("Kubernetes", False)))
        s.add(Vaga(titulo="Sem análise", descricao="x"))
        await s.commit()
    # Sem Perfil Mestre a lista sai assim mesmo, só pela análise das vagas.
    corpo = (await logado.get("/api/vagas/demanda")).json()
    assert corpo["vagas"] == 1
    assert [p["nome"] for p in corpo["faltam"]] == ["Kubernetes"]


async def test_rota_exige_sessao(client):
    assert (await client.get("/api/vagas/demanda")).status_code == 401
