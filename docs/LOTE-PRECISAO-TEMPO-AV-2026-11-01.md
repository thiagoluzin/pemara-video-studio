# Precisão de tempo A/V — 01/11/2026

WIP em fontes, sem novo pacote ou instalação. Executável a09637f6e0228010955830d4030fa735466fdcf8f6c458927977d292200902ab preservado. Índice verificável: artifacts/tempo_av_20261101/development-checkpoint.json; não aprova produto completo.

## Correção e evidência

Negativo de grafo conservado: taxa solicitada1.4861116666666667 virava atempo=1.486112. A taxa1900/1899.999 era aplicada no vídeo SamplingWindow e omitida no áudio por limiar1e-6. Agora atempo emite17dígitos quando seis casas perderiam informação; fatores simples mantêm grafia estável. Remapeamento constante de vídeo/áudio usa limiar1e-12. Interpolação óptica mantém seu limiar próprio; não se aciona fluxo óptico por variação sub-ppm.

19focados passaram sem skips/falhas/erros, Ruff e compilação dos dois alterados também. R1 conservado:14passaram e uma expectativa do teste procurava setpts=PTS em vez de (PTS-STARTPTS); corrigida a expressão esperada, sem mudar exigência de taxa. R2 teve15aprovados; R3 inclui regressões antigas e usa os bytes finais. Não houve suíte ampla/integral/stress/corpus.

Jornada curta pelo núcleo real: fonte FFV1/PCM com três flashes e pulsos660Hz; recorte.2–2.8s, split.816666 e rate stretch da metade para1.2s. Antes/ajuste/undo/redo480p/H.264/AAC e referência PCM manual independente retidos e decodificados integralmente. Três envelopes de áudio coincidem com a referência na resolução de5ms; erro máximo de início flash/áudio6.6667ms, menor que um quadro30fps. RMS do erro AAC versus PCM0.0002354882; undo/redo PCM e modelo exatos. A duração lógica2.016666s não é promessa de igualdade das durações dos containers CFR/AAC; priming/padding e limites de quadro continuam. Sem áudio audível.

MídiaR1 falhou somente na sintaxe do gerador lavfi (aspas ausentes); negativo mantido. MídiaR2 passou antes de preservar a grafia dos fatores simples; R3 passou nos bytes finais, seis arquivos duráveis (fonte, quatroMP4, referênciaWAV). Fontes de produto e original por SHA. Não aprova escuta, voz, rampas variáveis com áudio nem corpus geral A/V.

## Continuação

Slip continua inválido no envelope antigo; corrigir prefixo/handles e preservar grade/duração/vizinhos. Extensão/rampas, rotas mapped/gestos/root-clock/clipboard/fonte/ordinais ainda pendentes. CacheWIP27/33 mantido; próprio pacote/jornada/migração ainda não realizados. Achatar mapped público permanece desabilitado. Objetivo completo/F04.06/voz continuam abertos. Não repetir os gates antigos do executável preservado; não transferir provas anteriores de vídeo para novos bytes.
