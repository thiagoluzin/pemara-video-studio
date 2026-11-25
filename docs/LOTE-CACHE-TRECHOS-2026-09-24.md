# Cache de prévia por trechos — 24/09/2026

Estado: lote validado nos cenários abaixo e promovido ao EXE da raiz em 24/09/2026, às 07:20 de Brasília. O produto inteiro continua em desenvolvimento.

Janela autorizada pelo usuário: até 07:30 de Brasília. Material disponível: os takes H3 em Full HD; o usuário ainda vai providenciar originais 4K.

## Alterações

- Prévia dividida em trechos de 4 segundos, com identidade independente da revisão administrativa do projeto. Texto e legenda invalidam os trechos que atravessam sua posição anterior ou nova. Mudanças em mídia, cortes, efeitos, faixas, mixagem ou grade continuam invalidando conservadoramente a composição inteira.
- Trechos consecutivos alterados são renderizados numa única passagem. O cache frio também usa uma passagem, evitando renderizar repetidamente o prefixo de cada trecho.
- A composição continua usando o grafo da exportação. O recorte para o cache acontece no relógio de saída, depois de efeitos, texto, mixagem e transições.
- Intermediários NUT com H.264 sem B frames e áudio PCM de 48 kHz, alinhado às fronteiras de 4 segundos. O player recebe um MP4 contínuo; não troca de decoder nas emendas.
- O áudio AAC é codificado uma única vez para o conjunto. Uma cópia contínua do áudio pode ser reutilizada nas alterações de texto/legenda; não são concatenados pequenos arquivos AAC com atraso individual de encoder.
- Trechos sem som após o fim da trilha sonora recebem silêncio. Projetos inteiramente sem áudio continuam sem faixa de áudio.
- Integridade dos intermediários verificada por SHA-256 e tamanho; publicação atômica, cancelamento e rejeição de jobs substituídos preservados. O botão **Atualizar prévia** força a reconstrução, inclusive se o timestamp de uma fonte tiver sido preservado externamente.
- Poda LRU dos intermediários de vídeo/áudio com orçamento de 2 GiB por projeto, depois da montagem do MP4. A barra de estado inclui os arquivos dentro do diretório de trechos. O monitor informa quantos trechos foram reutilizados.
- Ativação automática no desktop para projetos com vídeo base, duração de pelo menos 8 s e FPS inteiros suportados (24, 25, 30, 50, 60, 120). Outros casos mantêm o render completo anterior; a API continua com cache por trechos desligado por padrão.
- Na inspeção nativa, o seek pausado movia o quadro e a timeline sem atualizar o contador/slider do monitor. `seekSequence` agora emite também a notificação de posição usada pelo QML.
- O inspector ganhou edição de texto e legenda, com rolagem para textos longos, limite de 2.000 caracteres, aplicação explícita, proteção de clipe travado e histórico de desfazer/refazer. A atualização normal da timeline preserva um rascunho que ainda não foi aplicado.
- Outra falha confirmada na janela: a área de trilhas não rolava até as faixas inferiores. O `ScrollView` agora recebe dimensões explícitas do conteúdo; o teste QML verifica a área excedente e o deslocamento até o fim.
- Ao chegar ao fim da prévia, o Qt já estava parado; chamar `pause()` novamente reabria o primeiro quadro, deixando a timeline no fim. O player agora evita essa chamada em `EndOfMedia` para a prévia gerenciada. A reprodução do defeito falhou antes da correção e passou depois, com quadros reais de `QVideoSink`.

## Validação

Nove testes reais em `tests/test_preview_cache.py` cobrem:

1. cache frio, cache reutilizado, legenda local e atualização forçada;
2. comparação de todos os quadros com prévia contínua, áudio estéreo e ambos os lados das emendas;
3. corrupção de trecho com o mesmo tamanho e reconstrução;
4. deslocamento de legenda, qualidade, grade e alteração de timestamp da mídia;
5. cancelamento, QVideoSink, seek, play e atualização da revisão no player Qt;
6. LRU e arquivos órfãos;
7. transição com mapa de tempo e atualização local no relógio de saída;
8. trilha sonora curta seguida de silêncio;
9. fronteiras exatas e trecho final de um quadro em 24/25/60 fps (três casos parametrizados).

O último conjunto isolado passou os nove casos coletados. Os números acima agrupam comportamentos; não são contagens adicionais de testes. Histórico e comandos reproduzíveis ficam em `build/cache_trechos_20260924/`.

