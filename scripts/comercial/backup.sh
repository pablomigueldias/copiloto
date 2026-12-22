#!/usr/bin/env bash
# Backup criptografado do que só existe nesta máquina.
#
#     scripts/comercial/backup.sh                          # faz a cópia do dia
#     scripts/comercial/backup.sh agendar                  # passa a rodar todo dia
#     scripts/comercial/backup.sh restaurar <arquivo.gpg> <pasta-destino>
#
# O quê: o banco, a pasta $COPILOTO_DADOS inteira e ~/Clientes, se existir. Para
# onde: ~/.local/share/copiloto-backup, um .gpg por dia (AES-256, senha num
# arquivo 600), mantendo os 30 últimos.
#
# O banco volta com: pg_restore -U copiloto -d <banco vazio> banco.dump
#
# ⚠️ Fica no mesmo disco: protege de arquivo apagado, não de perder o PC. A senha
# precisa estar também no Bitwarden: sem ela, o backup não abre.
set -euo pipefail

COPILOTO_DADOS="${COPILOTO_DADOS:-$HOME/.local/share/copiloto}"  # o DADOS do .env
DESTINO="${BACKUP_DESTINO:-$HOME/.local/share/copiloto-backup}"
SENHA="${BACKUP_SENHA:-$HOME/.config/copiloto/backup-senha}"
MANTER=30

if [[ ${1:-} == restaurar ]]; then
    [[ $# -eq 3 ]] || { echo "uso: $0 restaurar <arquivo.gpg> <pasta-destino>" >&2; exit 2; }
    mkdir -p "$3"
    gpg --batch --quiet --pinentry-mode loopback --passphrase-file "$SENHA" --decrypt "$2" | tar -xzf - -C "$3"
    echo "restaurado em: $3"
    exit 0
fi

if [[ ${1:-} == agendar ]]; then
    UNIDADES="$HOME/.config/systemd/user"
    mkdir -p "$UNIDADES"
    printf '[Unit]\nDescription=Backup do Copiloto\n[Service]\nType=oneshot\nExecStart="%s"\n' \
        "$(realpath "$0")" > "$UNIDADES/copiloto-backup.service"
    # Persistent: se o PC estava desligado ao meio-dia, roda quando ele voltar.
    printf '[Unit]\nDescription=Backup diário do Copiloto\n[Timer]\nOnCalendar=*-*-* 12:00\nPersistent=true\n[Install]\nWantedBy=timers.target\n' \
        > "$UNIDADES/copiloto-backup.timer"
    systemctl --user daemon-reload
    systemctl --user enable --now copiloto-backup.timer
    exit 0
fi

if [[ ! -s $SENHA ]]; then
    mkdir -p "$(dirname "$SENHA")"
    (umask 077; gpg --gen-random --armor 1 32 > "$SENHA")
    echo "senha nova criada em $SENHA: copie para o Bitwarden agora." >&2
fi

umask 077
mkdir -p "$DESTINO" "$COPILOTO_DADOS"

# Banco parado não impede a cópia dos arquivos, mas a falha aparece no fim.
BANCO="$COPILOTO_DADOS/banco.dump"
FALHA=0
if docker exec "${BACKUP_BANCO:-copiloto-db}" pg_dump -U copiloto -Fc copiloto > "$BANCO.tmp"; then
    mv "$BANCO.tmp" "$BANCO"
else
    rm -f "$BANCO.tmp"
    echo "o banco NÃO foi copiado: ele está no ar? (vale o dump anterior, se houver)" >&2
    FALHA=1
fi

PASTAS=("${COPILOTO_DADOS#/}")
[[ -d $HOME/Clientes ]] && PASTAS+=("${HOME#/}/Clientes")
ARQUIVO="$DESTINO/$(date +%F).tar.gz.gpg"
# 1 = arquivo mudou durante a leitura (uma gravação em curso): a cópia vale.
{ tar -czf - -C / "${PASTAS[@]}" || [[ $? -eq 1 ]]; } \
  | gpg --batch --quiet --yes --pinentry-mode loopback --passphrase-file "$SENHA" \
        --symmetric --cipher-algo AES256 -o "$ARQUIVO.tmp"
mv "$ARQUIVO.tmp" "$ARQUIVO"

ls -1t "$DESTINO"/*.tar.gz.gpg | tail -n +$((MANTER + 1)) | xargs -r rm --
echo "backup: $ARQUIVO ($(du -h "$ARQUIVO" | cut -f1))"
exit $FALHA
