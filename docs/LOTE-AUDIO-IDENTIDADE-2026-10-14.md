# Identidade da fonte de áudio — 14/10/2026

**Integral encerrada:** 3.382 aprovados/nove skips, 3.391 casos JUnit, 92 subtestes, zero falhas/erros, 2.151,67 s do supervisor. Resultado próprio nos mesmos 463 arquivos/runtime. Não substitui o gate da filha de equalização nem apaga o negativo de `audio.equalize` registrado neste pai. Nenhum pacote próprio foi promovido.

**Filha mais recente:** [equalização real nas ferramentas](LOTE-AUDIO-EQUALIZACAO-2026-10-14.md), 464 arquivos e gates próprios. Um diagnóstico neste pai demonstrou que `audio.equalize` normalizava em vez de aplicar o +6 dB solicitado. O negativo e os arquivos estão preservados. Não empacotar este pai para aprovar a filha nem promover a rota incorreta; sua integral em andamento conserva valor no próprio escopo quando concluída.

Afetados próprios fecharam: **1.311 casos JUnit, 1.304 aprovados/sete skips, zero falhas/erros**, 608,83 s. Cinco skips por fixture TTS offline e dois SAPI. Mídia R1 passou em 13,20 s: **11 arquivos duráveis/seis MP4s**, 320×240/H.264/AAC/90 quadros/3 s, tons 440 antes e 880 após religação, FFT/FFprobe/decode/pixels. Ganho de modelo 0,25 medido 0,263064; identidade/corte/velocidade/faixa preservados. Variante antiga recusada sem gravar. Undo equivale byte a byte à fonte **já religada**, redo à variante nova; prévia durável. Integral própria iniciou após esses gates; consultar resultado real.

## Reprovação concreta do pai

Depois da correção de seleção/análise de áudio, uma prova independente sem interface religou a mesma fonte de 440 Hz para 880 Hz. A aplicação da variante antiga normalizada de 440 Hz foi aceita, alterou o JSON do projeto e devolveu 440 Hz ao clipe. Relato, WAVs e snapshots antes/depois: `artifacts/audio_analysis_20261014/relinked_variant_diagnostic_r1/`. O negativo `identity-r1-state.json` é real e permanece preservado.

O pai de 462 arquivos fechou integral R2 própria com 3.372 aprovados/nove skips, 3.381 casos JUnit, zero falhas/erros e 92 subtestes, em 2.118,95 s do supervisor. A primeira integral caiu em acesso inválido nativo Qt; diagnósticos isolados/exato/amplo e a segunda integral não reproduziram a exceção. Sua causa permanece desconhecida. Uma suíte verde não elimina o defeito de identidade reproduzido fora dela: o pai não foi empacotado/promovido.

## Filha privada

`artifacts/audio_identity_20261014/source`, **463 arquivos congelados**, sete caminhos diferentes do pai: `audio_streams.py`, `assets.py`, `timeline.py`, `media_controller.py`, `Inspector.qml`, testes dedicados e mapa de afetados. Snapshot feito enquanto a integral do pai estava em andamento; nenhuma aprovação do pai foi transferida.

Uma identidade determinística combina asset, caminho relativo e geração de religação. **É identidade, não checksum do conteúdo.** Não lê novamente um arquivo enorme para calcular esse token nem afirma detectar toda edição externa feita no mesmo caminho. Variante registra a identidade usada; fonte religada recusa variante anterior antes de qualquer gravação. Variantes legadas sem identidade só são admitidas antes da primeira religação suportada e continuam sujeitas à regra de ordinal/proveniência do lote de 13/10.

Processamento revalida fonte e, no ducking, também entrada de sidechain antes de publicar. Religação durante o job recusa o resultado; somente o arquivo novo daquele job, ainda sem referência no projeto, pode ser removido. Se a remoção falha, o arquivo é preservado, a variante não entra na biblioteca e o erro informa nos detalhes o caminho retido. Originais e arquivos usados/históricos permanecem intactos.

Análise registra identidade e revalida após FFmpeg; troca da fonte durante análise gera erro em vez de resultado obsoleto. Biblioteca expõe identidades ao inspetor. O inspetor oculta análise/variante da geração anterior após atualização da biblioteca/timeline. Backend continua protegendo a escrita mesmo se uma chamada for forçada fora do estado do botão.

## Gates e limites

Compilação e Ruff aprovados. Focados congelados R2: **52 aprovados**, zero falhas/erros/skips, 49,18 s. Incluem geração real, religação real, variante legada, pós-religação válida, recusa durante processamento/análise, sidechain alterada, limpeza bloqueada, mensagem visível e comportamento QML offscreen. R1 tinha 50 aprovados antes dos dois casos de limpeza/sidechain e não aprova os bytes posteriores.

Afetados lentos próprios em execução, 72 módulos selecionados em série. Mídia, integral, build/bundle/CLI próprios dependem dos resultados terminais e dos mesmos arquivos/runtime/manifest. [Checkpoint da filha](reports/CHECKPOINT-AUDIO-IDENTIDADE-2026-10-14.json) é índice, não aprovação do produto. Preserve também [o pai e todos os negativos](LOTE-AUDIO-ANALISE-2026-10-14.md).

Raiz instalada de 11/10, EXE SHA `b2def0cef3a27194cb4e0c1d22d478b0126721934520cd73fb9f4421acc1a6b4`, preservada. Backup de 13/10 contém os mesmos 459 arquivos do baseline e deve ser conferido novamente antes de eventual integração. As fontes novas, os EXEs antigos, relatórios, WIP e mídias não foram substituídos.

Nenhuma entrada nativa retomada após Escape/pedido de computador livre. Pergunta feita uma vez em 13/10 continua pendente, sem repetição. Não há autorização presumida para abrir janela de homologação. Não há gravação pessoal pendente. Corpus/qualidade neural, fala→fala, gravação por microfone e demais critérios F01–F15/52 IDs/V01–V08 continuam abertos. TypeSafe/Jev é apenas orientação/advisoria externa; nenhuma API ou chave foi integrada ao produto.
