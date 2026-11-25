# Entrega técnica — curvas e tempo em sequências aninhadas

EXE instalado `7cb683c43568f3c62b3e030029118f9b3c72aadb883fdd6f82f6e7eab6d05643`, 206036532 bytes. Base completa `D:\Pemara_editor\entrega\PemaraVideoStudio-2026-10-31-curvas`. Backup `D:\Pemara_editor\artifacts\release_temporal-curves-20261031-r1\root_before`. Recibo `docs/reports/ENTREGA-CURVAS-TEMPORAIS-2026-10-31.json`.

## Correções

Roll, slide e extensão usavam aritmética linear própria e não recortavam o relógio das curvas; agora usam o mesmo mapa de fonte e recorte de keyframes do trim. Slip e limites dos ajustes consultam a duração da sequência filha composta, em vez de procurar um asset inexistente. Rate stretch escala velocidades, nós de rampa e tempos de todos os keyframes juntos, conservando a janela de fonte. Durações que exigem velocidades fora de 0,1–16 são recusadas, sem ajuste silencioso; quadro congelado não aceita rate stretch. Normalização canônica mantém undo/redo exato. A interface deixa de recusar genericamente rampas e reverso nessas operações; as validações de fonte, trava e contexto continuam no núcleo.

## Provas mínimas

21 focados finais, zero falhas/erros/skips em 13.35 s: curvas de volume e de sobreposição, roll/slide normal e aninhado, slip/extensão aninhados, rate stretch uniforme/variável/reverso, pontos futuros, handles/velocidade e recusa sem escrita, quatro diálogos QML e travas do clipe/faixa do parceiro vizinho. Fontes/testes iguais aos 537 arquivos congelados. Compilação/Ruff e bundle CodeType/QML/JS passaram.

A jornada do próprio EXE criou fonte FFV1/PCM de quatro cores com 440 Hz, montou uma filha com transição fade/crossfade de 0,5 s e duas referências cortadas com curva de volume. Executou roll, slip, extensão, rate stretch, exclusão do vizinho e reposicionamento, uma revisão/histórico e undo/redo exato por operação; slip/extensão foram desfeitos antes do estado final. O projeto reabriu com clipes idênticos. A definição filha ficou semanticamente intacta; os arquivos brutos antes/depois registram apenas inclusão dos defaults de faixa effects=[]/blendMode=normal durante o histórico.

Programa no sink efetivo azul em PTS 2.000 s. Prévia e exportação retidas: 105 quadros/3,5 s/H.264/AAC, export 854×480; comparação de todos os quadros com referência FFmpeg independente (erro máximo RGB 5), quatro janelas PCM com 440 Hz e RMS relativo dentro de 4%, FFprobe e decode completo. A referência recorta a fonte composta em 3,25–5 s, aplica 0,5× e volume 0,275+0,15t. O início fracionário resulta em 104 quadros sem política de cauda; a referência final sustenta o último quadro até os 3,5 s solicitados. O negativo e o diagnóstico de igualdade dos 104 quadros comuns estão preservados.

Originais, referência, mídias retidas, configurações, backup e base conferidos por SHA. Negativos em artifacts/temporal_curves_20261031: original-r4 registra sete falhas concretas do baseline; original-r1/r3 também continham premissas de fixture não suportadas, original-r2 falhou em importação legada do harness. core-r2 revelou defaults vazios que quebravam igualdade do redo e foram corrigidos. source-r1 usava índice de borda invertido; source-r2/r3 comparavam defaults brutos; source-r4 preserva o quadro ausente na referência. Nenhum negativo foi transformado em aprovação.

F04.06 fica entregue parcialmente: cópias de composição achatada e o restante da matriz de ações aninhadas ainda precisam de implementação/prova específica. Este lote não aprova essas rotas nem o editor completo. Sem tela, entradas nativas, microfone ou som audível. Sem integral, afetados amplos, corpus ou stress.
