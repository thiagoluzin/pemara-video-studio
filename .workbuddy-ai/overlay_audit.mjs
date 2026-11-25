// Onda 6: auditoria da trilha de sobreposicao no navegador real.
// Confere a faixa nova, o painel do inspetor, os presets de posicao e o
// botao "Marca d'agua" -- e valida cada ajuste no projeto salvo pela API.
import { chromium } from "playwright-core";

const EDGE = "C://Program Files (x86)//Microsoft//Edge//Application//msedge.exe";
const BASE = process.argv[2] || "http://127.0.0.1:8033";
const PROJECT = process.argv[3] || "";

const problems = [];
const log = (ok, label, detail = "") => {
  console.log(`  [${ok ? " OK " : "FAIL"}] ${label}${detail ? "  -> " + detail : ""}`);
  if (!ok) problems.push(label);
};

const browser = await chromium.launch({ executablePath: EDGE });
const page = await browser.newPage({ viewport: { width: 1366, height: 900 } });
page.setDefaultTimeout(10000);
page.on("pageerror", (e) => log(false, "pageerror: " + e.message));
page.on("console", (m) => {
  if (m.type() === "error" && !m.text().includes("404")) log(false, "console.error: " + m.text().slice(0, 160));
});

const project = async () =>
  page.evaluate(async (pid) => {
    const r = await fetch(`/api/editor/projects/${pid}`);
    return (await r.json()).project;
  }, PROJECT);

console.log("== boot ==");
await page.goto(`${BASE}/`, { waitUntil: "domcontentloaded", timeout: 30000 });
await page.waitForSelector("#editor-project-select", { timeout: 20000 });
await page.waitForTimeout(1500);

console.log("== abrir o projeto de teste ==");
await page.selectOption("#editor-project-select", PROJECT);
await page.waitForTimeout(2200);

console.log("== 1. trilha de sobreposicao na timeline ==");
const labels = await page.$$eval(".editor-track-row .editor-track-label", (els) =>
  els.map((e) => e.textContent.trim()),
);
log(labels.includes("Sobreposição"), "rotulo da trilha na timeline", labels.join(" | "));
log(
  await page.evaluate(() => !!document.querySelector('[data-editor-track="overlay"][data-editor-drop-track="overlay"]')),
  "faixa overlay aceita drop",
);

const overlayClip = await page.evaluate(() => {
  const clip = document.querySelector('[data-editor-track="overlay"] [data-editor-clip]');
  if (!clip) return null;
  return { id: clip.dataset.editorClip, track: clip.dataset.track, text: clip.textContent.trim().slice(0, 60) };
});
log(Boolean(overlayClip), "clipe de sobreposicao desenhado", overlayClip ? overlayClip.text : "nao encontrado");
log(overlayClip?.track === "overlay", "clipe carrega data-track=overlay");

console.log("== 2. painel do inspetor ==");
await page.click(`[data-editor-clip="${overlayClip.id}"]`);
await page.waitForTimeout(600);

const panel = await page.evaluate(() => {
  const group = document.querySelector("#editor-clip-overlay-group");
  return {
    visible: group ? !group.classList.contains("hidden") : false,
    x: document.querySelector("#editor-clip-overlay-x")?.value,
    y: document.querySelector("#editor-clip-overlay-y")?.value,
    scale: document.querySelector("#editor-clip-overlay-scale")?.value,
    opacity: document.querySelector("#editor-clip-overlay-opacity")?.value,
    rotation: document.querySelector("#editor-clip-overlay-rotation")?.value,
    animation: document.querySelector("#editor-clip-overlay-animation")?.value,
    scaleText: document.querySelector("#editor-clip-overlay-scale-value")?.textContent,
    opacityText: document.querySelector("#editor-clip-overlay-opacity-value")?.textContent,
    volumeDisabled: document.querySelector("#editor-clip-volume")?.disabled,
    presets: document.querySelectorAll("[data-overlay-preset]").length,
    trackLabel: document.querySelector("#editor-clip-track")?.textContent,
  };
});
log(panel.visible, "grupo Sobreposicao aparece ao selecionar o clipe");
log(panel.trackLabel === "Sobreposição", "inspetor nomeia a trilha", panel.trackLabel);
log(panel.x === "0.97" && panel.y === "0.97", "posicao carregada do projeto", `x=${panel.x} y=${panel.y}`);
log(panel.scale === "0.16", "tamanho carregado", panel.scale);
log(panel.opacity === "0.75" && panel.opacityText === "75%", "opacidade carregada", `${panel.opacity} / ${panel.opacityText}`);
log(panel.animation === "fade", "animacao carregada", panel.animation);
log(panel.presets === 5, "5 atalhos de posicao", String(panel.presets));
log(panel.volumeDisabled === true, "volume desabilitado (sobreposicao nao tem audio)");

console.log("== 3. preset de posicao grava no projeto ==");
await page.click('[data-overlay-preset="0.03,0.03"]');
await page.waitForTimeout(1600);
let saved = await project();
let overlay = saved.clips.find((c) => c.track === "overlay");
log(
  Number(overlay.overlayX) === 0.03 && Number(overlay.overlayY) === 0.03,
  "preset 'Sup. esq.' aplicado no servidor",
  `x=${overlay.overlayX} y=${overlay.overlayY}`,
);

console.log("== 4. animacao pelo painel ==");
await page.selectOption("#editor-clip-overlay-animation", "slide");
await page.waitForTimeout(1600);
saved = await project();
overlay = saved.clips.find((c) => c.track === "overlay");
log(overlay.overlayAnimation === "slide", "animacao 'Subir entrando' salva", overlay.overlayAnimation);

console.log("== 5. botao Marca d'agua ==");
const hasButton = await page.evaluate(() => !!document.querySelector("#editor-timeline-watermark"));
log(hasButton, "botao Marca d'agua na barra da timeline");
const before = saved.clips.filter((c) => c.track === "overlay").length;
await page.click("#editor-timeline-watermark");
await page.waitForTimeout(2200);
saved = await project();
const watermarks = saved.clips.filter((c) => c.track === "overlay" && String(c.label || "").includes("marca d'água"));
log(saved.clips.filter((c) => c.track === "overlay").length === before + 1, "marca d'agua criou um clipe de sobreposicao");
log(watermarks.length === 1, "clipe identificado como marca d'agua", watermarks[0]?.label);
if (watermarks.length) {
  const wm = watermarks[0];
  log(
    Number(wm.overlayOpacity) === 0.75 && Number(wm.overlayX) === 0.97,
    "marca d'agua entra no canto com 75%",
    `x=${wm.overlayX} y=${wm.overlayY} opacity=${wm.overlayOpacity}`,
  );
  log(Number(wm.duration) === Number(saved.duration), "cobre o video todo", `dur=${wm.duration} total=${saved.duration}`);
}

console.log("== 6. layout ==");
const overflow = await page.evaluate(
  () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
);
log(overflow <= 1, "0 px de overflow horizontal", String(overflow));
const rows = await page.$$eval(".editor-track-row", (els) => els.length);
log(rows === 6, "6 trilhas na timeline", String(rows));

await browser.close();
console.log("");
console.log(problems.length ? `FALHAS: ${problems.join(", ")}` : "TUDO OK");
process.exit(problems.length ? 1 : 0);
