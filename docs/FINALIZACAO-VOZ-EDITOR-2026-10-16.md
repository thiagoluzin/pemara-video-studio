# Continuação de voz e editor — 16/10/2026

Pedido humano atual: “Agora finalize o que falta da voz e do editor, com os testes mínimos combinados e sem usar a tela do computador. Pode continuar fora do horário.” Esta execução manual está autorizada fora da janela; não altera a agenda recorrente nem autoriza entradas nativas. Regras de testes mínimos em ROTA-ENTREGA-2026-10-16.md continuam prevalecendo sobre integrais/afetados amplos históricos.

## Base preservada e revisão de trabalho

O EXE entregue anteriormente continua em `entrega/PemaraVideoStudio-2026-10-16/`, SHA `6fdbd4d5f56fab6ba1b100d3f5fad858ba1020ffee29bd24528c551144787364`. A instalação raiz de 11/10 também permanece preservada. A única revisão em edição nesta continuação é `artifacts/final_delivery_20261016/source`, inicialmente copiada dos 464 arquivos congelados da entrega. Não modificar os pais. `artifacts/final_delivery_20261016/baseline.json` registra os hashes e a autorização humana.

## Implementado nesta revisão, ainda sem novo EXE

- Perfis: selecionar intervalo de 3–30 segundos e ordinal de áudio; recusa de silêncio/range inválido; nome e transcrição editáveis com revisão; arquivamento preserva referência/cache/narrações. Controller e controles QML reais.
- Conversão fala→fala: worker OpenVoice V2 + separação HDemucs, sem transcrever/ressintetizar como TTS. Modelo/código separados no runtime local `dados/runtime/openvoice-v2-74a1d147b17a`. Um falante confirmado por trecho de até dez minutos; background opcional, chunks, mesma contagem de amostras, WAV float com headroom.
- Jobs: GPU compartilhada com narração, sem descarregar programas alheios; processos próprios com timeout/cancelamento; fonte independente e prévia curta; publicação protegida de cancelamento/fonte alterada. Não altera timeline ao gerar.
- Aplicação: comando único no histórico, trava/revisão/contexto, preservação do vídeo. Pares A/V aceitam apenas áudio derivado com proveniência correspondente; vídeo inline ganha membro de áudio e trilha equivalente. Trim/velocidade/ganho mantidos, sem mudar a mídia original. Ouvir usa prévia, Salvar WAV exporta o trecho; aplicação usa fonte completa para preservar coordenadas.

## Evidências mínimas e negativos

Em `artifacts/final_delivery_20261016/`: `profile-r1` teve três aprovações e falha de duração AAC; R2 preserva correção insuficiente. R3 passou os dois caminhos afetados após normalização/trim por amostras. Edição/arquivo e QML passaram em R1, não se repetiu a bateria. Ruff passou nos módulos alterados (conferir novamente se houver novas edições).

`conversion-real-r1/`: conversão real de uma narração brasileira licenciada para outro perfil brasileiro, 7,43 s/327.663 amostras/44,1 kHz/estéreo. GPU medida no worker: cerca de 698 MB; inferência 17,53 s, cold start total 74,16 s. Fundo recomposto com erro máximo 5,96e-8. ASR CPU offline reconheceu as mesmas vinte palavras antes/depois, WER relativo zero. `result.json` combina medições reais; nenhuma aprovação auditiva humana foi inventada. `source/voice_conversion_runtime.json` foi configurado a partir dessas provas, sem mudar o runtime TTS anterior.

`conversion-r1` executou a rota QML/job/aplicação/undo reais, mas falhou no redo: a implementação nova havia gravado `mediaComponent=video`, não permitido pelo schema existente. Negativo preservado. `history-replay-before/result.json` reproduziu exatamente `INVALID_MEDIA_COMPONENT`; a correção removeu esse campo do vídeo. `history-replay-after/result.json` passou aplicar/undo/redo reutilizando a conversão real, sem regenerar voz. `conversion-path-finished.json` fechou exportação real H.264/AAC 854×480/174 quadros/5,8 s, FFprobe/decode/pixel vermelho; cancelamento inicial sem nova publicação. Não rotular o pytest R1 inteiro como aprovado.

Os downloads por urllib tiveram falha DNS. Downloads pelo shell Windows funcionaram: fontes OpenVoice fixadas em `74a1d147b17a8c3092dd5430504bd83ef6c7eb23`; pesos V2 em `f36e7edfe1684461a8343844af60babc2efbb727`, SHA publicado conferido; HDemucs oficial TorchAudio. Licença MIT retida. Nenhuma integração TypeSafe/Jev/chave no produto.

