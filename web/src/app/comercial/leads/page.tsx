import { redirect } from "next/navigation";

// A lista de leads é a tela Negócios (kanban e lista). A página de um lead
// (`/comercial/leads/[id]`) é a página completa do negócio, com o Pesquisador e
// o Redator.
export default function Leads() {
  redirect("/comercial/negocios");
}
