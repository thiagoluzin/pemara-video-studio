# Timeline projetada e gestos — 01/11/2026

Estado: fonte WIP validada em escopo restrito; não empacotada nem instalada. Objetivo completo ativo. EXE instalado `ed674ae98f3e109fb5b0c7f9e7548b8d9a3fc57f3300998f406edb597760b5e9` preservado. Índice factual: `artifacts/timeline_views_20261101/development-checkpoint.json`; cópia imutável dos 682 fontes em `source_checkpoint`.

## Alteração

`displayTracks` apresenta os fragmentos com início/fim, identidade e token no relógio da composição. `tracks` continua canônico para os consumidores existentes. A camada visual respeita a ordem de contribuição, inclusive quando o reverso troca a ordem cronológica. Membros fora da janela não ganham retângulos falsos. O waveform canônico é omitido nesses fragmentos enquanto não houver projeção correta.

Corpo e alças QML dos fragmentos usam contexto próprio. Movimento conserva o ponto agarrado sob o ponteiro e resolve os mapas dos pais; trim usa a aresta no relógio principal. Os dois respeitam revisão, sequência, travas, pares A/V, um commit e histórico. Cancelar, contexto obsoleto e origem canônica negativa recusam sem escrita. A prévia do gesto não salva. A alça conserva o deslocamento do ponto agarrado, evitando o viés de meia largura também no caminho comum.

## Provas mínimas

13 focados e três regressões comuns passaram sem falhas, erros ou skips; compilação dos alterados e Ruff passaram. Focados incluem pai normal/reverso/rampa/hold para apresentação, movimento normal/reverso/rampa, nó de velocidade atravessado, cancelamento, revisão, trava, no-op e prefixo negativo.

`qml-r2/result.json`: eventos QtGui/Core enviados somente à janela offscreen, sem entrada no Windows. Par azul/880 Hz clicado no membro de áudio, pai reverso recortado .5–3.5 s, ganho .25 e brilho .1. Geometria apresentada 0–1.5 s/225 px, enquanto o dado canônico continua em 2 s. Arrasto +.2 s move ambos os membros canônicos 2→1.8; trim direito +.2 s resulta 1.6 e fonte .8–3, com pai intacto. Uma revisão/histórico por gesto.

Sete exports MP4 480p/90 quadros/3 s/30 fps/H.264/AAC e duas referências FFV1/PCM retidos por SHA. FFprobe e decode completo limpos. RGB máximo 1.416683 (<2); RMS PCM máximo .000224257 (<.002). Desfazer/refazer restauram modelo, RGB e PCM exatos. Zero erros do controller e avisos QML. Origens e fontes de produto verificadas por hash. Nenhum teste amplo, integral, stress, corpus, tela, microfone ou som audível.

## Negativos e limites

Focado R1 tinha expectativa .25 s não alinhada à grade 30 fps e fixture de prefixo que virava no-op pela restrição da UI; R2 corrige só as expectativas/fixture. QML R1 comparava referência reduzida a 420 antes do brilho contra composição em RGBA e deu 2.157205. Diagnóstico retido demonstra 1.416683 com referência RGBA; produto e limiares não mudaram. Os negativos e helper R1 foram preservados.

Não aprova toda hierarquia/faixas/transições/hold. Multisseleção e marquee, comandos gerais/atalhos com contexto de fragmento, snapping dos objetos comuns contra as vistas e hierarquia de donos ainda precisam integração. Waveform projetado e prévia geométrica de todos os fragmentos/par A/V não estão completos. Prefixo canônico negativo continua recusado; não houve migração do modelo. Achatamento mapped público permanece bloqueado. Cache 30/36 mantido. Não aprova Windows/DPI/gestos físicos, escuta, voz neural ou editor completo.
