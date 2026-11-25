/* Auditoria do painel de exportacao (Onda 5) no Edge real.
 *
 * Roda com:
 *   NODE_PATH=<workspace>/node_modules node .workbuddy-ai/export_panel_audit.mjs
 *
 * Confere:
 *  1. os tres <select> novos existem e estao populados pelo backend
 *  2. QHD e 4K aparecem na lista de resolucao
 *  3. 30/60/90/120 aparecem na lista de FPS
 *  4. MP4/MKV/MOV aparecem na lista de formato
 *  5. o campo "O video vai sair em" e o botao "Escolher pasta" existem
 *  6. o seletor de pasta abre, lista discos e permite escolher
 *  7. nao ha overflow horizontal no painel
 */
// Caminho absoluto: ESM ignora NODE_PATH.
const PLAYWRIGHT = "file:///C:/Users/PEMARA%20TECH/.workbuddy-ai/binaries/node/workspace/node_modules/playwright-core/index.mjs";
const { chromium } = await import(PLAYWRIGHT);

const EXECUTABLE = "C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe";
const BASE = "http://127.0.0.1:8033";

const results = [];
function check(label, ok, detail) {
  results.push({ label, ok: Boolean(ok), detail });
  console.log(`[${ok ? "OK " : "FALHA"}] ${label}${detail ? ` -> ${detail}` : ""}`);
}

const browser = await chromium.launch({ executablePath: EXECUTABLE, headless: true, timeout: 60000 });
console.log("browser ok");
const context = await browser.newContext({ viewport: { width: 1366, height: 900 } });
const page = await context.newPage();
page.setDefaultTimeout(20000);
const errors = [];
page.on("pageerror", (error) => errors.push(String(error)));
page.on("console", (message) => {
  if (message.type() === "error") errors.push(message.text());
});

// `networkidle` nunca chega: o editor faz polling de jobs em segundo plano.
await page.goto(`${BASE}/`, { waitUntil: "domcontentloaded", timeout: 60000 });
await page.waitForSelector("#editor-tab-export", { timeout: 30000 });
await page.waitForTimeout(3500);

console.log("pagina carregada:", await page.title());
// Abre a aba Exportar.
await page.click("#editor-tab-export");
await page.waitForTimeout(1200);
console.log("aba exportar aberta");

const resolution = await page.evaluate(() =>
  Array.from(document.querySelectorAll("#editor-export-resolution option")).map((o) => ({
    value: o.value,
    label: o.textContent.trim(),
  })));
check("select de resolucao populado", resolution.length >= 5, `${resolution.length} opcoes`);
check(
  "QHD na lista",
  resolution.some((o) => o.value === "qhd"),
  resolution.find((o) => o.value === "qhd")?.label || "",
);
check(
  "4K na lista",
  resolution.some((o) => o.value === "4k"),
  resolution.find((o) => o.value === "4k")?.label || "",
);

const fps = await page.evaluate(() =>
  Array.from(document.querySelectorAll("#editor-export-fps option")).map((o) => o.value));
check("FPS tem 30/60/90/120", ["30", "60", "90", "120"].every((v) => fps.includes(v)), fps.join(","));

const containers = await page.evaluate(() =>
  Array.from(document.querySelectorAll("#editor-export-container option")).map((o) => o.value));
check("formatos MP4/MKV/MOV", ["mp4", "mkv", "mov"].every((v) => containers.includes(v)), containers.join(","));

const dest = await page.textContent("#editor-export-dest-path");
check("destino exibido", Boolean(dest && dest.trim()), dest?.trim());
check("botao escolher pasta", await page.isVisible("#editor-export-pick-dir"));
check("campo upscale", await page.isVisible("#editor-export-upscale"));

// Abre o seletor de pasta.
await page.click("#editor-export-pick-dir");
await page.waitForTimeout(1500);
const dialogVisible = await page.isVisible(".ui-folder-list");
check("seletor de pasta abre", dialogVisible);
const drives = await page.evaluate(() =>
  Array.from(document.querySelectorAll(".ui-folder-list button")).map((b) => b.textContent));
check("lista discos/pastas", drives.length > 0, drives.join(","));

if (drives.length) {
  await page.click(".ui-folder-list button");
  await page.waitForTimeout(1500);
  const chosen = await page.textContent(".ui-folder-current");
  await page.click(".ui-dialog-actions .btn.primary");
  await page.waitForTimeout(600);
  const finalDest = await page.textContent("#editor-export-dest-path");
  check("pasta escolhida aplicada", finalDest.trim() === chosen.trim(), `${chosen} => ${finalDest}`);
  check("botao abrir pasta habilitado", !(await page.isDisabled("#editor-export-open-dir")));
  await page.click("#editor-export-reset-dir");
  await page.waitForTimeout(400);
  const reset = await page.textContent("#editor-export-dest-path");
  check("reset volta para pasta do projeto", reset.includes("projeto"), reset.trim());
}

const overflow = await page.evaluate(() => {
  const panel = document.querySelector("#editor-panel-export");
  if (!panel) return -1;
  const rect = panel.getBoundingClientRect();
  return Math.max(0, Math.round(rect.right - window.innerWidth));
});
check("sem overflow no painel", overflow <= 0, `${overflow}px`);

check("sem erro de JS", errors.length === 0, errors.slice(0, 3).join(" | "));

await browser.close();
const failed = results.filter((item) => !item.ok);
console.log(`\n${results.length - failed.length}/${results.length} checks OK`);
process.exit(failed.length ? 1 : 0);
