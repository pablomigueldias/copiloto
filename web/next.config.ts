import type { NextConfig } from "next";

/**
 * O front fala com o FastAPI pela **mesma origem**: o cookie de sessão é
 * httpOnly, e em origem cruzada exigiria HTTPS local
 * (docs/adr/0004-front-em-nextjs.md).
 *
 * `next dev` sobe na 3010 (fixada no `package.json`, para não brigar com o
 * blog, que também é Next).
 *
 * **8010, e não uma porta qualquer.** É a que `scripts/copiloto.sh` sobe, e tem
 * de ser o mesmo processo que está gravando: o estado da gravação mora na memória
 * dele (`app/dominios/transcricao/gravacao.py`), não no banco.
 *
 * `API_URL` sobrescreve quando a porta estiver ocupada.
 */
const API_URL = process.env.API_URL ?? "http://127.0.0.1:8010";

const nextConfig: NextConfig = {
  // Os testes de navegador sobem um `next dev` próprio, e o Next 16 recusa um
  // segundo servidor sobre o mesmo `.next`. Trocar o diretório de build isola
  // a suíte do servidor que eu deixo aberto enquanto trabalho.
  distDir: process.env.NEXT_DIST_DIR ?? ".next",

  // O `next dev` responde 403 aos próprios assets quando o Host não está aqui,
  // e o sintoma engana: a página abre, o JS não carrega, e o formulário volta a
  // submeter nativamente — a URL vira `/login?` e nada acontece. A suíte de
  // navegador acessa por `127.0.0.1`, que não é o mesmo host que `localhost`.
  allowedDevOrigins: ["127.0.0.1", "localhost"],

  // O projeto já tem CLAUDE.md na raiz; um segundo gerado aqui só duplica.
  agentRules: false,

  // O proxy de dev do Next desiste da resposta em **30 s** por padrão
  // (`proxy-request.js`: `proxyTimeout || 30000`) e derruba o socket. O
  // sintoma engana: o `next dev` loga `Failed to proxy ... ECONNRESET` como
  // se o backend tivesse caído, e no backend não aparece erro nenhum — o
  // cancelamento chega como desconexão do cliente e a corrotina só para.
  //
  // Rota que espera o LLM passa disso fácil: "analisar + gerar" leva mais de um
  // minuto, e o limite de uma chamada é `claude_timeout_s`. 10 min cobrem a
  // cadeia (extrair + classificar + redigir) com folga: o proxy não deve ser o
  // mais impaciente da pilha.
  experimental: { proxyTimeout: 600_000 },

  async rewrites() {
    return [{ source: "/api/:path*", destination: `${API_URL}/api/:path*` }];
  },
};

export default nextConfig;
