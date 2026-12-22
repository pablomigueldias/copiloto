#!/usr/bin/env bash
# O Copiloto inteiro, num comando.
#
#   ./scripts/copiloto.sh up        sobe o que estiver faltando
#   ./scripts/copiloto.sh status    o que está de pé (e o que não está)
#   ./scripts/copiloto.sh down      derruba os processos deste projeto
#   ./scripts/copiloto.sh logs api|worker
#   ./scripts/copiloto.sh demo      o mesmo, com dados fictícios (demo down|status|logs)
#
# ## Por que este arquivo existe
#
# Subir o sistema eram quatro terminais e uma ordem que só existia na minha
# cabeça: docker, migration, worker, api. Errar a ordem não dá erro —
# dá comportamento estranho depois. E **o worker era a peça que eu esquecia**,
# porque nada na tela reclamava: 42 PDFs ficaram 14 h fora do índice por isso.
#
# ## Idempotente de propósito
#
# `up` roda com o sistema meio de pé e conserta só o que falta. Isso importa
# porque o comando que eu vou digitar quando algo está estranho é este mesmo, e
# ele não pode derrubar o que está funcionando para "começar limpo".
set -euo pipefail

RAIZ="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$RAIZ"

VERDE=$'\033[32m'; VERMELHO=$'\033[31m'; AMARELO=$'\033[33m'
CINZA=$'\033[90m'; NEGRITO=$'\033[1m'; FIM=$'\033[0m'

PORTA_API=8010
PORTA_FRONT=3010
PORTA_PG=5434
PORTA_REDIS=6380

REDIS=copiloto-redis
LOGS="$RAIZ/logs"
PAINEL="http://localhost:$PORTA_FRONT"
COMPOSE=(docker compose)
CHAMADA="./scripts/copiloto.sh"
DEMO=

