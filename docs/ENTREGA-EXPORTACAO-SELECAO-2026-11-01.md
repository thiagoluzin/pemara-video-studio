# Seleção na fila de exportação —01/11/2026

EXE instalado SHA-256 `6b28fc15780cf815e64d63fcd146311c8176e1aef78ac6a8ed6da159087bf065`, 206372492 bytes. Base `entrega/PemaraVideoStudio-2026-11-01-exportacao-selecao`; backup `D:\Pemara_editor\artifacts\release_selection-export-20261101-r1\root_before`. Inclui correções anteriores e mantém configurações/originais.

Diálogo agora oferece clipes selecionados, pela mesma fila de sequência/In-Out: opções de geometria/FPS/compressão/container/legendas, progresso e cancelamento, proteção de destino e publicação. Seleção/In-Out são excludentes. Seleção vazia/obsoleta recusa sem exportar sequência inteira. IDs são capturados no envio, não mudam com seleção posterior. UI orienta selecionar áudio/legendas desejados. Modo reseta ao trocar projeto.

Snapshot mantém posições/relógios/curvas/composições originais, filtra clipes e recorta resultado entre primeiro/último; intervalos permanecem, arquivo começa em0. Estimativa usa duração da seleção. Resultado registra scope e IDs. Projeto original não movido; histórico/API síncrona antiga não alterados.

Nove focados congelados (sete novos/dois regressões), compilação/Ruff/bundle em601fontes/532Python passaram. Seleção real3–7s, dois clipes e2s vazios:120quadros/4s/480p, vermelho/preto/vermelho, áudio660Hz/silêncio medido; clips/região originais iguais. In-Out3,2–3,8s:18quadros/0,6s. QML real click() ativa seleção e Exportar envia IDs à fila; snapshot não segue nova seleção. Recusas de IDs/contexto e preservação de arquivo concorrente conferidas. Próprio EXE checkpoint/export480p/60quadros/2s/H264/AAC/FFprobe/decode passou; não segunda jornada de seleção no EXE.

NegativoR2: toggle() programático não emite ação de usuário toggled, teste foi corrigido para click()Qt sem tela/entrada nativa; casoR3 e nove congelados passaram sem novo delta de produto. Conservar resultado original, não atribuir a falha a render ou produto.

F13.01 parcial: estes caminhos comuns entregues; matriz de legenda/áudio/opções e seleções com composição/transições avançadas não aprovada por esta amostra. Sem tela/entradas/microfone/som/integral/afetados amplos/corpus/stress. Editor completo e voz continuam abertos.
