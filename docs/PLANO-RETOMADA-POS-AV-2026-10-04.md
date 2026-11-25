# Retomada após o lote diurno de A/V — 04/10

**Retomada efetiva de 05/10:** o reparo posterior já passou na integral própria, build, bundle e CLI privados. Em seguida, a falha de exclusão/divisão parcial de vários pares foi reproduzida e corrigida em outra revisão congelada: 912 afetados, integral com 3.081 aprovados/um ignorado, build, bundle e CLI próprios passaram. A investigação seguinte é copiar/colar/duplicar clipes legados, em outra cópia privada. Consultar primeiro [o checkpoint noturno atual](reports/CHECKPOINT-EDITOR-NOITE-2026-10-05.json) e [o lote de seleção múltipla](LOTE-MULTISELECAO-ATOMICA-2026-10-05.md). O texto de 04/10 abaixo é histórico; não manda repetir gates já válidos. Interface física, integração da raiz e promoção continuam pendentes.

Para a conclusão de todo o produto, seguir o [plano de execução final de 04/10](PLANO-EXECUCAO-FINAL-PVS-2026-10-04.md). Esta retomada detalha o primeiro lote e os riscos imediatos, sem substituir os demais fluxos.

Consultar primeiro [o checkpoint diurno](reports/CHECKPOINT-EDITOR-DIA-2026-10-04.json) e [o lote V2](LOTE-FONTE-AV-VINCULADO-DIA-2026-10-04.md). Gates em andamento ou ausentes não contam como aprovação. O plano amplo F01–F15 continua válido. Respeitar a agenda 01:00–05:00 America/Sao_Paulo nos próximos dias; a exceção até 15:00 foi somente para 04/10.

## Cópia posterior já criada: histórico de relações danificadas

A investigação diurna reproduziu duas falhas de undo no código herdado da V2. A última cópia é `source_av_repair_history_v2_draft_20261004_day`, com 419 fontes congelados e sete diferenças contra a candidata de A/V V2. O produto é idêntico à primeira cópia do reparo, na qual compilação/Ruff e 152 direcionados passaram, incluindo QML e mídia real. A regressão seguinte tinha 837 aprovados e uma falha por espera prematura no teste do idioma lembrado: `canMark` antecede a seleção assíncrona do decoder. Só esse teste mudou, sem forçar estado nem reduzir as asserções; os outros 418 arquivos são idênticos. A nova revisão passou 26 direcionados do módulo/fumaça, e o afetado inteiro tem estado próprio no checkpoint. Não recopie nem reimplemente os passos abaixo: registram o contrato usado. A candidata de A/V V2 não inclui a correção do histórico.

1. Criar nova cópia privada da última revisão congelada; conservar V1, V2 e seus relatórios/candidatas.
2. Reproduzir a sequência: dois pares → corrupção persistida dos vínculos → desvincular um membro → undo/redo. Conferir bytes do projeto, revisão, membros, faixas e pilhas ao recusar ou executar cada etapa. Exercitar também vínculo órfão, papel inválido e faixa incompatível.
3. Definir política explícita para restauração deliberada do snapshot anterior. Uma exceção não pode permitir relações novas ou alteradas arbitrariamente, nem modificar mídia ou membros alheios. Não afrouxar a validação geral para fazer o histórico passar.
4. Conferir conflito após edição independente, faixa bloqueada, falha de disco e mudança de sequência/projeto. A ação deve preservar pilhas e conteúdo diante de erro.
5. Focados durante edição, afetados com lentos antes de encerrar o item e uma integral por lote combinado. Compilar não aprova funcionamento. Congelar antes dos gates finais e conferir conteúdo do pacote contra os mesmos hashes.

Na próxima janela, conferir o estado final dos afetados desta cópia. Se aprovado para os mesmos hashes, não repetir: fazer sua própria integral e pacote/bundle/CLI em um novo lote combinado, incorporando outras correções apenas antes do novo congelamento. Não transferir a integral/pacote da V2. Os helpers diurnos têm guarda específica de 04/10 até 15:00; preparar guardas novas para 01:00–05:00 do dia da retomada sem reescrever relatórios anteriores.

Usar o prefixo `AV-REPARO-HISTORICO-DIA-V2` da última revisão. O prefixo sem V2 conserva a regressão reprovada e não autoriza build. Os helpers de pacote preparados antes daquela falha pertencem ao estado antigo; não executá-los como se validassem a revisão seguinte.

## Comandos vinculados avançados

Antes de ampliar os comandos, conferir a atomicidade de seleção múltipla. A leitura do controller mostra `deleteSelected` e `splitAllAtPlayhead` executando um comando público por alvo lógico. A deduplicação evita editar um par duas vezes, mas não comprova uma ação única nem recusa atômica de vários pares quando um parceiro posterior está bloqueado. Reproduzir com dois pares e bloqueio no segundo, verificando bytes/revisão/pilhas/seleção; é uma hipótese de risco identificada por leitura, não um defeito adicional declarado sem teste.

Mapear slip, roll, slide, rate stretch, frame hold, join e nest/flatten. Hoje a validação estrita impede gravar uma relação quebrada, mas isso não certifica uma edição conjunta útil desses comandos. Para cada operação: definir membros/limites do movimento, política de parceiro bloqueado, colisões/Sync Lock, identidade dos novos pares, ação única e undo/redo. Preservar o comportamento de clipes legados.

Para reverso, rampa e freeze, distinguir a concordância do mapa temporal da política audível do renderer. Usar mídia com marcadores visuais/áudio independentes, conferir preview/cache e exportação por pixels, PCM/FFT, timestamps e FFprobe. Não interpretar o teste do mapa como aprovação do som.

## Interface e corpus

A autorização genérica de desenvolvimento não reativa entradas nativas depois de Esc humano. A skill [computer-use](<C:/Users/PEMARA TECH/.codex/plugins/cache/openai-bundled/computer-use/26.928.31416/skills/computer-use/SKILL.md>) exige “stop issuing app input” após essa interrupção. Até nova autorização específica, continuar QML/QTest offscreen e CLI em perfis privados. Permanecem a validação da UI empacotada e a legibilidade física: as capturas offscreen têm glifos ausentes.

Ampliar o corpus com projeto longo, muitos pares, mídia 4K nativa/HDR e arquivos grandes atualmente disponíveis, sem apagar originais nem repetir temporadas convertidas. A enumeração diurna do Downloads indicado encontrou somente o torrent de Mortal Kombat, não o vídeo correspondente; localizar novamente a mídia antes de ensaiar esse arquivo. O ensaio linear de 2.000 clipes não substitui medição de reprodução/carga longa. A aceitação dos arquivos 480p no TV Box foi confirmada pelo usuário; memória permanece aceita conforme sua orientação.

Multicam, a matriz ampla de preview/áudio/efeitos/exportação e os outros marcos abertos do plano não são encerrados pelo lote A/V. Jev pode conferir alegações/evidências pelo agente; não integrar credencial ao editor nem substituir gates determinísticos por seu parecer.
