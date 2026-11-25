# Ferramentas no catálogo comum — 30/10/2026

EXE instalado SHA-256 `b174358e1c910238e936a330537b08f55db4dd8cf7686a5e28242004cf76ffb7`, 205773591 bytes.
[Recibo](reports/ENTREGA-FERRAMENTAS-2026-10-30.json).
Base completa: `entrega/PemaraVideoStudio-2026-10-30-ferramentas`.
Backup do menu: `artifacts/release_tool-commands-20261030-r1/root_before`.

Nove operações já existentes na barra estavam ausentes do catálogo: ripple trim, fechar vazio, aninhar, achatar, adicionar texto, ímã, exportar CSV e zoom +/−. Agora menu, paleta e atalhos configuráveis despacham para os mesmos controladores. Os novos IDs não tomam teclas já usadas; o usuário pode atribuí-las no editor de atalhos. Ímã/ripple trim ficam marcados no menu. Zoom usa os limites 15–240 da escala visual existente. O seletor CSV participa da guarda modal; comandos indisponíveis continuam explicados por commandReason, ligado à revisão atual.

16 casos únicos focados passaram, sem skips/falhas/erros: catálogo, sete operações por três rotas (teclado/menu/paleta), histórico/undo de aninhar/achatar, fechar vazio, CSV não destrutivo e guarda modal, janela mínima, estado de check após clique, pesquisa vazia/sem resultado/ação indisponível e execução habilitada, atalho novo protegido em texto e atalhos do núcleo. A paleta abriu por Ctrl+Shift+P em fonte/QML e executou ações reais; não é um catálogo de placeholders.

No EXE, QMouseEvent aciona todas as nove ferramentas; aninhar/achatar e vazio são desfeitos até restaurar clipes/histórico, CSV privado é exportado sem alterar o projeto e a paleta executa novo comando usando busca e Enter. O helper offscreen ativa somente sua própria janela antes de cliques sintéticos, reproduzindo a ativação que o sistema daria a um clique real após o seletor. Nenhuma entrada nativa ou política global de foco foi usada. Após os desfazeres, espera a reconstrução da prévia e confirma PTS no sink. Prévia/export retidas H.264/AAC, 60 quadros/2 s, export 854×480, FFprobe/decode completos.

Negativos preservados: ausência no catálogo; expectativa errada de gap entre faixas diferentes; cópia de prévia já invalidada pelo undo; atalho sintético sem reativar janela após seletor. Os três últimos pertenciam ao ensaio e não foram apresentados como defeitos corrigidos do núcleo. Nenhuma regra de ripple/aninhamento/render foi reimplementada neste lote.

Compilação/Ruff, 484 fontes congeladas, bundle CodeType/QML e jornada no próprio EXE passaram. Mesmos bytes instalados com backup; quatro configurações e dados preservados. P409 técnico entregue; F04.05 avança parcialmente, sem aprovação por inferência de outros controles e todos os contextos de foco. Sem suíte ampla/corpus, tela, microfone ou som. Editor completo e aceites físicos/auditivos continuam abertos.
