/* Browser regression: run against the local server with Playwright in NODE_PATH.
   Creates one disposable project and deletes only that project in finally. */
const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { execFileSync } = require('node:child_process');
const base = process.env.EDITOR_TEST_URL || 'http://127.0.0.1:8033';
const output = path.resolve(__dirname, '../docs/frontend-review', process.env.EDITOR_BROWSER || 'chromium');
fs.mkdirSync(output, { recursive: true });

(async () => {
  const browser = await chromium.launch({ headless: true, ...(process.env.EDITOR_BROWSER ? { channel: process.env.EDITOR_BROWSER } : {}) });
  const page = await browser.newPage({ viewport: { width: 1920, height: 1080 } });
  const errors = [];
  const report = [];
  page.on('pageerror', error => errors.push(error.message));
  let projectId;
  try {
    await page.goto(`${base}/editor`, { waitUntil: 'domcontentloaded' });
    await page.waitForFunction(() => document.querySelector('#editor-api-status')?.dataset.tone === 'ok');
    assert(await page.locator('#editor-preview-empty').isVisible(), 'empty preview is visible');
    assert(!(await page.locator('#editor-preview-video').isVisible()), 'empty video is hidden');
    await page.locator('#editor-project-new-toggle').click();
    await page.locator('#editor-project-name').fill(`Verificacao visual ${Date.now()}`);
    const created = page.waitForResponse(r => r.url().endsWith('/api/editor/projects') && r.request().method() === 'POST');
    await page.locator('#editor-project-create').click();
    const payload = await (await created).json();
    projectId = payload.project.projectId;
    assert(projectId);
    await page.waitForFunction(id => window.MaestroEditorSuite.internals.state.project?.projectId === id, projectId);
    await page.locator('#editor-upload-files').setInputFiles({
      name: 'amostra-interface.png', mimeType: 'image/png',
      buffer: execFileSync('ffmpeg', ['-v','error','-f','lavfi','-i','color=c=0x153349:s=640x360','-vf','drawbox=x=80:y=70:w=480:h=220:color=0xff9850:t=6','-frames:v','1','-f','image2pipe','-vcodec','png','pipe:1']),
    });
    await page.locator('#editor-upload-submit').click();
    await page.locator('[data-editor-add-asset]').first().waitFor();
    await page.locator('[data-editor-add-asset]').first().click();
    await page.locator('[data-editor-clip]').first().waitFor();
    await page.locator('[data-editor-clip]').first().click();
    await page.locator('#editor-clip-form').waitFor();
    await page.locator('#editor-timeline-add-text').click();
    await page.waitForFunction(() => window.MaestroEditorSuite.internals.state.project.clips.length === 2);
    // Switching preview modes must restore only the selected media, even on repeated clicks.
    await page.locator('[data-editor-preview-asset]').first().click();
    await page.locator('#editor-preview-mode-file').click();
    await page.locator('#editor-preview-mode-file').click();
    assert(await page.locator('#editor-preview-image').isVisible());
    assert(!(await page.locator('#editor-preview-video').isVisible()));
    assert(!(await page.locator('#editor-preview-audio').isVisible()));
    await page.locator('#editor-preview-mode-timeline').click();
    await page.waitForFunction(() => document.querySelector('#editor-preview-status')?.dataset.tone === 'ok', null, {timeout: 90000});
    await page.locator('#editor-preview-mode-timeline').click();
    await page.locator('#editor-preview-mode-file').click();
    assert(await page.locator('#editor-preview-image').isVisible(), 'media survives repeated timeline tab selection');
    assert(!(await page.locator('#editor-preview-video').isVisible()));
    await page.locator('#editor-project-rename').click();
    await page.locator('.ui-dialog').waitFor();
    await page.keyboard.press('Escape');
    assert(!(await page.locator('.ui-dialog').isVisible()));

    for (const [width, height] of [[2560,1440], [1920,1080], [1366,768], [1024,768], [768,1024], [390,844], [360,800]]) {
      await page.setViewportSize({ width, height });
      await page.locator('.editor-system-details summary').click();
      const menu = await page.locator('#editor-capability-status').boundingBox();
      assert(menu.x >= 0 && menu.x + menu.width <= width, 'resources menu fits viewport');
      await page.locator('.editor-system-details summary').click();
      for (const tab of ['clip', 'voice', 'copilot', 'captions', 'export']) {
        await page.locator(`#editor-tab-${tab}`).click();
        assert(await page.locator(`#editor-panel-${tab}`).isVisible());
        const metrics = await page.evaluate(() => {
          const visible = e => e.checkVisibility() && e.getBoundingClientRect().width > 0 && e.getBoundingClientRect().height > 0;
          const overflow = [...document.querySelectorAll('body *')].filter(e => {
            if (!visible(e) || e.closest('.editor-timeline-scroll, .editor-inspector-content, .editor-library-grid, .ui-skip-link')) return false;
            const r = e.getBoundingClientRect();
            return r.right > innerWidth + 2 || r.left < -2;
          }).map(e => e.id || e.className || e.tagName);
          const smallButtons = [...document.querySelectorAll('.btn, .editor-tool-tab, .editor-filter, .tools-tab')]
            .filter(e => visible(e) && e.getBoundingClientRect().height < 43).map(e => e.id || e.textContent.trim());
          const panels = [...document.querySelectorAll('.editor-workspace > .panel')].map(e => e.getBoundingClientRect());
          const overlap = panels.some((a, i) => panels.slice(i + 1).some(b => Math.min(a.right,b.right) - Math.max(a.left,b.left) > 2 && Math.min(a.bottom,b.bottom) - Math.max(a.top,b.top) > 2));
          const preview = document.querySelector('.editor-preview-panel').getBoundingClientRect();
          const transport = document.querySelector('.editor-transport').getBoundingClientRect();
          return { scrollWidth: document.documentElement.scrollWidth, viewport: innerWidth, overflow, smallButtons, overlap, previewOverflow: transport.bottom > preview.bottom + 2 };
        });
        report.push({ width, height, tab, ...metrics });
      }
      await page.locator('#editor-tab-clip').click();
      if (width < 1200) {
        await page.locator('.editor-mobile-nav a[href="#editor-sequence"]').click();
        const sequence = await page.locator('#editor-sequence').boundingBox();
        assert(sequence.y >= 0 && sequence.y < height, 'mobile navigation reaches timeline');
      }
      await page.evaluate(() => {
        document.querySelectorAll('.toast-close').forEach(e => e.click());
        document.querySelectorAll('.editor-library-content, .editor-inspector-content').forEach(e => e.scrollTop = 0);
      });
      await page.evaluate(() => scrollTo(0, 0));
      await page.waitForTimeout(220);
      await page.screenshot({ path: path.join(output, `editor-${width}.png`), fullPage: width < 1200 });
    }
    await page.setViewportSize({ width: 1920, height: 1080 });
    await page.locator('#editor-tab-clip').click();
    await page.locator('#editor-tab-clip').focus();
    await page.keyboard.press('ArrowRight');
    assert.equal(await page.locator('#editor-tab-voice').getAttribute('aria-selected'), 'true');
    for (const tab of ['join','attach','convert','trim','export','text','extract']) {
      await page.locator(`.tools-tab[data-tab="${tab}"]`).click();
      assert(await page.locator(`[data-tabpanel="${tab}"]`).isVisible());
    }
    await page.locator('#editor-fullscreen').click();
    await page.waitForFunction(() => Boolean(document.fullscreenElement));
    await page.locator('#editor-fullscreen').click();
    await page.waitForFunction(() => !document.fullscreenElement);
    fs.writeFileSync(path.join(output, 'report.json'), JSON.stringify({ errors, report }, null, 2));
    assert.deepEqual(errors, [], 'no browser runtime errors');
    assert.deepEqual(report.filter(r => r.scrollWidth > r.viewport + 2 || r.overflow.length || r.smallButtons.length || r.overlap || r.previewOverflow), [], 'layout, overlap and button size checks');
    console.log(`PASS (${process.env.EDITOR_BROWSER || 'chromium'}): ${report.length} viewport/tab checks, import, clip creation, text, rendered preview, dialogs, keyboard, mobile navigation, media tools and fullscreen.`);
  } catch (error) {
    await page.screenshot({path:path.join(output, 'failure.png'), fullPage:true});
    throw error;
  } finally {
    if (projectId) {
      const response = await page.request.delete(`${base}/api/editor/projects/${encodeURIComponent(projectId)}`);
      if (!response.ok()) throw new Error(`Could not clean up disposable project ${projectId}`);
      console.log('Disposable project removed.');
    }
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
