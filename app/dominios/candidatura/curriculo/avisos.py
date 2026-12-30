"""O que o ATS vai estranhar e só eu resolvo."""
from __future__ import annotations

import re

from app.dominios.candidatura import ats
from app.dominios.candidatura.curriculo.competencias import _casa_com_a_vaga, _pedido_pela_vaga
from app.dominios.candidatura.curriculo.modelo import Curriculo
from app.dominios.candidatura.extrator import Requisitos
from app.dominios.candidatura.perfil import Fatos, normalizar

# Mês por extenso ou número: uma entrada de experiência sem isso é recusada
# automaticamente por parte dos ATS de 2026.
_TEM_MES = re.compile(
    r"\b(jan|fev|mar|abr|mai|jun|jul|ago|set|out|nov|dez|\d{1,2})[/\s.-]*\d{4}", re.IGNORECASE
)


def _fora_do_resumo(curriculo: Curriculo, requisitos: Requisitos, *, n: int = 3) -> list[str]:
    """Termos que a vaga pede, que eu tenho, e que o RESUMO não menciona.

    O resumo é a posição de maior peso do documento e a única que o recrutador
    lê inteira. Um termo raro — "AWS Bedrock", "AWS Step Functions" — listado só
    na seção de competências está no documento, mas fora do lugar onde ele
    decide alguma coisa.

    Isto é conferência, não conserto: **texto é do modelo e varia a cada
    geração**, e reescrever prosa em código produziria frase de robô. O que o
    código pode garantir é que a perda não aconteça em silêncio — que é o mesmo
    critério do filtro de ruído da transcrição.

    Só nome próprio entra na conta (`_PARECE_NOME_PROPRIO`): cobrar "backend" ou
    "APIs" no resumo é cobrar prosa, e aí o aviso vira ruído.
    """
    pedido = _pedido_pela_vaga(requisitos)
    resumo = normalizar(curriculo.resumo or "")
    faltando = [
        i
        for i in curriculo.competencias_planas
        if _casa_com_a_vaga(i, pedido)
        and _PARECE_NOME_PROPRIO.search(i)
        and not ats.contem_termo(normalizar(i), resumo)
    ]
    return faltando[:n]


# Nome próprio de tecnologia: tem maiúscula no meio, dígito ou símbolo. "AWS
# Bedrock" e "pgvector" entram; "backend de alta performance" não.
_PARECE_NOME_PROPRIO = re.compile(r"[A-Z0-9+#.]")


def _tem_numero(bullets: list[str]) -> bool:
    return any(any(c.isdigit() for c in b) for b in bullets or [])


def _avisos_de_ats(
    fatos: Fatos, curriculo: Curriculo, requisitos: Requisitos | None = None
) -> list[str]:
    """O que um parser de 2026 penaliza e só o Pablo pode consertar."""
    avisos = []

    # Campo faltando derruba o score direto, e localização é filtro ativo: parte
    # dos ATS elimina por cidade antes de qualquer leitura do conteúdo.
    contato = fatos.perfil.contato or {}
    faltando = [c for c in ("telefone", "localizacao", "email") if not contato.get(c)]
    if faltando:
        avisos.append(
            f"contato sem {', '.join(faltando)} — campo faltando é score perdido "
            "(edite `contato` em data/perfil/1-sobre-mim.yaml)"
        )

    for e in curriculo.experiencias:
        periodo = str(e.get("periodo") or "")
        if not periodo:
            avisos.append(f"{e.get('empresa')}: sem período — parte dos ATS recusa automaticamente")
        elif not _TEM_MES.search(periodo):
            avisos.append(f"{e.get('empresa')}: período '{periodo}' sem mês (use '01/2025 – 12/2025')")

    # A seção que mais pesa é a de experiência, e é a que costuma ficar sem
    # número — o contrário do que se espera. Bullet quantificado vira dado
    # comparável entre candidatos; bullet genérico vira texto.
    for e in curriculo.experiencias:
        if not _tem_numero(e.get("bullets") or []):
            avisos.append(
                f"{e.get('empresa')}: nenhum bullet com número — é a seção que mais pesa"
            )

    sem_numero = [p["nome"] for p in curriculo.projetos if not _tem_numero(p.get("bullets"))]
    if sem_numero:
        avisos.append(f"sem número de resultado: {', '.join(sem_numero)}")
    if requisitos is not None and (fora := _fora_do_resumo(curriculo, requisitos)):
        avisos.append(
            "termo que a vaga pede e o resumo não usa: "
            + ", ".join(fora)
            + " — está só nas competências, que é a metade fria da página"
        )

    return avisos
