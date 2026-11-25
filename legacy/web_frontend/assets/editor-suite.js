(function () {
  "use strict";

  const TERMINAL_JOB_STATES = new Set(["completed", "failed", "canceled", "interrupted"]);
  const TRACK_LABELS = {
    video: "Vídeo",
    voice: "Voz",
    music: "Música",
    sfx: "SFX",
    text: "Texto",
    overlay: "Sobreposição",
  };

  const state = {
    initialized: false,
    active: false,
    apiRoot: "/api/editor",
    studioBase: "",
    notify: null,
    capabilities: null,
    voices: null,
    projects: [],
    project: null,
    selectedAssetId: "",
    selectedClipId: "",
    assetKind: "",
    panel: "clip",
    pendingProposal: null,
    pendingProposalId: "",
    pendingProposalRevision: 0,
    analysis: null,
    pendingInstruction: "",
    activeJobId: "",
    activeJobProjectId: "",
    pollController: null,
    captionJobBusy: false,
    previewEnd: null,
    captionHighlightTimer: null,
  };

  const $ = (selector) => document.querySelector(selector);
  const $$ = (selector) => Array.from(document.querySelectorAll(selector));

  // Ganchos para o modulo de edicao (editor-nle.js): undo, atalhos, zoom,
  // arrastar e soltar e preview composto moram la, mas precisam reagir ao
  // que este nucleo desenha. Nenhum deles e obrigatorio.
  const hooks = {
    afterRenderTimeline: null,
    afterRenderClipInspector: null,
    onProjectChange: null,
    onSelectClip: null,
  };

  // Onda 4: modais acessiveis (substituem window.prompt/confirm). Se
  // editor-ui.js nao estiver disponivel por algum motivo (cache antigo),
  // cai para os nativos -- ainda funcional, so perde a11y.
  const editorUI = (typeof window !== "undefined") ? window.MaestroEditorUI : null;
  const showDialog = editorUI ? editorUI.mountDialog(document.body) : null;
  async function dialogConfirm(options) {
    if (showDialog) {
      const r = await showDialog(options);
      return r.ok;
    }
    return window.confirm(options.message || options.title || "");
  }
  async function dialogPrompt(options) {
    if (showDialog) {
      const r = await showDialog(options);
      if (!r.ok) return null;
      return r.values;
    }
    const first = (options.fields || [])[0];
    if (first) {
      const v = window.prompt(
        (options.title || "") + (options.message ? "\n" + options.message : ""),
        first.value != null ? String(first.value) : ""
      );
      return v == null ? null : { [first.id]: v };
    }
    return null;
  }

  class EditorApiError extends Error {
    constructor(message, options = {}) {
      super(message);
      this.name = "EditorApiError";
      this.status = options.status || 0;
      this.code = options.code || "";
      this.details = options.details;
    }
  }

  function html(value) {
    return String(value ?? "").replace(/[&<>"']/g, (character) => ({
      "&": "&amp;",
      "<": "&lt;",
      ">": "&gt;",
      '"': "&quot;",
      "'": "&#39;",
    }[character]));
  }

  function editorPath(value) {
    return encodeURIComponent(String(value || ""));
  }

  function number(value, fallback = 0) {
    const parsed = Number(value);
    return Number.isFinite(parsed) ? parsed : fallback;
  }

  function clamp(value, minimum, maximum, fallback = minimum) {
    return Math.min(maximum, Math.max(minimum, number(value, fallback)));
  }

  function elevenLabsCapability() {
    const voice = state.voices || state.capabilities?.voice || {};
    const capability = voice.elevenlabs
      || voice.providers?.elevenlabs
      || voice.cloud?.elevenlabs
      || {};
    const configured = Boolean(
      capability.configured
      ?? capability.apiKeyConfigured
      ?? capability.available,
    );
    return {
      ...capability,
      configured,
      enabled: configured && capability.enabled !== false,
      voices: Array.isArray(capability.voices) ? capability.voices : [],
      models: Array.isArray(capability.models) ? capability.models : [],
    };
  }

  function hasElevenLabsCloud() {
    const capability = elevenLabsCapability();
    return capability.configured && capability.enabled;
  }

  /* Nome curto do provedor de IA ativo. O backend manda o rotulo completo do
     catalogo ("Servidor local (llama.cpp / Hermes / KoboldCpp)"); o chip de
     recursos precisa de algo que caiba numa linha. */
  function shortProviderName(assistant) {
    const raw = String(assistant?.providerLabel || assistant?.provider || "").trim();
    if (!raw) return "IA local";
    const short = raw.split(" (")[0].split(" — ")[0].split(" - ")[0].trim();
    return short || "IA local";
  }

  /* Estado real do copiloto, em um lugar so.

     Antes a interface perguntava `assistant.ollama`, que e falso para todo
     provedor local que nao seja Ollama nem LM Studio. Nesta maquina o
     provedor e `local-openai` (llama.cpp na 8080) com um modelo carregado:
     o editor anunciava "Ollama sem modelo" e acendia o alerta enquanto o
     painel do copiloto dizia "1 modelo(s) Ollama disponivel(is)". Dois
     textos contraditorios na mesma tela. Agora a prontidao vem da lista de
     modelos e o nome vem do provedor. */
  function assistantStatus(assistant = {}) {
    const models = Array.isArray(assistant.models) ? assistant.models : [];
    const disabled = assistant.disabled === true || assistant.mode === "none";
    const configured = assistant.configured !== false;
    const probing = assistant.probing === true;
    return {
      models,
      disabled,
      configured,
      probing,
      ready: configured && !disabled && models.length > 0,
      name: shortProviderName(assistant),
      providerLabel: String(assistant.providerLabel || assistant.provider || "").trim(),
    };
  }

  function formatTime(value) {
    const seconds = Math.max(0, number(value));
    const whole = Math.floor(seconds);
    const hours = Math.floor(whole / 3600);
    const minutes = Math.floor((whole % 3600) / 60);
    const remainder = whole % 60;
    if (hours) {
      return `${String(hours).padStart(2, "0")}:${String(minutes).padStart(2, "0")}:${String(remainder).padStart(2, "0")}`;
    }
    return `${String(minutes).padStart(2, "0")}:${String(remainder).padStart(2, "0")}`;
  }

  function formatBytes(value) {
    const bytes = Math.max(0, number(value));
    if (bytes >= 1024 ** 3) return `${(bytes / (1024 ** 3)).toFixed(1)} GB`;
    if (bytes >= 1024 ** 2) return `${(bytes / (1024 ** 2)).toFixed(1)} MB`;
    if (bytes >= 1024) return `${Math.round(bytes / 1024)} KB`;
    return `${bytes} B`;
  }

  function announce(message, tone = "") {
    if (typeof state.notify === "function") state.notify(message);
    const summary = $("#editor-project-summary");
    if (summary) {
      summary.textContent = message;
      summary.dataset.tone = tone;
    }
  }

  function setBusy(button, busy, label = "Processando") {
    if (!button) return;
    button.setAttribute("aria-busy", busy ? "true" : "false");
    if (busy) {
      if (!button.dataset.editorLabel) button.dataset.editorLabel = button.textContent;
      button.textContent = label;
      button.disabled = true;
    } else {
      button.textContent = button.dataset.editorLabel || button.textContent;
      delete button.dataset.editorLabel;
      button.disabled = false;
    }
  }

  function setSuiteBusy(busy) {
    const effectiveBusy = Boolean(busy || state.captionJobBusy);
    $("#editor-suite")?.setAttribute("aria-busy", effectiveBusy ? "true" : "false");
  }

  function stopActiveJobPolling() {
    state.pollController?.abort();
    state.pollController = null;
    state.activeJobId = "";
    state.activeJobProjectId = "";
    state.captionJobBusy = false;
    setSuiteBusy(false);
    $("#editor-job-panel")?.classList.add("hidden");
  }

  function guardCaptionMutation() {
    if (!state.captionJobBusy) return false;
    announce(
      "Aguarde a conclusão das legendas antes de alterar este projeto.",
      "warn",
    );
    return true;
  }

  async function request(path, options = {}) {
    const method = options.method || "GET";
    const headers = new Headers(options.headers || {});
    let body = options.body;
    if (body && !(body instanceof FormData) && typeof body !== "string") {
      headers.set("Content-Type", "application/json");
      body = JSON.stringify(body);
    }
    let response;
    try {
      response = await fetch(`${state.apiRoot}${path}`, {
        method,
        headers,
        body,
        signal: options.signal,
      });
    } catch (error) {
      if (error?.name === "AbortError") throw error;
      throw new EditorApiError("Não foi possível acessar o Editor local.");
    }
    const contentType = response.headers.get("Content-Type") || "";
    let payload = null;
    if (contentType.includes("application/json")) {
      payload = await response.json().catch(() => null);
    } else {
      const text = await response.text();
      payload = text ? { raw: text } : {};
    }
    if (!response.ok) {
      const validation = Array.isArray(payload?.detail)
        ? payload.detail.map((item) => item.msg).filter(Boolean).join("; ")
        : "";
      throw new EditorApiError(
        payload?.error?.message || validation || payload?.detail || response.statusText || "Falha no Editor.",
        {
          status: response.status,
          code: payload?.error?.code || "",
          details: payload?.error?.details,
        },
      );
    }
    return payload || {};
  }

  function resolveContentUrl(path, download = false) {
    if (!path) return "";
    let result = String(path);
    if (!/^https?:\/\//i.test(result)) {
      result = result.startsWith("/api/editor/")
        ? `${state.studioBase}${result}`
        : `${state.apiRoot}${result.startsWith("/") ? "" : "/"}${result}`;
    }
    if (download) result += `${result.includes("?") ? "&" : "?"}download=true`;
    return result;
  }

  function projectAsset(assetId) {
    return state.project?.assets?.find((asset) => asset.assetId === assetId) || null;
  }

  function projectClip(clipId) {
    return state.project?.clips?.find((clip) => clip.clipId === clipId) || null;
  }

  // 1.6: o cliente nao sabe o que e REVISION_CONFLICT nem FF_PROBE_UNAVAILABLE.
  // Cada codigo tecnico vira uma frase do mundo dele.
  const FRIENDLY_ERRORS = {
    REVISION_CONFLICT: "O projeto mudou em outra tela. Recarregando a versão mais recente.",
    INVALID_SPLIT_POINT: "Escolha um ponto no meio do clipe — cada lado precisa ter mais de 0,1 segundo.",
    INVALID_DURATION: "O clipe ficou curto demais. Ajuste o corte e tente de novo.",
    TRIM_OUT_OF_RANGE: "O corte passa do fim do arquivo original.",
    EMPTY_TIMELINE: "Adicione um vídeo ou imagem na timeline primeiro.",
    CLIP_NOT_FOUND: "Esse clipe não existe mais. Atualizei a timeline.",
    ASSET_NOT_FOUND: "Não achei o arquivo original. Ele pode ter sido removido da pasta do projeto.",
    INVALID_ASSET_KIND: "Esse arquivo não cabe nesta trilha.",
    UNSUPPORTED_MEDIA: "Esse tipo de arquivo não é aceito. Use vídeo, áudio ou imagem.",
    UPLOAD_TOO_LARGE: "O arquivo é grande demais para o limite configurado.",
    INVALID_MEDIA: "O arquivo parece corrompido ou não é uma mídia válida.",
    FFPROBE_UNAVAILABLE: "O FFprobe não está disponível. Rode o INSTALAR.bat novamente.",
    RENDER_FAILED: "O FFmpeg não conseguiu exportar. Veja o detalhe técnico abaixo.",
    LOW_DISK_SPACE: "Falta espaço em disco. Libere pelo menos 512 MB e tente de novo.",
    NVENC_UNAVAILABLE: "A placa de vídeo não está disponível para exportar. Use o modo CPU.",
    OFFLINE_ASR_UNAVAILABLE: "As legendas automáticas não estão instaladas nesta máquina.",
    NO_SPEECH_DETECTED: "Não ouvi fala nesse áudio. Escolha outro trecho.",
    TOO_MANY_CLIPS: "Este projeto chegou ao limite de clipes.",
    PREVIEW_NOT_READY: "O preview ainda não foi gerado.",
    JOB_ABORTED: "Essa tarefa parou sem terminar. Tente de novo.",
    AI_DISABLED: "Nenhum modelo de IA coube nesta máquina.",
    AI_NOT_CONFIGURED: "A IA ainda não foi configurada.",
    INVALID_PROJECT: "Não consegui restaurar esse estado. Ele pode estar corrompido.",
    NOT_FOUND: "Esse item não existe mais. Atualizei a lista.",
    PROJECT_DELETE_FAILED: "Não consegui apagar a pasta do projeto — algum arquivo está em uso. Feche o player e tente de novo.",
  };

  function friendlyMessage(error) {
    if (!error) return "falha inesperada";
    const mapped = FRIENDLY_ERRORS[error.code];
    if (!mapped) return error.message || "falha inesperada";
    return mapped;
  }

  async function handleError(error, context = "Operação") {
    if (error?.name === "AbortError") return;
    const message = friendlyMessage(error);
    if (error?.code === "REVISION_CONFLICT" && state.project?.projectId) {
      announce(message, "warn");
      await loadProject(state.project.projectId).catch(() => {});
      return;
    }
    if (error?.code === "CLIP_NOT_FOUND" && state.project?.projectId) {
      announce(message, "warn");
      await loadProject(state.project.projectId).catch(() => {});
      return;
    }
    announce(`${context}: ${message}`, "bad");
  }

  function renderCapabilityStatus() {
    const target = $("#editor-capability-status");
    if (!target) return;
    if (!state.capabilities) {
      target.className = "editor-capability";
      target.textContent = "Verificando recursos locais";
      return;
    }
    const editor = state.capabilities.editor || {};
    const voice = state.capabilities.voice || {};
    const captions = state.capabilities.captions || {};
    const assistant = assistantStatus(state.capabilities.assistant || {});
    const cloudVoiceReady = hasElevenLabsCloud();
    const pieces = [
      editor.ffmpeg ? "FFmpeg pronto" : "FFmpeg indisponível",
      editor.nvenc ? "NVENC disponível" : "CPU como padrão",
      voice.system?.installed || voice.chatterbox?.installed || cloudVoiceReady
        ? "voz com IA pronta"
        : "voz indisponível",
      assistant.disabled
        ? "copiloto desligado"
        : assistant.ready
          ? `${assistant.name} pronto`
          : assistant.probing
            ? `${assistant.name} verificando`
            : `${assistant.name} sem modelo`,
      captions.offlineCpuAsr ? "legendas CPU prontas" : "legendas offline indisponíveis",
    ];
    target.textContent = pieces.join(" · ");
    target.className = `editor-capability ${editor.ffmpeg ? (assistant.ready ? "ok" : "warn") : "bad"}`;
  }

  async function loadCapabilities() {
    try {
      state.capabilities = await request("/capabilities");
      renderCapabilityStatus();
      renderCapabilityControls();
    } catch (error) {
      const target = $("#editor-capability-status");
      if (target) {
        target.className = "editor-capability bad";
        target.textContent = error.message;
      }
    }
  }

  function renderProjectOptions(preferredId = "") {
    const select = $("#editor-project-select");
    if (!select) return;
    const activeId = preferredId || state.project?.projectId || "";
    select.innerHTML = [
      '<option value="">Selecione ou crie um projeto</option>',
      ...state.projects.map((project) => (
        `<option value="${html(project.projectId)}">${html(project.name)} · ${project.clipCount || 0} clipes</option>`
      )),
    ].join("");
    select.value = state.projects.some((project) => project.projectId === activeId) ? activeId : "";
  }

  async function loadProjects(options = {}) {
    const select = $("#editor-project-select");
    if (select) select.disabled = true;
    try {
      const payload = await request("/projects?page=1&pageSize=100");
      state.projects = payload.items || [];
      let preferredId = options.preferredId || state.project?.projectId || "";
      if (!preferredId) {
        try {
          preferredId = window.localStorage.getItem("maestro-editor-project") || "";
        } catch (_error) {
          preferredId = "";
        }
      }
      renderProjectOptions(preferredId);
      if (preferredId && state.projects.some((project) => project.projectId === preferredId)) {
        await loadProject(preferredId);
      } else if (options.openFirst && state.projects[0]) {
        await loadProject(state.projects[0].projectId);
      } else if (!state.project) {
        renderProject();
      }
    } catch (error) {
      await handleError(error, "Projetos");
    } finally {
      if (select) select.disabled = false;
    }
  }

  async function loadProject(projectId, options = {}) {
    if (!projectId) {
      stopActiveJobPolling();
      state.project = null;
      state.selectedAssetId = "";
      state.selectedClipId = "";
      renderProject();
      return;
    }
    if (
      (state.project?.projectId && state.project.projectId !== projectId)
      || (state.activeJobProjectId && state.activeJobProjectId !== projectId)
    ) {
      stopActiveJobPolling();
    }
    if (!options.silent) setSuiteBusy(true);
    try {
      const payload = await request(`/projects/${editorPath(projectId)}`);
      setProject(payload.project);
      await resumeActiveJob();
    } catch (error) {
      await handleError(error, "Abrir projeto");
    } finally {
      if (!options.silent) setSuiteBusy(false);
    }
  }

  function setProject(project) {
    const nextProjectId = project?.projectId || "";
    if (
      (state.project?.projectId && state.project.projectId !== nextProjectId)
      || (state.activeJobProjectId && state.activeJobProjectId !== nextProjectId)
    ) {
      stopActiveJobPolling();
    }
    const previous = state.project;
    if (previous?.projectId !== nextProjectId) {
      state.pendingProposal = null;
      state.pendingProposalId = "";
      state.pendingProposalRevision = 0;
      state.analysis = null;
    }
    state.project = project || null;
    if (state.selectedClipId && !projectClip(state.selectedClipId)) state.selectedClipId = "";
    if (state.selectedAssetId && !projectAsset(state.selectedAssetId)) state.selectedAssetId = "";
    if (typeof hooks.onProjectChange === "function") {
      try {
        hooks.onProjectChange(state.project, previous);
      } catch (_error) {
        // Um ganho nunca pode derrubar o carregamento do projeto.
      }
    }
    if (project?.projectId) {
      try {
        window.localStorage.setItem("maestro-editor-project", project.projectId);
      } catch (_error) {
        // O editor continua sem persistência de preferência quando o WebView bloqueia storage.
      }
      renderProjectOptions(project.projectId);
    }
    renderProject();
    renderCopilotProposal();
    refreshAnalysis();
    if (project && previous?.projectId !== project.projectId && !project.clips?.length) setToolPanel("copilot");
  }

  function projectSummaryText() {
    if (!state.project) return "Selecione um projeto para abrir a biblioteca e a timeline.";
    const settings = state.project.settings || {};
    return [
      `Revisão ${state.project.revision}`,
      `${settings.width || 0}×${settings.height || 0}`,
      `${number(settings.fps).toLocaleString("pt-BR")} FPS`,
      `${state.project.assets?.length || 0} arquivos`,
      `${state.project.clips?.length || 0} clipes`,
      formatTime(state.project.duration),
    ].join(" · ");
  }

  function renderProject() {
    const hasProject = Boolean(state.project?.projectId);
    const summary = $("#editor-project-summary");
    if (summary) summary.textContent = projectSummaryText();
    const rename = $("#editor-project-rename");
    if (rename) rename.disabled = !hasProject;
    const remove = $("#editor-project-delete");
    if (remove) remove.disabled = !hasProject;
    updateUploadButton();
    const select = $("#editor-project-select");
    if (select && hasProject) {
      select.value = state.project.projectId;
      const option = Array.from(select.options).find(item => item.value === state.project.projectId);
      if (option) option.textContent = `${state.project.name} · ${state.project.clips?.length || 0} clipes`;
    }
    const stage = $("#editor-preview-stage");
    const settings = state.project?.settings;
    if (stage && settings?.width && settings?.height) {
      stage.style.setProperty("--editor-aspect", `${settings.width} / ${settings.height}`);
    }
    renderLibrary();
    renderTimeline();
    renderClipInspector();
    renderExports();
    renderCaptionControls();
    syncExportSourceOptions();
    updateProjectBoundControls();
  }

  function updateProjectBoundControls() {
    const hasProject = Boolean(state.project);
    const selectedVoiceEngine = $("#editor-voice-engine")?.value || "auto";
    const hasLocalVoice = Boolean(
      state.voices?.chatterbox?.installed || state.voices?.system?.installed,
    );
    const hasVoice = selectedVoiceEngine === "elevenlabs_cloud"
      ? hasElevenLabsCloud()
      : selectedVoiceEngine === "chatterbox"
        ? Boolean(state.voices?.chatterbox?.installed)
        : selectedVoiceEngine === "system"
          ? Boolean(state.voices?.system?.installed)
          : hasLocalVoice;
    const hasModel = Boolean(state.capabilities?.assistant?.models?.length);
    const hasFfmpeg = state.capabilities ? Boolean(state.capabilities.editor?.ffmpeg) : true;
    const hasVideoClip = Boolean(state.project?.clips?.some((clip) => clip.track === "video"));
    if ($("#editor-voice-generate")) $("#editor-voice-generate").disabled = !hasProject || !hasVoice;
    if ($("#editor-voice-preview")) $("#editor-voice-preview").disabled = !hasProject || !hasVoice;
    if ($("#editor-copilot-review")) $("#editor-copilot-review").disabled = !hasProject || !hasModel;
    if ($("#editor-export-submit")) {
      $("#editor-export-submit").disabled = !hasProject || !hasFfmpeg || !hasVideoClip;
    }
    if ($("#editor-capcut-handoff-submit")) {
      $("#editor-capcut-handoff-submit").disabled = !hasProject;
    }
    if ($("#editor-timeline-refresh")) $("#editor-timeline-refresh").disabled = !hasProject;
    syncCaptionSource();
  }

  async function createProject(event) {
    event.preventDefault();
    const button = $("#editor-project-create");
    const format = ($("#editor-project-format")?.value || "1920x1080").split("x");
    const body = {
      name: $("#editor-project-name")?.value.trim() || "Novo projeto",
      width: number(format[0], 1920),
      height: number(format[1], 1080),
      fps: number($("#editor-project-fps")?.value, 30),
    };
    try {
      setBusy(button, true, "Criando");
      const payload = await request("/projects", { method: "POST", body });
      closeProjectCreate();
      setProject(payload.project);
      await loadProjects({ preferredId: payload.project.projectId });
      announce(`Projeto “${payload.project.name}” criado.`, "ok");
    } catch (error) {
      await handleError(error, "Criar projeto");
    } finally {
      setBusy(button, false);
    }
  }

  function openProjectCreate() {
    $("#editor-project-create-form")?.classList.remove("hidden");
    $("#editor-project-new-toggle")?.setAttribute("aria-expanded", "true");
    $("#editor-project-name")?.focus();
  }

  function closeProjectCreate({ restoreFocus = false } = {}) {
    $("#editor-project-create-form")?.classList.add("hidden");
    $("#editor-project-new-toggle")?.setAttribute("aria-expanded", "false");
    if (restoreFocus) $("#editor-project-new-toggle")?.focus();
  }

  async function renameProject() {
    if (!state.project) return;
    if (guardCaptionMutation()) return;
    const result = await dialogPrompt({
      title: "Renomear projeto",
      message: "Escolha um novo nome para o projeto.",
      fields: [
        {
          id: "name",
          label: "Nome",
          value: state.project.name || "",
          placeholder: "Novo nome do projeto",
          maxLength: 120,
          required: true,
        },
      ],
      confirmLabel: "Salvar",
      cancelLabel: "Cancelar",
    });
    if (!result) return;
    const name = String(result.name || "").trim();
    if (!name || name === state.project.name) return;
    const button = $("#editor-project-rename");
    try {
      setBusy(button, true, "Salvando");
      const payload = await request(`/projects/${editorPath(state.project.projectId)}`, {
        method: "PATCH",
        body: { expectedRevision: state.project.revision, name },
      });
      setProject(payload.project);
      await loadProjects({ preferredId: payload.project.projectId });
      announce("Projeto renomeado.", "ok");
    } catch (error) {
      await handleError(error, "Renomear projeto");
    } finally {
      setBusy(button, false);
    }
  }

  async function deleteProject() {
    if (!state.project) return;
    if (guardCaptionMutation()) return;
    const name = state.project.name || "este projeto";
    const result = await dialogPrompt({
      title: "Excluir projeto",
      message: `Excluir "${name}" e toda a mídia dele?\nEsta ação não desfaz.`,
      fields: [
        {
          id: "confirm",
          label: `Digite EXCLUIR para confirmar`,
          placeholder: "EXCLUIR",
          autocomplete: "off",
          maxLength: 16,
          required: true,
        },
      ],
      requireText: "EXCLUIR",
      confirmField: "confirm",
      confirmLabel: "Excluir definitivamente",
      cancelLabel: "Cancelar",
      tone: "danger",
    });
    if (!result) return;
    const button = $("#editor-project-delete");
    const removedId = state.project.projectId;
    try {
      setBusy(button, true, "Excluindo");
      stopActiveJobPolling();
      await request(`/projects/${editorPath(removedId)}`, { method: "DELETE" });
      try {
        if (window.localStorage.getItem("maestro-editor-project") === removedId) {
          window.localStorage.removeItem("maestro-editor-project");
        }
      } catch (_error) {
        // localStorage pode estar bloqueado; nao e essencial.
      }
      await loadProject("");
      await loadProjects({ openFirst: state.projects.length > 0 });
      announce("Projeto excluído.", "ok");
    } catch (error) {
      await handleError(error, "Excluir projeto");
    } finally {
      setBusy(button, false);
    }
  }

  async function uploadAssets(event) {
    event.preventDefault();
    if (!state.project) return announce("Abra um projeto antes de enviar mídia.", "warn");
    if (guardCaptionMutation()) return;
    const files = Array.from($("#editor-upload-files")?.files || []);
    if (!files.length) return announce("Escolha ao menos um arquivo.", "warn");
    const form = new FormData();
    files.forEach((file) => form.append("files", file));
    const button = $("#editor-upload-submit");
    try {
      setBusy(button, true, "Enviando");
      setSuiteBusy(true);
      const payload = await request(`/projects/${editorPath(state.project.projectId)}/assets`, {
        method: "POST",
        body: form,
      });
      setProject(payload.project);
      $("#editor-upload-form")?.reset();
      announce(`${payload.assets?.length || files.length} arquivo(s) adicionado(s).`, "ok");
    } catch (error) {
      await handleError(error, "Enviar mídia");
      if (state.project?.projectId) await loadProject(state.project.projectId, { silent: true });
    } finally {
      setBusy(button, false);
      setSuiteBusy(false);
      updateUploadButton();
    }
  }

  function updateUploadButton() {
    const files = Array.from($("#editor-upload-files")?.files || []);
    const hasProject = Boolean(state.project?.projectId);
    const button = $("#editor-upload-submit");
    if (button) button.disabled = files.length === 0;
    const action = $(".editor-upload-action");
    if (action) action.textContent = files.length ? `${files.length} selecionado(s)` : "Escolher";
    const hint = $("#editor-upload-hint");
    if (hint) {
      if (files.length && !hasProject) {
        hint.textContent = "Nenhum projeto aberto. Crie ou escolha um projeto na barra de cima para importar.";
        hint.classList.add("is-active");
        hint.hidden = false;
      } else {
        hint.classList.remove("is-active");
        hint.hidden = true;
      }
    }
  }

  function renderLibrary() {
    const grid = $("#editor-library-grid");
    const count = $("#editor-library-count");
    if (!grid || !count) return;
    if (!state.project) {
      count.textContent = "Nenhum projeto aberto";
      grid.innerHTML = '<div class="editor-empty" role="status">Crie ou selecione um projeto para importar e ver os arquivos.</div>';
      return;
    }
    const allAssets = state.project.assets || [];
    const assets = state.assetKind
      ? allAssets.filter((asset) => asset.kind === state.assetKind)
      : allAssets;
    count.textContent = `${allAssets.length} arquivo(s) · ${assets.length} neste filtro`;
    if (!assets.length) {
      grid.innerHTML = '<div class="editor-empty" role="status">Nenhum arquivo neste filtro.</div>';
      return;
    }
    grid.innerHTML = assets.map((asset) => {
      const contentUrl = resolveContentUrl(asset.url);
      const downloadUrl = resolveContentUrl(asset.url, true);
      const preview = asset.kind === "image"
        ? `<img src="${html(contentUrl)}" alt="" loading="lazy">`
        : `<span class="editor-asset-kind">${html(asset.kind === "video" ? "VÍDEO" : "ÁUDIO")}</span>`;
      return `
        <article class="editor-asset-card" role="listitem" draggable="true" data-editor-drag-asset="${html(asset.assetId)}">
          <button class="editor-asset-preview" type="button" data-editor-preview-asset="${html(asset.assetId)}" aria-label="Visualizar ${html(asset.name)}">
            ${preview}
          </button>
          <div class="editor-asset-copy">
            <strong title="${html(asset.name)}">${html(asset.name)}</strong>
            <small>${html(formatTime(asset.duration))} · ${html(formatBytes(asset.size))}</small>
            <div class="editor-asset-actions">
              <button class="btn secondary" type="button" data-editor-add-asset="${html(asset.assetId)}">Adicionar</button>
              <a class="btn secondary" href="${html(downloadUrl)}" download aria-label="Baixar ${html(asset.name)}">↓</a>
            </div>
          </div>
        </article>
      `;
    }).join("");
  }

  function selectAssetKind(button) {
    state.assetKind = button.dataset.editorKind || "";
    $$("[data-editor-kind]").forEach((item) => {
      const active = item === button;
      item.classList.toggle("active", active);
      item.setAttribute("aria-pressed", active ? "true" : "false");
    });
    renderLibrary();
  }

  function timelineGeometry() {
    // 1.4: o zoom e estado do modulo de edicao, nao derivado da duracao.
    if (typeof hooks.geometry === "function") {
      try {
        return hooks.geometry();
      } catch (_error) {
        // Cai na geometria padrao se o modulo de edicao falhar.
      }
    }
    const duration = Math.max(15, number(state.project?.duration));
    const pixelsPerSecond = duration > 900 ? 8 : duration > 300 ? 12 : duration > 120 ? 20 : 40;
    return {
      duration,
      pixelsPerSecond,
      width: Math.min(30000, Math.max(640, Math.ceil(duration * pixelsPerSecond) + 40)),
    };
  }

  function renderTimelineRuler(geometry) {
    const ruler = $("#editor-timeline-ruler");
    if (!ruler) return;
    const step = geometry.duration > 900 ? 120
      : geometry.duration > 300 ? 60
        : geometry.duration > 120 ? 30
          : geometry.duration > 60 ? 10
            : 5;
    const labels = [];
    for (let second = 0; second <= geometry.duration; second += step) {
      labels.push(
        `<span class="editor-ruler-label" style="left:${Math.round(second * geometry.pixelsPerSecond)}px">${html(formatTime(second))}</span>`,
      );
    }
    ruler.innerHTML = labels.join("");
  }

  function renderTimeline() {
    const timeline = $("#editor-timeline");
    const meta = $("#editor-timeline-meta");
    if (!timeline || !meta) return;
    const geometry = timelineGeometry();
    timeline.style.setProperty("--editor-timeline-width", `${geometry.width}px`);
    renderTimelineRuler(geometry);
    const clips = state.project?.clips || [];
    meta.textContent = `${clips.length} clipe(s) · ${formatTime(state.project?.duration || 0)}`;
    Object.keys(TRACK_LABELS).forEach((track) => {
      const target = $(`[data-editor-track="${track}"]`);
      if (!target) return;
      const trackClips = clips.filter((clip) => clip.track === track);
      target.innerHTML = trackClips.map((clip) => {
        const asset = projectAsset(clip.assetId);
        const label = clip.label || asset?.name || (track === "text" ? clip.text : "Clipe");
        const left = Math.max(0, number(clip.timelineStart) * geometry.pixelsPerSecond);
        const width = Math.max(44, number(clip.duration, 0.05) * geometry.pixelsPerSecond);
        const active = clip.clipId === state.selectedClipId;
        return `
          <button
            class="editor-timeline-clip${active ? " active" : ""}"
            type="button"
            draggable="true"
            data-editor-clip="${html(clip.clipId)}"
            data-editor-drag-clip="${html(clip.clipId)}"
            data-track="${html(track)}"
            aria-pressed="${active ? "true" : "false"}"
            style="--clip-left:${Math.round(left)}px;--clip-width:${Math.round(width)}px"
            title="${html(label)} · ${html(formatTime(clip.duration))}"
          >
            <strong>${html(label)}</strong>
            <small>${html(formatTime(clip.timelineStart))} · ${html(formatTime(clip.duration))}</small>
          </button>
        `;
      }).join("");
    });
    if (typeof hooks.afterRenderTimeline === "function") {
      try {
        hooks.afterRenderTimeline(geometry);
      } catch (_error) {
        // O editor continua utilizavel mesmo se o modulo de edicao falhar.
      }
    }
  }

  function renderClipInspector() {
    const clip = projectClip(state.selectedClipId);
    const empty = $("#editor-clip-empty");
    const form = $("#editor-clip-form");
    if (!empty || !form) return;
    if (!clip) {
      empty.classList.remove("hidden");
      form.classList.add("hidden");
      if (typeof hooks.afterRenderClipInspector === "function") {
        try {
          hooks.afterRenderClipInspector(null);
        } catch (_error) {
          // Ignora falha do modulo de edicao.
        }
      }
      return;
    }
    const asset = projectAsset(clip.assetId);
    const isText = clip.track === "text";
    const isImage = asset?.kind === "image";
    // Onda 6: sobreposicao e imagem/video sobre o quadro -- nao tem audio.
    const isOverlay = clip.track === "overlay";
    empty.classList.add("hidden");
    form.classList.remove("hidden");
    $("#editor-clip-track").textContent = TRACK_LABELS[clip.track] || clip.track;
    $("#editor-clip-name").textContent = clip.label || asset?.name || "Clipe";
    $("#editor-clip-label").value = clip.label || "";
    $("#editor-clip-text").value = clip.text || "";
    $("#editor-clip-text-field").classList.toggle("hidden", !isText);
    $("#editor-clip-source-start").value = number(clip.sourceStart).toFixed(2);
    $("#editor-clip-source-end").value = number(clip.sourceEnd).toFixed(2);
    $("#editor-clip-timeline-start").value = number(clip.timelineStart).toFixed(2);
    $("#editor-clip-duration").value = number(clip.duration).toFixed(2);
    $("#editor-clip-volume").value = number(clip.volume, 1);
    $("#editor-clip-volume-value").textContent = `${Math.round(number(clip.volume, 1) * 100)}%`;
    $("#editor-clip-muted").checked = Boolean(clip.muted);
    $("#editor-clip-source-start").disabled = isText || isImage;
    $("#editor-clip-source-end").disabled = isText || isImage;
    $("#editor-clip-timeline-start").disabled = clip.track === "video";
    $("#editor-clip-duration").disabled = !isText && !isImage;
    $("#editor-clip-volume").disabled = isText || isOverlay;
    $("#editor-clip-muted").disabled = isText || isOverlay;
    const videoClips = (state.project?.clips || []).filter((item) => item.track === "video");
    const videoIndex = videoClips.findIndex((item) => item.clipId === clip.clipId);
    $("#editor-clip-earlier").disabled = clip.track !== "video" || videoIndex <= 0;
    $("#editor-clip-later").disabled = clip.track !== "video" || videoIndex < 0 || videoIndex >= videoClips.length - 1;
    if (typeof hooks.afterRenderClipInspector === "function") {
      try {
        hooks.afterRenderClipInspector(clip);
      } catch (_error) {
        // Idem: falha no modulo de edicao nao derruba o inspetor.
      }
    }
  }

  function clearPreview() {
    ["#editor-preview-video", "#editor-preview-audio"].forEach((selector) => {
      const media = $(selector);
      if (!media) return;
      media.pause();
      media.removeAttribute("src");
      media.load();
      media.classList.add("hidden");
    });
    const image = $("#editor-preview-image");
    if (image) {
      image.removeAttribute("src");
      image.classList.add("hidden");
    }
    $("#editor-preview-text")?.classList.add("hidden");
    $("#editor-preview-empty")?.classList.remove("hidden");
    $("#editor-preview-download")?.classList.add("hidden");
    $("#editor-preview-play").disabled = true;
    $("#editor-preview-scrubber").disabled = true;
    $("#editor-preview-scrubber").value = "0";
    $("#editor-preview-scrubber").max = "0";
    $("#editor-preview-time").textContent = "00:00 / 00:00";
    state.previewEnd = null;
  }

  function showPreview(asset, clip = null) {
    clearPreview();
    if (!asset && clip?.track === "text") {
      const text = $("#editor-preview-text");
      text.textContent = clip.text || "";
      text.classList.remove("hidden");
      $("#editor-preview-empty").classList.add("hidden");
      $("#editor-preview-meta").textContent = clip.label || "Texto";
      return;
    }
    if (!asset) return;
    const url = resolveContentUrl(asset.url);
    const start = clip ? number(clip.sourceStart) : 0;
    const end = clip ? number(clip.sourceEnd, asset.duration) : number(asset.duration);
    state.previewEnd = end > start ? end : null;
    $("#editor-preview-empty").classList.add("hidden");
    $("#editor-preview-meta").textContent = [
      asset.name,
      TRACK_LABELS[clip?.track] || asset.kind,
      formatTime(clip?.duration ?? asset.duration),
    ].filter(Boolean).join(" · ");
    const download = $("#editor-preview-download");
    download.href = resolveContentUrl(asset.url, true);
    download.download = asset.name || "";
    download.classList.remove("hidden");
    if (asset.kind === "video") {
      const media = $("#editor-preview-video");
      media.src = url;
      media.dataset.editorStart = String(start);
      media.classList.remove("hidden");
      media.addEventListener("loadedmetadata", () => {
        media.currentTime = Math.min(start, media.duration || start);
        syncPreviewTransport(media);
      }, { once: true });
      $("#editor-preview-play").disabled = false;
    } else if (asset.kind === "audio") {
      const media = $("#editor-preview-audio");
      media.src = url;
      media.dataset.editorStart = String(start);
      media.classList.remove("hidden");
      media.addEventListener("loadedmetadata", () => {
        media.currentTime = Math.min(start, media.duration || start);
        syncPreviewTransport(media);
      }, { once: true });
      $("#editor-preview-play").disabled = false;
    } else {
      const image = $("#editor-preview-image");
      image.src = url;
      image.alt = asset.name || "Preview";
      image.classList.remove("hidden");
    }
  }

  function activePreviewMedia() {
    return ["#editor-preview-video", "#editor-preview-audio"]
      .map((selector) => $(selector))
      .find((media) => media && !media.classList.contains("hidden")) || null;
  }

  function syncPreviewTransport(media = activePreviewMedia()) {
    if (!media) return;
    const start = number(media.dataset.editorStart);
    const naturalEnd = Number.isFinite(media.duration) ? media.duration : 0;
    const end = state.previewEnd && state.previewEnd > start
      ? Math.min(state.previewEnd, naturalEnd || state.previewEnd)
      : naturalEnd;
    const scrubber = $("#editor-preview-scrubber");
    scrubber.min = String(start);
    scrubber.max = String(Math.max(start, end));
    scrubber.value = String(Math.max(start, Math.min(end, media.currentTime || start)));
    scrubber.disabled = end <= start;
    $("#editor-preview-time").textContent = `${formatTime(media.currentTime || start)} / ${formatTime(end)}`;
    $("#editor-preview-play").textContent = media.paused ? "Reproduzir" : "Pausar";
    if (end && media.currentTime >= end) {
      media.pause();
      media.currentTime = start;
    }
  }

  function previewAsset(assetId) {
    const asset = projectAsset(assetId);
    if (!asset) return;
    state.selectedAssetId = assetId;
    showPreview(asset);
  }

  function selectClip(clipId) {
    const clip = projectClip(clipId);
    if (!clip) return;
    state.selectedClipId = clipId;
    state.selectedAssetId = clip.assetId || "";
    renderTimeline();
    renderClipInspector();
    showPreview(projectAsset(clip.assetId), clip);
    setToolPanel("clip");
    if (typeof hooks.onSelectClip === "function") {
      try {
        hooks.onSelectClip(clip);
      } catch (_error) {
        // Ignora falha do modulo de edicao.
      }
    }
  }

  async function addAssetToTimeline(assetId, button) {
    if (!state.project) return;
    if (guardCaptionMutation()) return;
    const asset = projectAsset(assetId);
    if (!asset) return;
    const track = asset.kind === "audio"
      ? ($("#editor-audio-track-target")?.value || "music")
      : "video";
    const body = {
      expectedRevision: state.project.revision,
      track,
      assetId,
      sourceStart: 0,
      volume: 1,
      label: asset.name,
    };
    if (asset.kind === "image") body.duration = 4;
    else if (number(asset.duration) > 0) body.sourceEnd = number(asset.duration);
    if (track !== "video") body.timelineStart = 0;
    try {
      setBusy(button, true, "Adicionando");
      const payload = await request(`/projects/${editorPath(state.project.projectId)}/clips`, {
        method: "POST",
        body,
      });
      const previousIds = new Set((state.project.clips || []).map((clip) => clip.clipId));
      setProject(payload.project);
      const created = (payload.project.clips || []).find((clip) => !previousIds.has(clip.clipId));
      if (created) selectClip(created.clipId);
      announce(`${asset.name} adicionado à trilha ${TRACK_LABELS[track]}.`, "ok");
    } catch (error) {
      await handleError(error, "Adicionar clipe");
    } finally {
      setBusy(button, false);
    }
  }

  async function saveClip(event) {
    event.preventDefault();
    if (guardCaptionMutation()) return;
    const clip = projectClip(state.selectedClipId);
    if (!clip || !state.project) return;
    const asset = projectAsset(clip.assetId);
    const body = {
      expectedRevision: state.project.revision,
      label: $("#editor-clip-label").value.trim(),
    };
    if (clip.track === "text") {
      body.text = $("#editor-clip-text").value.trim();
      body.timelineStart = number($("#editor-clip-timeline-start").value);
      body.duration = number($("#editor-clip-duration").value);
    } else if (asset?.kind === "image") {
      body.duration = number($("#editor-clip-duration").value);
      body.muted = $("#editor-clip-muted").checked;
      body.volume = number($("#editor-clip-volume").value, 1);
      // Na trilha de video a posicao vem do encadeamento; nas outras
      // (sobreposicao inclusive) o usuario escolhe onde a imagem entra.
      if (clip.track !== "video") {
        body.timelineStart = number($("#editor-clip-timeline-start").value);
      }
    } else {
      body.sourceStart = number($("#editor-clip-source-start").value);
      body.sourceEnd = number($("#editor-clip-source-end").value);
      body.volume = number($("#editor-clip-volume").value, 1);
      body.muted = $("#editor-clip-muted").checked;
      if (clip.track !== "video") {
        body.timelineStart = number($("#editor-clip-timeline-start").value);
      }
    }
    const button = $("#editor-clip-save");
    try {
      setBusy(button, true, "Salvando");
      const payload = await request(
        `/projects/${editorPath(state.project.projectId)}/clips/${editorPath(clip.clipId)}`,
        { method: "PATCH", body },
      );
      setProject(payload.project);
      selectClip(clip.clipId);
      announce("Clipe atualizado.", "ok");
    } catch (error) {
      await handleError(error, "Salvar clipe");
    } finally {
      setBusy(button, false);
    }
  }

  async function removeSelectedClip() {
    if (guardCaptionMutation()) return;
    const clip = projectClip(state.selectedClipId);
    if (!clip || !state.project) return;
    const ok = await dialogConfirm({
      title: "Remover clipe da timeline",
      message: `Remover “${clip.label || "clipe"}” da timeline?\nO arquivo continuará na biblioteca.`,
      confirmLabel: "Remover",
      cancelLabel: "Cancelar",
      tone: "danger",
    });
    if (!ok) return;
    const button = $("#editor-clip-delete");
    try {
      setBusy(button, true, "Removendo");
      const payload = await request(
        `/projects/${editorPath(state.project.projectId)}/clips/${editorPath(clip.clipId)}`,
        {
          method: "DELETE",
          body: { expectedRevision: state.project.revision },
        },
      );
      state.selectedClipId = "";
      setProject(payload.project);
      clearPreview();
      announce("Clipe removido; o arquivo foi preservado.", "ok");
    } catch (error) {
      await handleError(error, "Remover clipe");
    } finally {
      setBusy(button, false);
    }
  }

  async function reorderSelectedClip(delta, button) {
    if (guardCaptionMutation()) return;
    const clip = projectClip(state.selectedClipId);
    if (!clip || clip.track !== "video" || !state.project) return;
    const destination = Math.max(0, number(clip.order) + delta);
    try {
      setBusy(button, true, "Movendo");
      const payload = await request(
        `/projects/${editorPath(state.project.projectId)}/clips/${editorPath(clip.clipId)}`,
        {
          method: "PATCH",
          body: { expectedRevision: state.project.revision, order: destination },
        },
      );
      setProject(payload.project);
      selectClip(clip.clipId);
      announce("Ordem da trilha de vídeo atualizada.", "ok");
    } catch (error) {
      await handleError(error, "Reordenar clipe");
    } finally {
      setBusy(button, false);
    }
  }

  function setToolPanel(name) {
    state.panel = name;
    $$("[data-editor-panel]").forEach((button) => {
      const active = button.dataset.editorPanel === name;
      button.classList.toggle("active", active);
      button.setAttribute("aria-selected", active ? "true" : "false");
      button.tabIndex = active ? 0 : -1;
      $(`#editor-panel-${button.dataset.editorPanel}`)?.classList.toggle("hidden", !active);
    });
  }

  function navigateToolTabs(event) {
    const tabs = $$("[data-editor-panel]");
    const current = tabs.indexOf(event.currentTarget);
    if (current < 0) return;
    let destination = current;
    if (event.key === "ArrowRight") destination = (current + 1) % tabs.length;
    else if (event.key === "ArrowLeft") destination = (current - 1 + tabs.length) % tabs.length;
    else if (event.key === "Home") destination = 0;
    else if (event.key === "End") destination = tabs.length - 1;
    else return;
    event.preventDefault();
    const next = tabs[destination];
    setToolPanel(next.dataset.editorPanel);
    next.focus();
  }

  function bindTimelineEvents() {
    $("#editor-library-grid")?.addEventListener("click", (event) => {
      const preview = event.target.closest("[data-editor-preview-asset]");
      if (preview) {
        previewAsset(preview.dataset.editorPreviewAsset);
        return;
      }
      const add = event.target.closest("[data-editor-add-asset]");
      if (add) addAssetToTimeline(add.dataset.editorAddAsset, add);
    });
    $("#editor-timeline")?.addEventListener("click", (event) => {
      const clip = event.target.closest("[data-editor-clip]");
      if (clip) selectClip(clip.dataset.editorClip);
    });
    $$("[data-editor-panel]").forEach((button) => {
      button.addEventListener("click", () => setToolPanel(button.dataset.editorPanel));
      button.addEventListener("keydown", navigateToolTabs);
    });
    $("#editor-clip-form")?.addEventListener("submit", saveClip);
    $("#editor-clip-delete")?.addEventListener("click", removeSelectedClip);
    $("#editor-clip-earlier")?.addEventListener("click", (event) => reorderSelectedClip(-1, event.currentTarget));
    $("#editor-clip-later")?.addEventListener("click", (event) => reorderSelectedClip(1, event.currentTarget));
    $("#editor-clip-volume")?.addEventListener("input", (event) => {
      $("#editor-clip-volume-value").textContent = `${Math.round(number(event.target.value, 1) * 100)}%`;
    });
    $("#editor-timeline-refresh")?.addEventListener("click", () => {
      if (state.project?.projectId) loadProject(state.project.projectId);
    });
    $("#editor-preview-play")?.addEventListener("click", () => {
      const media = activePreviewMedia();
      if (!media) return;
      if (media.paused) media.play().catch(() => {});
      else media.pause();
      syncPreviewTransport(media);
    });
    $("#editor-preview-scrubber")?.addEventListener("input", (event) => {
      const media = activePreviewMedia();
      if (!media) return;
      media.currentTime = number(event.target.value);
      syncPreviewTransport(media);
    });
    ["#editor-preview-video", "#editor-preview-audio"].forEach((selector) => {
      const media = $(selector);
      media?.addEventListener("timeupdate", () => syncPreviewTransport(media));
      media?.addEventListener("play", () => syncPreviewTransport(media));
      media?.addEventListener("pause", () => syncPreviewTransport(media));
    });
  }

  function captionAssets() {
    return (state.project?.assets || []).filter(
      (asset) => asset.hasAudio && (asset.kind === "audio" || asset.kind === "video"),
    );
  }

  function syncCaptionSource() {
    const sourceSelect = $("#editor-caption-source");
    if (!sourceSelect) return;
    const usesAsset = sourceSelect.value !== "project";
    const assetField = $("#editor-caption-asset-field");
    const startField = $("#editor-caption-start-field");
    const assetSelect = $("#editor-caption-asset");
    const startInput = $("#editor-caption-start");
    const languageSelect = $("#editor-caption-language");
    const replaceInput = $("#editor-caption-replace");
    const button = $("#editor-caption-generate");
    const available = Boolean(state.capabilities?.captions?.offlineCpuAsr);
    const hasProject = Boolean(state.project?.projectId);
    const eligibleAssets = captionAssets();

    assetField?.classList.toggle("hidden", !usesAsset);
    startField?.classList.toggle("hidden", !usesAsset);
    assetField?.setAttribute("aria-hidden", usesAsset ? "false" : "true");
    startField?.setAttribute("aria-hidden", usesAsset ? "false" : "true");
    sourceSelect.disabled = !available || !hasProject;
    if (assetSelect) assetSelect.disabled = !available || !hasProject || !usesAsset || !eligibleAssets.length;
    if (startInput) startInput.disabled = !available || !hasProject || !usesAsset;
    if (languageSelect) languageSelect.disabled = !available || !hasProject;
    if (replaceInput) replaceInput.disabled = !available || !hasProject;
    if (button) {
      const busy = Boolean(button.dataset.editorLabel);
      button.disabled = busy
        || !available
        || !hasProject
        || (usesAsset && (!eligibleAssets.length || !assetSelect?.value));
    }
  }

  function renderCaptionControls() {
    const assetSelect = $("#editor-caption-asset");
    const status = $("#editor-caption-status");
    const eligibleAssets = captionAssets();
    if (assetSelect) {
      const current = assetSelect.value;
      const preferred = eligibleAssets.some((asset) => asset.assetId === current)
        ? current
        : eligibleAssets.some((asset) => asset.assetId === state.selectedAssetId)
          ? state.selectedAssetId
          : eligibleAssets[0]?.assetId || "";
      assetSelect.innerHTML = [
        '<option value="">Selecione um arquivo</option>',
        ...eligibleAssets.map((asset) => (
          `<option value="${html(asset.assetId)}">${html(asset.name)} · ${html(formatTime(asset.duration))}</option>`
        )),
      ].join("");
      assetSelect.value = preferred;
    }
    if (status) {
      const captions = state.capabilities?.captions;
      if (!state.capabilities) {
        status.className = "editor-callout";
        status.textContent = "Verificando transcrição local.";
      } else if (captions?.offlineCpuAsr) {
        status.className = "editor-callout ok";
        status.textContent = `${captions.model || "Faster Whisper"} pronto em CPU ${captions.computeType || "int8"}. O áudio permanece local.`;
      } else {
        status.className = "editor-callout warn";
        status.textContent = "A transcrição offline em CPU não está disponível neste ambiente.";
      }
    }
    syncCaptionSource();
  }

  function highlightCaptionTrack(clipIds = []) {
    const track = $('[data-editor-track="text"]');
    if (!track) return;
    if (state.captionHighlightTimer) window.clearTimeout(state.captionHighlightTimer);
    track.classList.add("editor-track-highlight");
    const identifiers = new Set(Array.isArray(clipIds) ? clipIds : []);
    const highlighted = $$('[data-editor-track="text"] [data-editor-clip]').filter((clip) => {
      const matches = identifiers.size === 0 || identifiers.has(clip.dataset.editorClip);
      clip.classList.toggle("caption-highlight", matches);
      return matches;
    });
    const first = highlighted[0];
    const scroller = $("#editor-timeline-scroll");
    if (first && scroller) scroller.scrollLeft = Math.max(0, first.offsetLeft - 100);
    state.captionHighlightTimer = window.setTimeout(() => {
      track.classList.remove("editor-track-highlight");
      highlighted.forEach((clip) => clip.classList.remove("caption-highlight"));
      state.captionHighlightTimer = null;
    }, 2600);
  }

  function providerItemId(item, keys) {
    if (typeof item === "string") return item;
    for (const key of keys) {
      if (item?.[key]) return String(item[key]);
    }
    return "";
  }

  function renderElevenLabsCloudControls() {
    const capability = elevenLabsCapability();
    const ready = capability.configured && capability.enabled;
    const engineOption = $("#editor-voice-engine")
      ?.querySelector('option[value="elevenlabs_cloud"]');
    if (engineOption) {
      engineOption.disabled = !ready;
      engineOption.textContent = ready
        ? "ElevenLabs cloud (opcional)"
        : capability.configured
          ? "ElevenLabs cloud desativada"
          : "ElevenLabs cloud não configurada";
    }

    const voiceSelect = $("#editor-voice-provider-id");
    if (voiceSelect) {
      const current = voiceSelect.value;
      const voices = capability.voices
        .map((item) => ({
          id: providerItemId(item, ["voiceId", "voice_id", "id"]),
          name: typeof item === "string" ? item : item?.name,
          category: typeof item === "string" ? "" : item?.category,
        }))
        .filter((item) => item.id);
      const defaultVoiceId = String(
        capability.defaultVoiceId || capability.default_voice_id || "",
      );
      const optionIds = new Set(voices.map((item) => item.id));
      const options = ['<option value="">Voz padrão do servidor</option>'];
      if (defaultVoiceId && !optionIds.has(defaultVoiceId)) {
        options.push(`<option value="${html(defaultVoiceId)}">Voz padrão · ${html(defaultVoiceId)}</option>`);
      }
      options.push(...voices.map((item) => {
        const label = [item.name || item.id, item.category].filter(Boolean).join(" · ");
        return `<option value="${html(item.id)}">${html(label)}</option>`;
      }));
      voiceSelect.innerHTML = options.join("");
      const preferred = optionIds.has(current) || current === defaultVoiceId
        ? current
        : defaultVoiceId;
      voiceSelect.value = preferred || "";
      voiceSelect.disabled = !ready;
    }

    const modelSelect = $("#editor-voice-model-id");
    if (modelSelect) {
      const current = modelSelect.value;
      const models = capability.models
        .map((item) => ({
          id: providerItemId(item, ["modelId", "model_id", "id"]),
          name: typeof item === "string" ? item : item?.name,
        }))
        .filter((item) => item.id);
      const defaultModelId = String(
        capability.defaultModelId || capability.default_model_id || "",
      );
      const optionIds = new Set(models.map((item) => item.id));
      const options = ['<option value="">Modelo padrão do servidor</option>'];
      if (defaultModelId && !optionIds.has(defaultModelId)) {
        options.push(`<option value="${html(defaultModelId)}">${html(defaultModelId)}</option>`);
      }
      options.push(...models.map((item) => (
        `<option value="${html(item.id)}">${html(item.name || item.id)}</option>`
      )));
      modelSelect.innerHTML = options.join("");
      const preferred = optionIds.has(current) || current === defaultModelId
        ? current
        : defaultModelId;
      modelSelect.value = preferred || "";
      modelSelect.disabled = !ready;
    }
  }

  function setVoiceControlGroup(root, visible) {
    if (!root) return;
    root.classList.toggle("hidden", !visible);
    root.setAttribute("aria-hidden", visible ? "false" : "true");
  }

  function syncVoiceEngineControls() {
    const engine = $("#editor-voice-engine")?.value || "auto";
    const voice = state.voices || state.capabilities?.voice || {};
    const showSystem = engine === "auto" || engine === "system";
    const showLocal = engine === "auto" || engine === "chatterbox";
    const showCloud = engine === "elevenlabs_cloud";
    const cloudReady = hasElevenLabsCloud();

    setVoiceControlGroup($("#editor-voice-system-controls"), showSystem);
    setVoiceControlGroup($("#editor-voice-local-controls"), showLocal);
    setVoiceControlGroup($("#editor-voice-cloud-controls"), showCloud);

    const systemSelect = $("#editor-system-voice");
    if (systemSelect) systemSelect.disabled = !showSystem || !voice.system?.installed;
    const profileSelect = $("#editor-voice-profile");
    if (profileSelect) {
      profileSelect.disabled = !showLocal || !voice.chatterbox?.supportsVoiceClone;
    }
    ["#editor-voice-exaggeration", "#editor-voice-cfg-weight", "#editor-voice-temperature"]
      .forEach((selector) => {
        const input = $(selector);
        if (input) input.disabled = !showLocal;
      });
    ["#editor-voice-provider-id", "#editor-voice-model-id", "#editor-voice-performance-direction"]
      .forEach((selector) => {
        const input = $(selector);
        if (input) input.disabled = !showCloud || !cloudReady;
      });

    const generate = $("#editor-voice-generate");
    if (generate) {
      generate.textContent = showCloud ? "Gerar voz via cloud" : "Gerar voz local";
    }
    const preview = $("#editor-voice-preview");
    if (preview) {
      preview.textContent = showCloud ? "Ouvir prévia via cloud" : "Ouvir prévia curta";
    }
  }

  function syncVoiceIntensityOutput() {
    const input = $("#editor-voice-intensity");
    const output = $("#editor-voice-intensity-value");
    if (!input || !output) return;
    output.value = clamp(input.value, 0, 1, 0.5).toLocaleString("pt-BR", {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    });
  }

  function renderCapabilityControls() {
    if (!state.capabilities) return;
    state.voices = state.capabilities.voice || state.voices;
    const editor = state.capabilities.editor || {};
    const voice = state.voices || {};
    const assistant = assistantStatus(state.capabilities.assistant || {});
    const nvenc = $("#editor-export-encoder")?.querySelector('option[value="nvenc"]');
    if (nvenc) {
      nvenc.disabled = !editor.nvenc;
      nvenc.textContent = editor.nvenc ? "NVENC (GPU)" : "NVENC indisponível";
    }
    if ($("#editor-export-encoder")?.value === "nvenc" && !editor.nvenc) {
      $("#editor-export-encoder").value = "cpu";
    }
    const chatterbox = $("#editor-voice-engine")?.querySelector('option[value="chatterbox"]');
    if (chatterbox) {
      chatterbox.disabled = !voice.chatterbox?.installed;
      chatterbox.textContent = voice.chatterbox?.installed
        ? "Chatterbox local"
        : "Chatterbox não instalado";
    }
    const system = $("#editor-voice-engine")?.querySelector('option[value="system"]');
    if (system) {
      system.disabled = !voice.system?.installed;
      system.textContent = voice.system?.installed
        ? "Voz do Windows"
        : "Voz do Windows indisponível";
    }
    renderElevenLabsCloudControls();
    const systemSelect = $("#editor-system-voice");
    if (systemSelect) {
      const current = systemSelect.value;
      const systemVoices = voice.system?.voices || [];
      systemSelect.innerHTML = [
        '<option value="">Automática</option>',
        ...systemVoices.map((name) => `<option value="${html(name)}">${html(name)}</option>`),
      ].join("");
      if (systemVoices.includes(current)) systemSelect.value = current;
      systemSelect.disabled = !voice.system?.installed;
    }
    const profileSelect = $("#editor-voice-profile");
    if (profileSelect) {
      const current = profileSelect.value;
      const profiles = voice.profiles || [];
      profileSelect.innerHTML = [
        '<option value="">Sem clonagem</option>',
        ...profiles.map((profile) => (
          `<option value="${html(profile.voiceProfileId)}">${html(profile.name)} · ${html(formatTime(profile.duration))}</option>`
        )),
      ].join("");
      if (profiles.some((profile) => profile.voiceProfileId === current)) profileSelect.value = current;
      profileSelect.disabled = !voice.chatterbox?.supportsVoiceClone;
    }
    const voiceStatus = $("#editor-voice-status");
    if (voiceStatus) {
      const cloudReady = hasElevenLabsCloud();
      const neuralReadiness = voice.chatterbox?.readiness;
      if (voice.chatterbox?.installed && neuralReadiness && !neuralReadiness.ready) {
        voiceStatus.className = "editor-callout warn";
        const fallback = voice.system?.installed
          ? " No modo automático, o Maestro usará temporariamente a Voz do Windows."
          : " Aguarde a GPU ficar livre para gerar.";
        voiceStatus.textContent = `${neuralReadiness.message || "A voz neural está aguardando a GPU."}${fallback}`;
      } else if (voice.chatterbox?.installed) {
        voiceStatus.className = "editor-callout ok";
        const freeVramValue = neuralReadiness?.freeVramGb;
        const freeVram = Number(freeVramValue);
        const gpuDetail = freeVramValue !== null && freeVramValue !== undefined && Number.isFinite(freeVram)
          ? ` RTX com ${freeVram.toLocaleString("pt-BR")} GB livres.`
          : "";
        voiceStatus.textContent = cloudReady
          ? "Chatterbox local disponível. A conexão ElevenLabs cloud opcional também está pronta."
          : `Chatterbox local disponível. Perfis autorizados podem ser usados para clonagem.${gpuDetail}`;
      } else if (voice.system?.installed) {
        voiceStatus.className = "editor-callout warn";
        voiceStatus.textContent = cloudReady
          ? "Voz do Windows e conexão ElevenLabs cloud disponíveis."
          : "Voz do Windows disponível. Clonagem neural não está instalada.";
      } else if (cloudReady) {
        voiceStatus.className = "editor-callout ok";
        voiceStatus.textContent = "A conexão ElevenLabs cloud opcional está pronta. Nenhum motor neural local está instalado.";
      } else {
        voiceStatus.className = "editor-callout bad";
        voiceStatus.textContent = "Nenhum motor de voz local está disponível.";
      }
    }
    const models = assistant.models;
    const modelSelect = $("#editor-copilot-model");
    if (modelSelect) {
      const selectedModel = modelSelect.value;
      modelSelect.innerHTML = models.length
        ? models.map((model) => `<option value="${html(model)}">${html(model)}</option>`).join("")
        : '<option value="">Nenhum modelo disponível</option>';
      if (models.includes(state.capabilities?.assistant?.defaultModel)) {
        modelSelect.value = state.capabilities.assistant.defaultModel;
      }
      if (models.includes(selectedModel)) modelSelect.value = selectedModel;
      modelSelect.disabled = models.length === 0;
    }
    const copilotStatus = $("#editor-copilot-status");
    if (copilotStatus) {
      copilotStatus.className = `editor-callout ${assistant.ready ? "ok" : "warn"}`;
      if (assistant.disabled) {
        copilotStatus.textContent = "O copiloto está desligado: nenhum modelo local coube nesta máquina. Configure uma IA em Configurações.";
      } else if (models.length) {
        copilotStatus.textContent = `${models.length} modelo(s) em ${assistant.name}. Sugestões nunca são aplicadas sem revisão.`;
      } else if (assistant.probing) {
        copilotStatus.textContent = `Procurando modelos em ${assistant.name}...`;
      } else if (assistant.configured) {
        copilotStatus.textContent = `${assistant.name} está configurado, mas não respondeu com nenhum modelo. Verifique se o servidor está no ar.`;
      } else {
        copilotStatus.textContent = "Nenhuma IA configurada para o copiloto. Abra Configurações para escolher uma.";
      }
    }
    const review = $("#editor-copilot-review");
    if (review) review.disabled = !state.project || models.length === 0;
    syncVoiceEngineControls();
    syncVoiceIntensityOutput();
    renderCaptionControls();
    updateProjectBoundControls();
    renderAnalysisStatus();
  }

  async function refreshVoices() {
    try {
      const payload = await request("/voices");
      const { ok: _ok, ...freshVoice } = payload;
      const previousVoice = state.capabilities?.voice || state.voices || {};
      const voice = {
        ...previousVoice,
        ...freshVoice,
        elevenlabs: freshVoice.elevenlabs || previousVoice.elevenlabs,
      };
      state.voices = voice;
      if (state.capabilities) state.capabilities.voice = voice;
      renderCapabilityControls();
    } catch (error) {
      await handleError(error, "Vozes locais");
    }
  }

  async function createVoiceProfile(event) {
    event.preventDefault();
    const file = $("#editor-voice-profile-file")?.files?.[0];
    if (!file) return announce("Escolha uma amostra de voz.", "warn");
    if (!$("#editor-voice-consent")?.checked) {
      return announce("O consentimento explícito é obrigatório para criar o perfil.", "warn");
    }
    const form = new FormData();
    form.append("name", $("#editor-voice-profile-name").value.trim());
    form.append("consent", "true");
    form.append("file", file);
    const button = $("#editor-voice-profile-create");
    try {
      setBusy(button, true, "Preparando");
      const payload = await request("/voices", { method: "POST", body: form });
      $("#editor-voice-profile-form").reset();
      await refreshVoices();
      $("#editor-voice-profile").value = payload.voiceProfile.voiceProfileId;
      $("#editor-voice-engine").value = "chatterbox";
      announce(`Perfil “${payload.voiceProfile.name}” salvo localmente.`, "ok");
    } catch (error) {
      await handleError(error, "Criar perfil de voz");
    } finally {
      setBusy(button, false);
    }
  }

  async function startVoice(event, { preview = false } = {}) {
    event.preventDefault();
    if (!state.project) return announce("Abra um projeto para gerar voz.", "warn");
    if (guardCaptionMutation()) return;
    const text = $("#editor-voice-text").value.trim();
    if (!text) return announce("Digite o texto da narração.", "warn");
    const engine = $("#editor-voice-engine")?.value || "auto";
    if (engine === "elevenlabs_cloud" && !hasElevenLabsCloud()) {
      return announce(
        "A conexão ElevenLabs cloud não está configurada ou está desativada no servidor.",
        "warn",
      );
    }
    const body = {
      expectedRevision: state.project.revision,
      text,
      engine,
      mode: preview ? "preview" : "final",
      language: $("#editor-voice-language")?.value || "pt",
      speed: clamp($("#editor-voice-speed")?.value, 0.5, 2, 1),
      timelineStart: clamp($("#editor-voice-start")?.value, 0, 86400, 0),
      addToTimeline: preview ? false : Boolean($("#editor-voice-add-timeline")?.checked),
      preset: $("#editor-voice-preset")?.value || "natural",
      intensity: clamp($("#editor-voice-intensity")?.value, 0, 1, 0.5),
    };
    const profile = $("#editor-voice-profile")?.value || "";
    const systemVoice = $("#editor-system-voice")?.value || "";
    if (engine === "auto" || engine === "chatterbox") {
      body.exaggeration = clamp($("#editor-voice-exaggeration")?.value, 0, 1, 0.5);
      body.cfgWeight = clamp($("#editor-voice-cfg-weight")?.value, 0, 1, 0.5);
      body.temperature = clamp($("#editor-voice-temperature")?.value, 0.05, 2, 0.8);
    }
    if (profile && (engine === "auto" || engine === "chatterbox")) {
      body.voiceProfileId = profile;
      body.engine = "chatterbox";
    }
    if (systemVoice && (body.engine === "auto" || body.engine === "system")) {
      body.systemVoice = systemVoice;
    }
    if (body.engine === "elevenlabs_cloud") {
      const providerVoiceId = $("#editor-voice-provider-id")?.value || "";
      const modelId = $("#editor-voice-model-id")?.value || "";
      const performanceDirection = $("#editor-voice-performance-direction")?.value.trim() || "";
      if (providerVoiceId) body.providerVoiceId = providerVoiceId;
      if (modelId) body.modelId = modelId;
      if (performanceDirection) body.performanceDirection = performanceDirection;
    }
    const button = preview ? $("#editor-voice-preview") : $("#editor-voice-generate");
    const otherButton = preview ? $("#editor-voice-generate") : $("#editor-voice-preview");
    try {
      setBusy(button, true, preview ? "Preparando prévia" : "Enfileirando");
      if (otherButton) otherButton.disabled = true;
      const payload = await request(
        `/projects/${editorPath(state.project.projectId)}/voices`,
        { method: "POST", body },
      );
      await pollJob(payload.job);
    } catch (error) {
      await handleError(error, preview ? "Prévia de voz" : "Gerar voz");
    } finally {
      setBusy(button, false);
      updateProjectBoundControls();
    }
  }

  async function startCaptions(event) {
    event.preventDefault();
    if (!state.project) return announce("Abra um projeto para gerar legendas.", "warn");
    if (!state.capabilities?.captions?.offlineCpuAsr) {
      return announce("A transcrição offline em CPU não está disponível.", "warn");
    }
    const source = $("#editor-caption-source")?.value === "project" ? "project" : "asset";
    const body = {
      expectedRevision: state.project.revision,
      source,
      language: $("#editor-caption-language")?.value || "pt",
      timelineStart: source === "asset" ? number($("#editor-caption-start")?.value) : 0,
      replaceExisting: Boolean($("#editor-caption-replace")?.checked),
    };
    if (source === "asset") {
      const assetId = $("#editor-caption-asset")?.value || "";
      if (!assetId) return announce("Escolha um arquivo com áudio para transcrever.", "warn");
      body.assetId = assetId;
    }
    const button = $("#editor-caption-generate");
    try {
      setBusy(button, true, "Enfileirando");
      const payload = await request(
        `/projects/${editorPath(state.project.projectId)}/captions`,
        { method: "POST", body },
      );
      await pollJob(payload.job);
    } catch (error) {
      await handleError(error, "Gerar legendas");
    } finally {
      setBusy(button, false);
      syncCaptionSource();
    }
  }

  function assistantActionLabel(action) {
    const clip = action.clipId ? projectClip(action.clipId) : null;
    const clipName = clip?.label || clip?.clipId?.slice(0, 8) || "clipe";
    const descriptions = {
      rename_project: `Renomear projeto para “${action.name || ""}”`,
      trim_clip: `Cortar ${clipName}: ${formatTime(action.start)}–${formatTime(action.end)}`,
      move_clip: clip?.track === "video"
        ? `Mover ${clipName} para a posição ${number(action.order) + 1}`
        : `Mover ${clipName} para ${formatTime(action.start)}`,
      set_volume: `Volume de ${clipName}: ${Math.round(number(action.volume, 1) * 100)}%`,
      delete_clip: `Remover ${clipName} da timeline`,
      add_text: `Adicionar texto “${String(action.text || "").slice(0, 80)}”`,
      split_clip: `Dividir ${clipName} em ${formatTime(number(action.atSeconds))}`,
      set_speed: `Velocidade de ${clipName}: ${number(action.speed, 1).toFixed(2)}x`,
      add_transition: `Transição ${action.transitionType} de ${number(action.transitionDuration, 0.6).toFixed(2)}s em ${clipName}`,
      clear_transition: `Remover transição de ${clipName}`,
      set_effect: `Efeito ${action.effectType} ${number(action.effectValue, 1).toFixed(2)} em ${clipName}`,
      clear_effects: `Remover efeitos de ${clipName}`,
      reorder_clip: clipName
        ? `Reordenar ${clipName} para a posição ${number(action.order) + 1}`
        : `Reordenar para a posição ${number(action.order) + 1}`,
    };
    return descriptions[action.type] || action.type;
  }

  function renderCopilotProposal() {
    const root = $("#editor-copilot-proposal");
    const proposal = state.pendingProposal;
    if (!root || !proposal) {
      root?.classList.add("hidden");
      return;
    }
    $("#editor-copilot-summary").textContent = proposal.summary || "Sugestão do copiloto";
    $("#editor-copilot-reply").textContent = proposal.reply || "";
    const stale = state.pendingProposalRevision !== state.project?.revision;
    const auto = $("#editor-copilot-auto");
    if (auto) {
      const info = state.pendingAutoCaptions;
      auto.textContent = stale
        ? "O projeto mudou desde esta proposta. Gere uma nova antes de aplicar."
        : info?.status === "completed"
        ? "Audio analisado. A transcricao foi salva separadamente; nenhuma legenda foi inserida."
        : info?.error
        ? "Nao foi possivel transcrever o audio. Confira se a proposta atende ao pedido com os dados disponiveis."
        : `Proposta para a revisao ${state.pendingProposalRevision}. Nenhuma alteracao aplicada.`;
      auto.className = `editor-callout ${stale || info?.error ? "warn" : "ok"}`;
    }
    $("#editor-copilot-actions").innerHTML = (proposal.actions || [])
      .map((action) => `<li>${html(assistantActionLabel(action))}</li>`)
      .join("") || "<li>Nenhuma alteração proposta.</li>";
    $("#editor-copilot-apply").disabled = stale || !(proposal.actions || []).length;
    root.classList.remove("hidden");
  }

  async function reviewCopilot(event) {
    event.preventDefault();
    if (!state.project) return;
    const instruction = $("#editor-copilot-instruction").value.trim();
    if (!instruction) return announce("Descreva o que o copiloto deve revisar.", "warn");
    const button = $("#editor-copilot-review");
    try {
      setBusy(button, true, "Consultando");
      const payload = await request(
        `/projects/${editorPath(state.project.projectId)}/assistant/jobs`,
        {
          method: "POST",
          body: {
            expectedRevision: state.project.revision,
            instruction,
            apply: false,
            model: $("#editor-copilot-model").value || undefined,
          },
        },
      );
      await pollJob(payload.job);
    } catch (error) {
      await handleError(error, "Copiloto");
    } finally {
      setBusy(button, false);
    }
  }

  async function applyCopilotProposal() {
    if (!state.project || !state.pendingProposal?.actions?.length) return;
    if (guardCaptionMutation()) return;
    const projectId = state.project.projectId;
    if (state.pendingProposalRevision !== state.project.revision) {
      renderCopilotProposal();
      return announce("O projeto mudou. Gere uma nova proposta.", "warn");
    }
    const actions = state.pendingProposal.actions;
    const button = $("#editor-copilot-apply");
    try {
      setBusy(button, true, "Aplicando");
      const payload = await request(
        `/projects/${editorPath(projectId)}/assistant/apply`,
        {
          method: "POST",
          body: {
            expectedRevision: state.pendingProposalRevision,
            proposalId: state.pendingProposalId,
            actions,
          },
        },
      );
      setProject(payload.project);
      state.pendingProposal = null;
      state.pendingInstruction = "";
      renderCopilotProposal();
      announce(`${actions.length} alteração(ões) revisada(s) aplicada(s).`, "ok");
    } catch (error) {
      await handleError(error, "Aplicar sugestão");
    } finally {
      setBusy(button, false);
    }
  }

  function showJob(job) {
    const panel = $("#editor-job-panel");
    if (!panel || !job) return;
    const progress = Math.max(0, Math.min(100, number(job.progress)));
    panel.classList.remove("hidden");
    $("#editor-job-title").textContent = ({
      voice: "Voz local",
      render: "Exportação",
      captions: "Criando legendas",
      analysis: "Analisando audio",
      assistant: "Assistente de edicao",
    })[job.kind] || "Processamento local";
    $("#editor-job-message").textContent = job.message || job.status || "Processando";
    $("#editor-job-percent").textContent = `${Math.round(progress)}%`;
    $("#editor-job-progress-bar").style.width = `${progress}%`;
    $("#editor-job-progress").setAttribute("aria-valuenow", String(Math.round(progress)));
    const cancel = $("#editor-job-cancel");
    cancel.disabled = TERMINAL_JOB_STATES.has(job.status) || job.status === "canceling";
    cancel.textContent = job.status === "canceling" ? "Cancelando" : "Cancelar";
  }

  function waitForPoll(milliseconds, signal) {
    return new Promise((resolve, reject) => {
      const timer = window.setTimeout(resolve, milliseconds);
      signal?.addEventListener("abort", () => {
        window.clearTimeout(timer);
        reject(new DOMException("Cancelado", "AbortError"));
      }, { once: true });
    });
  }

  async function pollJob(initialJob) {
    const currentProjectId = state.project?.projectId || "";
    if (!initialJob?.projectId || initialJob.projectId !== currentProjectId) return initialJob;
    state.pollController?.abort();
    const controller = new AbortController();
    state.pollController = controller;
    state.activeJobId = initialJob.jobId;
    state.activeJobProjectId = initialJob.projectId;
    const captionJob = initialJob.kind === "captions";
    state.captionJobBusy = captionJob;
    if (captionJob) {
      setSuiteBusy(true);
      if (!TERMINAL_JOB_STATES.has(initialJob.status)) {
        announce("Legendas em processamento. O Editor ficará ocupado até o job terminar.", "warn");
      }
    } else {
      setSuiteBusy(false);
    }
    let job = initialJob;
    showJob(job);
    try {
      while (!TERMINAL_JOB_STATES.has(job.status)) {
        if (job.projectId !== state.project?.projectId) {
          controller.abort();
          return job;
        }
        await waitForPoll(1200, controller.signal);
        const payload = await request(`/jobs/${editorPath(job.jobId)}`, {
          signal: controller.signal,
        });
        job = payload.job;
        if (job.projectId !== state.project?.projectId) {
          controller.abort();
          return job;
        }
        showJob(job);
      }
      if (job.projectId !== state.project?.projectId) return job;
      if (job.status === "completed") {
        if (job.kind === "assistant" && job.result?.proposal) {
          state.pendingProposal = job.result.proposal;
          state.pendingProposalId = job.result.proposalId;
          state.pendingProposalRevision = job.result.sourceRevision;
          state.pendingAutoCaptions = job.result.autoCaptions || null;
          renderCopilotProposal();
          announce(job.message, "ok");
        }
        if (job.kind === "analysis") refreshAnalysis();
        if (job.result?.project) setProject(job.result.project);
        else if (state.project?.projectId) await loadProject(state.project.projectId, { silent: true });
        if (job.kind === "captions") {
          highlightCaptionTrack(job.result?.captionClipIds || []);
          const captionCount = number(job.result?.captionCount);
          announce(
            job.message || `${captionCount} legenda(s) adicionada(s) à faixa de texto.`,
            "ok",
          );
        } else if (job.result?.asset) {
          previewAsset(job.result.asset.assetId);
          announce(job.message || "Voz pronta.", "ok");
        } else if (job.result?.export) {
          announce(job.message || "Exportação concluída.", "ok");
          renderExports();
        }
      } else {
        const message = job.error?.message || job.message || `Job ${job.status}.`;
        announce(message, job.status === "canceled" ? "warn" : "bad");
      }
      return job;
    } catch (error) {
      if (error?.name !== "AbortError") await handleError(error, "Acompanhar job");
      return job;
    } finally {
      if (state.pollController === controller) {
        state.pollController = null;
        state.activeJobId = "";
        state.activeJobProjectId = "";
        if (captionJob) {
          state.captionJobBusy = false;
          setSuiteBusy(false);
        }
      }
    }
  }

  async function resumeActiveJob() {
    if (!state.project?.projectId || state.activeJobId) return;
    try {
      const payload = await request(
        `/jobs?projectId=${editorPath(state.project.projectId)}&limit=10`,
      );
      const active = (payload.items || []).find((job) => !TERMINAL_JOB_STATES.has(job.status));
      if (active) pollJob(active);
      else {
        const proposal = (payload.items || []).find(job => job.kind === "assistant" && job.status === "completed"
          && job.result?.sourceRevision === state.project?.revision);
        if (proposal && !state.pendingProposal) pollJob(proposal);
      }
    } catch (_error) {
      // Falha ao recuperar jobs não impede a edição do projeto.
    }
  }

  async function cancelActiveJob() {
    if (!state.activeJobId) return;
    const jobId = state.activeJobId;
    state.pollController?.abort();
    state.pollController = null;
    try {
      const payload = await request(`/jobs/${editorPath(jobId)}/cancel`, { method: "POST" });
      showJob(payload.job);
      await pollJob(payload.job);
    } catch (error) {
      await handleError(error, "Cancelar job");
    }
  }

  function renderExports() {
    const root = $("#editor-export-list");
    if (!root) return;
    const exports = state.project?.exports || [];
    if (!exports.length) {
      root.innerHTML = '<div class="editor-empty">Nenhuma exportação neste projeto.</div>';
      return;
    }
    root.innerHTML = exports.map((item) => {
      const viewUrl = resolveContentUrl(item.url);
      const downloadUrl = resolveContentUrl(item.url, true);
      const details = [
        item.width && item.height ? `${item.width}x${item.height}` : "",
        item.fps ? `${Number(item.fps)} fps` : "",
        item.container ? String(item.container).toUpperCase() : "",
        formatBytes(item.size),
        String(item.encoder || "").toUpperCase(),
      ].filter(Boolean);
      // Exportacoes salvas fora da pasta do projeto podem ter sido apagadas
      // ou movidas pelo usuario; o botao de abrir pasta continua util.
      const hasPath = Boolean(item.absolutePath || item.relativePath);
      return `
        <article class="editor-export-item">
          <strong title="${html(item.filename)}">${html(item.filename)}</strong>
          <small>${html(formatTime(item.duration))} · ${html(details.join(" · "))}</small>
          <div class="editor-export-actions">
            <a class="btn secondary" href="${html(viewUrl)}" target="_blank" rel="noopener">Assistir</a>
            <a class="btn primary" href="${html(downloadUrl)}" download>Baixar</a>
            <button class="btn secondary" type="button" data-editor-reveal="${html(item.exportId)}"${hasPath ? "" : " disabled"}>Abrir pasta</button>
          </div>
        </article>
      `;
    }).join("");
  }

  // ---------------------------------------------------------------- onda 5
  // Resolucao, FPS, formato e destino da exportacao. As listas vem do
  // backend (GET /export-options): se o FFmpeg ganhar um formato novo,
  // a interface acompanha sem deploy de front.
  const EXPORT_PREFS_KEY = "pemara.editor.export";
  const exportState = {
    options: null,
    outputDir: "",
    loaded: false,
  };

  function readExportPrefs() {
    try {
      return JSON.parse(window.localStorage.getItem(EXPORT_PREFS_KEY) || "{}") || {};
    } catch (_error) {
      return {};
    }
  }

  function writeExportPrefs(patch) {
    try {
      const merged = { ...readExportPrefs(), ...patch };
      window.localStorage.setItem(EXPORT_PREFS_KEY, JSON.stringify(merged));
    } catch (_error) {
      /* localStorage bloqueado: as escolhas simplesmente nao persistem. */
    }
  }

  function fillSelect(select, options, selected) {
    if (!select) return;
    select.innerHTML = options
      .map(
        (option) =>
          `<option value="${html(option.value)}"${String(option.value) === String(selected) ? " selected" : ""}>${html(option.label)}</option>`,
      )
      .join("");
    select.value = String(selected);
  }

  function exportDestinationLabel() {
    if (!exportState.outputDir) return "Pasta do projeto (automática)";
    return exportState.outputDir;
  }

  function syncExportDestination() {
    const target = $("#editor-export-dest-path");
    if (target) target.textContent = exportDestinationLabel();
    const reveal = $("#editor-export-open-dir");
    if (reveal) reveal.disabled = !exportState.outputDir;
    const reset = $("#editor-export-reset-dir");
    if (reset) reset.hidden = !exportState.outputDir;
  }

  function syncExportSourceOptions() {
    const settings = state.project?.settings || {};
    const width = Number(settings.width) || 1920;
    const height = Number(settings.height) || 1080;
    const fps = Number(settings.fps) || 30;
    const sourceResolution = $("#editor-export-resolution option[value='source']");
    if (sourceResolution) sourceResolution.textContent = `Igual ao projeto (${width}x${height})`;
    const sourceFps = $("#editor-export-fps option[value='']");
    if (sourceFps) sourceFps.textContent = `Igual ao projeto (${fps})`;
  }

  async function loadExportOptions() {
    if (exportState.loaded) {
      syncExportSourceOptions();
      return;
    }
    const prefs = readExportPrefs();
    exportState.outputDir = String(prefs.outputDir || "");
    try {
      const payload = await request("/export-options");
      exportState.options = payload;
      exportState.loaded = true;
      const resolutions = (payload.resolutions || []).map((item) => ({
        value: item.id,
        label: item.label,
      }));
      fillSelect($("#editor-export-resolution"), resolutions, prefs.resolution || "source");
      const fpsOptions = (payload.fps || []).map((value) => ({
        value: String(value),
        label: `${Number(value)} fps`,
      }));
      fpsOptions.unshift({ value: "", label: "Igual ao projeto" });
      fillSelect($("#editor-export-fps"), fpsOptions, prefs.fps || "");
      const containers = (payload.containers || []).map((item) => ({
        value: item.id,
        label: `${item.label} (.${item.extension})`,
      }));
      fillSelect($("#editor-export-container"), containers, prefs.container || "mp4");
      const upscale = $("#editor-export-upscale");
      if (upscale) upscale.checked = Boolean(prefs.upscale);
    } catch (error) {
      // Sem as listas o painel ainda funciona com os valores do projeto;
      // nao faz sentido derrubar o editor por causa disso.
      exportState.loaded = false;
    }
    syncExportSourceOptions();
    syncExportDestination();
  }

  function openExportPath(path, reveal) {
    return request("/system/open-path", {
      method: "POST",
      body: { path, reveal: Boolean(reveal) },
    });
  }

  async function pickExportDir() {
    try {
      const dialog = buildFolderDialog({
        startPath: exportState.outputDir || exportState.options?.suggestedDir || "",
        load: (path) => request(`/browse/folders?path=${encodeURIComponent(path)}`),
      });
      const chosen = await dialog.open();
      if (!chosen) return;
      exportState.outputDir = chosen;
      writeExportPrefs({ outputDir: chosen });
      syncExportDestination();
      announce(`Vídeos serão salvos em ${chosen}.`, "ok");
    } catch (error) {
      await handleError(error, "Escolher pasta");
    }
  }

  // Seletor de pasta: o navegador nao enxerga o disco, entao a lista vem
  // do backend. Reusa as classes do modal acessivel (foco preso, ESC).
  function buildFolderDialog({ startPath, load }) {
    const overlay = document.createElement("div");
    overlay.className = "ui-dialog-overlay";
    const dialog = document.createElement("div");
    dialog.className = "ui-dialog";
    dialog.setAttribute("role", "dialog");
    dialog.setAttribute("aria-modal", "true");
    dialog.setAttribute("aria-label", "Escolher pasta de destino");

    const title = document.createElement("h3");
    title.className = "ui-dialog-title";
    title.textContent = "Salvar os vídeos em...";
    dialog.appendChild(title);

    const current = document.createElement("p");
    current.className = "ui-folder-current";
    current.setAttribute("aria-live", "polite");
    dialog.appendChild(current);

    const list = document.createElement("ul");
    list.className = "ui-folder-list";
    dialog.appendChild(list);

    const actions = document.createElement("div");
    actions.className = "ui-dialog-actions";
    const upButton = document.createElement("button");
    upButton.type = "button";
    upButton.className = "btn secondary";
    upButton.textContent = "Subir";
    const cancelButton = document.createElement("button");
    cancelButton.type = "button";
    cancelButton.className = "btn secondary";
    cancelButton.textContent = "Cancelar";
    const confirmButton = document.createElement("button");
    confirmButton.type = "button";
    confirmButton.className = "btn primary";
    confirmButton.textContent = "Usar esta pasta";
    actions.append(upButton, cancelButton, confirmButton);
    dialog.appendChild(actions);
    overlay.appendChild(dialog);

    let path = startPath || "";
    let parentPath = "";
    let resolver;

    function render(data) {
      path = data.path || path;
      parentPath = data.parent || "";
      current.textContent = path || "Escolha um disco";
      list.innerHTML = "";
      const folders = data.folders || [];
      if (!folders.length) {
        const empty = document.createElement("li");
        empty.className = "ui-folder-empty";
        empty.textContent = "Nenhuma pasta aqui.";
        list.appendChild(empty);
      }
      folders.forEach((folder) => {
        const item = document.createElement("li");
        const button = document.createElement("button");
        button.type = "button";
        button.textContent = folder.name;
        button.addEventListener("click", () => navigate(folder.path));
        item.appendChild(button);
        list.appendChild(item);
      });
      upButton.disabled = !parentPath;
    }

    async function navigate(next) {
      try {
        render(await load(next));
      } catch (error) {
        announce("Não foi possível abrir essa pasta.", "warn");
      }
    }

    upButton.addEventListener("click", () => navigate(parentPath));
    cancelButton.addEventListener("click", () => finish(null));
    confirmButton.addEventListener("click", () => finish(path));
    overlay.addEventListener("click", (event) => {
      if (event.target === overlay) finish(null);
    });

    function onKey(event) {
      if (event.key === "Escape") {
        event.preventDefault();
        finish(null);
      }
    }
    function finish(value) {
      document.removeEventListener("keydown", onKey, true);
      overlay.remove();
      resolver(value);
    }

    return {
      open() {
        document.body.appendChild(overlay);
        document.addEventListener("keydown", onKey, true);
        confirmButton.focus({ preventScroll: true });
        navigate(path);
        return new Promise((resolve) => {
          resolver = resolve;
        });
      },
    };
  }

  async function startExport(event) {
    event.preventDefault();
    if (!state.project) return announce("Abra um projeto para exportar.", "warn");
    if (guardCaptionMutation()) return;
    if (!(state.project.clips || []).some((clip) => clip.track === "video")) {
      return announce("Adicione ao menos um clipe à trilha de vídeo antes de exportar.", "warn");
    }
    const encoder = $("#editor-export-encoder").value;
    if (encoder === "nvenc" && !state.capabilities?.editor?.nvenc) {
      return announce("NVENC não está disponível; use CPU.", "warn");
    }
    const fpsValue = $("#editor-export-fps")?.value || "";
    const body = {
      expectedRevision: state.project.revision,
      profile: $("#editor-export-profile").value,
      encoder,
      resolution: $("#editor-export-resolution")?.value || "source",
      container: $("#editor-export-container")?.value || "mp4",
      upscale: Boolean($("#editor-export-upscale")?.checked),
    };
    // FPS vazio = herda o projeto; o backend faz o mesmo.
    if (fpsValue) body.fps = Number(fpsValue);
    if (exportState.outputDir) body.outputDir = exportState.outputDir;
    writeExportPrefs({
      resolution: body.resolution,
      fps: fpsValue,
      container: body.container,
      upscale: body.upscale,
    });
    const button = $("#editor-export-submit");
    try {
      setBusy(button, true, "Enfileirando");
      const payload = await request(
        `/projects/${editorPath(state.project.projectId)}/renders`,
        {
          method: "POST",
          body,
        },
      );
      await pollJob(payload.job);
    } catch (error) {
      await handleError(error, "Exportar");
    } finally {
      setBusy(button, false);
    }
  }

  async function revealExport(exportId) {
    const exportItem = (state.project?.exports || []).find(
      (item) => item.exportId === exportId,
    );
    const target = exportItem?.absolutePath || "";
    if (!target) {
      announce("Esta exportação não tem caminho registrado.", "warn");
      return;
    }
    try {
      await openExportPath(target, true);
    } catch (error) {
      await handleError(error, "Abrir pasta");
    }
  }

  function downloadFilename(response, fallback) {
    const disposition = response.headers.get("Content-Disposition") || "";
    const utf8Match = disposition.match(/filename\*=UTF-8''([^;]+)/i);
    const plainMatch = disposition.match(/filename="?([^";]+)"?/i);
    let value = utf8Match?.[1] || plainMatch?.[1] || fallback;
    try {
      value = decodeURIComponent(value);
    } catch (_error) {
      // Mantém o nome legível fornecido pelo servidor quando não for URL encoded.
    }
    return String(value || fallback).split(/[\\/]/).pop().replace(/[\r\n]/g, "") || fallback;
  }

  async function downloadCapCutLocalHandoff(event) {
    event.preventDefault();
    if (!state.project) {
      return announce("Abra um projeto para criar o pacote do CapCut Local.", "warn");
    }
    if (guardCaptionMutation()) return;
    const requestedMode = $("#editor-capcut-handoff-mode")?.value || "quick";
    const mode = requestedMode === "editable" ? "editable" : "quick";
    const button = $("#editor-capcut-handoff-submit");
    let response;
    try {
      setBusy(button, true, "Preparando pacote");
      response = await fetch(
        `${state.apiRoot}/projects/${editorPath(state.project.projectId)}/handoffs/capcut-local?mode=${mode}`,
        {
          method: "GET",
          headers: { Accept: "application/zip, application/json" },
        },
      );
      if (!response.ok) {
        const contentType = response.headers.get("Content-Type") || "";
        let message = response.statusText || "Falha ao criar o pacote.";
        if (contentType.includes("application/json")) {
          const payload = await response.json().catch(() => null);
          const validation = Array.isArray(payload?.detail)
            ? payload.detail.map((item) => item.msg).filter(Boolean).join("; ")
            : "";
          message = payload?.error?.message || validation || payload?.detail || message;
        } else {
          const text = await response.text().catch(() => "");
          if (text) message = text.slice(0, 400);
        }
        throw new EditorApiError(message, { status: response.status });
      }
      const blob = await response.blob();
      if (!blob.size) throw new EditorApiError("O servidor retornou um pacote vazio.");
      const filename = downloadFilename(
        response,
        `capcut-local-${state.project.projectId}-${mode}.zip`,
      );
      const objectUrl = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = objectUrl;
      link.download = filename;
      link.hidden = true;
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.setTimeout(() => URL.revokeObjectURL(objectUrl), 5000);
      announce(`Pacote “${filename}” pronto para o CapCut Local.`, "ok");
    } catch (error) {
      await handleError(error, "Pacote do CapCut Local");
    } finally {
      setBusy(button, false);
      updateProjectBoundControls();
    }
  }

  function bindVoiceEvents() {
    $("#editor-voice-form")?.addEventListener("submit", startVoice);
    $("#editor-voice-preview")?.addEventListener("click", (event) => {
      startVoice(event, { preview: true });
    });
    $("#editor-voice-profile-form")?.addEventListener("submit", createVoiceProfile);
    $("#editor-caption-form")?.addEventListener("submit", startCaptions);
    $("#editor-caption-source")?.addEventListener("change", syncCaptionSource);
    $("#editor-caption-asset")?.addEventListener("change", syncCaptionSource);
    $("#editor-voice-profile")?.addEventListener("change", (event) => {
      if (event.target.value) {
        $("#editor-voice-engine").value = "chatterbox";
        syncVoiceEngineControls();
        updateProjectBoundControls();
      }
    });
    $("#editor-voice-engine")?.addEventListener("change", () => {
      syncVoiceEngineControls();
      updateProjectBoundControls();
    });
    $("#editor-voice-intensity")?.addEventListener("input", syncVoiceIntensityOutput);
  }

  function renderAnalysisStatus(stale = false) {
    const target = $("#editor-analysis-status");
    if (!target) return;
    const available = Boolean(state.capabilities?.captions?.offlineCpuAsr);
    const button = $("#editor-analysis-start");
    if (button && button.getAttribute("aria-busy") !== "true") button.disabled = !state.project || !available;
    target.textContent = !state.project ? "Abra um projeto e importe sua midia para comecar."
      : !available ? "Analise de audio indisponivel: configure o reconhecimento de fala local. O assistente de edicao usa um modelo separado."
      : state.analysis ? `Audio analisado: ${state.analysis.segments?.length || 0} trechos de fala. A timeline foi preservada.`
      : stale ? "O projeto mudou. Analise novamente para atualizar a transcricao."
      : "Pronto para analisar a fala. Nenhuma legenda sera inserida nesta etapa.";
  }

  async function refreshAnalysis() {
    state.analysis = null;
    renderAnalysisStatus();
    const id = state.project?.projectId;
    const revision = state.project?.revision;
    if (!id) return;
    try {
      const payload = await request(`/projects/${editorPath(id)}/analysis`);
      if (state.project?.projectId !== id || state.project?.revision !== revision) return;
      state.analysis = payload.analysis;
      renderAnalysisStatus(payload.stale);
    } catch (_error) {
      if (state.project?.projectId === id) renderAnalysisStatus();
    }
  }

  async function startAnalysis() {
    if (!state.project) return;
    const button = $("#editor-analysis-start");
    try {
      setBusy(button, true, "Analisando");
      const payload = await request(`/projects/${editorPath(state.project.projectId)}/analysis`, {
        method: "POST", body: {expectedRevision: state.project.revision, source: "project", language: "pt"},
      });
      await pollJob(payload.job);
      await refreshAnalysis();
    } catch (error) {
      await handleError(error, "Analisar audio");
    } finally {
      setBusy(button, false);
      renderAnalysisStatus();
    }
  }

  function bindCopilotEvents() {
    $("#editor-analysis-start")?.addEventListener("click", startAnalysis);
    $$("[data-editor-ai-jump]").forEach(button => button.addEventListener("click", () => {
      setToolPanel(button.dataset.editorAiJump);
      $(".editor-inspector-content").scrollTop = 0;
      $(`#editor-tab-${button.dataset.editorAiJump}`)?.focus();
    }));
    $$("[data-editor-ai-prompt]").forEach(button => button.addEventListener("click", () => {
      $("#editor-copilot-instruction").value = button.dataset.editorAiPrompt;
      $("#editor-copilot-instruction").focus();
    }));
    $("#editor-copilot-form")?.addEventListener("submit", reviewCopilot);
    $("#editor-copilot-apply")?.addEventListener("click", applyCopilotProposal);
  }

  function bindExportEvents() {
    $("#editor-export-form")?.addEventListener("submit", startExport);
    $("#editor-capcut-handoff-form")?.addEventListener("submit", downloadCapCutLocalHandoff);
    $("#editor-job-cancel")?.addEventListener("click", cancelActiveJob);
    // Onda 5: destino da exportacao.
    $("#editor-export-pick-dir")?.addEventListener("click", pickExportDir);
    $("#editor-export-open-dir")?.addEventListener("click", () => {
      const target = exportState.outputDir;
      if (!target) return;
      openExportPath(target, false).catch((error) => handleError(error, "Abrir pasta"));
    });
    $("#editor-export-reset-dir")?.addEventListener("click", () => {
      exportState.outputDir = "";
      writeExportPrefs({ outputDir: "" });
      syncExportDestination();
      announce("Os vídeos voltarão para a pasta do projeto.", "info");
    });
    $("#editor-export-list")?.addEventListener("click", (event) => {
      const button = event.target.closest("[data-editor-reveal]");
      if (button) revealExport(button.dataset.editorReveal);
    });
  }

  function bindBaseEvents() {
    $("#editor-project-new-toggle")?.addEventListener("click", openProjectCreate);
    $("#editor-project-new-cancel")?.addEventListener("click", () => closeProjectCreate({ restoreFocus: true }));
    $("#editor-project-create-form")?.addEventListener("submit", createProject);
    $("#editor-project-refresh")?.addEventListener("click", () => loadProjects({
      preferredId: state.project?.projectId || "",
    }));
    $("#editor-project-rename")?.addEventListener("click", renameProject);
    $("#editor-project-delete")?.addEventListener("click", deleteProject);
    $("#editor-project-select")?.addEventListener("change", (event) => loadProject(event.target.value));
    $("#editor-upload-files")?.addEventListener("change", updateUploadButton);
    $("#editor-upload-form")?.addEventListener("submit", uploadAssets);
    $$("[data-editor-kind]").forEach((button) => {
      button.addEventListener("click", () => selectAssetKind(button));
    });
  }

  function init(options = {}) {
    if (state.initialized) return;
    const configuredRoot = String(options.apiBase || "/api/editor").replace(/\/+$/, "");
    state.apiRoot = configuredRoot.endsWith("/api/editor")
      ? configuredRoot
      : `${configuredRoot}/api/editor`;
    state.studioBase = state.apiRoot.slice(0, -"/api/editor".length);
    state.notify = typeof options.notify === "function" ? options.notify : null;
    state.initialized = true;
    bindBaseEvents();
    bindTimelineEvents();
    bindVoiceEvents();
    bindCopilotEvents();
    bindExportEvents();
    syncVoiceEngineControls();
    syncVoiceIntensityOutput();
    renderProject();
    renderCapabilityStatus();
    // Listas de resolucao/FPS/formato: nao bloqueia o boot.
    loadExportOptions();
  }

  async function activate() {
    if (!state.initialized) init();
    state.active = true;
    if (!state.capabilities) await loadCapabilities();
    await loadProjects({ preferredId: state.project?.projectId || "" });
  }

  // Superficie usada por editor-nle.js (onda 1 a 3). Nao e API publica:
  // pode mudar sem aviso, e so a costura entre os dois arquivos.
  window.MaestroEditorSuite = {
    init,
    activate,
    internals: {
      hooks,
      state,
      $,
      $$,
      request,
      html,
      number,
      clamp,
      formatTime,
      editorPath,
      setBusy,
      announce,
      handleError,
      projectClip,
      projectAsset,
      setProject,
      selectClip,
      renderTimeline,
      renderClipInspector,
      renderProject,
      loadCapabilities,
      showPreview,
      clearPreview,
      activePreviewMedia,
      setToolPanel,
      timelineGeometry,
      addAssetToTimeline,
      removeSelectedClip,
      EditorApiError,
      TRACK_LABELS,
    },
  };
})();
