#!/usr/bin/env bash
# Move os dados pessoais de `data/` (dentro do repo, que é público) para
# `DADOS` (padrão ~/.local/share/copiloto). Roda uma vez, com tudo parado:
#
#   ./scripts/copiloto.sh down
#   ./scripts/mover_dados_pessoais.sh
#   ./scripts/copiloto.sh up
#
# Faz um backup .tgz antes de mover e não sobrescreve nada que já exista no destino.
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
DADOS="$(grep -E '^DADOS=' "$REPO/.env" 2>/dev/null | tail -1 | cut -d= -f2- || true)"
DADOS="${DADOS:-~/.local/share/copiloto}"
DADOS="${DADOS/#\~/$HOME}"

# O que é pessoal. `data/estudo`, `data/glossario.json` e as conversas-tipo
# são públicos e ficam no repo.
ITENS=(certificados certificados_pulados.json curriculos email_candidatura.json
       embelezar.json perfil_mestre.json transcricoes)

if pgrep -f "uvicorn app.api.main" >/dev/null || pgrep -f "arq app.worker.main" >/dev/null; then
  echo "A API ou o worker estão rodando (e podem estar gravando uma aula)." >&2
  echo "Pare antes: ./scripts/copiloto.sh down" >&2
  exit 1
fi
case "$(realpath -m "$DADOS")/" in
  "$REPO"/*) echo "DADOS=$DADOS fica dentro do repo: aponte para fora dele." >&2; exit 1 ;;
esac

cd "$REPO/data"
presentes=()
for i in "${ITENS[@]}"; do [[ -e "$i" ]] && presentes+=("$i"); done
# O resto de data/comercial (base, modelos) também é pessoal; as conversas não.
comercial=()
if [[ -d comercial ]]; then
  while IFS= read -r c; do comercial+=("$c"); done \
    < <(find comercial -mindepth 1 -maxdepth 1 ! -name conversas)
fi
if (( ${#presentes[@]} + ${#comercial[@]} == 0 )); then
  echo "Nada para mover: data/ já só tem o conteúdo público."; exit 0
fi

mkdir -p "$DADOS" && chmod 700 "$DADOS"
for i in "${presentes[@]}" "${comercial[@]}"; do
  [[ -e "$DADOS/$i" ]] && { echo "Já existe $DADOS/$i: confira à mão, nada foi movido." >&2; exit 1; }
done

BACKUP="$(dirname "$DADOS")/copiloto-backup-$(date +%Y%m%d-%H%M%S).tgz"
(umask 077; tar -czf "$BACKUP" "${presentes[@]}" "${comercial[@]}")
echo "backup: $BACKUP"

for i in "${presentes[@]}" "${comercial[@]}"; do
  mkdir -p "$DADOS/$(dirname "$i")"
  mv "$i" "$DADOS/$i"
  echo "movido: data/$i → $DADOS/$i"
done
echo "Pronto. Suba de novo: ./scripts/copiloto.sh up"
