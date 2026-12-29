# Contribuir

O Copiloto é o sistema pessoal de uma pessoa só, aberto para leitura. Correção é
bem-vinda; para uma mudança grande, abra uma issue antes. Como o código se organiza está
em [`docs/arquitetura.md`](docs/arquitetura.md), e o porquê das decisões, em
[`docs/adr/`](docs/adr/README.md).

## Preparar

Precisa de Docker, Node e Python 3.12 ou 3.13. No Windows, prepare antes o WSL2
([passo a passo](README.pt-BR.md#no-windows)) e rode tudo no terminal do Ubuntu.

Para só ver o sistema funcionando, use `./scripts/copiloto.sh demo`, que instala tudo e
usa dados fictícios. Para mexer no código:

```bash
python3.12 -m venv .venv && source .venv/bin/activate    # ou: uv venv --seed --python 3.12 .venv
pip install -e ".[dev,ui]"
playwright install --with-deps chromium
npm ci --prefix web
docker compose up -d --wait db redis
git config core.hooksPath .githooks
```

No Ubuntu 26.04, o Playwright recusa a instalação; use
`PLAYWRIGHT_HOST_PLATFORM_OVERRIDE=ubuntu24.04-x64 playwright install chromium`.

O `git config` liga a **trava de privacidade**. O repositório é público e o sistema roda
com dados reais, então o commit é barrado se levar segredo, arquivo pessoal de `data/`,
um `.env` ou um termo da sua lista de proibidos. Ela precisa do
[gitleaks](https://github.com/gitleaks/gitleaks) no `PATH`. A lista fica fora do
repositório, em `~/.config/copiloto/proibidos.txt`, com um termo por linha (e-mail,
telefone, empresa onde você se candidatou).

Teste, exemplo e captura de tela usam sempre dado inventado.

## Testar

O CI roda estas quatro checagens em todo PR, e todas precisam passar:

| checagem | comando |
|---|---|
| Backend | `ruff check .` e `coverage run -m pytest && coverage report` |
| Front | em `web/`: `npx tsc --noEmit`, `npx eslint src` e `NEXT_DIST_DIR=.next-teste npx next build` |
| Navegador | `pytest -m ui` |
| Segredos | `gitleaks git --redact .` |

- Os testes recriam do zero o banco `copiloto_test`, no container `copiloto-db`. O banco
  `copiloto`, com os seus dados, não é tocado.
- A cobertura tem piso (`fail_under` no `pyproject.toml`), que só sobe.
- Duas suítes ao mesmo tempo precisam de bancos diferentes: aponte `TEST_DATABASE_URL`
  para um `copiloto_test_2`, que o `conftest.py` cria.
- `NEXT_DIST_DIR` evita que o build sobrescreva os arquivos do front que estiver no ar.
- Para rodar um pedaço: `pytest tests/test_llm_gateway.py`.
- Mudou uma tela? O teste vai em `tests/ui/` quando só o navegador mostra o defeito
  ([ADR 0005](docs/adr/0005-testes-de-navegador.md)).

## Enviar

1. Branch a partir da `main`, no formato `tipo/assunto`: `fix/fila-do-dia`.
2. Commit no formato `tipo(escopo): o que muda`, em português:
   `fix(transcricao): a pasta escolhida pelo modelo volta a valer`. Os tipos em uso são
   `feat`, `fix`, `refactor`, `test`, `docs`, `chore` e `ci`; o escopo é o domínio ou a
   parte do sistema.
3. Um PR por assunto, dizendo o que muda e como foi testado. A `main` só recebe PR com
   o CI verde e atualizado com ela, e o merge é squash: o título do PR vira o commit.

## Convenções do código

- Um domínio de `app/dominios/` não importa outro, e `app/core/` não importa domínio.
- Função com complexidade acima de 15 não passa no lint: divida por motivo, não por tamanho.
- Rota nova pede `UsuarioLogado`; `tests/test_rotas_protegidas.py` cobra.
- LLM só pelo gateway (`app/core/llm/gateway.py`), e a resposta dele é conferida por código.
- Mudou uma tabela? Escreva a migration em `alembic/versions/`.
- Comentário diz o porquê de hoje. História e alternativa descartada vão para um ADR.
