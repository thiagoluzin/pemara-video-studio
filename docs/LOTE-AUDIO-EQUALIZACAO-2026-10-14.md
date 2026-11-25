# Equalização real nas ferramentas de áudio — 14/10/2026

## Falha reproduzida

A ferramenta registrada `audio.equalize` encaminhava para normalização e descartava os parâmetros. Prova real, sem GUI, pediu +6 dB em 440 Hz/Q4 sobre dois tons de 440/4.000 Hz: a resposta retornou arquivo `[normalize].wav` e alteração relativa de **−0,000182 dB**. Originais, variante e relato ficam em `artifacts/audio_identity_20261014/equalize_diagnostic_r1/`, negativo `equalize-r1-state.json`. Isso não é EQ. O pai de identidade permanece congelado e não será empacotado para promover essa rota incorreta.

## Filha privada de 464 arquivos

`artifacts/audio_equalize_20261014/source`, congelamento `frozen.json`: seis caminhos diferentes do pai — filtros, processador, roteador, registro de receita no asset, teste novo e mapa de afetados. Mantém as correções de 13/10 e as duas filhas anteriores de 14/10. Não transfere aprovações entre os três lotes.

`audio.equalize` recebe `bands`, lista de 1–8 bandas `{frequencyHz, gainDb, q?}`: 20–20.000 Hz, −24 a +24 dB, Q 0,1–12, padrão Q1. Parâmetros ausentes, booleanos, strings, não finitos ou desconhecidos são recusados antes de arquivos/escrita. Usa o filtro paramétrico com as mesmas unidades do EQ de clipe, sem normalização implícita. [Documentação primária FFmpeg](https://ffmpeg.org/ffmpeg-filters.html#equalizer).

EQ força ponto flutuante **antes** do filtro e gera WAV PCM float32, preservando headroom até o ganho/mix/limiter da timeline. Demais operações conservam PCM16. O primeiro ensaio escreveu float32 apenas no final, mas o filtro negociou inteiro e saturou em 1,0 antes do ganho; negativo preservado. R2 converte para `fltp` antes do filtro e mede pico acima de 2,0 sem esse corte prematuro. Isso não promete proteção contra todo clipping escolhido pelo usuário: os parâmetros e cadeia continuam explícitos.

Operações simples de processamento, papel de áudio e análise passam `audioStream` explicitamente, sem converter booleano/string para ordinal. Remix e outros percursos não são homologados por este lote. O asset registra `audioOps`, `sourceAudioStream` e identidade da fonte. Modo Sem IA e serviço TypeSafe não foram integrados/modificados; não há chave no produto.

## Provas e gates

Afetados próprios encerrados: **1.354 casos JUnit, 1.347 aprovados/sete skips, zero falhas/erros**, saída zero em 649,47 s. Cinco skips de fixture TTS offline e dois SAPI, com limites preservados. Mídia própria R1 passou em 15,91 s: **17 arquivos duráveis/sete MP4s**. Além dos seis MP4s/ondas de religação/undo/redo, EQ mediu +5,995209 e −5,995227 dB para pedidos ±6 dB. WAV float de +18 dB preservou pico **2,682927**; MP4 real com ganho 0,25 atingiu **0,706551** e resposta relativa **17,978551 dB**, FFprobe/decode limpos. A integral própria iniciou depois dos afetados e mídia, com perfis/timers/runtime privados e limite por árvore. Seu estado terminal é obrigatório antes de pacote.

O pai de identidade terminou integral própria: 3.382 aprovados/nove skips, 3.391 casos JUnit, 92 subtestes, zero falhas/erros, 2.151,67 s do supervisor. Não transferir esse resultado aos 464 arquivos. O pai foi mantido sem pacote por causa da reprovação real de EQ; conservar seus resultados no próprio escopo.

Focados R1: 69 casos, dois negativos — saturação real no ensaio intermediário e fixture usando nome inexistente `audio.role` em vez do nome registrado `audio.apply_role`. R2: **69 aprovados, zero falhas/erros/skips**, 50,30 s. Mede resposta relativa ±6 dB, headroom float, recusa antes de escrita, composição de múltiplas bandas/limiter e processamento/análise do segundo stream. Compilação/Ruff aprovados, **464 arquivos** congelados. Afetados lentos próprios em execução; consultar resultados terminais no [checkpoint](reports/CHECKPOINT-AUDIO-EQUALIZACAO-2026-10-14.json).

A prova de mídia própria prepara as seis exportações de religação/undo/redo do pai nos bytes novos, mais WAVs de ±6 dB e um MP4 com EQ de +18 dB, WAV acima de 0 dBFS e volume 0,25 na timeline. Somente resultados efetivos podem aprovar esses arquivos. Integral própria exige afetados e mídia retida aprovados; reserve 60 minutos mais 15 antes de começar, com encerramento antes das 05:00.

Preservar [a filha de identidade](LOTE-AUDIO-IDENTIDADE-2026-10-14.md), [o pai de análise e a exceção Qt desconhecida](LOTE-AUDIO-ANALISE-2026-10-14.md), fontes, provas, negativos, mídias, backups e EXEs. Raiz instalada de 11/10 permanece intacta. Não atribuir a exceção Qt às correções de áudio/EQ nem declarar corrigida por falta de reprodução.

Sem entrada nativa desde Escape/pedido de computador livre. Pergunta de homologação física feita uma vez em 13/10 permanece pendente; não repetir nem presumir resposta. Não promover EXE nem considerar o editor inteiro pronto. Gravação, corpus/qualidade neural, fala→fala e demais critérios F01–F15/52 IDs/V01–V08 continuam abertos. O aceite “ficou bom” permanece restrito à amostra exata já registrada; não há gravação pessoal pendente.
