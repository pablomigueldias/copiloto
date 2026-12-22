"""Nota do meu perfil do LinkedIn, e a reescrita do que perde ponto.

A rubrica (12 itens, 100 pontos) é adaptada de `rubric.json`, do
linkedin-agent-skill de Jake Schincariol (MIT):
https://github.com/Jakeschincariol/linkedin-agent-skill

Metade dos pontos sai de **resposta minha** (tem banner? quantas recomendações?)
e é conta de código. O modelo só julga o que é texto, e o código limita os
pontos dele ao máximo do item.

O Copiloto não abre o LinkedIn: eu colo o perfil, e colo a reescrita de volta.
Os fatos são o que eu colei mais o Perfil Mestre, se houver. Número ou
tecnologia fora daí volta ao modelo uma vez; o que sobrar vira aviso na tela.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass

from app.core.db.session import na_sessao
from app.core.llm import gateway
from app.core.llm import voz as voz_mod
from app.core.texto import higienizar, numeros_inventados
from app.dominios.candidatura import curriculo, perfil
from app.dominios.candidatura.modelos.perfil_mestre import PerfilMestre

AGENTE = "candidatura.linkedin"
MAX_TITULO = 220
MAX_SOBRE = 1_400
FOCOS = {
    "vaga": "recrutador técnico que procura alguém para contratar",
    "cliente": "dono de negócio que procura quem resolva um problema dele",
}
_FALTA = re.compile(r"\{\{FALTA:.*?\}\}", re.DOTALL)


@dataclass(frozen=True, slots=True)
class Item:
    id: str
    rotulo: str
    maximo: int
    cheio: str  # o que vale a nota máxima


TEXTO: tuple[Item, ...] = (
    Item("titulo", "Título", 12, "diz o que eu resolvo e para quem, com uma prova; não é só o cargo, e usa bem os 220 caracteres"),
    Item("sobre_abertura", "Sobre: duas primeiras linhas", 10, "falam do problema de quem lê; nada de 'apaixonado por', terceira pessoa ou começar pelo meu nome"),
    Item("sobre_corpo", "Sobre: o resto", 10, "o problema, o que eu faço, um número como prova e o próximo passo, em até 1.400 caracteres"),
    Item("cargo_atual", "Experiência atual", 10, "uma linha de escopo e dois ou três resultados com número; tarefa não é resultado"),
    Item("historico", "Experiências anteriores", 8, "as duas últimas detalhadas, e o que tem mais de dez anos em uma linha"),
)
MARCADOS: tuple[Item, ...] = (
    Item("ativo", "Atividade recente", 10, "publicar ou comentar nos últimos sete dias"),
    Item("destaques", "Destaques", 8, "três itens: o melhor post, uma prova e o contato"),
    Item("recomendacoes", "Recomendações", 8, "três nos últimos dois anos, cada uma citando um resultado"),
    Item("banner", "Banner", 6, "uma linha de posicionamento e um contato, no lugar do fundo padrão"),
    Item("foto", "Foto", 6, "rosto visível em cerca de 60% do quadro, recente, fundo limpo"),
    Item("competencias", "Competências", 6, "as três primeiras são aquelas pelas quais quero ser chamado"),
    Item("contato", "Contato", 6, "URL personalizada e um e-mail ou link que funciona"),
)

SCHEMA = {
    "type": "object",
    "properties": {
        "notas": {"type": "object"},
        "titulos": {"type": "array"},
        "sobre": {"type": "string"},
        "cargo_atual": {"type": "string"},
    },
    "required": ["notas", "titulos", "sobre", "cargo_atual"],
}
SCHEMA_CORRECAO = {
    "type": "object",
    "properties": {k: v for k, v in SCHEMA["properties"].items() if k != "notas"},
    "required": ["titulos", "sobre", "cargo_atual"],
}


@dataclass(slots=True)
class Colado:
    titulo: str = ""
    sobre: str = ""
    cargo_atual: str = ""
    historico: str = ""
    foco: str = "vaga"

    def como_texto(self) -> str:
        partes = (
            ("TÍTULO", self.titulo),
            ("SOBRE", self.sobre),
            ("EXPERIÊNCIA ATUAL", self.cargo_atual),
            ("EXPERIÊNCIAS ANTERIORES", self.historico),
        )
        return "\n\n".join(f"### {r}\n{t.strip() or '(vazio)'}" for r, t in partes)


def notas_marcadas(respostas: dict) -> list[dict]:
    """Os 50 pontos que não dependem de modelo nenhum."""
    notas = []
    for item in MARCADOS:
        v = respostas.get(item.id) or 0
        # bool é int em Python: True vale 1, e os contadores valem até três.
        fracao = min(max(int(v), 0), 3) / 3 if item.id in ("destaques", "recomendacoes") else int(bool(v))
        pontos = round(item.maximo * fracao)
        notas.append(_nota(item, pontos, "" if pontos == item.maximo else f"Vale tudo com: {item.cheio}."))
    return notas


def _nota(item: Item, pontos: int, motivo: str) -> dict:
    return {
        "id": item.id, "rotulo": item.rotulo, "pontos": pontos,
        "maximo": item.maximo, "motivo": motivo,
    }


def notas_de_texto(bruto: dict, colado: Colado) -> list[dict]:
    """As notas do modelo, presas ao intervalo do item. Campo vazio é zero."""
    notas = []
    for item in TEXTO:
        campo = "sobre" if item.id.startswith("sobre") else item.id
        if not getattr(colado, campo).strip():
            notas.append(_nota(item, 0, f"Não veio nada. Vale tudo com: {item.cheio}."))
            continue
        dada = bruto.get(item.id)
        dada = dada if isinstance(dada, dict) else {}
        try:
            pontos = round(float(dada.get("pontos", 0)))
        except (TypeError, ValueError):
            pontos = 0
        notas.append(
            _nota(item, min(max(pontos, 0), item.maximo), str(dada.get("motivo") or "").strip())
        )
    return notas


def checar(texto: str, *, fonte: str, fatos: perfil.Fatos, maximo: int | None = None) -> list[str]:
    """O que o código consegue reprovar numa reescrita. Lista vazia = passou."""
    problemas: list[str] = []
    if maximo and len(texto) > maximo:
        problemas.append(f"{len(texto)} caracteres (máximo {maximo})")
    # O marcador é pergunta para mim, não afirmação: não entra na conferência.
    afirmado = _FALTA.sub(" ", texto)
    if novos := numeros_inventados(afirmado, fonte):
        problemas.append(f"número que não está no perfil: {', '.join(novos)}")
    # A barra do título abre frase nova: sem isto, "| Aplicações" parece produto.
    if inventada := curriculo.verificar(afirmado.replace("|", ".\n"), fatos):
        problemas.append(f"termo que não está no perfil: {inventada}")
    baixo = afirmado.lower()
    for padrao, rotulo in voz_mod.FRASES_PROIBIDAS:
        if achado := re.search(padrao, baixo):
            problemas.append(f"frase proibida ({rotulo}): {achado.group(0)!r}")
    if voz_mod._EMOJI.search(afirmado):
        problemas.append("tem emoji")
    return problemas


def _reescritas(bruto: dict, *, fonte: str, fatos: perfil.Fatos) -> list[dict]:
    titulos = [str(t).strip() for t in bruto.get("titulos") or [] if str(t).strip()][:3]
    candidatas = [("titulo", "Título", t, MAX_TITULO) for t in titulos]
    candidatas.append(("sobre", "Sobre", str(bruto.get("sobre") or "").strip(), MAX_SOBRE))
    candidatas.append(
        ("cargo_atual", "Experiência atual", str(bruto.get("cargo_atual") or "").strip(), None)
    )
    return [
        {
            "campo": campo, "rotulo": rotulo, "texto": texto,
            "avisos": checar(texto, fonte=fonte, fatos=fatos, maximo=maximo),
            "faltas": len(_FALTA.findall(texto)),
        }
        for campo, rotulo, texto, maximo in candidatas
        if texto
    ]


def _prompt(colado: str, mestre: str, foco: str) -> str:
    rubrica = "\n".join(f'- "{i.id}" (0 a {i.maximo}): {i.cheio}' for i in TEXTO)
    proibidas = "\n".join(f"- {rotulo}" for rotulo in dict.fromkeys(r for _, r in voz_mod.FRASES_PROIBIDAS))
    return f"""Avalie o meu perfil do LinkedIn e reescreva o que perde ponto.

