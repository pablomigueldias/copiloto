"""Checagens de texto que mais de um domínio usa antes ou depois do LLM."""
from __future__ import annotations

import re

_URL = re.compile(r"https?://\S+")
_NUMERO = re.compile(r"\d+(?:[.,]\d+)*")
# "três trechos" no post autoriza "3 trechos" na abertura.
_EXTENSO = {
    "dois": "2", "duas": "2", "três": "3", "quatro": "4", "cinco": "5", "seis": "6",
    "sete": "7", "oito": "8", "nove": "9", "dez": "10",
}


def numeros(texto: str) -> set[str]:
    return set(_NUMERO.findall(_URL.sub(" ", texto)))


def numeros_inventados(texto: str, fonte: str) -> list[str]:
    """Os números do texto que o post não tem. Link não conta."""
    conhecidos = numeros(fonte)
    conhecidos |= {_EXTENSO[p] for p in re.findall(r"\w+", fonte.lower()) if p in _EXTENSO}
    return sorted(numeros(texto) - conhecidos)


_CAMINHO_ABS = re.compile(r"(?:/home|/mnt|/root|/Users|/var|/etc|/tmp)/[^\s`'\")\]]+")
_WINDOWS = re.compile(r"[A-Za-z]:\\[^\s`'\"]+")
_IP = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}(?::\d+)?\b")
_EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b")
_TOKEN = re.compile(
    r"(?:AIza[\w-]{20,}|sk-[\w-]{16,}|ghp_\w{20,}|github_pat_\w{20,}|Bearer\s+[\w.-]{16,}"
    r"|postgres(?:ql)?(?:\+\w+)?://\S+)"
)


def higienizar(texto: str) -> str:
    """Tira do texto o que não pode sair da máquina nem entrar num post.

    É a mesma lista do linter de privacidade do blog (§10.3 B), aplicada
    **antes** do prompt: o linter do blog barra no CI, mas aí o texto já teria
    ido para a API.
    """
    texto = _TOKEN.sub("SEU_TOKEN_AQUI", texto)
    texto = _CAMINHO_ABS.sub("<caminho local>", texto)
    texto = _WINDOWS.sub("<caminho local>", texto)
    texto = _IP.sub("<ip>", texto)
    texto = _EMAIL.sub(
        lambda m: m.group(0) if m.group(0) == "contato@pabloortiz.dev" else "<e-mail>", texto
    )
    return texto
