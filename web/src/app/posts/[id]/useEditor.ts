/** O estado do editor e tudo que ele pede ao servidor. As telas só desenham. */

import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { api } from "@/lib/api";
import { useAvisos } from "@/lib/avisos";
import type {
  Abertura,
  PostDetalhe,
  SituacaoGeracao,
  SituacaoPr,
  TrechoFonte,
  VersaoPost,
  VocabularioBlog,
} from "@/lib/tipos";

import { type Form, type Mudar, diferenca, doPost, envolver } from "./form";

const MS_AUTOSAVE = 1500;
// De quanto em quanto tempo a tela pergunta ao GitHub como vão os checks.
// 15 s porque o CI do blog leva ~2 min: mais rápido que isso é gastar chamada
// de API para ver a mesma bolinha amarela.
const MS_CHECKS = 15000;

export function useEditor(id: string) {
  const [post, setPost] = useState<PostDetalhe | null>(null);
  const [form, setForm] = useState<Form | null>(null);
  const [vocab, setVocab] = useState<VocabularioBlog | null>(null);
  const [versoes, setVersoes] = useState<VersaoPost[]>([]);
  const [previa, setPrevia] = useState<string | null>(null);
  const [erro, setErro] = useState<string | null>(null);
  const [salvando, setSalvando] = useState(false);
  const [montandoPrevia, setMontandoPrevia] = useState(false);
  const [pr, setPr] = useState<SituacaoPr | null>(null);
  const [publicando, setPublicando] = useState(false);
  const [gerar, setGerar] = useState<SituacaoGeracao | null>(null);
  const [gerando, setGerando] = useState<"rascunho" | "linkedin" | null>(null);
  const [pendentes, setPendentes] = useState<string[]>([]);
  const [aberturas, setAberturas] = useState<Abertura[]>([]);
  const [motivoAbertura, setMotivoAbertura] = useState("");
  const [fonte, setFonte] = useState<TrechoFonte[] | null>(null);
  const corpoRef = useRef<HTMLTextAreaElement>(null);
  const { aviso, ok, falhou, fechar } = useAvisos();

  const carregar = useCallback(
    (): Promise<void> =>
      api
        .post(id)
        .then((p) => {
          setPost(p);
          // O form só é semeado uma vez: recarregar em cima do que eu estou
          // digitando apagaria o que eu ainda não salvei.
          setForm((f) => f ?? doPost(p));
        })
        .catch((e: Error) => setErro(String(e.message ?? e))),
    [id],
  );

  useEffect(() => {
    void carregar();
    api.vocabularioBlog().then(setVocab).catch(() => {});
    api.versoesPost(id).then(setVersoes).catch(() => {});
    api.situacaoGeracao().then(setGerar).catch(() => {});
  }, [carregar, id]);

  const verPr = useCallback(
    (): Promise<void> =>
      api
        .situacaoPrPost(id)
        .then(setPr)
        .catch(() => {}),
    [id],
  );

  // Enquanto houver PR aberto, a tela acompanha os checks sozinha. Sem PR, não
  // há o que perguntar — e o `post.pr_numero` evita a chamada inútil.
  useEffect(() => {
    if (!post?.pr_numero) return;
    void verPr();
    if (!post.pr_aberto) return;
    const t = setInterval(() => void verPr(), MS_CHECKS);
    return () => clearInterval(t);
  }, [post?.pr_numero, post?.pr_aberto, verPr]);

  /**
   * Salva o diff. Recebe `form` e `post` por parâmetro, e não de um ref: o
   * React 19 proíbe escrever ref no render, e passar o valor deixa explícito
   * que o que se salva é o estado daquele instante.
   */
  const salvar = useCallback(
    async (f: Form, p: PostDetalhe): Promise<PostDetalhe | null> => {
      const campos = diferenca(f, p);
      if (Object.keys(campos).length === 0) return p;
      setSalvando(true);
      try {
        const novo = await api.salvarPost(id, campos);
        setPost(novo);
        if ("corpo" in campos) api.versoesPost(id).then(setVersoes).catch(() => {});
        return novo;
      } catch (e) {
        falhou("Não consegui salvar", e);
        return null;
      } finally {
        setSalvando(false);
      }
    },
    [id, falhou],
  );

  // Autosave: um timer por edição, reiniciado a cada tecla.
  useEffect(() => {
    if (!form || !post) return;
    if (Object.keys(diferenca(form, post)).length === 0) return;
    const t = setTimeout(() => void salvar(form, post), MS_AUTOSAVE);
    return () => clearTimeout(t);
  }, [form, post, salvar]);

  const sujo = useMemo(
    () => (form && post ? Object.keys(diferenca(form, post)).length > 0 : false),
    [form, post],
  );

  // Ctrl+S salva agora. O autosave já cobre, mas dedo treinado aperta de
  // qualquer jeito — e o browser abrindo "salvar página" no meio de um post é
  // interrupção gratuita.
  useEffect(() => {
    const atalho = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") {
        e.preventDefault();
        if (form && post) void salvar(form, post);
      }
    };
    window.addEventListener("keydown", atalho);
    return () => window.removeEventListener("keydown", atalho);
  }, [form, post, salvar]);

  const mudar: Mudar = (campo, valor) => {
    if (form) setForm({ ...form, [campo]: valor });
  };

  const marcarPronto = async (f: Form, p: PostDetalhe) => {
    await salvar(f, p);
    try {
      setPost(await api.estadoPost(id, "pronto"));
      ok("Pronto para exportar");
    } catch (e) {
      // O 409 traz a lista do que falta — é a mensagem mais útil da tela.
      falhou("Ainda não está pronto", e);
    }
  };

  const mudarEstado = async (estado: string) => {
    try {
      setPost(await api.estadoPost(id, estado));
      ok(`Agora é ${estado}`);
    } catch (e) {
      falhou("Não consegui mudar o estado", e);
    }
  };

  /**
   * Abre a aba **antes** do await.
   *
   * `window.open` depois de uma requisição perde o gesto do usuário e cai no
   * bloqueador de pop-up do Chrome. Abrir primeiro e só então apontar a aba
   * para a URL mantém a abertura dentro do clique.
   */
  const verComoFica = async (f: Form, p: PostDetalhe) => {
    await salvar(f, p);
    const aba = window.open("", "_blank");
    setMontandoPrevia(true);
    try {
      const r = await api.previaNoSitePost(id);
      if (aba) aba.location.href = r.url;
      if (r.aviso) falhou(r.aviso);
      else ok("Prévia montada no blog — o arquivo entrou como rascunho");
      await carregar();
    } catch (e) {
      aba?.close();
      // O gerador do blog reprova por frontmatter ou pelo linter de
      // privacidade, e a mensagem dele é a parte útil.
      falhou("A prévia não passou no gerador do blog", e);
    } finally {
      setMontandoPrevia(false);
    }
  };

  const abrirPr = async (f: Form, p: PostDetalhe) => {
    await salvar(f, p);
    setPublicando(true);
    try {
      const r = await api.abrirPrPost(id);
      ok(`PR #${r.pr_numero} aberto — o CI leva uns minutos`);
      await carregar();
      await verPr();
    } catch (e) {
      falhou("Não consegui abrir o PR", e);
    } finally {
      setPublicando(false);
    }
  };

  const publicar = async () => {
    setPublicando(true);
    try {
      const r = await api.publicarPost(id);
      // O deploy é do Workers Builds, que escuta a main: leva alguns minutos
      // e não passa por aqui. Por isso a mensagem fala em "a caminho".
      ok(`Mergeado. O post vai ao ar em ${r.url} assim que a Cloudflare buildar`);
      await carregar();
      await verPr();
    } catch (e) {
      falhou("Não consegui concluir", e);
    } finally {
      setPublicando(false);
    }
  };

  const exportar = async (f: Form, p: PostDetalhe) => {
    await salvar(f, p);
    try {
      const r = await api.exportarPost(id);
      ok(`Escrito em ${r.caminho} — falta o commit no repo do blog`);
      await carregar();
    } catch (e) {
      falhou("Não consegui exportar", e);
    }
  };

  /**
   * Gerar escreve no corpo. Se já houver texto, pergunto antes — a versão atual
   * fica guardada de qualquer jeito, mas "sumiu o que eu escrevi" é o susto que
   * o aviso evita.
   */
  const gerarRascunho = async (f: Form, p: PostDetalhe) => {
    if (
      f.corpo.trim() &&
      !window.confirm(
        "O corpo atual vai para o histórico de versões e o rascunho gerado entra no lugar. Seguir?",
      )
    )
      return;
    await salvar(f, p);
    setGerando("rascunho");
    try {
      const r = await api.gerarRascunho(id);
      const novo = await api.post(id);
      setPost(novo);
      setForm(doPost(novo));
      setPendentes(r.pendentes);
      api.versoesPost(id).then(setVersoes).catch(() => {});
      api.situacaoGeracao().then(setGerar).catch(() => {});
      ok(
        `Rascunho em ${r.rodadas} rodada(s), ${r.palavras} palavras` +
          (r.faltas.length ? ` — ${r.faltas.length} {{FALTA}} para você` : ""),
      );
    } catch (e) {
      falhou("Não consegui gerar o rascunho", e);
    } finally {
      setGerando(null);
    }
  };

  const gerarLinkedin = async (f: Form, p: PostDetalhe) => {
    await salvar(f, p);
    setGerando("linkedin");
    setAberturas([]);
    try {
      const r = await api.gerarLinkedin(id);
      const novo = await api.post(id);
      setPost(novo);
      setForm({ ...f, linkedin_texto: novo.linkedin_texto ?? "", linkedin_em: novo.linkedin_em ?? "" });
      // Só depois do texto: um clique antes disso seria desfeito pelo `setForm`.
      setAberturas(r.aberturas);
      setMotivoAbertura(r.motivo);
      api.situacaoGeracao().then(setGerar).catch(() => {});
      if (r.pendentes.length) falhou(`Gerado, mas revise: ${r.pendentes.join("; ")}`);
      else ok("Texto do LinkedIn pronto — edite à vontade");
    } catch (e) {
      falhou("Não consegui gerar o LinkedIn", e);
    } finally {
      setGerando(null);
    }
  };

  /** A abertura é o primeiro parágrafo: troca só ele, o resto do texto fica. */
  const trocarAbertura = (texto: string, abertura: string) => {
    const [, ...resto] = texto.split(/\n\s*\n/);
    mudar("linkedin_texto", [abertura, ...resto].join("\n\n"));
  };

  const copiarLinkedin = async (texto: string) => {
    try {
      await navigator.clipboard.writeText(texto);
      ok("Copiado. Cole no LinkedIn e marque como postado");
    } catch (e) {
      falhou("O navegador não deixou copiar", e);
    }
  };

  const marcarPostado = async () => {
    try {
      setPost(await api.linkedinPostado(id));
      ok("Marcado. O painel para de cobrar este");
    } catch (e) {
      falhou("Não consegui marcar", e);
    }
  };

  /** Seleciona o `{{FALTA}}` de número `i` no texto, para eu digitar por cima. */
  const irParaFalta = (i: number) => {
    const el = corpoRef.current;
    if (!el) return;
    const re = /\{\{\s*FALTA\s*:[^}]*\}\}/g;
    let m: RegExpExecArray | null = null;
    for (let k = 0; k <= i; k++) m = re.exec(el.value);
    if (!m) return;
    el.focus();
    el.setSelectionRange(m.index, m.index + m[0].length);
    // Rola até a seleção: o textarea não faz isso sozinho com setSelectionRange.
    const linha = el.value.slice(0, m.index).split("\n").length;
    el.scrollTop = Math.max(0, (linha - 4) * 23);
  };

  /** Ctrl+B, Ctrl+I, Ctrl+K e Ctrl+E no corpo — markdown visível, sem WYSIWYG. */
  const atalhoNoCorpo = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (!(e.ctrlKey || e.metaKey) || !form) return;
    const mapa: Record<string, [string, string, string]> = {
      b: ["**", "**", "negrito"],
      i: ["_", "_", "itálico"],
      e: ["`", "`", "codigo"],
      k: ["[", "](https://)", "texto do link"],
    };
    const regra = mapa[e.key.toLowerCase()];
    if (!regra) return;
    e.preventDefault();
    const el = e.currentTarget;
    const r = envolver(el, ...regra);
    setForm({ ...form, corpo: r.texto });
    requestAnimationFrame(() => el.setSelectionRange(r.ini, r.fim));
  };

  const verFonte = () => {
    if (fonte !== null) return;
    api
      .fontePost(id)
      .then(setFonte)
      .catch((e) => setFonte([{ rotulo: "erro", texto: String(e.message ?? e) }]));
  };

  const verMdx = () => {
    api
      .previaPost(id)
      .then((r) => setPrevia(r.mdx))
      .catch((e) => falhou("Não consegui montar a prévia", e));
  };

  return {
    post,
    form,
    vocab,
    versoes,
    previa,
    setPrevia,
    erro,
    salvando,
    montandoPrevia,
    pr,
    publicando,
    gerar,
    gerando,
    pendentes,
    aberturas,
    motivoAbertura,
    fonte,
    corpoRef,
    aviso,
    fechar,
    sujo,
    salvar,
    mudar,
    marcarPronto,
    mudarEstado,
    verComoFica,
    abrirPr,
    publicar,
    exportar,
    gerarRascunho,
    gerarLinkedin,
    trocarAbertura,
    copiarLinkedin,
    marcarPostado,
    irParaFalta,
    atalhoNoCorpo,
    verFonte,
    verMdx,
  };
}
