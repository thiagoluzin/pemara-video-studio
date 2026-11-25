# Ferramentas de mídia ausentes — diagnóstico e orientação

Estado: oito arquivos incorporados com backup após fechar a integral das versões salvas. Validação afetada da raiz, empacotamento e janela do novo EXE aprovados no cenário descrito. O critério específico de dependências de F01 está homologado; F01 completo, F15 amplo e editor completo permanecem abertos.

A candidata anterior abriu com FFmpeg/FFprobe ausentes sem explicar a dependência. O cenário foi reproduzido em um perfil privado, restringindo somente o PATH do processo filho. Os binários instalados e o PATH global foram preservados.

O editor agora verifica os dois executáveis por `-version`, sem bloquear o Qt, com limite de tempo e encerramento das sondas ao fechar. Executáveis errados ou sem resposta são tratados como indisponíveis. O aviso informa quais ferramentas faltam; **Como resolver** abre instruções para obtê-las, configurar o PATH e verificar novamente. O diálogo não instala ferramentas nem altera o sistema. A origem indicada é o [site oficial do FFmpeg](https://ffmpeg.org/download.html), que mantém links para distribuições Windows.

305 IDs únicos de testes afetados, incluindo lentos, passaram na cópia isolada em 135,6 s, sem falhas, erros ou ignorados. Cobrem ferramentas ausentes, executável errado, versões reais, repetição, timeout, encerramento das sondas, interface e regressões dos módulos afetados. Ruff passou. Um teste inicialmente usava um limite de 150 ms para iniciar Python; passou a usar os mesmos três segundos de produção para distinguir executável inválido de timeout. O caso de timeout continua usando um processo real que não responde.

Na janela dos fontes sem ferramentas: aviso, ajuda e repetição confirmados; abertura do projeto personalizado 1000×750/29,97 e criação de um projeto 1920×1080/30 funcionaram. O projeto anterior manteve seus bytes. Com as ferramentas instaladas, o aviso não apareceu e o projeto personalizado abriu normalmente. Os dois processos encerraram com código zero, sessões limpas e logs sem avisos/erros/exceções inesperadas. Sete capturas de validação preservadas. A tentativa de redimensionar a janela não funcionou; não é prova de tamanho mínimo ou DPI.

Os fontes de produto nos dois ensaios são idênticos aos incorporados. A cópia isolada inteira foi conferida por hash antes da integração; a raiz anterior também foi conferida contra os 382 hashes da integral encerrada. Os cinco arquivos existentes foram preservados em `artifacts/composicao_herdada_20261001/root_before_media_dependencies`; três arquivos são novos. Nenhuma credencial ou API Jev/TypeSafe foi usada nesta verificação determinística.

Esta prova não aprova todos os caminhos de erro de importação/exportação, indisponibilidade durante uma operação, distribuição em máquina limpa, escalas de tela ou a release completa. A integral anterior pertence à revisão anterior de 382 fontes, não à nova de 385.

Relatórios: [afetados isolados](reports/DEPENDENCIAS-ISOLADO-AFETADOS-ESTADO-2026-10-02.json), [ensaios nativos dos fontes](reports/DEPENDENCIAS-FONTES-NATIVO-2026-10-02.json), [estado da integração](reports/DEPENDENCIAS-RAIZ-ESTADO-2026-10-02.json).

## Raiz e candidata

Na raiz passaram 305 IDs únicos afetados com lentos em 122,8 s, sem falhas, erros ou ignorados. Compilação Python e diff dos arquivos alterados passaram. A candidata `dist_release_candidate_20261002_media_dependencies/PemaraVideoStudio.exe` compilou em 164,2 s. SHA256: `c1e7bad802a6f85542cce548c2df26681d8ec5bc72c2a58ba897896be9790926`. O conferidor comparou todo o bytecode dos 121 módulos efetivamente presentes, todos os 37 QML e a entrada; quatro fontes não importados foram inventariados, sem aprovação implícita.

Duas sessões da candidata confirmaram aviso/ajuda/repetição, abertura personalizada e criação Full HD sem ferramentas, além de ausência de aviso indevido e abertura normal quando presentes. Originais conferidos por hash, saídas zero, sessões limpas e nenhum processo desse EXE restante. Sete capturas preservadas. O log da sessão sem ferramentas registrou dois avisos `Qt: qt.qpa.mime: Retrying to obtain clipboard.` durante a digitação do nome; não houve erros/exceções inesperadas nem falha funcional observada. A sessão com ferramentas não teve avisos. Esses avisos permanecem registrados, não foram ocultados.

O executável principal permanece na revisão anterior. A integral dos novos 385 fontes será agrupada com o próximo lote; o resultado de 2.725 aprovados/um ignorado pertence aos 382 fontes de versões salvas.

[Conteúdo do pacote](reports/DEPENDENCIAS-CANDIDATA-BUNDLE-2026-10-02.json), [janela da candidata](reports/DEPENDENCIAS-CANDIDATA-NATIVO-2026-10-02.json), [processos após fechamento](reports/DEPENDENCIAS-CANDIDATA-PROCESSOS-2026-10-02.json).

Próximo lote: atualizar nomes em Recentes ao renomear, implementar duplicação de projeto e validar abertura/exclusão/cancelamento juntos, antes de novo pacote/integral. [Defeito reproduzido](reports/PROJETOS-RECENTES-BASELINE-2026-10-02.json).
