# Entrega técnica — pilha e presets de áudio, limitador e cache

EXE instalado `fa37b8f09c43a091c76daabd5cc91d1c6e3efb214841137625a1967088fd9fe2`, 206158040 bytes. Base `D:\Pemara_editor\entrega\PemaraVideoStudio-2026-10-31-audio`. Backup `D:\Pemara_editor\artifacts\release_audio-stack-20261031-r3\root_before`. Recibo `docs/reports/ENTREGA-PILHA-AUDIO-2026-10-31.json`.

## Alterações

O inspetor apresenta a pilha audioEffects: adicionar, editar parâmetros do catálogo, ordenar, ligar/desligar preservando valores, remover e salvar cadeia como preset. O núcleo fornece faixa, padrão, unidade e passo; polos discretos mostram/guardam o inteiro já usado pelo DSP. Legado sem IDs recebe identidade estável em cópia sem escrever ao ler. Clipe sem áudio recusa efeito/preset e não modifica projeto; a interface oculta os controles sem finalidade, inclusive operações destrutivas em imagem.

Preset kind=audio aceita a cadeia com parâmetros/ordem/estado e os presets antigos de volume continuam iguais, preservando a cadeia existente. Aplicar/acrescentar instancia IDs independentes; acrescentar recusa exceder oito efeitos. Salvar/importar/exportar persiste áudio sem descartar silenciosamente o campo. Importação desconhecida avisa o que ficou de fora; um arquivo sem efeitos aproveitáveis recusa sem sobrescrever o preset existente. A interface mostra descrições, inclusive as limitações dos algoritmos do catálogo.

Os seletores de vídeo de clipe/mestre/trilha/composição compartilham o catálogo atual, com legado preservado. Mestre e trilha mostraram70 opções (incluindo o prompt) e tiveram adição de Gaussian pelo dropdown, parâmetro2 e undo reais. Os64 nomes do catálogo atual foram conferidos; saturação usa a entrada legada equivalente. Não confundir opções com número de efeitos nem aprovação do catálogo DSP inteiro.

A medição revelou auto-level indevido: o efeito com teto0,2 chegava a pico1,0. Variante Limitar e preparação de áudio para legendas atrasavam239 amostras/48kHz e79 amostras/16kHz, perdiam o último impulso e amplificavam o sinal. Desativar auto-level e compensar lookahead corrige efeito, variante e preparo. Os testes PCM conferiram teto e todas as posições, inclusive primeira/última amostra. Projetos com limitador podem sair mais baixos que o resultado antigo incorretamente amplificado; mídias/originais e arquivos já entregues não foram reconvertidos.

## Verificação mínima

16 focados passaram, sem skips/falhas/erros: presets/IDs/compatibilidade, passos discretos, amostras/ganho do efeito, variante, preparação de legendas, stack de limitadores e regressões específicas de presets de vídeo. Compilação/Ruff e bundle CodeType/QML/JS dos 555 arquivos passaram.

O próprio EXE acionou navegador e dropdown de áudio, parâmetros/gestos/undo, ligar/desligar/remover, presets com export/import em caminho á/#/%, IDs ao acrescentar, recusa de clipe sem áudio, erro de arquivo não aproveitável e ressalvas parciais. Outro processo reabriu clipes e preset exatamente. A jornada curta de vídeo existente passou no novo inspetor/dispatch: busca, parâmetros em três escopos, presets, erros e três referências visuais. História continua por sessão; a reabertura prova modelo/preset, não persistência do undo.

Áudio: compressor→limitador; limitador→compressor; limitador desligado. São três prévias e três exports480p,90quadros/3s/H264/AAC estéreo48kHz, FFprobe/decode completo, sink vermelho em PTS0,5s. Referências WAV float independentes usam filtros explícitos e o limitador de saída master conhecido. Maior erro RMS normalizado 0.1147%, maior deslocamento 0 amostra(s), ganho dentro4%; a comparação da ordem errada teve erro 26.21%. O teto0,25 mediu pico 0.250322 após AAC. A comparação usa interior comum, ignorando só padding de codificação e sem ajustar ganho para caber na referência. Não é escuta humana nem prova de todos os efeitos/mixadores.

## Migração de cache

Identidade da prévia14 e namespace de trechos21 invalidam os dados do DSP anterior13/20. O gerador privado usa o callback antigo exato do limitador (SHA confere com o pai instalado) e as identidades antigas para produzir uma prévia real de8s/240quadros, aceita pelo controller antigo simulado. Não é um ensaio de execução do EXE antigo. O próprio novo EXE recusou o cache, reconstituiu trecho/áudio sem reuso e mediu pico antigo 0.977432 contra novo 0.257615; originais e as duas cópias duráveis foram conservados. Prévia de projetos antigos é refeita ao acessar, sem apagar os originais.

R1 foi encerrado na própria árvore durante ampliação dos seletores. R2 compilou, mas ficou sem instalação por ainda usar o cache13/20. Só R3 tem fonte/pacote/jornadas com cache corrigido. Negativos de importação do harness (backend não inicializado), Titulo inline indisponível e busca compressor com dois resultados foram preservados. Nenhum negativo virou gate aprovado; a causa do negativo QML combinado anterior continua não atribuída.

F06.01 entregue tecnicamente nos dois domínios, com a entrega de vídeo anterior e regressão própria atual. F08.01 permanece parcial: ganho/fades/pan/mute/solo, buses, medidores e avaliação auditiva precisam de reconciliação no escopo completo. Voz, dispositivos, outros critérios e editor completo não são aprovados por este lote. Sem tela, entradas nativas, microfone, áudio audível, integral, afetados amplos, corpus ou stress.
