"""Certificado novo na pasta entra sozinho no perfil.

Basta soltar o PDF em `data/certificados`: o worker vê que nenhum certificado do
perfil aponta para ele, pede ao Claude que leia o arquivo, e cadastra nome,
escola, horas e ano em `perfil/5-cursos.yaml` e no banco. O arquivo continua sendo
a versão editável; o banco, a que os agentes leem.

Só entra o que dá para provar: o certificado tem que estar no meu nome. Arquivo
que não deu para ler, ou que não é meu, fica anotado e não é lido de novo,
a menos que mude (cada leitura gasta o limite do Claude).
"""
from __future__ import annotations

import json
import re
from difflib import SequenceMatcher
from pathlib import Path

from sqlalchemy import select

from app.core.config import DATA_DIR
from app.core.db.session import get_session
from app.core.llm import gateway
from app.core.llm.tipos import LLMErro
from app.core.logger import get_logger
from app.dominios.candidatura import perfil_arquivos
from app.dominios.candidatura.modelos.perfil_mestre import PerfilMestre
from app.dominios.candidatura.perfil import normalizar

logger = get_logger(__name__)

PASTA = DATA_DIR / "certificados"
PULADOS = DATA_DIR / "certificados_pulados.json"
FORMATOS = {".pdf", ".png", ".jpg", ".jpeg"}

SCHEMA = {
    "type": "object",
    "required": ["pessoa", "curso"],
    "properties": {
        "pessoa": {"type": "string"}, "curso": {"type": "string"},
        "instituicao": {"type": "string"}, "ano": {"type": "integer"},
        "carga": {"type": "string"}, "tema": {"type": "string"},
        "emissao": {"type": "string"}, "numero": {"type": "string"},
    },
}

PROMPT = """\
O documento é um certificado de curso. Leia e responda só com JSON:
- "pessoa": o nome de quem recebeu o certificado, como está escrito.
- "curso": o nome do curso como está escrito, sem as horas.
- "instituicao": quem emitiu, só o nome curto (ex.: "DIO", "Alura", "Impacta").
- "ano": o ano de conclusão, número.
- "carga": as horas no formato "20h" ou "33h30". Vazio se não disser.
- "emissao": a data de conclusão ou emissão no formato "dd/mm/aaaa". Vazio se faltar o dia.
- "numero": o código, número ou série deste certificado, copiado letra por letra. Vazio se não
  houver. CNPJ e "número de referência" não são.
- "tema": um destes, o que mais combina: {temas}. Se nenhum servir, crie um curto.
Se não for um certificado, devolva "curso" vazio."""


def _prova(caminho: Path) -> str:
    # "data/certificados/…" é um nome lógico: o arquivo mora em DADOS, fora do repo.
    return "data/certificados/" + caminho.relative_to(PASTA).as_posix()


def novos(certificacoes: list[dict]) -> list[Path]:
    """PDFs da pasta para os quais nenhum certificado do perfil aponta."""
    ja = {str(c.get("prova") or "") for c in certificacoes}
    pulados = _pulados()
    return [
        p for p in sorted(PASTA.iterdir())
        if p.is_file() and p.suffix.lower() in FORMATOS and _prova(p) not in ja
        and pulados.get(p.name, {}).get("mtime") != p.stat().st_mtime
    ] if PASTA.is_dir() else []


def _pulados() -> dict:
    try:
        return json.loads(PULADOS.read_text())
    except (OSError, ValueError):
        return {}


def _pular(caminho: Path, motivo: str) -> None:
    pulados = _pulados()
    pulados[caminho.name] = {"mtime": caminho.stat().st_mtime, "motivo": motivo}
    PULADOS.write_text(json.dumps(pulados, ensure_ascii=False, indent=2) + "\n")
    logger.warning(f"Certificado {caminho.name} não cadastrado: {motivo}")


def _essencia(nome: str) -> str:
    """"HTML5 Fundamentos (online) - 40 horas" → "html5 fundamentos".

    O parêntese e as horas são detalhe; e tem que sair antes de `normalizar`,
    que apaga os parênteses e deixa a palavra de dentro.
    """
    nome = re.sub(r"\([^)]*\)", " ", nome)
    nome = re.sub(r"[-–—,]?\s*\d+\s*(h|horas?)\b.*$", " ", nome, flags=re.I)
    return re.sub(r"\s+", " ", normalizar(nome)).strip()


