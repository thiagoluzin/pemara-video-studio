/* Modulo de edicao do Pemara Editor (ondas 1 a 3 do plano NLE).
 *
 * Nada aqui usa IA: e trabalho deterministico sobre a timeline.
 * Depende de window.MaestroEditorSuite.internals, costurado no nucleo.
 */
(function () {
  "use strict";

  const API = window.MaestroEditorSuite?.internals;
  if (!API) return;

  const {
    hooks, state, $, $$, request, html, number, clamp, formatTime, editorPath,
    setBusy, announce, handleError, projectClip, projectAsset, setProject,
    selectClip, renderTimeline, renderClipInspector, setToolPanel, clearPreview,
  } = API;

  const MIN_ZOOM = 4;
  const MAX_ZOOM = 240;
  const UNDO_LIMIT = 50;
  const PREVIEW_DEBOUNCE_MS = 800;

  const nle = {
    zoom: 40,
    playhead: 0,
    undoStack: [],
    redoStack: [],
    previewMode: "file",
    previewJobId: "",
    previewRevision: 0,
    previewTimer: null,
    previewPolling: false,
    applyingHistory: false,
    assetVisible: [],
    dragKind: "",
    dragAssetId: "",
    dragClipId: "",
    lastClickClipId: "",
    lastClickAt: 0,
  };

  // -- geometria da timeline ----------------------------------------------

  function timelineDuration() {
    return Math.max(0, number(state.project?.duration));
  }

  function geometry() {
    const duration = Math.max(15, timelineDuration());
    const available = Math.max(0, ($("#editor-timeline-scroll")?.clientWidth || 0) - trackLabelWidth());
    return {
      duration,
      pixelsPerSecond: nle.zoom,
      width: Math.min(30000, Math.max(640, available, Math.ceil(duration * nle.zoom) + 40)),
    };
  }

  function fitZoom() {
    const scroller = $("#editor-timeline-scroll");
    const duration = Math.max(1, timelineDuration());
    const usable = Math.max(320, (scroller?.clientWidth || 900) - 120);
    setZoom(clamp(usable / duration, MIN_ZOOM, MAX_ZOOM));
  }

  function setZoom(value) {
    nle.zoom = clamp(number(value, 40), MIN_ZOOM, MAX_ZOOM);
    const slider = $("#editor-timeline-zoom");
    if (slider) slider.value = String(Math.round(nle.zoom));
    renderTimeline();
  }

  function setPlayhead(seconds) {
    nle.playhead = Math.max(0, Math.min(timelineDuration() || 3600, number(seconds)));
    drawPlayhead();
    const label = $("#editor-timeline-cursor");
    if (label) label.textContent = `Cursor ${formatTime(nle.playhead)}`;
  }

  function trackLabelWidth() {
    const timeline = $("#editor-timeline");
    if (!timeline) return 0;
    const raw = window.getComputedStyle(timeline).getPropertyValue("--editor-track-label-width");
    return Number.parseInt(raw, 10) || 84;
  }

  function drawPlayhead() {
    const timeline = $("#editor-timeline");
    if (!timeline) return;
    // O nucleo refaz o innerHTML da regua a cada render, entao o cursor nao
    // pode morar dentro dela: ele e recriado aqui quando sumir.
    let playhead = $("#editor-timeline-playhead");
    if (!playhead) {
      playhead = document.createElement("div");
      playhead.id = "editor-timeline-playhead";
      playhead.className = "editor-playhead";
      playhead.setAttribute("aria-hidden", "true");
      timeline.appendChild(playhead);
    } else if (playhead.parentElement !== timeline) {
      timeline.appendChild(playhead);
    }
    playhead.style.left = `${Math.round(trackLabelWidth() + nle.playhead * nle.zoom)}px`;
    playhead.classList.toggle("hidden", !state.project);
  }

  // -- 1.2 desfazer / refazer ---------------------------------------------

  function snapshot() {
    if (!state.project) return null;
    return JSON.parse(JSON.stringify(state.project));
  }

  function pushUndoState(candidate) {
    if (!candidate) return;
    const top = nle.undoStack[nle.undoStack.length - 1];
    if (top && JSON.stringify(top) === JSON.stringify(candidate)) return;
    nle.undoStack.push(candidate);
    if (nle.undoStack.length > UNDO_LIMIT) nle.undoStack.shift();
    // Qualquer edicao nova invalida o refazer.
    nle.redoStack.length = 0;
    syncHistoryButtons();
  }

  async function restore(target, history) {
    if (!state.project || !target) return;
    const revert = snapshot();
    try {
      const payload = await request(
        `/projects/${editorPath(state.project.projectId)}/restore`,
        { method: "PUT", body: { expectedRevision: state.project.revision, project: target } },
      );
      const complement = history === "undo" ? nle.redoStack : nle.undoStack;
      complement.push(revert);
      // Sem este sinalizador o proprio desfazer entraria na pilha de desfazer.
      nle.applyingHistory = true;
      try {
        setProject(payload.project);
      } finally {
        nle.applyingHistory = false;
      }
      syncHistoryButtons();
      announce(history === "undo" ? "Ação desfeita." : "Ação refeita.", "ok");
      schedulePreview();
    } catch (error) {
      await handleError(error, history === "undo" ? "Desfazer" : "Refazer");
    }
  }

  async function undo() {
    const target = nle.undoStack.pop();
    if (!target) {
      announce("Nada para desfazer.");
      return;
    }
    await restore(target, "undo");
  }

  async function redo() {
    const target = nle.redoStack.pop();
    if (!target) {
      announce("Nada para refazer.");
      return;
    }
    await restore(target, "redo");
  }

  function syncHistoryButtons() {
    const undoButton = $("#editor-timeline-undo");
    const redoButton = $("#editor-timeline-redo");
    if (undoButton) undoButton.disabled = nle.undoStack.length === 0;
    if (redoButton) redoButton.disabled = nle.redoStack.length === 0;
  }

  // -- mutacoes ------------------------------------------------------------

  async function mutate(path, body, options = {}) {
    if (!state.project) return null;
    try {
      const payload = await request(path, { method: options.method || "POST", body });
      setProject(payload.project);
      if (options.select) selectClip(options.select);
      if (options.announce) announce(options.announce, "ok");
      schedulePreview();
      return payload.project;
    } catch (error) {
      await handleError(error, options.context || "Editar timeline");
      return null;
    }
  }

  async function splitAtCursor() {
    const clip = projectClip(state.selectedClipId);
    if (!clip) {
      announce("Selecione um clipe para dividir. O corte usa o clipe escolhido.");
      return;
    }
    const start = number(clip.timelineStart);
    const duration = number(clip.duration) / number(clip.speed || 1);
    const at = number(nle.playhead);
    if (at <= start + 0.1 || at >= start + duration - 0.1) {
      // Cursor fora do clipe: usa o meio, que e o que o usuario quer na pratica.
      setPlayhead(start + duration / 2);
    }
    const result = await mutate(
      `/projects/${editorPath(state.project.projectId)}/clips/${editorPath(clip.clipId)}/split`,
      { expectedRevision: state.project.revision, atSeconds: number(nle.playhead) },
      { method: "PATCH", context: "Dividir clipe", announce: "Clipe dividido em dois." },
    );
    if (result) {
      const tail = result.clips.find((item) => item.timelineStart >= start + 0.05 && item.clipId !== clip.clipId);
      if (tail) selectClip(tail.clipId);
    }
  }

  async function duplicateSelected() {
    const clip = projectClip(state.selectedClipId);
    if (!clip) return;
    const body = {
      expectedRevision: state.project.revision,
      track: clip.track,
      assetId: clip.assetId || undefined,
      sourceStart: number(clip.sourceStart),
      sourceEnd: number(clip.sourceEnd) || undefined,
      volume: number(clip.volume, 1),
      speed: number(clip.speed, 1),
      label: `${clip.label || "Clipe"} (cópia)`,
    };
    if (clip.track === "text") {
      body.text = clip.text || "Texto";
      body.timelineStart = number(clip.timelineStart) + number(clip.duration);
      body.duration = number(clip.duration);
    } else {
      const asset = projectAsset(clip.assetId);
      if (asset?.kind === "image") body.duration = number(clip.duration);
      if (clip.track === "overlay") {
        // A copia entra logo depois e mantem posicao/tamanho/opacidade --
        // duplicar uma marca d'agua e para reaproveitar o ajuste, nao para
        // voltar tudo ao padrao.
        body.timelineStart = number(clip.timelineStart) + number(clip.duration);
        body.overlayX = number(clip.overlayX, 0.03);
        body.overlayY = number(clip.overlayY, 0.03);
        body.overlayScale = number(clip.overlayScale, 0.18);
        body.overlayOpacity = number(clip.overlayOpacity, 1);
        body.overlayRotation = number(clip.overlayRotation, 0);
        body.overlayAnimation = clip.overlayAnimation || "none";
      }
    }
    await mutate(
      `/projects/${editorPath(state.project.projectId)}/clips`,
      body,
      { context: "Duplicar clipe", announce: "Clipe duplicado." },
    );
  }

  async function addManualText() {
    if (!state.project) return;
    const body = {
      expectedRevision: state.project.revision,
      track: "text",
      text: "Escreva sua legenda",
      timelineStart: number(nle.playhead),
      duration: 3,
      label: "Legenda manual",
    };
    const project = await mutate(
      `/projects/${editorPath(state.project.projectId)}/clips`,
      body,
      { context: "Adicionar texto", announce: "Legenda adicionada. Edite o texto ao lado." },
    );
    if (!project) return;
    const created = project.clips
      .filter((clip) => clip.track === "text")
      .sort((a, b) => number(b.timelineStart) - number(a.timelineStart))[0];
    if (created) {
      selectClip(created.clipId);
      setToolPanel("clip");
      const field = $("#editor-clip-text");
      if (field) {
        field.focus();
        field.select();
      }
    }
  }

  // Onda 6: marca d'agua em um clique. Usa a imagem ja selecionada na
  // biblioteca, cobre a timeline inteira e entra no canto inferior direito
  // com 75% de opacidade -- depois o inspetor ajusta posicao e tamanho.
  async function addWatermark() {
    if (!state.project) return;
    if (!(state.project.clips || []).some((clip) => clip.track === "video")) {
      announce("Adicione um vídeo à timeline antes de criar a marca d'água.", "warn");
      return;
    }
    const selected = projectAsset(state.selectedAssetId);
    const asset = selected && selected.kind === "image"
      ? selected
      : (state.project.assets || []).find((item) => item.kind === "image");
    if (!asset) {
      announce("Importe uma imagem (PNG com transparência) para usar como marca d'água.", "warn");
      return;
    }
    const project = await mutate(
      `/projects/${editorPath(state.project.projectId)}/clips`,
      {
        expectedRevision: state.project.revision,
        track: "overlay",
        assetId: asset.assetId,
        sourceStart: 0,
        timelineStart: 0,
        duration: Math.max(1, Math.round(timelineDuration() * 100) / 100),
        label: `${asset.name} (marca d'água)`,
        overlayX: 0.97,
        overlayY: 0.97,
        overlayScale: 0.16,
        overlayOpacity: 0.75,
        overlayAnimation: "none",
      },
      { context: "Marca d'água", announce: "Marca d'água aplicada ao vídeo todo." },
    );
    if (!project) return;
    const created = project.clips
      .filter((clip) => clip.track === "overlay")
      .sort((a, b) => String(b.createdAt || "").localeCompare(String(a.createdAt || "")))[0];
    if (created) {
      selectClip(created.clipId);
      setToolPanel("clip");
    }
  }

  async function removeSelected() {
    const clip = projectClip(state.selectedClipId);
    if (!clip) return;
    await mutate(
      `/projects/${editorPath(state.project.projectId)}/clips/${editorPath(clip.clipId)}`,
      { expectedRevision: state.project.revision },
      {
        method: "DELETE",
        context: "Remover clipe",
        announce: "Clipe removido; o arquivo continua na biblioteca.",
      },
    );
    clearPreview();
  }

  async function reorderTrack(track, orderedIds) {
    await mutate(
      `/projects/${editorPath(state.project.projectId)}/clips/reorder`,
      { expectedRevision: state.project.revision, track, clipIds: orderedIds },
      { context: "Reordenar trilha" },
    );
  }

  async function moveClipToTrack(clipId, track, timelineStart) {
    const clip = projectClip(clipId);
    if (!clip || clip.track === track) return;
    const body = { expectedRevision: state.project.revision, track };
    if (track !== "video") body.timelineStart = Math.max(0, number(timelineStart));
    await mutate(
      `/projects/${editorPath(state.project.projectId)}/clips/${editorPath(clipId)}`,
      body,
      { method: "PATCH", context: "Mover clipe de trilha" },
    );
  }

  // -- 1.5 arrastar e soltar ----------------------------------------------

  function trackOf(element) {
    const holder = element?.closest?.("[data-editor-drop-track]");
    return holder?.dataset?.editorDropTrack || "";
  }

  function secondsAt(clientX, trackElement) {
    const rect = trackElement.getBoundingClientRect();
    return Math.max(0, (clientX - rect.left) / nle.zoom);
  }

  function bindDragAndDrop() {
    const grid = $("#editor-library-grid");
    if (grid) {
      grid.addEventListener("dragstart", (event) => {
        const card = event.target.closest?.("[data-editor-drag-asset]");
        if (!card) return;
        nle.dragKind = "asset";
        nle.dragAssetId = card.dataset.editorDragAsset;
        event.dataTransfer.effectAllowed = "copy";
        event.dataTransfer.setData("text/plain", `asset:${nle.dragAssetId}`);
      });
      grid.addEventListener("dragend", resetDrag);
    }

    const timeline = $("#editor-timeline");
    if (!timeline) return;

    timeline.addEventListener("dragstart", (event) => {
      const clip = event.target.closest?.("[data-editor-drag-clip]");
      if (!clip) return;
      nle.dragKind = "clip";
      nle.dragClipId = clip.dataset.editorDragClip;
      event.dataTransfer.effectAllowed = "move";
      event.dataTransfer.setData("text/plain", `clip:${nle.dragClipId}`);
      clip.classList.add("dragging");
    });
    timeline.addEventListener("dragend", (event) => {
      event.target.closest?.("[data-editor-drag-clip]")?.classList.remove("dragging");
      resetDrag();
    });

    $$("[data-editor-drop-track]").forEach((holder) => {
      holder.addEventListener("dragover", (event) => {
        if (!nle.dragKind) return;
        event.preventDefault();
        event.dataTransfer.dropEffect = nle.dragKind === "asset" ? "copy" : "move";
        holder.classList.add("drop-target");
        if (nle.dragKind === "clip") previewClipOrder(holder, event.clientX);
      });
      holder.addEventListener("dragleave", () => {
        holder.classList.remove("drop-target");
      });
      holder.addEventListener("drop", async (event) => {
        if (!nle.dragKind) return;
        event.preventDefault();
        holder.classList.remove("drop-target");
        const track = trackOf(holder) || holder.dataset.editorDropTrack;
        const at = secondsAt(event.clientX, holder);
        const kind = nle.dragKind;
        const assetId = nle.dragAssetId;
        const clipId = nle.dragClipId;
        resetDrag();
        if (kind === "asset") await dropAsset(assetId, track, at);
        else await dropClip(clipId, track, at);
      });
    });
  }

  function resetDrag() {
    nle.dragKind = "";
    nle.dragAssetId = "";
    nle.dragClipId = "";
    $$("[data-editor-drop-track]").forEach((item) => item.classList.remove("drop-target"));
  }

  // -- Onda 4: arrastar e soltar por Pointer Events -----------------------
  //
  // O bindDragAndDrop acima usa HTML5 dragstart/drop, que nao dispara com
  // toque (touch nao gera drag). Em telas com ponteiro grosso (celulares,
  // tablets) instalamos um caminho paralelo que escuta pointerdown/move/up
  // e dispara apos 320 ms sem mover (long-press) OU 8 px de deslocamento
  // (arrasto rapido). Reaproveita dropAsset/dropClip/previewClipOrder.

  function createGhost() {
    const el = document.createElement("div");
    el.className = "editor-pointer-ghost hidden";
    document.body.appendChild(el);
    return {
      el,
      show(text) { el.textContent = text; el.classList.remove("hidden"); },
      hide() { el.classList.add("hidden"); },
      setPos(x, y) { el.style.left = x + "px"; el.style.top = y + "px"; },
    };
  }

  function bindPointerDrag() {
    const ghost = createGhost();
    const SCROLL_EDGE = 60;        // px da borda que disparam auto-scroll
    const SCROLL_STEP = 14;        // px por frame de auto-scroll (~840 px/s a 60fps)
    let active = null;
    let autoScrollRAF = 0;

    function findDragCard(target) {
      return target?.closest?.("[data-editor-drag-asset],[data-editor-drag-clip]");
    }

    function stopAutoScroll() {
      if (autoScrollRAF) {
        cancelAnimationFrame(autoScrollRAF);
        autoScrollRAF = 0;
      }
    }

    function tickAutoScroll() {
      if (!active || !active.started) {
        stopAutoScroll();
        return;
      }
      const vw = window.innerWidth;
      const vh = window.innerHeight;
      const x = active.lastX;
      const y = active.lastY;
      // Scroll vertical da pagina (biblioteca -> timeline em celular)
      if (y < SCROLL_EDGE) {
        window.scrollBy(0, -SCROLL_STEP);
      } else if (y > vh - SCROLL_EDGE) {
        window.scrollBy(0, SCROLL_STEP);
      }
      // Scroll horizontal do container da timeline (alvo do reorder)
      if (x !== undefined) {
        const scroller = $("#editor-timeline-scroll");
        if (scroller) {
          const r = scroller.getBoundingClientRect();
          if (r.left <= x && x <= r.right && r.height > 0) {
            if (x < r.left + SCROLL_EDGE) scroller.scrollLeft -= SCROLL_STEP;
            else if (x > r.right - SCROLL_EDGE) scroller.scrollLeft += SCROLL_STEP;
          }
        }
      }
      // Reaplica hit-test no novo viewport para que o track atualize
      if (x !== undefined && y !== undefined) {
        const el = document.elementFromPoint(x, y);
        const holder = el?.closest?.("[data-editor-drop-track]");
        if (holder) {
          if (active.currentTarget && active.currentTarget !== holder) {
            active.currentTarget.classList.remove("drop-target");
          }
          holder.classList.add("drop-target");
          active.currentTarget = holder;
          if (active.kind === "clip") previewClipOrder(holder, x);
        } else if (active.currentTarget) {
          active.currentTarget.classList.remove("drop-target");
          active.currentTarget = null;
        }
      }
      autoScrollRAF = requestAnimationFrame(tickAutoScroll);
    }

    function beginDrag(initialEvent) {
      if (!active || active.started) return;
      active.started = true;
      active.el.classList.add("dragging-pointer");
      // O mesmo estado que bindDragAndDrop popula: dropAsset/dropClip/
      // previewClipOrder leem daqui. Assim o caminho desktop e o de toque
      // saem do mesmo codigo de drop.
      nle.dragKind = active.kind;
      nle.dragAssetId = active.assetId;
      nle.dragClipId = active.clipId;
      try { active.el.setPointerCapture(active.pointerId); } catch (_e) {}
      active.el.style.touchAction = "none";
      ghost.show(active.kind === "asset" ? "Solte em uma trilha" : "Mover clipe");
      ghost.setPos(initialEvent.clientX, initialEvent.clientY);
      active.lastX = initialEvent.clientX;
      active.lastY = initialEvent.clientY;
      autoScrollRAF = requestAnimationFrame(tickAutoScroll);
    }

    function onPointerDown(event) {
      if (!state.project) return;
      if (event.button !== undefined && event.button !== 0) return;
      if (active) return;
      const card = findDragCard(event.target);
      if (!card) return;
      // Botoes, links e campos dentro do card devem manter o comportamento
      // padrao de toque (Adicionar, download, etc.).
      if (event.target.closest("button, a, input, select, textarea, label, .editor-trim-handle")) return;
      active = {
        kind: card.hasAttribute("data-editor-drag-asset") ? "asset" : "clip",
        assetId: card.dataset.editorDragAsset || "",
        clipId: card.dataset.editorDragClip || "",
        el: card,
        pointerId: event.pointerId,
        startX: event.clientX,
        startY: event.clientY,
        started: false,
        currentTarget: null,
        lastX: event.clientX,
        lastY: event.clientY,
        timer: 0,
      };
      active.timer = setTimeout(() => beginDrag(event), 320);
      document.addEventListener("pointermove", onPointerMove);
      document.addEventListener("pointerup", onPointerUp);
      document.addEventListener("pointercancel", onPointerUp);
    }

    function onPointerMove(event) {
      if (!active || event.pointerId !== active.pointerId) return;
      const dx = event.clientX - active.startX;
      const dy = event.clientY - active.startY;
      const dist = Math.hypot(dx, dy);
      if (!active.started) {
        if (dist > 8) {
          clearTimeout(active.timer);
          beginDrag(event);
        } else {
          return;
        }
      }
      active.lastX = event.clientX;
      active.lastY = event.clientY;
      ghost.setPos(event.clientX, event.clientY);
      ghost.el.style.pointerEvents = "none";
      const target = document.elementFromPoint(event.clientX, event.clientY);
      const holder = target?.closest?.("[data-editor-drop-track]");
      if (holder) {
        if (active.currentTarget && active.currentTarget !== holder) {
          active.currentTarget.classList.remove("drop-target");
        }
        holder.classList.add("drop-target");
        active.currentTarget = holder;
        if (active.kind === "clip") previewClipOrder(holder, event.clientX);
      } else if (active.currentTarget) {
        active.currentTarget.classList.remove("drop-target");
        active.currentTarget = null;
      }
    }

    async function onPointerUp(event) {
      if (!active || event.pointerId !== active.pointerId) return;
      const a = active;
      active = null;
      clearTimeout(a.timer);
      stopAutoScroll();
      document.removeEventListener("pointermove", onPointerMove);
      document.removeEventListener("pointerup", onPointerUp);
      document.removeEventListener("pointercancel", onPointerUp);
      a.el.classList.remove("dragging-pointer");
      a.el.style.touchAction = "";
      a.currentTarget?.classList.remove("drop-target");
      ghost.hide();
      if (!a.started) return; // foi um toque simples -> botao ja clicou
      if (a.currentTarget) {
        const track = a.currentTarget.dataset.editorDropTrack;
        const at = secondsAt(event.clientX, a.currentTarget);
        try {
          if (a.kind === "asset") await dropAsset(a.assetId, track, at);
          else await dropClip(a.clipId, track, at);
        } catch (_error) {
          announce("Falha ao mover.", "error");
        }
      }
      resetDrag();
    }

    document.addEventListener("pointerdown", onPointerDown, { passive: true });
  }

  function previewClipOrder(holder, clientX) {
    const track = holder.dataset.editorDropTrack;
    if (track !== "video") return;
    const dragged = projectClip(nle.dragClipId);
    if (!dragged) return;
    const at = secondsAt(clientX, holder);
    const others = (state.project?.clips || [])
      .filter((clip) => clip.track === "video" && clip.clipId !== dragged.clipId)
      .sort((a, b) => number(a.order) - number(b.order));
    const index = others.findIndex((clip) => number(clip.timelineStart) > at);
    const ordered = [...others];
    ordered.splice(index < 0 ? ordered.length : index, 0, dragged);
    // Realce visual: o custo e um re-render leve durante o arrasto.
    const ids = new Set(ordered.map((clip) => clip.clipId));
    $$("[data-editor-drop-track='video'] .editor-timeline-clip").forEach((node) => {
      node.classList.toggle("drop-preview", ids.has(node.dataset.editorClip));
    });
  }

  async function dropAsset(assetId, track, at) {
    const asset = projectAsset(assetId);
    if (!asset || !state.project) return;
    const wantsVideo = track === "video";
    const wantsOverlay = track === "overlay";
    if (wantsOverlay) {
      if (asset.kind === "audio") {
        announce("A trilha de sobreposição aceita imagem (PNG) ou vídeo.", "warn");
        return;
      }
    } else if (wantsVideo) {
      if (asset.kind === "audio") {
        announce("Arraste arquivos de vídeo ou imagem para a trilha de vídeo.", "warn");
        return;
      }
    } else if (asset.kind !== "audio") {
      announce("Use a trilha de vídeo para vídeos e imagens.", "warn");
      return;
    }
    const body = {
      expectedRevision: state.project.revision,
      track,
      assetId,
      sourceStart: 0,
      volume: 1,
      label: asset.name,
    };
    if (asset.kind === "image") {
      // Imagem na sobreposicao entra cobrindo a timeline toda: e o caso da
      // logomarca, que fica no video inteiro. Depois e so aparar a ponta.
      body.duration = wantsOverlay
        ? Math.max(4, Math.round(timelineDuration() * 100) / 100)
        : 4;
    } else if (number(asset.duration) > 0) {
      body.sourceEnd = number(asset.duration);
    }
    if (!wantsVideo) body.timelineStart = Math.max(0, Math.round(at * 100) / 100);
    if (wantsOverlay) {
      // Canto inferior direito com 75% de opacidade: e o que o usuario quer
      // em 9 de 10 marcas d'agua, e o inspetor ajusta o resto.
      body.overlayX = 0.97;
      body.overlayY = 0.97;
      body.overlayScale = 0.18;
      body.overlayOpacity = 0.75;
    }
    await mutate(
      `/projects/${editorPath(state.project.projectId)}/clips`,
      body,
      { context: "Adicionar clipe", announce: `${asset.name} entrou na trilha.` },
    );
  }

  async function dropClip(clipId, track, at) {
    const clip = projectClip(clipId);
    if (!clip) return;
    if (clip.track !== track) {
      await moveClipToTrack(clipId, track, at);
      return;
    }
    if (track !== "video") {
      await mutate(
        `/projects/${editorPath(state.project.projectId)}/clips/${editorPath(clipId)}`,
        { expectedRevision: state.project.revision, timelineStart: Math.max(0, Math.round(at * 100) / 100) },
        { method: "PATCH", context: "Mover clipe" },
      );
      return;
    }
    const others = (state.project?.clips || [])
      .filter((item) => item.track === "video" && item.clipId !== clipId)
      .sort((a, b) => number(a.order) - number(b.order));
    const index = others.findIndex((item) => number(item.timelineStart) > at);
    const ordered = [...others];
    ordered.splice(index < 0 ? ordered.length : index, 0, clip);
    await reorderTrack("video", ordered.map((item) => item.clipId));
  }

  // -- 1.3 atalhos de teclado ---------------------------------------------

  function isTyping(target) {
    if (!target) return false;
    const tag = String(target.tagName || "").toLowerCase();
    return tag === "input" || tag === "textarea" || tag === "select" || target.isContentEditable;
  }

  function toggleTimelinePlayback() {
    const media = $("#editor-timeline-video");
    if (!media || media.classList.contains("hidden")) return false;
    if (media.paused) media.play().catch(() => {});
    else media.pause();
    return true;
  }

  function nudgePlayhead(seconds) {
    setPlayhead(nle.playhead + seconds);
    const media = $("#editor-timeline-video");
    if (media && !media.classList.contains("hidden") && Number.isFinite(media.duration)) {
      media.currentTime = Math.min(media.duration, nle.playhead);
    }
  }

  function bindShortcuts() {
    document.addEventListener("keydown", (event) => {
      if (!state.initialized || isTyping(event.target)) return;
      const key = event.key;
      const control = event.ctrlKey || event.metaKey;

      if (control && key.toLowerCase() === "z") {
        event.preventDefault();
        if (event.shiftKey) redo();
        else undo();
        return;
      }
      if (control && key.toLowerCase() === "y") {
        event.preventDefault();
        redo();
        return;
      }
      if (control && key.toLowerCase() === "d") {
        event.preventDefault();
        duplicateSelected();
        return;
      }
      if (control && key.toLowerCase() === "k") {
        event.preventDefault();
        splitAtCursor();
        return;
      }
      if (control) return;

      if (key === " ") {
        // Espaço: toca a timeline; se ela nao esta visivel, toca o arquivo.
        const media = $("#editor-timeline-video");
        if (media && !media.classList.contains("hidden")) {
          event.preventDefault();
          toggleTimelinePlayback();
          return;
        }
        const fileMedia = API.activePreviewMedia();
        if (fileMedia) {
          event.preventDefault();
          if (fileMedia.paused) fileMedia.play().catch(() => {});
          else fileMedia.pause();
        }
        return;
      }
      if (key === "s" || key === "S") {
        event.preventDefault();
        splitAtCursor();
        return;
      }
      if (key === "Delete" || key === "Backspace") {
        event.preventDefault();
        removeSelected();
        return;
      }
      if (key === "ArrowLeft") {
        event.preventDefault();
        nudgePlayhead(event.shiftKey ? -1 : -1 / Math.max(1, number(state.project?.settings?.fps, 24)));
        return;
      }
      if (key === "ArrowRight") {
        event.preventDefault();
        nudgePlayhead(event.shiftKey ? 1 : 1 / Math.max(1, number(state.project?.settings?.fps, 24)));
        return;
      }
      if (key === "Home") {
        event.preventDefault();
        setPlayhead(0);
        return;
      }
      if (key === "End") {
        event.preventDefault();
        setPlayhead(timelineDuration());
        return;
      }
      if (key === "+" || key === "=") {
        event.preventDefault();
        setZoom(nle.zoom * 1.25);
        return;
      }
      if (key === "-" || key === "_") {
        event.preventDefault();
        setZoom(nle.zoom / 1.25);
      }
    });
  }

  // -- 2.1 preview composto -------------------------------------------------

  function setPreviewStatus(message, tone = "") {
    const target = $("#editor-preview-status");
    if (!target) return;
    target.textContent = message || "";
    target.dataset.tone = tone;
  }

  function setPreviewMode(mode) {
    const previousMode = nle.previewMode;
    nle.previewMode = mode === "timeline" ? "timeline" : "file";
    const fileTab = $("#editor-preview-mode-file");
    const timelineTab = $("#editor-preview-mode-timeline");
    fileTab?.classList.toggle("active", nle.previewMode === "file");
    timelineTab?.classList.toggle("active", nle.previewMode === "timeline");
    fileTab?.setAttribute("aria-pressed", nle.previewMode === "file" ? "true" : "false");
    timelineTab?.setAttribute("aria-pressed", nle.previewMode === "timeline" ? "true" : "false");

    const video = $("#editor-timeline-video");
    const assetVideo = $("#editor-preview-video");
    const assetAudio = $("#editor-preview-audio");
    const image = $("#editor-preview-image");
    const text = $("#editor-preview-text");
    const empty = $("#editor-preview-empty");

    const assetNodes = [assetVideo, assetAudio, image, text].filter(Boolean);

    if (nle.previewMode === "timeline") {
      if (previousMode !== "timeline") {
        nle.assetVisible = assetNodes
          .filter((node) => !node.classList.contains("hidden"))
          .map((node) => `#${node.id}`);
      }
      assetNodes.forEach((node) => {
        node.classList.add("hidden");
        if (node.pause) node.pause();
      });
      empty?.classList.add("hidden");
      video?.classList.remove("hidden");
      if (video && !video.src && state.project) schedulePreview(0);
    } else {
      video?.classList.add("hidden");
      if (video) video.pause();
      if (previousMode === "timeline") {
        (nle.assetVisible || []).forEach((selector) => {
          const node = $(selector);
          if (node) node.classList.remove("hidden");
        });
      }
      const hasPreview = assetNodes.some((node) => !node.classList.contains("hidden"));
      empty?.classList.toggle("hidden", hasPreview);
    }
    syncTransportTarget();
  }

  function syncTransportTarget() {
    const media = nle.previewMode === "timeline" ? $("#editor-timeline-video") : API.activePreviewMedia();
    const play = $("#editor-preview-play");
    const scrubber = $("#editor-preview-scrubber");
    if (!play) return;
    play.disabled = !media || media.classList.contains("hidden");
    if (scrubber) scrubber.disabled = play.disabled;
    if (!media) $("#editor-preview-time").textContent = "00:00 / 00:00";
  }

  function schedulePreview(delay = PREVIEW_DEBOUNCE_MS) {
    if (nle.previewMode !== "timeline" || !state.project) return;
    window.clearTimeout(nle.previewTimer);
    nle.previewTimer = window.setTimeout(startPreview, delay);
  }

  async function startPreview() {
    if (!state.project) return;
    if (!(state.project.clips || []).some((clip) => clip.track === "video")) {
      setPreviewStatus("Adicione um vídeo ou imagem na timeline.", "warn");
      return;
    }
    setPreviewStatus("Gerando preview...");
    try {
      const payload = await request(
        `/projects/${editorPath(state.project.projectId)}/preview`,
        { method: "POST", body: { expectedRevision: state.project.revision, encoder: "cpu" } },
      );
      nle.previewJobId = payload.job.jobId;
      await waitPreviewJob(nle.previewJobId);
    } catch (error) {
      const message = error?.message || "Não foi possível gerar o preview.";
      setPreviewStatus(message, "warn");
    }
  }

  async function waitPreviewJob(jobId) {
    if (nle.previewPolling) return;
    nle.previewPolling = true;
    const deadline = Date.now() + 120000;
    try {
      while (Date.now() < deadline) {
        const payload = await request(`/jobs/${editorPath(jobId)}`);
        const job = payload.job || {};
        if (job.status === "completed") {
          await loadPreviewFile();
          return;
        }
        if (job.status === "canceled") {
          setPreviewStatus("Preview cancelado.");
          return;
        }
        if (job.status === "failed" || job.status === "interrupted") {
          setPreviewStatus(job.message || "Falha ao gerar o preview.", "warn");
          return;
        }
        setPreviewStatus(job.message || "Gerando preview...");
        await new Promise((resolve) => window.setTimeout(resolve, 400));
      }
      setPreviewStatus("O preview demorou demais. Tente novamente.", "warn");
    } finally {
      nle.previewPolling = false;
    }
  }

  async function loadPreviewFile() {
    if (!state.project) return;
    try {
      const payload = await request(`/projects/${editorPath(state.project.projectId)}/preview`);
      const preview = payload.preview;
      if (!preview) {
        setPreviewStatus("Preview indisponível.", "warn");
        return;
      }
      const video = $("#editor-timeline-video");
      if (!video) return;
      const url = `${state.apiRoot}/projects/${encodeURIComponent(state.project.projectId)}/preview/content?r=${preview.revision}`;
      video.src = url;
      video.load();
      nle.previewRevision = preview.revision;
      setPreviewStatus(`Preview da revisão ${preview.revision}.`, "ok");
      syncTransportTarget();
    } catch (error) {
      setPreviewStatus(error?.message || "Falha ao carregar o preview.", "warn");
    }
  }

  // -- 3.1 / 3.3 inspetor: velocidade, transicao, efeitos --------------------

  const EFFECT_FIELDS = [
    ["brightness", "editor-fx-brightness", 0],
    ["contrast", "editor-fx-contrast", 1],
    ["saturation", "editor-fx-saturation", 1],
    ["blur", "editor-fx-blur", 0],
    ["temperature", "editor-fx-temperature", 0],
    ["vignette", "editor-fx-vignette", 0],
  ];

  function effectValue(clip, kind) {
    const found = (clip.effects || []).find((item) => item.type === kind);
    return found ? number(found.value, 0) : null;
  }

  // Onda 6: sobreposicao (logo, marca d'agua, sticker, desenho). Os valores
  // sao fracoes do quadro -- `overlayX`/`overlayY` do espaco livre (0 encosta
  // a esquerda/topo, 1 a direita/base) e `overlayScale` da largura.
  const OVERLAY_FIELDS = [
    ["overlayX", "editor-clip-overlay-x", 0.03],
    ["overlayY", "editor-clip-overlay-y", 0.03],
    ["overlayScale", "editor-clip-overlay-scale", 0.18],
    ["overlayOpacity", "editor-clip-overlay-opacity", 1],
    ["overlayRotation", "editor-clip-overlay-rotation", 0],
  ];

  function overlayOutputText(key, value) {
    if (key === "overlayScale" || key === "overlayOpacity") {
      return `${Math.round(value * 100)}%`;
    }
    if (key === "overlayRotation") return `${Math.round(value)}°`;
    return value.toFixed(2);
  }

  function collectOverlay() {
    const body = {};
    OVERLAY_FIELDS.forEach(([key, id, fallback]) => {
      body[key] = number($(`#${id}`)?.value, fallback);
    });
    body.overlayAnimation = $("#editor-clip-overlay-animation")?.value || "none";
    return body;
  }

  function syncClipControls(clip) {
    const speedGroup = $("#editor-clip-speed-group");
    const transitionGroup = $("#editor-clip-transition-group");
    const effectsGroup = $("#editor-clip-effects-group");
    const overlayGroup = $("#editor-clip-overlay-group");
    const isText = clip?.track === "text";
    const isOverlay = clip?.track === "overlay";
    // Texto nao tem velocidade nem efeito de imagem; transicao so em video.
    speedGroup?.classList.toggle("hidden", !clip || isText);
    effectsGroup?.classList.toggle("hidden", !clip || isText);
    transitionGroup?.classList.toggle("hidden", !clip || clip.track !== "video");
    overlayGroup?.classList.toggle("hidden", !isOverlay);
    if (!clip) return;

    if (isOverlay) {
      OVERLAY_FIELDS.forEach(([key, id, fallback]) => {
        const value = number(clip[key], fallback);
        const input = $(`#${id}`);
        if (input) input.value = String(value);
        const output = $(`#${id}-value`);
        if (output) output.textContent = overlayOutputText(key, value);
      });
      const animation = $("#editor-clip-overlay-animation");
      if (animation) animation.value = clip.overlayAnimation || "none";
    }

    const speed = number(clip.speed, 1);
    $("#editor-clip-speed").value = String(speed);
    $("#editor-clip-speed-value").textContent = `${speed.toFixed(2)}x`;

    const transition = clip.transitionIn;
    $("#editor-clip-transition-type").value = transition?.type || "";
    const transitionDuration = number(transition?.duration, 0.6);
    $("#editor-clip-transition-duration").value = String(transitionDuration);
    $("#editor-clip-transition-value").textContent = `${transitionDuration.toFixed(1)}s`;

    EFFECT_FIELDS.forEach(([kind, id, fallback]) => {
      const input = $(`#${id}`);
      if (input) input.value = String(effectValue(clip, kind) ?? fallback);
    });
  }

  function collectEffects() {
    return EFFECT_FIELDS.map(([kind, id, fallback]) => {
      const raw = number($(`#${id}`)?.value, fallback);
      return { type: kind, value: raw };
    }).filter((item) => Math.abs(item.value - (item.type === "contrast" || item.type === "saturation" ? 1 : 0)) > 0.001);
  }

  async function patchClip(clip, body, context, message) {
    if (!clip || !state.project) return;
    await mutate(
      `/projects/${editorPath(state.project.projectId)}/clips/${editorPath(clip.clipId)}`,
      { expectedRevision: state.project.revision, ...body },
      { method: "PATCH", context, announce: message },
    );
  }

  async function patchSelectedClip(body, context, message) {
    await patchClip(projectClip(state.selectedClipId), body, context, message);
  }

  function bindInspectorControls() {
    const speed = $("#editor-clip-speed");
    speed?.addEventListener("input", () => {
      $("#editor-clip-speed-value").textContent = `${number(speed.value, 1).toFixed(2)}x`;
    });
    speed?.addEventListener("change", () => {
      patchSelectedClip({ speed: number(speed.value, 1) }, "Velocidade", "Velocidade aplicada.");
    });

    const transitionType = $("#editor-clip-transition-type");
    transitionType?.addEventListener("change", () => {
      const type = transitionType.value;
      if (!type) {
        patchSelectedClip({ clearTransition: true }, "Transição", "Transição removida.");
        return;
      }
      patchSelectedClip(
        { transitionIn: { type, duration: number($("#editor-clip-transition-duration")?.value, 0.6) } },
        "Transição",
        "Transição aplicada.",
      );
    });

    const transitionDuration = $("#editor-clip-transition-duration");
    transitionDuration?.addEventListener("input", () => {
      $("#editor-clip-transition-value").textContent = `${number(transitionDuration.value, 0.6).toFixed(1)}s`;
    });
    transitionDuration?.addEventListener("change", () => {
      const type = $("#editor-clip-transition-type")?.value || "";
      if (!type) return;
      patchSelectedClip(
        { transitionIn: { type, duration: number(transitionDuration.value, 0.6) } },
        "Transição",
        "Duração da transição ajustada.",
      );
    });

    EFFECT_FIELDS.forEach(([_kind, id]) => {
      const input = $(`#${id}`);
      if (!input) return;
      // Slider mexe sem gravar; so no `change` (soltar) vai para o servidor.
      input.addEventListener("change", () => {
        patchSelectedClip({ effects: collectEffects() }, "Efeitos", "Efeito aplicado.");
      });
    });

    $("#editor-clip-effects-clear")?.addEventListener("click", (event) => {
      event.preventDefault();
      EFFECT_FIELDS.forEach(([_kind, id, fallback]) => {
        const input = $(`#${id}`);
        if (input) input.value = String(fallback);
      });
      patchSelectedClip({ clearEffects: true }, "Efeitos", "Efeitos removidos.");
    });

    // -- sobreposicao -----------------------------------------------------
    OVERLAY_FIELDS.forEach(([key, id, fallback]) => {
      const input = $(`#${id}`);
      if (!input) return;
      // Arrastar o slider so atualiza o numero na tela; gravar a cada pixel
      // encheria o historico de revisoes (uma por frame do arrasto).
      input.addEventListener("input", () => {
        const output = $(`#${id}-value`);
        if (output) output.textContent = overlayOutputText(key, number(input.value, fallback));
      });
      input.addEventListener("change", () => {
        patchSelectedClip(collectOverlay(), "Sobreposição", "Sobreposição ajustada.");
      });
    });

    $("#editor-clip-overlay-animation")?.addEventListener("change", () => {
      patchSelectedClip(collectOverlay(), "Sobreposição", "Animação da sobreposição ajustada.");
    });

    $$("[data-overlay-preset]").forEach((button) => {
      button.addEventListener("click", (event) => {
        event.preventDefault();
        const [x, y] = String(button.dataset.overlayPreset || "").split(",");
        if (!x || !y) return;
        const xInput = $("#editor-clip-overlay-x");
        const yInput = $("#editor-clip-overlay-y");
        if (xInput) xInput.value = x;
        if (yInput) yInput.value = y;
        patchSelectedClip(collectOverlay(), "Sobreposição", "Posição da sobreposição ajustada.");
      });
    });
  }

  // -- ligacoes -------------------------------------------------------------

  function bindControls() {
    $("#editor-timeline-split")?.addEventListener("click", splitAtCursor);
    $("#editor-timeline-duplicate")?.addEventListener("click", duplicateSelected);
    $("#editor-timeline-undo")?.addEventListener("click", undo);
    $("#editor-timeline-redo")?.addEventListener("click", redo);
    $("#editor-timeline-add-text")?.addEventListener("click", addManualText);
    $("#editor-timeline-watermark")?.addEventListener("click", addWatermark);

    const zoom = $("#editor-timeline-zoom");
    zoom?.addEventListener("input", () => setZoom(number(zoom.value, 40)));
    $("#editor-timeline-fit")?.addEventListener("click", fitZoom);

    $("#editor-timeline-scroll")?.addEventListener("wheel", (event) => {
      if (!event.ctrlKey) return;
      event.preventDefault();
      setZoom(nle.zoom * (event.deltaY > 0 ? 0.9 : 1.1));
    }, { passive: false });

    $("#editor-timeline-ruler")?.addEventListener("click", (event) => {
      const rect = event.currentTarget.getBoundingClientRect();
      setPlayhead((event.clientX - rect.left) / nle.zoom);
    });

    $("#editor-preview-mode-file")?.addEventListener("click", () => setPreviewMode("file"));
    $("#editor-preview-mode-timeline")?.addEventListener("click", () => {
      setPreviewMode("timeline");
      if (!state.project) return;
      if (nle.previewRevision !== state.project.revision) startPreview();
    });
    $("#editor-preview-render")?.addEventListener("click", () => {
      setPreviewMode("timeline");
      startPreview();
    });

    const video = $("#editor-timeline-video");
    video?.addEventListener("timeupdate", () => setPlayhead(video.currentTime));
    video?.addEventListener("play", () => $("#editor-preview-play").textContent = "Pausar");
    video?.addEventListener("pause", () => $("#editor-preview-play").textContent = "Reproduzir");

    $("#editor-preview-play")?.addEventListener("click", () => {
      if (nle.previewMode === "timeline") toggleTimelinePlayback();
    });
    $("#editor-preview-scrubber")?.addEventListener("input", (event) => {
      if (nle.previewMode !== "timeline") return;
      const media = $("#editor-timeline-video");
      if (media) media.currentTime = number(event.target.value);
    });

    ["#editor-preview-video", "#editor-preview-audio"].forEach((selector) => {
      $(selector)?.addEventListener("play", () => syncTransportTarget());
    });

    window.addEventListener("resize", () => {
      if (nle.zoom) renderTimeline();
    });
  }

  function scheduleCapabilityRefresh(attempt = 0) {
    const assistant = state.capabilities?.assistant;
    if (!assistant?.configured || !assistant.probing || attempt > 4) return;
    window.setTimeout(async () => {
      try {
        await API.loadCapabilities();
      } catch (_error) {
        // Silencioso: o status de capacidades ja mostra o problema.
      }
      scheduleCapabilityRefresh(attempt + 1);
    }, 3000);
  }

  // -- onda 7: camada global de cor ---------------------------------------

  const grade = { loaded: false, fields: [], presets: [] };

  function gradeField(key) {
    return grade.fields.find((item) => item.key === key) || null;
  }

  // Porcentagem da interface -> escala do FFmpeg. E o mesmo mapa linear de
  // `ui_to_grade` no backend; as faixas vem de /grade-options, entao o
  // slider nunca envia um valor que o filtro recusa.
  function percentToValue(field, percent) {
    const low = number(field.range[0]);
    const high = number(field.range[1]);
    const min = number(field.min);
    const max = number(field.max);
    const ratio = (number(percent) - min) / (max - min || 1);
    // Os parenteses importam: sem eles o arredondamento multiplica junto e
    // um brilho de 40% virava 1.3999 (e o backend respondia 422).
    const value = Math.round((low + ratio * (high - low)) * 10000) / 10000;
    // Segunda rede: nenhum deslize de ponto flutuante pode gerar um valor
    // que o backend rejeite.
    return Math.min(high, Math.max(low, value));
  }

  function syncGradeOutput(key) {
    const input = $(`#editor-grade-${key}`);
    const output = $(`#editor-grade-${key}-value`);
    if (!input || !output) return;
    const value = Math.round(number(input.value));
    output.textContent = value > 0 ? `+${value}` : String(value);
  }

  function buildGradeSliders() {
    const host = $("#editor-grade-sliders");
    if (!host) return;
    host.textContent = "";
    grade.fields.forEach((field) => {
      const label = document.createElement("label");
      label.setAttribute("for", `editor-grade-${field.key}`);
      label.appendChild(document.createTextNode(`${field.label} `));
      const input = document.createElement("input");
      input.type = "range";
      input.id = `editor-grade-${field.key}`;
      input.min = String(field.min);
      input.max = String(field.max);
      input.step = "1";
      input.value = String(field.default);
      input.dataset.gradeField = field.key;
      const output = document.createElement("output");
      output.id = `editor-grade-${field.key}-value`;
      output.setAttribute("for", input.id);
      label.appendChild(input);
      label.appendChild(output);
      host.appendChild(label);
    });
  }

  function fillGradePresets() {
    const select = $("#editor-grade-preset");
    if (!select) return;
    select.textContent = "";
    const custom = document.createElement("option");
    custom.value = "";
    custom.textContent = "Personalizado";
    select.appendChild(custom);
    grade.presets.forEach((preset) => {
      const option = document.createElement("option");
      option.value = preset.id;
      option.textContent = preset.label;
      select.appendChild(option);
    });
  }

  function syncGradePresetSelect() {
    const select = $("#editor-grade-preset");
    if (!select || !grade.loaded) return;
    const current = state.project?.grade || {};
    const match = grade.presets.find((preset) =>
      grade.fields.every(
        (field) => Math.abs(number(preset[field.key]) - number(current[field.key])) < 0.0005,
      ),
    );
    select.value = match ? match.id : "";
  }

  function syncGradeForm() {
    const source = state.project?.grade || {};
    const ui = source.ui || {};
    const enabled = $("#editor-grade-enabled");
    if (enabled) enabled.checked = Boolean(source.enabled);
    grade.fields.forEach((field) => {
      const input = $(`#editor-grade-${field.key}`);
      if (!input) return;
      const percent = ui[field.key];
      input.value = String(percent === undefined ? field.default : percent);
      syncGradeOutput(field.key);
    });
    syncGradePresetSelect();
  }

  async function loadGradeOptions() {
    if (grade.loaded) {
      syncGradeForm();
      return;
    }
    try {
      const payload = await request("/grade-options");
      grade.fields = payload.fields || [];
      grade.presets = payload.presets || [];
      grade.loaded = true;
      buildGradeSliders();
      fillGradePresets();
    } catch (_error) {
      // Sem as faixas o painel fica sem sliders, mas o editor continua de
      // pe: nao vale derrubar a interface por causa de um GET.
      grade.loaded = false;
    }
    syncGradeForm();
  }

  async function applyGrade(updates, message) {
    if (!state.project) return;
    await mutate(
      `/projects/${editorPath(state.project.projectId)}/grade`,
      { expectedRevision: state.project.revision, ...updates },
      { method: "PUT", context: "Ajuste global", announce: message },
    );
  }

  function onGradeChange(event) {
    if (!state.project) return;
    const target = event.target;
    if (target === $("#editor-grade-enabled")) {
      applyGrade(
        { enabled: target.checked },
        target.checked ? "Camada global ativada." : "Camada global desativada.",
      );
      return;
    }
    if (target.id === "editor-grade-preset") {
      if (!target.value) return;
      applyGrade({ preset: target.value }, "Predefinição aplicada ao vídeo todo.");
      return;
    }
    const key = target.dataset?.gradeField;
    if (!key) return;
    const field = gradeField(key);
    if (!field) return;
    // `change` (e nao `input`): o slider so envia quando o usuario solta,
    // senao cada pixel arrastado viraria uma revisao e um render.
    applyGrade({ [key]: percentToValue(field, target.value) }, "Ajuste global aplicado.");
  }

  function bindGradeEvents() {
    const form = $("#editor-grade-form");
    form?.addEventListener("submit", (event) => event.preventDefault());
    form?.addEventListener("change", onGradeChange);
    form?.addEventListener("input", (event) => {
      const key = event.target?.dataset?.gradeField;
      if (key) syncGradeOutput(key);
    });
    $("#editor-grade-reset")?.addEventListener("click", () => {
      applyGrade({ preset: "neutro", enabled: false }, "Ajuste global zerado.");
    });
  }

  function install() {
    hooks.afterRenderTimeline = (geometryInfo) => {
      const current = geometryInfo || geometry();
      const timeline = $("#editor-timeline");
      if (timeline) {
        timeline.style.setProperty("--editor-timeline-width", `${current.width}px`);
      }
      // 3.3: depois do render reatribui as alcas de trim (o nucleo recria
      // cada botao de clipe a cada render).
      if (state.project) {
        $$("[data-editor-clip]").forEach((button) => {
          const clip = projectClip(button.dataset.editorClip);
          if (clip) attachTrimHandles(button, clip);
        });
      }
      drawPlayhead();
      paintEmptyTracks();
      syncTransportTarget();
    };
    hooks.afterRenderClipInspector = syncClipControls;
    hooks.onSelectClip = () => syncTransportTarget();
    hooks.onProjectChange = (next, previous) => {
      if (!next) return;
      // Onda 7: a camada global mora no projeto, nao no clipe -- precisa
      // seguir a troca de projeto e qualquer revisao nova.
      syncGradeForm();
      if (!previous || previous.projectId !== next.projectId) {
        // Trocar de projeto zera o historico: desfazer algo do projeto
        // anterior nao faz sentido.
        nle.undoStack.length = 0;
        nle.redoStack.length = 0;
        nle.previewRevision = 0;
        const video = $("#editor-timeline-video");
        if (video) {
          video.pause();
          video.removeAttribute("src");
        }
        setPreviewStatus("");
        setPlayhead(0);
        if (next.projectId) fitZoom();
        syncHistoryButtons();
        return;
      }
      if (nle.applyingHistory) return;
      // Qualquer revisao nova entra no historico -- inclusive as feitas pelo
      // nucleo (adicionar da biblioteca, salvar clipe, legendas, voz).
      if (next.revision > previous.revision) {
        pushUndoState(previous);
        schedulePreview();
      }
    };

    // A geometria do nucleo era derivada da duracao; agora vem do zoom.
    hooks.geometry = geometry;

    // 0.1: o /capabilities responde na hora com o cache e sonda o provedor em
    // segundo plano. Se ele ainda estava sondando, perguntamos de novo para
    // a lista de modelos aparecer sem recarregar a pagina.
    scheduleCapabilityRefresh();

    bindDoubleClickEdit();

    bindControls();
    bindShortcuts();
    bindDragAndDrop();
    // Onda 4: Pointer Events para telas touch. Em desktop com mouse o HTML5
    // DnD de bindDragAndDrop continua valendo (sao excluvicos pelo tipo de
    // ponteiro -- aqui so instalamos em dispositivos coarse).
    if (window.matchMedia("(pointer: coarse), (hover: none)").matches) {
      bindPointerDrag();
    }
    bindInspectorControls();
    bindGradeEvents();
    loadGradeOptions();
    setPreviewMode("file");
    syncHistoryButtons();
  }

  function paintEmptyTracks() {
    const video = $('[data-editor-drop-track="video"]');
    if (!video) return;
    const hasClips = Boolean(video.querySelector("[data-editor-clip]"));
    let hint = video.querySelector(".editor-track-hint");
    if (hasClips || !state.project) {
      hint?.remove();
      return;
    }
    if (!hint) {
      hint = document.createElement("div");
      hint.className = "editor-track-hint";
      hint.innerHTML = "<strong>Arraste um vídeo ou imagem aqui</strong><span>Ou use o botão Adicionar na biblioteca.</span>";
      video.appendChild(hint);
    }
  }

  // -- 3.3 trim por arrastar a borda do clipe -------------------------------

  function attachTrimHandles(clipButton, clip) {
    // Botoes vazios nao tem handles; ja existe; o cliente so arrasta borda
    // quando quer aparar a entrada ou saida do clipe.
    if (clipButton.querySelector(".editor-trim-handle")) return;
    if (clipButton.dataset.trimAttached === "1") return;
    clipButton.dataset.trimAttached = "1";
    ["left", "right"].forEach((side) => {
      const handle = document.createElement("span");
      handle.className = `editor-trim-handle ${side}`;
      handle.dataset.trimSide = side;
      handle.draggable = false;
      handle.addEventListener("pointerdown", (event) => startTrim(event, clip, side));
      // Impede que o dragstart do botao pai reordene o clipe.
      handle.addEventListener("dragstart", (event) => event.preventDefault());
      clipButton.appendChild(handle);
    });
  }

  function startTrim(event, clip, side) {
    if (!state.project) return;
    event.preventDefault();
    event.stopPropagation();
    const startX = event.clientX;
    const sourceStart = number(clip.sourceStart);
    const sourceEnd = number(clip.sourceEnd, sourceStart + number(clip.duration));
    const span = Math.max(0.04, sourceEnd - sourceStart);
    const speed = number(clip.speed, 1);
    const minSide = 0.1; // mesmo piso do backend (INVALID_SPLIT_POINT = 0.1)
    const button = event.currentTarget.closest(".editor-timeline-clip");
    const pointerId = event.pointerId;
    const finish = async (eventUp) => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", finish);
      window.removeEventListener("pointercancel", finish);
      if (!button) return;
      button.classList.remove("trimming");
      const deltaSeconds = (eventUp.clientX - startX) / nle.zoom / speed;
      if (Math.abs(deltaSeconds) < 0.01) return;
      // Aponta o inspetor para o clipe aparado: o clique que seleciona pode
      // nao chegar a disparar quando o arraste termina fora do botao.
      state.selectedClipId = clip.clipId;
      if (side === "left") {
        const newSourceStart = Math.max(0, sourceStart + deltaSeconds);
        const newDuration = Math.max(minSide, span - (newSourceStart - sourceStart));
        if (newDuration < minSide) return;
        await patchClip(
          clip,
          { sourceStart: newSourceStart, duration: newDuration },
          "Aparar clipe",
          "Entrada do clipe ajustada.",
        );
      } else {
        const newSourceEnd = sourceEnd + deltaSeconds;
        const newDuration = Math.max(minSide, newSourceEnd - sourceStart);
        await patchClip(
          clip,
          { sourceEnd: newSourceEnd, duration: newDuration },
          "Aparar clipe",
          "Saída do clipe ajustada.",
        );
      }
    };
    const move = (eventMove) => {
      if (!button) return;
      const deltaSeconds = (eventMove.clientX - startX) / nle.zoom / speed;
      if (side === "left") {
        const previewStart = Math.max(0, sourceStart + deltaSeconds);
        const previewSpan = Math.max(minSide, span - (previewStart - sourceStart));
        const left = Math.max(0, number(clip.timelineStart) * nle.zoom + (previewStart - sourceStart) * nle.zoom * speed);
        const width = Math.max(20, previewSpan * nle.zoom * speed);
        button.style.setProperty("--clip-left", `${Math.round(left)}px`);
        button.style.setProperty("--clip-width", `${Math.round(width)}px`);
      } else {
        const previewEnd = sourceEnd + deltaSeconds;
        const previewSpan = Math.max(minSide, previewEnd - sourceStart);
        const width = Math.max(20, previewSpan * nle.zoom * speed);
        button.style.setProperty("--clip-width", `${Math.round(width)}px`);
      }
    };
    button?.classList.add("trimming");
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", finish);
    window.addEventListener("pointercancel", finish);
  }

  // -- 3.3 duplo-clique edita direto ---------------------------------------

  function openClipEditor(clipId) {
    const clip = projectClip(clipId);
    if (!clip) return;
    selectClip(clip.clipId);
    setToolPanel("clip");
    const focusField = clip.track === "text" ? "#editor-clip-text" : "#editor-clip-label";
    // O inspetor e redesenhado logo depois da selecao, entao insistimos
    // um pouco antes de desistir do foco.
    [40, 200].forEach((delay) => {
      window.setTimeout(() => {
        const field = $(focusField);
        if (!field) return;
        // Sem preventScroll o navegador leva a pagana ate o topo para
        // mostrar o campo; queremos o minimo de movimento possivel.
        field.focus({ preventScroll: true });
        if (field.select) field.select();
        const box = field.getBoundingClientRect();
        const visible = box.top >= 0 && box.bottom <= (window.innerHeight || 0);
        if (!visible && field.scrollIntoView) {
          field.scrollIntoView({ block: "nearest" });
        }
      }, delay);
    });
  }

  function bindDoubleClickEdit() {
    // O evento nativo "dblclick" nao chega: o primeiro click seleciona o
    // clipe, o nucleo redesenha a timeline e o botao original sai do DOM
    // antes do segundo click. Entao contamos os clicks nos pelo id do clipe.
    const DOUBLE_CLICK_MS = 450;
    document.addEventListener("click", (event) => {
      const target = event.target && event.target.closest
        ? event.target.closest("[data-editor-clip]")
        : null;
      if (!target) return;
      const clipId = target.dataset.editorClip || "";
      if (!clipId) return;
      const now = Date.now();
      if (nle.lastClickClipId === clipId && now - number(nle.lastClickAt) < DOUBLE_CLICK_MS) {
        nle.lastClickClipId = "";
        nle.lastClickAt = 0;
        openClipEditor(clipId);
        return;
      }
      nle.lastClickClipId = clipId;
      nle.lastClickAt = now;
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", install, { once: true });
  } else {
    install();
  }
})();
