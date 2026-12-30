# Arquitetura

O Copiloto roda na máquina de uma pessoa: um front Next.js, uma API FastAPI, um
worker e um Postgres. A regra que organiza o resto é uma só: **o código decide o
fluxo, o LLM faz tarefas pontuais**. O porquê das escolhas maiores está nos
[ADRs](adr/README.md); aqui está como as peças se encaixam.

## Visão geral

```mermaid
flowchart TB
    nav([Navegador]) --> web["Front Next.js<br/>web/ · :3010"]
    web -->|"/api/* na mesma origem"| api["API FastAPI<br/>app/api · :8010"]

    subgraph dominios["app/dominios"]
        direction LR
        cand[candidatura]
        est[estudo]
        trans[transcricao]
        blog[blog]
        com["comercial<br/>(experimental)"]
    end

    api --> dominios
    worker["Worker arq<br/>app/worker"] --> cand

    subgraph core["app/core"]
        direction LR
        gw["Gateway de LLM"]
        db["Banco e<br/>observabilidade"]
        auth["Login, sessão<br/>e CSRF"]
    end

    dominios --> gw
    dominios --> db
    api --> auth
    auth --> db
    gw -->|"uma linha por chamada"| db

    db --> pg[("Postgres<br/>:5434")]
    worker --> redis[("Redis<br/>:6380")]
    gw --> claude["Claude<br/>claude -p"]
    gw -.->|"LIVRE_AGENTES"| livre["FreeLLMAPI"]
    trans --> whisper["Whisper<br/>GPU local"]
    trans --> vault["Vault do Obsidian"]
```

## As peças

| peça | o que faz |
|---|---|
| `web/` | Telas. Não guarda regra de negócio: chama a API e mostra. |
| `app/api/` | Monta a aplicação, confere o CSRF e junta as rotas. As rotas de cada domínio ficam no próprio domínio. |
| `app/dominios/` | Um pacote por assunto, com rotas, serviços, tabelas e regras. |
| `app/core/` | O que todos usam: configuração, banco, login, gateway de LLM. |
| `app/worker/` | Trabalho agendado: ler e-mails de candidatura, cadastrar certificados, marcar vagas sem retorno. |
| `alembic/` | Migrations do banco. |

Duas fronteiras valem para todo o código:

- **Um domínio não importa outro.** O que dois precisam vai para `app/core/`.
- **`app/core/` não importa domínio nenhum.** A dependência só aponta para baixo.

O Redis serve ao worker, como fila e sinal de vida. A API só o consulta para mostrar no
painel se o worker está de pé.

## O caminho de uma requisição

O caso mais completo é gerar um currículo para uma vaga já analisada:

```mermaid
sequenceDiagram
    actor U as Navegador
    participant W as Next.js
    participant A as API
    participant S as candidatura
    participant G as Gateway
    participant C as Claude
    participant P as Postgres

    U->>W: POST /api/vagas/{id}/curriculo
    W->>A: repassa, com o cookie
    A->>A: confere o CSRF
    A->>P: confere a sessão
    A->>S: gerar_curriculo(vaga_id)
    S->>P: lê a vaga e o Perfil Mestre
    Note over S,P: a conexão é devolvida antes de esperar o LLM
    loop resumo e competências, depois experiências e projetos
        S->>G: gerar(tarefa, agente, schema)
        G->>C: claude -p
        C-->>G: JSON
        G->>P: registra a chamada
        G-->>S: JSON validado
    end
    S->>S: retira o que não está no perfil
    S->>S: monta o PDF
    S->>P: grava o currículo e o evento
    S-->>A: currículo, itens retirados e avisos
    A-->>U: 200
```

O que esse caminho mostra:

1. **O modelo entra duas vezes, e nunca decide o próximo passo.** A ordem está em
   `app/dominios/candidatura/servico.py`.
2. **A resposta do modelo é conferida por código.** Tecnologia que não está no
   perfil sai do texto e é contada (`curriculo/verificacao.py`).
3. **Falha do modelo não derruba o documento.** A seção cai para o texto do perfil.
4. **Nenhuma conexão fica presa esperando o LLM.** Rota rápida recebe a sessão do
   banco pronta; fluxo que espera abre sessões curtas (`app/core/db/session.py`).
5. **Nada é enviado.** O currículo para num editor, e quem envia é a pessoa.

## O que foge desse caminho

**Transcrição.** A gravação dura uma aula inteira, então não cabe numa requisição.
A API guarda o estado em memória, o front consulta o andamento, e os blocos vão
para o LLM enquanto o áudio ainda está entrando. O custo: **reiniciar a API no meio
perde a gravação em curso**, e só pode existir um processo da API.
A nota sai como estudo ou como projeto (objetivo, requisitos, passo a passo). A de projeto
vai sempre para `Pessoal/Projeto`, que o `.gitignore` do vault deixa fora do GitHub.

**Preencher candidatura.** A vaga abre numa janela que a pessoa vê, e o estado também
fica na memória da API: **reiniciá-la fecha a aba**. O pacote
`app/dominios/candidatura/preenchimento/` separa o que cada campo pede (`regras.py`), o
que escrever nele (`formulario.py`, `respostas.py`) e o navegador (`leitura.py`,
`escrita.py`, `cadastro.py`). Site com jeito próprio ganha um arquivo em `sites/`, em vez
de mais um caso no leitor geral. Entrar na conta e enviar são sempre da pessoa, e o
Copiloto para quando ela mexe na página.

**Blog.** Publicar cria um branch e um PR no repositório do blog, num `git worktree`
temporário. O merge é um segundo clique, liberado só com o CI verde.

**Comercial.** Os agentes que dependem de LLM estão bloqueados no gateway, porque
leem dados de terceiros ([ADR 0006](adr/0006-comercial-bloqueado-para-o-llm.md)).

## Onde ficam os dados

| dado | lugar | no git? |
|---|---|---|
| Vagas, estudo, posts, leads, sessões e chamadas de LLM | Postgres | não |
| Perfil, currículos, certificados e transcrições | pasta `DADOS` (padrão `~/.local/share/copiloto`) | não |
| Notas de aula | vault do Obsidian | fora deste repositório |
| Acervo de questões e glossário | `data/` | sim |
| Dados fictícios da demonstração | `exemplos/` | sim |

O repositório é público, então o sistema se recusa a subir se `DADOS` apontar para
dentro dele. `scripts/comercial/backup.sh` copia o banco e essa pasta num arquivo
criptografado.

**O que sai para um LLM:** o texto de cada pedido e o PDF de um certificado novo, que
vão para o Claude. Nos agentes de `LIVRE_AGENTES`, o texto vai antes aos serviços
gratuitos. O áudio não sai.
