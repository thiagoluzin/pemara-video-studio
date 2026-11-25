# Entrega de voz e editor — 16/10/2026

> **Recebido histórico.** O executável vigente instalado é o da release de 20/10
> ([correção das 500 cenas](ENTREGA-CORRECAO-500-CENAS-2026-10-20.md), SHA-256
> `32a8d8f6b5555520df00e884ed972f8f84ae6bada8d25b1f6a6ff7ee6ac36085`). O EXE desta entrega
> (`d8ec5a55…`) está preservado em `artifacts/release_20261020/root_before/`. O que esta entrega
> entregou — voz, perfis, conversão, gravação e busca por conteúdo — continua válido.

**Executável entregue e instalado:** `D:\Pemara_editor\PemaraVideoStudio.exe`. Cópia de distribuição em `D:\Pemara_editor\entrega\PemaraVideoStudio-Final-2026-10-16\PemaraVideoStudio.exe`.

SHA-256 `d8ec5a5522f4ccc696998528c16e150e203fc2e0ddd9b4737ecb53f5d5705c72`, 205.614.966 bytes. [Recibo de entrega e integração](reports/ENTREGA-FINAL-VOZ-EDITOR-2026-10-16.json). A autorização humana permitiu esta execução fora do horário, com testes mínimos e sem ocupar a tela; a agenda diária não foi ampliada.

## Funções fechadas neste lote

- Perfis de voz: referência com intervalo/faixa de áudio selecionáveis, edição de nome/transcrição e arquivamento que preserva os arquivos.
- Conversão fala→fala local: OpenVoice V2/HDemucs, uma pessoa por trecho de até dez minutos, fundo opcional, cancelamento, prévia independente e aplicação vinculada ao vídeo com histórico único. Fonte, recorte, velocidade e ganho preservados.
- Gravação de narração: escolha de entrada, contagem, cauda, nível, monitoração opcional desligada por padrão, ajuste de sincronismo e recuperação de tomada após interrupção. Inclusão no tempo exato com desfazer/refazer.
- Busca por conteúdo na Biblioteca: falas/palavras, sons, descrições de cenas, OCR, agrupamentos de pessoas com correção manual, cenas visualmente parecidas e abertura do trecho no Fonte. Indexação incremental, checkpoint por etapa, pausa, cancelamento, reconstrução e limpeza de registros órfãos.

## Verificação mínima executada

483 arquivos congelados; Ruff e compilação nos 22 Python alterados. Perfis, conversão, recuperação e busca foram exercitados pelos caminhos específicos descritos no [registro técnico e negativos](FINALIZACAO-VOZ-EDITOR-2026-10-16.md), reaproveitando saídas reais já concluídas. Não houve suíte integral, afetados amplos, corpus extenso ou reconversão de temporadas.

A conversão real de 7,43 segundos manteve a contagem de amostras e as vinte palavras reconhecidas pelo ASR antes/depois; fundo recomposto com erro máximo 5,96e-8. Aplicar/undo/redo e exportação real foram conferidos. A recuperação inseriu uma tomada sintética em 3,25 segundos, sem abrir entrada ou saída de áudio. A busca produziu nove registros nas cinco modalidades e abriu a fala correspondente em 5,26 segundos. Pausa/cancelamento, exclusão de GPU com voz e término real de descendente próprio foram verificados separadamente, sem repetir inferência.

O pacote único levou 162,37 segundos. O bundle conferiu 163 módulos Python por igualdade de CodeType, 44 QML/JS/qmldir, entrada e wrapper Node. Os workers neurais são externos, fixados e conferidos pelos JSONs locais; não são módulos ausentes prometidos dentro do EXE. A jornada do EXE em perfil privado passou em 27,82 segundos: smoke/checkpoint e MP4 H.264/AAC, 854×480, 60 quadros, dois segundos, FFprobe e decode completo sem erro. Recibos em `artifacts/final_delivery_20261016/final-20261016-package-{build,bundle,cli}.json`.

## Instalação e preservação

Os 459 arquivos do baseline instalado permaneceram iguais antes da integração. Novo backup conferido em `artifacts/final_delivery_20261016/root_before_final`, com manifesto `backup-before-final.json`, inclui fontes, EXE anterior e configurações existentes. A integração atualizou 46 caminhos e o EXE; os 483 arquivos finais conferiram com o congelamento. O EXE anterior e a entrega anterior de 16/10 foram conservados. Nenhum Git/WIP desconhecido, original de mídia ou projeto pessoal foi apagado.

Os quatro JSONs ao lado do EXE configuram TTS, OFM, conversão e indexação. Os motores/modelos permanecem em `D:\Pemara_editor\dados\runtime`. As cenas usam Ollama local (`gemma4-balanced:12b`); ASR, AST, OpenVoice e OCR são locais. TypeSafe/Jev não foi integrado nem recebeu chave no produto.

## Limites da entrega

A implementação e o pacote foram entregues com a política mínima solicitada. Isso não aprova por inferência cada linha da matriz histórica F01–F15/52 IDs/V01–V08. Não houve uso da tela, captura de microfone ou reprodução de áudio pelo agente. Microfone/monitoração físicos, interface Windows e avaliação humana de identidade/naturalidade de voz continuam sem homologação; não há novo pedido de gravação pessoal pendente. O aceite humano anterior de uma amostra continua limitado àquela amostra.

A busca analisa quadros no intervalo configurado e usa classificação/agrupamento aproximados, passíveis de correção. Não promete encontrar todo evento entre amostras ou identificar pessoas com certeza. A versão é destinada a este computador, com seus runtimes locais instalados; o EXE isolado não contém os modelos neurais.

## Continuidade

Esta entrega encerra o lote de implementação e empacotamento autorizado. Não iniciar outro lote, suíte ampla, corpus ou reconstrução repetida apenas porque um checkpoint antigo continua com pendências históricas. Qualquer trabalho posterior deve partir deste recibo como baseline, das limitações declaradas e de uma falha concreta ou pedido humano. Os guards que exigem o EXE/raiz de 11/10 já não descrevem a instalação atual. A agenda da automação não foi alterada; a consulta por ferramenta retornou exigência de aprovação indisponível, sem alteração do agendamento.
