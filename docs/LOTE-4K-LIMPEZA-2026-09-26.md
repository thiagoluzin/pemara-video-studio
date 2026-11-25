# FF8 ampliado, limpeza e validação 4K — 26/09/2026

**Lote entregue às 19:57 de 26/09/2026. O editor completo ainda tem pendências.** Retomada autorizada às 18:30 de Brasília. Disparo único desativado (PAUSED). Evidências em `artifacts/validation/20260926_4k/`.

## Executável entregue

`PemaraVideoStudio.exe` da raiz: SHA-256 **`D03EA568C4D9413FF9F8E4D4E5B9FD072B4491CB72ED02D2930842CB73C42A50`**. Backup imediato em `artifacts/backups/PemaraVideoStudio_20260926_pre_validacao_4k.exe`, SHA-256 **`1F1B90B42ACC7B3147C1D8F5FD076627EB7BB73458BAB3C14E5EAC8A82FD0B93`**. Backup mais antigo `pre_cache_completo` também preservado.

Promoção feita somente após validações, fechamento da janela e conferência dos hashes. As 49 fontes do manifesto final permaneceram iguais ao estado usado no build. `delivery.json` registra os caminhos e hashes. Sem reset, limpeza de Git, commit ou descarte das alterações anteriores.

## Original e ampliação

Original preservado: `FF8 Intro.mp4`, 1.137.734.911 bytes, H.264 2560×1440/60 fps, 150,250 s, 9.015 quadros, AAC estéreo 48 kHz. SHA-256 `b651c5a50bfb34e3f8de46e4806ad750c57c876d2c753cf778b8a47e45763d44`.

Cópia: `artifacts/media/FF8 Intro - 4K60 ampliado de 1440p.mp4`, 1.665.023.529 bytes, 3840×2160/60 fps, mesmos quadros e duração. Lanczos, H.264 NVENC p7/CQ18, áudio copiado. SHA-256 `a893e8a3b1df2d11f36dd4a17596476146853704438454f88139ac9de3ab3e29`. FFprobe e decode integral passaram para ambos. PCM decodificado idêntico por SHA-256; mesmos timestamps de áudio. Ampliação concluída em 152,697 s.

É mídia **ampliada de 1440p**, apropriada para testar carga/processamento UHD. Não é captura 4K nativa, não recupera detalhe perdido e não valida HDR/10 bits.

## Limpeza

Inventário de todos os arquivos, incluindo ignorados pelo Git, sem atravessar reparse points. Caminhos absolutos conferidos antes de cada remoção/movimentação. Nenhum link/junction foi encontrado no inventário.

Removidos **971 arquivos, 14.082.975.268 bytes lógicos**: caches históricos de prévia e intermediários regeneráveis do PyInstaller; oito executáveis duplicados com SHA-256 idêntico a uma cópia preservada; e o MP4 parcial de 802.947.120 bytes da tentativa de validação interrompida, após a exportação corrigida passar. Scripts, metadados, hash e logs da tentativa foram conservados. O saldo livre observado aumentou 11.231.694.848 bytes na primeira fase e 1.639.583.744 bytes na deduplicação; houve gravação simultânea do upscale/testes, portanto esses saldos não equivalem exatamente aos bytes removidos.

Backups centralizados em `artifacts/backups/`; diretórios antigos arquivados em `artifacts/archive/20260926/`. Scripts, logs, projetos de QA, mídias, JSON de jobs/cache e vídeos de referência preservados. `build/corpus_h3_20260924/media/` continua disponível. Git, alterações prévias, `.venv`, dependências, dados/projetos do usuário, originais e executável principal preservados. As 38 fontes da entrega anterior foram conferidas antes das novas correções.

`BUILD_RAIZ.bat` foi incluído por engano no filtro inicial de movimentação e imediatamente restaurado com hash idêntico; filtro corrigido para reconhecer somente diretórios de build. Não restou exclusão de fonte rastreada. Manifestos guardam esse evento.

Consulte [Organização dos arquivos](ORGANIZACAO-ARQUIVOS.md). Caminhos históricos de candidatas podem agora apontar para uma cópia deduplicada; `identicalRetained` identifica o executável conservado.

## Medição isolada anterior às correções de áudio

