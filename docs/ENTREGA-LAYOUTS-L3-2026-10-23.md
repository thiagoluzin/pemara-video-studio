# Entrega L3 — painéis destacáveis e layouts — 23/10/2026

EXE instalado: `D:\Pemara_editor\PemaraVideoStudio.exe`, SHA-256 `c471cf020e4fef20c5219fc5c1822fb68e0b9c2f7a3f02c9f8215ceddb872422`, 205703779 bytes. [Recibo](reports/ENTREGA-LAYOUTS-L3-2026-10-23.json). Backup do L2 e das configurações em `artifacts/release_20261023-layouts-l3-r1/root_before/`; WIP inicial de L3 preservado em `artifacts/l3_finish_20261023/before/`.

## Uso

Abra **Layout** na barra superior (ou pela paleta). Biblioteca, Monitores, Ferramentas e Timeline podem ser mostrados/ocultados e destacados individualmente como grupos. Destacar libera seu espaço no encaixe. Fechar a janela destacada reencaixa o mesmo conteúdo na posição original, com o estado e os controllers compartilhados. Não duplica o decoder ou a timeline.

Layouts nomeados guardam proporções dos encaixes, visibilidade, estado destacado, posição/tamanho das janelas e abas de ferramenta/monitor. É possível salvar, aplicar e excluir layouts próprios com confirmação. Os padrões de fábrica são preservados. Um layout antigo com nome reservado é mantido com sufixo “(importado)”. Restaurar todos os painéis reencaixa e repõe as proporções sem apagar os layouts salvos. A última sessão conserva suas abas e geometria ao reiniciar.

Coordenadas usam unidades lógicas do Qt. A recuperação limita janelas à área disponível de monitores e reage à remoção/mudança da área disponível. A geometria de um grupo oculto ou destacado não é sobrescrita ao redimensionar os grupos restantes. Foco em campo de texto destacado continua protegendo atalhos da timeline.

## Provas mínimas

Checks dirigidos em `tests/test_workspace_docking.py`, sem suíte ampla: R1 teve sete aprovações e uma falha de conversão do tipo privado de janela no ensaio; R2 corrigiu o observador do teste e passou o caso. Após o ajuste de encerramento, R3 passou os quatro casos diretamente relacionados; R4 passou os três casos de preferências/migração, incluindo colisão de nome de fábrica. Não somar essas rodadas como casos únicos nem rotular R1 como aprovado.

A jornada `--workspace-check` usa o boot real de `desktop.window`, perfil privado e Qt offscreen. Exerce os botões do diálogo, quatro grupos vivos, mesma instância do decoder, histórico compartilhado, reencaixe, restauração completa, foco e layout. Com os painéis destacados, recebe quadro no sink real do player, gera prévia e exporta H.264/AAC 854×480, 60 quadros/dois segundos, com FFprobe e decode completo. Uma segunda execução independente, `--workspace-reopen-check`, restaura janelas/abas e o projeto diretamente do disco.

Essas duas sessões foram executadas na candidata final conferida por CodeType/QML, antes da instalação dos bytes exatos. Não se repetiram as jornadas de busca, Auto Reframe, corpus ou suíte integral. Build, bundle e jornada têm recibos próprios; a cópia instalada confere por hash e conserva o EXE/configurações anteriores em backup verificado.

## Negativos e limites

Os ensaios iniciais conservam falhas do observador de Popup/QObject e da coexistência com a prévia automática. O encerramento com janelas destacadas também revelou veto ao fechamento durante Quit: o handler agora permite fechar durante o shutdown, mantendo o reencaixe normal quando o usuário fecha uma janela. R3/R4 anteriores ficaram no event loop e suas árvores próprias foram identificadas e encerradas; o traceback e os negativos estão preservados. O ensaio seguinte encerrou normalmente. A leitura inicial de quadro usava um sink antigo já desconectado; a prova final observa o sink efetivo do decoder. Não atribuir esses negativos a codec, driver ou Ollama.

Não houve tela, microfone ou áudio audível. Uso físico, hotplug real de monitores e DPI Windows continuam sem homologação. A prova automática cobre geometria simulada e reabertura real em processo separado. A falha histórica da biblioteca na janela mínima não foi reexecutada como gate geral deste lote. L3 destaca os quatro grupos e os devolve ao encaixe original; não oferece uma grade arbitrária de rearranjo de cada aba interna.

P404 e P406 estão entregues tecnicamente. F14.02 fica parcial por depender também de avaliação física/troca real de monitores. Os demais critérios conservam suas evidências e limites. Não declarar o contrato inteiro encerrado nem reiniciar outros lotes por pendências históricas.
