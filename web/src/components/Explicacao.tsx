import type { ReactNode } from "react";

import { Enunciado, TextoMarcado } from "@/components/Enunciado";

/**
 * A explicação de uma questão, dividida em seções para ser estudada.
 *
 * O texto vem com títulos `### Entenda`, `### Exemplo`, `### Pegadinha`,
 * `### Para lembrar`; o que vem antes do primeiro é a resposta direta. A
 * explicação antiga ou escrita à mão, sem título nenhum, sai como texto comum.
 */
type Secao = { titulo: string | null; linhas: string[] };

function emSecoes(texto: string): Secao[] {
  const secoes: Secao[] = [{ titulo: null, linhas: [] }];
  let codigo = false;
  for (const linha of texto.split("\n")) {
    if (linha.trim().startsWith("```")) codigo = !codigo;
    const t = codigo ? null : linha.match(/^###\s+(.+)$/);
    if (t) secoes.push({ titulo: t[1].trim(), linhas: [] });
    else secoes[secoes.length - 1].linhas.push(linha);
  }
  return secoes.filter((s) => s.titulo || s.linhas.some((l) => l.trim()));
}

const ITEM = /^\s*(?:[-•]|\d+[.)])\s+/;

/** Lista e bloco de código são daqui; parágrafo e tabela, do `Enunciado`. */
function Corpo({ linhas }: { linhas: string[] }) {
  const saida: ReactNode[] = [];
  let i = 0;
  while (i < linhas.length) {
    const inicio = i;
    if (linhas[i].trim().startsWith("```")) {
      i++;
      while (i < linhas.length && !linhas[i].trim().startsWith("```")) i++;
      saida.push(
        <pre
          key={inicio}
          className="m-0 overflow-x-auto rounded-[8px] border border-divider bg-[color-mix(in_srgb,black_25%,transparent)] p-[14px] font-mono text-[13px] leading-[1.6]"
        >
          {linhas.slice(inicio + 1, i).join("\n")}
        </pre>,
      );
      i++;
    } else if (ITEM.test(linhas[i])) {
      while (i < linhas.length && ITEM.test(linhas[i])) i++;
      const numerada = /^\s*\d/.test(linhas[inicio]);
      const Lista = numerada ? "ol" : "ul";
      saida.push(
        <Lista
          key={inicio}
          className={`m-0 flex flex-col gap-2 pl-[22px] marker:text-accent-400 ${numerada ? "list-decimal" : "list-disc"}`}
        >
          {linhas.slice(inicio, i).map((l, n) => (
            <li key={n} className="pl-1">
              <TextoMarcado texto={l.replace(ITEM, "")} />
            </li>
          ))}
        </Lista>,
      );
    } else {
      while (
        i < linhas.length &&
        !ITEM.test(linhas[i]) &&
        !linhas[i].trim().startsWith("```")
      )
        i++;
      const texto = linhas.slice(inicio, i).join("\n").trim();
      if (texto) saida.push(<Enunciado key={inicio} texto={texto} />);
    }
  }
  return <div className="flex flex-col gap-3">{saida}</div>;
}

const CAIXA: Record<string, string> = {
  exemplo: "rounded-[8px] bg-[color-mix(in_srgb,var(--color-text)_4%,transparent)] p-4",
  pegadinha:
    "rounded-r-[8px] border-l-[3px] border-[#d9a84e] bg-[color-mix(in_srgb,#d9a84e_9%,transparent)] px-4 py-3",
  "para lembrar":
    "rounded-r-[8px] border-l-[3px] border-accent bg-[color-mix(in_srgb,var(--color-accent)_11%,transparent)] px-4 py-3",
};

export function Explicacao({ texto }: { texto: string }) {
  const secoes = emSecoes(texto);
  const dividida = secoes.some((s) => s.titulo);
  return (
    <div className="flex flex-col gap-5 text-[15.5px] leading-[1.65] text-[color-mix(in_srgb,var(--color-text)_88%,transparent)]">
      {secoes.map((s, n) =>
        s.titulo ? (
          <section key={n} className={CAIXA[s.titulo.toLowerCase()] ?? ""}>
            <h3
              className={`m-0 mb-2 text-[13px] font-semibold ${s.titulo.toLowerCase() === "pegadinha" ? "text-[#e3bd76]" : "text-accent-300"}`}
            >
              {s.titulo}
            </h3>
            <Corpo linhas={s.linhas} />
          </section>
        ) : (
          <div key={n} className={dividida ? "text-[17px] leading-[1.55] text-text" : ""}>
            <Corpo linhas={s.linhas} />
          </div>
        ),
      )}
    </div>
  );
}
