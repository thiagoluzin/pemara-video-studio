# Entrega Auto Reframe L2 — 22/10/2026

EXE instalado: `D:\Pemara_editor\PemaraVideoStudio.exe`, SHA-256 `e22a27c62906b48aa956fa89c9cdb79a53036c37ddbbd3b5d0563f42e97e9b47`, 205678770 bytes. [Recibo](reports/ENTREGA-AUTO-REFRAME-L2-2026-10-22.json). Backup do L1 e configurações: `artifacts/release_20261022-reframe-l2-r2/root_before/`.

No Inspector, abrir **Auto Reframe**, marcar um alvo com textura no quadro da fonte, escolher 9:16 ou 16:9 e analisar. Revisar centros X/Y por keyframe e aplicar. A proporção da sequência muda no mesmo comando de histórico; os gráficos responsivos acompanham, e os demais trechos devem ser revisados. É possível editar a trajetória aplicada ou remover o recorte.

Análise local OpenCV em job cancelável, sem escrever a timeline. A aplicação recusa revisão/seleção/mídia obsoleta e faixa/clipe travados. A trajetória usa tempo absoluto da fonte antes de trim/reverso/retiming, preservando split, velocidade e congelamento. Prévia e export usam o mesmo crop. Identidade de cache inclui dados da trajetória; assinatura de mídia curta aceita cópia preservada e recusa substituição. Grafos extensos usam arquivo de filtros para evitar o limite de comando do Windows.

## Evidências mínimas

Seis cenários específicos de L2 foram exercitados em rodadas dirigidas, incluindo análise/cache, aplicação, ajuste manual, undo/redo, reabertura, mídia alterada, alvo perdido, cancelamento e revisão obsoleta. A comparação real de quadros e tom de 440 Hz cobriu normal, reverso, trim/velocidade, congelamento e split; também exercitou 64 keyframes. QML/slots e limites do trim passaram nos checks focados. Recibos XML listados no JSON; não houve suíte integral.

A jornada `--reframe-check` no arquivo instalado confirmou alvo móvel, dez pontos, movimento de 0,394 da largura, edição/undo/redo e concordância de vinte quadros entre prévia e exportação. Bundle conferido por código/QML; a jornada geral confirmou trim, salvar/reabrir e H.264/AAC 854×480/60 quadros/2 s com FFprobe e decode.

## Limites

Até dez minutos e 64 amostras por trecho; alvo inicialmente escolhido no intervalo da fonte, com textura suficiente. Movimentos rápidos entre amostras e alvos visualmente parecidos exigem revisão. Perda de tracking falha com mensagem, sem aplicar resultado parcial. Vídeo de arquivo na sequência ativa; abrir a sequência filha para reenquadrar um vídeo aninhado. Sem prova física de usabilidade, tela, microfone, reprodução audível ou modelos externos. O Ollama permanece indisponível (HTTP 500); a busca literal funciona. Auto Reframe não usa Ollama ou TypeSafe.

P340 passa a entregue tecnicamente. Os critérios amplos F06.05/F09.05 e o restante do contrato conservam seus estados e aceites próprios. A próxima implementação é L3, painéis destacáveis e layouts completos. O programa inteiro ainda não está homologado.