- Gate completo do cache: **919,9 s, código 0** (`suite_completa.log`). Executado em paralelo com parte dos experimentos e empacotamento.
- Ajustes finais de contador e edição de texto: 41 testes direcionados passaram, seguidos dos afetados com lentos em **199,9 s, código 0** (`afetados_finais.log`). A rolagem do editor de texto passou mais 13 casos direcionados de QML/slots (`test_text_scroll.log`). A suíte inteira não foi repetida a cada ajuste.
- Rolagem da timeline: afetados com lentos passaram em **108,8 s, código 0** (`afetados_ui_corrigidos.log`). A rolagem até as faixas A2/A3 também foi conferida na janela nativa da montagem de nove minutos.
- Fim da reprodução: 34 casos de cache/player/prévia passaram (`test_end_fixed.log`), incluindo a regressão que antes mostrava o quadro inicial no fim (`test_end_reproduction.log`).
- A última correção do player passou também seis módulos afetados com lentos em **35,4 s, código 0** (`afetados_end_final.log`), Ruff e `git diff --check` (somente avisos de conversão futura de LF para CRLF).
- Ruff geral e compilação dos módulos modificados passaram. Avisos da suíte: depreciações de Starlette/httpx/anyio; não são falhas dos casos executados.
- Montagem longa: FFprobe contou **33.733 quadros**, duração de vídeo **562,216667 s**; a decodificação completa de vídeo/áudio terminou com código 0 e stderr vazio (`long_ffprobe.json`, `long_decode.log`).

## Medições e limites

Máquina utilizada: CPU identificada pelo Windows como `Genuine Intel(R) 0000 @ 3.40GHz`, 8 núcleos/16 threads, 31,6 GiB de RAM, RTX 5060 Ti (driver `32.0.16.1088`). Inventário medido em `machine.json` e disco do workspace em `workspace_disk.json`. O cache usa encoder de CPU nesta implementação.

O take real de 41,37 s e a montagem de 562,21 s (9 min 22 s, quatro clipes) usam 1920×1080 a 60 fps. A montagem longa repete três vezes o take de 173,6 s e acrescenta o de 41,37 s; isso não equivale a um projeto com centenas de fontes diferentes.

Na primeira medição do take curto, a reconstrução completa após uma legenda levou 14,425 s; a primeira implementação do cache levou 3,507 s, reutilizando 10/11 trechos. A versão final também reaproveita áudio contínuo, conforme a medição isolada abaixo. Execuções feitas em paralelo com testes/build servem como diagnóstico sob carga, não como benchmark comparativo isolado.

Medição final do take curto, sem outros testes, builds ou renders desta tarefa concorrentes (`isolated_benchmark.json`):

| Operação | Tempo |
|---|---:|
| Preparar cache frio | 15,348 s |
| Remontar prévia com todos os trechos e áudio em cache | 1,039 s |
| Atualizar a legenda pelo render completo anterior | 15,494 s |
| Atualizar a mesma legenda com cache | **2,606 s** |

Neste cenário, aproximadamente **5,9 vezes mais rápido**, com 10/11 trechos de vídeo e o áudio contínuo reutilizados. A redução é específica desta alteração e deste projeto.

O take real vertical sem áudio (`Gogeta_Fusao_Final_FullHD_60fps`) também passou: prévia em **5,8 s**, FFprobe 1080×1920, 60 fps, 15,083333 s, sem faixa de áudio; decodificação completa terminou com código 0 (`portrait_ffprobe.json`).

Na comparação da versão final com uma exportação real, SSIM global **0,981242** em 2.482 quadros. As amostras de áudio nas emendas com sinal audível apresentaram correlação de pelo menos 0,991; em 20 s, próximo de silêncio, o erro RMS foi 0,0000191. Isso permite avaliar esse cenário, não todos os efeitos e codecs. Arquivos e medições em `real_parity_final.json`; exportação preservada em `real_export/`.

Montagem de nove minutos, implementação final, com outras validações/build em parte da medição:

| Operação | Tempo | Trechos reutilizados | Pico de memória do FFmpeg |
|---|---:|---:|---:|
| Preparação do cache frio | 168,550 s | 0/141 | 905,2 MiB |
| Remontagem com cache | 10,578 s | 141/141 | 124,4 MiB |
| Alteração da legenda no início | 12,742 s | 140/141 | 841,7 MiB |
| Mover/alterar legenda para perto do fim | 71,324 s | 138/141 | 841,2 MiB |

As três últimas operações reutilizaram o áudio contínuo. O caso final precisa atualizar a posição anterior e duas partes atravessadas pela nova legenda. O custo restante do prefixo está explícito: 71 s ainda está longe de uma interação instantânea. Resultados em `long_benchmark_final.json`.

