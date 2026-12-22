export type CampoFormulario = {
  id: string;
  rotulo: string;
  tipo: string;
  opcoes: string[];
  obrigatorio: boolean;
  atual: string;
  chave: string;
  valor: string;
  situacao: "pronto" | "perguntar" | "confirmar" | "diferente" | "preenchido" | "falhou";
  origem: string;
};

export type EstadoFormulario = {
  aberto: boolean;
  fase:
    | "fechado" | "abrindo" | "login" | "lendo" | "preenchendo"
    | "esperando" | "parado" | "liberar" | "erro";
  aviso: string;
  url: string;
  /** Site para onde a página foi e que ainda não liberei. */
  pedir_site: string;
  pausado: boolean;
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
