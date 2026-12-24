export type CampoFormulario = {
  id: string;
  rotulo: string;
  tipo: string;
  opcoes: string[];
  obrigatorio: boolean;
  atual: string;
  chave: string;
  valor: string;
  situacao: "pronto" | "perguntar" | "conferir" | "diferente" | "preenchido" | "falhou";
  origem: string;
  /** O que a conferência automática estranhou na resposta escrita por mim. */
  avisos: string[];
};

export type EstadoFormulario = {
  aberto: boolean;
  fase:
    | "fechado" | "abrindo" | "login" | "lendo" | "preenchendo"
    | "esperando" | "sua_vez" | "parado" | "liberar" | "erro";
  aviso: string;
  url: string;
  /** Site para onde a página foi e que ainda não liberei. */
  pedir_site: string;
  pausado: boolean;
  /** O Claude está respondendo as perguntas abertas. */
  escrevendo: boolean;
  /** Quantos itens do meu perfil faltam, onde a página tem um "adicionar". */
  adicionar: Partial<Record<"curso" | "exp" | "form", number>>;
  vaga_id: string | null;
  plataforma_id: string | null;
  campos: CampoFormulario[];
};

export type Plataforma = {
  id: string;
  nome: string;
  link: string;
  atualizada_em: string | null;
  /** O meu perfil mudou depois da última atualização dela. */
  desatualizada: boolean;
};
