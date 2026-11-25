# Entrega técnica — pilha de vídeo, parâmetros e presets

EXE instalado `fead09618b49fce9653017de6ea6cbb69f2a5f958b62bce15b621142216bd1a3`, 206132410 bytes. Base `D:\Pemara_editor\entrega\PemaraVideoStudio-2026-10-31-efeitos`. Backup `D:\Pemara_editor\artifacts\release_effects-workflow-20261031-r1\root_before`. Recibo `docs/reports/ENTREGA-EFEITOS-PRESETS-2026-10-31.json`.

## Alterações

Aplicar um preset instancia IDs novos e parâmetros independentes. Acrescentar conserva os IDs existentes e evita reutilizar o ID salvo no template. Efeitos legados sem ID ou com IDs duplicados recebem identidades estáveis numa cópia para a interface; ler não grava nem altera o projeto. A primeira edição persiste a pilha identificada.

O inspetor passa a mostrar os parâmetros reais do catálogo no clipe, mestre e trilha. Sliders de valor único ficam ocultos para efeitos com parâmetros, sem bindings undefined. Gestos usam a mesma chave do comando para um undo. Saturação adicionada pelo catálogo usa o valor padrão 1,3, e o normalizador reconhece o formato params.value legado. Pilhas estruturais fora de ordem são recusadas ao salvar/importar/aplicar/reordenar, com mensagem.

O navegador mostra avisos de importação parcial e presets inválidos da biblioteca. Arquivo UTF-8 inválido tem erro de leitura; JSON inválido e versão futura recusam sem mudar projeto ou preset existente. FileDialogs têm handlers verificáveis sem abrir o seletor nativo.

A jornada reproduziu que o histórico do mestre não restaurava masterEffects. O comando agora captura/restaura só esse campo do asset, incluindo a ausência original da chave. Gesto conserva estado inicial/final e atualiza a expectativa ao coalescer. Mudanças posteriores em favoritos, importações e clipes permanecem. Conflito com efeitos mais novos recusa sem escrever nem perder a ação disponível; nenhum snapshot geral de assets substitui metadados posteriores.

## Evidências mínimas

Onze focados passaram, sem skips/falhas/erros, incluindo identidades/alias, ordem estrutural, saturação e histórico do mestre com coalescência, preservação e conflito. Compilação/Ruff e bundle CodeType/QML/JS dos 552 arquivos passaram.

O próprio EXE acionou busca e linha do navegador, parâmetros no inspetor em três escopos, salvar/compartilhar/importar preset com caminho á/#/%, aplicar/acrescentar com IDs distintos, desativar/remover, undo/redo e recusa de ordem estrutural. Importações JSON inválido/versão futura/UTF-8 inválido conservaram o estado. Aviso de importação parcial e arquivo corrompido da biblioteca apareceram no navegador.

Três estados de mídia: pixelize32→gblur3; gblur3→pixelize32; pixelize desativado deixando gblur3. Prévia/exportação 854×480/60 quadros/2s/H.264/AAC, FFprobe/decode completo, sink PTS0,5s e áudio440Hz/ganho unitário. Cada estado foi comparado a FFV1 independente produzido diretamente da fonte com filtros explícitos; PSNR registrado por arquivo, mínimo35dB. Ordem errada ficou em 32.689dB, pelo menos2dB abaixo da referência correta. Comparação alinha quadros CFR por ordinal; PTS do player é conferido separadamente. Outro processo do EXE reabriu exatamente os clipes e o documento do preset persistidos. Isso não persiste o undo da sessão.

Negativos conservados em artifacts/effects_delivery_20261031: original-r1 reproduziu seis casos de identidade/alias/ordem/saturação; source-r1 tinha nome incorreto da API de gesto no harness; source-r2 reproduziu undo do mestre sem restaurar; focused-r2 usou PIL ausente, substituído por QImage sem instalar dependência. source-r3 usou PSNR com timebases incompatíveis (aviso explícito FFmpeg); a mesma mídia retida passou após alinhamento por ordinal. Não houve correção de codec nem redução do limiar para aceitar esse negativo. Source-r4 e reabertura passaram antes do congelamento; a prova própria EXE aprova os bytes distribuídos.

F06.01 fica **parcial**: o fluxo de vídeo descrito está entregue. Edição/ordem e presets da pilha audioEffects ainda precisam de controles e prova junto de F08.01. Catálogo inteiro, máscaras, HDR, tracking, outros critérios e editor completo permanecem fora desta aprovação. Setup de efeitos do mestre/trilha usou addStackEffect; seus parâmetros foram editados nos controles vivos, sem prometer todos os efeitos nos dropdowns atuais.

Sem tela, entradas nativas, microfone, som audível, integral, afetados amplos, corpus ou stress. Mídias privadas/runtimes/backup/base preservados por SHA; o negativo QML combinado anterior continua sem causa atribuída.
