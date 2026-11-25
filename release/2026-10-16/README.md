# Registro da release de 16/10/2026

Esta pasta guarda a **fonte da release entregue**, em forma verificável, separada dos
recibos de execução e dos artefatos de mídia.

## Conteúdo

- `frozen.json` — manifesto dos 483 arquivos congelados da entrega: SHA-256 de cada
  fonte e configuração, lista do que mudou em relação ao lote anterior, autorização
  humana registrada e a declaração de que a entrega usou a política de testes mínimos.
  É a cópia do congelamento original (`artifacts/final_delivery_20261016/frozen.json`),
  aqui versionada porque identifica as fontes do EXE entregue.

## Onde ficam as configurações de runtime

As quatro configurações que acompanham o executável na instalação ficam na **raiz do
produto** (o código as procura ao lado do EXE):

- `omnivoice_runtime.json` — motor de voz (versões, hashes do modelo, VRAM mínima);
- `voice_conversion_runtime.json` — conversão fala→fala (OpenVoice V2 + HDemucs);
- `content_index_runtime.json` — busca por conteúdo (Whisper, AST, Ollama, OCR);
- `ofm_runtime.json` — utilitário Our Free Model.

Elas guardam caminhos absolutos do runtime local em `dados/runtime/` e hashes dos
modelos; **não** contêm credenciais. O Git versiona esses arquivos porque são fonte
de verdade da instalação.

## O que não entra no Git

- `artifacts/` — provas de execução, mídia de ensaio, backups e EXEs intermediários;
- `docs/reports/` — recibos de gate (XML, logs, JSON de execução);
- `entrega/` — cópias do executável distribuído;
- `dados/` — projetos do usuário, mídia, jobs e modelos neurais.

Esses itens continuam no disco do computador; apenas não são versionados.
