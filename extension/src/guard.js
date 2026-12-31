// Interaction guard for suspicious pages (roadmap batch G). The page stays open; Jam asks once more at the
// moment the user is about to type a password or card number, send a form or open a LINE add-friend link,
// and shows a notice after a wallet address is copied. The user can always continue: it warns, never blocks.
// Injected as a classic script (scripting.executeScript files) into the extension's isolated world, so the
// page cannot read or call it; respond.js then calls jamGuard.install(view). Nothing here uses the network:
// a copied text is checked by the extension's own background (respond.js copyCheck) and never leaves the device.

(() => {
  if (globalThis.jamGuard) return;

  const LINE_HOSTS = { "line.me": /^\/(R\/)?ti\/p\/./i, "lin.ee": /^\/./ };
  const CARD_AUTOCOMPLETE = /\bcc-(number|csc)\b/i;
  const CARD_NAME = /card.?(no|num)|cc.?(no|num)|\bcvv|\bcvc|信用卡|卡號/i;
  const ONE_TOKEN = /^[0-9A-Za-z]{26,90}$/;

  /** An add-friend link: line.me/ti/p/…, line.me/R/ti/p/…, lin.ee/… or line://ti/p/…. */
  function isLineInvite(href) {
    let url;
    try { url = new URL(href); } catch { return false; }
    if (url.protocol === "line:") return /^\/\/ti\/p\/./i.test(url.href.slice(5));
    const path = LINE_HOSTS[url.hostname.toLowerCase()];
    return Boolean(path) && /^https?:$/.test(url.protocol) && path.test(url.pathname);
  }

  /** A card number or security code field, by its autocomplete hint or its name. */
  function isCardField({ autocomplete = "", name = "", id = "", placeholder = "" }) {
    return CARD_AUTOCOMPLETE.test(autocomplete) || CARD_NAME.test(`${name} ${id} ${placeholder}`);
  }

  /** 15 or 16 digits (spaces and dashes allowed) that pass the Luhn check: most cards, and not the
   * shorter Luhn-valid prefixes met while a card number is still being typed. */
  function isCardNumber(value) {
    const digits = String(value).replace(/[\s-]/g, "");
    if (!/^\d{15,16}$/.test(digits)) return false;
    const sum = [...digits].reverse().reduce((total, d, i) => {
      const n = Number(d) * (i % 2 ? 2 : 1);
      return total + (n > 9 ? n - 9 : n);
    }, 0);
    return sum % 10 === 0;
  }

  /** Worth asking the background about: one letters-and-digits token of an address's length. */
  const mayBeAddress = (text) => ONE_TOKEN.test(text);

  /** What a copy took: the selected part of a focused text field (getSelection misses it in Firefox and for
   * hidden copy fields), else the page selection. A password field is never read. */
  function copiedText(active, selection) {
    const field = /^(INPUT|TEXTAREA)$/.test(active?.tagName ?? "") && typeof active.selectionStart === "number";
    if (field) return active.type === "password" ? "" : String(active.value).slice(active.selectionStart, active.selectionEnd).trim();
    return String(selection ?? "").trim();
  }


  const STYLE = `
    :host { all: initial; }
    dialog { max-width: min(30rem, calc(100vw - 2rem)); padding: 1.25rem 1.4rem; border: 0; border-top: 4px solid #B26A00;
      border-radius: 10px; background: #FFF4E0; color: #3D2600; box-shadow: 0 24px 60px -20px rgba(0,0,0,.55);
      font: 400 15px/1.5 "Helvetica Neue", "Segoe UI", system-ui, sans-serif; }
    dialog::backdrop { background: rgba(30,18,0,.45); }
    h2 { margin: 0 0 .4rem; font-size: 17px; font-weight: 650; } p { margin: 0 0 1rem; }
    .row { display: flex; flex-wrap: wrap; align-items: center; gap: .6rem 1rem; }
    a { color: #6B3F00; text-underline-offset: 3px; margin-right: auto; }
    button { border-radius: 999px; padding: .55rem 1.1rem; font: 600 14px/1 "Helvetica Neue", "Segoe UI", system-ui, sans-serif; cursor: pointer; }
    .back { border: 0; background: #3D2600; color: #FFF4E0; } .on { border: 1px solid #B26A00; background: transparent; color: #6B3F00; }
    a:focus-visible, button:focus-visible { outline: 2px solid #B26A00; outline-offset: 3px; }
    @media (prefers-color-scheme: dark) { dialog { background: #2B1D06; color: #FFE2B0; } a, .on { color: #FFC266; }
      .back { background: #FFE2B0; color: #2B1D06; } }`;

  const make = (tag, props = {}) => Object.assign(document.createElement(tag), props);

  // The text comes in view.guard, in the browser's language (respond.js bannerView).
  function buttons(kind, text, close) {
    const back = make("button", { type: "button", className: "back", textContent: kind === "wallet" ? text.ok : text.goBack, autofocus: true });
    back.addEventListener("click", () => close(""));
    if (kind === "wallet") return [back];
    const on = make("button", { type: "button", className: "on", textContent: text.continueAnyway });
    on.addEventListener("click", () => close("continue"));
    return [back, on];
  }

  function buildDialog(kind, view, close) {
    const text = view.guard;
    const [title, body] = text[kind];
    const dialog = make("dialog");
    dialog.setAttribute("aria-labelledby", "t");
    const row = make("div", { className: "row" });
    const seeWhy = view.resultUrl ? [make("a", { textContent: text.seeWhy, href: view.resultUrl, target: "_blank", rel: "noopener noreferrer" })] : [];
    row.append(...seeWhy, ...buttons(kind, text, close));
    dialog.append(make("h2", { id: "t", textContent: title }), make("p", { textContent: body }), row);
    return dialog;
  }

  /** Shows the dialog and returns its host element; inline !important keeps page CSS from hiding it. */
  function showDialog(kind, view, done) {
    const host = make("div", { id: "jam-guard", lang: view.lang });
    host.style.setProperty("display", "block", "important");
    host.style.setProperty("visibility", "visible", "important");
    const root = host.attachShadow({ mode: "closed" });
    const dialog = buildDialog(kind, view, (value) => dialog.close(value));
    dialog.addEventListener("close", () => { host.remove(); done(dialog.returnValue === "continue"); });
    root.append(make("style", { textContent: STYLE }), dialog);
    document.documentElement.append(host);
    dialog.showModal();
    return host;
  }

  /** Shows the question for `kind`; resolves true when the user chose to continue. One dialog at a time:
   * the same kind shares the open dialog's answer, another kind gets null (not shown, not continued).
   * A dialog the page removed never fires close, so it is dropped (answer null) at the next question. */
  function createAsk(view) {
    let open = null;
    const finish = (entry, ok) => { if (open === entry) { open = null; entry.resolve(ok); } };
    return (kind) => {
      if (open && !open.host.isConnected) finish(open, null);
      if (open) return open.kind === kind ? open.answer : null;
      const entry = { kind };
      entry.answer = new Promise((resolve) => { entry.resolve = resolve; });
      open = entry;
      entry.host = showDialog(kind, view, (ok) => finish(entry, ok));
      return entry.answer;
    };
  }

  function fieldKind(el) {
    if (el?.tagName !== "INPUT") return null;
    if (el.type === "password") return "password";
    const attrs = { autocomplete: el.autocomplete, name: el.name, id: el.id, placeholder: el.placeholder };
    return isCardField(attrs) ? "card" : null;
  }

  // The installed guard's copy check, for clipboard events under any name a later injection brings.
  let onCopied = null;
  function listenForCopies(name) {
    if (name) document.addEventListener(name, (e) => onCopied?.(e.detail), true);
  }

  function install(view) {
    if (location.hostname !== view.host) return;
    listenForCopies(view.copyEvent); // also when already on: the page hook now announces under this name
    if (globalThis.jamGuardOn) return;
    globalThis.jamGuardOn = true;
    const confirmed = new Set();
    const askOnce = createAsk(view);
    // The wallet notice has nothing to continue: once shown, it is not shown again on this page.
    const ask = (kind) => (askOnce(kind) ?? Promise.resolve(null))
      .then((ok) => { if (ok || (ok === false && kind === "wallet")) confirmed.add(kind); return Boolean(ok); });
    const hold = (event) => { event.preventDefault(); event.stopImmediatePropagation(); };

    // `busy` stops a page that refocuses the field in its blur handler from looping through here.
    let busy = false;
    function guardField(el, kind) {
      if (!kind || confirmed.has(kind) || busy) return;
      busy = true;
      try { el.blur(); } finally { busy = false; }
      ask(kind).then((ok) => ok && el.focus());
    }

    /** requestSubmit runs the page's own checks; a page that broke it still gets the form sent as chosen. */
    function sendForm(form, submitter) {
      try { form.requestSubmit(submitter ?? undefined); } catch { HTMLFormElement.prototype.submit.call(form); }
    }

    // Someone who already chose to continue with a password or card on this page is not asked again to send it.
    function onSubmit(event) {
      if (["submit", "password", "card"].some((k) => confirmed.has(k))) return;
      hold(event);
      const { target: form, submitter } = event;
      ask("submit").then((ok) => ok && sendForm(form, submitter));
    }

    function onClick(event) {
      const link = event.target?.closest?.("a[href]");
      if (!link || confirmed.has("line") || !isLineInvite(link.href)) return;
      hold(event);
      ask("line").then((ok) => ok && link.click());
    }

    // Copies from the page selection, a text field, or a page's "Copy" button (hookClipboard's event).
    function checkCopied(raw) {
      const text = typeof raw === "string" ? raw.trim() : "";
      if (confirmed.has("wallet") || !mayBeAddress(text)) return;
      Promise.resolve().then(() => chrome.runtime.sendMessage({ type: "jam-copy-check", text }))
        .then((answer) => answer?.wallet && ask("wallet")).catch(() => {});
    }

    const onInput = (e) => e.target?.tagName === "INPUT" && isCardNumber(e.target.value) && guardField(e.target, "card");
    addEventListener("focusin", (e) => guardField(e.target, fieldKind(e.target)), true);
    addEventListener("input", onInput, true);
    addEventListener("submit", onSubmit, true);
    addEventListener("click", onClick, true);
    addEventListener("auxclick", onClick, true);
    addEventListener("copy", () => checkCopied(copiedText(document.activeElement, getSelection())), true);
    onCopied = checkCopied;
    // A field focused before the guard started (autofocus, or a click during the check) fires no focusin.
    guardField(document.activeElement, fieldKind(document.activeElement));
  }

  globalThis.jamGuard = { isLineInvite, isCardField, isCardNumber, mayBeAddress, copiedText, install };
})();
