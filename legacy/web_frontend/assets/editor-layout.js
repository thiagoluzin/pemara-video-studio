/* Controles de apresentacao independentes do estado e da API do projeto. */
(() => {
  "use strict";
  const button = document.getElementById("editor-fullscreen");
  if (!button) return;
  if (!document.fullscreenEnabled) {
    button.hidden = true;
    return;
  }
  document.addEventListener("fullscreenchange", () => {
    const active = Boolean(document.fullscreenElement);
    button.setAttribute("aria-pressed", String(active));
    button.textContent = active ? "Sair da tela cheia" : "Tela cheia";
  });
  button.addEventListener("click", async () => {
    try {
      if (document.fullscreenElement) await document.exitFullscreen();
      else await document.documentElement.requestFullscreen();
    } catch {
      window.MaestroEditorSuite?.internals?.announce?.("N\u00e3o foi poss\u00edvel abrir a tela cheia neste navegador.", "error");
    }
  });
})();
