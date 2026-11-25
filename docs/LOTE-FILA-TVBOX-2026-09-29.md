# Conversão sequencial 480p para TV Box — 29/09/2026

A Biblioteca agora permite selecionar vídeos, escolher a pasta de saída e processá-los um por vez. A interface mostra progresso, oferece cancelamento e abre a pasta de resultado. Os nomes de saída não sobrescrevem arquivos existentes. A faixa de áudio usada é a primeira do vídeo, convertida para AAC-LC estéreo; a interface informa essa escolha. O original permanece preservado.

Cada MP4 só é publicado depois que FFprobe confirma H.264 Baseline 854×480, vídeo yuv420p de 8 bits, até 30 fps, cor SDR BT.709 e áudio AAC-LC estéreo de 48 kHz quando há áudio. HDR/Dolby Vision é convertido para SDR e os metadados HDR residuais são removidos. Fontes BT.2020 SDR têm o gamut convertido para BT.709 sem aplicar tonemapping HDR. Em seguida, o arquivo é decodificado por inteiro. Uma falha ou cancelamento remove apenas o temporário parcial.

## Validação

- `python tools/testes_afetados.py --lentos backend/editor_core/media_tools.py desktop/controllers/media_controller.py desktop/qml/MediaBin.qml tests/test_media_tools.py` passou em 20,2 s, em oito módulos. Incluiu compilação QML, verificação dos slots e uma fila sintética com dois vídeos. O teste confirmou saídas distintas, perfil via FFprobe, fonte inalterada e preservação de um arquivo que já ocupava o nome pretendido. O pytest só emitiu avisos de depreciação Starlette/httpx.
- Ruff e `py_compile` passaram nos módulos Python alterados.
- Um trecho real de 20,395 s em HEVC Main 10, HDR PQ/Dolby Vision e E-AC-3 passou pela fila. O MP4 final tem 20,233 s e 1.469.088 bytes; FFprobe reportou H.264 Constrained Baseline 854×480, yuv420p, BT.709, 30 fps e AAC-LC estéreo 48 kHz. A lista de metadados de quadro HDR ficou vazia. A verificação integral de decode passou. A fonte permaneceu com 14.575.383 bytes, mesmo mtime e SHA-256 `cdf8eaa83667914696b0e47fbc2bd351ce89a33544fa7145893b8964d397d141`.
- O candidato PyInstaller passou na inspeção de bundle: 1.764 módulos PYZ lidos, 32 QML obrigatórios presentes, símbolos da fila encontrados e `TYPESAFE_API_KEY`, `api.typesafe.ai` e `resolve_api_key` ausentes. Candidate e instalação passaram `--smoke` e `--checkpoint`; este último importou mídia, editou e dividiu um clipe, reabriu o projeto, exportou e reproduziu o resultado.
- O executável instalado [PemaraVideoStudio.exe](/D:/Pemara_editor/PemaraVideoStudio.exe) tem SHA-256 `8019CDC02364D561502E57B604864DBE7C989E9A61756F3337C2A2E595915F3E` e 205.221.134 bytes. A versão substituída foi preservada em [PemaraVideoStudio.previous-017D4318.exe](/D:/Pemara_editor/artifacts/tvbox_queue_20260929/PemaraVideoStudio.previous-017D4318.exe), SHA-256 `017D431896161C19B3FFBEC7EA152454E639F2E50B91A9ABE43F8A1B05D17003`. A primeira versão anterior também permanece em [PemaraVideoStudio.previous-190A2533.exe](/D:/Pemara_editor/artifacts/tvbox_queue_20260929/PemaraVideoStudio.previous-190A2533.exe). As duas substituições foram atômicas.

O PyInstaller avisou que não encontrou o plugin opcional Qt `Qt.labs.assetdownloader` e o import opcional `tzdata`. Não há referência a eles na interface; a inspeção dos 32 QML obrigatórios e os checkpoints empacotados passaram.

## Jev, TV Box e memória

A skill TypeSafe/Jev foi usada somente no processo do agente. Na revisão final, Jev avaliou que as evidências sustentam a implementação (Noul 0,84) e que a dispensa de medição está descrita corretamente (Noul 0,95). A próxima verificação recomendada é reproduzir no TV Box o trecho HDR recém-gerado (Choice 0,94; confiança 0,91). O retorno final está em [jev-tvbox-queue-review-final.json](/D:/Pemara_editor/artifacts/tvbox_queue_20260929/jev-tvbox-queue-review-final.json). Nenhuma chave nem integração TypeSafe foi incluída no editor.

O usuário já confirmou que arquivos 480p convertidos anteriormente tocaram perfeitamente no TV Box. O trecho HDR recém-gerado ainda não foi reproduzido fisicamente, e a nova fila ainda não processou um vídeo de duração completa. **Memória: OK por dispensa expressa do usuário; nenhum valor foi medido ou inferido.**

O trecho de demonstração validado está em [6d08a58b4da94c53b2c45e50755542f7_proxy-playback-source-20s-854x480.mp4](/D:/Pemara_editor/artifacts/tvbox_queue_20260929/outputs-final/6d08a58b4da94c53b2c45e50755542f7_proxy-playback-source-20s-854x480.mp4). O manifesto de implantação, logs do bundle e relatórios FFprobe estão em `artifacts/tvbox_queue_20260929/`. Nenhum arquivo original do usuário foi removido e nenhum commit foi feito.
