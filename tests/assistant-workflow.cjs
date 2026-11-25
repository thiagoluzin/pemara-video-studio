/* Integration test: real API/FFmpeg, deterministic AI/ASR, isolated project storage. */
const {chromium} = require('playwright');
const {spawn, execFileSync} = require('node:child_process');
const assert = require('node:assert/strict');
const path = require('node:path');
const fs = require('node:fs');
const root = path.resolve(__dirname, '..');
const base = 'http://127.0.0.1:8034';
const output = path.join(root, 'docs', 'assistant-review');
fs.mkdirSync(output, {recursive:true});

(async () => {
  // Do not use or shut down an unrelated service already listening on this port.
  let occupied = false;
  try {await fetch(base); occupied = true;} catch {}
  assert(!occupied, 'Test port 8034 must be free');
  const server = spawn(path.join(root, '.venv', 'Scripts', 'python.exe'), [path.join(__dirname,'browser_server.py')], {windowsHide:true, stdio:['ignore','pipe','pipe']});
  let logs = '';
  server.stderr.on('data', data => logs += data);
  let browser, page;
  try {
    let ready = false;
    for(let i=0;i<80;i++) {
      try {if((await fetch(base+'/editor')).ok) {ready=true;break;}} catch {}
      await new Promise(r=>setTimeout(r,250));
    }
    assert(ready, logs);
    browser = await chromium.launch({headless:true});
    page = await browser.newPage({viewport:{width:1920,height:1080}});
    const errors = [];
    page.on('pageerror', error=>errors.push(error.message));
    await page.goto(base+'/editor');
    await page.waitForFunction(()=>document.querySelector('#editor-api-status').dataset.tone === 'ok');
    await page.locator('#editor-project-new-toggle').click();
    await page.locator('#editor-project-name').fill('Teste assistente');
    await page.locator('#editor-project-create').click();
    await page.waitForFunction(()=>Boolean(window.MaestroEditorSuite.internals.state.project));
    const id = await page.evaluate(()=>window.MaestroEditorSuite.internals.state.project.projectId);
    const file = execFileSync('ffmpeg',['-v','error','-f','lavfi','-i','color=c=0x153349:s=640x360:d=2','-f','lavfi','-i','sine=frequency=440:duration=2','-c:v','libx264','-pix_fmt','yuv420p','-c:a','aac','-movflags','frag_keyframe+empty_moov','-f','mp4','pipe:1']);
    await page.locator('#editor-upload-files').setInputFiles({name:'teste-com-audio.mp4',mimeType:'video/mp4',buffer:file});
    await page.locator('#editor-upload-submit').click();
    await page.locator('[data-editor-add-asset]').first().click();
    await page.locator('[data-editor-clip]').first().waitFor();
    await page.locator('#editor-tab-copilot').click();
    const snapshot = await page.request.get(base+`/api/editor/projects/${id}`).then(r=>r.json());
    await page.locator('#editor-analysis-start').click();
    await page.waitForFunction(()=>document.querySelector('#editor-analysis-status').textContent.includes('Audio analisado'));
    const analyzed = await page.request.get(base+`/api/editor/projects/${id}`).then(r=>r.json());
    assert.deepEqual(analyzed.project.clips, snapshot.project.clips);
    assert.equal(analyzed.project.revision, snapshot.project.revision);
    await page.locator('.editor-ai-advanced summary').click();
    await page.locator('#editor-copilot-model').selectOption('teste-2');
    await page.locator('#editor-copilot-instruction').fill('Renomeie o projeto para Projeto revisado');
    await page.locator('#editor-copilot-review').click();
    await page.locator('#editor-copilot-proposal').waitFor();
    assert.match(await page.locator('#editor-copilot-reply').textContent(), /teste-2/);
    assert.equal((await page.request.get(base+`/api/editor/projects/${id}`).then(r=>r.json())).project.name, 'Teste assistente');
    await page.locator('#editor-copilot-apply').click();
    await page.waitForFunction(()=>window.MaestroEditorSuite.internals.state.project.name === 'Projeto revisado');
    await page.locator('#editor-copilot-review').click();
    await page.locator('#editor-copilot-proposal').waitFor();
    await page.locator('#editor-timeline-add-text').click();
    await page.waitForFunction(()=>window.MaestroEditorSuite.internals.state.project.clips.length === 2);
    await page.locator('#editor-tab-copilot').click();
    assert(await page.locator('#editor-copilot-apply').isDisabled(), 'stale proposal cannot be applied');
    await page.locator('#editor-copilot-instruction').fill('demore antes de propor');
    const queued = page.waitForResponse(r=>r.url().endsWith('/assistant/jobs') && r.request().method()==='POST');
    await page.locator('#editor-copilot-review').click();
    const job = (await (await queued).json()).job;
    await page.locator('#editor-job-cancel').click();
    await page.waitForFunction(()=>document.querySelector('#editor-job-cancel').disabled);
    assert.equal((await page.request.get(base+`/api/editor/jobs/${job.jobId}`).then(r=>r.json())).job.status, 'canceled');
    // Explicit legend generation is the only step here that inserts ASR text.
    await page.locator('[data-editor-ai-jump="captions"]').click();
    assert(await page.locator('#editor-panel-captions').isVisible());
    await page.locator('#editor-caption-source').selectOption('project');
    await page.locator('#editor-caption-generate').click();
    await page.waitForFunction(()=>window.MaestroEditorSuite.internals.state.project.clips.some(c=>c.generatedBy==='offline_cpu_asr'));
    await page.locator('#editor-tab-copilot').click();
    await page.locator('[data-editor-ai-jump="voice"]').click();
    assert(await page.locator('#editor-panel-voice').isVisible());
    assert(!(await page.locator('#editor-caption-form').isVisible()), 'captions are separate from narration');
    await page.locator('#editor-tab-copilot').click();
    await page.evaluate(()=>{scrollTo(0,0);document.querySelector('.editor-inspector-content').scrollTop=0;document.querySelectorAll('.toast-close').forEach(e=>e.click());});
    await page.waitForTimeout(250);
    await page.screenshot({path:path.join(output,'assistant-desktop.png')});
    await page.setViewportSize({width:390,height:844});
    await page.locator('.editor-mobile-nav a[href="#editor-tools"]').click();
    await page.screenshot({path:path.join(output,'assistant-phone.png')});
    await new Promise(r=>setTimeout(r,5200));
    assert.equal((await page.request.get(base+`/api/editor/jobs/${job.jobId}`).then(r=>r.json())).job.status, 'canceled');
    assert.deepEqual(errors, []);
    await page.request.delete(base+`/api/editor/projects/${id}`);
    await browser.close(); browser=null;
    // Re-run the responsive suite against this backend, in both browsers sequentially.
    for (const channel of ['', 'msedge']) {
      console.log(execFileSync(process.execPath,[path.join(__dirname,'frontend-layout.cjs')], {env:{...process.env, EDITOR_TEST_URL:base, EDITOR_BROWSER:channel}, windowsHide:true, encoding:'utf8'}));
    }
    fs.writeFileSync(path.join(output,'report.json'),JSON.stringify({status:'passed',backend:'real, isolated',ai:'deterministic test provider',asr:'synthetic transcript',checks:['analysis does not edit','selected model','review then apply','stale proposal','cancel discards late result','explicit captions','separate narration','responsive Chromium and Edge'],errors},null,2));
    console.log('PASS: assistant workflow, API, render and responsive integration. No user project or model used.');
  } catch(error) {
    if(page && !page.isClosed()) await page.screenshot({path:path.join(output,'failure.png'),fullPage:true});
    if(logs) console.error(logs.slice(-4000));
    throw error;
  } finally {
    if(browser) await browser.close();
    try {await fetch(base+'/__test_shutdown',{method:'POST'});} catch {}
    const stopped = new Promise(resolve=>server.once('exit',resolve));
    await Promise.race([stopped,new Promise(resolve=>setTimeout(resolve,5000))]);
    if(server.exitCode===null) server.kill();
  }
})().catch(error=>{console.error(error);process.exitCode=1;});
