/** O painel na metade esquerda da tela; o navegador da vaga abre na direita. */
export function abrirPainel(alvo: { vaga: string } | { plataforma: string }) {
  const [chave, id] = Object.entries(alvo)[0];
  const largura = Math.floor(screen.availWidth / 2);
  window.open(
    `/candidaturas/preencher?${chave}=${id}`,
    "copiloto-formulario",
    `popup,left=0,top=0,width=${largura},height=${screen.availHeight}`,
  );
}
