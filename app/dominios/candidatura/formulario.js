// Lê os campos visíveis da página e marca cada um com `data-copiloto`.
() => {
  const limpo = (t) => (t || "").replace(/\s+/g, " ").trim().slice(0, 300);
  const texto = (id) =>
    limpo((id || "").split(/\s+/).map((i) => document.getElementById(i)?.innerText || "").join(" "));
  const visivel = (e) => {
    const r = e.getBoundingClientRect();
    // Um <select> transparente por cima de um desenho é a lista de verdade.
    return r.width > 1 && r.height > 1 &&
      e.checkVisibility({ opacityProperty: e.tagName !== "SELECT" && !["radio", "checkbox"].includes(e.type), visibilityProperty: true });
  };
  const legenda = (e) =>
    limpo(e.closest("fieldset")?.querySelector("legend")?.innerText) ||
    limpo(e.closest('[role="radiogroup"],[role="group"]')?.getAttribute("aria-label")) ||
    texto(e.closest('[role="radiogroup"],[role="group"]')?.getAttribute("aria-labelledby"));
  // Sem rótulo de verdade, o texto do bloco em volta, enquanto ele só tiver este
  // campo (ou este grupo de rádios). `fora` é o que já se sabe não ser a pergunta.
  const sobra = (linha, fora) =>
    !/^\d+\s*\/\s*\d+$/.test(linha) && // contador de letras: "0/5000"
    !fora.some((f) => f.includes(linha)) &&
    /[\p{L}\p{N}]/u.test(fora.filter(Boolean).reduce((t, f) => t.replaceAll(f, ""), linha));
  const emVolta = (e, fora = []) => {
    const meu = (x) => x === e || (e.type === "radio" && x.type === "radio" && x.name === e.name);
    for (let p = e.parentElement, i = 0; p && i < 9; p = p.parentElement, i++) {
      if (![...p.querySelectorAll("input:not([type=hidden]),textarea,select")].every(meu)) return "";
      const linhas = (p.innerText || "").split("\n").map(limpo).filter((l) => sobra(l, fora));
      if (linhas.length) return limpo(linhas.slice(0, 2).join(" "));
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
    limpo(e.getAttribute("aria-label"));
  const semRotulo = (e) => {
    if (e.tagName === "SELECT") return emVolta(e, [...e.options].map((o) => limpo(o.text)));
    return emVolta(e, [limpo(e.placeholder)]);
  };
  // O texto de exemplo vem depois: "000.000.000-00" não diz que o campo é o CPF.
  const base = (e) =>
    e.type === "file"
      ? limpo(`${emVolta(e, [proprio(e)])} ${proprio(e) || e.name}`)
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
  // "Selecione…" na lista é o mesmo que vazio.
  const escolhido = (t) => (/^(selecion|escolh|select|choose|-+$)/i.test(limpo(t)) ? "" : limpo(t));
  // A lista que o site desenha com botão ou caixa, em vez de um <select>.
  const LISTA = '[role="combobox"],[aria-haspopup="listbox"],[data-copiloto-lista]';
  // Caixa de marcar desenhada pelo site.
  const CAIXA = '[role="checkbox"],[role="switch"],[role="radio"]';
  // E a lista que não se declara: um "Selecione…" clicável, ou um campo que não deixa digitar.
  for (const e of document.querySelectorAll("div,span,button,p,a,input[readonly]")) {
    if (e.closest(`label:has(input,select),option,nav,${LISTA}`) || !visivel(e)) continue;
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
    const lista = e.matches(LISTA) && (e.tagName !== "INPUT" || e.readOnly) && e.tagName !== "SELECT";
    if (lista) {
      // A caixa que embrulha um campo de busca já entra pelo próprio campo.
      if (!visivel(e) || e.getAttribute("aria-disabled") === "true" || e.disabled) continue;
      if (e.querySelector("input:not([type=hidden]):not([aria-hidden=true]),select")) continue;
      const mostra = e.tagName === "INPUT" ? e.value : e.innerText;
      const meu = proprio(e).replace(limpo(mostra), "").trim() || emVolta(e, [limpo(mostra)]) || limpo(e.placeholder);
      campos.push({
        id: marca(e), rotulo: rotulo(e, meu),
        tipo: "lista", opcoes: [], obrigatorio: e.getAttribute("aria-required") === "true",
        atual: escolhido(mostra), secao: secao(e),
      });
      continue;
    }
    const tipo = e.tagName === "INPUT" ? e.type : e.tagName === "SELECT" ? "select" : "textarea";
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
    campos.push({
      id: marca(e),
      rotulo: tipo === "checkbox" && dono ? limpo(`${dono}: ${rotulo(e)}`) : rotulo(e),
      so_imagem: tipo === "file" && /^\s*(image\/|\.(png|jpe?g|webp))/i.test(e.accept) && !/pdf|doc/i.test(e.accept),
      tipo: tipo === "select" ? "select" : combo ? "combo" : tipo,
      opcoes:
        tipo === "select" ? [...e.options].filter((o) => o.value && !o.disabled && escolhido(o.text)).map((o) => limpo(o.text))
        : tipo === "checkbox" ? ["Sim", "Não"] : [],
      obrigatorio,
      exemplo: limpo(e.placeholder),
      so_ano: e.maxLength === 4,
      secao: secao(e),
      atual:
        tipo === "checkbox" ? (e.checked ? "Sim" : "")
        : tipo === "select" ? (e.value ? escolhido(e.selectedOptions[0]?.text) : "")
        : tipo === "file" ? limpo([...e.files].map((f) => f.name).join(", "))
        : (e.value ?? e.innerText ?? "").trim().slice(0, 5000),
    });
  }
  return { texto: document.body.innerText, campos, senha: [...document.querySelectorAll('input[type="password"]')].some(visivel) };
}
