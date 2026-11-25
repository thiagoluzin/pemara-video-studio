# Warp por malha3×3 — 01/11/2026

Contrato P231: deformação controlável por parâmetros/pontos, com prévia e exportação concordantes. Continuação manual autorizada em segundo plano, sem tela/entradas nativas/microfone/som e testes mínimos. Baseline instalado de rolling shutter preservado; objetivo completo ativo.

Malha estática com nove pontos e oito triângulos afins, em coordenadas normalizadas do quadro. A interface oferece ajuste X/Y, diagrama com arrasto, ativar/desativar, redefinir, aplicar e remover. A aplicação explícita gera um histórico; cópia/remoção do grupo Transformação também transporta/limpa a malha, sem compartilhar pontos mutáveis. Validação recusa pontos não finitos/fora de -0,5–1,5, triângulos invertidos/achatados e cruzamentos. Não é spline, dobra3D nem animação independente dos nós.

O sampler inverso escolhe um triângulo por pixel, conserva coordenadas de fonte nas bordas compartilhadas e amostra RGB/alpha em bilinear. Fora da malha, alfa zero deixa a faixa inferior aparecer. Vídeos usam malha após efeitos/máscara/chroma e ajuste ao quadro, antes do transform/keyframes visuais. Sobreposições usam a imagem local antes da escala; os ramos estático e com keyframes consomem a mesma imagem deformada e o mesmo formato de composição. Flags de identidade/desligado não mudam a cadeia anterior. Mantém sampler8bits existente após interpretação de cor; sem aprovação HDR/alpha/exportcontainer ampla ou desempenho/corpus.

Draft mantém projeto/sequência/clipe/quadros/fonte (path/tamanho/mtime), permite revisão avançar por metadados independentes e recusa alteração real do alvo. Não lê mídia inteira na UI nem congela arquivo externo. Pais de sequência mantêm revisão estrita. Aplicar/remover valida e escreve sob o mesmo lock do núcleo. Clipe e faixa travados recusam patch/limpeza e colagem de Transformação; o protocolo A/V conserva a malha no membro visual. Não há serviço ou chave de IA nova.

Negativos conservados:

- focused-r1: dois passaram, quatro falharam. Três falhas de preparação chamavam create_track, que não existe; QA passou a usar add_track. A comparação de sobreposição estática/com keyframe constante mediu diferença média3,50RGB.
- focused-r2: quatro passaram, dois falharam. Uma asserção preparou preview com revisão anterior ao export, que grava metadados; recusou corretamente REVISION_CONFLICT. A outra diferença de sobreposição persistiu em3,42RGB após compartilhar a imagem deformada.
- O ramo estático usava formato padrão do overlay e o animado format=auto; alinhados somente para fontes Warp, mantendo o caminho antigo sem malha. affected-media-r3 passou nos dois casos depois. Há cópias development-overlay-r1/r2 e development-render-graph-r1, sem atribuir estes negativos aos lotes QML/codec anteriores.
- final-development-r4 passou nove: seis novos, mais três regressões pontuais de Transformação/atributos/alfa com chave. Não houve suíte ampla. Congelamento/jornada EXE/instalação precisam de provas próprias; consultar o recibo final.

Referência independente usa cv2.getAffineTransform/warpAffine e rasterização de polígonos, em vez das expressões inversas do produto. Sampler bruto é comparado com alfa e pixels reais; vídeo codificado compara interiores erodidos para separar rasterização de borda de3px e interpolação. R3 de mídia mediu PSNR30,75dB; isso não é aprovação do pacote. Sobreposições sem/com keyframes de opacidade, prévia/export, desativação, áudio, histórico/reabertura, cópia/limpeza/travas e QML têm casos selecionados. Gesto físico/diagrama na tela não está homologado; nenhum controle nativo foi usado.

Lote congelado inicial: artifacts/release_mesh-warp-20261101-r1,629arquivos/558Python. Preservar fontes, originais, configs, EXEs, artefatos e negativos. Nenhuma integral/afetados amplos/corpus/stress. TypeSafe somente orientação externa, sem integração; geometria e confirmações permanecem determinísticas.
