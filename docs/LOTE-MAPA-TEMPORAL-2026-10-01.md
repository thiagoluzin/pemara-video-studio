# Mapa temporal compartilhado — em implementacao

**Gate lento desta raiz encerrado:** 57018 passou 668 testes, zero falhas/erros/ignorados, 1647,2 s. Hashes conferidos em `COMPOSICAO-MAPA-EM-VALIDACAO-2026-10-01.json`. Integral 65778 em execucao, 330 fontes congelados; resultado/handle em `COMPOSICAO-MAPA-INTEGRAL-ESTADO-2026-10-01.json`. Nova projecao/contexto de Achatar somente isolado em [LOTE-VISTAS-COMPOSICAO-2026-10-01.md](LOTE-VISTAS-COMPOSICAO-2026-10-01.md), sem alterar os fontes desta raiz. Registros abaixo de 57018 vivo sao historicos.

**Resultados atuais registrados:** raiz passou 575 afetados rapidos (147,736 s), 3 QML (11,255 s) e 19 mapa/midia, sem falhas/erros/ignorados. O ensaio real produziu 34 arquivos validados, preservados em `artifacts/composicao_herdada_20261001/map_trim_root/` com `media_validation.json`; replica os criterios de quadros/cores/audio/duracao/FFprobe do ensaio isolado. Sessoes 49930/50770/55208 sao terminais; gate afetado lento **57018** confirmado vivo, nos mesmos hashes congelados. `reports/COMPOSICAO-MAPA-EM-VALIDACAO-2026-10-01.json` e o registro da revisao atual. Nao reexecutar os recorders historicos de origem/cache v13 depois dessa alteracao. Nenhuma candidata nova; contrato amplo de Achatar/editor continua aberto.

**Estado atual da raiz:** gate anterior 22204 passou 1252 testes com zero falhas/erros/ignorados e foi registrado antes das alteracoes. Mapa/ponte de trim e reparo decimal aplicados com hashes/backup/diff; Ruff/compilacao passaram. Tres testes QML offscreen da raiz passaram (pt_BR/en_US e compilacao); afetados rapidos 50770 e mapa/midia 55208 em execucao. Estado atual em `reports/COMPOSICAO-MAPA-EM-VALIDACAO-2026-10-01.json`. A preparacao isolada descrita abaixo e evidencia complementar; nenhuma candidata nova, nenhum aceite fisico ou fechamento do contrato amplo.

O contrato completo de Achatar e o editor permanecem abertos. Este lote implementa a base matematica da etapa 2 de `PLANO-TEMPO-COMPOSICAO-HERDADA-2026-10-01.md`, preparada na copia isolada `artifacts/composicao_herdada_20261001/origin_stage/` enquanto o gate anterior da raiz encerra. Nao e uma candidata instalada.

`ClipTimeMap` descreve fonte/saida por segmentos da mesma rampa por degraus utilizada no renderer. Recorte, reverso e extensao de handles usam uma integracao unica; pontos da rampa apos a janela atual continuam valendo numa extensao. A inversa distingue bordas de segmentos e rejeita instantes fora da janela, sem transforma-los silenciosamente em quadro zero. O mapa conserva segundos sem quantizacao adiantada; as bordas fracionarias 30000/1001 sao exercitadas.

O intervalo da amostra congelada pertence aos contribuintes do quadro; nao oferece uma inversa unica arbitraria. `compose_segments` combina saida do pai, posicao na filha e fonte original, preservando intervalos/gaps e a direcao depois de reversos sucessivos. O chamador deve manter a identidade do membro vivo: o resultado e uma vista, nunca uma lista substituta de clipes escondidos.

O calculo existente de trim na copia isolada usa o mapa para os tempos de fonte. A integracao da projecao editavel completa e do renderer de Achatar continua pendente; especialmente fades devem ser compostos antes da janela/retiming do pai. O caminho legado de Achatar com crop/reverse/ramp/freeze ainda nao foi substituido.

Evidencias isoladas:

- 293 testes existentes de modelo/trim/curvas/sequencias passaram. Nesse comando o novo modulo estava fora da lista rapida; nao e prova dos testes novos.
- O replay com o modulo puro incluido e testes lentos habilitados passou 19 testes: 18 de mapa e um ensaio de midia. O primeiro comando de midia tinha ignorado os testes pelo gate de lentos e foi preservado como tentativa sem aceite.
- Ensaio de midia comparou 34 arquivos reais de export/preview em trim direto/aninhado, forward/reverse com rampa, undo/redo e extensao de freeze. Todos os quadros previstos, silencio da rampa/freeze, duracao A/V e FFprobe passaram. Midias e JSON: `artifacts/composicao_herdada_20261001/map_trim_isolated/`.
- Gate afetado rapido isolado encerrou com codigo zero; contagem/hashes em `reports/COMPOSICAO-MAPA-ISOLADO-ESTADO-2026-10-01.json`. Ha diagnosticos QML de fixtures antigas com controllers nulos; nao equivale a homologacao visual sem avisos.

Antes de aplicar: confirmar o encerramento do mesmo gate 22204, registrar seus hashes e resultado, conferir fontes/novos arquivos da raiz e a copia isolada. `apply_map_stage.py` exige esses resultados e preserva backup/diff. Depois, compilar e repetir os gates/provas aplicaveis na raiz. Nao promover o EXE nem fechar o recurso por estas provas parciais.
