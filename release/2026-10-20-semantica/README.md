# Registro da release de 20/10/2026 — busca semântica

Segunda release de 20/10: a busca semântica local, empacotada e instalada depois da
correção das 500 cenas. Esta pasta guarda a **fonte da release**, separada dos recibos
de execução e dos artefatos de mídia.

## Conteúdo

- `frozen.json` — manifesto das 458 fontes e configurações congeladas: SHA-256 de cada
  arquivo, o que foi compilado e a declaração de que o Ruff passou. Cópia do congelamento
  original (`artifacts/release_20261020-semantica/frozen.json`), versionada porque identifica
  as fontes do executável instalado.

## Executável

- `D:\Pemara_editor\PemaraVideoStudio.exe` — SHA-256
  `87082023eb64894649a866d6002e7a3bd4316b46bc3c02d9b3b712d044713fd4`, 205.115.765 bytes.
- Anterior preservado: SHA-256 `32a8d8f6b5555520df00e884ed972f8f84ae6bada8d25b1f6a6ff7ee6ac36085`
  (correção das 500 cenas), copiado em `artifacts/release_20261020-semantica/root_before/`
  junto com as quatro configurações.
- Recibo: `docs/reports/ENTREGA-BUSCA-SEMANTICA-2026-10-20.json`.
- Relato: `docs/ENTREGA-BUSCA-SEMANTICA-2026-10-20.md`.

## Onde ficam as configurações de runtime

As quatro configurações que acompanham o executável na instalação ficam na **raiz do
produto** (o código as procura ao lado do EXE): `omnivoice_runtime.json`,
`voice_conversion_runtime.json`, `content_index_runtime.json` e `ofm_runtime.json`.
Elas guardam caminhos absolutos do runtime local em `dados/runtime/` e hashes dos modelos;
**não** contêm credenciais.

## O que não entra no Git

- `artifacts/` — provas de execução, mídia de ensaio, backups e EXEs intermediários;
- `docs/reports/` — recibos de gate (XML, logs, JSON de execução), exceto a lista
  consolidada e os recibos de entrega;
- `entrega/` — cópias do executável distribuído;
- `dados/` — projetos do usuário, mídia, jobs e modelos neurais.
