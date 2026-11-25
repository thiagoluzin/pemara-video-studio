# Fonte: montagem em faixa escolhida — 03/10/2026

**Checkpoint da retomada de 03/10 — Fonte e montagem:** corrigido o destino explícito nos quatro comandos Inserir/Sobrescrever, sem fallback de faixa inexistente. Fonte usa URL codificada, seletor de destino, guardas de carregamento/bloqueio e atalhos I/O contextuais; troca de projeto limpa a fonte. **29 direcionados aprovados**, zero falhas/erros/ignorados, incluindo decoder real em perfil com acentos/#/%, cliques, undo/redo, janela 1000×720, QML e slots. Ruff/compilação passaram. 403 fontes congelados/sete diferenças da biblioteca V2. **Afetados com lentos: passed: 711 casos, 0 falhas, 0 erros e 0 ignorados**, 40 módulos, dois processos/loadscope e prazo imposto ao processo. A candidata anterior da biblioteca compilou e passou em bytecode/QML e smoke/checkpoint do EXE; a integral anterior foi interrompida a pedido do usuário e permanece sem aprovação. Uma integral combinada nesta revisão somente após os afetados. Raiz/EXE principal preservados; Windows, integração/promoção e F03 amplo ainda pendentes. [Lote e limites](LOTE-FONTE-MONTAGEM-2026-10-03.md).

## Defeito e alteração

Baseline de 02/10 conservado com quatro falhas reais: escolher V2 enviava o trecho a V1; bloquear V2 não impedia essa gravação em V1. Os comandos agora passam track_id resolvido ao núcleo. Faixa removida/desconhecida é recusada. Mantida a compatibilidade com o kind da faixa padrão. O núcleo continua responsável por lock, insert/overwrite, histórico, cache e render.

SourceMonitor usa o URL do controller baseado em QUrl, lista faixas compatíveis e conserva o destino escolhido. In/Out aguardam duração/carregamento reais. Popups protegem atalhos; I/O no Fonte não grava a região da timeline. Controles de transporte e edição quebram linha na janela compacta. Programa é pausado ao sair de sua aba; Fonte pausa quando ocultada.

## Evidências

- [Fontes congelados e diferenças](reports/FONTE-MONTAGEM-FONTES-ESTADO-2026-10-03.json).
- [29 direcionados e XML/log](reports/FONTE-MONTAGEM-DIRECTED-ESTADO-2026-10-03.json).
- [Afetados com lentos e prazo](reports/FONTE-MONTAGEM-AFFECTED-ESTADO-2026-10-03.json).
- [Integral anterior interrompida](reports/MIDIA-BIBLIOTECA-HISTORICO-V2-INTEGRAL-ESTADO-2026-10-02.json).
- [EXE anterior da biblioteca: smoke/checkpoint](reports/MIDIA-BIBLIOTECA-HISTORICO-V2-CANDIDATA-CLI-2026-10-02.json).

Os primeiros 29 direcionados de 02/10 pertencem à revisão anterior do teste e não substituem os 29 desta revisão. Três falhas iniciais do novo teste QML comparavam barras / e \ no mesmo caminho Windows; o teste agora compara Path sem relaxar a identidade do arquivo. Relatórios iniciais e quatro ignorados sem TESTES_COMPLETOS foram preservados e não constituem aprovação.

## Limites

Offscreen não homologa a janela física Windows. O Esc anterior conserva a interrupção de Computer Use; não houve nova entrada nativa. O uso completo de Espaço/J/K/L/passos de frame no Fonte continua pendente; este lote direciona I/O. Áudio vinculado em faixas separadas, imagem com duração editável, alternância completa entre monitores e corpus amplo também permanecem no F03. Nenhuma caixa ampla do plano foi fechada e nenhum EXE foi promovido.

Execução restrita a 01:00–05:00 America/Sao_Paulo. O runner limita cada processo e encerra a árvore exclusiva de testes ao atingir o timeout; integral começa apenas se houver tempo suficiente antes do limite. Não deixa gates rodando fora da janela.
