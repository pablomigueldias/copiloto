// Lê os campos visíveis da página e marca cada um com `data-copiloto`.
() => {
  // A última vez em que o dono mexeu na página. Os meus cliques e teclas chegam iguais aos
  // dele: `__copilotoAgindo` diz que são meus. A rodinha eu nunca uso: é sempre dele.
  if (!window.__copilotoOuve) {
    window.__copilotoOuve = true;
    let antes = "";
    const mexeu = (e) => {
      if (e.type === "mousemove") {
        // O navegador repete o último movimento quando a página rola sob o mouse parado.
        const onde = `${e.screenX},${e.screenY}`, parado = !antes || onde === antes;
        antes = onde;
        if (parado) return;
      }
      if (!window.__copilotoAgindo || e.type === "wheel") window.__copilotoDono = Date.now();
    };
    for (const t of ["mousemove", "mousedown", "wheel", "keydown", "touchstart"])
      addEventListener(t, mexeu, { capture: true, passive: true });
  }
  const limpo = (t) => (t || "").replace(/\s+/g, " ").trim().slice(0, 300);
  const texto = (id) =>
    limpo((id || "").split(/\s+/).map((i) => document.getElementById(i)?.innerText || "").join(" "));
  const visivel = (e) => {
    const r = e.getBoundingClientRect();
    // Um <select> transparente por cima de um desenho é a lista de verdade.
    return r.width > 1 && r.height > 1 &&
      e.checkVisibility({ opacityProperty: e.tagName !== "SELECT" && !["radio", "checkbox"].includes(e.type), visibilityProperty: true });
  };
  // O que o site diz de errado sobre este anexo: perto dele, ou num aviso solto na página.
  const ERRO = '[id*="erro" i],[class*="erro" i],[class*="invalid" i],[role="alert"]';
  const erros = window.__copilotoErros = (e) => {
    let caixa = e;
    for (let p = e.parentElement, i = 0; p && p !== document.body && i < 6; p = p.parentElement, i++) {
      if ([...p.querySelectorAll("input:not([type=hidden]),textarea,select")].some((x) => x !== e)) break;
      caixa = p;
    }
    const textos = (onde, q) => [...onde.querySelectorAll(q)]
      .filter((x) => !x.contains(e) && !x.querySelector(q) && visivel(x)).map((x) => limpo(x.innerText)).filter((t) => /\p{L}{3}/u.test(t));
    const soltos = textos(document, '[role="alert"],[aria-live="assertive"],[class*="toast" i],[class*="snackbar" i]')
      .filter((t) => /arquivo|anexo|formato|tamanho|caracter|file|upload|size/i.test(t) &&
        /n[aã]o |inv[aá]lid|erro|falh|exced|m[aá]xim|limit|apenas|somente|only|must|too |fail/i.test(t));
    return [...new Set([...textos(caixa, ERRO), ...soltos])];
  };
  const legenda = (e) =>
    limpo(e.closest("fieldset")?.querySelector("legend")?.innerText) ||
    limpo(e.closest('[role="radiogroup"],[role="group"]')?.getAttribute("aria-label")) ||
    texto(e.closest('[role="radiogroup"],[role="group"]')?.getAttribute("aria-labelledby"));
  // Sem rótulo de verdade, o texto do bloco em volta, enquanto ele só tiver este
  // campo (ou este grupo de rádios). `fora` é o que já se sabe não ser a pergunta.
  const sobra = (linha, fora) =>
    !/^\d+\s*\/\s*\d+(\s+\p{L}+)?$/u.test(linha) && // contador: "0/5000", "0/3 Cargos"
    !/^[^?]{0,40}\d\s*(caracteres|characters)\b[^?]{0,15}$/i.test(linha) && // "Máx. 1000 caracteres"
    !fora.some((f) => f.includes(linha)) &&
    /[\p{L}\p{N}]/u.test(fora.filter(Boolean).reduce((t, f) => t.replaceAll(f, ""), linha));
  const emVolta = (e, fora = []) => {
    // Lista desenhada costuma ter dentro um campo invisível, só para o formulário.
    const meu = (x) => x === e || e.contains(x) || (e.type === "radio" && x.type === "radio" && x.name === e.name);
    for (let p = e.parentElement, i = 0; p && i < 9; p = p.parentElement, i++) {
      if (![...p.querySelectorAll("input:not([type=hidden]),textarea,select")].every(meu)) return "";
      const linhas = (p.innerText || "").split("\n").map(limpo).filter((l) => sobra(l, fora));
      // As opções da lista do site não fazem parte da pergunta.
      const botoes = new Set([...p.querySelectorAll('button,[role="option"]')].map((b) => limpo(b.innerText)));
      const pergunta = linhas.filter((l) => !botoes.has(l));
      if (linhas.length) return limpo((pergunta.length ? pergunta : linhas).slice(0, 2).join(" "));
    }
    return "";
  };
  // O texto do rótulo sem o do próprio campo: `<label>Estado <select>…` traria as opções.
  const doRotulo = (l) => {
    const copia = l.cloneNode(true);
    copia.querySelectorAll("select,textarea,input,script,style").forEach((x) => x.remove());
    return copia.textContent;
  };
  const proprio = (e) =>
    limpo([...(e.labels || [])].map(doRotulo).join(" ")) ||
    texto(e.getAttribute("aria-labelledby")) ||
    limpo(e.getAttribute("aria-label")).replace(/^dropdown select$/i, "");
  const semRotulo = (e) => {
    if (e.tagName === "SELECT") return emVolta(e, [...e.options].map((o) => limpo(o.text)));
    // O <label> que o site não ligou ao campo vale mais que o texto em volta, que
    // muda quando as escolhas viram etiquetas ali do lado.
    for (let p = e.parentElement, i = 0; p && i < 6; p = p.parentElement, i++) {
      if ([...p.querySelectorAll("input:not([type=hidden]),textarea,select")].some((x) => x !== e)) break;
      const l = [...p.querySelectorAll("label")].find((x) => !x.control && !x.htmlFor);
      if (l && limpo(l.innerText)) return limpo(l.innerText);
    }
    // As escolhas já feitas, ao lado de onde se digita, têm um "x" de tirar.
    const caixa = e.closest("[data-copiloto-escolhidos]") ||
      (e.parentElement?.querySelector('button [data-icon="cancel"],button[data-testid^="close"],button[aria-label^="Remov" i]') ? e.parentElement : null);
    const etiquetas = caixa?.innerText || "";
    return emVolta(e, [limpo(e.placeholder), ...etiquetas.split("\n").map(limpo), limpo(etiquetas)].filter(Boolean));
  };
  // O texto de exemplo vem depois: "000.000.000-00" não diz que o campo é o CPF.
  const VARIOS = /habilidades?\b|compet[eê]ncias|\bskills?\b|cargos de interesse|\bidiomas?\b|categoria.*\bcnh\b/i;
  const base = (e) =>
    e.type === "file"
      ? limpo(`${emVolta(e, [proprio(e), ...erros(e)])} ${proprio(e) || e.name}`)
      // Busca de habilidade: o texto em volta vira a lista de sugestões ao abrir.
      : e.tagName === "INPUT" && !proprio(e) && VARIOS.test(e.placeholder) ? limpo(e.placeholder)
      : proprio(e) || semRotulo(e) || limpo(e.placeholder) || limpo(e.name || e.id);
  // "Mês" e "Ano" sozinhos não dizem de quê: vale a linha de cima ("Data de início").
  const PEDACO = /^(m[eê]s|ano|month|year)\W*$/i;
  const rotulo = (e, meu = base(e)) => {
    if (!PEDACO.test(meu)) return meu;
    for (let p = e.parentElement, i = 0; p && i < 6; p = p.parentElement, i++) {
      const opcoes = [...p.querySelectorAll("option")].map((o) => limpo(o.text));
      const antes = (p.innerText || "").split("\n").map(limpo)
        .find((l) => l && !PEDACO.test(l) && !opcoes.includes(l) && !/^(selecion|escolh)/i.test(l));
      if (antes) return limpo(`${antes} ${meu}`);
    }
    return meu;
  };
  const perguntaDoGrupo = (e) => {
    const irmaos = [...document.querySelectorAll('input[type="radio"]')].filter((x) => x.name === e.name);
    return legenda(e) || emVolta(e, irmaos.flatMap((x) => [proprio(x), limpo(x.value)])) || limpo(e.name);
  };
  // Caixas soltas ("Sim", "LinkedIn"): sozinhas não dizem nada, e a pergunta é o texto acima delas.
  const perguntaDasCaixas = (e) => {
    for (let p = e.parentElement, i = 0; p && i < 8; p = p.parentElement, i++) {
      const todos = [...p.querySelectorAll("input:not([type=hidden]),textarea,select")];
      if (todos.some((x) => x.type !== "checkbox")) return null;
      if (todos.length < 2) continue;
      const opcoes = todos.map(proprio);
      if (!opcoes.some((o) => /^\p{L}+$/u.test(o))) return null; // opções que se explicam sozinhas (inHire)
      const linha = (p.innerText || "").split("\n").map(limpo).find((l) => sobra(l, opcoes));
      if (linha) return /\?|\*$/.test(linha) ? { linha, p } : null;
    }
    return null;
  };
  // "Selecione…" na lista é o mesmo que vazio.
  const escolhido = (t) => (/^(selecion|escolh|select|choose|informe\b|-+$)/i.test(limpo(t)) ? "" : limpo(t));
  // A lista que o site desenha com botão ou caixa, em vez de um <select>.
  const LISTA = '[role="combobox"],[aria-haspopup="listbox"],[data-copiloto-lista],.react-dropdown-select';
  // Caixa de marcar desenhada pelo site.
  const CAIXA = '[role="checkbox"],[role="switch"],[role="radio"]';
  // E a lista que não se declara: um "Selecione…" clicável, ou um campo que não deixa digitar.
  for (const e of document.querySelectorAll("div,span,button,p,a,input[readonly]")) {
    if (e.closest(`label:has(input,select),option,nav,${LISTA}`) || !visivel(e)) continue;
    // Link leva a outra página: clicar nele para "abrir a lista" tiraria o dono dali.
    if (e.closest("a[href]:not([href^='#']):not([href^='javascript'])")) continue;
    const mostra = limpo(e.tagName === "INPUT" ? e.value || e.placeholder : e.textContent);
    if (!/^(selecion|escolha\b|select\b|choose\b)/i.test(mostra) || mostra.length > 50) continue;
    if (/arquivo|file|foto|image|anex|upload|tudo|todos|all\b/i.test(mostra) || e.querySelector("input,select,textarea")) continue;
    if (getComputedStyle(e).cursor !== "pointer") continue;
    // O elemento clicável de fora, e não o texto dentro dele.
    let dono = e;
    while (dono.parentElement && limpo(dono.parentElement.textContent) === mostra &&
      getComputedStyle(dono.parentElement).cursor === "pointer") dono = dono.parentElement;
    // Um <select> de verdade ou um campo de busca ao lado já representa esta caixa.
    if (dono.parentElement?.querySelector(":scope > select, :scope > input:not([type=hidden]):not([readonly])")) continue;
    dono.dataset.copilotoLista = "1";
  }
  window.__copiloto ??= 0;
  const marca = (e) => (e.dataset.copiloto ??= String(++window.__copiloto));

  // O título da parte da página em que o campo está: "Nome do curso" em
  // "Certificações" não é a graduação.
  const secao = (e) => {
    for (let p = e.parentElement; p && p !== document.body; p = p.parentElement) {
      const t = [...p.querySelectorAll('h1,h2,h3,h4,h5,[role="heading"]')]
        .filter((h) => h.compareDocumentPosition(e) & Node.DOCUMENT_POSITION_FOLLOWING).pop();
      if (t) return limpo(t.textContent);
    }
    return "";
  };
  // Campo de várias escolhas: cada uma vira uma etiqueta ao lado de onde se digita.
  const contador = (e) => {
    for (let p = e.parentElement, i = 0; p && i < 6; p = p.parentElement, i++) {
      if ([...p.querySelectorAll("input:not([type=hidden]),textarea,select")].some((x) => x !== e)) return null;
      // "0/3 Cargos"; "0/300" sozinho é contador de letras.
      const m = [...p.querySelectorAll("span,p,div,small")].filter((x) => !x.children.length)
        .map((x) => limpo(x.textContent).match(/^(\d+)\s*\/\s*(\d{1,2})\s+\p{L}/u)).find(Boolean);
      if (m) return { feitas: +m[1], max: +m[2] };
    }
    return null;
  };
  const varios = (e, nome) => {
    if (e.tagName === "SELECT") return e.multiple ? { max: 0, atual: [...e.selectedOptions].map((o) => limpo(o.text)).join(" | ") } : null;
    const lista = document.getElementById(e.getAttribute("aria-controls") || "");
    const n = contador(e);
    if (!n && !VARIOS.test(nome) && lista?.getAttribute("aria-multiselectable") !== "true") return null;
    if (e.tagName !== "INPUT") return { max: n?.max || 0, atual: escolhido(e.innerText) };
    e.parentElement.dataset.copilotoEscolhidos = "1";
    // <label>Idioma <input></label>: o texto em volta é o próprio rótulo, não uma escolha.
    const emVoltaDele = e.parentElement.tagName === "LABEL" ? limpo(e.value) : limpo(e.parentElement.innerText);
    return { max: n?.max || 0, atual: emVoltaDele || (n?.feitas ? `${n.feitas} escolhidos` : "") };
  };
  // O "+" sem texto: vale pelo título da parte da página em que está.
  const MAIS = /(^|[-_ ])(add|plus|adicionar|incluir)([-_ ]|$)/i;
  const PARTES = [["curso", /certifica|cursos/i], ["form", /\bforma[cç]|acad[eê]mic|gradua/i], ["exp", /experi[eê]nc/i]];
  const adicionar = {};
  document.querySelectorAll("[data-copiloto-adicionar]").forEach((e) => e.removeAttribute("data-copiloto-adicionar"));
  for (const e of document.querySelectorAll('button,a,[role="button"],[onclick]')) {
    const t = limpo(e.innerText);
    if (t.length > 20 || !visivel(e) || e.disabled || e.type === "submit") continue;
    const sinais = [e, ...e.querySelectorAll("*")].flatMap((x) =>
      [x.getAttribute("aria-label"), x.getAttribute("title"), x.dataset.icon, x.dataset.testid, x.getAttribute("class")]);
    const desenho = [...e.querySelectorAll("path")].some((p) => /^M(19 13h-6v6|12 4(\.5)?v1[56]|12 5v14)/.test(p.getAttribute("d") || ""));
    if (!/^(\+|add|add_circle(_outline)?)$/.test(t) && (t || !(desenho || sinais.some((x) => MAIS.test(x || ""))))) continue;
    const onde = `${e.getAttribute("aria-label") || ""} ${e.title || ""}`;
    let parte = PARTES.find(([, r]) => r.test(onde))?.[0];
    for (let p = e.parentElement, i = 0; !parte && p && p !== document.body && i < 5; p = p.parentElement, i++) {
      const linha = (p.innerText || "").split("\n").map(limpo).find((l) => l.length > 3 && !/^add/.test(l));
      if (linha) { parte = linha.length < 80 ? PARTES.find(([, r]) => r.test(linha))?.[0] : null; break; }
    }
    if (parte && !adicionar[parte]) { adicionar[parte] = true; e.dataset.copilotoAdicionar = parte; }
  }
  const campos = [];
  const grupos = new Map();
  for (const e of document.querySelectorAll(`input,textarea,select,[contenteditable="true"],${LISTA},${CAIXA}`)) {
    if (e.matches(CAIXA) && e.tagName !== "INPUT") {
      if (!visivel(e) || e.getAttribute("aria-disabled") === "true" || e.disabled || e.querySelector("input:not([aria-hidden=true])")) continue;
      const marcada = e.getAttribute("aria-checked") === "true";
      const opcao = proprio(e) || limpo(e.innerText) || emVolta(e);
      const obrigatorio = e.getAttribute("aria-required") === "true";
      const grupo = e.getAttribute("role") === "radio" && e.closest('[role="radiogroup"]');
      if (!grupo) {
        const dono = legenda(e);
        campos.push({ id: marca(e), rotulo: dono ? limpo(`${dono}: ${opcao}`) : opcao, tipo: "checkbox",
          opcoes: ["Sim", "Não"], obrigatorio, secao: secao(e), atual: marcada ? "Sim" : "" });
        continue;
      }
      let g = grupos.get(grupo);
      if (!g) {
        g = { id: marca(e), rotulo: legenda(e) || emVolta(grupo, [...grupo.querySelectorAll('[role="radio"]')].map((x) => limpo(x.innerText))),
          tipo: "radio", opcoes: [], obrigatorio, atual: "", secao: secao(e) };
        grupos.set(grupo, g);
        campos.push(g);
      }
      e.dataset.copilotoGrupo = g.id;
      e.dataset.copilotoOpcao = opcao;
      g.opcoes.push(opcao);
      if (marcada) g.atual = opcao;
      continue;
    }
    // react-dropdown-select (inHire): a caixa é o campo; o que está dentro é dela.
    const pronta = e.closest(".react-dropdown-select");
    if (pronta && pronta !== e) continue;
    const lista = e.matches(LISTA) && (e.tagName !== "INPUT" || e.readOnly) && e.tagName !== "SELECT";
    if (lista) {
      // A caixa que embrulha um campo de busca já entra pelo próprio campo.
      if (!visivel(e) || e.getAttribute("aria-disabled") === "true" || e.disabled) continue;
      if (!pronta && e.querySelector("input:not([type=hidden]):not([aria-hidden=true]),select")) continue;
      const mostra = e.tagName === "INPUT" ? e.value : (e.querySelector(".react-dropdown-select-content") || e).innerText;
      // Só um desenho dentro: é a bandeira do país, ao lado do telefone.
      if (pronta && !limpo(mostra) && ![...e.querySelectorAll("input")].some(visivel)) continue;
      const meu = proprio(e).replace(limpo(mostra), "").trim() || emVolta(e, [limpo(mostra), ...(pronta ? e.innerText.split("\n").map(limpo) : [])]) || limpo(e.placeholder);
      campos.push({
        id: marca(e), rotulo: rotulo(e, meu),
        tipo: "lista", opcoes: [], obrigatorio: e.getAttribute("aria-required") === "true",
        atual: escolhido(mostra), secao: secao(e),
        ...((v) => v && { ...v, tipo: "varios" })(e.tagName === "INPUT" ? null : varios(e, meu)),
      });
      continue;
    }
    const tipo = e.tagName === "INPUT" ? e.type : e.tagName === "SELECT" ? "select" : "textarea";
    // Opção de uma lista aberta não é um campo.
    if (["radio", "checkbox"].includes(tipo) && e.closest('[role="option"],[role="listbox"]')) continue;
    if (["hidden", "submit", "button", "reset", "image", "search", "password"].includes(tipo)) continue;
    // Rádio, caixa e arquivo costumam ser escondidos atrás de um desenho.
    const disfarcado = ["radio", "checkbox"].includes(tipo) && [...(e.labels || [])].some(visivel);
    if (e.disabled || e.readOnly || (tipo !== "file" && !visivel(e) && !disfarcado)) continue;
    const obrigatorio = e.required || e.getAttribute("aria-required") === "true";
    if (tipo === "radio") {
      const nome = e.name || legenda(e);
      let g = grupos.get(nome);
      if (!g) {
        g = { id: marca(e), rotulo: perguntaDoGrupo(e), tipo, opcoes: [], obrigatorio, atual: "", secao: secao(e) };
        grupos.set(nome, g);
        campos.push(g);
      }
      const opcao = proprio(e) || limpo(e.value);
      e.dataset.copilotoGrupo = g.id;
      e.dataset.copilotoOpcao = opcao;
      g.opcoes.push(opcao);
      if (e.checked) g.atual = opcao;
      continue;
    }
    const combo = e.getAttribute("role") === "combobox" || e.getAttribute("aria-autocomplete") === "list";
    const dono = legenda(e);
    // O grupo inteiro é uma pergunta só: "Sim ou Não" para cada caixa não faz sentido.
    const caixas = tipo === "checkbox" && !dono && perguntaDasCaixas(e);
    if (caixas) {
      let g = grupos.get(caixas.p);
      if (!g) {
        g = { id: marca(e), rotulo: caixas.linha, tipo: "radio", caixas: true, opcoes: [], obrigatorio: /\*$/.test(caixas.linha), atual: "", secao: secao(e) };
        grupos.set(caixas.p, g);
        campos.push(g);
      }
      const opcao = proprio(e) || limpo(e.value);
      e.dataset.copilotoGrupo = g.id;
      e.dataset.copilotoOpcao = opcao;
      g.opcoes.push(opcao);
      if (!/^(sim|n[aã]o|yes|no)$/i.test(opcao)) g.tipo = "varios"; // só "Sim" e "Não": uma ou outra
      if (e.checked) g.atual = [g.atual, opcao].filter(Boolean).join(" | ");
      continue;
    }
    // O campo de celular que já nasce com "+55" está vazio.
    const soPais = tipo === "tel" && /^\+\s?55$/.test(e.value.trim()) ? "+55" : "";
    campos.push({
      id: marca(e),
      rotulo: tipo === "checkbox" && dono ? limpo(`${dono}: ${rotulo(e)}`) : rotulo(e),
      so_imagem: tipo === "file" && /^\s*(image\/|\.(png|jpe?g|webp))/i.test(e.accept) && !/pdf|doc/i.test(e.accept),
      tipo: tipo === "select" ? "select" : combo ? "combo" : tipo,
      opcoes:
        tipo === "select" ? [...e.options].filter((o) => o.value && !o.disabled && escolhido(o.text)).map((o) => limpo(o.text))
        : tipo === "checkbox" ? ["Sim", "Não"] : [],
      obrigatorio,
      exemplo: soPais || limpo(e.placeholder),
      so_ano: e.maxLength === 4,
      secao: secao(e),
      atual:
        tipo === "checkbox" ? (e.checked ? "Sim" : "")
        : tipo === "select" ? (e.value ? escolhido(e.selectedOptions[0]?.text) : "")
        : tipo === "file" ? ((t) => (t === e.dataset.copilotoRecusado ? "" : limpo(t)))([...e.files].map((f) => f.name).join(", "))
        : soPais ? ""
        : (e.value ?? e.innerText ?? "").trim().slice(0, 5000),
      ...((v) => v && { ...v, tipo: "varios" })(
        tipo === "select" || ["text", "search"].includes(tipo) ? varios(e, rotulo(e)) : null),
    });
  }
  // O botão que só cria o campo do arquivo ao clicar. Nunca o de enviar o formulário.
  // shortcut: só em página sem nenhum campo de arquivo; se um site misturar os dois, casar cada botão com o seu.
  const ANEXAR = /^\W*(anex|carreg|upload|selecion|escolh|procur|attach|choose|browse|select)\S*\s.*(curr[ií]culo|\bcv\b|resume|arquivo|file|documento|anexo|\bpdf\b|carta|certificado|diploma)/i;
  if (!document.querySelector('input[type="file"]'))
    for (const e of document.querySelectorAll('button,[role="button"],a:not([href]),a[href^="#"],a[href^="javascript"]')) {
      const t = limpo(e.innerText || e.getAttribute("aria-label"));
      if (!ANEXAR.test(t) || t.length > 60 || /\b(mais|more|drive|dropbox|linkedin|indeed|enviar)\b/i.test(t)) continue;
      if (!visivel(e) || e.disabled || e.getAttribute("aria-disabled") === "true" || (e.type === "submit" && e.form) || e.dataset.copiloto && campos.some((c) => c.id === e.dataset.copiloto)) continue;
      campos.push({ id: marca(e), rotulo: limpo(`${emVolta(e, [t, ...erros(e)])} ${t}`), tipo: "file", opcoes: [], obrigatorio: false, secao: secao(e), atual: "" });
    }
  return { texto: document.body.innerText, campos, adicionar: Object.keys(adicionar), senha: [...document.querySelectorAll('input[type="password"]')].some(visivel) };
}
