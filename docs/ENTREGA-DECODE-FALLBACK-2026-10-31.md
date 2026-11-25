# Entrega técnica — decode real, fallback e atribuição

EXE instalado `17406c223f48fb07c31a61716336b590b5e180062ebcf5d611d8ff012ea264fa`, 206109969 bytes. Base `D:\Pemara_editor\entrega\PemaraVideoStudio-2026-10-31-decode`. Backup `D:\Pemara_editor\artifacts\release_decoder-scope-20261031-r2\root_before`. Recibo `docs/reports/ENTREGA-DECODE-FALLBACK-2026-10-31.json`.

## Correção

O diagnóstico Qt/FFmpeg é global e não inclui ID de QMediaPlayer. Antes, uma decisão era transmitida a todos os monitores. A reprodução sintética com as fontes antigas marcou dois monitores como hardware; isso comprova a atribuição errada, não o uso real de GPU.

Programa, Fonte, Multicam, Trim e Auto Reframe agora registram seus players. Uma decisão só é atribuída se houver uma única fonte aberta e ela pertencer ao monitor. Com várias fontes, a interface informa que a aceleração não foi confirmada, sem atribuir o log de outro player. Mudança/destruição de fonte invalida a geração e mensagens já enfileiradas. Hardware sem vínculo atual de codec/backend é ignorado. Após remover a segunda fonte, uma nova decisão de decoder recupera o estado; não inferir recuperação sem log novo.

Alguns codecs, como FFV1, não chamam o seletor de pixel format: o Qt informa ausência de HW e entrega os quadros por software. O monitor agora só confirma esse caminho depois de um quadro válido, em qualquer ordem entre mensagem e quadro. Software informa a ausência de aceleração encontrada pelo backend e separa decode de aceleração de exportação.

## Verificação mínima

13 testes focados passaram, sem skips/falhas/erros. Compilação/Ruff e bundle CodeType/QML/JS dos 548 arquivos congelados passaram. O próprio EXE executou a jornada privada nativa com H264/MP4, HEVC10/MP4, H264/MOV e FFV1/MKV. Os três primeiros confirmaram D3D11VA; FFV1 confirmou software com quadros reais. FFprobe, decode completo e seek pausado em 1,5/2,5/0,5s tiveram PTS correto e RGB no sink comparado ao decode independente do FFmpeg, tolerância máxima seis níveis. Não é captura de tela.

O Fonte foi aberto simultaneamente com o Programa; ambos decodificaram mídia e o indicador do Programa recusou atribuição ambígua. Depois de limpar o Fonte e abrir nova mídia, o estado voltou a ser confirmado. Todos os cinco players estavam registrados. Em outro processo do mesmo EXE, H264 reproduziu e buscou por software com `QT_FFMPEG_DECODING_HW_DEVICE_TYPES=,`, ajuste limitado ao processo QA, conforme a [documentação oficial Qt](https://doc.qt.io/qt-6/advanced-ffmpeg-configuration.html). Nenhuma configuração global, driver ou serviço foi alterado.

Mídias privadas duráveis, runtimes, backup, pacote e fontes conferidos por SHA. Player Python e saídas QML foram silenciados antes de mídia; sem tela, entradas nativas, microfone ou áudio audível. Sem integral, afetados amplos, corpus ou stress. O lote não altera o grafo de exportação e não repete jornadas anteriores válidas no próprio escopo.

Negativos: source-r1 aguardou um callback de formato que FFV1 não emitiu; unmapped-original provou confirmação indevida sem mapa atual. O build r1 foi encerrado na sua árvore PyInstaller e permanece reprovado; r2 tem fontes, pacote e jornadas próprios. O negativo QML combinado de abertura/diagnóstico anterior continua preservado e sem causa atribuída.

F05.04 e P361 técnicos entregues no escopo acima. Não aprova todos os codecs/perfis/níveis, HDR/PQ/HLG/DV, comportamento físico de monitores ou o editor inteiro. F05.01/F05.02 amplos, F05.06/P367, P365 e demais critérios continuam abertos.
