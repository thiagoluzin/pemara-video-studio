# Exportação intermitente — diagnóstico limitado

Diagnóstico adicional pós-instalação: filas de entrada512 não resolveram a parada com filter_complex_threads1 (quadro50/prazo25s). Configuração padrão com filas512 concluiu em5,88s e produziu MP4/RGB/PCM idênticos à referência padrão. Nenhum parâmetro de produto foi alterado. Isso não explica a parada intermitente deR7 nem aprova mudança de filas/threads; negativo conservado. Não repetir loops ou suítes amplas.

Provas: artifacts/animated_alignment_20261101/{media-final-r7,stall-probe-r1,queue-probe-r1}. Baseline instalado97213a4e... permanece. Próximo diagnóstico deve observar atividade/esperas do processo no instante da parada, sem atribuir causa específica só à opção de threads. Sem tela/entradas/microfone/som.

## Atualização com atividade observada — 02/11/2026

Um único ensaio serial instrumentado do mesmo comando single-thread terminou em37.49s, consumindo37.39s de CPU. As amostras por segundo registraram avanço de quadros durante o cálculo; ao terminar, MP4/RGB/PCM foram idênticos à referência padrão por SHA. Portanto, os diagnósticos limitados a25/35s não provaram travamento: nessa execução havia processamento ativo. As expressões geq e o modo de uma thread têm custo relevante neste caso.

Isso não mede a CPU do ensaio originalR7 nem estabelece sua causa. A sobreposição com build naquela execução é uma hipótese, não uma causa confirmada. Não mudar configuração FFmpeg, não adicionar retentativas cegas nem classificar toda exportação lenta como deadlock. Guardar os prazos anteriores e as amostras. Prova: artifacts/animated_alignment_20261101/activity-probe-r1/result.json, SHAa2639f8fdcad3631970902e8e21b45ca20d1dca1ffe90ecfecb67c56abc901df. Nenhum código de produto alterado por este diagnóstico.
