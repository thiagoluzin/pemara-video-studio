# Entrega técnica — qualidade, pausa e cache da prévia

EXE instalado `5dcd4680dc8bd4db80cab405c6261ae8f0db457134c281b05de8b1f6a5d79766`, 206098688 bytes. Base completa `D:\Pemara_editor\entrega\PemaraVideoStudio-2026-10-31-previa`. Backup `D:\Pemara_editor\artifacts\release_preview-quality-20261031-r1\root_before`. Recibo `docs/reports/ENTREGA-QUALIDADE-PREVIA-2026-10-31.json`.

Alta qualidade conserva CRF18/veryfast e downscale Lanczos. Desativar usa CRF28/ultrafast/bilinear; a opção explica artefatos e impacto possível, sem prometer aceleração universal. Efeitos/composição continuam na resolução do projeto para preservar coordenadas de texto, máscaras e outros filtros. Áudio 192kbps e exportação permanecem independentes. Qualidade participa de identidade, cache, metadados e deduplicação de jobs; trechos textuais usam o mesmo encoder dos demais para evitar misturar parâmetros na concatenação.

Atualizar prévia mantém a solicitação explícita mesmo com nova revisão antes do dispatch. A troca da prévia pausada conserva o seek pendente enquanto a mídia ainda carrega, evitando consumir a busca num callback antigo. Os dois defeitos foram reproduzidos contra as fontes anteriores e passaram após a correção.

Sete testes focados passaram, sem skips/falhas/erros. Compilação/Ruff e bundle CodeType/QML/JS exatos dos 546 arquivos passaram. Jornada própria EXE: quatro resoluções codificadas 640×360, 320×180, 160×90 e 80×44; 240 quadros/8s/30fps por arquivo, FFprobe/decode completo, custo de composição e métricas reais do sink registrados. O último tem SAR44:45/DAR16:9 e é entregue pelo Qt como 80×45 em pixels quadrados; isso preserva aspecto, não é falha do decoder.

Reprodução 1/4 e pausa Total independentes; playhead e PTS pausados 2.400s. Qualidade medida no mesmo grafo antes de codificar (referência CRF0): PSNR alto 46.925dB e rascunho 44.400dB. É comparação de compressão, não referência independente de efeitos/HDR. Exportações antes/depois da opção têm SHA idêntico. Não inferir apresentação física ou estabilidade de FPS de seis quadros; dados brutos ficam no recibo.

Cache: edição do texto reutiliza um trecho e a base do trecho alterado; fonte, grade, efeito e edição da filha invalidam a identidade; trim altera duração e undo recupera os bytes. Inserção inicial da faixa de caption regenerou os dois trechos conservadores. Controles de uso/limite/limpeza foram acionados na janela offscreen. Limite de segmentos zero deixou zero bytes após rebuild; limpeza conservou a prévia ativa. Orçamento global zero informou proteção do projeto ativo, portanto não é teto absoluto sobre mídia protegida.

Resultado final aninhado com grade, efeito e áudio .5: prévia/export 480p com 240 quadros/8s/H.264/AAC, diferença máxima RGB na área sólida 0.0, FFT440Hz e ganhos [0.49871307611465454, 0.4996078610420227]; decode completo, originais e runtimes preservados por SHA. Cache e cópias duráveis foram verificados separadamente.

Negativos conservados em artifacts/preview_quality_20261031: original-r1, force-original-r1, seek-original-r1, source-r1–r5 e focused-r3. Erros de premissa do harness (geometria codificada versus apresentação; reutilização na primeira criação de faixa; caminho de teste inexistente) não foram transformados em aprovação. Source-r6 passou antes do congelamento; jornada própria EXE é a prova dos bytes empacotados.

F05.03/F05.05/P368/P369/P370 técnicos entregues. Sem tela, entradas nativas, microfone, áudio audível, integral, afetados amplos, corpus ou stress. Não fecha F05.01/F05.02 completos, F05.04/P361 codec/fallback, F05.06/P367 apresentação física, P365 cache restrito à região pedida, demais critérios ou editor completo. O negativo QML combinado do lote anterior continua preservado e sem causa atribuída.
