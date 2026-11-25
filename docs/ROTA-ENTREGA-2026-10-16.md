# Rota de entrega — 16/10/2026

**Execução manual autorizada em 16/10:** o usuário autorizou trabalhar agora fora do horário e gerar o executável com os testes mínimos, sem liberar o computador. Esta execução pode compilar e validar em segundo plano, com prioridade reduzida e perfil privado/offscreen, sem entradas nativas ou janelas na tela do usuário. Entregar a candidata e informar que a interface física não foi homologada; essa ausência não impede disponibilizar o EXE solicitado. Não chamar essa dispensa de aprovação física nem alterar a agenda recorrente. Autorização e recibos em `artifacts/audio_equalize_20261014/delivery-20261016-authorization.json` e `delivery-20261016-package-*.json`.

## Decisão do usuário

Pedido direto: “preciso que faça uma mudança de rota para entregar o produto fazendo menos testes possiveis, pois ficou muito tempo ja testando isso”.

Esta decisão substitui a obrigatoriedade de integral por lote, afetados amplos e homologação repetida nos planos anteriores e no loop de testes do AGENTS.md. Reduz a verificação; não reduz o escopo funcional do editor nem transforma testes interrompidos em aprovados. A janela de execução 01:00–05:00 e as restrições de controle da tela continuam vigentes. Este registro é de planejamento; nenhum build, teste ou alteração de produto foi iniciado fora da janela.

## Ponto de partida

- Instalação preservada de 11/10: EXE SHA-256 `b2def0cef3a27194cb4e0c1d22d478b0126721934520cd73fb9f4421acc1a6b4`.
- Única candidata de trabalho: `artifacts/audio_equalize_20261014/source`, 464 arquivos congelados, manifesto `f5eff0806ec2d45b140ed4f7c944a460c3b82b5ea1d8edc48df18d37278708a5`.
- Focados, afetados e mídia já têm resultados próprios; preservar e reutilizar os resultados válidos. Na conferência de 16/10, fontes, raiz, pai, runtime e 17 arquivos retidos conferiram com seus hashes.
- A integral `full-r1` não tem resultado terminal/JUnit e seu log termina em 62%. Não está aprovada e não será reiniciada como condição de entrega. Não atribuir causa à interrupção sem evidência.
- Não existe pacote desta candidata. Os pacotes anteriores não aprovam seus bytes.

## Ordem de execução

1. **Empacotar a candidata atual.** Adaptar uma cópia privada do empacotador à política reduzida, identificando este documento como autorização. Conferir fontes e resultados existentes; deixar explícito `integral não concluída / dispensada como condição de entrega por pedido do usuário`. Não alterar o guard antigo para fazê-lo parecer aprovado, nem fabricar um relatório `passed`.
2. **Conferir o executável produzido.** Verificar entrada, inclusão das correções e arquivos QML/runtime necessários. Fazer uma única jornada curta no EXE em perfil privado: abrir/importar mídia, montar/cortar, ajustar áudio, salvar/reabrir, undo/redo, prévia e exportação 480p. Conferir o MP4 com FFprobe e decode. Essa jornada substitui baterias redundantes, sem alegar aprovação física por execução offscreen.
3. **Fechar implementação realmente pendente.** Usar a matriz F01–F15/52 IDs/V01–V08 como inventário, não como fila de 166 novos testes. Distinguir recurso ausente de prova ausente. Implementar o que falta ao produto contratado; exercitar apenas o caminho alterado. Para voz, verificar as funções prometidas com uma amostra curta representativa; não abrir novo corpus extenso como requisito automático. Limites de qualidade/identidade e funções ainda ausentes devem aparecer na entrega.
4. **Entregar e integrar.** Depois da jornada essencial e da homologação física aplicável, verificar backup e instalar os bytes exatos da candidata. Fazer apenas abertura e confirmação da versão instalada. Conservar o executável anterior para retorno e entregar resumo do que funciona e das limitações reais.

## Orçamento de verificação

- Não executar `--tudo`, suíte rápida inteira, afetados amplos, stress repetitivo, corpus extenso ou novas conversões de temporadas como rotina de entrega.
- Não repetir os 69 focados nem as provas de mídia aprovadas se seus arquivos/fontes não mudaram.
- Quando houver correção, rodar somente o teste que reproduz a falha e, se necessário, o caminho diretamente afetado. Alterações em testes não exigem automaticamente nova integral.
- Reservar aproximadamente dez minutos para a jornada essencial. Timeout é registro de incompletude, não aprovação; investigar somente a etapa concreta que falhou. Medição real prevalece sobre a estimativa.
- Uma falha de abertura, gravação, preservação do projeto, exportação ou funcionalidade prometida impede declarar aquele fluxo pronto. Corrigir e repetir só esse trecho. Uma falha nativa que reapareça exige diagnóstico concreto.
- Não procurar melhorias laterais ou criar novas filhas de produto para cada pendência de documentação. Manter uma candidata até a entrega; novo congelamento somente quando houver alteração real.

## Restrições preservadas

Não apagar originais/WIP/backups. Não integrar TypeSafe/Jev nem suas chaves ao produto. Não retomar entradas nativas sem resposta humana à autorização já perguntada em 13/10; não repetir a pergunta pendente. Não ampliar a agenda diária por inferência. Não declarar o produto inteiro concluído se houver função contratada ausente; testes amplos dispensados e limitações devem ser informados com clareza.

## Próxima ação

**Fechamento posterior da continuação manual:** voz (perfis/conversão/narração), busca por conteúdo e um único novo EXE entregues e integrados com backup e bytes conferidos. [Entrega atual e limites](ENTREGA-FINAL-VOZ-EDITOR-2026-10-16.md). EXE atual SHA `d8ec5a5522f4ccc696998528c16e150e203fc2e0ddd9b4737ecb53f5d5705c72`, revisão de 483 arquivos. Não repetir o pacote anterior nem abrir novas baterias como requisito automático. A aprovação física/auditiva não foi inventada. Usar o novo recibo como baseline.

**Executado em 16/10 com autorização manual:** EXE gerado e disponibilizado em `entrega/PemaraVideoStudio-2026-10-16/`, conteúdo conferido e jornada curta aprovada. [Recibo real](reports/ENTREGA-EDITOR-2026-10-16.json). Não reiniciar testes amplos nem repetir esta entrega sem mudança concreta. As funções e critérios contratuais ainda abertos permanecem identificados no plano mestre; esta entrega não os aprova por inferência. A autorização manual não altera a agenda diária nem libera controle da tela.
