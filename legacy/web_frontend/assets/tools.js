/* Ferramentas de mídia do editor: extrair/juntar áudio e vídeo, converter e cortar. */
(function () {
  "use strict";

  var API = "/api/tools";
  var state = {
    projectId: "",
    assets: [],
    revision: 1,
    cards: [],
    tab: "extract",
    jobs: [],
    formats: null,
    busy: false,
    assetsToken: 0,
  };

  var $ = function (id) { return document.getElementById(id); };
  var escapeHtml = function (value) { return String(value == null ? "" : value).replace(/[&<>"']/g, function (c) { return {"&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;"}[c]; }); };

  function toast(message) {
    var host = document.getElementById("toast");
    if (!host) return;
    var item = document.createElement("div");
    item.className = "toast-item toast-enter";
    item.setAttribute("role", "status");
    item.textContent = String(message || "");
    host.appendChild(item);
    setTimeout(function () { item.remove(); }, 4200);
  }

  function request(path, options) {
    var config = options || {};
    return fetch(API + path, {
      method: config.method || "GET",
      headers: config.body ? { "Content-Type": "application/json" } : {},
      body: config.body ? JSON.stringify(config.body) : undefined,
    }).then(function (response) {
      return response.json().catch(function () { return {}; });
    });
  }

  /* ------------------------------------------------------------------ */
  /* IA: status e atalho para reconfigurar                                */
  /* ------------------------------------------------------------------ */

  function loadAiStatus() {
    fetch("/api/setup/status")
      .then(function (r) { return r.json(); })
      .then(function (payload) {
        var chip = $("ai-status-chip");
        if (!chip) return;
        var ai = (payload && payload.ai) || {};
        if (!payload || !payload.configured) {
          chip.textContent = "IA não configurada";
          chip.dataset.tone = "warn";
          return;
        }
        var label = ai.mode === "local" ? "IA local" : "IA na nuvem";
        chip.textContent = label + " configurada";
        chip.title = [ai.provider, ai.model].filter(Boolean).join(" · ");
        chip.dataset.tone = "ok";
      })
      .catch(function () {
        var chip = $("ai-status-chip");
        if (chip) { chip.textContent = "IA indisponível"; chip.dataset.tone = "error"; }
      });
  }

  /* ------------------------------------------------------------------ */
  /* Projeto atual e biblioteca                                          */
  /* ------------------------------------------------------------------ */

  function currentProjectId() {
    var select = $("editor-project-select");
    return select ? select.value : "";
  }

  /* A revisao do projeto aberto no editor. A biblioteca muda sem trocar de
   * projeto (upload, exclusao, legendas, voz) e toda escrita avanca a revisao,
   * entao ela e o sinal mais barato de "recarregue a biblioteca". */
  function editorRevision() {
    try {
      var internals = window.MaestroEditorSuite && window.MaestroEditorSuite.internals;
      var project = internals && internals.state && internals.state.project;
      return Number(project && project.revision) || 0;
    } catch (_error) {
      return 0;
    }
  }

  function loadAssets() {
    var projectId = state.projectId;
    if (!projectId) {
      state.assets = [];
      renderPickers();
      return;
    }
    // Uma resposta antiga nao pode sobrescrever uma mais nova.
    var token = ++state.assetsToken;
    fetch("/api/editor/projects/" + projectId)
      .then(function (r) { return r.json(); })
      .then(function (payload) {
        if (token !== state.assetsToken) return;
        var project = (payload && payload.project) || {};
        state.assets = project.assets || [];
        state.revision = project.revision || 1;
        renderPickers();
      })
      .catch(function () {
        if (token !== state.assetsToken) return;
        state.assets = [];
        renderPickers();
      });
  }

  function picker(items, name, filter) {
    var list = (items || []).filter(filter || function () { return true; });
    if (!list.length) {
      return '<div class="tools-picker-empty">Nada disponível. Importe mídias no projeto.</div>';
    }
    return list.map(function (asset) {
      return '<label class="tools-picker-item">' +
        '<input type="checkbox" value="' + asset.assetId + '" name="' + name + '">' +
        "<em style=\"font-style:normal\">" + asset.name + "</em>" +
        "<span>" + asset.kind + " · " + Number(asset.duration || 0).toFixed(1) + "s</span>" +
        "</label>";
    }).join("");
  }

  function options(items, filter) {
    var list = (items || []).filter(filter || function () { return true; });
    if (!list.length) return '<option value="">(nenhum)</option>';
    return list.map(function (asset) {
      return '<option value="' + asset.assetId + '">' + asset.name + "</option>";
    }).join("");
  }

  function renderPickers() {
    var host = $("tools-picker");
    if (host) host.innerHTML = picker(state.assets, "asset", function (a) { return a.kind !== "image"; });

    var videoHost = $("tools-video-picker");
    if (videoHost) videoHost.innerHTML = picker(state.assets, "video", function (a) { return a.kind === "video"; });

    var audioHost = $("tools-audio-picker");
    if (audioHost) audioHost.innerHTML = picker(state.assets, "audio", function (a) { return a.kind === "audio"; });

    var singleVideo = $("tools-single-video");
    if (singleVideo) singleVideo.innerHTML = options(state.assets, function (a) { return a.kind === "video"; });

    var single = $("tools-single-asset");
    if (single) single.innerHTML = options(state.assets, function (a) { return a.kind !== "image"; });

    var trimAsset = $("tools-trim-asset");
    if (trimAsset) trimAsset.innerHTML = options(state.assets, function (a) { return a.kind !== "image"; });

    var convertAsset = $("tools-convert-asset");
    if (convertAsset) convertAsset.innerHTML = options(state.assets, function (a) { return a.kind !== "image"; });

    var textAsset = $("tools-text-asset");
    if (textAsset) textAsset.innerHTML = options(state.assets, function (a) { return a.kind === "video"; });

    var imageAsset = $("image-asset");
    if (imageAsset) imageAsset.innerHTML = options(state.assets, function (a) { return a.kind === "image"; });
  }

  // Resolucoes e FPS deixam de ser hardcoded no HTML: `GET /formats` e a
  // fonte da verdade. Foi assim que o QHD ficou de fora -- o backend tinha
  // 2560x1440 mas o <select> nao listava.
  function resolutionLabel(value) {
    if (value === "original") return "Original";
    var parts = String(value).split("x");
    var w = Number(parts[0]);
    var h = Number(parts[1]);
    if (!w || !h) return String(value);
    var tag = "";
    if (h > w) tag = "Vertical ";
    else if (w === h) tag = "Quadrado ";
    else if (w === 3840) tag = "4K UHD ";
    else if (w === 2560) tag = "QHD 2K ";
    else if (w === 1920) tag = "Full HD ";
    else if (w === 1280) tag = "HD ";
    else if (w === 854) tag = "SD ";
    return tag + "(" + value + ")";
  }

  function fillSelect(select, values, originalLabel, keep) {
    if (!select || !values.length) return;
    select.innerHTML = values.map(function (value) {
      var label = value === "original" ? originalLabel : resolutionLabel(value);
      return '<option value="' + value + '">' + label + "</option>";
    }).join("");
    if (keep && values.indexOf(keep) >= 0) select.value = keep;
  }

  function renderFormatOptions() {
    var resolutions = (state.formats && state.formats.resolutions) || [];
    if (!resolutions.length) return;
    fillSelect($("tools-convert-resolution"), resolutions, "Original", $("tools-convert-resolution").value);
    fillSelect($("tools-join-resolution"), resolutions, "Original", $("tools-join-resolution").value);
    fillSelect($("tools-export-resolution"), resolutions, "Original do projeto", $("tools-export-resolution").value);
  }

  function renderCards() {
    var host = $("tools-text-cards");
    if (!host) return;
    if (!state.cards.length) {
      host.innerHTML = '<div class="tools-note">Nenhum texto ainda. Cole o roteiro e gere os textos.</div>';
      return;
    }
    host.innerHTML = state.cards.map(function (card, index) {
      return '<div class="tools-card-row">' +
        "<small>" + Number(card.start || 0).toFixed(1) + "s</small>" +
        '<input type="text" data-card-text="' + index + '" value="' +
          String(card.text || "").replace(/"/g, "&quot;") + '">' +
        '<input type="number" min="0.5" step="0.5" data-card-duration="' + index +
          '" value="' + Number(card.duration || 3) + '">' +
        '<button class="btn danger small" type="button" data-card-remove="' + index + '">&times;</button>' +
        "</div>";
    }).join("");

    Array.prototype.forEach.call(host.querySelectorAll("[data-card-text]"), function (input) {
      input.addEventListener("change", function () {
        state.cards[Number(input.dataset.cardText)].text = input.value;
      });
    });
    Array.prototype.forEach.call(host.querySelectorAll("[data-card-duration]"), function (input) {
      input.addEventListener("change", function () {
        state.cards[Number(input.dataset.cardDuration)].duration = Number(input.value) || 3;
        recomputeStarts();
        renderCards();
      });
    });
    Array.prototype.forEach.call(host.querySelectorAll("[data-card-remove]"), function (button) {
      button.addEventListener("click", function () {
        state.cards.splice(Number(button.dataset.cardRemove), 1);
        recomputeStarts();
        renderCards();
      });
    });
  }

  function recomputeStarts() {
    var cursor = 0;
    state.cards.forEach(function (card) {
      card.start = Math.round(cursor * 100) / 100;
      cursor += Number(card.duration || 3);
    });
  }

  function readCards() {
    var host = $("tools-text-cards");
    if (!host) return state.cards;
    Array.prototype.forEach.call(host.querySelectorAll("[data-card-text]"), function (input) {
      state.cards[Number(input.dataset.cardText)].text = input.value;
    });
    Array.prototype.forEach.call(host.querySelectorAll("[data-card-duration]"), function (input) {
      state.cards[Number(input.dataset.cardDuration)].duration = Number(input.value) || 3;
    });
    recomputeStarts();
    return state.cards;
  }

  function checked(name) {
    return Array.prototype.slice
      .call(document.querySelectorAll('input[name="' + name + '"]:checked'))
      .map(function (input) { return input.value; });
  }

  /* ------------------------------------------------------------------ */
  /* Abas                                                                */
  /* ------------------------------------------------------------------ */

  function showTab(tab) {
    state.tab = tab;
    Array.prototype.forEach.call(document.querySelectorAll(".tools-tab"), function (button) {
      button.setAttribute("aria-selected", button.dataset.tab === tab ? "true" : "false");
    });
    Array.prototype.forEach.call(document.querySelectorAll("[data-tabpanel]"), function (panel) {
      panel.classList.toggle("hidden", panel.dataset.tabpanel !== tab);
    });
  }

  /* ------------------------------------------------------------------ */
  /* Tarefas                                                             */
  /* ------------------------------------------------------------------ */

  function renderJobs() {
    var host = $("tools-jobs");
    if (!host) return;
    if (!state.jobs.length) {
      host.innerHTML = '<div class="tools-note">Nenhuma tarefa ainda.</div>';
      return;
    }
    host.innerHTML = state.jobs.map(function (job) {
      var result = "";
      if (job.status === "completed" && job.result && job.result.assets) {
        result = job.result.assets.map(function (a) { return a.name; }).join(", ");
      }
      var error = job.error ? job.error.message || job.error.code || "falhou" : "";
      return '<div class="tools-job" data-status="' + job.status + '">' +
        '<div class="tools-job-head"><strong>' + escapeHtml(job.message || job.kind) + "</strong>" +
        "<span>" + escapeHtml(job.stage || job.status) + " · " + (job.percent || 0) + "%</span></div>" +
        '<div class="tools-bar"><i style="width:' + (job.percent || 0) + '%"></i></div>' +
        (result ? '<div class="tools-job-result">gerado: ' + escapeHtml(result) + "</div>" : "") +
        (error ? '<div class="tools-job-error">' + escapeHtml(error) + "</div>" : "") +
        "</div>";
    }).join("");
  }

  function pollJobs() {
    var running = state.jobs.filter(function (job) {
      return job.status !== "completed" && job.status !== "failed" && job.status !== "canceled" && job.status !== "interrupted";
    });
    if (!running.length) return;
    request("/jobs?projectId=" + state.projectId + "&limit=20").then(function (payload) {
      var remote = (payload && payload.items) || [];
      state.jobs = state.jobs.map(function (job) {
        var updated = remote.filter(function (item) { return item.jobId === job.jobId; })[0];
        return updated || job;
      });
      renderJobs();
      var finished = state.jobs.some(function (job) { return job.status === "completed"; });
      if (finished) loadAssets();
    });
  }

  function loadJobHistory() {
    var projectId = state.projectId;
    if (!projectId) { state.jobs = []; renderJobs(); return; }
    request("/jobs?projectId=" + encodeURIComponent(projectId) + "&limit=20").then(function (payload) {
      if (state.projectId !== projectId) return;
      state.jobs = payload.items || [];
      renderJobs();
    }).catch(function () {});
  }

  function submit(path, payload, label) {
    if (!state.projectId) {
      toast("Selecione um projeto primeiro.");
      return;
    }
    if (state.busy) return;
    state.busy = true;
    request(path, { method: "POST", body: payload })
      .then(function (response) {
        if (response && response.ok && response.job) {
          state.jobs.unshift(response.job);
          renderJobs();
          toast(label + " iniciado.");
        } else {
          var error = (response && response.error) || {};
          toast(error.message || "Não foi possível iniciar a tarefa.");
        }
      })
      .catch(function () { toast("Falha ao falar com o servidor local."); })
      .then(function () { state.busy = false; });
  }

  function bind() {
    Array.prototype.forEach.call(document.querySelectorAll(".tools-tab"), function (button) {
      button.addEventListener("click", function () { showTab(button.dataset.tab); });
    });

    var extract = $("tools-extract-submit");
    if (extract) {
      extract.addEventListener("click", function () {
        var ids = checked("asset");
        if (!ids.length) { toast("Selecione pelo menos uma mídia."); return; }
        submit("/extract-audio", {
          projectId: state.projectId,
          assetIds: ids,
          format: $("tools-audio-format").value,
          bitrate: $("tools-audio-bitrate").value,
          merge: $("tools-audio-merge").checked,
        }, "Extração de áudio");
      });
    }

    var join = $("tools-join-submit");
    if (join) {
      join.addEventListener("click", function () {
        var ids = checked("video");
        if (ids.length < 2) { toast("Selecione dois ou mais vídeos."); return; }
        submit("/join-videos", {
          projectId: state.projectId,
          assetIds: ids,
          mode: $("tools-join-mode").value,
          resolution: $("tools-join-resolution").value,
          fps: Number($("tools-join-fps").value) || 30,
          encoder: $("tools-join-encoder").value,
          quality: $("tools-join-quality").value,
        }, "Junção de vídeos");
      });
    }

    var attach = $("tools-attach-submit");
    if (attach) {
      attach.addEventListener("click", function () {
        var videoId = $("tools-single-video").value;
        var ids = checked("audio");
        if (!videoId || !ids.length) { toast("Escolha o vídeo e pelo menos um áudio."); return; }
        submit("/attach-audio", {
          projectId: state.projectId,
          videoAssetId: videoId,
          audioAssetIds: ids,
          mode: $("tools-attach-mode").value,
          volume: Number($("tools-attach-volume").value) || 1,
        }, "Junção de áudio");
      });
    }

    var convert = $("tools-convert-submit");
    if (convert) {
      convert.addEventListener("click", function () {
        var assetId = $("tools-convert-asset").value;
        if (!assetId) { toast("Escolha uma mídia."); return; }
        submit("/convert", {
          projectId: state.projectId,
          assetId: assetId,
          container: $("tools-convert-container").value,
          resolution: $("tools-convert-resolution").value,
          fps: Number($("tools-convert-fps").value) || 0,
          encoder: $("tools-convert-encoder").value,
          quality: $("tools-convert-quality").value,
        }, "Conversão");
      });
    }

    var imageForm = $("image-form");
    if (imageForm) {
      imageForm.addEventListener("submit", function (event) {
        event.preventDefault();
        var assetId = $("image-asset") && $("image-asset").value;
        if (!assetId) { toast("Escolha uma imagem da biblioteca do projeto."); return; }
        submit("/image", {
          projectId: state.projectId,
          assetId: assetId,
          action: $("image-action").value,
          brightness: Number($("image-brilho").value) || 1,
          contrast: Number($("image-contraste").value) || 1,
          scale: 4,
        }, "Imagem");
      });
    }

    var trim = $("tools-trim-submit");
    if (trim) {
      trim.addEventListener("click", function () {
        var assetId = $("tools-trim-asset").value;
        var duration = Number($("tools-trim-duration").value) || 0;
        if (!assetId || duration <= 0) { toast("Escolha a mídia e a duração do corte."); return; }
        submit("/trim", {
          projectId: state.projectId,
          assetId: assetId,
          start: Number($("tools-trim-start").value) || 0,
          duration: duration,
          reencode: $("tools-trim-reencode").checked,
        }, "Corte");
      });
    }

    var exportBtn = $("tools-export-submit");
    if (exportBtn) {
      exportBtn.addEventListener("click", function () {
        if (!state.projectId) { toast("Selecione um projeto primeiro."); return; }
        // A revisão muda a cada alteração: sempre busca a atual antes de exportar.
        fetch("/api/editor/projects/" + state.projectId)
          .then(function (r) { return r.json(); })
          .then(function (payload) {
            var revision = ((payload && payload.project) || {}).revision || 1;
            state.revision = revision;
            submit("/export-timeline", {
              projectId: state.projectId,
              expectedRevision: revision,
              profile: $("tools-export-profile").value,
              encoder: $("tools-export-encoder").value,
              container: $("tools-export-container").value,
              resolution: $("tools-export-resolution").value,
              quality: $("tools-export-quality").value,
            }, "Exportação da timeline");
          })
          .catch(function () { toast("Não foi possível ler o projeto."); });
      });
    }

    var generate = $("tools-text-generate");
    if (generate) {
      generate.addEventListener("click", function () {
        var script = $("tools-text-script").value.trim();
        if (!script) { toast("Escreva o roteiro primeiro."); return; }
        var note = $("tools-text-source");
        if (note) note.textContent = "gerando...";
        fetch("/api/tools/script-cards", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ script: script, secondsPerCard: 3.0, useAi: true }),
        })
          .then(function (r) { return r.json(); })
          .then(function (payload) {
            if (payload && payload.ok) {
              state.cards = payload.cards || [];
              renderCards();
              if (note) {
                note.textContent = payload.source === "ai"
                  ? "textos gerados pela IA — revise antes de aplicar"
                  : "dividido automaticamente (IA não configurada) — edite à vontade";
              }
            } else {
              if (note) note.textContent = "";
              toast((payload && payload.error && payload.error.message) || "Não foi possível gerar.");
            }
          })
          .catch(function () { if (note) note.textContent = ""; toast("Falha ao falar com o servidor."); });
      });
    }

    var textSubmit = $("tools-text-submit");
    if (textSubmit) {
      textSubmit.addEventListener("click", function () {
        var assetId = $("tools-text-asset").value;
        var cards = readCards();
        if (!assetId) { toast("Escolha o vídeo que vai receber o texto."); return; }
        if (!cards.length) { toast("Gere os textos do roteiro primeiro."); return; }
        submit("/burn-text", {
          projectId: state.projectId,
          assetId: assetId,
          cards: cards,
          style: $("tools-text-style").value,
          animation: $("tools-text-animation").value,
          encoder: $("tools-text-encoder").value,
        }, "Inserção de texto");
      });
    }

    var select = $("editor-project-select");
    if (select) {
      select.addEventListener("change", function () {
        state.projectId = select.value;
        state.jobs = [];
        renderJobs();
        loadAssets();
        loadJobHistory();
      });
    }
  }

  function boot() {
    loadAiStatus();
    request("/formats").then(function (payload) {
      state.formats = payload;
      renderPickers();
      renderFormatOptions();
    });
    bind();
    showTab("extract");
    renderJobs();

    var sync = setInterval(function () {
      var projectId = currentProjectId();
      if (!projectId) return;
      if (projectId !== state.projectId) {
        state.projectId = projectId;
        state.revision = 0; // projeto novo: recarrega mesmo com revisao igual
        loadAssets();
        loadJobHistory();
        return;
      }
      // Mesmo projeto, biblioteca diferente: sem isto o picker continuava
      // dizendo "Nada disponivel" ate o usuario recarregar a pagina.
      var revision = editorRevision();
      if (revision && revision !== state.revision) loadAssets();
    }, 1200);

    setInterval(pollJobs, 1500);
    window.addEventListener("beforeunload", function () { clearInterval(sync); });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();
