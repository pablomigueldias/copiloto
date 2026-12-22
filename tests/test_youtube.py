"""Link do YouTube → nota. Sem rede: o `yt-dlp` é trocado na borda."""
from __future__ import annotations

import asyncio
import json

import pytest

from app.core.auth.csrf import csrf_cookie_name
from app.dominios.transcricao import gravacao, youtube
from app.dominios.transcricao import transcricao as tr

ID = "jNQXAC9IVRw"


@pytest.mark.parametrize("link", [
    f"https://www.youtube.com/watch?v={ID}&list=PL1&t=30",
    f"youtube.com/watch?v={ID}",
    f"https://youtu.be/{ID}?si=abc",
    f"https://m.youtube.com/shorts/{ID}",
    f"https://www.youtube.com/live/{ID}",
])
def test_extrai_o_id(link):
    assert youtube.extrair_id(link) == ID


@pytest.mark.parametrize("link", [
    "https://vimeo.com/123",
    f"https://youtube.com.mal.com/watch?v={ID}",
    f"https://mal.com/youtube.com/watch?v={ID}",
    f"file://youtube.com/watch?v={ID}",
    "http://127.0.0.1:8010/watch?v=" + ID,
    "https://youtube.com/watch?v=--exec=rm",
    "https://www.youtube.com/@canal",
    "",
])
def test_recusa_o_que_nao_e_video_do_youtube(link):
    with pytest.raises(youtube.YoutubeErro):
        youtube.extrair_id(link)


@pytest.mark.parametrize("info, esperado", [
    ({"subtitles": {"en": [], "pt-BR": []}}, ("pt-BR", False)),
    ({"language": "en", "subtitles": {"en": [], "pt": []}}, ("en", False)),
    ({"language": "pt", "automatic_captions": {"en": [], "pt": [], "pt-orig": []}},
     ("pt-orig", True)),
    ({"language": "en", "automatic_captions": {"pt": [], "en": []}}, ("en", True)),
    # Dublado pelo YouTube: a legenda da dublagem também se diz "-orig", e a "pt"
    # solta é tradução da tradução (`tlang`).
    ({"language": "pt-BR", "automatic_captions": {
        "pt": [{"url": "https://y/t?lang=en-US&tlang=pt"}], "en-US-orig": [], "pt-orig": []}},
     ("pt-orig", True)),
    ({"language": "pt-BR", "automatic_captions": {
        "pt": [{"url": "https://y/t?lang=en-US&tlang=pt"}], "en-US-orig": []}}, None),
    # Só há tradução de máquina do japonês: melhor o Whisper no áudio.
    ({"language": "ja", "automatic_captions": {"pt": [], "ja-orig": []}}, None),
    ({"subtitles": {"live_chat": []}}, None),
    ({}, None),
])
def test_escolhe_a_legenda(info, esperado):
    assert youtube.escolher_legenda(info) == esperado


def test_json3_vira_pedacos_de_20_segundos():
    bruto = json.dumps({"events": [
        {"tStartMs": 0},
        {"tStartMs": 1000, "segs": [{"utf8": ">> oi "}, {"utf8": "gente"}]},
        {"tStartMs": 2000, "aAppend": 1, "segs": [{"utf8": "\n"}]},
        {"tStartMs": 19000, "segs": [{"utf8": "[Música]"}]},
        {"tStartMs": 41000, "segs": [{"utf8": "um índice\nB-tree"}]},
    ]})
    assert youtube.ler_json3(bruto) == [(0, "oi gente"), (40, "um índice B-tree")]


# ── a sessão ──────────────────────────────────────────────────────


@pytest.fixture(autouse=True)
async def limpa(tmp_path, monkeypatch):
    await gravacao.descartar()
    monkeypatch.setattr(gravacao, "vault", lambda: tmp_path / "vault")
    monkeypatch.setattr(gravacao, "PASTA_BRUTOS", tmp_path / "brutos")
    monkeypatch.setattr(tr, "carregar_glossario", lambda *a, **k: {})
    (tmp_path / "vault").mkdir()
    yield
    await gravacao.descartar()


@pytest.fixture
async def logado(client, usuario):
    u, senha = usuario
    await client.post("/api/auth/login", json={"email": u.email, "senha": senha})
    return client


