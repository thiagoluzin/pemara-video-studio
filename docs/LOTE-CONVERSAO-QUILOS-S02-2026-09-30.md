# Conversão de Quilos Mortais — temporada 2 — 30/09/2026

A fila TV Box do Pemara Video Studio converteu os oito episódios da pasta `D:\Perfil_PEMARA\Downloads\Quilos.Mortais.S02.1080p.DSCP.WEB-DL.AAC.H264-C76` para MP4 854×480, H.264 Constrained Baseline, yuv420p SDR BT.709, até 30 fps. Cada arquivo mantém as faixas AAC-LC estéreo de 48 kHz em português (`por`) e inglês (`eng`).

As oito saídas totalizam 2.984.108.960 bytes, contra 14.252.540.858 bytes das fontes: redução de 79,1%, aproximadamente 11,27 GB. Cada MP4 passou por FFprobe, validação de perfil e idiomas e decodificação integral antes da publicação. O manifesto registra duração, tamanho, perfil e estado de validação por episódio.

Após todas as saídas passarem, os oito MKVs de origem foram removidos para liberar espaço, conforme autorização anterior do usuário. A cópia temporária do projeto usada para importar e testar a fila também foi removida. A pasta final contém apenas os oito MP4s; não restou arquivo parcial.

## Implantação e testes

- O teste afetado com `--lentos` passou em oito módulos, incluindo conversão sintética com duas faixas e idiomas, compilação QML e verificação dos slots. Ruff e `py_compile` passaram.
- O novo build passou por smoke, checkpoint de importação/edição/split/exportação/reprodução e inspeção do bundle: os 32 QML do editor estão presentes, as strings da fila bilíngue entraram no executável e não há chave ou integração TypeSafe no pacote.
- O executável instalado [PemaraVideoStudio.exe](/D:/Pemara_editor/PemaraVideoStudio.exe) tem SHA-256 `AB71F5BAB50889EAAF11F20D91741036E3E7EFFF2B32B14B33D6961FCB9285AF`. A versão imediatamente anterior foi preservada em [PemaraVideoStudio.previous-8019CDC0.exe](/D:/Pemara_editor/artifacts/quilos_mortais_s02_20260930/PemaraVideoStudio.previous-8019CDC0.exe).
- A fila foi executada através do `EditorSuite` do próprio editor. O controle nativo da janela não estava exposto nesta sessão, então não houve navegação manual visual pela interface. O teste do build cobriu compilação da interface e o checkpoint reproduziu o MP4 de teste pelo player do aplicativo.
- A reprodução física destes oito arquivos no TV Box ainda depende do aparelho. O usuário já havia confirmado que conversões 480p anteriores funcionaram no mesmo TV Box.

O relatório completo está em [conversion-report.json](/D:/Pemara_editor/artifacts/quilos_mortais_s02_20260930/conversion-report.json), o registro da promoção está em [promotion.json](/D:/Pemara_editor/artifacts/quilos_mortais_s02_20260930/promotion.json) e as saídas estão em `D:\Perfil_PEMARA\Downloads\Quilos.Mortais.S02.TVBox-480p`.
