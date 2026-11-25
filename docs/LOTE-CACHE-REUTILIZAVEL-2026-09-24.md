# Composição reutilizável e histórico — 24/09/2026, tarde

Estado: lote validado nos cenários abaixo e entregue às **14:00 de Brasília**, dentro da janela autorizada até 14:20. O produto inteiro permanece incompleto.

## Escopo

1. Corrigir invalidação desnecessária do cache no primeiro desfazer de projetos antigos.
2. Evitar repetir o prefixo da timeline quando apenas texto/legenda muda em resolução total.
3. Validar com os takes H3 Full HD disponíveis, incluindo a montagem de 9 min 22 s.

## Implementação

- O cálculo de dependências das faixas trata `blendMode` normal/ausente e efeitos vazios/ausentes como equivalentes. Não altera o projeto nem ignora campos desconhecidos, efeitos ou modos de mescla reais.
- Em resolução total, o cache guarda a composição sem texto, com vídeo, efeitos, transições, grade, timecode e PCM já aplicados. Texto e legenda usam a mesma função de composição da exportação, com o relógio global restabelecido para as animações.
- A primeira preparação renderiza a base em uma passagem e acrescenta texto nos trechos necessários. Uma base ausente, antiga ou corrompida é reconstruída pelo grafo antes da aplicação de texto. A publicação é atômica e usa as verificações de cancelamento existentes.
- A fonte de uma atualização é sempre a composição sem texto. Nunca é uma prévia com legenda anterior; não há acúmulo de texto nem recompressão acumulativa a cada edição.
- O áudio contínuo permanece reutilizável. Intermediários usam os mesmos parâmetros H.264 e PCM do cache anterior, necessários para a montagem por cópia sem incompatibilidade de PPS.
- Metadados `textFromCache` e `baseRendered` permitem separar reutilização real de reconstrução da base. A identidade do cache antigo continua válida quando os pixels representados não mudaram.
- A inspeção nativa detectou contador e slider antigos após trocar de projeto. O player agora notifica posição/duração ao trocar ou encurtar a sequência, parar e reiniciar do final. O monitor e os controles deixam de depender de um evento incidental do decoder para atualizar esses valores.

## Limites

- A composição de texto sobre uma base H.264 de prévia introduz uma geração adicional de compressão. O arquivo exportado continua sendo gerado diretamente do grafo original. Fidelidade e decodificação devem passar pelas comparações abaixo antes da entrega.
- A otimização se aplica à resolução **Total**. Em 1/2, 1/4 e 1/8, o texto continua composto antes de reduzir a imagem, para preservar fonte, borda, margens e proporções.
- A primeira preparação pode custar mais tempo e espaço, pois mantém bases sem texto e resultados com texto. O orçamento LRU continua 2 GiB por projeto; bases removidas precisam ser reconstruídas.
- Mudanças de vídeo, áudio, grade, efeitos e estrutura continuam invalidando conservadoramente a base. Composição incremental desses elementos e cache configurável continuam pendentes.
- Ainda é preciso montar um MP4 contínuo; mesmo com a legenda pronta rapidamente, o custo de montagem e leitura dos hashes cresce com o projeto. Não é reprodução interativa da composição em tempo real.
- Full HD não homologa 4K/HDR nem projetos de horas com centenas de fontes diferentes.

## Evidências

Arquivos desta etapa ficam em `build/cache_performance_20260924_pm/`. Hash do executável e gates finais estão registrados abaixo.

### Medição isolada com material H3

Mesma máquina do lote da manhã (inventário em `build/cache_trechos_20260924/machine.json`), workspace no HDD SATA Samsung HD502HJ, projeto 1920×1080 a 60 fps com 562,214715 s. A janela comparada vai de 552 a 560 s. Nenhum outro teste, build ou render desta tarefa estava em execução durante essa medição.

| Operação | Tempo |
|---|---:|
| Renderizar a janela pelo grafo completo, processando o prefixo | 51,589 s |
| Aplicar a mesma legenda à composição já armazenada | 2,319 s |
| Atualização completa da prévia de 9 min 22 s | 20,811 s |

A redução de aproximadamente 22 vezes é **do processamento da janela de 8 segundos**, não do projeto inteiro. A atualização completa ainda lê/verifica hashes e monta um MP4 de aproximadamente 391 MB. Reutilizou 139/141 trechos finais, duas bases de imagem e o áudio contínuo, sem reconstruir bases (`benchmark_long.json`). O projeto usa quatro clipes e duas fontes; não representa centenas de mídias diferentes.

FFprobe contou 480 quadros em cada janela e 33.733 no MP4 completo (vídeo 562,216667 s). Os três arquivos passaram decodificação completa com `-xerror`, código 0 e stderr vazio. Comparação das janelas: SSIM global **0,986709**; PCM estéreo com **384.000 amostras por canal, erro RMS 0 e correlação 1**. Registros: `real_validation.json`, `real_ssim.log` e `verify_long.log`.

### Testes

