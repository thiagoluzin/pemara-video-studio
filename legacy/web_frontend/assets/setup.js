/* Assistente de instalação do Editor Pemara */
(function () {
  "use strict";

  var state = {
    step: 1,
    mode: "",
    providers: [],
    models: [],
    env: {},
    testing: false,
    detected: null,
    provision: {},
    provisionDone: false,
  };

  var $ = function (id) { return document.getElementById(id); };

  function esc(text) {
    return String(text === null || text === undefined ? "" : text)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  }

  function status(text, tone) {
    var el = $("setup-test-status");
    if (!el) return;
    el.textContent = text || "";
    el.dataset.tone = tone || "";
  }

  // Toast compartilhado com o editor (MaestroEditorUI). Tons "ok"/"error"/"info";
  // cap automatico de 4; botao de fechar; hover-pausa. Sem essa lib, cai
  // para o toast minimalista antigo (sem tom e sem cap).
  var notify = (function () {
    var host = document.getElementById("toast");
    var ui = (typeof window !== "undefined") ? window.MaestroEditorUI : null;
    if (ui && host) return ui.mountToast(host);
    return function (message, opts) {
      if (!host) return;
      var item = document.createElement("div");
      item.className = "toast-item";
      item.textContent = String(message || "");
      if (opts && opts.tone) item.dataset.tone = opts.tone;
      host.appendChild(item);
      setTimeout(function () { item.remove(); }, 4200);
    };
  })();

  // Normaliza a chamada antiga `toast(msg)` para o novo notify.
  // Aceita tone opcional ("info" padrao, "error" para falhas, "ok" para sucesso).
  function toast(message, tone) {
    notify(String(message || ""), { tone: tone || "info", duration: 4200 });
  }

  function showStep(step) {
    state.step = step;
    var panels = document.querySelectorAll(".setup-panel");
    Array.prototype.forEach.call(panels, function (panel) {
      panel.classList.toggle("hidden", Number(panel.dataset.panel) !== step);
    });
    var items = document.querySelectorAll(".setup-steps li");
    Array.prototype.forEach.call(items, function (item) {
      item.classList.toggle("active", Number(item.dataset.step) === step);
    });
    $("setup-back").disabled = step === 1;
    if (step === 4) {
      renderSummary();
      $("setup-next").disabled = false;
      $("setup-next").textContent = "Salvar e abrir o editor";
    } else {
      $("setup-next").textContent = "Continuar";
      if (step === 1) $("setup-next").disabled = !state.mode;
      else if (step === 3) $("setup-next").disabled = !$("setup-provider").value;
      else $("setup-next").disabled = false;
    }
    if (step === 2) loadProvision();
  }

  /* A etapa de preparação só existe para IA local; no modo sem IA nem ela nem
     a de provedor fazem sentido. */
  function stepAfter(step) {
    if (step === 1 && state.mode === "cloud") return 3;
    if (step === 1 && state.mode === "none") return 4;
    return step + 1;
  }

  function stepBefore(step) {
    if (step === 3 && state.mode === "cloud") return 1;
    if (step === 4 && state.mode === "none") return 1;
    return step - 1;
  }

  function loadProvision() {
    var host = $("prov-machine");
    if (!host) return;
    host.innerHTML = '<div class="prov-metric"><span>Medindo</span><strong>...</strong></div>';
    $("prov-plan").hidden = true;
    $("prov-steps").innerHTML = "";
    $("prov-result").textContent = "";
    $("prov-run").disabled = true;
    fetch("/api/provision/plan")
      .then(function (r) { return r.json(); })
      .then(function (payload) {
        state.provision = payload || {};
        renderProvision();
      })
      .catch(function () {
        host.innerHTML = '<div class="prov-metric"><span>Falha</span><strong>não deu para medir</strong></div>';
      });
  }

  function renderProvision() {
    var payload = state.provision || {};
    var profile = payload.profile || {};
    var plan = payload.plan || {};
    var gpu = profile.gpu || {};

    var metrics = [
      ["Placa de vídeo", gpu.name || "não identificada"],
      ["Memória de vídeo", gpu.vramGb ? gpu.vramGb + " GB" : "não identificada"],
      ["Memória RAM", profile.ramGb ? profile.ramGb + " GB" : "—"],
      ["Disco livre", profile.diskFreeGb ? profile.diskFreeGb + " GB" : "—"],
    ];
    $("prov-machine").innerHTML = metrics.map(function (item) {
      return '<div class="prov-metric"><span>' + esc(item[0]) + "</span><strong>" +
        esc(item[1]) + "</strong></div>";
    }).join("");

    var tps = plan.expectedTokensPerSecond;
    var subtitle = plan.engine === "none"
      ? "Nenhum modelo local cabe com folga nesta máquina."
      : (plan.downloadGb ? plan.downloadGb + " GB para baixar" : "nada para baixar") +
        (tps ? " · cerca de " + tps + " tokens por segundo" : "");
    var reasons = (plan.reasons || []).map(function (t) { return "<li>" + esc(t) + "</li>"; }).join("");
    var warnings = (plan.warnings || []).map(function (t) { return "<li>" + esc(t) + "</li>"; }).join("");

    var box = $("prov-plan");
    box.hidden = false;
    box.dataset.tone = plan.engine === "none" ? "warning" : "ok";
    box.innerHTML = "<h3>" + esc(plan.modelLabel || "sem IA local") + "</h3>" +
      '<div class="prov-size">' + esc(subtitle) + "</div>" +
      (reasons ? '<ul class="prov-reasons">' + reasons + "</ul>" : "") +
      (warnings ? '<ul class="prov-warnings">' + warnings + "</ul>" : "");

    $("prov-steps").innerHTML = (payload.steps || []).map(function (step) {
      return '<div class="prov-step" data-status="' + esc(step.status) + '">' +
        '<span class="prov-dot"></span><span>' + esc(step.label) +
        (step.detail ? " <small>· " + esc(step.detail) + "</small>" : "") + "</span></div>";
    }).join("");

    var button = $("prov-run");
    button.disabled = plan.engine === "none";
    button.textContent = plan.engine === "none" ? "Nada para instalar" : "Instalar tudo para mim";
  }

  function runProvision() {
    var button = $("prov-run");
    button.disabled = true;
    button.textContent = "Instalando...";
    $("prov-progress").classList.remove("hidden");
    fetch("/api/provision/apply", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({}),
    })
      .then(function (r) { return r.json(); })
      .then(function (payload) {
        var job = (payload && payload.job) || {};
        if (!job.jobId) {
          toast("Não foi possível iniciar a instalação.", "error");
          button.disabled = false;
          button.textContent = "Tentar de novo";
          return;
        }
        watchProvision(job.jobId, button);
      })
      .catch(function () {
        toast("Falha ao iniciar a instalação.", "error");
        button.disabled = false;
        button.textContent = "Tentar de novo";
      });
  }

  function watchProvision(jobId, button) {
    var timer = setInterval(function () {
      fetch("/api/tools/jobs/" + jobId)
        .then(function (r) { return r.json(); })
        .then(function (payload) {
          var job = payload.job || {};
          $("prov-bar-fill").style.width = (job.percent || 0) + "%";
          $("prov-stage").textContent =
            (job.stage || "trabalhando") + (job.percent ? " · " + job.percent + "%" : "");
          if (job.status === "completed") {
            clearInterval(timer);
            finishProvision(job.result || {}, button);
          } else if (job.status === "failed" || job.status === "canceled") {
            clearInterval(timer);
            $("prov-stage").textContent =
              "Falhou: " + ((job.error || {}).message || "erro inesperado");
            button.disabled = false;
            button.textContent = "Tentar de novo";
          }
        })
        .catch(function () { clearInterval(timer); });
    }, 1500);
  }

  function prefillProvider(providerId, baseUrl, model) {
    var select = $("setup-provider");
    var exists = Array.prototype.some.call(select.options, function (o) { return o.value === providerId; });
    if (exists) select.value = providerId;
    onProviderChange();
    if (baseUrl) $("setup-base-url").value = baseUrl;
    if (model) $("setup-model-manual").value = model;
  }

  function finishProvision(result, button) {
    state.provisionDone = true;
    button.textContent = "Tudo instalado";
    var measure = result.measure || {};
    var message = "";

    if (result.engine === "ollama" && result.model) {
      message = "Pronto: " + result.modelLabel + " instalado e provado a " +
        (measure.tokensPerSecond || "?") + " tokens por segundo" +
        (measure.onGpu ? " na sua placa de vídeo." : " (a placa de vídeo não assumiu; rodando em CPU).");
      prefillProvider("ollama", "http://127.0.0.1:11434", result.model);
    } else if (result.engine === "existing") {
      var existing = (result.plan && result.plan.existing) || {};
      message = "Vou usar a IA local que já existe nesta máquina.";
      prefillProvider(existing.provider || "ollama", existing.baseUrl || "", result.model || "");
    } else {
      message = "Nenhum modelo local coube nesta máquina. O editor funciona igual; " +
        "para ter copiloto, escolha a nuvem e cole sua chave.";
      state.mode = "cloud";
      renderProviders();
    }

    if (result.revisedFrom && result.model) {
      message += " O plano inicial era " + result.revisedFrom + ", a medição corrigiu.";
    }
    if (result.error) message += " " + result.error;
    if (result.whisperOk === false) message += " As legendas não puderam ser baixadas agora.";

    $("prov-result").textContent = message;
    toast(message, result.error ? "error" : "info");
  }

  function renderEnvironment() {
    var host = $("setup-env");
    if (!host) return;
    var env = state.env || {};
    var items = [
      { label: "FFmpeg", ok: env.ffmpeg, text: env.ffmpeg ? "instalado" : "não encontrado" },
      { label: "FFprobe", ok: env.ffprobe, text: env.ffprobe ? "instalado" : "não encontrado" },
      { label: "NVENC (GPU)", ok: env.nvenc, text: env.nvenc ? "disponível" : "usando CPU" },
    ];
    host.innerHTML = items.map(function (item) {
      return '<div class="setup-env-item" data-tone="' + (item.ok ? "ok" : "error") + '">' +
        "<strong>" + item.label + "</strong><span>" + item.text + "</span></div>";
    }).join("");
    if (!env.ffmpeg) {
      toast("FFmpeg não encontrado: instale-o para exportar e usar as ferramentas de mídia.", "error");
    }
  }

  function renderRequirements() {
    var host = $("setup-req-list");
    if (!host) return;
    host.innerHTML = '<div class="tools-note">Verificando a máquina...</div>';
    fetch("/api/system/status")
      .then(function (r) { return r.json(); })
      .then(function (payload) {
        var items = (payload && payload.requirements) || [];
        if (!items.length) {
          host.innerHTML = '<div class="tools-note">Nada a verificar.</div>';
          return;
        }
        host.innerHTML = items.map(function (item) {
          var action = "";
          if (item.installable && item.status !== "ok") {
            action = '<button class="btn primary small" type="button" data-install="' +
              item.id + '">Instalar</button>';
          }
          return '<div class="setup-req-item" data-status="' + item.status + '">' +
            '<span class="setup-req-dot"></span>' +
            '<span class="setup-req-text"><strong>' + item.label + "</strong>" +
            "<span>" + item.purpose + " · " + item.detail + "</span></span>" +
            action + "</div>";
        }).join("");

        Array.prototype.forEach.call(host.querySelectorAll("[data-install]"), function (button) {
          button.addEventListener("click", function () { installComponent(button); });
        });
      })
      .catch(function () {
        host.innerHTML = '<div class="tools-note">Não foi possível verificar agora.</div>';
      });
  }

  function installComponent(button) {
    var component = button.dataset.install;
    button.disabled = true;
    button.textContent = "Instalando...";
    fetch("/api/system/install", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ component: component, model: "gemma3:4b" }),
    })
      .then(function (r) { return r.json(); })
      .then(function (payload) {
        var job = (payload && payload.job) || {};
        if (!job.jobId) {
          toast((payload && payload.error && payload.error.message) || "Não foi possível instalar.", "error");
          button.disabled = false;
          button.textContent = "Instalar";
          return;
        }
        watchInstall(job.jobId, button, component);
      })
      .catch(function () {
        toast("Falha ao iniciar a instalação.", "error");
        button.disabled = false;
        button.textContent = "Instalar";
      });
  }

  function watchInstall(jobId, button, component) {
    var timer = setInterval(function () {
      fetch("/api/tools/jobs/" + jobId)
        .then(function (r) { return r.json(); })
        .then(function (payload) {
          var job = payload.job || {};
          button.textContent = (job.percent || 0) + "%";
          if (job.status === "completed") {
            clearInterval(timer);
            toast(component + " instalado.", "ok");
            renderRequirements();
            renderEnvironment();
          } else if (job.status === "failed" || job.status === "canceled") {
            clearInterval(timer);
            var error = job.error || {};
            toast(error.message || "A instalação falhou.", "error");
            button.disabled = false;
            button.textContent = "Tentar de novo";
          }
        })
        .catch(function () { clearInterval(timer); });
    }, 1500);
  }

  function renderProviders() {
    var select = $("setup-provider");
    if (!select) return;
    if (state.mode === "none") return;
    var filtered = state.providers.filter(function (item) { return item.kind === state.mode; });
    select.innerHTML = filtered.map(function (item) {
      var tag = item.free && item.kind === "cloud" ? " — grátis" : "";
      return '<option value="' + item.id + '">' + esc(item.label) + tag + "</option>";
    }).join("");
    if (filtered.length) select.value = filtered[0].id;
    onProviderChange();
    detectLocal();
  }

  function renderFreeTier(info) {
    var box = $("setup-free");
    if (!box) return;
    var note = info.freeNote || "";
    var link = $("setup-free-link");
    if (!info.free || !note) {
      box.hidden = true;
      return;
    }
    box.hidden = false;
    $("setup-free-text").textContent = note;
    if (info.keyUrl) {
      link.href = info.keyUrl;
      link.hidden = false;
      link.textContent = "Pegar a chave em " + info.keyUrl.replace(/^https?:\/\//, "").split("/")[0];
    } else {
      link.hidden = true;
    }
  }

  function onProviderChange() {
    var id = $("setup-provider").value;
    var info = state.providers.filter(function (item) { return item.id === id; })[0] || {};
    var keyField = $("setup-api-key-field");
    var urlField = $("setup-base-url-field");

    keyField.classList.toggle("hidden", !info.needsKey);
    urlField.classList.remove("hidden");
    $("setup-base-url").value = info.baseUrl || "";
    $("setup-base-url-help").textContent = info.kind === "local"
      ? "Endereço do servidor local. Se estiver nesta máquina, mantenha o padrão."
      : "Endpoint da API. Só altere se usar um proxy ou provedor compatível.";
    $("setup-provider-note").textContent = info.note || "";
    renderFreeTier(info);

    var models = (info.models || []).slice();
    state.models = models;
    renderModels(models);
  }

  function renderModels(models) {
    var select = $("setup-model");
    if (!select) return;
    select.innerHTML = models.length
      ? models.map(function (name) { return '<option value="' + name + '">' + name + "</option>"; }).join("")
      : '<option value="">(nenhum listado — use o campo manual)</option>';
  }

  /* Procura IAs locais já rodando (Ollama, llama.cpp, LM Studio...) e oferece
     para o usuário com um clique, em vez de exigir que ele saiba a porta. */
  function detectLocal() {
    var banner = $("setup-detect");
    if (!banner) return;
    if (state.mode !== "local") {
      banner.hidden = true;
      return;
    }
    $("setup-detect-text").textContent = "Procurando uma IA local nesta máquina...";
    $("setup-detect-use").hidden = true;
    banner.hidden = false;

    fetch("/api/setup/detect")
      .then(function (response) { return response.json(); })
      .then(function (payload) {
        var items = (payload && payload.items) || [];
        state.detected = items[0] || null;
        if (!state.detected) {
          banner.hidden = true;
          return;
        }
        var model = (state.detected.models || [])[0] || "";
        $("setup-detect-text").innerHTML =
          "Encontrei uma IA local rodando: <strong>" + state.detected.label + "</strong>" +
          (model ? " — modelo <strong>" + model + "</strong>" : "");
        $("setup-detect-use").hidden = false;
      })
      .catch(function () { banner.hidden = true; });
  }

  function useDetected() {
    var found = state.detected;
    if (!found) return;
    var select = $("setup-provider");
    var option = Array.prototype.filter.call(select.options, function (item) {
      return item.value === found.provider;
    })[0];
    if (option) select.value = found.provider;
    onProviderChange();
    $("setup-base-url").value = found.baseUrl || "";
    state.models = (found.models || []).slice();
    renderModels(state.models);
    if (state.models.length) {
      $("setup-model-manual").value = "";
    }
    $("setup-detect").hidden = true;
    toast("IA local selecionada. Clique em testar conexão.", "ok");
  }

  function collectPayload() {
    if (state.mode === "none") {
      return {
        mode: "none", provider: "groq", baseUrl: "", apiKey: "", model: "",
        temperature: 0.2, maxTokens: 1024,
      };
    }
    return {
      mode: state.mode,
      provider: $("setup-provider").value,
      baseUrl: $("setup-base-url").value.trim(),
      apiKey: $("setup-api-key").value.trim(),
      model: $("setup-model-manual").value.trim() || $("setup-model").value || "",
      temperature: 0.2,
      maxTokens: 1024,
    };
  }

  function testConnection() {
    if (state.testing) return;
    state.testing = true;
    status("Testando...", "busy");
    fetch("/api/setup/test", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(collectPayload()),
    })
      .then(function (response) { return response.json(); })
      .then(function (payload) {
        if (payload && payload.ok) {
          state.models = payload.models || [];
          renderModels(state.models);
          status(state.models.length + " modelo(s) encontrado(s).", "ok");
        } else {
          var error = (payload && payload.error) || {};
          status(error.message || "Não foi possível conectar.", "error");
        }
      })
      .catch(function () { status("Falha ao falar com o servidor local.", "error"); })
      .then(function () { state.testing = false; });
  }

  function renderSummary() {
    var payload = collectPayload();
    var providerLabel = ($("setup-provider").selectedOptions[0] || {}).textContent || payload.provider;
    var modeLabel = payload.mode === "local"
      ? "Local (sua placa de vídeo)"
      : (payload.mode === "none" ? "Só edição (sem IA)" : "Nuvem (API)");
    var rows = [
      ["Modo", modeLabel],
      ["Provedor", payload.mode === "none" ? "nenhum" : providerLabel],
      ["Endereço", payload.mode === "none" ? "—" : (payload.baseUrl || "(padrão do provedor)")],
      ["Modelo", payload.mode === "none" ? "—" : (payload.model || "(automático)")],
      ["Chave de API", payload.mode === "none"
        ? "não usada"
        : (payload.apiKey ? "informada" : "não usada neste modo")],
      ["FFmpeg", state.env.ffmpeg ? "pronto" : "ausente"],
    ];
    $("setup-summary").innerHTML = rows.map(function (row) {
      return "<dt>" + row[0] + "</dt><dd>" + row[1] + "</dd>";
    }).join("");
  }

  function save(then) {
    fetch("/api/setup/save", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(collectPayload()),
    })
      .then(function (response) { return response.json(); })
      .then(function () { then(); })
      .catch(function () { toast("Não foi possível salvar a configuração.", "error"); });
  }

  function bind() {
    var cards = document.querySelectorAll(".setup-card");
    Array.prototype.forEach.call(cards, function (card) {
      card.addEventListener("click", function () {
        state.mode = card.dataset.mode;
        Array.prototype.forEach.call(cards, function (other) {
          other.setAttribute("aria-pressed", other === card ? "true" : "false");
        });
        renderProviders();
        $("setup-next").disabled = false;
      });
    });

    $("setup-provider").addEventListener("change", onProviderChange);
    $("setup-test").addEventListener("click", testConnection);

    var useDetectedBtn = $("setup-detect-use");
    if (useDetectedBtn) useDetectedBtn.addEventListener("click", useDetected);

    var rescan = $("setup-rescan");
    if (rescan) rescan.addEventListener("click", function () { renderRequirements(); });

    var runButton = $("prov-run");
    if (runButton) runButton.addEventListener("click", runProvision);

    $("setup-next").addEventListener("click", function () {
      if (state.step === 4) {
        save(function () { window.location.href = "/"; });
        return;
      }
      showStep(stepAfter(state.step));
    });

    $("setup-back").addEventListener("click", function () {
      if (state.step > 1) showStep(stepBefore(state.step));
    });

    $("setup-skip").addEventListener("click", function () {
      if (!state.mode) state.mode = "local";
      save(function () { window.location.href = "/"; });
    });
  }

  function boot() {
    fetch("/api/setup/status")
      .then(function (response) { return response.json(); })
      .then(function (payload) {
        state.env = (payload && payload.environment) || {};
        renderEnvironment();
        renderRequirements();
        var ai = (payload && payload.ai) || {};
        if (ai.hasApiKey && $("setup-api-key")) $("setup-api-key").value = ai.apiKey || "";
      })
      .catch(function () { toast("Servidor local não respondeu.", "error"); });

    fetch("/api/setup/providers")
      .then(function (response) { return response.json(); })
      .then(function (payload) {
        state.providers = (payload && payload.items) || [];
        state.mode = "local";
        renderProviders();
      })
      .catch(function () { toast("Não foi possível carregar os provedores.", "error"); });

    bind();
    showStep(1);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();
