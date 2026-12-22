"use client";

import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { api, ApiErro } from "@/lib/api";

import { Icone } from "./icones";
import { Sidebar } from "./Sidebar";

/** Só no `copiloto.sh demo`, que liga a variável. No login, diz como entrar. */
function FaixaDemo({ login = false }: { login?: boolean }) {
  if (process.env.NEXT_PUBLIC_MODO_DEMO !== "1") return null;
  return (
    <p role="note" className="border-b border-divider px-3 py-1.5 text-center text-[13px]">
      <strong>Modo demo.</strong> Pessoas, empresas e respostas são fictícias.
      {login && " Entre com ana@exemplo.com.br e a senha demo-do-copiloto."}
    </p>
  );
}

/**
 * O casco: sidebar + conteúdo, e o portão de autenticação.
 *
 * A verificação acontece **aqui**, uma vez, e não em cada página. Sem isso,
 * cada tela teria que decidir sozinha o que fazer com um 401 — e a primeira
 * que esquecesse mostraria uma tela vazia sem dizer por quê.
 */
export function Shell({ children }: { children: React.ReactNode }) {
  const rota = usePathname();
  const router = useRouter();
  const [sessao, setSessao] = useState<"checando" | "dentro" | "fora">(
    "checando",
  );

  // Só vale no celular: no computador o menu está sempre na tela.
  const [menu, setMenu] = useState(false);

  useEffect(() => {
    if (!menu) return;
    const tecla = (e: KeyboardEvent) => e.key === "Escape" && setMenu(false);
    document.addEventListener("keydown", tecla);
    return () => document.removeEventListener("keydown", tecla);
  }, [menu]);

  const ehLogin = rota === "/login";

  // `data-pronto` marca a hidratação. Existe para a suíte de navegador: até o
  // React assumir os campos controlados, preencher um input escreve no DOM e o
  // primeiro render apaga — o teste digitava a senha e a tela continuava vazia,
  // sem erro nenhum para explicar. `networkidle` não cobre isso, porque a rede
  // termina antes da hidratação.
  useEffect(() => {
    document.documentElement.dataset.pronto = "1";
  }, []);
  // Derivado, não guardado: `/login` não precisa de sessão, e escrever isso
  // com um setState dentro do efeito é o que dispara render em cascata.
  const estado = ehLogin ? "fora" : sessao;

  useEffect(() => {
    if (ehLogin) return;
    api
      .eu()
      .then(() => setSessao("dentro"))
      .catch((e) => {
        setSessao("fora");
        if (e instanceof ApiErro && e.status === 401) router.replace("/login");
      });
  }, [ehLogin, router]);

  if (ehLogin)
    return (
      <>
        <FaixaDemo login />
        <main className="ground min-h-screen">{children}</main>
      </>
    );

  if (estado !== "dentro") {
    return (
      <main className="ground grid min-h-screen place-items-center">
        <p className="text-[13px] text-neutral-500">
          {estado === "checando" ? "verificando a sessão…" : "redirecionando…"}
        </p>
      </main>
    );
  }

  return (
    <div className="ground min-h-screen md:flex">
      <header className="sticky top-0 z-30 flex items-center gap-2 border-b border-divider bg-bg px-3 py-2 md:hidden">
        <button
          type="button"
          className="btn btn-icon"
          aria-label="Abrir o menu"
          aria-expanded={menu}
          onClick={() => setMenu(true)}
        >
          <Icone nome="menu" tamanho={20} />
        </button>
        <span className="font-heading text-[16px] font-medium">Copiloto</span>
      </header>
      {menu && (
        <button
          type="button"
          aria-label="Fechar o menu"
          className="fixed inset-0 z-40 cursor-default border-0 bg-black/55 md:hidden"
          onClick={() => setMenu(false)}
        />
      )}
      <Sidebar aberta={menu} onFechar={() => setMenu(false)} />
      <main className="min-w-0 flex-1">
        <FaixaDemo />
        {children}
      </main>
    </div>
  );
}
