// Onda 7: auditoria da camada global de cor no navegador real.
// Confere a aba nova, os sliders gerados a partir de GET /grade-options, o
// preset, o botao de zerar e o toggle -- e valida cada um no projeto salvo.
// ESM ignora NODE_PATH: o pacote e importado pelo caminho absoluto.
import { chromium } from "file:///C:/Users/PEMARA%20TECH/.workbuddy-ai/binaries/node/workspace/node_modules/playwright-core/index.mjs";

const EDGE = "C://Program Files (x86)//Microsoft//Edge//Application//msedge.exe";
const BASE = process.argv[2] || "http://127.0.0.1:8055";

const problems = [];
const log = (ok, label, detail = "") => {
  console.log(`  [${ok ? " OK " : "FAIL"}] ${label}${detail ? "  -> " + detail : ""}`);
  if (!ok) problems.push(label);
};

const browser = await chromium.launch({ executablePath: EDGE });
const page = await browser.newPage({ viewport: { width: 1366, height: 900 } });
page.setDefaultTimeout(15000);
page.on("pageerror", (e) => log(false, "pageerror: " + e.message));
page.on("console", (m) => {
  // 404 de favicon/recurso opcional nao e falha do painel.
  if (m.type() === "error" && !m.text().includes("404")) {
    log(false, "console.error: " + m.text().slice(0, 160));
  }
});

const readProject = (pid) =>
  page.evaluate(async (id) => {
    const r = await fetch(`/api/editor/projects/${id}`);
    return (await r.json()).project;
  }, pid);

console.log("== boot ==");
await page.goto(`${BASE}/`, { waitUntil: "domcontentloaded", timeout: 30000 });
await page.waitForSelector("#editor-project-select", { timeout: 20000 });
await page.waitForTimeout(1200);

console.log("== projeto de teste ==");
const projectId = await page.evaluate(async () => {
  const r = await fetch("/api/editor/projects", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name: "Auditoria de cor", width: 1280, height: 720, fps: 30 }),
  });
  return (await r.json()).project.projectId;
});
log(Boolean(projectId), "projeto criado pela API", projectId);
await page.reload({ waitUntil: "domcontentloaded" });
await page.waitForSelector("#editor-project-select");
await page.waitForTimeout(1200);
await page.selectOption("#editor-project-select", projectId);
await page.waitForTimeout(2200);

console.log("== 1. aba Cor ==");
const tabs = await page.$$eval("[data-editor-panel]", (els) => els.map((e) => e.textContent.trim()));
log(tabs.includes("Cor"), "aba Cor na barra de ferramentas", tabs.join(" | "));
await page.click("#editor-tab-grade");
await page.waitForTimeout(900);
const visible = await page.evaluate(() => {
  const panel = document.querySelector("#editor-panel-grade");
  const clip = document.querySelector("#editor-panel-clip");
  return {
    grade: panel && !panel.classList.contains("hidden"),
    clipHidden: clip && clip.classList.contains("hidden"),
  };
});
log(visible.grade, "painel Cor abre ao clicar na aba");
log(visible.clipHidden, "painel Clipe fecha (so um tabpanel visivel)");

console.log("== 2. sliders vindos do backend ==");
const sliders = await page.evaluate(() => {
  const options = fetch("/api/editor/grade-options");
  return options
    .then((r) => r.json())
    .then((payload) => ({
      fields: payload.fields.length,
      presets: payload.presets.length,
      rendered: document.querySelectorAll("#editor-grade-sliders input[type='range']").length,
      ranges: [...document.querySelectorAll("#editor-grade-sliders input[type='range']")].map((el) => ({
        id: el.id,
        min: el.min,
        max: el.max,
        value: el.value,
        label: el.closest("label")?.textContent.trim().split(" ")[0],
      })),
      select: document.querySelectorAll("#editor-grade-preset option").length,
    }));
});
log(sliders.fields === 7, "backend devolve 7 controles", String(sliders.fields));
log(sliders.rendered === sliders.fields, "um slider por controle", `${sliders.rendered} sliders`);
log(sliders.select === sliders.presets + 1, "select de presets preenchido", `${sliders.select} opcoes`);
const brilho = sliders.ranges.find((item) => item.id === "editor-grade-brightness");
const desfoque = sliders.ranges.find((item) => item.id === "editor-grade-blur");
log(brilho?.min === "-100" && brilho?.max === "100", "brilho vai de -100 a 100", `${brilho?.min}..${brilho?.max}`);
log(desfoque?.min === "0" && desfoque?.max === "100", "desfoque vai de 0 a 100", `${desfoque?.min}..${desfoque?.max}`);
log(
  sliders.ranges.every((item) => Math.abs(Number(item.value)) < 0.001),
  "todo slider comeca no neutro",
  sliders.ranges.map((i) => i.value).join(","),
);

