# Conversão fala-fala por CPU — entrega de02/11/2026

Executável instalado: `e6ab6ac5ec3fd42505be858227a3908badb3ad645f34f36e4670d3dcb10bcfc9`, 206819037bytes; 717fontes congeladas e cinco recursos externos por SHA. Distribuição: `D:\Pemara_editor\entrega\PemaraVideoStudio-2026-11-02-conversao-cpu`. Backup: `D:\Pemara_editor\artifacts\release_cpu-conversion-20261102-r2\root_before`. Recibo: docs/reports/ENTREGA-CONVERSAO-CPU-2026-11-02.json.

Conversão OpenVoice V2+HDemucs usa o mesmo worker/modelos locais em CPU, duas threads, requer6GiB RAM livres; síntese OmniVoice anterior continua requerendo10GiB. Slot compartilhado, prazo, cancelamento, proteção de memória/publicação e identificação CPU permanecem. GPU indisponível não é anunciada como pronta. Configuração de conversão mudou intencionalmente; as outras três, incluindo OmniVoice CPU, ficaram exatas. Modelos, referência e worker original preservados.

Seis casos focados e um fluxo QML real passaram, sem skips. Protótipo7,43s:327663amostras44,1kestéreo, decode limpo, fundo+voz com erro máximo5,96e-8; comparação ASR local offline WER.05. Fila real CPU gerou em5,813s de motor, publicou fonte independente e respeitou janela/corte/velocidade1,25/ganho.25; aplicar/desfazer/refazer/export480p174quadros5,8sH264/AAC/decode/cancelamento passaram. Faixas de composições agora são criadas no dono correto e respeitam travas ancestrais/concretas; prova desta correção é focada de modelo, não mídia neural mapped.

Build/bundle exatos e próprio EXE checkpoint480p60quadros2s, volume QML e readiness de síntese/conversão CPU passaram. Smoke/readiness instalado passaram. Não repetimos inferência neural dentro do pacote: os fontes do ensaio estão ligados ao bundle por igualdade de código.

Negativos conservados: aplicação mapped apontava namespace de faixa errado; QML R1 aguardava busy mas não a sondagem assíncrona. Pacote R1 foi recusado no volume: worker de waveform confirmou metadados durante gesto síncrono, guard retornou REVISION_CONFLICT. Diagnósticos capturaram thread/stack/revisões. R4 e pacote R2 aguardam conclusão real da preparação e atualizam a vista antes do gesto; nenhum guard de produto relaxado. R2 espera conclusão real da sondagem, sem forçar prontidão. Não houve teste amplo, corpus, instalação de runtime/modelo/driver, tela, entrada nativa, microfone ou som audível.

Qualidade, identidade, naturalidade, escuta, corpus, combinações temporais restantes e editor completo continuam abertos. Achatar mapped público permanece bloqueado. O objetivo completo continua ativo.

Provas privadas em artifacts/conversion_cpu_20261102; não apagar negativos ou referências.
