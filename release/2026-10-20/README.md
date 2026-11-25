# Registro da release de 20/10/2026 — correção das 500 cenas

> Release intermediária: o executável vigente é o da
> [busca semântica](2026-10-20-semantica/README.md) (`87082023…`). O EXE desta release
> (`32a8d8f6…`) está preservado em `artifacts/release_20261020-semantica/root_before/`.

Correção das 500 cenas empacotada e instalada. Esta pasta guarda a **fonte da release**,
em forma verificável, separada dos recibos de execução e dos artefatos de mídia.

## Conteúdo

- `frozen.json` — manifesto das 455 fontes e configurações congeladas: SHA-256 de cada
  arquivo, a lista do que foi compilado e a declaração de que o Ruff passou. É a cópia do
  congelamento original (`artifacts/release_20261020/frozen.json`), versionada porque
  identifica as fontes do executável instalado.

## Executável

- `D:\Pemara_editor\PemaraVideoStudio.exe` — SHA-256
  `32a8d8f6b5555520df00e884ed972f8f84ae6bada8d25b1f6a6ff7ee6ac36085`, 205.109.390 bytes.
- Anterior preservado: SHA-256 `d8ec5a5522f4ccc696998528c16e150e203fc2e0ddd9b4737ecb53f5d5705c72`,
  copiado em `artifacts/release_20261020/root_before/` junto com as quatro configurações.
- Recibo: `docs/reports/ENTREGA-CORRECAO-500-CENAS-2026-10-20.json`.
- Relato: `docs/ENTREGA-CORRECAO-500-CENAS-2026-10-20.md`.

## Onde ficam as configurações de runtime

As quatro configurações que acompanham o executável na instalação ficam na **raiz do
produto** (o código as procura ao lado do EXE): `omnivoice_runtime.json`,
`voice_conversion_runtime.json`, `content_index_runtime.json` e `ofm_runtime.json`.
Elas guardam caminhos absolutos do runtime local em `dados/runtime/` e hashes dos modelos;
**não** contêm credenciais.

## O que não entra no Git

- `artifacts/` — provas de execução, mídia de ensaio, backups e EXEs intermediários;
- `docs/reports/` — recibos de gate (XML, logs, JSON de execução), exceto a lista
  consolidada e o recibo da release;
- `entrega/` — cópias do executável distribuído;
- `dados/` — projetos do usuário, mídia, jobs e modelos neurais.