def mesmo_curso(a: dict, b: dict) -> bool:
    """Mesmo curso com o nome escrito um pouco diferente ("Maximize" × "Maximizar")."""
    na, nb = _essencia(a.get("nome", "")), _essencia(b.get("nome", ""))
    escola = normalizar(a.get("instituicao", "")), normalizar(b.get("instituicao", ""))
    # Escola em branco num dos dois não separa; escolas diferentes, sim.
    mesma_escola = not all(escola) or escola[0] in escola[1] or escola[1] in escola[0]
    return mesma_escola and (na == nb or SequenceMatcher(None, na, nb).ratio() >= 0.85)


def e_meu(pessoa: str, meu_nome: str) -> bool:
    """"Pablo Ortiz" é "Pablo Miguel Dias Ortiz": primeiro nome e mais um batem."""
    dele, meu = normalizar(pessoa).split(), normalizar(meu_nome).split()
    return bool(dele and meu) and dele[0] == meu[0] and (
        len(dele) == 1 or bool(set(dele[1:]) & set(meu[1:]))
    )


def montar(lido: dict, caminho: Path, meu_nome: str) -> dict | str:
    """O item do perfil, ou o motivo de não cadastrar."""
    curso = str(lido.get("curso") or "").strip()
    if not curso:
        return "não parece um certificado"
    if not e_meu(str(lido.get("pessoa") or ""), meu_nome):
        return f"está no nome de {lido.get('pessoa') or 'ninguém'}"
    emissao = str(lido.get("emissao") or "").strip()
    item = {
        "nome": curso[:150],
        "tema": str(lido.get("tema") or "").strip()[:60],
        "instituicao": str(lido.get("instituicao") or "").strip()[:80],
        "ano": lido.get("ano") if isinstance(lido.get("ano"), int) else None,
        "carga": str(lido.get("carga") or "").strip()[:10],
        "emissao": emissao if re.fullmatch(r"\d{2}/\d{2}/\d{4}", emissao) else "",
        "numero": str(lido.get("numero") or "").strip()[:100],
        "prova": _prova(caminho),
    }
    return {k: v for k, v in item.items() if v not in ("", None)}


async def cadastrar_novos() -> list[str]:
    """Lê os PDFs novos e cadastra. Devolve os nomes que entraram."""
    if not perfil_arquivos.PASTA.is_dir():
        return []
    dados = perfil_arquivos.ler()
    certificacoes = dados.setdefault("certificacoes", [])
    arquivos = novos(certificacoes)
    if not arquivos:
        return []

    temas = sorted({c["tema"] for c in certificacoes if c.get("tema")})
    entraram: list[str] = []
    for caminho in arquivos:
        try:
            r = await gateway.gerar(
                PROMPT.format(temas=", ".join(temas) or "—"),
                tarefa="extrair", agente="perfil.certificado",
                json_schema=SCHEMA, arquivo=caminho,
            )
        except LLMErro as e:
            # Sem marcar como pulado: o Claude fora do ar tenta de novo depois.
            logger.warning(f"Certificado {caminho.name}: leitura falhou ({e})")
            continue
        item = montar(r.json or {}, caminho, dados.get("nome", ""))
        if isinstance(item, str):
            _pular(caminho, item)
            continue
        igual = next((c for c in certificacoes if mesmo_curso(c, item)), None)
        if igual and igual.get("prova"):
            _pular(caminho, f"repete o certificado já cadastrado {igual.get('prova')}")
            continue
        if igual:
            igual["prova"] = item["prova"]      # o cadastro existia sem o PDF
        else:
            certificacoes.append(item)
        entraram.append(item["nome"])

    if entraram:
        perfil_arquivos.gravar_cursos(certificacoes)
        async with get_session() as session:
            perfil = await session.scalar(
                select(PerfilMestre).where(PerfilMestre.ativo.is_(True))
                .order_by(PerfilMestre.created_at)
            )
            if perfil is not None:
                perfil.certificacoes = certificacoes
                await session.commit()
        logger.info(f"Certificado(s) cadastrado(s): {', '.join(entraram)}")
    return entraram