Quem precisa se convencer é: {FOCOS[foco]}.

## Como dar nota

Nota honesta: perfil comum fica abaixo da metade. O motivo é uma frase curta que
aponta o que está escrito no perfil, não um conselho genérico.

{rubrica}

## Como reescrever

- "titulos": três opções diferentes, cada uma com até {MAX_TITULO} caracteres.
- "sobre": até {MAX_SOBRE} caracteres. As duas primeiras linhas aparecem antes do
  "ver mais": comece pelo problema de quem lê. Um único pedido no final.
- "cargo_atual": uma linha de escopo e dois ou três itens começando com "- ".
  Se não há experiência atual no perfil, devolva "".
- Português do Brasil, primeira pessoa, frases curtas. Sem emoji e sem negrito.
- Só maiúscula onde a gramática pede: nada de Título Com Tudo Maiúsculo.
- Use só fatos que estão abaixo. Nenhum número, empresa, cliente, cargo ou
  tecnologia a mais. Onde faltar um número, escreva {{{{FALTA: que número eu medi aqui?}}}}.

Tipos de frase proibidos:
{proibidas}

## O perfil que está no ar

{colado}
{mestre}
Responda só com JSON, nesta forma:
{{"notas": {{"titulo": {{"pontos": 0, "motivo": "..."}}, "...": {{}}}}, "titulos": ["...", "...", "..."], "sobre": "...", "cargo_atual": "..."}}
"notas" tem uma entrada para cada item da lista de notas.
"""


def _fatos_de(colado: str, mestre: perfil.Fatos | None) -> perfil.Fatos:
    """A lista branca: o Perfil Mestre, se houver, mais o que eu colei."""
    fatos = mestre or perfil.montar_fatos(PerfilMestre(nome=""))
    perfil._guardar_do_texto(fatos, colado)
    return fatos


async def avaliar(colado: Colado, respostas: dict) -> dict:
    texto = higienizar(colado.como_texto())
    try:
        mestre = await na_sessao(perfil.carregar)
    except perfil.PerfilAusente:
        mestre = None
    resumo = higienizar(curriculo.perfil_para_prompt(mestre, [])) if mestre else ""
    bloco = f"\n## Outros fatos sobre mim (Perfil Mestre)\n\n{resumo}\n" if resumo else ""
    fonte = f"{texto}\n{resumo}"
    fatos = _fatos_de(texto, mestre)

    r = await gateway.gerar(
        _prompt(texto, bloco, colado.foco), tarefa="compreender", agente=AGENTE, json_schema=SCHEMA
    )
    dados = r.json or {}
    reescritas = _reescritas(dados, fonte=fonte, fatos=fatos)

    problemas = [f"- {x['rotulo']}: {a}" for x in reescritas for a in x["avisos"]]
    if problemas:
        atual = {k: dados.get(k) for k in SCHEMA_CORRECAO["required"]}
        c = await gateway.gerar(
            "Corrija só estes problemas e devolva o mesmo JSON, com as mesmas chaves. "
            "Número ou termo acusado sai do texto ou vira {{FALTA: pergunta}}.\n"
            + "\n".join(problemas)
            + f"\n\n{json.dumps(atual, ensure_ascii=False)}\n\n## Os fatos\n\n{fonte}",
            tarefa="compreender",
            agente=AGENTE,
            json_schema=SCHEMA_CORRECAO,
        )
        reescritas = _reescritas(c.json or {}, fonte=fonte, fatos=fatos) or reescritas

    notas = notas_de_texto(dados.get("notas") or {}, colado) + notas_marcadas(respostas)
    # O que mais perde ponto vem primeiro: é a ordem em que vale a pena consertar.
    notas.sort(key=lambda n: n["pontos"] - n["maximo"])
    return {
        "total": sum(n["pontos"] for n in notas),
        "notas": notas,
        "reescritas": reescritas,
        "usou_perfil_mestre": mestre is not None,
    }
