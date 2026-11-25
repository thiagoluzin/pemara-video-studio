# Sequencias aninhadas — recorte e integracao

Estado: validacao fisica parcial. O editor completo permanece em desenvolvimento. Candidata, checkpoint e suite completa conferidos; gestos fisicos restantes e composicao como grupo continuam pendentes. EXE principal preservado.

## Implementacao

- Recorte preserva sourceStart/sourceEnd na timeline da filha. Aninhar usa a duracao de saida dos filhos, incluindo velocidade/rampa.
- Expandir e achatar intersectam a janela visivel, preservam fontes e compoem retiming. IDs da expansao sao deterministas para cache.
- Split usa recorte temporal compartilhado, incluindo reverso/rampa. Renderer aplica reverso antes da rampa, conforme tempo de saida. Curvas sao subdivididas preservando controles da cubica, inclusive tangente de entrada no ultimo ponto.
- Split nao reativa audio de rampa variavel anteriormente silenciado pelo renderer.
- Timeline mostra duracao de saida para rampa/congelamento e expoe Aninhar/Achatar. Lista de sequencias acompanha edicao e undo/redo.
- Historico guarda sequencias filhas completas; restauracao revalida clipes/referencias/profundidade antes de salvar. Achatar conserva filha ainda referenciada.

## Evidencias

As tres reproducoes originais passaram com a mesma midia real: crop 0,5–1,5; split 0–1 e 1–2; filho a 2x produz pai de 1 s. [Resultado](reports/NESTED-CORRECOES-2026-10-01.json). O relatorio de falhas anterior foi preservado.

Ensaio verificou 28 arquivos (14 estados, cada um com preview/export): crop, split, undo, redo e flatten em ordem normal/reversa a 2x; crop/split com rampa em ambas as ordens. Todos os quadros foram comparados com a ordem conhecida de quatro cores; FFT confirmou quatro tons nos casos com audio; FFprobe confirmou dimensoes/duracao/sincronia; split de rampa preservou silencio. Fixture 4 s, 320x240/20; nao demonstra projetos longos. [JUnit](reports/NESTED-MIDIA-2026-10-01.xml), [dados](../artifacts/nested_20261001/media_final/media_validation.json).

Afetados temporais lentos: 1077 testes, zero falhas/erros/ignorados, 383,7 s no runner, antes da integracao de botoes/historico. Integracao: 665 testes, zero falhas/erros/ignorados, 153,4 s; as ultimas mudancas de projecao passaram nos dois testes direcionados. [Gates parciais](reports/NESTED-GATES-PARCIAIS-2026-10-01.json). Esses resultados nao substituem o gate integral final.

Teste QML com cliques passou em aninhar/achatar/selecao/lista e undo/redo que recria a filha removida. Ruff e compilacao Python passaram. Harnesses antigos emitem avisos QML no teardown; a sessao fisica ainda precisa ser inspecionada.

## Pendencias

- Candidata `dist_release_candidate_20261001_nested/PemaraVideoStudio.exe`: 14 modulos e 34 QML conferidos contra os fontes; checkpoint importou, editou, reabriu, exportou e reproduziu. H.264/AAC 854x480/30, 2 s, passou FFprobe e decode. [Bundle](reports/NESTED-BUNDLE-2026-10-01.json), [checkpoint](reports/NESTED-CHECKPOINT-2026-10-01.json), [midia](reports/NESTED-CHECKPOINT-MIDIA-2026-10-01.json).
- Gate integral final: 2422 aprovados, um ignorado, zero falhas/erros; 1407,2 s no runner. [JUnit](reports/NESTED-SUITE-FINAL-2026-10-01.xml). Este resultado corresponde aos fontes do lote temporal; alteracoes posteriores exigem novos gates.
- Janela fisica: Aninhar foi executado por mouse, criou filha e selecionou o pai. Achatar habilitou e a previa terminou a composicao. Trim/split/achatar/undo/redo/exportacao deste lote ainda precisam do ensaio fisico; os controles foram interrompidos ao detectar uso concorrente do computador pelo usuario. [Estado depois de Aninhar](reports/NESTED-NATIVE-NEST-2026-10-01.json).
- Composicao aninhada como grupo para efeitos/mistura do pai, varias faixas/settings independentes, congelamento do pai, extremos de velocidade composta, gaps finais e transicoes. Renderer inline nao prova esses contratos; F04/F05/F06/F10 continuam abertos.
- Trim temporal avancado por gesto/monitor, automacao do pai com mix dos filhos, match frame e matriz ampla A/V.

Reproducao adicional com midia real: efeito brightness 0,4 no pai divergiu da referencia em 57,63 niveis medios de pixel; congelamento deveria durar 2 s mas saiu com 1 s e quadro variavel; velocidades 0,2 x 0,2 deveriam produzir 50 s mas a expansao calculou 20 s. [Falhas reproduzidas](reports/NESTED-GRUPO-REPRODUCAO-2026-10-01.json). Aplicar efeitos individualmente aos filhos nao preserva composicao, mistura ou mascaras do grupo; a proxima implementacao precisa conservar o limite de composicao da filha.

Chave de IA do aplicativo nao foi alterada. TypeSafe orienta o trabalho do agente; regras matematicas permanecem deterministicas.

Revisao Jev do resumo tecnico: suporte aos reparos temporais 0,85 e ao teste de historico/QML 0,93; conclusao de todo o aninhamento/editor 0,06. Sao julgamentos adicionais, sem poder de substituir testes ou representar percentual de acabamento. [Registro](reports/JEV-NESTED-2026-10-01.json). Credencial carregada/decodificada somente no processo do agente.
