# Entrega técnica — tomada Multicam ao vivo

EXE instalado: `57e39234de879176908b3346f014cc1aa52f842383776237bd973277a053d3f3`, 205895306 bytes. Pacote completo: `D:\Pemara_editor\entrega\PemaraVideoStudio-2026-10-31-multicam-ao-vivo`. Backup anterior conferido: `D:\Pemara_editor\artifacts\release_multicam-live-20261031-r1\root_before`. Recibo: `docs/reports/ENTREGA-MULTICAM-AO-VIVO-2026-10-31.json`.

## Comportamento entregue

O botão Gravar trocas ao vivo inicia uma tomada no quadro observado. Cliques e atalhos de câmera fecham o trecho anterior e iniciam o próximo pelo PTS efetivo da câmera carregada, com o ordinal original do áudio. O carregamento pausa o relógio da fonte: não há promessa de troca instantânea em tempo de parede. Trocas no mesmo quadro se juntam sem clipes vazios. K, busca, reverso, mudança de fonte, saída do monitor e shutdown encerram a tomada e preservam a fila; não a reiniciam implicitamente.

A tomada substitui apenas o intervalo gravado da fila, preservando sobras anteriores. Ajustar permite mudar câmera, início e duração, recusando sobreposição/intervalos inválidos. Fragmentos curtos que precisam revisão não são descartados silenciosamente: o núcleo recusa aplicá-los. Aplicar usa o comando atômico existente, um histórico, destinos explícitos e os modos de áudio já entregues. Undo/redo e reabertura preservam o resultado.

A fila tem rascunho limitado e versionado `multicam-draft.json` no projeto. Salva ao mudar a fila e periodicamente durante a tomada, sem mudar project.json/revisão. Um rascunho ilegível é conservado; a fila permanece em memória sem sobrescrevê-lo. Mudança de fonte ou geração da mídia exige Revalidar fila antes de aplicar. Gravação nunca se retoma automaticamente.

## Provas mínimas

17 casos focados únicos aprovados nos mesmos bytes de produto: focused-r2 contém 16 aprovados e um erro de asserção do harness, conservado; shutdown-r3 aprovou isoladamente a asserção corrigida. Não se declarou a rodada negativa aprovada. Índice: `artifacts/multicam_live_20261031/focused-acceptance.json`. Compilação e Ruff passaram nos 508 arquivos congelados; bundle compara CodeType/entrada e QML/JS exatos.

Jornada curta no próprio EXE: botões iniciar/encerrar, reprodução real, troca de câmera por PTS, ajuste posterior, rascunho/reabertura, um commit, undo/redo, prévia e exportação. Os dois MP4 retidos têm 90 quadros/3 s; pixels de todos os quadros correspondem aos cortes gravados, áudio mestre 660 Hz, ganho próximo de 1 e vazamento da câmera abaixo de 0,02. FFprobe e decode integral limpos. Os tempos específicos e SHA dos arquivos estão no recibo. Os testes Qt também exercitam atalho, saída do painel, shutdown durante carga, recusa de contexto antigo e preservação de rascunho danificado.

Sem tela, entradas nativas, microfone, som audível, suíte ampla, corpus ou stress. Provas anteriores de núcleo/travas/mestre/roll permanecem nos recibos anteriores e no seu escopo; não foram inventadas aprovações amplas para estes bytes. F10.03 técnico atendido no fluxo descrito; avaliação física/auditiva e demais critérios do editor não são aprovados por inferência. Objetivo completo continua ativo.
