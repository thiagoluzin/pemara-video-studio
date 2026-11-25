# Origem temporal da composicao herdada — em validacao

**Encerramento desta revisao:** gate lento 22204 passou 1252 testes sem falhas/erros/ignorados em 1730,4 s; resultado/hashes registrados antes da alteracao seguinte. Reparo decimal aplicado depois, com tres testes QML offscreen aprovados na raiz. Mapa compartilhado/ponte de trim da revisao seguinte estao em validacao em [LOTE-MAPA-TEMPORAL-2026-10-01.md](LOTE-MAPA-TEMPORAL-2026-10-01.md). Os relatos de gate vivo/reparo apenas isolado abaixo sao historicos; nao transferir a prova deste gate para fontes posteriores.

Estado: fontes/cache v13 aplicados ao projeto, regressao da raiz em execucao, sem candidata nova/EXE promovido. O editor completo e o contrato temporal amplo de Achatar permanecem abertos.

## Problema e comportamento instalado

Excluir o primeiro membro alterava a origem inferida pelo menor inicio atual. A imagem permanecia identica, mas a automacao de volume do pai reiniciava: ensaio de 70 quadros tinha erro PCM RMS 0,027002 e nivel de 0,508802 da referencia. Reproducao preservada em `reports/COMPOSICAO-HERDADA-ORIGEM-REPRODUCAO-2026-10-01.json`.

`timelineOrigin` agora pertence ao grupo desde Achatar, independente de exclusao, trim ou movimento individual do primeiro membro. A copia de render continua usando os membros atuais; nenhum snapshot de clipes se tornou fonte escondida. Projetos antigos sem origem recebem a origem correspondente ao resultado ja salvo, apenas na copia carregada; a proxima gravacao a persiste. Nao e possivel recuperar automaticamente uma origem historica ja perdida.

O Inspector ganhou Inicio do conjunto. O comando desloca todos os membros e a origem numa unica revisao, com travas e undo/redo. Deslocamentos coletivos por ripple/insert/reordenacao e encurtamento de filha tambem transportam a origem quando todos os membros acompanham o mesmo delta. Captura transitoria de posicoes e retirada antes de salvar e nunca alimenta o render.

Quando ripple leva a origem antes do inicio da timeline, `sourceOffset` conserva a parte removida do relogio da filha; o recorte e a fase da automacao do pai acompanham essa janela. Mover esse conjunto depois conserva o offset. Patches de volume/efeitos/movimento so alteram campos solicitados, evitando recortar novamente keyframes que ja foram projetados para o render. Cache v13 impede reaproveitar resultados das regras anteriores.

## Validacao e revisoes

O gate v12 anterior terminou com codigo 0: 1219 testes, zero falhas/erros/ignorados, 1583,7 s no runner. Hashes conferidos antes da aplicacao em `reports/COMPOSICAO-HERDADA-EM-VALIDACAO-2026-10-01.json`. Nao usar esse resultado como gate dos fontes v13.

O reparo foi preparado numa copia isolada de fontes/recursos, sem copiar dados/credenciais/binarios. Primeira prova QML dessa copia falhou por falta de `qmldir` no preparo; o replay com esse recurso passou. Ensaios isolados: 139 testes de modelo/grafo/dependencias/slots/QML passaram; teclado no novo SpinBox moveu o grupo e undo/redo restaurou a origem. A janela e offscreen; fonte tipografica/controle fisico continuam pendentes.

Referencia independente FFV1/PCM passou em sete estados: excluir primeiro, mover, undo, redo, ripple externo, ripple cruzando zero e mover depois desse recorte. Export/preview conservaram respectivamente 70/110/70/110/90/50/90 quadros, com erro RGB e PCM zero nos ensaios isolados registrados em `artifacts/composicao_herdada_20261001/origin_isolated_ripple/`. Sao cenarios curtos SDR/CFR, nao prova de todo retiming/HDR/audio.

A aplicacao recusaria fontes da raiz divergentes do snapshot inicial; conferiu todos os doze arquivos e preservou backup/diff em `artifacts/composicao_herdada_20261001/origin_parent/` e `origin_fix.patch`. Ruff/compilacao passaram na raiz. Comparacao real e regressao rapida estao sendo repetidas na raiz; resultado e handles autoritativos em `reports/COMPOSICAO-ORIGEM-EM-VALIDACAO-2026-10-01.json`. Nenhum processo antigo deve ser reiniciado apenas porque a observacao expirou.

## Limites que permanecem no escopo

O reparo decimal isolado foi ampliado para teclado real em `pt_BR`/`en_US`: tres testes com compilacao QML passaram em `reports/COMPOSICAO-ORIGEM-ENTRADA-QML-LOCALES-2026-10-01.xml`. Unidade fica fora do campo; limite e 86400 s, coerente com o modelo. Essa prova ainda nao e da raiz ou da janela fisica.

Na raiz, gate rapido encerrou com 736 testes sem falhas/erros/ignorados e a matriz real de sete estados passou, com erro RGB/PCM zero. Gate lento 22204 permanece em execucao nos fontes congelados. Ensaio adicional por digitacao encontrou IntValidator rejeitando separador decimal no novo controle: 1,2 virava 1200 s. Reparo com DoubleValidator/unidade separada e dois testes QML passou na copia isolada; ainda nao aplicado. Encerrar/registrar o mesmo gate antes de aplicar `apply_origin_decimal.py`, entao repetir os testes de interface na raiz. Este limite nao e ocultado pelo teste anterior de incremento por seta.

Recorte dentro do fade, reverse/ramp/freeze gerais ao Achatar ainda usam a projecao legada. Gestos individuais antes da origem, fase de efeitos temporais de audio ao recortar, contextos internos de grupos e transferencias precisam de mapeamento/controle completos e ampliacao das provas. Settings/faixas/mix/automacao herdados ainda nao tem toda a edicao visivel exigida. Gate afetado lento da revisao atual, matriz completa, executavel novo, interface fisica, logs/erros/cancelamento/migracao e corpus longo/4K continuam pendentes. Seguir `PLANO-TEMPO-COMPOSICAO-HERDADA-2026-10-01.md` e o plano de conclusao completo, sem encerrar pela fronteira parcial validada.
