# Versões salvas — acesso, restauração e validação nativa

Estado: fontes e candidata implementados, empacotados e validados no fluxo nativo descrito; gate integral encerrado com aprovação nos 382 fontes. O editor completo e F15 amplo continuam abertos.

O botão **Versões** na barra do projeto abre as revisões válidas, com nome, data e quantidade de clipes/mídias. A escolha passa por revisão e confirmação. O arquivo atual é preservado, byte a byte, na pasta `recovery` antes da substituição. A restauração usa uma revisão nova e reinicia desfazer/refazer. Os arquivos de mídia são mantidos.

A confirmação verifica a revisão atual e a identidade do backup escolhido. Mudança entre escolha e confirmação, backup inválido ou falha para preservar o original impedem a troca. As revisões são ordenadas numericamente e a nova revisão supera também os nomes de backups existentes mais recentes. Metadados com números não finitos são recusados.

A recarga inclui timeline, seleção, transporte, biblioteca, prévia e painéis. O teste QML reproduziu um defeito em que o arquivo era restaurado, mas a timeline do mesmo projeto mantinha a duração antiga. A correção usa os caminhos existentes de troca de projeto para atualizar os modelos. A janela nativa encontrou outro defeito: o botão tinha sido inserido no formulário de criação. O acesso foi movido para a barra e a regressão agora clica no botão visível.

## Provas

- 56 testes de núcleo passaram no primeiro gate; as três regressões posteriores para metadados não finitos falharam antes e passaram na rodada dos afetados.
- 369 IDs únicos em 23 módulos afetados, incluindo lentos, passaram sem falhas, erros ou ignorados em 148,9 s. Essa rodada precede a mudança de posição do botão.
- Após mover o botão, 66 testes de comandos/interface, formulários de projeto, QML e slots passaram. As contagens dessas rodadas não devem ser somadas como casos distintos.
- Ruff, compilação Python e diff dos arquivos alterados passaram. O diff global contém uma linha vazia preexistente em `tests/test_jev.py`, fora deste lote.
- Janela nativa dos fontes: acesso pela barra, exclusão do backup inválido da lista, revisão/cancelamento sem escrita, restauração r5→r9, cópia exata da edição r8, preservação de todos os campos da versão escolhida exceto revisão/data, mídia e backup inválido intactos, um clipe de 20 s, nova prévia, reprodução até o fim, exportação e reabertura.
- MP4 exportado pela interface: 854×480, 30 fps, H.264/yuv420p, AAC estéreo/48 kHz, 600 quadros e 20 s. Decodificação completa A/V sem erro, seis cores conferidas a 1 e 19 s com erro máximo quatro níveis, áudio de 440 Hz. A exportação adiciona `exports` e cria r10; a reabertura manteve seus bytes.
- Duas sessões nativas finais encerraram com código zero, sessão limpa e logs sem avisos/erros/exceções inesperadas. Doze capturas preservadas. A sessão inicial sem acesso ao botão é evidência de diagnóstico, não homologação.

## Revisão e gate integral

382 hashes congelados; dez arquivos diferem do backup anterior (nove modificados e um QML novo). O executável principal foi preservado. A candidata foi criada em `dist_release_candidate_20261002_saved_versions` em 309,9 s. Foram conferidos 140 módulos Python, 36 arquivos QML e a entrada efetivamente empacotados. SHA256: `70492cf7f14a657997b311011aef594c6edf0bc1fb58fbd3689ea78590f85a5d`.

O gate completo desta revisão foi iniciado uma única vez com dois workers e `loadscope`. Não usar a integral anterior de 2.690 aprovados/um ignorado como resultado desta nova revisão. Encerramento zero e XML conferidos: 2.726 IDs únicos, 2.725 aprovados, um ignorado (tradução local: Ollama sem qwen), zero falhas/erros, 2.373,5 s. Os 382 hashes permaneceram iguais. Quatro avisos de depreciação de dependências constam do log; não houve aprovação desse caso ignorado. O conteúdo do pacote e a janela da candidata passaram no escopo abaixo. Nenhuma promoção foi feita.

Perfis/corpus são privados e sintéticos. Este lote não comprova desempenho com vídeos longos 4K/HDR, todas as operações da timeline, todas as escalas/DPI nem a totalidade da recuperação F15. Não foi feita integração ou leitura de credenciais Jev/TypeSafe.

Relatórios: [revisão congelada](reports/VERSOES-UI-RAIZ-ESTADO-2026-10-02.json), [janela dos fontes](reports/VERSOES-UI-FONTES-NATIVO-2026-10-02.json), [MP4](reports/VERSOES-UI-EXPORT-NATIVO-2026-10-02.json), [candidata](reports/VERSOES-UI-CANDIDATA-2026-10-02.json), [gate integral](reports/VERSOES-UI-INTEGRAL-ESTADO-2026-10-02.json).

A validação da janela antes do empacotamento evitou repetir um build com o botão inacessível. Durante os ajustes foram usados testes direcionados e afetados; a suíte completa fica para o fechamento do lote.

## Candidata nativa

O EXE abriu com perfil privado Sem IA e confirmou lista válida, escolha/revisão da r5, restauração para r9, original r8 arquivado com bytes exatos, campos da r5 preservados exceto revisão/data, mídia e todos os backups anteriores intactos. A timeline recarregou um clipe de 20 s, a prévia foi reconstruída e a reprodução chegou ao fim. Após reinício, o projeto manteve seus bytes e a prévia foi reutilizada. Duas sessões encerraram com código zero, sessão limpa, nenhum processo da candidata restante e logs sem avisos/erros/exceções inesperadas. Oito capturas preservadas. Cancelamento e exportação 480p foram validados nos fontes idênticos, separadamente da sessão do EXE.

[Prova nativa da candidata](reports/VERSOES-UI-CANDIDATA-NATIVO-2026-10-02.json), [conteúdo do bundle](reports/VERSOES-UI-CANDIDATA-BUNDLE-2026-10-02.json).
