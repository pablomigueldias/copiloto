"""Configuração da aplicação — tudo vem do .env, nada hardcoded.

Regra desta base: uma chave só entra aqui quando existe código que a lê. Foi o
inchaço do arquivo equivalente no repo antigo (292 linhas, com IDs de workspace
de terceiros hardcoded) que motivou a reconstrução.
"""
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
LOGS_DIR = BASE_DIR / "logs"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env", env_file_encoding="utf-8", extra="ignore"
    )

    # ── Banco ─────────────────────────────────────────────────────
    database_url: str = (
        "postgresql+asyncpg://copiloto:copiloto_dev@localhost:5434/copiloto"
    )
    db_echo: bool = False

    # ── Logging ───────────────────────────────────────────────────
    log_level: str = "INFO"
    timezone: str = "America/Sao_Paulo"

    # ── Observabilidade ───────────────────────────────────────────
    observer_enabled: bool = True
    observ_store_payloads: bool = True

    # ── Claude, quem escreve tudo ─────────────────────────────────
    # Pelo Claude Code desta máquina (`claude -p`), com o login da assinatura:
    # sem chave de API. O LLM local saiu em 17/12/2026 — o computador não dá
    # conta dele. Ver `app/llm/providers/claude_cli.py`.
    # Três tamanhos, pelo peso do serviço.
    claude_modelo: str = "sonnet"            # redigir / resumir / compreender
    claude_modelo_extracao: str = "haiku"    # classificar / extrair → JSON
    claude_modelo_detalhado: str = "opus"    # só os agentes listados abaixo
    # Prefixos de agente em que o capricho paga a diferença: a nota de aula que
    # vai para o Obsidian e o currículo.
    claude_detalhado: str = "conhecimento.transcricao,candidatura.curriculo"
    claude_timeout_s: float = 300.0
    claude_bin: str = ""                     # vazio = o `claude` do PATH

    # Prefixos de agente que NUNCA saem da máquina. Dados de lead e cliente são de
    # terceiros. Está no padrão, e não só no `.env`, para um `.env` incompleto não
    # abrir a porta.
    claude_bloqueado: str = "comercial,redator_comercial"

    @property
    def claude_bloqueado_list(self) -> list[str]:
        return [a.strip() for a in self.claude_bloqueado.split(",") if a.strip()]

    @property
    def claude_detalhado_list(self) -> list[str]:
        return [a.strip() for a in self.claude_detalhado.split(",") if a.strip()]

    # ── Modelos gratuitos, para currículo e texto ─────────────────
    # O FreeLLMAPI do `docker-compose.yml`. Sem chave, fica desligado e tudo
    # segue no Claude. O pedido sai para os serviços cadastrados no painel dele.
    livre_url: str = "http://127.0.0.1:3001"
    livre_chave: str = ""
    livre_modelo: str = "auto"               # auto = quem tiver cota
    # Prefixos; o resto é do Claude. Currículo fica fora: no teste com a mesma
    # vaga, o gratuito escreveu menos e um deles exagerou o que eu fiz.
    livre_agentes: str = "blog"
    livre_timeout_s: float = 120.0

    @property
    def livre_agentes_list(self) -> list[str]:
        return [a.strip() for a in self.livre_agentes.split(",") if a.strip()]

    # ── Caixa de e-mail das candidaturas ──────────────────────────
    # Só leitura. Vazio = desligado; `python scripts/conectar_email.py` preenche.
    email_host: str = "imap.hostinger.com"
    email_usuario: str = ""
    email_senha: str = ""

    # ── Embedding ─────────────────────────────────────────────────
    # O único modelo que ficou no Ollama, e não é um LLM: transforma texto em
    # vetor para a busca. O Claude não tem equivalente, e trocar de embedder
    # significa reindexar tudo e migrar a coluna do pgvector.
    ollama_host: str = "http://localhost:11434"
    ollama_model_embedding: str = "bge-m3"     # vetor de 1024 dimensões
    ollama_timeout_s: float = 180.0

    # ── Base de conhecimento ──────────────────────────────────────
    # Pastas varridas pelo indexador: `tipo:caminho`, separadas por vírgula.
    # Sem prefixo, o tipo é `nota`. Não é "o vault do Obsidian" de propósito:
    # hoje não existe vault nesta máquina, e o parser entende
    # frontmatter/tag/wikilink de qualquer jeito — no dia em que o vault
    # nascer, entra aqui sem código novo.
    #
    # O tipo importa porque é a unidade de reindexação e de filtro na busca:
    # "só nas minhas notas" e "só nos READMEs" são perguntas diferentes.
    conhecimento_fontes: str = (
        "nota:/mnt/dados/Second-Brain,"  # o vault do Obsidian — a fonte principal
        "nota:~/Documentos/Estudos,"
        "repo:~/Documentos/copiloto,"    # inclui docs/ — planejamento fora do git
        "pdf:/mnt/dados/Second-Brain,"
        # Os posts publicados do blog: a redação consulta para não repetir
        # assunto e para linkar o que já está no ar (`app/blog/painel.py`).
        "blog:~/Documentos/pabloortiz.dev/content/blog"
    )
    conhecimento_lote_embedding: int = 16

    # ── Transcrição (aula, curso, reunião) ────────────────────────
    # Ao vivo, o `turbo` quantizado acompanha a aula com folga; no caminho de
    # arquivo não há pressa e vale o `large-v3` inteiro.
    # A escolha de dispositivo e precisão está em `app/conhecimento/whisper.py`.
    whisper_modelo: str = "large-v3-turbo"    # ao vivo
    whisper_modelo_arquivo: str = "large-v3"  # arquivo/reprocessamento
    whisper_dispositivo: str = "auto"         # 'auto' | 'cuda' | 'cpu'
    whisper_idioma: str = "pt"                # 'pt', 'en' ou 'auto'

    @property
    def conhecimento_fontes_list(self) -> list[tuple[str, str]]:
        """`[(tipo, caminho), ...]` — sem prefixo, o tipo é `nota`."""
        saida: list[tuple[str, str]] = []
        for bruto in self.conhecimento_fontes.split(","):
            entrada = bruto.strip()
            if not entrada:
                continue
            tipo, sep, caminho = entrada.partition(":")
            saida.append((tipo.strip(), caminho.strip()) if sep else ("nota", entrada))
        return saida

    @property
    def vault_dir(self) -> Path:
        """A primeira pasta `nota:` — o vault que o Copiloto indexa e onde grava."""
        for tipo, caminho in self.conhecimento_fontes_list:
            if tipo == "nota":
                return Path(caminho).expanduser()
        return Path.home() / "Documentos" / "Notas"

    # ── Worker (Fase 4) ───────────────────────────────────────────
    # Porta 6380 no compose: a 6379 pode estar ocupada por outro projeto.
    redis_url: str = "redis://localhost:6380"
    # Intervalo da varredura do conhecimento. Dez minutos porque a varredura
    # incremental custa segundos quando nada mudou, e "em até 10 min" contra
    # "instantâneo" não paga uma dependência de watcher (§2 da fase04).
    worker_reindexar_minutos: int = 10

    llm_max_tentativas: int = 3       # vale para JSON inválido e para erro de rede
    llm_breaker_falhas: int = 3       # falhas seguidas que abrem o circuito
    llm_breaker_minutos: int = 5      # tempo que ele fica aberto

    # ── Sessão ────────────────────────────────────────────────────
    # Em produção (HTTPS) fica true → cookie __Host-sessao. Em dev http puro
    # precisa ser false, senão o browser recusa o cookie.
    session_cookie_secure: bool = True
    session_dias_absoluto: int = 7
    session_horas_inatividade: int = 24

    # ── Seed do admin (scripts/seed_admin.py) ─────────────────────
    admin_email: str = ""
    admin_senha_inicial: str = ""

    # ── Front ─────────────────────────────────────────────────────
    # Para onde a raiz do FastAPI redireciona. O painel é um app Next.js
    # próprio (`web/`), servido pelo `next dev`/`next start`.
    #
    # **3010 e não 3000** (mudou em 22/09/2026): o blog `pabloortiz.dev` também
    # é Next e também quer a 3000. Com os dois abertos, quem subisse depois caía
    # na 3001 — e o CORS, o `front_url` e o favorito continuavam apontando para
    # o outro projeto. A porta está fixada em `web/package.json` (`next dev -p`),
    # porque Next escolhido por sorteio é o problema, não a solução.
    front_url: str = "http://localhost:3010"

    # ── Blog (a redação, `app/blog/`) ─────────────────────────────
    # O repo do blog. É a única coisa que o Copiloto escreve **fora** da própria
    # pasta, e por isso é configuração e não constante — máquina sem o repo
    # clonado usa o CMS inteiro e só não exporta. Nada de git aqui: o arquivo
    # aparece no working tree e o commit é meu.
    #
    # Um caminho só, e não um para o conteúdo e outro para o repo: a prévia
    # precisa rodar `npm run conteudo` na raiz, e dois caminhos configuráveis
    # apontando para o mesmo lugar divergem no primeiro dia em que eu mudar um.
    blog_repo_dir: str = "~/Documentos/pabloortiz.dev"
    # Onde o `next dev` do blog atende. A prévia abre uma URL dele: rascunho já
    # aparece no dev (`src/content/posts.ts`), então não há o que configurar lá.
    blog_dev_url: str = "http://localhost:3000"
    # O site no ar. É para onde o painel aponta depois do merge — quem faz o
    # deploy de produção é o Workers Builds da Cloudflare, disparado pela `main`.
    blog_url: str = "https://pabloortiz.dev"

    @property
    def blog_content_dir(self) -> Path:
        """`<repo>/content/blog` — onde o `.mdx` de cada post é escrito."""
        return Path(self.blog_repo_dir).expanduser() / "content" / "blog"

    # ── Bot comercial: o Chatwoot (`docs/bot-comercial/07`, passo 1) ──
    # O Chatwoot é a caixa de entrada; o Copiloto entra nele como Agent Bot.
    # `scripts/comercial/chatwoot.py setup` preenche os três últimos no `.env`.
    chatwoot_url: str = "http://127.0.0.1:3100"
    chatwoot_conta_id: int = 0
    # Token do Agent Bot: é com ele que o bot responde e passa a conversa.
    chatwoot_bot_token: str = ""
    # O Agent Bot não assina a chamada: o segredo vai na URL do webhook.
    # Vazio, o webhook recusa tudo.
    chatwoot_webhook_segredo: str = ""

    # ── CORS ──────────────────────────────────────────────────────
    cors_origins: str = "http://localhost:3010"

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


settings = Settings()
