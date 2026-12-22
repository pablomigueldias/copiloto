# Copiloto: LLM agents for career, study and writing

[![CI](https://github.com/pablomigueldias/copiloto/actions/workflows/ci.yml/badge.svg)](https://github.com/pablomigueldias/copiloto/actions/workflows/ci.yml)
![Python 3.12](https://img.shields.io/badge/python-3.12-3776AB?logo=python&logoColor=white)
![Next.js 16](https://img.shields.io/badge/next.js-16-black?logo=nextdotjs)
[![MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

**[Leia em português](README.pt-BR.md)** · The code, the docs and the interface are in Portuguese.

A personal system I use every day. It runs on my own machine and it:

- **turns a pasted job post into an ATS-ready résumé** without making anything up: every
  technology it mentions is checked against my real profile;
- **turns a lecture into a study note** while I am still watching it, with speech-to-text
  on my own GPU;
- **brings exam questions back on the right day** with spaced repetition;
- **takes a blog post from draft to production**, with a pull request and a merge button
  that only lights up when CI is green;
- **tracks job applications** by reading the replies in my inbox and telling me what to do
  next.

## Try it

You need Docker, Node 20.9+ and Python 3.12 or 3.13 (or [uv](https://docs.astral.sh/uv/)).

```bash
git clone https://github.com/pablomigueldias/copiloto && cd copiloto
./scripts/copiloto.sh demo
```

Open **http://127.0.0.1:3020**. The script prints the login. The demo runs on a fictional
person and canned AI answers, so it needs no API key and no account. To stop it, run
`./scripts/copiloto.sh demo down`.

<details>
<summary><b>On Windows</b></summary>

It runs through WSL2, the Linux that ships with Windows.

1. In PowerShell **as administrator**, run `wsl --install -d Ubuntu-24.04` and restart if
   asked.
2. Install [Docker Desktop](https://docs.docker.com/desktop/setup/install/windows-install/)
   and turn on `Ubuntu-24.04` in *Settings → Resources → WSL integration*.
3. In the **Ubuntu** terminal:

```bash
sudo apt update && sudo apt install -y curl git libatomic1
curl -LsSf https://astral.sh/uv/install.sh | sh
curl -fsSL https://raw.githubusercontent.com/nvm-sh/nvm/v0.40.3/install.sh | bash
exec bash -l
nvm install --lts
```

4. Run `cd ~`, then the two commands from **Try it**. The app opens in your Windows browser.

</details>

## How it fits together

```mermaid
flowchart LR
    web["Next.js"] --> api["FastAPI"]
    api --> dom["Domains<br/>résumé · study · transcription · blog"]
    worker["arq worker"] --> dom
    dom --> gw["LLM gateway"] --> claude["Claude"]
    dom --> pg[("PostgreSQL")]
    gw -->|"logs every call"| pg
    dom --> whisper["Whisper<br/>local GPU"]
```

> **Code decides the flow. The LLM does small, well-defined tasks.**

Every time the model got something wrong, the fix was to move that decision into code:

| the model… | the fix |
|---|---|
| listed a technology I don't use | allowlist built from my profile; whatever is not there is removed and counted |
| wrote the résumé in the third person | deterministic verb converter |
| highlighted a fact the lecture never mentioned | highlights are checked against the transcript and flagged |
| broke the JSON with LaTeX (`\rightarrow`) | parser that recognizes LaTeX commands by name |

The full picture, with the path of one request end to end, is in
[docs/arquitetura.md](docs/arquitetura.md).

## Where to look

| skill | in the code |
|---|---|
| **LLMs in production** | [`gateway.py`](app/core/llm/gateway.py): routing by task, retry with re-prompt, circuit breaker, a log of every call |
| **Checking model output** | [`verificacao.py`](app/dominios/candidatura/curriculo/verificacao.py) and [`json_extract.py`](app/core/llm/json_extract.py) |
| **Speech-to-text on a GPU** | [`gravacao.py`](app/dominios/transcricao/gravacao.py): transcribes and rewrites while the recording is still running |
| **Async API** | [`main.py`](app/api/main.py) and [`session.py`](app/core/db/session.py): no database connection is held while waiting for the LLM |
| **Pure, testable logic** | [`agendamento.py`](app/dominios/estudo/agendamento.py): the whole spaced repetition schedule without a database or a clock |
| **Frontend** | [`web/src`](web/src): Next.js App Router, strict TypeScript |
| **Testing and CI** | [`tests/ui`](tests/ui): real-browser tests for bugs unit tests cannot see, and [`ci.yml`](.github/workflows/ci.yml) |
| **Privacy in a public repo** | [`.githooks/pre-commit`](.githooks/pre-commit): blocks secrets and personal data before the commit |

## Decisions and trade-offs

- **One gateway for every LLM call.** Swapping models is a config change, but the gateway is
  a single point of failure. [ADR 0001](docs/adr/0001-gateway-unico-de-llm.md)
- **From a local LLM to Claude.** Quality went up; the text now leaves the machine.
  [ADR 0002](docs/adr/0002-sair-do-llm-local.md)
- **Claude through its CLI, with no API key.** No secret to leak and no per-token bill, but
  it only fits a single-user system. [ADR 0003](docs/adr/0003-claude-pelo-cli-sem-chave.md)
- **Browser tests.** 375 tests were green while the page was erasing what I typed.
  [ADR 0005](docs/adr/0005-testes-de-navegador.md)
- **The CRM cannot reach an LLM.** It holds other people's data, so the gateway refuses it.
  That module is experimental. [ADR 0006](docs/adr/0006-comercial-bloqueado-para-o-llm.md)

## Numbers

<!-- numeros -->
| | |
|---|---|
| **1,449 tests** + **35 browser tests** | all run in CI on every PR |
| **25,709 lines** of Python | 159 files in `app/` |
| **14,692 lines** of TypeScript | 21 pages |
| **40 tables** | 23 hand-written migrations |
| **1,725 study questions** | past exams and original ones, public dataset in `data/estudo/` |
<!-- /numeros -->

Counted by [`scripts/numeros.py`](scripts/numeros.py).

## Learn more

[Architecture](docs/arquitetura.md) · [Decisions](docs/adr/README.md) ·
[Contributing and running the tests](CONTRIBUTING.md) ·
[Running it with your own data](README.pt-BR.md#rodar-com-os-seus-dados) (all in Portuguese)

## License

The code is [MIT](LICENSE). The past exam questions in `data/estudo/` belong to the boards
that wrote them and are not covered by it.

---

Built by **Pablo Miguel Dias Ortiz**, AI Engineer · [pabloortiz.dev](https://pabloortiz.dev)