# O demo é o mesmo sistema com outras portas, outro banco e outro `.env`: roda
# ao lado do pessoal sem encostar nele.
if [[ "${1:-}" == demo ]]; then
  shift; [[ $# -gt 0 ]] || set -- up
  DEMO=1 CHAMADA="$CHAMADA demo" REDIS=copiloto-demo-redis LOGS="$RAIZ/logs/demo"
  PORTA_API=8020 PORTA_FRONT=3020 PORTA_PG=5435 PORTA_REDIS=6381
  PAINEL="http://127.0.0.1:$PORTA_FRONT"
  COMPOSE=(docker compose -p copiloto-demo --env-file .env.demo -f docker-compose.demo.yml)
  export COPILOTO_ENV_FILE=.env.demo COPILOTO_INEDITAS=desligado
  export API_URL="http://127.0.0.1:$PORTA_API" NEXT_DIST_DIR=.next-demo NEXT_PUBLIC_MODO_DEMO=1
  [[ -f .env.demo ]] || cp .env.demo.example .env.demo
fi

PIDS="$LOGS/pids"
mkdir -p "$PIDS"

ok()    { echo "  ${VERDE}✓${FIM} $*"; }
falta() { echo "  ${VERMELHO}✗${FIM} $*"; }
nota()  { echo "  ${CINZA}$*${FIM}"; }

# Porta ocupada é o teste mais honesto de "está de pé": não depende de PID
# guardado, que fica velho quando o processo morre sem avisar.
porta_ocupada() { (exec 3<>"/dev/tcp/127.0.0.1/$1") 2>/dev/null && exec 3>&- ; }

# ── um serviço de fundo, com PID e log próprios ───────────────────

subir_em_fundo() {
  local nome="$1" porta="$2"; shift 2
  if porta_ocupada "$porta"; then ok "$nome já está de pé (:$porta)"; return; fi

  # `setsid` desgruda do terminal: fechar a janela não leva o serviço junto.
  setsid "$@" >>"$LOGS/$nome.log" 2>&1 &
  echo $! >"$PIDS/$nome.pid"

  for _ in $(seq 40); do
    porta_ocupada "$porta" && { ok "$nome subiu (:$porta)"; return; }
    sleep 0.25
  done
  falta "$nome não respondeu em 10 s — veja ${LOGS#"$RAIZ"/}/$nome.log"
  return 1
}

# O worker não abre porta nenhuma, então aqui o PID é o que há.
worker_rodando() {
  local pid; pid="$(cat "$PIDS/worker.pid" 2>/dev/null || true)"
  [[ -n "$pid" ]] && kill -0 "$pid" 2>/dev/null
}

# ── comandos ──────────────────────────────────────────────────────

criar_venv() {
  local py
  for py in python3.12 python3.13 python3; do
    "$py" -c 'import sys; sys.exit(not (3, 12) <= sys.version_info < (3, 14))' 2>/dev/null \
      && "$py" -m venv .venv >>"$LOGS/instalar.log" 2>&1 && return
  done
  command -v uv >/dev/null && uv venv -q --clear --seed --python 3.12 .venv >>"$LOGS/instalar.log" 2>&1
}

# Clone limpo: o demo instala o que falta em vez de mandar ler o README.
instalar() {
  if ! .venv/bin/python -c "import fastapi" 2>/dev/null; then
    nota "instalando o Python do projeto (uma vez só)…"
    criar_venv || { falta "preciso do Python 3.12 ou 3.13, ou do uv (docs.astral.sh/uv)"; return 1; }
    .venv/bin/python -m pip install -q -e . >>"$LOGS/instalar.log" 2>&1 \
      || { falta "pip falhou — veja ${LOGS#"$RAIZ"/}/instalar.log"; return 1; }
  fi
  if [[ ! -d web/node_modules ]]; then
    nota "instalando o painel (uma vez só)…"
    npm --prefix web ci >>"$LOGS/instalar.log" 2>&1 \
      || { falta "npm falhou — veja ${LOGS#"$RAIZ"/}/instalar.log"; return 1; }
  fi
}

# Antes de tudo que grava: o seed recusa banco e pastas que não são do demo.
semear() {
  if "$RAIZ/.venv/bin/python" -m scripts.seed_demo >>"$LOGS/seed.log" 2>&1 \
    && "$RAIZ/.venv/bin/python" -m scripts.seed_admin >>"$LOGS/seed.log" 2>&1; then
    ok "dados fictícios no lugar"
  else
    falta "o seed parou — veja ${LOGS#"$RAIZ"/}/seed.log"; return 1
  fi
}

cmd_up() {
  echo "${NEGRITO}subindo o Copiloto${DEMO:+ (modo demo)}${FIM}"
  [[ -z "$DEMO" ]] || instalar

  echo "${CINZA}banco e fila${FIM}"
  if porta_ocupada "$PORTA_PG" && porta_ocupada "$PORTA_REDIS"; then
    ok "postgres e redis já estão de pé"
  else
    "${COMPOSE[@]}" up -d ${DEMO:+--wait} >/dev/null
    # `up -d` volta antes do healthcheck passar; a migration precisa do banco
    # aceitando conexão, não do contêiner existindo.
    for _ in $(seq 60); do porta_ocupada "$PORTA_PG" && break; sleep 0.5; done
    porta_ocupada "$PORTA_PG" && ok "postgres (:$PORTA_PG) e redis (:$PORTA_REDIS)" \
      || { falta "postgres não subiu"; return 1; }
  fi

  echo "${CINZA}migrations${FIM}"
  if "$RAIZ/.venv/bin/python" -m alembic upgrade head >>"$LOGS/alembic.log" 2>&1; then
    ok "schema em dia"
  else
    falta "alembic falhou — veja ${LOGS#"$RAIZ"/}/alembic.log"; return 1
  fi

  if [[ -n "$DEMO" ]]; then echo "${CINZA}dados de exemplo${FIM}"; semear; fi

  echo "${CINZA}worker${FIM}"
  if worker_rodando; then
    ok "worker já está de pé (pid $(cat "$PIDS/worker.pid"))"
  else
    setsid "$RAIZ/.venv/bin/python" -m arq app.worker.main.WorkerSettings \
      >>"$LOGS/worker.log" 2>&1 &
    echo $! >"$PIDS/worker.pid"
    sleep 1.5
    worker_rodando && ok "worker subiu (pid $(cat "$PIDS/worker.pid"))" \
      || { falta "worker morreu ao subir — veja ${LOGS#"$RAIZ"/}/worker.log"; return 1; }
  fi

  echo "${CINZA}api${FIM}"
  subir_em_fundo api "$PORTA_API" \
    "$RAIZ/.venv/bin/python" -m uvicorn app.api.main:app --port "$PORTA_API"

  # O painel deixou de ser servido pelo FastAPI: virou um app Next.js em `web/`,
  # e a raiz da API só redireciona para cá. Sem este bloco, `up` terminava
  # dizendo "painel: :8010" e o navegador respondia conexão recusada — a API de
  # pé, o front que ninguém subiu.
  echo "${CINZA}front${FIM}"
  if [[ -d "$RAIZ/web/node_modules" ]]; then
    subir_em_fundo front "$PORTA_FRONT" npm --prefix "$RAIZ/web" run dev -- --port "$PORTA_FRONT"
  else
    falta "web/node_modules ausente — rode \`npm install\` em web/"
  fi

  echo
  echo "  ${NEGRITO}painel:${FIM} $PAINEL"
  nota "a api responde em :$PORTA_API e a raiz dela redireciona para cá"
  [[ -z "$DEMO" ]] || nota "entre com ana@exemplo.com.br e a senha demo-do-copiloto"
}

cmd_status() {
  echo "${NEGRITO}Copiloto${FIM}"
  porta_ocupada "$PORTA_PG"     && ok "postgres  :$PORTA_PG"     || falta "postgres  :$PORTA_PG"
  porta_ocupada "$PORTA_REDIS"  && ok "redis     :$PORTA_REDIS"  || falta "redis     :$PORTA_REDIS"
  porta_ocupada "$PORTA_API"    && ok "api       :$PORTA_API"    || falta "api       :$PORTA_API"
  porta_ocupada "$PORTA_FRONT"  && ok "front     :$PORTA_FRONT"  || falta "front     :$PORTA_FRONT  — o painel mora aqui"

  if worker_rodando; then
    ok "worker    pid $(cat "$PIDS/worker.pid")"
    # A pergunta que interessa não é "o processo existe", é "ele bateu ponto".
    local visto
    visto="$(docker exec "$REDIS" redis-cli GET copiloto:worker:vivo 2>/dev/null || true)"
    [[ -n "$visto" ]] && nota "último batimento: $visto" \
      || nota "sem batimento no Redis ainda (o primeiro sai em até 1 min)"
  else
    falta "worker    parado — e-mails e follow-up não andam sozinhos"
  fi

  echo
  if porta_ocupada "$PORTA_FRONT"; then
    echo "  painel: $PAINEL"
  else
    echo "  ${AMARELO}rode: $CHAMADA up${FIM}"
  fi
}

cmd_down() {
  echo "${NEGRITO}derrubando${FIM}"
  for nome in front api worker; do
    local pid; pid="$(cat "$PIDS/$nome.pid" 2>/dev/null || true)"
    if [[ -n "$pid" ]] && kill -0 "$pid" 2>/dev/null; then
      # O grupo inteiro: `uvicorn --reload` e o `arq` têm filhos.
      kill -TERM -- "-$pid" 2>/dev/null || kill -TERM "$pid" 2>/dev/null || true
      ok "$nome parado"
    else
      nota "$nome não estava rodando"
    fi
    rm -f "$PIDS/$nome.pid"
  done
  # Postgres e Redis ficam de pé: são contêineres com dado dentro, e derrubar
  # por reflexo é como se perde banco de desenvolvimento. `docker compose down`
  # quando eu quiser mesmo.
  nota "postgres e redis continuam de pé (${COMPOSE[*]} down para derrubar)"
}

cmd_logs() {
  local alvo="${1:-api}"
  local arquivo="$LOGS/$alvo.log"
  [[ -f "$arquivo" ]] || { echo "sem log de '$alvo' em $arquivo"; exit 1; }
  tail -f "$arquivo"
}

case "${1:-status}" in
  up)     cmd_up ;;
  status) cmd_status ;;
  down)   cmd_down ;;
  logs)   cmd_logs "${2:-api}" ;;
  *)      sed -n '2,10p' "${BASH_SOURCE[0]}" | sed 's/^# \?//' ; exit 1 ;;
esac
