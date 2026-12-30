"""O plano de execução, quando a transcrição é de um projeto e não de uma aula."""
from __future__ import annotations

from pathlib import Path

from app.core.llm import gateway
from app.dominios.transcricao.fichamento import Fichamento, tags_limpas
from app.dominios.transcricao.nota_md import Nota, Plano
from app.dominios.transcricao.taxonomia import tags_do_vault

# Relativa ao vault. Está no `.gitignore` do Second Brain, que é público.
PASTA_PROJETOS = "Pessoal/Projeto"

SCHEMA_PROJETO = {
    "type": "object",
    "required": ["titulo", "resumo", "etapas"],
    "properties": {
        "titulo": {"type": "string"},
        "resumo": {"type": "string"},
        "tags": {"type": "array"},
        "objetivo": {"type": "string"},
        "requisitos": {"type": "array"},
        "ferramentas": {"type": "array"},
        "etapas": {"type": "array"},
        "prazos": {"type": "array"},
        "cuidados": {"type": "array"},
        "duvidas": {"type": "array"},
    },
}

PROMPT_PROJETO = """\
Abaixo está a transcrição organizada de uma explicação sobre um projeto que EU
vou executar ("{tema}"). Monte o plano que eu vou seguir, tirado EXCLUSIVAMENTE
do texto. O que o texto não diz não vira requisito nem tarefa: vira dúvida.

TAGS QUE JÁ EXISTEM NO VAULT (reaproveite quando servir):
{tags}

TEXTO:
{corpo}

Responda só com este JSON, em português. Lista sem conteúdo no texto fica vazia:

{{
  "titulo": "<nome curto e específico do projeto>",
  "resumo": "<2 a 3 frases: o que é o projeto e para quem>",
  "tags": ["<3 a 6 tags em minúsculo-com-hifen>"],
  "objetivo": "<o resultado que tem que existir no fim>",
  "requisitos": ["<o que o projeto precisa ter ou respeitar, um por item>"],
  "ferramentas": ["<tecnologia, serviço ou material citado, e para que serve aqui>"],
  "etapas": [{{"etapa": "<nome da etapa>",
              "tarefas": ["<ação concreta, com verbo no infinitivo>"]}}],
  "prazos": ["<data, prazo ou valor citado, e a que se refere>"],
  "cuidados": ["<alerta, restrição ou erro a evitar que foi dito>"],
  "duvidas": ["<o que ficou ambíguo, só cogitado ou faltando, em forma de pergunta>"]
}}

As etapas vão na ordem de execução e cobrem TUDO que foi pedido, até o fim do texto.

JSON:"""


def _textos(bruto) -> list[str]:
    itens = bruto if isinstance(bruto, list) else []
    return [t for t in (" ".join(str(x).split()) for x in itens) if t]


async def planejar(
    corpo: str, *, tema: str, raiz_vault: Path, corrigidos: list[str] | None = None
) -> Nota:
    """Corpo já reescrito → nota de projeto, com o plano de execução.

    Sem LLM isto levanta: o plano é o motivo da nota, e quem chama já avisa na
    tela e guarda o corpo.
    """
    r = await gateway.gerar(
        PROMPT_PROJETO.format(
            tema=tema, corpo=corpo, tags=", ".join(tags_do_vault(raiz_vault)[:60]) or "(nenhuma)"
        ),
        tarefa="compreender",
        agente="conhecimento.transcricao.projeto",
        json_schema=SCHEMA_PROJETO,
        temperatura=0.1,
    )
    dado = r.json if isinstance(r.json, dict) else {}
    etapas = dado.get("etapas")
    return Nota(
        fichamento=Fichamento(
            titulo=" ".join(str(dado.get("titulo") or tema).split())[:120],
            resumo=" ".join(str(dado.get("resumo") or "").split()),
            tags=tags_limpas(dado.get("tags"), tema),
            pasta=PASTA_PROJETOS,
        ),
        corpo=corpo,
        corrigidos=corrigidos or [],
        formato="projeto",
        plano=Plano(
            objetivo=" ".join(str(dado.get("objetivo") or "").split()),
            requisitos=_textos(dado.get("requisitos")),
            ferramentas=_textos(dado.get("ferramentas")),
            etapas=[
                {"etapa": str(e.get("etapa") or "Etapa"), "tarefas": _textos(e.get("tarefas"))}
                for e in (etapas if isinstance(etapas, list) else [])
                if isinstance(e, dict)
            ],
            prazos=_textos(dado.get("prazos")),
            cuidados=_textos(dado.get("cuidados")),
            duvidas=_textos(dado.get("duvidas")),
        ),
    )