## Trabalho em curso

Concluir lacunas reais de gravação por microfone e indexação/busca de conteúdo (a busca atual só consulta nome/tags/descrição). Não tomar a matriz antiga como 166 funções ausentes nem executar 166 testes: conciliar implementação e provas sem fingir homologação física. Implementar as funções faltantes, verificar somente seus caminhos essenciais, congelar e gerar um único novo EXE ao final. Mic/monitoramento nunca devem ser ativados automaticamente pelo agente; desenvolvimento/QA sem capturar a conversa ou usar a tela.

Não repetir conversões de temporadas, corpus de quarenta textos, integral ou stress como rotina. Preservar todos os negativos/provas originais e EXEs. A conclusão total permanece não aprovada enquanto a implementação e a nova entrega não terminarem.

## Fechamento técnico adicional e pacote em andamento

Gravação implementada em `RecordingController`/`RecordingPanel`: entrada selecionável, contagem, cauda, nível, monitoração opcional desligada, correção de sincronismo e tomadas recuperáveis. A recuperação não usa microfone: R1 passou os formatos PCM/reparo do cabeçalho, mas falhou no tempo 3,25 s devido ao caminho antigo que quantizava por quadro. `addRecordedTake` usa o comando compartilhado e mantém o tempo exato. R2 passou somente a recuperação QML/inserção/uma publicação/undo/redo, sem ativar fonte ou saída de áudio. Negativo conservado.

Busca por conteúdo implementada em `ContentIndexMixin`, `ContentSearchController` e painel da Biblioteca. Checkpoints por etapa/trecho, pausa/cancelamento, reuso por identidade/estatísticas/configuração de modelos, reconstrução explícita e limpeza limitada aos registros órfãos. Faster Whisper CPU fornece falas/palavras; AST local fornece rótulos de som; OpenVoice fornece agrupamentos de locução corrigíveis; OCR do Windows opera somente em PNGs extraídos da mídia. Descrições visuais usam exclusivamente Ollama local em `127.0.0.1:11434`, modelo `gemma4-balanced:12b`. Similaridade é uma medida visual aproximada de cores/hash, sem promessa de identidade semântica perfeita. Intervalo de quadros é visível/configurável. Não indexa todas as imagens entre as amostras.

`index-r1` preserva falha no argumento FFmpeg; R2 produziu ASR/AST/embeddings reais, mas parou no OCR. A API WinRT `StorageFile` recusou acesso; leitura normal do PNG permitido em memória e conversão Gray8 fecharam o OCR (`PEMARA TESTE`, pt-BR). `index-r3` retomou o percurso com as saídas reais de ASR/modelos retidas em R2 e hashes explícitos; não substituiu inferência por mock. Passou um caso em 66,86 s: nove registros em cinco modalidades, fala aberta em 5,26 s no Fonte sem tocar áudio, OCR, som `Speech` 0,9188, duas cenas, similaridade, correção manual, reuso exato e limpeza de órfão sem alterar a mídia. Não rotular os pytests R1/R2 como aprovados.

Após esse percurso, a descrição visual recebeu guarda de exclusão com a geração de voz. `lifecycle-r1/result.json` passou a recusa por GPU ocupada, pausa/cancelamento sem alterar projeto e término real de descendente próprio. Conversão e indexação usam `TreeProcess` para que o cancelamento do redirector Python do Windows termine também o filho. Não foi repetida inferência de voz. Essa prova é específica da guarda/controle; não equivale a outro ensaio integral da busca.

Revisão congelada em `artifacts/final_delivery_20261016/frozen.json`: 483 arquivos; 32 diferentes/adicionais ao pai; 22 Python alterados compilados e conferidos pelo Ruff, zero avisos. Nenhuma fonte foi editada após congelar. Empacotamento único em andamento; seus recibos reais serão `final-20261016-package-{build,bundle,cli}.json`. Não há integral exigida ou inventada. A raiz instalada/459 fontes continuam idênticas ao baseline anterior; a instalação final só poderá ocorrer após pacote/CLI reais e novo backup conferido.

Não há aprovação humana de naturalidade/identidade para todos os perfis, gravação física, monitoração de microfone ou interface Windows. A dispensa de ensaios amplos e de uso da tela permite entregar o produto, sem converter essas limitações em aprovações.
