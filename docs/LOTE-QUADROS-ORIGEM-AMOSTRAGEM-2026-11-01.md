# Quadros de origem no relógio preservado — 01/11/2026

WIP em fontes, sem pacote/EXE/instalação. Índice artifacts/source_sampling_20261101/development-checkpoint.json. EXE a09637f6e0228010955830d4030fa735466fdcf8f6c458927977d292200902ab intacto; objetivo completo ativo.

## Correções

A consulta Fonte reconstruía um clipe a partir da janela atual e ignorava SamplingWindow. No reversoVFR estendido, a comparação com a referência independente encontrou58ordinais errados em62consultas com tempos Fraction exatos. O primeiro ensaio usou floats e marcou60, incluindo diferenças de fronteira numérica; ambos conservados, o exato é a evidência principal. Não atribuir os60inteiramente ao envelope.

IndexedFrameSampleMap agora usa WindowedFrameSampleMap para janelas preservadas, com até três spans, busca binária nos PTS paginados e o mesmo relógio global/offset/taxa/trim/rampa/reverse/handles. Não materializa uma lista de quadros no caminho usado pela UI. A API densa explicitamente baseada em uma lista de PTS também suporta a janela, mantendo sua natureza densa. Duração física explícita é necessária para a janela, sem adivinhar EOF por FPS médio; SourceFrameController captura o metadado junto do pedido e passa ao worker. Contexto/geração/cancelamento existentes preservados. Amostragem não marcada também usa precisão de taxa/rampa e limiar1e-12 alinhados ao renderer, em vez de arredondar para seis casas/ignorar variações menores que1e-6.

Outro defeito real apareceu no ensaio de corte+rate:35quadros corretos, mas a quota prevista era36. O relatório render-r1 conferia só a identidade dos35existentes, não aprovava a quota. Renderer agora usa fim finito/eof_action=pass/sustentação limitada do último observado para janelas com taxa/offset modificados, além da expansão reversa. Clips não retemporizados mantêm o caminho anterior. Isso muda a cauda de saídas antes afetadas; não reutilizar os antigos números60/35quadros como aceites dos bytes atuais. CacheWIP27/33 mantido contra instalado26/32.

## Verificações mínimas

19focados/compilação/Ruff passaram, sem falhas/erros/skips: mapas denso/paginado com corte+rate/reverse/freeze, duração física obrigatória, variações próximas de1×, regressões de domínio e quota de EOF. Índice aritmético de10milhões consultou menos de100posições com um span: prova de estrutura de consulta, não benchmark físico de memória/mídia gigante.

Índice real conferiu161ordinais (49entradaCFR+50saídaCFR+62ambasVFR) contra as tabelas independentes já retidas, todos iguais. Novos renders pelo núcleo: corte+rate36quadros e rampa16×escondida+rate2quadros. Cada quadro de ambas as saídas foi comparado ao ordinal calculado numa referência de todos os quadros de fonte escalados separadamente: RGBerro0, quota completa, FFprobe/decode limpos, trêsFFV1retidos. Total199consultas de quadros nos cinco casos; não são199frames únicos de um corpus.

QML real/offscreen/perfil privado/volume0/sem imagens ou captura de tela: três pedidos via timelineController.sourceFrames.requestFrame nos frames locais0/24/61 da janela reversaVFR. Job indexou a fonte, ordinal correspondeu à referência, player confirmou decodedFrameVerified e PTS esperado, binding do VideoOutput apontou para o sink correto; projeto/fonte intactos, warningsQML=[]. Não aprova a conversão RGB QtCPU nem a tela física. Outra jornada inicial anterior ao ajuste de quota foi preservada; final corresponde aos bytes atuais.

## Restante

Integrar ações/gestos mapped, seleção/clipboard e relógio do pai às vistas; completar os próprios gates mínimos de prévia/A/V/QML/EXE/pacote/migração após congelamento do conjunto. Achatar mapped público permanece desabilitado. Outras combinações de timebase/origem/codecs/interpolação/movimento/fontes aninhadas e caudas não observadas não estão aprovadas por esses casos. Não transferir provas antigas de retiming para a nova quota de fim. Sem integral/afetados amplos/corpus/stress/tela/entradas nativas/microfone/som. Voz, apresentação física e editor completo continuam abertos.