- Normalização do primeiro undo: dois testes direcionados passaram (`undo_test.log`), com restauração do texto e reutilização dos três trechos e do áudio.
- O teste de imagem detectou corrupção ao concatenar uma primeira tentativa de recompressão com CRF diferente. A implementação usa os mesmos parâmetros dos intermediários originais. Os testes agora reprovam stderr do FFmpeg, pois o programa pode retornar 0 mesmo recuperando quadros corrompidos.
- A etapa intermediária passou 12 casos, incluindo animação fade, grade aplicada uma única vez, transição, relógio de saída e segunda edição. Três expectativas da fixture foram corrigidas para manter a faixa C1 existente antes/depois da edição: criar uma nova faixa muda as dependências globais. Não confundir essas execuções intermediárias com os gates finais.
- Gate dos afetados com lentos: **214 casos, 13 módulos, código 0, 355,2 s** (`afetados_lentos.log`), incluindo os 17 casos do cache, render de áudio, efeitos, legendas, exportação, player Qt e fumaça QML/slots.
- Gate completo do lote: **código 0, 987,3 s** (`suite_completa.log`). Essa execução começou antes da correção final das notificações do transporte; a alteração posterior passou o gate específico abaixo. Há um caso ignorado e avisos de depreciação do TestClient/AnyIO, sem falhas.
- Verificador de pacote: corrigida a inspeção de constantes agrupadas em tuplas/frozensets pelo compilador Python. Treze testes passaram, mais os afetados/fumaça em **8,5 s**, código 0 (`verifier_tests.log`, `verifier_affected.log`). A conferência real do bundle passou e encontrou `_cached_text_command`, `_append_project_text`, `_track_dependencies`, `textFromCache` e `baseRendered` (`bundle_final.log`).
- Build candidata passou em **269,0 s** (`build.log`). Checkpoint do EXE passou com importação, split, volume, salvar/reabrir, exportação e reprodução (`checkpoint.log`); arquivo final conferido por FFprobe (`checkpoint_ffprobe.json`).
- Correção posterior do transporte: **30 testes do player** passaram (`player_notifications_final.log`); afetados com lentos/fumaça, seis módulos, passaram em **34,1 s**, código 0 (`player_affected_final.log`).
- Build final passou em **225,7 s** (`build_final.log`). Bundle final validado (`bundle_delivery.log`); inspeção do código compilado confirmou as notificações em `setProjectId`, `setSequence`, `stopSequence` e `playSequence` (`bundle_transport.json`). Checkpoint final: `ok=true`, todas as etapas de importação, edição, reabertura, exportação e reprodução passaram. MP4 final H.264/AAC, 854×480/30 fps, 2 s; FFprobe e decodificação com `-xerror` passaram com stderr vazio (`checkpoint_final_ffprobe.json`, `checkpoint_final_decode.log`).

### Interface nativa com os takes H3

Na primeira candidata desta tarde, projeto horizontal de 41,37 s: edição de legenda, undo e redo conferidos no inspector e no quadro renderizado. Undo/redo reutilizaram 11/11 trechos. Uma segunda edição para “H3 - segunda edição com cache” reutilizou 10/11 trechos finais e a base do trecho restante (`textFromCache=1`, `baseRendered=0`, áudio reutilizado; revisão 18). Reprodução de 2 até 15,7 s atravessou as emendas com imagem e playhead avançando.

Projeto vertical de 15,08 s, 1080×1920/60 fps, sem áudio: abriu com 4/4 trechos reutilizados; adicionar um cartão produziu a composição correta no monitor e reutilizou 3/4 trechos. Dados persistidos das ações em `native_jobs.json`; FFprobe/decodificação completa em `native_validation.json`. O defeito do contador encontrado ao trocar entre esses dois projetos motivou a correção posterior do transporte.

Na candidata **final**, o horizontal foi reaberto e posicionado em 14,8 s. Ao selecionar o vertical, imagem, timeline, contador e slider voltaram juntos para zero. Buscar 5,8 s e pressionar Parar também zerou todos os controles; o cartão permaneceu corretamente composto. Nenhuma exceção ou aviso QML foi encontrado nos logs dessa inspeção. Uma tentativa de abrir a janela com `Start-Process -WindowStyle Hidden` ficou sem janela visível; seus processos de validação foram encerrados e a abertura normal passou. Isso não foi tratado como aprovação da interface oculta.

A montagem de 9 min 22 s abriu na candidata final com **141/141 trechos reutilizados** e áudio reutilizado (`native_long_job.json`). O quadro buscado em 555,7 s mostrou a legenda “H3 cache validado na montagem longa” na posição correta. A reprodução chegou ao final e, ao reiniciar, contador/slider/timeline voltaram ao começo; houve imagem e avanço até pausar em 6,7 s. O monitor ainda fica vazio ao atingir EndOfMedia, limitação anterior mantida. A janela foi fechada antes da entrega.

### Entrega

- Principal: `D:\Pemara_editor\PemaraVideoStudio.exe`.
- SHA-256: `23E7FB626DCF8209FFC3C300BEAEAC465B5CE43C2E68AA583BC150EDCB9A9EAA`.
- Origem validada: `dist_release_candidate_20260924_reusable_final/PemaraVideoStudio.exe`.
- Backup distinto da versão da manhã: `PemaraVideoStudio_20260924_pre_cache_reutilizavel.exe`, SHA-256 `E7F5636741703C8F78D83F3610C7DE3494BAF38285D5CBADF72D8E3F893D5D2A`.
- Hashes conferidos antes/depois da cópia. Manifestos: `delivery.json` e `source_hashes.json`.
- Ruff, compileall e `git diff --check` passaram. Nenhum commit criado; alterações preexistentes preservadas. Nenhum original do compartilhamento foi editado.
- Encerramento às **14:03**: nenhuma janela/processo da candidata restante; hashes e fontes reconferidos (`final_state.json`). Busca final por exceções/avisos QML sem ocorrências nos logs consultados (`final_errors_scan.json`).

O próximo lote deve ampliar a invalidação local para alterações de vídeo/áudio/efeitos e o controle de orçamento/limpeza do cache. O custo de leitura/remontagem do MP4 ainda precisa cair. Homologação 4K/HDR aguarda material real; projetos de horas e centenas de fontes, fidelidade de outros recursos e os demais itens do plano continuam abertos.
