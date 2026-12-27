"""JobBol: o currículo é editado na própria página. Cada item é um cartão que grava sozinho."""
from __future__ import annotations

from app.dominios.candidatura.perfil import Fatos

CARTAO = "article.jb-cv-item"

_CHAVES = {
    "entrada": "exp_inicio", "saida": "exp_fim", "o que voce fazia": "exp_descricao",
    "trabalho aqui hoje": "exp_atual", "carga horaria": "curso_carga",
    "vence em": "ignorar", "link do certificado": "ignorar",  # o perfil não tem
    # Cada cargo desejado entra com Enter, que é do dono.
    "adicionar cargo": "ignorar",
}


def resposta(rotulo: str, secao: str, fatos: Fatos, respostas: dict[str, str]) -> tuple[str, str] | None:
    if secao.startswith("Voluntariado"):  # o "Ano" daqui não é o de um curso
        return "pergunta", ""
    if rotulo.endswith("ano") and secao.startswith("Cursos"):
        return "curso_ano", ""
    chave = _CHAVES.get(rotulo)
    return (chave, "") if chave else None
