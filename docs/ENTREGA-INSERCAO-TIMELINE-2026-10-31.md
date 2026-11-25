# Entrega técnica — inserção e indicação do destino

EXE instalado `43792cc850e995ae6aa825295584cfe1306111ca0d9a233788c7c3c8daf7edbe`, 205973771 bytes. Base completa `D:\Pemara_editor\entrega\PemaraVideoStudio-2026-10-31-insercao`. Backup `D:\Pemara_editor\artifacts\release_asset-placement-20261031-r1\root_before`. Recibo `docs/reports/ENTREGA-INSERCAO-TIMELINE-2026-10-31.json`.

## Comportamento

A indicação de arrasto mostra início, duração e áudio vinculado quando a mídia realmente o contém. A posição efetiva vem da mesma preparação do núcleo que grava o clipe: colisões na mesma faixa de vídeo deslocam a inserção para o primeiro espaço disponível, sem apagar/ripple. A sondagem da posição não grava o projeto, não altera seleção nem cria histórico. Eventos de movimento e atualização da timeline renovam a indicação. O commit confere projeto e revisão, recusando um destino obsoleto. Faixa inexistente, travada ou de tipo incompatível recusa também na API, antes de salvar.

A Biblioteca permite editar a duração padrão das próximas imagens na sequência. O padrão é persistido e compartilhado com o Fonte ao abrir um arquivo; o ajuste específico de duração do Fonte continua disponível. Alterar o padrão e inserir são comandos independentes com desfazer/refazer. Imagens antigas não mudam de duração. Vídeos mantêm o áudio vinculado incorporado; a montagem A/V separada do Fonte continua como modo próprio.

A verificação da janela mínima também encontrou um callback de foco pendente que ainda dependia do contexto de um cartão destruído após favoritar. A referência agora vai diretamente para a função estável da biblioteca.

## Provas mínimas

16 casos finais, zero falhas/erros/skips, 16.48 s. Cobrem geometria QML efetiva, colisão, trava/tipo/faixa inexistente sem escrita, revisão/projeto obsoleto, duração válida/inválida, persistência, undo/redo, resolução de ID por três fontes e biblioteca utilizável em 1000×720. Fontes e testes iguais à árvore congelada de 522 arquivos. Compilação/Ruff, bundle por CodeType e QML/JS exatos.

Uma jornada curta no próprio EXE usou as funções QML de entrada e solto, inseriu vídeo de 2 s com áudio e indicou a segunda inserção em 2 s após colisão; comprovou um undo/redo e cursor/seleção conservados usando a rota real de navegação. Duração de imagem 1.2 s editada pelo controle da Biblioteca, refletida no Fonte, inserida e reaberta persistida. Prévia e exportação duráveis: 156 quadros/5.2 s/H.264/AAC, 120 quadros vermelhos e 36 azuis, 440 Hz/ganho unitário nos dois trechos de vídeo, FFprobe e decode completo. Originais, pacote, configurações e backup conferidos por SHA.

Negativos preservados em `artifacts/asset_placement_20261031`: core-r1 (undo não restaurava padrão), qml-r1 (tooltip de Label), viewport-r1 (callback de foco após destruição do cartão), source-r1 (harness deslocava somente cursor; a jornada final usa Main.irParaTempo para mover também o player). As correções e o ajuste do harness não aprovam as rodadas negativas.

F03.03 técnico entregue. A entrega do evento físico pelo Windows continua fora do ensaio (F02.01); não confundir função QML exercitada com arrasto nativo homologado. Sem tela/entradas nativas, microfone, áudio audível, integral, afetados amplos, corpus ou stress. Editor completo continua aberto.
