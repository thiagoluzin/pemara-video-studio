# Transporte do monitor Fonte — 03/10/2026

**Checkpoint posterior de 03/10 — transporte do Fonte:** revisão final V3, **35 direcionados e 210 regressões afetadas com lentos aprovados**, zero falhas/erros/ignorados, nos mesmos 404 fontes congelados. Espaço/K controlam o Fonte mesmo sem clipes; EOF permite Out/reinício; alternância conserva marcas/posição e pausa o monitor oculto. A regressão do Espaço no Programa agora usa a janela QML, decoder, sink efetivamente adotado e avanço real do playhead. Gates reprovados V1/V2 permanecem preservados: literal estático obsoleto e leitura do sink privado substituído pelo QML, respectivamente. Montagem anterior (403 fontes): 711 afetados, integral 2.866 aprovados/um ignorado por Ollama sem Qwen, build/bundle e smoke/checkpoint do EXE aprovados; export do trecho após undo/redo confirmou dez quadros azuis/1 s/480p e áudio 880 Hz. **O pacote/integral dos 403 não incluem as correções posteriores.** Próxima frente: religação/remoção/proxy no MediaPlayer independente do Fonte. Raiz e EXE principal preservados; janela Windows, integração, promoção e conclusão do editor pendentes. [Lote e provas](LOTE-FONTE-TRANSPORTE-2026-10-03.md).

## Comportamento comprovado

Baseline conservado: cinco falhas em cinco cenários reais. Espaço iniciava o Programa; timeline vazia impedia reproduzir o Fonte; K pausava somente o Programa; EOF desabilitava In/Out/reprodução; passo de frame movia o Programa quando o Fonte estava ativo.

Agora o comando Reproduzir/Pausar e K usam o MediaPlayer do Fonte. A disponibilidade considera se a fonte foi carregada, sem exigir clipes na timeline. EOF conta como mídia carregada; a reprodução reinicia explicitamente em zero. Os demais comandos de transporte continuam funcionais no Programa e ficam indisponíveis no Fonte, com motivo visível nas ações. Não foi implementado nem anunciado reverse/shuttle ou passo exato por quadro no Fonte.

Os cinco cenários passaram no foco; 34 direcionados incluem esses cinco, todos os 29 da montagem, QML e slots. Confirmados estado do decoder, posição, playhead, arquivo do projeto inalterado, pausas dos dois monitores, marcas e seleção da origem após alternar.

## Evidências

- [Baseline com cinco falhas](reports/FONTE-TRANSPORTE-BASELINE-2026-10-03.xml).
- [34 direcionados](reports/FONTE-TRANSPORTE-DIRECTED-ESTADO-2026-10-03.json).
- [404 fontes e quatro diferenças](reports/FONTE-TRANSPORTE-FONTES-ESTADO-2026-10-03.json).
- [Afetados do transporte](reports/FONTE-TRANSPORTE-AFFECTED-ESTADO-2026-10-03.json).
- [Exportação da montagem: 10 quadros azuis/880 Hz](reports/FONTE-MONTAGEM-EXPORT-V2-2026-10-03.json).
- [Candidata anterior de 403 fontes](reports/FONTE-MONTAGEM-CANDIDATA-CLI-2026-10-03.json).
- [Integral anterior de 403 fontes](reports/FONTE-MONTAGEM-INTEGRAL-ESTADO-2026-10-03.json).

A primeira geração da mídia sintética falhou no filtro FFmpeg antes de criar o projeto; faltavam aspas internas na expressão de áudio. Esse relatório permanece preservado. A geração corrigida em perfil novo produziu origem com quatro cores/tons distintos e comprovou o intervalo de 1 a 2 s após desfazer/refazer. Nenhum fonte do editor mudou para corrigir a fixture. Um teste externo adicional confirmou I após escolher o destino sem exigir clique adicional de foco; seu XML foi preservado.

## Próximo lote e limites

Continuar pela manutenção do Fonte quando o asset muda: religação/remoção/proxy/stream de áudio precisam ser exercitados no MediaPlayer independente, não inferidos dos testes do PlayerController. Depois consolidar a revisão final, executar uma integral/pacote do lote e validar o runtime pertinente. Transporte exato por quadro/reverse, áudio vinculado, imagem com duração editável e Multicam permanecem no plano.

A janela física Windows não foi operada: o Esc anterior conserva a interrupção de Computer Use. Seguem pendentes sua homologação e a integração/promoção. Nenhuma caixa ampla foi fechada. Processos deste lote têm limites anteriores às 05:00; o runner encerra apenas seus próprios descendentes em caso de timeout.

## Fechamento da revisão V3

V1 preservada: 206 casos/205 aprovados/uma falha no teste que comparava o texto da antiga rota de Espaço. V2 substituiu essa comparação por reprodução real no Programa; seu novo teste consultava _sink, que o QML já havia substituído. V3 mudou somente essa consulta para videoSink, sem alterar produção nem relaxar os requisitos de decoder/quadros/playhead. 35 direcionados passaram em 51,2 s; os afetados da diferença de teste passaram (81/81). A regressão conjunta de todos os módulos do transporte e montagem mais Player passou 210/210 em 194,0 s, 18 módulos, dois workers/loadscope.

- [Manifesto V3](reports/FONTE-TRANSPORTE-V3-FONTES-ESTADO-2026-10-03.json).
- [35 direcionados](reports/FONTE-TRANSPORTE-V3-DIRECTED-ESTADO-2026-10-03.json).
- [210 afetados com lentos](reports/FONTE-TRANSPORTE-V3-REGRESSAO-AFFECTED-ESTADO-2026-10-03.json).

Esta revisão ainda não tem integral própria nem pacote; a candidata anterior pertence aos 403 fontes. Nenhuma promoção ou validação nativa foi realizada.
