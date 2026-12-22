/** O formulário do editor: o que vem do post, o que mudou, e o atalho de markdown. */

import type { PostDetalhe } from "@/lib/tipos";

/** Envolve a seleção do textarea com `antes`/`depois` — o atalho de negrito etc. */
export function envolver(
  el: HTMLTextAreaElement,
  antes: string,
  depois: string,
  vazio: string,
): { texto: string; ini: number; fim: number } {
  const { selectionStart: a, selectionEnd: b, value } = el;
  const sel = value.slice(a, b) || vazio;
  const texto = value.slice(0, a) + antes + sel + depois + value.slice(b);
  return { texto, ini: a + antes.length, fim: a + antes.length + sel.length };
}

export type Form = {
  titulo: string;
  slug: string;
  descricao: string;
  pilar: string;
  tags: string[];
  corpo: string;
  notas: string;
  origem: Record<string, string>[];
  data_publicacao: string;
  linkedin_texto: string;
  linkedin_em: string;
};

export function doPost(p: PostDetalhe): Form {
  return {
    titulo: p.titulo,
    slug: p.slug ?? "",
    descricao: p.descricao ?? "",
    pilar: p.pilar ?? "",
    tags: p.tags,
    corpo: p.corpo,
    notas: p.notas ?? "",
    origem: p.origem,
    data_publicacao: p.data_publicacao ?? "",
    linkedin_texto: p.linkedin_texto ?? "",
    linkedin_em: p.linkedin_em ?? "",
  };
}

/** O que mudou em relação ao que o servidor tem. Vazio = nada para salvar. */
export function diferenca(form: Form, post: PostDetalhe): Record<string, unknown> {
  const base = doPost(post);
  const saida: Record<string, unknown> = {};
  for (const chave of Object.keys(form) as (keyof Form)[]) {
    const atual = form[chave];
    const antigo = base[chave];
    const mudou =
      typeof atual === "string"
        ? atual !== antigo
        : JSON.stringify(atual) !== JSON.stringify(antigo);
    if (mudou) {
      // String vazia em campo opcional é `null`, não "": o schema do blog
      // recusaria uma data vazia, e "" numa descrição mentiria sobre estar
      // preenchida.
      saida[chave] =
        typeof atual === "string" && atual.trim() === "" && chave !== "titulo"
          ? null
          : atual;
    }
  }
  return saida;
}

/** Troca um campo do formulário. */
export type Mudar = <K extends keyof Form>(campo: K, valor: Form[K]) => void;
