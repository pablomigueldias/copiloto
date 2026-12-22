/**
 * Só para a tela escolher o caminho e o rótulo do botão. Quem valida de verdade é
 * o servidor (`app/dominios/transcricao/youtube.py`).
 */
export const ehYoutube = (texto: string) =>
  /^(https?:\/\/)?((www|m|music)\.)?(youtube\.com\/|youtu\.be\/)\S+$/i.test(texto.trim());
