// Supervisor do serviço OFM independente. Não imprime chaves nem links de login.
import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import { pathToFileURL } from 'node:url';

const [servicePath, dataDir, refreshFlag] = process.argv.slice(2);
if (!path.isAbsolute(servicePath || '') || !path.isAbsolute(dataDir || '')) throw new Error('Absolute paths required');
const { startStandalone } = await import(pathToFileURL(servicePath).href);
const service = await startStandalone({ dataDir, refresh: refreshFlag !== 'offline', probe: false,
  logger: { info() {}, warn() {}, error() {}, debug() {} } });
const instanceId = crypto.randomUUID();
const statePath = path.join(dataDir, 'pemara-service.json');
const stopPath = path.join(dataDir, 'pemara-stop.json');
const state = { pid: process.pid, port: service.port, instanceId, servicePath };
fs.writeFileSync(statePath + '.tmp', JSON.stringify(state), { mode: 0o600 });
fs.renameSync(statePath + '.tmp', statePath);
let closing = false;
async function close() {
  if (closing) return;
  closing = true;
  clearInterval(timer);
  try { await service.close(); }
  finally {
    try {
      if (JSON.parse(fs.readFileSync(statePath, 'utf8')).instanceId === instanceId) fs.unlinkSync(statePath);
    } catch {}
    try {
      if (JSON.parse(fs.readFileSync(stopPath, 'utf8')).instanceId === instanceId) fs.unlinkSync(stopPath);
    } catch {}
  }
}
const timer = setInterval(() => {
  try {
    if (JSON.parse(fs.readFileSync(stopPath, 'utf8')).instanceId === instanceId) void close();
  } catch {}
}, 400);
process.once('SIGINT', close);
process.once('SIGTERM', close);
process.stdout.write(JSON.stringify({ ready: true, port: service.port }) + '\n');
