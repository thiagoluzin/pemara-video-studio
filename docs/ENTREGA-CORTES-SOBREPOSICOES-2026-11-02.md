# Cortes de Programa em sobreposições e transições — 02/11/2026

Esta entrega liga a exclusão por texto e a extração geral da timeline a um planejador de intervalos do Programa. Ele preserva os contribuintes das transições em fontes editáveis por faixa, com grafos aninhados independentes. Não assa mídia nem encapsula mixer, master ou legendas dentro de uma composição única.

O recibo final de pacote, instalação e provas está em [ENTREGA-CORTES-SOBREPOSICOES-2026-11-02.json](reports/ENTREGA-CORTES-SOBREPOSICOES-2026-11-02.json). Os negativos e arquivos privados deste trabalho ficam em `artifacts/splice_delivery_20261102/`; os fontes anteriores foram preservados em `before/`.

## Comportamento entregue

- Exclusão de frase do Programa durante dissolve; exclusão de todas as ocorrências de uma frase de arquivo em uma única publicação e grupo de histórico.
- Extração geral da timeline converte cada segmento selecionado da régua para o Programa e une aliases uma vez. Um intervalo que cruza a quebra do relógio pode representar dois intervalos separados do Programa; ambos são resolvidos antes da publicação.
- Clipes retidos preservam a amostragem, curvas e os contribuintes originais da faixa. Fontes, fontes aninhadas, donos, clipes, suportes e relações internas ganham identidades independentes entre fragmentos.
- Mixer, buses, grade, timecode e legendas permanecem na raiz. Controles locais da Fonte são restaurados ao abrir e sair; efeitos de faixa locais continuam valendo na composição da raiz, antes dos efeitos herdados da faixa externa.
- A/V originalmente separado permanece válido dentro das fontes. Seus leitores de áudio ficam nas faixas originais da raiz, agrupados com o leitor de vídeo do mesmo fragmento, preservando os faders e o roteamento externo.
- Overlays ficam editáveis na raiz. A amostragem visual retém os intervalos da animação original, sem reiniciar fade, posição ou opacidade na emenda. Keyframes expostos na edição usam o tempo local retido; alterações são convertidas de volta ao relógio visual original. Uma mudança explícita de fonte/velocidade reinicia esse contexto de amostragem para a nova configuração.
- Undo/redo restaura também o escopo de controles quando o usuário está com uma Fonte aberta. Uma falha na gravação ou no commit do histórico tenta restaurar os bytes do projeto, as revisões e a pilha anteriores; uma falha na recuperação bloqueia o histórico com erro explícito.
- Um único quadro retido de uma fonte capturada continua válido; ele não é descartado pelo limite antigo de 40 ms dos clipes aninhados.

## Evidências

24 cenários novos focados, com retomadas apenas dos caminhos alterados, e 37 regressões pertinentes passaram. Incluem dois níveis de sequências, dono de composição achatada, duas faixas, sobreposição livre, alfa, A/V separado, locks, fontes independentes, um quadro retido, efeitos locais, overlays, keyframe após a emenda, split posterior e falhas antes/depois de salvar ou registrar undo.

Três casos adicionais verificam a mensagem de memória da voz por CPU. Durante a conferência do pacote, o executável anterior apresentou `AttributeError` ao tratar a recusa de RAM (`EditorSuiteError` não possui `.message`). O tratamento usa agora `str(exc)`, sem mudar os mínimos de memória, o timeout ou a admissão de dispositivo. Os negativos de prontidão e a comparação anterior foram preservados; esta entrega não aprova geração neural ou prontidão por mera presença dos recursos.

A jornada `--program-splice-check PROJECT_DIR --data-dir PERFIL_PRIVADO_NOVO` usa o Main.qml real em modo offscreen e um projeto privado retido, sem transcrição neural. Ela aciona o botão de exclusão, compara NUT/FFV1/PCM com um recorte independente do original, exige undo/redo exatos, abre uma Fonte aninhada pelo controller de projeto, edita pelo comando da timeline e verifica que o outro fragmento não mudou. O resultado também é exportado em H.264/AAC e decodificado integralmente.

Na jornada de desenvolvimento: 99 quadros, 158.400 amostras a 48 kHz e 3,3 segundos após excluir 1,4–1,6 s. Erro RGB médio zero; erro PCM RMS aproximadamente `1,51e-10`. O recibo distingue esta prova dos ensaios do próprio executável empacotado.

O master permanece um controle global aplicado depois da nova montagem. A referência do master com ganho alto recorta o sinal anterior à finalização e reaplica o master inalterado, conforme o redesenho registrado no AGENTS. Não exige ressuscitar o estado DSP global do trecho removido. Timecode global acompanha a nova timeline.

## Limites preservados

Não representa aprovação de toda a matriz F04.06, de VFR/FPS/rampas/efeitos temporais arbitrários, desempenho em projetos longos ou de todas as combinações de seleção por faixa e contexto de fonte. Extração geral da raiz e exclusão por texto usam o novo planejador; operações com `compositionPath`, `trackIds` ou seleção explícita de tipos de faixa conservam seu escopo anterior. Guardas de revisão, estrutura, limites e travas continuam ativas.

Achatar mapped público continua bloqueado. O editor completo e os aceites físicos/auditivos continuam abertos. Não houve tela, entrada nativa, microfone, reprodução audível, corpus, stress, suíte integral, instalação de modelo/driver ou integração de API externa.

## Skill e agentes

Foi criada e validada a skill de projeto `.agents/skills/pemara-editor-delivery/SKILL.md`, com papéis reutilizáveis em `references/agent-roles.md`. Três agentes participaram de criação da skill e revisões de edição/render. Um único integrador alterou os fontes de produto; os revisores trabalharam em leitura. A instalação global da skill foi recusada pela ACL do Windows, sem alteração de permissões; a skill está instalada no projeto.
