# Importacao local sem teto artificial de tamanho

O teste real dos episodios My 600-lb Life revelou que a importacao desktop
herdava o limite de 2 GiB dos uploads. A biblioteca rejeitava varios originais.

## Correcao

- `AssetsMixin.add_local_file` usa copia local sem limite de tamanho.
- Copia em blocos de 1 MiB, arquivo temporario e renomeacao atomica.
- Verifica espaco livre no disco do projeto antes de copiar.
- Se o disco encher durante a copia, remove o parcial e retorna mensagem clara.
- Originais, sondagem FFprobe, validacoes de midia e importacao assincrona permanecem.
- `max_upload_bytes` continua aplicavel aos uploads HTTP, sem limitar arquivos locais.

Um arquivo de 60 GB precisa de espaco para a copia no disco do projeto, mas nao
de 60 GB de RAM. Nao foi feita uma copia fisica de 60 GB nesta validacao.

## Evidencias

- Compilacao Python e Ruff aprovados.
- 77 testes afetados com `--lentos --serial` aprovados, incluindo QML e slots.
- Um teste H.265 falhou na rodada paralela; passou isoladamente e na rodada serial completa.
- Testes de regressao: midia real acima do limite configurado de upload,
  falta de espaco antes e durante a copia, limpeza de parcial e tamanho de 60 GiB
  na verificacao de espaco (metadados simulados, sem gravar 60 GiB).
- Originais reais de 2,73 GB e 2,58 GB importados pelo pipeline corrigido.
- Executavel recompilado e instalado em `D:\Pemara_editor\PemaraVideoStudio.exe`.
- Inspecao do bundle confirmou `_copy_local_file` e `INSUFFICIENT_DISK_SPACE`.
- Checkpoint do executavel: importar, timeline, split, volume, reabrir, exportar e reproduzir: `ok: true`.
- Pela interface do executavel instalado: original S13E02 de **2.998.763.386 bytes**
  importado, listado em 1920x1080 / 5228,9 s, reproduzido e navegado ate cerca de 45 minutos.
- Nenhum novo erro no log `pvs.log` durante essa verificacao.
- Projeto temporario da verificacao removido depois de fechar o aplicativo;
  registro salvo em `artifacts/tvbox_20260927/ui-validation-project.json`.

Os registros, checkpoint e backup do executavel anterior ficam em
`artifacts/tvbox_20260927/`. Alteracoes preexistentes do working tree foram preservadas.

## Validacao adicional: arquivo real de 22 GB

- Fonte: Mortal Kombat II, MKV de **22.043.981.963 bytes**, 3840x1606,
  HEVC Main 10, BT.2020/PQ, Dolby Vision perfil 8, audio portugues 5.1.
- Importacao completa pelo nucleo padrao, sem aumentar `max_upload_bytes`.
  Copia com o mesmo tamanho e oito faixas de 1 MiB comparadas com o original.
  Memoria observada durante a copia: aproximadamente 79 MB (nao e uma medida
  do pico total do editor nem da exportacao).
- Trecho 4K importado e reproduzido na interface do executavel instalado;
  previa SDR composta e playhead avancando de 0 a 9,9 segundos.
- Filme inteiro exportado pelo ExportController, com o tone mapping HDR -> SDR
  existente. Exportacao de imagem: 2103 segundos. Finalizacao externa do audio
  original para AAC estereo, preservando o video exportado por stream copy.
- Primeira verificacao integral detectou referencia QuickTime de capitulos
  invalida na finalizacao. Remultiplexacao sem capitulos corrigiu a estrutura;
  nova decodificacao integral com `-xerror` passou, com log vazio.
- Resultado: **633.776.561 bytes**, reducao de **97,12%**; H.264 Main nivel 3.0,
  854x480, 23,976 fps, yuv420p/Rec.709, AAC LC portugues estereo.
- Cor e enquadramento inspecionados em 600, 3400 e 6100 segundos.
- Audio comparado em 60, 3484,176 e 6923,352 segundos: deslocamento de 0 ms
  nas tres amostras; correlacoes 0,99948, 0,99912 e 0,99696.
- O original tem aproximadamente 27 segundos de audio apos o fim da imagem;
  os finais de ambas as faixas foram preservados.
- Legendas portuguesas forcada e completa extraidas. Original preservado;
  copia importada e render intermediario removidos, liberando 22.676.767.988 bytes.
- Entrega: `E:/TVBOX-480p-PT/Mortal.Kombat.II.2026.480p.SDR.PT.mp4`.
- Evidencias e scripts: `artifacts/mortal_20260927/`, especialmente
  `import-proof.json`, `report.json`, `audio_checks.json` e `decode-fixed.log`.
- Retorno do usuario em 29/09/2026: os arquivos convertidos para 480p foram
  reproduzidos perfeitamente em seu TV Box, descrito como fraco. Marca/modelo
  e memoria nao foram registrados; o relato confirma a reproducao desses
  arquivos, sem medir RAM nem validar a cota global de cache implantada depois.
