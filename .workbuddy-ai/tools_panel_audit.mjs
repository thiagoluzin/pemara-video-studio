/* Auditoria do painel de ferramentas (Onda 5b) no Edge real.
 *
 * Confere que as listas de resolucao/FPS do conversor e do "juntar videos"
 * sao populadas por GET /api/tools/formats -- inclusive o QHD, que ficava
 * de fora por estar hardcoded no HTML.
 */
const PLAYWRIGHT = "file:///C:/Users/PEMARA%20TECH/.workbuddy-ai/binaries/node/workspace/node_modules/playwright-core/index.mjs";
const { chromium } = await import(PLAYWRIGHT);

const EXECUTABLE = "C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe";
const BASE = "http://127.0.0.1:8033";

const results = [];
function check(label, ok, detail) {
  results.push({ label, ok: Boolean(ok) });
  console.log(`[${ok ? "OK " : "FALHA"}] ${label}${detail ? ` -> ${detail}` : ""}`);
}

const browser = await chromium.launch({ executablePath: EXECUTABLE, headless: true, timeout: 60000 });
const page = await browser.newPage({ viewport: { width: 1440, height: 950 } });
page.setDefaultTimeout(20000);
const errors = [];
page.on("pageerror", (error) => errors.push(String(error)));

// `networkidle` nunca resolve (polling de jobs).
await page.goto(`${BASE}/`, { waitUntil: "domcontentloaded", timeout: 60000 });
console.log("pagina:", await page.title());
// `state: "attached"`: os paineis das abas ficam `hidden` no DOM.
await page.waitForSelector("#tools-convert-resolution", { state: "attached", timeout: 30000 });
await page.waitForTimeout(4000);
console.log("painel pronto");

for (const id of ["tools-convert-resolution", "tools-join-resolution", "tools-export-resolution"]) {
  const options = await page.evaluate((sel) =>
    Array.from(document.querySelectorAll(`#${sel} option`)).map((o) => ({
      value: o.value,
      label: o.textContent.trim(),
    })), id);
  check(`${id} populado`, options.length >= 8, `${options.length} opcoes`);
  check(`${id} tem QHD`, options.some((o) => o.value === "2560x1440"),
    options.find((o) => o.value === "2560x1440")?.label || "");
  check(`${id} tem 4K`, options.some((o) => o.value === "3840x2160"),
    options.find((o) => o.value === "3840x2160")?.label || "");
}

for (const id of ["tools-convert-fps", "tools-join-fps"]) {
  const tag = await page.evaluate((sel) => document.getElementById(sel)?.tagName, id);
  const values = await page.evaluate((sel) =>
    Array.from(document.querySelectorAll(`#${sel} option`)).map((o) => o.value), id);
  check(`${id} e um select`, tag === "SELECT", tag);
  check(`${id} tem 30/60/90/120`, ["30", "60", "90", "120"].every((v) => values.includes(v)), values.join(","));
}

const imagePicker = await page.evaluate(() => document.getElementById("image-asset")?.tagName);
check("painel de imagem usa seletor da biblioteca", imagePicker === "SELECT", imagePicker);
const imageActions = await page.evaluate(() =>
  Array.from(document.querySelectorAll("#image-action option")).map((o) => o.value));
check("acoes de imagem", imageActions.includes("upscale") && imageActions.includes("ajustar"),
  imageActions.join(","));

// O bloco "Ferramentas tecnicas legadas" nao pode enganar ninguem: os
// formularios sem backend precisam estar desativados e avisados.
const legacy = await page.evaluate(() => {
  const details = document.querySelector(".editor-technical-tools");
  if (!details) return null;
  details.open = true;
  const aviso = details.querySelector(".editor-callout")?.textContent || "";
  const buttons = Array.from(details.querySelectorAll("button")).map((b) => ({
    id: b.id || b.textContent.trim(),
    disabled: b.disabled,
  }));
  return { aviso, avisoCurto: aviso.slice(0, 90), buttons };
});
check("bloco legado tem aviso", Boolean(legacy && /não estão ligados/i.test(legacy.aviso)),
  legacy?.avisoCurto || "");
const executar = (legacy?.buttons || []).filter((b) => b.id === "Executar");
check("botoes legados desativados", executar.length === 3 && executar.filter((b) => b.disabled).length === 2,
  JSON.stringify(executar));
check("botao de imagem segue ativo",
  (legacy?.buttons || []).some((b) => b.id === "Executar" && !b.disabled));
check("gerador de audio desativado",
  (legacy?.buttons || []).some((b) => b.id === "studio-audio-submit" && b.disabled));

const overflow = await page.evaluate(() =>
  Math.max(0, Math.round(document.documentElement.scrollWidth - window.innerWidth)));
check("sem overflow horizontal", overflow <= 0, `${overflow}px`);
check("sem erro de JS", errors.length === 0, errors.slice(0, 2).join(" | "));

await browser.close();
const failed = results.filter((item) => !item.ok);
console.log(`\n${results.length - failed.length}/${results.length} checks OK`);
process.exit(failed.length ? 1 : 0);
