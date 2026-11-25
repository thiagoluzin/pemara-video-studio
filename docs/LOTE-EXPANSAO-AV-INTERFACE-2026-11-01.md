# Áudio, prévia e interface da expansão — 01/11/2026

WIP em fontes, sem novo pacote/EXE/instalação. Índice artifacts/reverse_av_20261101/development-checkpoint.json. Executável a09637f6e0228010955830d4030fa735466fdcf8f6c458927977d292200902ab preservado. Objetivo completo ativo.

## Falha concreta corrigida

O ensaio A/V inicial encontrou erro RMS.02382418 contra referência PCM, apesar da faixa/gain/eventos corretos. Diagnóstico conservou grafo real: atraso.586421s virava adelay586ms, perdendo20amostras no mix48kHz. A diferença de fase do tom660Hz expunha o arredondamento. delay_audio agora posiciona no relógio48kHz já usado pelo mix, na amostra mais próxima, e aplica o atraso a todos os canais: aresample=48000,adelay=28148S:all=1. Zero continua noop; submilissegundos não são descartados. Fontes nativas44.1/96kHz passam a ser reamostradas antes do atraso positivo, não apenas na saída do mix. Não é uma garantia sobre todo pipelineDSP nem alteração da preparação de ASR/legendas, que tem sua própria rota.

17focados únicos passaram:16do conjunto inicial (atempo/delay/mix) e um5.1 adicional. Início real da primeira amostra medido em44.1/48/96kHz e nos seis canais, atraso6amostras, zero noop e regressões de cadeia/tempo. O primeiro ensaio5.1 foi skip por TESTES_COMPLETOS ausente; não aprovado, XML conservado. Reexecução com variável correta passou só esse caso, sem repetir todo conjunto. Compilação/Ruff dos dois existentes e teste novo passaram.662fontes neste checkpoint.

## Jornada própria pelo núcleo

Fonte sintética4s FFV1 com flashes e duas faixas PCM: tageng330Hz contínuo, tagpor660Hz pulsado. Seleção ordinal1 e ganho.25 explícitos; não é fala nem prova de identificação linguística. Reverse1.3×/recorte1.2–2.8/expansão anterior e posterior fracionárias, com dois undo/redo. Quatro exports480p/H264/AAC antes/depois/undo/redo e prévia320×240/30fps retida fora do cache; todos FFprobe/decode limpos. Depois e prévia80quadros/2.666667s de vídeo; áudio no comprimento lógico fracionário, diferença de containers menor que um quadro.

PCM da referência WAV manual independente: erro RMS.0000663925 tanto no export quanto na prévia. Três envelopes coincidem com a referência na resolução5ms, picoFFT660.87Hz na grade de medição, relação330/660=.000003895. Referência contém areverse/atempo/ganho/atraso de amostras sem usar o construtor do produto. Maior diferença entre início de flash e áudio23.333ms; orçamento definido antes da execução=1quadro de fonte/1.3+1quadro de saída+janelaRMS5ms (63.974ms). Isso não é sincronismo perfeito por quadro em qualquer mídia. Undo/redo RGB/PCM/modelo exatos. Cinco MP4, WAV de referência e fonte original retidos por SHA; nenhuma reprodução audível.

## Jornada QML atual, invisível

Perfil privado/IA none/offscreen/Fusion, outputs forçados a volume0 e Programa mudo. Diálogo TemporalEditDialog real, campo com vírgula decimal, ComboBox de borda e sinal clicked do botão Aplicar executaram as duas extensões; uma revisão por operação. undo/undo/redo/redo pela timeline restauraram clipes exatos. Export da interface teve RGB e PCM byte-idênticos ao núcleo; prévia real do Programa pronta, sink pausado emPTS1.6s e arquivo durável decodificado. Fonte/produto por SHA, warningsQML=[] nessa jornada. Não é mouse/tela/Windows físico, pacote nem solução atribuída a antigos negativos QML desconhecidos. CincoMP4 do núcleo mais doisMP4 QML (export e prévia), WAV e duas cópias sintéticas de fonte mantidos.

## Continuação

Reconciliar Fonte/ordinais observados com SamplingWindow e completar ações/gestos mapped/root-clock/clipboard, depois congelar/jornada/bundle/pacote/migração próprios mínimos. Achatar mapped público desabilitado; cacheWIP27/33 mantido para a futura entrega contra instalado26/32. Não transferir aprovação ampla a novas fontes. Voz/física/escuta/corpus/editor completo continuam abertos. Sem tela, entrada nativa, microfone ou som; sem integral/afetados amplos/corpus/stress.