@pytest.fixture
def video(monkeypatch):
    v = youtube.Video(ID, "Índices no Postgres", "Canal", 600, "en", ("en", False))
    temas: list[str] = []

    async def consultar(_):
        return v

    async def legenda(*_):
        return [(i * 20, " ".join(["palavra"] * 100)) for i in range(8)]

    async def reescrever(texto, *, tema, **_):
        temas.append(tema)
        return texto

    async def catalogar(corpo, *, tema, **_):
        return tr.Nota(fichamento=tr.Fichamento(titulo=tema), corpo=corpo)

    monkeypatch.setattr(youtube, "consultar", consultar)
    monkeypatch.setattr(youtube, "baixar_legenda", legenda)
    monkeypatch.setattr(tr, "reescrever_um", reescrever)
    monkeypatch.setattr(tr, "catalogar", catalogar)
    return temas


def _post(cliente, caminho, corpo):
    return cliente.post(f"/api/transcricao/{caminho}", json=corpo,
                        headers={"X-CSRF-Token": cliente.cookies.get(csrf_cookie_name())})


async def test_do_link_a_nota_salva(logado, video, tmp_path):
    r = await _post(logado, "youtube", {"link": f"https://youtu.be/{ID}"})
    assert r.status_code == 200 and r.json()["estado"] == "processando"
    await asyncio.wait_for(gravacao._sessao.tarefa, 10)

    e = (await logado.get("/api/transcricao/estado")).json()
    assert e["estado"] == "revisar" and e["titulo"] == "Índices no Postgres"
    assert e["segundos"] == 600 and e["bloco"] == e["blocos"] == 2
    assert all("português" in t for t in video)          # vídeo em inglês

    destino = await gravacao.salvar(titulo="Índices", pasta="Estudos", tags=[])
    texto = destino.read_text()
    assert f'fonte: "https://www.youtube.com/watch?v={ID}"' in texto
    assert "duracao_min: 10" in texto
    assert not list((tmp_path / "brutos").iterdir())


async def test_sem_legenda_vai_pelo_audio(video, monkeypatch):
    async def sem(*_):
        raise youtube.YoutubeErro("429")

    async def audio(_, pasta, *, segundos):
        for i in range(2):
            (pasta / f"p{i:05d}.wav").write_bytes(b"x")

    ouvidos = []

    def whisper(caminho, idioma=None):
        ouvidos.append(idioma)
        return f"fala {caminho.name}"

    monkeypatch.setattr(youtube, "baixar_legenda", sem)
    monkeypatch.setattr(youtube, "baixar_audio", audio)
    monkeypatch.setattr(gravacao, "_transcrever", whisper)
    await gravacao.iniciar_youtube(f"https://youtu.be/{ID}")
    await asyncio.wait_for(gravacao._sessao.tarefa, 10)
    assert gravacao._sessao.estado == "revisar"
    assert [t.segundo for t in gravacao._sessao.trechos] == [0, 20]
    assert ouvidos == ["en", "en"]


async def test_falha_volta_a_ocioso_com_a_mensagem(video, monkeypatch):
    async def privado(_):
        raise youtube.YoutubeErro("Este vídeo é privado.")

    monkeypatch.setattr(youtube, "consultar", privado)
    await gravacao.iniciar_youtube(f"https://youtu.be/{ID}")
    pasta = gravacao._sessao.pasta_audio
    await asyncio.wait_for(gravacao._sessao.tarefa, 10)
    e = gravacao.estado()
    assert e["estado"] == "ocioso" and e["erro"] == "Este vídeo é privado."
    assert pasta is None or not pasta.exists()
    await gravacao.iniciar_youtube(f"https://youtu.be/{ID}")       # dá para tentar de novo


async def test_descartar_no_meio_nao_deixa_rastro(video, monkeypatch):
    parado = asyncio.Event()

    async def lento(_):
        parado.set()
        await asyncio.sleep(60)

    monkeypatch.setattr(youtube, "consultar", lento)
    await gravacao.iniciar_youtube(f"https://youtu.be/{ID}")
    await asyncio.wait_for(parado.wait(), 5)
    tarefa, pasta = gravacao._sessao.tarefa, gravacao._sessao.pasta_audio
    await gravacao.descartar()
    with pytest.raises(asyncio.CancelledError):
        await tarefa
    assert gravacao.estado()["estado"] == "ocioso" and not pasta.exists()


async def test_link_ruim_e_400_e_sessao_aberta_e_409(logado, video):
    assert (await _post(logado, "youtube", {"link": "https://vimeo.com/1"})).status_code == 400
    gravacao._sessao.estado = "gravando"
    r = await _post(logado, "youtube", {"link": f"https://youtu.be/{ID}"})
    assert r.status_code == 409


async def test_exige_sessao(client):
    r = await client.post("/api/transcricao/youtube", json={"link": f"https://youtu.be/{ID}"})
    assert r.status_code in (401, 403)
