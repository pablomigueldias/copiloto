"""Confere os gabaritos do lote 20261209-2111-7633 (Lógica proposicional)."""
from itertools import product


def imp(a, b):
    return (not a) or b
def iff(a, b):
    return a == b
def xor(a, b):
    return a != b
B = [True, False]

# Bloco 1: P (backup concluído), Q (servidor reiniciado), R (relatório enviado)
# Premissas: P → R é falsa; Q ∨ R é verdadeira. Valorações compatíveis:
sols = [(p, q, r) for p, q, r in product(B, repeat=3) if not imp(p, r) and (q or r)]
print("valorações compatíveis:", sols)
assert len(sols) == 1
P, Q, R = sols[0]
g = {}
g[1] = Q                       # servidor reiniciado
g[2] = not (P or R)            # "P ou R" é falsa?
g[3] = xor(P, Q)               # "ou P ou Q" verdadeira?
g[4] = iff(R, not P)           # R ↔ ¬P verdadeira?
# item 5: ¬(P → R) ≡ (¬P → ¬R) ?
g[5] = all((not imp(p, r)) == imp(not p, not r) for p, r in product(B, repeat=2))

# Bloco 2
g[6] = True   # ordem (imperativa) não é proposição: conceitual
g[7] = False  # sentença aberta não é proposição: conceitual
linhas = list(product(B, repeat=3))
falsas_disj = sum(1 for a, b, c in linhas if not (a or b or c))
g[8] = len(linhas) == 8 and falsas_disj == 1
# item 9: A ∨ ¬A tautologia (ok) e A ∧ ¬A contingência (?)
taut = all(a or not a for a in B)
conj_vals = {a and not a for a in B}
contingencia = conj_vals == {True, False}
g[9] = taut and contingencia
# item 10: ¬(E ∧ ¬A) ≡ ¬E ∨ A ≡ E → A
g[10] = all((not (e and not a)) == ((not e) or a) == imp(e, a) for e, a in product(B, repeat=2))

for k in sorted(g):
    print(k, "C" if g[k] else "E")