console.log("== 3. preset grava no projeto ==");
await page.selectOption("#editor-grade-preset", "cinema");
await page.waitForTimeout(1800);
let saved = await readProject(projectId);
log(saved.grade.enabled === true, "preset liga a camada", String(saved.grade.enabled));
log(Math.abs(saved.grade.contrast - 1.22) < 0.001, "contraste do preset salvo", String(saved.grade.contrast));
log(Math.abs(saved.grade.vignette - 0.4) < 0.001, "vinheta do preset salva", String(saved.grade.vignette));
const afterPreset = await page.evaluate(() => ({
  contrast: document.querySelector("#editor-grade-contrast")?.value,
  contrastOut: document.querySelector("#editor-grade-contrast-value")?.textContent,
  checked: document.querySelector("#editor-grade-enabled")?.checked,
  preset: document.querySelector("#editor-grade-preset")?.value,
}));
log(Math.abs(Number(afterPreset.contrast) - 22) < 0.01, "slider reflete o preset", afterPreset.contrast);
log(afterPreset.checked === true, "toggle marcado depois do preset");
log(afterPreset.preset === "cinema", "select continua no preset escolhido", afterPreset.preset);

console.log("== 4. slider grava no projeto ==");
await page.evaluate(() => {
  const el = document.querySelector("#editor-grade-brightness");
  el.value = "40";
  el.dispatchEvent(new Event("change", { bubbles: true }));
});
await page.waitForTimeout(1800);
saved = await readProject(projectId);
log(Math.abs(saved.grade.brightness - 0.4) < 0.01, "brilho 40% virou 0.4 no servidor", String(saved.grade.brightness));
log(saved.grade.enabled === true, "camada continua ligada");
const outputText = await page.textContent("#editor-grade-brightness-value");
log(outputText.trim() === "+40", "output mostra +40", outputText);

console.log("== 5. zerar ==");
await page.click("#editor-grade-reset");
await page.waitForTimeout(1800);
saved = await readProject(projectId);
log(saved.grade.enabled === false, "zerar desliga a camada", String(saved.grade.enabled));
log(
  Math.abs(saved.grade.brightness) < 1e-6 && Math.abs(saved.grade.contrast - 1) < 1e-6,
  "zerar volta aos neutros",
  `brilho=${saved.grade.brightness} contraste=${saved.grade.contrast}`,
);
const afterReset = await page.evaluate(() =>
  [...document.querySelectorAll("#editor-grade-sliders input[type='range']")].map((el) => el.value),
);
log(afterReset.every((v) => Math.abs(Number(v)) < 0.001), "sliders voltam ao neutro", afterReset.join(","));

console.log("== 6. toggle ==");
await page.click("#editor-grade-enabled");
await page.waitForTimeout(1600);
saved = await readProject(projectId);
log(saved.grade.enabled === true, "toggle liga a camada", String(saved.grade.enabled));

console.log("== 7. layout ==");
const overflow = await page.evaluate(
  () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
);
log(overflow <= 1, "0 px de overflow horizontal", String(overflow));
const reachable = await page.evaluate(() => {
  const reset = document.querySelector("#editor-grade-reset");
  if (!reset) return false;
  const rect = reset.getBoundingClientRect();
  return rect.width > 0 && rect.height > 0;
});
log(reachable, "botao zerar visivel");

await browser.close();
console.log("");
console.log(problems.length ? `FALHAS: ${problems.join(", ")}` : "TUDO OK");
process.exit(problems.length ? 1 : 0);
