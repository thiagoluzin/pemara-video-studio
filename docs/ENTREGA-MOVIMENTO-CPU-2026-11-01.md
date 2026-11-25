# Entrega — movimento e estabilização CPU — 01/11/2026

Instalado e conferido: `PemaraVideoStudio.exe`, SHA-256 `72fe45bf0f02481f8d42fec41ccf19f4e19fcf9406a28023b45e513dc7e37158`, 206466045 bytes. Base completa: `D:\Pemara_editor\entrega\PemaraVideoStudio-2026-11-01-movimento-cpu`. Backup anterior: `D:\Pemara_editor\artifacts\release_motion-analysis-20261101-r2\root_before`. Recibo: `docs/reports/ENTREGA-MOVIMENTO-CPU-2026-11-01.json`.

No Inspetor, Movimento e estabilização: região numérica, Analisar/Cancelar, Suavizar/No Motion, janela 0–5 s, Auto Scale/teto 1–2×, revisão de ampliação/bordas e Aplicar/Editar/Remover. O alvo é acompanhado por LK ida/volta e similaridade RANSAC. Perda/ambiguidade/recorte/identidade/revisão/trava recusam sem publicar clipe; aplicar/remover tem histórico. Campo independente dos ajustes visuais e do áudio. Cache com SHA integral da fonte, parâmetros/versão/checksum; JSON quebrado reconstrói. Limites e negativos: `docs/LOTE-MOVIMENTO-CPU-2026-11-01.md`.

Nove casos selecionados (sete novos e duas regressões), 621 fontes/551 Python, compilação/Ruff e bundle exato passaram. R1 congelada passou nove mas não foi construída/instalada; reparo do cache exige R2, única candidata construída. Sem integral, afetados amplos, corpus ou stress.

O próprio EXE carregou o componente QML silencioso e acionou análise, reutilização, aplicação, undo/redo, edição e reabertura. Três MP4 duráveis: export fixo, prévia e export suavizado; 480p/60 quadros/2 s/30 fps/H.264/AAC, 660 Hz/ganho .25 e decode completo. Erro máximo do rastreamento: 0.1036 px. Jitter RMS do centro: original 4.1115, fixo 0.0524, prévia 0.0392, suavizado 1.0647 px. Ampliação fixa 1.08620×; suavizada 1.08330×.

Oráculo independente das matrizes/cantos e imagem original: PSNR 26.814 dB, erro médio das bordas 10.096; margem mínima amostrada 1.038 px. Teto 1.01× exige amostrar fora da fonte (-6.376 px), coerente com aviso. Troca recorte/estabilidade observada nesta amostra: True. Isso é uma prova sintética localizada, não corpus de câmera real.

Critérios técnicos reconciliados: P240, P241, P358, P242. Parciais: F06.05. Rolling shutter continua aberto. O vídeo é normalizado a 30 fps antes de retiming; sampler de 8 bits após interpretação de cor, buscas externas desabilitadas nesses clipes. Sem aprovação ampla de HDR/alpha, oclusão, tracking por malha, dez minutos/4K, apresentação física, drivers ou voz neural. QML offscreen não aprova botões físicos no Windows. A variação de pixels comprimidos após undo não teve causa de encoder diagnosticada; modelo/grafo/comando exatos e movimento/decode foram conferidos.

Nenhum uso de tela, entrada nativa, microfone ou áudio audível. Configurações e originais preservados. Sem serviço/chave TypeSafe/Jev no produto. O editor completo permanece objetivo ativo.
