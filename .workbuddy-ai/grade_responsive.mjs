// Onda 7: a aba Cor em 6 viewports -- overflow horizontal e alvos de toque.
// Os sliders sao gerados por JS, entao so o navegador prova que cabem na
// tela e que o dedo alcanca.
import { chromium } from "file:///C:/Users/PEMARA%20TECH/.workbuddy-ai/binaries/node/workspace/node_modules/playwright-core/index.mjs";

const EDGE = "C://Program Files (x86)//Microsoft//Edge//Application//msedge.exe";
const BASE = process.argv[2] || "http://127.0.0.1:8055";
const VIEWPORTS = [
  { w: 360, h: 740, coarse: true },
  { w: 390, h: 844, coarse: true },
  { w: 430, h: 932, coarse: true },
  { w: 768, h: 1024, coarse: true },
  { w: 1366, h: 900, coarse: false },
  { w: 1600, h: 1000, coarse: false },
];

const problems = [];
const log = (ok, label, detail = "") => {
  console.log(`  [${ok ? " OK " : "FAIL"}] ${label}${detail ? "  -> " + detail : ""}`);
  if (!ok) problems.push(label);
};

const browser = await chromium.launch({ executablePath: EDGE });

// Projeto de teste (a aba precisa de um projeto aberto para ter o que ajustar).
const seed = await browser.newPage({ viewport: { width: 1366, height: 900 } });
await seed.goto(`${BASE}/`, { waitUntil: "domcontentloaded", timeout: 30000 });
await seed.waitForSelector("#editor-project-select", { timeout: 20000 });
const projectId = await seed.evaluate(async () => {
  const r = await fetch("/api/editor/projects", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name: "Cor responsivo", width: 1280, height: 720, fps: 30 }),
  });
  return (await r.json()).project.projectId;
});
await seed.close();

for (const vp of VIEWPORTS) {
  console.log(`== ${vp.w}x${vp.h}${vp.coarse ? " (toque)" : ""} ==`);
  const page = await browser.newPage({
    viewport: { width: vp.w, height: vp.h },
    hasTouch: vp.coarse,
    isMobile: false,
  });
  page.setDefaultTimeout(15000);
  await page.goto(`${BASE}/`, { waitUntil: "domcontentloaded", timeout: 30000 });
  await page.waitForSelector("#editor-project-select");
  await page.waitForTimeout(1000);
  await page.selectOption("#editor-project-select", projectId);
  await page.waitForTimeout(1800);
  await page.click("#editor-tab-grade");
  await page.waitForTimeout(700);

  const metrics = await page.evaluate(() => {
    const sliders = [...document.querySelectorAll("#editor-grade-sliders input[type='range']")];
    const labels = [...document.querySelectorAll("#editor-grade-sliders label")];
    const alvos = [
      "#editor-grade-enabled",
      "#editor-grade-preset",
      "#editor-grade-reset",
      ...sliders.map((el) => `#${el.id}`),
    ]
      .map((sel) => {
        const el = document.querySelector(sel);
        if (!el) return null;
        // O alvo real do checkbox e o rotulo que o envolve (44 px), nao a
        // caixinha de 18 px: medir a caixinha da falso negativo.
        const alvo = el.closest("label") || el;
        const r = alvo.getBoundingClientRect();
        return { sel, h: Math.round(r.height), w: Math.round(r.width) };
      })
      .filter(Boolean);
    const outputs = [...document.querySelectorAll("#editor-grade-sliders output")];
    return {
      overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
      sliders: sliders.length,
      labels: labels.length,
      alvos,
      menor: alvos.reduce((min, a) => Math.min(min, a.h), 9999),
      // Slider estourando a largura do painel e o sintoma classico de grid .
      foraDoPainel: sliders.filter((el) => {
        const r = el.getBoundingClientRect();
        const p = document.querySelector("#editor-panel-grade").getBoundingClientRect();
        return r.right > p.right + 1 || r.left < p.left - 1;
      }).length,
      outputsVisiveis: outputs.filter((el) => el.getBoundingClientRect().width > 0).length,
    };
  });

  log(metrics.overflow <= 1, "0 px de overflow horizontal", String(metrics.overflow));
  log(metrics.sliders === 7, "7 sliders montados", String(metrics.sliders));
  log(metrics.foraDoPainel === 0, "nenhum slider vaza do painel", String(metrics.foraDoPainel));
  log(metrics.outputsVisiveis === 7, "os 7 valores estao visiveis", String(metrics.outputsVisiveis));
  const piso = vp.coarse ? 40 : 20;
  log(
    metrics.menor >= piso,
    `alvos >= ${piso} px`,
    `menor=${metrics.menor}px (${metrics.alvos.find((a) => a.h === metrics.menor)?.sel})`,
  );
  await page.close();
}

console.log("");
console.log("== cleanup ==");
const done = await browser.newPage();
await done.goto(`${BASE}/`, { waitUntil: "domcontentloaded" });
const removed = await done.evaluate(async (id) => {
  const r = await fetch(`/api/editor/projects/${id}`, { method: "DELETE" });
  return (await r.json()).ok === true;
}, projectId);
log(removed, "projeto de teste removido", projectId);
await browser.close();

console.log("");
console.log(problems.length ? `FALHAS: ${problems.join(", ")}` : "TUDO OK");
process.exit(problems.length ? 1 : 0);
