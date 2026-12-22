# Copiloto: agentes com LLM para carreira, estudo e escrita

[![CI](https://github.com/pablomigueldias/copiloto/actions/workflows/ci.yml/badge.svg)](https://github.com/pablomigueldias/copiloto/actions/workflows/ci.yml)
![Python 3.12](https://img.shields.io/badge/python-3.12-3776AB?logo=python&logoColor=white)
![Next.js 16](https://img.shields.io/badge/next.js-16-black?logo=nextdotjs)
[![MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

**[Read in English](README.md)**

Um sistema pessoal que eu uso todo dia. Ele roda na minha máquina e:

- **transforma uma vaga colada em currículo pronto para ATS** sem inventar nada: toda
  tecnologia citada é conferida contra o meu perfil real;
- **transforma uma aula em nota de estudo** enquanto eu ainda assisto, com a transcrição
  na minha própria GPU;
- **traz as questões de prova de volta no dia certo**, com repetição espaçada;
- **leva um post do rascunho ao ar**, com pull request e um botão de merge que só acende
  com o CI verde;
- **acompanha as candidaturas**, lendo as respostas na caixa de e-mail e dizendo o que
  fazer em seguida.

## Experimentar

Precisa de Docker, Node 20.9+ e Python 3.12 ou 3.13 (ou do [uv](https://docs.astral.sh/uv/)).

```bash
git clone https://github.com/pablomigueldias/copiloto && cd copiloto
./scripts/copiloto.sh demo
```

Abra **http://127.0.0.1:3020**. O script mostra o login. O demo usa uma pessoa fictícia e
respostas de IA prontas, então não precisa de chave de API nem de conta. Para parar:
`./scripts/copiloto.sh demo down`.

O demo tem banco, portas e configuração próprios: não lê o `.env` nem encosta no sistema
pessoal. Quem tem o Claude Code logado pode trocar `LLM_PROVIDER` para `claude` no
`.env.demo`.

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

## Como as peças se encaixam

```mermaid
flowchart LR
    web["Next.js"] --> api["FastAPI"]
    api --> dom["Domínios<br/>currículo · estudo · transcrição · blog"]
    worker["Worker arq"] --> dom
    dom --> gw["Gateway de LLM"] --> claude["Claude"]
    dom --> pg[("PostgreSQL")]
    gw -->|"registra toda chamada"| pg
    dom --> whisper["Whisper<br/>GPU local"]
```

> **O código decide o fluxo. O LLM faz tarefas pontuais e bem delimitadas.**

Cada vez que o modelo errou, o conserto foi mover a decisão para o código:

| o modelo… | o conserto |
|---|---|
| citou tecnologia que eu não uso | lista branca do meu perfil; o que não está nela sai e é contado |
| escreveu o currículo em 3ª pessoa | conversor de conjugação determinístico |
| destacou um fato que a aula não disse | o destaque é conferido contra a transcrição e marcado |
| quebrou o JSON com LaTeX (`\rightarrow`) | parser que reconhece o comando LaTeX pelo nome |

O desenho completo, com o caminho de uma requisição de ponta a ponta, está em
[docs/arquitetura.md](docs/arquitetura.md).

## Onde olhar

| competência | no código |
|---|---|
| **LLM em produção** | [`gateway.py`](app/core/llm/gateway.py): roteamento por tarefa, retry com novo pedido, circuit breaker, registro de toda chamada |
| **Conferir a saída do modelo** | [`verificacao.py`](app/dominios/candidatura/curriculo/verificacao.py) e [`json_extract.py`](app/core/llm/json_extract.py) |
| **Transcrição na GPU** | [`gravacao.py`](app/dominios/transcricao/gravacao.py): transcreve e reescreve com a gravação ainda rodando |
| **API assíncrona** | [`main.py`](app/api/main.py) e [`session.py`](app/core/db/session.py): nenhuma conexão fica presa esperando o LLM |
| **Regra pura e testável** | [`agendamento.py`](app/dominios/estudo/agendamento.py): toda a repetição espaçada sem banco nem relógio |
| **Front-end** | [`web/src`](web/src): Next.js App Router, TypeScript estrito |
| **Testes e CI** | [`tests/ui`](tests/ui): navegador de verdade para o defeito que teste unitário não vê, e [`ci.yml`](.github/workflows/ci.yml) |
| **Privacidade num repo público** | [`.githooks/pre-commit`](.githooks/pre-commit): barra segredo e dado pessoal antes do commit |

## Decisões e o que elas custam

- **Um gateway para todo LLM.** Trocar de modelo é configuração, mas ele é ponto único de
  falha. [ADR 0001](docs/adr/0001-gateway-unico-de-llm.md)
- **Do LLM local para o Claude.** A qualidade subiu; o texto passou a sair da máquina.
  [ADR 0002](docs/adr/0002-sair-do-llm-local.md)
- **Claude pelo CLI, sem chave de API.** Não há segredo para vazar nem conta por token, mas
  só serve a um usuário. [ADR 0003](docs/adr/0003-claude-pelo-cli-sem-chave.md)
- **Testes de navegador.** 375 testes estavam verdes enquanto a página apagava o que eu
  digitava. [ADR 0005](docs/adr/0005-testes-de-navegador.md)
- **O CRM não alcança LLM nenhum.** Ele guarda dado de terceiros, e o gateway recusa. O
  módulo é experimental. [ADR 0006](docs/adr/0006-comercial-bloqueado-para-o-llm.md)

## Números

<!-- numeros -->
| | |
|---|---|
| **1.449 testes** + **35 de navegador** | todos rodam no CI a cada PR |
| **25.709 linhas** de Python | 159 arquivos em `app/` |
| **14.692 linhas** de TypeScript | 21 telas |
| **40 tabelas** | 23 migrations escritas à mão |
| **1.725 questões de estudo** | de provas e inéditas, acervo público em `data/estudo/` |
<!-- /numeros -->

Contados por [`scripts/numeros.py`](scripts/numeros.py).

## Rodar com os seus dados

```bash
cp .env.example .env                  # preencha ADMIN_EMAIL e ADMIN_SENHA_INICIAL
python3.12 -m venv .venv && source .venv/bin/activate    # ou 3.13
pip install -e ".[dev]"
npm ci --prefix web
docker compose up -d --wait db redis
alembic upgrade head
python scripts/seed_admin.py
claude                                # uma vez, para fazer login
./scripts/copiloto.sh up              # painel em http://localhost:3010
```

Para transcrever, instale também o `ffmpeg` e `pip install -e ".[transcricao]"`. Com placa
NVIDIA, use `".[transcricao,transcricao-gpu]"`; sem ela, o Whisper roda na CPU.

Perfil, currículos e transcrições ficam em `~/.local/share/copiloto`, fora do repositório.

## Saiba mais

[Arquitetura](docs/arquitetura.md) · [Decisões](docs/adr/README.md) ·
[Contribuir e rodar os testes](CONTRIBUTING.md)

## Licença

O código é [MIT](LICENSE). As questões de prova em `data/estudo/` são das bancas que as
escreveram e não entram nela.

---

Feito por **Pablo Miguel Dias Ortiz**, AI Engineer · [pabloortiz.dev](https://pabloortiz.dev)
