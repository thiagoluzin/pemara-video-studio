# Lote diurno de 04/10: Fonte e edição de A/V vinculado

A autorização de hoje permite trabalhar até 15:00 em America/Sao_Paulo; a agenda noturna dos outros dias permanece intacta. Esta revisão privada contém 419 arquivos congelados. A raiz, as árvores anteriores e o EXE principal ficam preservados. O estado abaixo pertence à revisão V2 e não herda aprovação de outra revisão.

## Comportamento implementado e exercitado

O Fonte oferece Vídeo com áudio, Vídeo + áudio separado e Só áudio. O modo separado cria um membro visual e um áudio com mesma origem, ordinal, In/Out e mapa temporal, uma gravação e uma ação de histórico. O visual não duplica o som embutido. Destinos concretos, bloqueios, revisão e limite de clipes são validados antes de salvar; as chamadas antigas do Fonte permanecem compatíveis.

A relação persistente resolve seleção, movimento temporal, split, trim, ripple, delete, nudge, copiar/colar/duplicar e desvinculação. Split cria relações distintas para cabeças e caudas; montagens posteriores calculam acompanhantes e deslocamentos uma vez. Histórico, reabertura, bloqueio do parceiro e identidade do áudio foram exercitados. A ação nova distingue o vínculo do par do controle legado de som embutido.

Exportações e prévias reais usam quadros e tons identificáveis, incluindo português/660 Hz e um caso VFR/29,97 FPS. O caso VFR verifica recortes após split/trim/undo/redo: vermelho/660 Hz, lacuna preta/silenciosa e azul/880 Hz, com duração/FPS/resolução, RMS sem soma duplicada e decode limpo. Velocidade/reverso/freeze/rampa também têm prova do mapa temporal; a rampa e o freeze não recebem aprovação de política audível somente por esse mapa.

## Defeitos reproduzidos e reparos V2

O gate afetado V1 foi reprovado: 1.088 aprovados e uma falha. Na janela 1000×720, o novo seletor deixava Inserir/Sobrescrever fora do painel Fonte; o mouse atingia um botão da timeline por baixo. A revisão V2 mantém transporte e montagem em grades compactas, limita o desenho ao painel e reserva altura mínima no workspace. O teste exige geometria dentro do Fonte e o sinal do botão efetivamente clicado, além dos resultados/histórico. Screenshot e propriedades do diagnóstico e do reparo permanecem nos relatórios.

[Geometria e capturas preservadas da correção](reports/AV-VINCULADO-DIA-V2-FONTE-GEOMETRIA-2026-10-04.json). As capturas offscreen exibem glifos de fonte ausentes; confirmam ocupação/limites dos controles, não legibilidade física dos textos no Windows.

Também foi reproduzida a impossibilidade de desvincular um membro quando havia várias relações já danificadas. A exceção é restrita à desvinculação explícita: permite preservar outros grupos inválidos somente se seus membros e contexto de faixas continuam exatamente iguais. Mudanças nesses grupos, novas corrupções e mudanças nas faixas continuam recusadas. Não é aprovação de undo que restaure um snapshot corrompido.

Uma investigação posterior reproduziu precisamente a falha de undo desse reparo no código herdado da V2: dois casos reprovados, preservados em AV-REPARO-HISTORICO-BASELINE. A cópia posterior de histórico, também com 419 arquivos, restaura somente os campos capturados do vínculo. Undo/redo de vínculos órfãos, papéis/valores inválidos, várias relações danificadas, edições independentes, novos clipes, conflitos, bloqueios, falha de disco, sequência diferente e ProjectRestore público estrito foram exercitados. Botão QML e Ctrl+Z/Ctrl+Shift+Z passaram em dois casos de corrupção; preview/export após unlink/undo/redo conservaram quadros e português/660 Hz uma vez. Essa correção posterior não está no pacote vinculado V2 e tem gates próprios abaixo.

A primeira regressão do histórico conservou 837 aprovados/uma falha: o teste da memória de idioma tratava `canMark` (disponibilidade das marcas de vídeo) como confirmação síncrona da seleção de áudio, aplicada pelo Qt em callback posterior. Uma sonda isolada passou sem mudar o produto. A cópia seguinte `source_av_repair_history_v2_draft_20261004_day` corrige apenas essa espera: exige o áudio real do decoder, mantém todas as asserções e não força seleção. Os outros 418 arquivos, inclusive todo o produto, são idênticos ao histórico anterior; origem/hashes registrados em AV-REPARO-HISTORICO-DIA-V2-ORIGEM. Os 152 direcionados do histórico anterior são conservados; 26 novos direcionados cobrem o módulo corrigido e fumaça. O gate afetado inteiro é repetido na revisão congelada seguinte, sem transformar a falha antiga em aprovação. Integral e pacote próprios continuam pendentes.

