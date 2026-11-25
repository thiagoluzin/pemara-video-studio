# L0/L2 — Triagem de Auto Reframe — 21/10/2026

Triagem técnica iniciada após fechar as provas dirigidas do trim. P340 continua pendente; este documento não aprova implementação.

## Achados no código

- `backend/editor_core/responsive.py:reframe_overlays` preserva escala relativa de gráficos ao mudar a proporção; não segue alvo.
- `engines/scene_text/planar.py` oferece tracking OpenCV por template, com score e perda explícita. A coleta atual decodifica todos os frames amostrados em memória e espera subprocesso até 600 s. Não reutilizar diretamente esse caminho síncrono na interface.
- `backend/editor_core/render_graph.py:build_video_graph` centraliza o enquadramento normal: fillFrame faz scale/crop centrado; o caminho sem fillFrame preserva barras.
- `backend/editor_core/render.py` transporta fillFrame, máscara, chroma key e efeitos para o descritor do render.
- `backend/editor_core/keyframes.py` expõe animação de x/y/scale para overlays. A trajetória de câmera do vídeo principal precisa de campo e domínio temporal próprios; não reutilizar esses campos alterando silenciosamente a semântica dos projetos antigos.

## Unidade funcional proposta

1. Escolha explícita do alvo inicial e proporção de destino 16:9/9:16. Mostrar área de recorte e perda de alvo; correção manual posterior.
2. Job de análise em segundo plano, decodificação limitada/iterativa, progresso e cancelamento; identidade por fonte, intervalo e parâmetros. Não carregar vídeo inteiro na memória.
3. Trajetória de enquadramento normalizada em coordenadas da fonte, persistida e revisável por keyframes. Definir comportamento ao aparar, mover, alterar velocidade, reverter ou congelar o trecho, incluindo invalidação quando necessário.
4. Aplicação por comando único de histórico, recusando revisão/projeto obsoleto e clipe/faixa travados. Preservar A/V; revisão de parâmetros não pode publicar análise antiga.
5. Mesma trajetória consumida por prévia/exportação e identificada na dependência de cache. Alteração de proporção mantém gráficos e legendas revisáveis.

## Prova mínima planejada

Fonte sintética curta com alvo texturizado móvel; confirmar que o alvo permanece no recorte 9:16, com deslocamento mensurável dos keyframes. Caso 16:9, perda/cancelamento e publicação recusada por contexto alterado. Salvar/reabrir, ajuste manual, undo/redo e comparação de quadros prévia/exportação. Sem tela, microfone, rede neural ou material pessoal.

## Estado

Arquitetura triada; implementação, testes e empacotamento de L2 ainda pendentes. O EXE de L1 não contém Auto Reframe. Não promover P340 nem F06.05 por causa desta triagem.
