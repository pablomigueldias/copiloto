"""inHire: a vaga tem duas abas, e a segunda só destrava com a primeira completa."""
from __future__ import annotations

# Só troca de aba, e dá para voltar. "Continuar inscrição" é do dono.
PROXIMA_ABA = 'button[data-id="diversityForm"]:not([data-disabled="true"]):not([disabled]):visible'
