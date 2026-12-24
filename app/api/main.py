"""App FastAPI do Copiloto.

Junta as rotas de cada domínio. Sem agendador aqui dentro: trabalho de fundo é
do worker `arq`, em outro processo. Visão geral: docs/arquitetura.md.
"""
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from app.api.routers import observabilidade as observabilidade_router
from app.api.routers import painel as painel_router
from app.core.auth import api as auth_router
from app.core.auth.cookie import cookie_name
from app.core.auth.csrf import valido as csrf_valido
from app.core.config import BASE_DIR, settings
from app.core.db.session import dispose_engine
from app.core.logger import get_logger
from app.dominios.blog import api as blog_router
from app.dominios.candidatura import api as candidatura_router
from app.dominios.candidatura import api_formulario as formulario_router
from app.dominios.candidatura import api_linkedin as linkedin_router
from app.dominios.candidatura.preenchimento import navegador
from app.dominios.comercial import api as comercial_router
from app.dominios.comercial import api_bot as comercial_bot_router
from app.dominios.estudo import api as estudo_router
from app.dominios.estudo import api_simulado as simulado_router
from app.dominios.estudo import api_simulado_edital as simulado_edital_router
from app.dominios.estudo.modelos.questao import IMAGENS_DIR
from app.dominios.transcricao import api as transcricao_router

logger = get_logger()


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Copiloto subindo...")
    yield
    await navegador.fechar()
    await dispose_engine()
    logger.info("Copiloto encerrando.")


app = FastAPI(
    title="Copiloto",
    description="Assistente pessoal autônomo, local-first.",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

_METODOS_MUTACAO = {"POST", "PUT", "PATCH", "DELETE"}
# O login estabelece uma sessão nova; exigir CSRF nele trava a re-autenticação
# quando o browser ainda carrega um cookie de sessão velho.
_CSRF_ISENTAS = {"/api/auth/login"}


@app.middleware("http")
async def csrf_middleware(request: Request, call_next):
    """Exige CSRF só quando a mutação vem autenticada por cookie de sessão.

    Requests sem cookie de sessão (clientes de API, webhooks com secret próprio)
    passam direto — não há o que forjar via browser.
    """
    if (
        request.method in _METODOS_MUTACAO
        and request.url.path not in _CSRF_ISENTAS
        and request.cookies.get(cookie_name())
        and not csrf_valido(request)
    ):
        return JSONResponse(
            status_code=403, content={"detail": "CSRF token inválido ou ausente."}
        )
    return await call_next(request)


@app.get("/api/health", tags=["meta"])
async def health() -> dict:
    return {"status": "ok", "service": "copiloto"}


app.include_router(auth_router.router)
app.include_router(observabilidade_router.router)
app.include_router(estudo_router.router)
app.include_router(simulado_router.router)
app.include_router(simulado_edital_router.router)
app.include_router(blog_router.router)
app.include_router(candidatura_router.router)
app.include_router(linkedin_router.router)
app.include_router(formulario_router.router)
app.include_router(painel_router.router)
app.include_router(transcricao_router.router)
app.include_router(comercial_router.router)
app.include_router(comercial_bot_router.router)

# ── As imagens das questões ───────────────────────────────────────────────
#
# Questão de prova vem com figura: topologia de rede, diagrama UML, árvore
# binária. O acervo guarda o **nome do arquivo** e os bytes moram ao lado do
# JSON que os cita, em `data/estudo/imagens/` — versionados junto, porque link
# de PDF de prefeitura morre em um ano, e questão que depende da internet para
# ser lida é questão que some na véspera da prova.
#
# O prefixo é `/api/...` de propósito, e não algo como `/media`: o front chama
# tudo por `/api/*` e o `next.config.ts` reescreve só esse caminho para cá.
# Pendurar as imagens fora dele obrigaria a inventar uma segunda regra de proxy
# e a discutir CORS por causa de uma `<img>`.
#
# O mount não passa pelo `usuario_atual` — `StaticFiles` não aceita dependência
# de rota. É aceitável aqui: são figuras de prova pública, e o gabarito, a única
# coisa que a API esconde de propósito, não está dentro delas.
IMAGENS = BASE_DIR / IMAGENS_DIR
IMAGENS.mkdir(parents=True, exist_ok=True)
app.mount(
    "/api/estudo/imagens", StaticFiles(directory=IMAGENS), name="estudo-imagens"
)


# ── A raiz ────────────────────────────────────────────────────────────────
#
# O painel é o app Next.js de `web/` (docs/adr/0004-front-em-nextjs.md). A raiz
# leva até ele, para quem abre a porta da API. `307` e não `301`: o permanente
# fica no cache do navegador, e não daria para desfazer sem limpá-lo.
FRONT_URL = settings.front_url


@app.get("/", include_in_schema=False)
async def raiz() -> RedirectResponse:
    return RedirectResponse(FRONT_URL, status_code=307)