Projeto de 150,25 s, 3840×2160/60, FF8 inteiro, cortes em 72 e 76 s, brilho 0,15 no trecho intermediário. Perfil separado de `dados/`. Medições abaixo correspondem à versão de cache 4 já entregue; não são benchmark da versão final com compensação de áudio. Não havia outro teste/build/render desta tarefa durante a medição; leituras de logs e preparação de scripts ocorreram em paralelo.

| Operação | Tempo | Pico de RAM dos processos medidos |
|---|---:|---:|
| Primeira prévia Total | 177,117 s | 2.923 MiB |
| Edição de brilho | 73,885 s | 2.783 MiB |
| Undo | 1,201 s | 83 MiB |
| Redo | 3,602 s | 83 MiB |
| Primeira prévia 1/2 | 112,379 s | 1.597 MiB |
| Primeira prévia 1/4 | 91,595 s | 1.324 MiB |
| Primeira prévia 1/8 | 86,690 s | 929 MiB |
| Exportação UHD/60 NVENC | 140,547 s | 2.137 MiB |

Brilho reaproveitou 35/38 trechos e áudio. Undo/redo recuperaram composições idênticas por hash. RAM amostrada a cada 250 ms; não inclui sistema inteiro/GPU. Hardware em `hardware.json`: 8 núcleos/16 threads, 32 GB de RAM, D: SATA, RTX 5060 Ti. Prévia renderizada por CPU; NVENC utilizado na exportação e no upscale.

Decoder Qt isolado, `PlayerController`/QVideoSink offscreen, áudio silenciado: 480–481 quadros em oito segundos por resolução, nenhuma lacuna de PTS na janela 68–76 s. Cinco seeks pausados: Total 130–1.459 ms, 1/2 46–455 ms, 1/4 17–153 ms, 1/8 17–80 ms. Teste complementar à interface nativa, não prova apresentação na tela nem ausência de frame perdido em qualquer projeto.

## Problemas encontrados e corrigidos

1. ExportDialog reiniciava em 1080p/30 independentemente da sequência. Agora usa resolução do projeto e seu FPS, inclui FPS fracionário na lista e mantém a escolha manual ao reabrir no mesmo projeto. Mudança de projeto/geometria reinicia os padrões.
2. Áudio da prévia era AAC 128 kbps; exportação padrão usa 192 kbps. A amostra em 73,5 s teve RMS de diferença 0,02361, acima do limite 0,02. Prévia desktop agora usa até 192 kbps e a montagem do cache recebe o bitrate do comando. Prévia legada sem divisor conserva o perfil leve.
3. Limiter do master acrescentava 239 amostras (4,98 ms a 48 kHz), observadas em cinco janelas contra o original. `latency=1` compensa o lookahead no master e no efeito Limiter, inclusive em sequência. Cinco testes reais com impulsos no primeiro/último sample e no meio passaram sem deslocamento.
4. O teste real de bitrate encontrou sombreamento do parâmetro `spec` por três laços da montagem de áudio. Isso descartava opções de codificação (inclusive a nova qualidade da prévia). Variáveis dos clipes/rotas agora têm nomes próprios. Regressão cobre áudio vinculado, clipe sem áudio e música adicional, verificando bitrate, CRF, preset e teto no comando real. O primeiro fixture de música foi corrigido para importar uma fonte de áudio, pois o produto corretamente rejeita um asset de vídeo na faixa de música.
5. A candidata passou o checkpoint, mas o clique nativo em Exportar não enfileirou o render. O QML passava cinco argumentos ao `startExport`, registrado no Qt somente com sete; defaults Python não criam uma assinatura Qt curta. Reproduzido em teste de clique QML (`Error: Insufficient arguments`), corrigido com overload de cinco argumentos, mantendo o de sete para compressão explícita. O teste observa a chegada do RenderCreate com resolução/FPS e compressão padrão; exportação nativa real é um gate separado. A candidata anterior não foi promovida.
6. Na conclusão nativa, o caminho longo do MP4 empurrava os botões para fora do diálogo. O diálogo agora se ajusta à altura da janela e oferece rolagem interna, com recorte do conteúdo. Regressão usa janela 1000×720 e destino com doze subpastas; alcança o botão inferior sem ultrapassar a janela. Testes afetados/lentos passaram em 79,7 s após esse ajuste.

