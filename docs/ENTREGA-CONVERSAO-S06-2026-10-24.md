# Quilos Mortais S06 — conversão 480p concluída

Os 14 episódios foram processados em sequência pela fila TV Box do núcleo do Pemara Video Studio, com preparação sem recodificação para selecionar somente a faixa portuguesa, conforme pedido humano. Execução terminou em 23/10/2026 às 03:19 (America/Sao_Paulo), sem erros no lote português. Não houve uso de tela, microfone ou áudio audível.

Destino: `D:\Perfil_PEMARA\Downloads\Quilos.Mortais.S06.TVBox-480p`.

- MP4, H.264 Baseline 854×480, SDR BT.709/yuv420p/30 fps.
- Uma faixa de áudio por episódio: português, AAC-LC estéreo a 48 kHz.
- Fontes: 48.693.660.823 bytes; saídas: 8.477.296.066 bytes; redução de 82,59%.
- Originais preservados. Em 24/10, tamanho/mtime das 14 fontes continuam iguais ao inventário; os SHA-256 dos 14 MP4s retidos conferem com os arquivos aprovados na publicação.
- A fila validou perfil/duração por FFprobe e fez decode integral antes de publicar. A conferência final reaproveitou essas provas mediante hashes iguais, sem reconversão ou repetição do decode.
- Supervisor terminou com exit code 0; publicador encerrou às 03:19:20. Nenhum processo de conversão do lote permaneceu ativo na conferência de 24/10.

Registros: `artifacts/quilos_mortais_s06_20261023/conversion-por-report.json`, `retained-verification-20261024.json`, `job-01.json` a `job-14.json`, `supervisor-result.json` e `publisher-finished.txt`.

A tentativa inicial anterior à seleção de áudio falhou por acesso negado no destino; negativo e logs foram preservados. O lote português usou área privada para codificação e um publicador separado para transferir os MP4s aprovados. Nenhuma proteção/ACL foi alterada. Não houve reprodução física no TV Box neste lote, e esta entrega de mídia não encerra o contrato completo do editor.
