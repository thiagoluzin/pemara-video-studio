/* editor-ui.js — primitivos de UI compartilhados pelo editor.
 *
 *  - notify(message, options): pilha de toasts (ok/erro/info). Empilha no
 *    #toast do editor.html, com botao de fechar, pausa em hover e
 *    role="alert" apenas para erros. Cap em 4 visiveis; os mais antigos
 *    saem por idade.
 *  - showDialog(options): <dialog> nativo com foco preso, ESC, Enter,
 *    validacao (campo obrigatorio, confirmacao digitada). Resolve um
 *    Promise<{ok, values}>.
 *  - mountSkipLink(): link "Pular para o conteudo" no topo da pagina
 *    (visivel ao receber foco).
 *
 *  Exposto em window.MaestroEditorUI. Carregado antes do editor-suite.js
 *  para que notify() seja injetado na inicializacao do nucleo.
 */
(function () {
  "use strict";

  const TOAST_CAP = 4;
  const TOAST_DEFAULT_MS = 4200;

  // ---------------------------------------------------------------- toast
  function mountToast(host) {
    if (!host) return () => {};
    host.setAttribute("aria-live", "polite");
    host.setAttribute("aria-relevant", "additions");
    const live = [];

    function notify(message, options) {
      const opts = options || {};
      const text = String(message == null ? "" : message);
      if (!text) return;
      const tone = ["ok", "error", "info"].includes(opts.tone) ? opts.tone : "info";
      const sticky = Boolean(opts.sticky);
      const ms = Number.isFinite(opts.duration) ? Math.max(1200, opts.duration) : TOAST_DEFAULT_MS;

      const item = document.createElement("div");
      item.className = "toast-item";
      item.dataset.tone = tone;
      if (tone === "error") item.setAttribute("role", "alert");
      else item.setAttribute("role", "status");

      const body = document.createElement("span");
      body.className = "toast-body";
      body.textContent = text;
      item.appendChild(body);

      const close = document.createElement("button");
      close.type = "button";
      close.className = "toast-close";
      close.setAttribute("aria-label", "Fechar aviso");
      close.textContent = "×";
      item.appendChild(close);

      // Para interacao: o proprio item recebe pointer; o host mantem
      // pointer-events: none no CSS para nao bloquear cliques atras.
      item.style.pointerEvents = "auto";

      let timer = 0;
      let paused = false;
      let remaining = ms;

      function dismiss() {
        clearTimeout(timer);
        item.classList.add("toast-leaving");
        // Espera a animacao antes de remover; 220ms casa com o CSS.
        setTimeout(() => {
          const idx = live.indexOf(item);
          if (idx >= 0) live.splice(idx, 1);
          item.remove();
        }, 220);
      }
      function arm() {
        clearTimeout(timer);
        if (sticky) return;
        remaining = ms;
        timer = setTimeout(dismiss, remaining);
      }
      close.addEventListener("click", dismiss);
      item.addEventListener("mouseenter", () => { paused = true; clearTimeout(timer); });
      item.addEventListener("mouseleave", () => { paused = false; arm(); });
      item.addEventListener("focusin", () => { paused = true; clearTimeout(timer); });
      item.addEventListener("focusout", () => { paused = false; arm(); });

      host.appendChild(item);
      live.push(item);
      // Cap: se passar do limite, tira o mais antigo com animacao.
      while (live.length > TOAST_CAP) {
        const oldest = live.shift();
        oldest.classList.add("toast-leaving");
        setTimeout(() => oldest.remove(), 220);
      }
      // Forca reflow para o CSS animar a entrada (transition nao pega sem isso).
      void item.offsetWidth;
      item.classList.add("toast-enter");
      arm();
      return dismiss;
    }

    return notify;
  }

  // --------------------------------------------------------------- dialog
  // showDialog({
  //   title: string,
  //   message?: string,
  //   fields?: [{ id, label, type, value, placeholder, autocomplete, maxLength }],
  //   confirmLabel?: string,
  //   cancelLabel?: string,
  //   tone?: "default" | "danger",
  //   requireText?: string,            // texto que o usuario precisa digitar em um campo "confirm" para liberar
  //   confirmField?: string,           // id do campo a validar com requireText (padrao "confirm")
  //   busy?: boolean,                  // mostra estado ocupado no botao confirmar
  // }) -> Promise<{ok: boolean, values: Record<string,string>}>
  function mountDialog(root) {
    function build(options) {
      const opts = options || {};
      const tone = opts.tone === "danger" ? "danger" : "default";
      const overlay = document.createElement("div");
      overlay.className = "ui-dialog-overlay";
      overlay.dataset.tone = tone;

      const dialog = document.createElement("div");
      dialog.className = "ui-dialog";
      dialog.setAttribute("role", "dialog");
      dialog.setAttribute("aria-modal", "true");
      if (opts.title) dialog.setAttribute("aria-label", opts.title);

      const heading = document.createElement("h3");
      heading.className = "ui-dialog-title";
      heading.textContent = opts.title || "Confirmar";
      dialog.appendChild(heading);

      if (opts.message) {
        const msg = document.createElement("p");
        msg.className = "ui-dialog-message";
        msg.textContent = opts.message;
        dialog.appendChild(msg);
      }

      const values = {};
      const fieldRefs = {};
      (opts.fields || []).forEach((field) => {
        const wrap = document.createElement("label");
        wrap.className = "ui-dialog-field";
        wrap.setAttribute("for", "ui-dialog-" + field.id);
        const lbl = document.createElement("span");
        lbl.textContent = field.label || field.id;
        wrap.appendChild(lbl);
        const input = document.createElement("input");
        input.id = "ui-dialog-" + field.id;
        input.type = field.type || "text";
        input.value = field.value != null ? String(field.value) : "";
        if (field.placeholder) input.placeholder = field.placeholder;
        if (field.maxLength) input.maxLength = field.maxLength;
        if (field.autocomplete) input.autocomplete = field.autocomplete;
        if (field.required) input.required = true;
        wrap.appendChild(input);
        if (field.hint) {
          const hint = document.createElement("small");
          hint.className = "ui-dialog-hint";
          hint.textContent = field.hint;
          wrap.appendChild(hint);
        }
        dialog.appendChild(wrap);
        values[field.id] = input.value;
        fieldRefs[field.id] = input;
        input.addEventListener("input", () => { values[field.id] = input.value; updateConfirmState(); });
        input.addEventListener("keydown", (ev) => {
          if (ev.key === "Enter" && input.type !== "textarea" && !ev.shiftKey) {
            ev.preventDefault();
            submit(true);
          }
        });
      });

      const actions = document.createElement("div");
      actions.className = "ui-dialog-actions";

      const cancelBtn = document.createElement("button");
      cancelBtn.type = "button";
      cancelBtn.className = "btn secondary";
      cancelBtn.textContent = opts.cancelLabel || "Cancelar";
      cancelBtn.dataset.role = "cancel";

      const confirmBtn = document.createElement("button");
      confirmBtn.type = "button";
      confirmBtn.className = "btn primary";
      if (tone === "danger") confirmBtn.classList.add("danger");
      confirmBtn.textContent = opts.confirmLabel || "Confirmar";
      confirmBtn.dataset.role = "confirm";

      actions.appendChild(cancelBtn);
      actions.appendChild(confirmBtn);
      dialog.appendChild(actions);

      overlay.appendChild(dialog);

      const requireText = opts.requireText ? String(opts.requireText) : "";
      const confirmFieldId = opts.confirmField || "confirm";

      function updateConfirmState() {
        if (!requireText) return;
        const v = String(values[confirmFieldId] || "").trim().toUpperCase();
        confirmBtn.disabled = v !== requireText.toUpperCase();
      }

      let busy = false;
      function setBusy(b) {
        busy = Boolean(b);
        confirmBtn.disabled = busy || (requireText ? (String(values[confirmFieldId] || "").trim().toUpperCase() !== requireText.toUpperCase()) : false);
        cancelBtn.disabled = busy;
        if (busy) confirmBtn.setAttribute("aria-busy", "true");
        else confirmBtn.removeAttribute("aria-busy");
      }

      let resolver;
      function done(ok) {
        if (busy && ok) return; // nao permite fechar enquanto operacao rola
        cleanup();
        resolver({ ok, values });
      }
      function submit(force) {
        if (busy) return;
        if (requireText) {
          const v = String(values[confirmFieldId] || "").trim().toUpperCase();
          if (v !== requireText.toUpperCase()) {
            const fld = fieldRefs[confirmFieldId];
            if (fld) {
              fld.focus();
              fld.classList.add("ui-dialog-shake");
              setTimeout(() => fld.classList.remove("ui-dialog-shake"), 320);
            }
            return;
          }
        }
        if (opts.onConfirm) {
          const r = opts.onConfirm({ values, setBusy, force: Boolean(force) });
          if (r && typeof r.then === "function") {
            setBusy(true);
            r.then(() => done(true)).catch(() => setBusy(false));
            return;
          }
        }
        done(true);
      }

      cancelBtn.addEventListener("click", () => done(false));
      confirmBtn.addEventListener("click", () => submit(false));
      overlay.addEventListener("click", (ev) => {
        if (ev.target === overlay && !busy) done(false);
      });

      let prevFocus = null;
      function cleanup() {
        document.removeEventListener("keydown", onKey, true);
        overlay.remove();
        if (prevFocus && typeof prevFocus.focus === "function") {
          try { prevFocus.focus({ preventScroll: true }); } catch (_e) {}
        }
      }
      function onKey(ev) {
        if (ev.key === "Escape") {
          ev.preventDefault();
          if (!busy) done(false);
        } else if (ev.key === "Tab") {
          // foco preso
          const focusables = dialog.querySelectorAll("input, button, [tabindex]:not([tabindex='-1'])");
          if (!focusables.length) return;
          const first = focusables[0];
          const last = focusables[focusables.length - 1];
          const active = document.activeElement;
          if (ev.shiftKey && (active === first || !dialog.contains(active))) {
            ev.preventDefault();
            last.focus();
          } else if (!ev.shiftKey && active === last) {
            ev.preventDefault();
            first.focus();
          }
        }
      }

      return {
        overlay,
        open() {
          prevFocus = document.activeElement;
          (root || document.body).appendChild(overlay);
          document.addEventListener("keydown", onKey, true);
          const firstField = (opts.fields || [])[0];
          const firstInput = firstField ? fieldRefs[firstField.id] : confirmBtn;
          (firstInput || confirmBtn).focus({ preventScroll: true });
          updateConfirmState();
          return new Promise((res) => { resolver = res; });
        },
      };
    }

    return function showDialog(options) {
      const dlg = build(options);
      return dlg.open();
    };
  }

  // --------------------------------------------------------- skip link
  function mountSkipLink(target) {
    const dst = target || "main, .editor-suite, .setup-shell";
    if (document.querySelector(".ui-skip-link")) return;
    const link = document.createElement("a");
    link.className = "ui-skip-link";
    link.href = "#" + (document.querySelector(dst)?.id || "");
    if (!link.getAttribute("href") || link.getAttribute("href") === "#") {
      const main = document.querySelector(dst);
      if (main && !main.id) main.id = "main-content";
      link.href = "#" + (main?.id || "");
    }
    link.textContent = "Pular para o conteúdo principal";
    document.body.prepend(link);
  }

  // ----------------------------------------------------------- exports
  const api = { mountToast, mountDialog, mountSkipLink };
  // Expõe para o nucleo do editor ler de window.MaestroEditorUI na ordem
  // que ele carrega (init({ notify })) e para qualquer outro consumidor.
  window.MaestroEditorUI = api;
})();