Cache de trechos e identidade desktop avançam para versão 5: áudios/MP4 antigos não podem mascarar a correção. Primeira abertura precisa regenerar a prévia; projetos e fontes permanecem intactos.

A primeira comparação de mídia reprovou o áudio e foi preservada em `media_validation_before.json`. `audio_fixed/` conserva a tentativa intermediária: compensação de latência passou, mas o sombreamento ainda mantinha AAC a 128 kbps. A validação final fica em `audio_fixed_final/`, usando o mesmo projeto real e a implementação corrigida. Testes paralelos tornam seus tempos inadequados como benchmark isolado. Dez comparações da prévia compensada contra o original (cinco janelas/estéreo) encontraram deslocamento zero, antes de ajustar o bitrate.

## Evidências de validação

- FFprobe e decode integral de seis arquivos finais: Total/edição, 1/2, 1/4, 1/8 e exportação UHD/60. Cada arquivo tem 9.015 quadros. Sete janelas com seis quadros por resolução comparadas à exportação; dez janelas/canais de áudio passaram (correlação mínima 0,9920; RMS máximo 0,01427). Ver `audio_fixed_final/media_validation.json`.
- Vinte comparações finais da prévia/exportação com o original (cinco janelas, estéreo, ambos os arquivos): zero amostras de deslocamento. Ver `source_alignment_final.json` nessa mesma pasta.
- Testes afetados/lentos de áudio e render: passaram (gate final desse código em 336,2 s). Suíte completa anterior ao overload Qt: passou em 925,1 s. Suíte completa com o overload: passou em **929,7 s**, uma omissão e avisos de depreciação de dependências. O ajuste posterior de rolagem do diálogo foi validado adicionalmente pelos testes afetados/lentos (79,7 s) e pela janela nativa; não foi feita uma terceira suíte completa só para esse ajuste visual. Ruff e compilação Python passaram.
- Janela nativa da candidata: abriu projeto existente, mostrou ativo 3840×2160/60, reproduziu Total e reduções 1/2 e 1/4; em 1/8 apresentou quadro correto após seek pausado. Manteve último quadro ao chegar em 150,25 s. Corte nativo a 10,3 s, Ctrl+Z, refazer pelo painel e novo undo restauraram os três clipes, com composição completa reaproveitada. Diálogo abriu em resolução/FPS do projeto. Falha do botão acima impediu a promoção e motivou reconstrução.
- Depois do overload Qt, a candidata iniciou render por clique, mostrou progresso e concluiu às 19:42:43. MP4 nativo passou FFprobe (3840×2160/60, 9.015 quadros, 150,25 s), decode integral, 42 quadros contra a referência e dez comparações de áudio contra o original com deslocamento zero. Evidência: `native_export_validation.json`. A inspeção dessa tela revelou o ajuste de layout descrito acima, feito antes da promoção.
- Última compilação: checkpoint empacotado passou importação, timeline, split, volume, reabertura, exportação e reprodução. FFprobe/decode do checkpoint, 32 QML obrigatórios, QML do diálogo idêntico à fonte, bytecode do roteamento de áudio e assinatura Qt curta foram conferidos dentro do EXE. Evidências `candidate_checks_release.json` e `bundle_release.log`.
- Janela da última compilação: reabriu o FF8, mostrou o primeiro quadro e reaproveitou a composição inteira. Exportação por clique concluiu às **19:54:50**; caminho e botões permaneceram dentro do diálogo. `native_export_release_validation.json`: FFprobe/decode integral, 42 quadros comparados à referência e dez comparações de áudio com o original passaram. `native_ui_release.json`: três clipes preservados após undo e nenhum erro novo no log da sessão final. A tentativa de redimensionar pela borda não alterou o tamanho da janela; a janela pequena foi validada pelo teste QML descrito acima.
- Hashes finais do original e da cópia ampliada conferidos novamente, sem alteração. Inventários anterior/final, manifestos de limpeza e status do Git ficam junto às evidências.

## Pendências

Ainda faltam aceleração da primeira composição e de edições inéditas, invalidação incremental mais ampla, configuração de orçamento/limpeza de cache, projetos de horas/centenas de fontes, captura 4K nativa/HDR e demais recursos do plano. O FF8 tem somente 150,25 s e uma fonte: não comprova desempenho em projetos longos. Este lote não conclui o clone.
