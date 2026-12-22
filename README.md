# Copiloto

[![CI](https://github.com/pablomigueldias/copiloto/actions/workflows/ci.yml/badge.svg)](https://github.com/pablomigueldias/copiloto/actions/workflows/ci.yml)

**Assistente pessoal autônomo — busca nas próprias notas, transcrição na GPU, agentes com aprovação humana.**

Um sistema de produção de uma pessoa só: FastAPI assíncrono, PostgreSQL com
pgvector, transcrição na própria GPU e o Claude escrevendo pelo login do Claude
Code, sem chave de API. Não é um notebook de estudo nem um wrapper de chat —
é um serviço que roda todo dia, tem migrations versionadas, 1.445 testes e um
painel Next.js na frente.

> **Pablo Miguel Dias Ortiz** — AI Engineer · Python, LLMs e Automação
> Análise e Desenvolvimento de Sistemas (Faculdade Impacta, 08/2024 – 12/2026)

```
Python 3.12 · FastAPI · SQLAlchemy 2.0 async · PostgreSQL 16 + pgvector · Alembic
Claude (Claude Code) · Redis + arq
faster-whisper large-v3 na GPU · Next.js 16 · TypeScript · Tailwind 4 · Playwright
Docker Compose · systemd · pytest · ruff · ESLint
```

| | |
|---|---|
| **1.445 testes** | 1.411 de unidade/integração + 34 de navegador, todos no CI a cada PR |
| **14.081 linhas** de Python em `app/` | 98 arquivos, `ruff` limpo |
| **5.862 linhas** de front | `tsc --noEmit` e `eslint` limpos |
| **726 chamadas de LLM** registradas | provider, latência, tokens e erro, uma linha cada |

---

## O que este projeto demonstra

| Competência | Onde ver, e o que exatamente |
|---|---|
| **Integração de LLMs em produção** | `app/core/llm/gateway.py` — roteamento por tarefa **e** por agente, retry com reprompt em JSON inválido, circuit breaker por modelo, observabilidade de toda chamada |
| **API assíncrona** | `app/api/main.py`, `api.py` de cada domínio — FastAPI + SQLAlchemy 2.0 async, autenticação por cookie httpOnly com CSRF, schemas Pydantic, 8 routers |
| **Modelagem e migrations** | `modelos.py` de cada domínio, `alembic/` — 40 tabelas de domínio, migrations escritas à mão, `ON DELETE CASCADE` onde o domínio pede |
| **Pipelines determinísticos** | `app/dominios/candidatura/`, `app/dominios/estudo/` — máquinas de estado no Postgres; o LLM entra em nós isolados, nunca no controle de fluxo |
| **Processamento de áudio / ML aplicado** | `app/dominios/transcricao/transcricao.py` — faster-whisper na GPU, reescrita em blocos durante a gravação, glossário de correção de termos técnicos |
| **Front-end** | `web/` — Next.js 16 (App Router), TypeScript estrito, design system em OKLCH, 9 telas |
| **Qualidade e processo** | `tests/` — 70 arquivos, incluindo testes de navegador com Playwright; 1 passo = 1 commit, suíte verde em cada um |
| **Infra** | `docker-compose.yml`, `scripts/copiloto.sh`, `scripts/systemd/` — sobe banco, fila, worker, API e front num comando |

---

## O que ele faz

### 1. Transcreve aula e reunião, e organiza no vault

Aperto **gravar** no painel, assisto o vídeo, e o texto aparece na tela a cada
20 segundos. Os blocos são reescritos **durante a aula**, na GPU que antes ficava
ociosa: ao parar sobra um bloco e o fichamento, ~75 s em vez de 3 min 30.

A saída não é a transcrição bem formatada — é uma nota de estudo, com título,
tags e destaques.

**A pasta sai do vault.** O modelo escolhe entre as pastas que já existem, e só
vale nome que existe: o inventado é recusado. Se nenhuma trata do assunto, a nota
vai para `_inbox` e a tela diz "assunto novo". A sugestão aparece antes de salvar.

**E o destaque é conferido contra a aula.** O que cita um número ou um vocabulário
que não aparece na transcrição sai marcado com ⚠, nunca apagado: o modelo pode
estar certo e o Whisper ter perdido a frase.

### 2. Devolve as questões de prova na hora certa

Repetição espaçada sobre um acervo de questões extraídas de provas anteriores,
com gabarito conferido no oficial da banca — no bloco do cargo correspondente,
porque cadernos são compartilhados entre níveis e gabaritos não.

| aconteceu | quando volta |
|---|---|
| acertei | 7 dias, e o intervalo cresce ×2,2 a cada acerto seguido (teto 180) |
| errei | 2 dias, e a sequência **zera** |
| adiei | 30 dias, e **não conta como acerto** |

Errar não recua um degrau, zera: quem errou depois de 35 dias não sabia há 35
dias, sabia há 7.

**A tela deixa tentar de novo antes de revelar, e só a primeira tentativa
reagenda** — se as duas contassem igual, o intervalo cresceria sobre uma memória
que não existe. E **o gabarito não desce para o cliente**: não viaja com a questão
nem dentro da string de origem, porque se estivesse no DevTools a diferença entre
"eu sabia" e "eu vi" sumiria do histórico — e é o histórico que agenda a revisão.

**Trocar de concurso não custa o histórico.** Cada questão sabe de que banca
veio, e uma banca pode ser *pausada*: sai da fila do dia e dos contadores, e
fica inteira no acervo, com agenda e tentativas intactas. A alternativa antes
disso era apagar o módulo, que leva junto meses de repetição espaçada — a única
coisa aqui que não se refaz.

Questão com figura — topologia de rede, diagrama UML, árvore binária — guarda o
**arquivo**, versionado ao lado do JSON que o cita, nunca um link: PDF de
prefeitura sai do ar, e um acervo que depende da internet some na véspera. A
descrição da figura é obrigatória e aparece na tela se o arquivo faltar.

### 3. Adapta meu currículo a uma vaga, sem inventar nada

Colo a descrição da vaga; ele extrai os requisitos, cruza com o meu Perfil Mestre,
calcula a aderência com evidência item a item, e escreve um currículo adaptado em
PDF pronto para ATS.

**A anti-alucinação são três camadas, e a terceira é a que vale:**

1. o prompt recebe só o meu perfil e a vaga;
2. a saída referencia projetos e experiências pelo nome exato do perfil;
3. **toda tecnologia citada é conferida contra uma lista branca** — o que não está
   no perfil é removido e **contado**. O número de tentativas de invenção vira
   métrica, não surpresa em entrevista.

O PDF é feito para o parser, não para impressionar: uma coluna, sem tabela, sem
ícone no lugar de rótulo, Helvetica. Se vazar para a segunda página, uma escada de
quatro degraus de compactação tenta caber em uma.

### 4. Acompanha as candidaturas

Funil, taxa de resposta, dias até responder e follow-up vencido. A métrica mais
útil é a última: **os requisitos que mais se repetem nas vagas e que eu não
tenho**. Trinta candidaturas viram uma lista de estudo derivada do que o mercado
pediu.

### 5. É a redação do meu blog

Os posts do [pabloortiz.dev](https://pabloortiz.dev) são escritos aqui, em
`/posts`, e só viram arquivo no repo do blog quando fecham. O motivo de não
escrever direto no `.mdx`: rascunho no git só existe se virar commit, e num repo
público isso significa ou ruído no histórico ou texto que ninguém salva.

O editor mede o post em **cinco camadas**, uma por público que chega ao blog —
abertura (entusiasta), resultado com número (cliente), como foi feito (técnico),
prova e origem (recrutador) e o fechamento com **um** pedido. Todo sinal é
mecânico: palavras do primeiro parágrafo, números com unidade, blocos de código,
links. Checklist que depende de eu me julgar honestamente às 23h fica verde sem
motivo.

Publicar é um botão. A esteira faz os oito passos repetidos — branch da
`origin/main`, commit **só** do `.mdx` do post, push, PR, checks — e para para
eu decidir: o merge é um segundo botão, que só acende com o CI verde. Nada toca
na minha árvore de trabalho (tudo acontece num `git worktree` temporário), nada
entra na `main` sem clique, e o deploy de produção continua sendo da Cloudflare.

### 6. Para e espera por mim

Todo texto que o modelo escreve em meu nome para como rascunho: o currículo no
editor da vaga, o e-mail do CRM na ficha do lead. O agente observa e prepara
sozinho; executar é decisão minha — não existe rota de enviar.

---

## O princípio de arquitetura (não negociável)

> **O código decide o fluxo. O LLM faz tarefas pontuais e bem delimitadas.**

Máquinas de estado no Postgres, pipelines determinísticos em Python. O LLM entra
em nós isolados — classificar, extrair, reescrever, resumir — sempre com parser
tolerante a falha e retry.

Isso **não mudou** quando parte da inferência saiu da máquina, e é o que tornou a
saída barata: trocar o destino de uma tarefa é editar o `.env`, porque nenhum
agente fala com modelo nenhum diretamente.

Cada vez que o modelo errou, o conserto foi mover a decisão para código:

| o modelo errou | o conserto |
|---|---|
| escreveu o currículo em 3ª pessoa | conversor de conjugação determinístico |
| citou tecnologia que eu não uso | lista branca do Perfil Mestre |
| ouviu "pigvector" | glossário de substituição |
| manteve "se inscreve no canal" | filtro de ruído por padrão fechado |
| escreveu `\rightarrow` dentro do JSON | parser que reconhece LaTeX pelo nome |
| destacou "2^n" numa aula que não disse | âncora do destaque no corpo (⚠) |

Cada erro vira uma regra que **nunca mais falha**. É por isso que os erros do
modelo são o combustível da arquitetura, não a falência dela.

---

## Decisões que valem explicação

As principais estão registradas, com contexto e custo, em [`docs/adr/`](docs/adr/README.md).
Como as peças se encaixam: [`docs/arquitetura.md`](docs/arquitetura.md).

**Transcrição na máquina, escrita fora dela.** O projeto nasceu com LLM local em
6 GB de VRAM. Em 17/12/2026 ele saiu: o computador não dava conta, e a medida já
era contra ele — numa aula de lógica o `llama3.1:8b` escreveu *"a negação de P ou
Q é P e Q"*, uma Lei de Morgan falsa. O Whisper continua
na máquina; **o texto que o LLM lê vai para a Anthropic**.

**Todo LLM passa por um gateway.** JSON com retry e reprompt, circuit breaker por modelo, e
observabilidade sempre. Foi essa
tabela que mostrou por que uma nota saiu pela metade: quatro blocos com latência
de exatamente 180 014 ms, o timeout.

**Sem chave nenhuma.** O Claude entra pelo `claude -p`, com o login da assinatura
e sem ferramenta alguma ligada: Haiku no leve, Sonnet no geral, Opus só na nota
de aula e no currículo.

**O front é Next.js porque o design pediu.** Foi HTML+CSS+JS puro por seis fases,
e a troca não foi pela stack: foi por um design system de nove telas com escala
tipográfica própria, rampas em OKLCH e estados de revisão. Reproduzir aquilo à mão
seria escrever um framework de componentes sem chamá-lo assim.

**Testes de navegador não são luxo.** Os defeitos mais graves do projeto passaram
por centenas de testes unitários verdes: o refresco de 15 s apagava o texto que eu
estava digitando na fila, e um botão novo "não funcionava" porque o cache servia o
JavaScript de ontem. Nenhuma suíte que não abre um Chromium pegaria os dois.

---
---

## Experimentar

```bash
git clone https://github.com/pablomigueldias/copiloto && cd copiloto
./scripts/copiloto.sh demo        # precisa de Docker, Node e Python 3.12 ou 3.13 (ou do uv)
```

Sobe o sistema inteiro com uma pessoa inventada (perfil, vagas, posts, clientes) e o
acervo público de questões, em **http://127.0.0.1:3020**. A IA responde com textos
prontos de `exemplos/llm/`, então não precisa de login nenhum. Quem tem o Claude Code
logado troca `LLM_PROVIDER` para `claude` no `.env.demo`.

O demo usa outro banco, outras portas e o `.env.demo`: não lê o `.env` nem encosta no
sistema pessoal. Para parar: `./scripts/copiloto.sh demo down`.

### No Windows

O Copiloto roda no Windows pelo WSL2, o Linux que o próprio Windows instala. Não precisa
formatar nem trocar de sistema.

1. No PowerShell **como administrador**, rode `wsl --install -d Ubuntu-24.04` e reinicie
   o computador se ele pedir. Ao abrir o Ubuntu, crie um usuário e uma senha.
2. Instale o [Docker Desktop](https://docs.docker.com/desktop/setup/install/windows-install/)
   e, em *Settings → Resources → WSL integration*, ligue o `Ubuntu-24.04`.
3. No terminal do **Ubuntu**, instale o Python (pelo uv) e o Node:

```bash
sudo apt update && sudo apt install -y curl git libatomic1
curl -LsSf https://astral.sh/uv/install.sh | sh
curl -fsSL https://raw.githubusercontent.com/nvm-sh/nvm/v0.40.3/install.sh | bash
exec bash -l
nvm install --lts
```

4. No mesmo terminal, siga os comandos do começo desta seção. Clone dentro do Ubuntu
   (`cd ~`), e não em `/mnt/c`, que é bem mais lento. O painel abre no navegador do Windows.

A gravação de aula também funciona: o áudio do Windows é capturado por
`scripts/capturar-som-windows.ps1`.

## Rodar

```bash
cp .env.example .env
python3.12 -m venv .venv && source .venv/bin/activate    # ou 3.13
pip install -e ".[dev]"
docker compose up -d              # postgres:5434 + redis:6380
alembic upgrade head
python scripts/seed_admin.py
```

Depois disso, um comando:

```bash
cd web && npm install && cd ..    # uma vez só
./scripts/copiloto.sh up          # docker, migration, worker, api e front
```

Painel em **http://localhost:3010** — a API fica na 8010, e a raiz dela redireciona
para cá.

### Modelos

```bash
claude                   # uma vez, para fazer login — é quem escreve tudo
```

### Opcionais

```bash
pip install -e ".[transcricao]"       # + sudo apt install ffmpeg
pip install -e ".[transcricao-gpu]"   # cuBLAS + cuDNN, para o Whisper na GPU
```

Sem o extra `-gpu`, o Whisper cai para a CPU sozinho e avisa no log.

---

## Comandos

```bash
python scripts/transcrever.py                    # grava e transcreve
python scripts/vaga.py --gerar <id>              # currículo adaptado + PDF
python scripts/reprocessar_nota.py "<nota>"      # passa a nota pelo pipeline atual
python scripts/importar_questoes.py "<json>"     # acervo de questões (idempotente)
python scripts/importar_mdx.py --todos           # traz os rascunhos do blog para a redação
```

---

## Desenvolver

Como preparar o ambiente, ligar a trava de privacidade, rodar cada suíte e abrir um PR:
[`CONTRIBUTING.md`](CONTRIBUTING.md).
