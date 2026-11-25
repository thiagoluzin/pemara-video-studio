# Expansão além do mapa — 01/11/2026

WIP NÃO APROVADO como fluxo completo. Índice artifacts/expanded_sampling_20261101/development-checkpoint.json. EXE a09637f6e0228010955830d4030fa735466fdcf8f6c458927977d292200902ab preservado, sem novo pacote/instalação. Objetivo completo ativo; não é bloqueio externo.

## Implementação e provas

SamplingWindow conserva o mapa original mesmo quando a janela se estende além de0/total. A extensão usa extrapolação das taxas das pontas e recupera knots internos; não apaga envelope nem reescreve o mapa original. Render projeta uma janela virtual suficiente, com offset correspondente, e conserva a grade assinada. Evita knots consecutivos da mesma taxa. Limite de taxa0.1–16× continua validado nas partes visíveis. A matemática de janela, incluindo reverso, passa nos focados, mas isso não aprova pixels reversos.

Negativo próprio anchor-r1: extensão anterior fracionária.413579s em trecho1.2–2.8s/velocidade1.3 mudou os quadros31/41/51/61 da parte já existente, mesmo com o mesmo total67quadros. Erro RGB médio máximo4.120710, sem perdas. O primeiro PTS realmente decodificado mudou ao expandir trim. Corrigido o caminho normal com observação limitada de PTS pelo BoundedFrameProbe já existente, preservando a origem anterior depois do arredondamento ao timebase. Não estima timestamp por FPS médio. A referência de início é ajustada pelo consumo de fonte na expansão; não pelo novo primeiro quadro. Consulta1s/limites já existentes15s/2048frames/1MiB/4096packets e verificação de fingerprint; não é índice global nem promessa de custo zero. Não houve ensaio próprio de cancelamento/performance deste novo chamador.

anchor-r2 normal:67quadros, corpo anterior do quadro30 em diante EXATAMENTE igual; tail-r1 normal:80quadros, os37quadros anteriores do corpo EXATAMENTE iguais. Grafo real com codecs finais trocados por FFV1, sem mudar filtros, FFprobe/decode completos e fontes/original por SHA. Quatro arquivos positivos duráveis, sem prova MP4/AAC/voz ou tela. Dois arquivos do negativo inicial conservados.

16focados finais/compilação/Ruff passaram sem falhas/erros/skips: expansão dos dois lados e sentidos, mapa/knots e cortes subsequentes, handles/recusas, origem negativa e PTS observado de preroll quando o limite arredonda ao timebase. Não houve integral/afetados amplos/corpus/stress.659fontes; três existentes e teste novo neste passo.

## Falha concreta ainda aberta

reverse-r1 dos MESMOS fontes finais reprovou: extensão anterior de reverso mudou33quadros da parte existente (30,32–40,42–50,52–60,62–66), erro RGB médio máximo4.680400,67quadros em ambos. Dois arquivos FFV1 negativos retidos, estado/grafo/fontes completos no relatório. O negativo não foi explicado como codec nem afrouxado. FFmpeg reverse inverte conteúdo preservando a ordem de timestamps; mudar a janela muda o encaixe entre índices de conteúdo e cadência. Uma simples translação de borda contínua ou FPS médio não resolve o contrato geral, especialmente VFR. Próximo corrigir pela cadência/identidade observadas do conteúdo, sem inferir aprovação dos focados matemáticos.

Forward VFR/entrada virtual composta/interpolação/cancelamento/performance, jornadas MP4/áudio/QML/pacote atuais e restante de gestos mapped/root-clock/clipboard/Fonte/ordinais não aprovados. Achatar mapped público continua desabilitado, cache27/33 mantido. Não instalar este WIP com negativo reverso em aberto. Sem tela/entradas nativas/microfone/som; testes mínimos e trabalho manual em segundo plano autorizados. Voz e editor completo continuam abertos.