A validação/indexação dos pares passa a percorrer a lista de clipes linearmente, comprovada com 2.000 clipes. Selecionar clipes comuns usa o modelo carregado sem reabrir o projeto. Essa prova de complexidade não é um benchmark de projetos de horas.

## Gates da revisão congelada

| Gate | Estado | Contagem |
| --- | --- | --- |
| directed | passed | 105 casos, 0 falhas, 0 erros, 0 ignorados |
| affected | passed | 853 casos, 0 falhas, 0 erros, 0 ignorados |
| integral | passed | 3035 casos, 0 falhas, 0 erros, 1 ignorados |
| build | built | estado próprio no relatório |
| compile | passed | estado próprio no relatório |
| cli | passed | estado próprio no relatório |
| jev | reviewed | estado próprio no relatório |
| shutdown | preserved_and_stopped | estado próprio no relatório |

Gates da cópia posterior de histórico (nenhuma transferência para V2):

- directed: passed; 26 casos, 0 falhas, 0 erros, 0 ignorados
- affected: passed; 838 casos, 0 falhas, 0 erros, 0 ignorados
- integral: not_run
- build: not_run
- cli: not_run
- compile: passed

Os relatórios com prefixo AV-VINCULADO-DIA-V2 registram hashes e estados próprios; os resultados V1 reprovados foram preservados. A integral ocorre uma vez neste lote combinado. Um estado running/not_run não representa aprovação. A compilação verifica todos os Python congelados e Ruff nos alterados.

O build, quando aprovado, usa exatamente essa árvore e um destino candidato privado. A conferência do bundle compara CodeType recursivamente, QML/JS por bytes e entrada. O protocolo CLI do EXE usa perfis novos fora do checkout para importação, split, volume, reabertura, exportação e seek, com FFprobe e decode completo de 480p/H.264/AAC. Ele não substitui exercício da interface empacotada dos novos modos do Fonte.

Jev é usado somente pelo agente para conferir afirmações contra os relatórios; seu estado próprio é auxiliar. Nenhuma credencial foi integrada/copiada para o editor. Os testes e os hashes continuam sendo os gates determinísticos.

A revisão diurna Jev-1.13.0 apoiou o fluxo Source QML e recomendou completar os gates próprios da correção do histórico, com confiança 0,99 para essa prioridade. Recusou as alegações de homologação física, interface nova exercitada pelo CLI, rampa audível comprovada pelo mapa, correção posterior dentro do pacote de A/V V2, release do reparo e editor completo. Para a integral de A/V V2, devolveu `contradicts` incerto (confiança 0,41). A conferência manual resolveu essa afirmação restrita pelos dados objetivos: saída zero, hashes da mesma revisão, 3.035 IDs pais únicos no XML, 3.034 aprovados, zero falhas/erros e um ignorado “Ollama sem qwen”. O fato de a suíte registrada passar não garante ausência de todo defeito nem aprova a revisão posterior. Não houve repetição da suíte ou substituição de provas pelo modelo. [Parecer auxiliar](reports/AV-VINCULADO-DIA-V2-JEV-2026-10-04.json), [conferência da afirmação](reports/AV-VINCULADO-DIA-V2-JEV-CONFERENCIA-2026-10-04.json).

## Pendências e retomada

Não há promoção nem declaração de editor completo. Permanecem a homologação física, exercícios da UI empacotada, política e regressões dos comandos vinculados avançados, matriz ampla de restauração/importação de relações danificadas, rampas/freeze audíveis, projetos longos e os demais marcos do plano, incluindo Multicam. A regra de Computer Use, após Esc humano, é “stop issuing app input”: [skill aplicada](<C:/Users/PEMARA TECH/.codex/plugins/cache/openai-bundled/computer-use/26.928.31416/skills/computer-use/SKILL.md>). Não foram retomadas entradas nativas sem nova autorização específica.

[Checkpoint diurno](reports/CHECKPOINT-EDITOR-DIA-2026-10-04.json). Os checkpoints noturnos e seus relatórios permanecem preservados.

Candidata deste lote: `D:\Pemara_editor\dist_release_candidate_20261004_av_linked_day_v2\PemaraVideoStudio.exe`. Estado de build: built.

Trabalho diurno: stopped.

Encerramento confirmado antes das 15:00: zero processos privados de testes/build/conversão, nove revisões congeladas com runtime e 383 arquivos da raiz preservados; candidatas e EXE principal conferidos. A primeira auditoria observou dois PIDs Python durante os helpers; ambos já não existiam na consulta posterior, e a auditoria final confirmou zero. Nenhum serviço pré-existente do usuário foi encerrado. [Auditoria final](reports/AV-VINCULADO-DIA-V2-ENCERRAMENTO-2026-10-04.json).
