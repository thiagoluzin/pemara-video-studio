# Revisão combinada do monitor Fonte — 03/10/2026

**Checkpoint posterior de 03/10 — revisão combinada do Fonte:** 406 fontes congelados. **54 direcionados e 144 afetados com lentos aprovados**, zero falhas/erros/ignorados; a geração anterior da troca de proxy passou em 260 afetados. Seleção direta de arquivo ausente também informa religação, sem exigir refresh artificial. Proxies anexados usam novas cópias por geração e preservam arquivos válidos em falhas. Export após undo/redo confirmou intervalo de 1 a 2 s, 480p, dez quadros azuis/880 Hz, apesar de proxy verde/660 Hz ativado. **Candidata compilada e conferida:** 146 módulos Python, 38 QML e entrada iguais aos fontes; smoke/checkpoint do EXE passaram em perfis privados fora do checkout. FFprobe/decode: 854×480/H.264/AAC/30 FPS/60 quadros/2 s. **Integral: passed: 2887 casos, 0 falhas, 0 erros e 1 ignorados.** A investigação seguinte reproduziu perda do segundo áudio ao gerar proxy bilíngue; correção em árvore separada, ainda sem pacote/integral próprios. Esta candidata não contém essa correção posterior. Raiz e EXE principal preservados; janela Windows, integração/promoção e editor completo pendentes. [Lote, diferenças e limites](LOTE-FONTE-FINAL-2026-10-03.md).

## Correções e evidências

A árvore final combina a biblioteca/histórico anteriores, montagem na faixa escolhida, atalhos Espaço/K/EOF do Fonte, manutenção da mídia e substituição segura de proxy. O baseline separado da seleção direta de arquivo ausente mostrou lastError vazio; clearUnavailableSource agora atende tanto abrir quanto atualizar. O teste real removeu o refresh extra que escondia essa omissão.

A substituição de proxy anexado grava uma nova cópia, faz FFprobe, confere a fonte e a geração atual e só então publica no projeto. Erro antes do commit remove somente a candidata; erro após commit preserva qualquer arquivo já referenciado no JSON. Cópias antigas ficam disponíveis para decoders e revisões salvas, até a desanexação existente. Foram comprovados troca azul→vermelho no sink real do Fonte, bytes antigos íntegros, falha de gravação, fonte alterada, disputa com religação e restauração de revisões.

- [Duas falhas reais do proxy antigo](reports/PROXY-TROCA-BASELINE-2026-10-03.xml).
- [54 direcionados da troca](reports/PROXY-TROCA-DIRECTED-ESTADO-2026-10-03.json).
- [260 afetados da troca](reports/PROXY-TROCA-AFFECTED-ESTADO-2026-10-03.json).
- [Ausência de mensagem na seleção direta](reports/FONTE-AUSENTE-SELECAO-BASELINE-2026-10-03.xml).
- [406 fontes finais](reports/FONTE-FINAL-FONTES-ESTADO-2026-10-03.json).
- [54 direcionados finais](reports/FONTE-FINAL-DIRECTED-ESTADO-2026-10-03.json).
- [144 afetados finais](reports/FONTE-FINAL-AFFECTED-ESTADO-2026-10-03.json).
- [Export com proxy diferente ativado](reports/FONTE-FINAL-EXPORT-PROXY-2026-10-03.json).
- [Conferência do registro do proxy](reports/FONTE-FINAL-EXPORT-PROXY-CONFERENCIA-2026-10-03.json).
- [Integral](reports/FONTE-FINAL-INTEGRAL-ESTADO-2026-10-03.json).
- [Compilação](reports/FONTE-FINAL-BUILD-ESTADO-2026-10-03.json).
- [Bundle, bytecode e QML](reports/FONTE-FINAL-CANDIDATA-BUNDLE-2026-10-03.json).
- [Smoke/checkpoint/FFprobe do EXE](reports/FONTE-FINAL-CANDIDATA-CLI-2026-10-03.json).

Candidata separada: D:\Pemara_editor\dist_release_candidate_20261003_source_recovery_final\PemaraVideoStudio.exe. SHA-256: 5339e772559ef67cf5678215c1db7f3a760cdf6b55525fa6493738713d84a93a.

## Limites

O CLI do EXE cobre importação, split, volume, reabertura, exportação e seek Qt; não executa In/Out ou histórico da biblioteca pela interface empacotada. O QML do Fonte foi exercitado no desenvolvimento com decoder/sink reais, e os bytes do pacote foram conferidos; isso não substitui a janela física Windows. O Esc anterior continua interrompendo Computer Use. A raiz e o EXE principal não foram alterados/promovidos.

Seleção de áudio pela interface do Fonte, transporte exato por quadro/reverse, áudio vinculado, duração editável de imagem e Multicam continuam abertos. O baseline bilíngue posterior comprovou perda de faixa/título na geração de proxy; o reparo está em outra árvore e não pertence a esta candidata. Não se declara F02/F03/editor completos.
