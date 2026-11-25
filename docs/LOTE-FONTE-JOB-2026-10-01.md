# Consulta assincrona do quadro da fonte

**Checkpoint de 02/10:** gate 26948 terminou: 708 casos individuais, zero falhas/erros/ignorados, log ate 100%, processo terminado e 366 hashes preservados. Somente deprecacoes Starlette/httpx/anyio no resumo. Qt root preservado na copia seguinte de amostragem por nivel; veja [lote atual](LOTE-AMOSTRAGEM-NIVEIS-2026-10-02.md). Referencias abaixo a 26948 vivo sao historicas. Integracao, pacote, janela fisica e Match Frame global continuam abertos.

Estado: implementacao isolada em `artifacts/composicao_herdada_20261001/source_job_stage`; nao integrada ao EXE da raiz. Este lote nao fecha o editor nem o Match Frame global.

## Comportamento implementado

`SourceFrameController` recebe a identidade de um clipe folha e seu tempo local de saida. Um worker consulta o indice de quadros observados da fonte original, sem usar proxy ou inventar PTS pelo FPS medio. Mantem um trabalho ativo e apenas o pedido pendente mais recente; o poll da thread principal publica progresso/resultado. Geracao, cancelamento, projeto, revisao e fingerprint da fonte impedem resultados antigos.

Timeline fornece o controller como propriedade QML e encaminha seus erros. A janela conecta o resultado ao player e cancela o trabalho ao fechar. Trocar projeto/editar e atualizar a timeline invalida tambem uma busca ja entregue ao decoder.

O player carrega a fonte, procura um milissegundo dentro do intervalo do quadro observado e so confirma depois de receber seu PTS. Pedidos indistinguiveis pela busca em milissegundos sao recusados com erro. O resultado usa `decodedFrameVerified`: entrega ao sink nao prova apresentacao pelo monitor. Fingerprints usam strings para preservar inteiros de 64 bits na passagem Qt/QML.

## Evidencias atuais

- Matriz V2: 16 testes, zero falhas/erros/ignorados. Worker, FFprobe, decoder e referencias de pixels reais; reverse, freeze, rampa, FPS fracionario, VFR, origem nao zero, pedidos sucessivos, projeto/revisao/fonte obsoletos, cancelamento de FFprobe e de carga do decoder, erro visivel e mudanca de contexto durante carga.
- QML: chamada pela propriedade/slot real na janela Main; captura de `programVideoOutput` comparada ao quadro do decoder, alpha 255, diferenca central RGB de no maximo 1, nenhum warning QML. Renderer offscreen/RHI/D3D11/basic; nao e homologacao da tela fisica. O teste usa subprocesso para nao alterar o backend Qt dos outros testes.
- Ruff e compilacao Python passaram na revisao atual.
- Regressao ampliada inicial: 469 casos, duas falhas por dependencia `engines` ausente na copia. Foram copiados 21 fontes Python identicos; replay atual passou 469 casos, zero falhas/erros/ignorados. Nao houve substituicao da sonda mpv por stub. Log inclui mensagens QML de propriedades nulas/indefinidas nos fixtures existentes; precisam ser rastreadas na revisao dos logs, sem confundir ausencia de falhas pytest com janela nova homologada.
- Diagnostico RHI/threaded anterior interrompido deliberadamente apos stack Python/nativo comprovar bloqueio na sincronizacao QtQuick antes do teste. Captura no backend software havia ficado transparente; esses resultados permanecem registrados sem aprovacao.
- Jev revisou apenas no processo do agente: separacao worker/Qt 0,97; sinal do decoder prova apresentacao 0,05; editor completo comprovado 0,02. Esse julgamento apoiou a correcao do nome do campo; nao substitui testes nem mede percentual de conclusao. Nenhuma chave/SDK acrescentada ao app.

Manifesto atual: [FONTE-JOB-ESTADO](reports/FONTE-JOB-ESTADO-2026-10-01.json), 366 fontes incluindo dependencias. Matriz: [XML](reports/FONTE-JOB-MATRIZ-V2-2026-10-01.xml). Capturas e resultado: `artifacts/composicao_herdada_20261001/source_job_native_v2/`. Revisao semantica: [Jev](reports/JEV-FONTE-JOB-2026-10-01.json).

Gate afetado lento atual: handle 26948, serial, 35 modulos incluindo todas as dependencias de indice/amostragem/vistas e novas ligacoes. Fontes congelados; nao reiniciar por timeout. Root integral 52674 terminou com **2.468 casos individuais aprovados**, zero falhas/erros e um skip de traducao local por Qwen ausente. A auditoria encontrou agregado JUnit inflado (2.561 contra 2.469 IDs reais); a contagem corrigida esta em [auditoria](reports/AUDITORIA-CONTAGENS-2026-10-01.json). Esse resultado pertence apenas a raiz freeze/cache14 antes dos tres reparos Qt abaixo, sem os modulos isolados.

Diagnostico independente na raiz rastreou os 183 avisos de propriedades nulas a teardown de `test_drop_timeline.py::test_o_qml_carrega_sem_avisos`. O teste apenas agendava a destruicao do engine e liberava controllers antes de executar essa destruicao. Candidato isolado passou 15 casos com zero desses avisos; correção aplicada somente ao teste da raiz, com backup e nova verificacao apos teardown. Outro aviso vinha de flag `enabled` indefinida no GradePanel com controller nulo: flags recebem agora booleano explicito e o teste passa a rejeitar tambem `Unable to assign`. **35 QML/fumaca e 78 afetados passaram na raiz atual**, nenhum aviso de propriedade nula/indefinida no trace dos 35. Sao tres arquivos alterados apos o integral, [hashes/evidencia](reports/QML-RAIZ-DELTA-ESTADO-2026-10-01.json). Ainda nao foram copiados aos 366 fontes congelados; preservar esses ajustes na integracao futura, sem sobrescrever por copias antigas. Nenhuma promocao do EXE.

Inspecao via Computer Use encontrou e capturou a janela real `Pemara Video Studio`, do executavel `dist_release_candidate_20261001_nested/PemaraVideoStudio.exe`, com projeto de fixture `Nested - janela fisica` e imagem visivel. Apenas restauramos a janela minimizada para leitura; nenhuma edicao no projeto. Essa candidata anterior nao comprova a interface fisica dos 366 fontes novos. A ferramenta de controle/captura esta disponivel para a homologacao futura.

## Requisitos ainda abertos

Fechar gates afetados rapidos/lentos e analisar logs. Implementar amostragem discreta em cada nivel aninhado e contribuintes ponderados antes de ligar Match Frame global/gestos completos. Integrar orçamento/limpeza do indice, corpus nativo longo/4K/HDR/60GB, controles herdados e todas as rotas de edicao/saida. Depois integrar fontes na raiz, suite integral da nova revisao, pacote e interface fisica. O teste de um quadro folha nao comprova esse contrato amplo.