Limitações preservadas:

- Ainda é necessário montar um arquivo contínuo antes de mostrar a nova edição. Não é um compositor interativo em tempo real.
- Um trecho perto do fim ainda passa pelo prefixo do grafo para preservar filtros com estado e o relógio dos efeitos. A reutilização evita codificar os trechos anteriores, mas não elimina todo o custo de decodificação/composição desse prefixo.
- A invalidação local foi implementada para texto e legenda. Edição incremental de vídeo, áudio, efeitos, máscaras e sequências aninhadas exige análise de dependências mais fina.
- Na inspeção nativa, o primeiro desfazer do projeto preparado antes desta sessão normalizou as faixas, acrescentando `blendMode: normal` e `effects: []`. Essa mudança de representação invalidou conservadoramente 11/11 trechos. O resultado visual foi correto; refazer reutilizou 10/11. Canonicalizar valores padrão no cálculo de dependências permanece pendente (`native_undo_cache_note.json`). Não afirmar reutilização total em qualquer undo/redo.
- Os 2 GiB limitam os intermediários persistentes após cada render. Arquivos temporários durante a geração, as duas prévias MP4 completas e outros caches ocupam espaço adicional. Arquivos bloqueados pelo Windows podem adiar uma remoção. Não há ainda configuração desse orçamento na interface nem integração completa da limpeza de prévias ao comando de limpeza de mídia.
- Hash dos intermediários não substitui o fingerprint por tamanho/data das mídias de origem. Se os bytes de uma fonte mudarem preservando esses metadados, usar **Atualizar prévia**.
- A validação com Full HD não homologa 4K, HDR, todos os codecs, projetos de horas ou centenas de clipes. Os demais itens do plano de conclusão permanecem abertos.

## Entrega

- Executável entregue: `D:/Pemara_editor/PemaraVideoStudio.exe`.
- SHA-256: `E7F5636741703C8F78D83F3610C7DE3494BAF38285D5CBADF72D8E3F893D5D2A`.
- Cópia idêntica validada: `dist_release_candidate_20260924_segments_final/PemaraVideoStudio.exe`.
- Backup anterior: `PemaraVideoStudio_20260924_pre_cache_trechos.exe`, SHA-256 `E0FFFA04131839756CC6B9D914631509277B18CABA76A3E37A6D9B28002AEFBF`.
- Build final passou em **195,35 s** (`build_end_final.log`). Conferência do bundle passou com os módulos e símbolos novos, 1.760 módulos percorridos e os 32 QML obrigatórios (`bundle_end_final.log`). Os avisos de empacotamento sobre `tzdata`/plugin QML opcional foram preservados no log; os fluxos executados iniciaram normalmente.
- Checkpoint do EXE final: código 0, `ok: true`, importação, timeline, split, volume, salvar/reabrir, exportação e reprodução (`checkpoint_end_final.log`). FFprobe: H.264, 854×480, 30 fps, AAC 48 kHz, 2 s (`checkpoint_end_ffprobe.json`). É uma fixture complementar às exportações Full HD acima.
- Inspeção nativa: projeto Full HD abriu com 11/11 trechos reutilizados; seek pausado mostrou quadro, legenda e contador em 2 s; rolagem alcançou a faixa C1; texto digitado e aplicado no inspector apareceu no monitor com 10/11 trechos reutilizados. Desfazer e refazer restauraram os textos e imagens correspondentes, com a ressalva de normalização acima.
- Reprodução de 40,3 s ao fim de 41,4 s parou no final; pressionar K novamente não reabriu o quadro inicial. O `VideoOutput` limpa a imagem ao terminar (tela vazia no fim), comportamento registrado sem alegar retenção visual do último quadro.
- Logs finais da janela/checkpoint sem ocorrências de Traceback, ReferenceError, TypeError, binding loop ou erro correspondente à busca registrada. Janela de validação fechada pelo Alt+F4; nenhum original de mídia foi alterado.

Manifesto da entrega: `build/cache_trechos_20260924/delivery.json`. Nenhum commit foi criado; as alterações anteriores do working tree foram preservadas. A validação deste lote não conclui os demais itens do produto.

## Continuação da tarde

Este documento registra o lote da manhã. A versão entregue às 14:00, com composição sem texto reutilizável, correção do primeiro undo e do transporte, está em [LOTE-CACHE-REUTILIZAVEL-2026-09-24.md](LOTE-CACHE-REUTILIZAVEL-2026-09-24.md). Consulte esse relatório e a retomada para o hash do executável atual; as medições acima permanecem históricas.
