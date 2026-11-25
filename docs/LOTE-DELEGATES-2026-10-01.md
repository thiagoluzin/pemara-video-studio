# Gestos, foco e encerramento da timeline — 01/10/2026

Estado: reparos implementados e validados na candidata nos cenários abaixo. Gate completo: **2.340 aprovados, um ignorado, zero falhas/erros**. O editor completo e os critérios amplos F04/F05 permanecem abertos.

## Problemas e comportamento final

Atualizar uma faixa recriava os componentes QML de todas as faixas e clipes. Isso perdia o foco do Sync Lock e interrompia sliders; após a gravação, callbacks de arrasto ainda tentavam limpar uma prévia em um delegate destruído. O ensaio anterior registrou o erro de `resetPreview` e Espaço acionou transporte em vez do botão.

`Timeline.qml` mantém o modelo de IDs das faixas enquanto identidade e ordem permanecem iguais; seus dados continuam ligados ao controller. `TimelineTrack.qml` faz o mesmo para os IDs dos clipes. Mudanças estruturais continuam reconstruindo os componentes necessários. Não existe uma segunda cópia autoritativa do projeto na interface.

Nos três MouseAreas de `TimelineClip.qml`, limpar a geometria de prévia ocorre antes do commit/cancelamento que pode destruir o componente. `preventStealing` impede o Flickable de tomar um gesto de edição para rolar a timeline. A regressão de mouse mostrou esse cancelamento após o primeiro movimento; a correção passou também no movimento que troca a ordem dos clipes.

O encerramento desktop agora destrói explicitamente o motor QML antes de liberar os controllers. Um teste em subprocesso executou `run_desktop`, abriu projeto, criou texto e fechou a janela: falhou antes com bindings em controllers nulos e passou após a correção, sem avisos. A sessão empacotada também fechou sem esses avisos. Isto cobre o encerramento normal; não homologa todas as falhas de inicialização/recuperação.

Módulos envolvidos: timeline QML, track/clip delegates, TimelineController e seus comandos/modelo, preview/player, `desktop/window.py` e runner de afetados. O núcleo e a matemática de recortes não foram alterados neste lote. Foram incluídos acoplamentos explícitos de `TimelineClip.qml` e `window.py` no runner.

## Testes e pacote

- Seis cenários direcionados passaram: Sync Lock por mouse/teclado após refresh/undo; aparar entrada/saída; mover; reordenar com destruição de delegate; fader contínuo com histórico agrupado. Gestos QTest pressionam, movem e soltam o MouseArea inteiro; undo/redo e ausência de avisos são verificados. [XML](reports/DELEGATES-GESTOS-2026-10-01.xml).
- Regressão separada de encerramento real em subprocesso passou. [Antes](reports/DELEGATES-ENCERRAMENTO-ANTES-2026-10-01.log), [resultado](reports/DELEGATES-ENCERRAMENTO-2026-10-01.xml).
- Afetados rápidos passaram em 86,5 s; afetados com lentos: 17 módulos, 436 testes, zero falhas/erros/ignorados, runner 107,7 s. [Log rápido](reports/DELEGATES-AFETADOS-2026-10-01.log), [XML lento](reports/DELEGATES-AFETADOS-LENTOS-2026-10-01.xml).
- Gate completo: 2.341 coletados, 2.340 aprovados, um ignorado, zero falhas/erros; XML 1039,126 s, runner 1041,3 s. O ignorado exige modelo local ausente. [XML](reports/DELEGATES-SUITE-FINAL-2026-10-01.xml), [log](reports/DELEGATES-SUITE-FINAL-2026-10-01.log).
- Ruff dos fontes/testes do lote, compilação Python e `git diff --check` passaram. QML e slots constam da fumaça dos afetados. Harnesses antigos ainda geram avisos de desmontagem; a suíte verde não equivale a log limpo de todos os harnesses.

Candidata: `dist_release_candidate_20261001_delegates/PemaraVideoStudio.exe`, 205.260.509 bytes, SHA-256 **`4D16693C04FA497740C08E97C660930A6C4B0F18C278B5118BE6E6A789014CD7`**. Build incremental terminou em 189,6 s; oito módulos relevantes tiveram bytecode conferido contra fontes atuais e todos os 34 QML coincidiram integralmente; nenhuma dependência obrigatória ausente. [Build](reports/DELEGATES-BUILD-2026-10-01.log), [bundle](reports/DELEGATES-BUNDLE-2026-10-01.json).

O checkpoint empacotado passou importar, split, volume, salvar/reabrir, exportação e playback. FFprobe e decode integral confirmaram H.264 854×480/30 e AAC mono, A/V de 2 s no perfil quality deste checkpoint. [Resultado](reports/DELEGATES-CHECKPOINT-FINAL-2026-10-01.json), [mídia](reports/DELEGATES-CHECKPOINT-MIDIA-2026-10-01.json). A primeira execução terminou e gerou mídia, mas o shell não capturou stdout da aplicação sem console; seus arquivos de saída vazios não foram tratados como aprovação. Após verificar os processos encerrados, a repetição em outro perfil usou redirecionamento explícito com Start-Process.

O executável principal não foi substituído; hash observado **`AB71F5BAB50889EAAF11F20D91741036E3E7EFFF2B32B14B33D6961FCB9285AF`**. Não usar candidatas anteriores como se contivessem este reparo.

## Janela física e arquivo final

Aplicada a skill [Computer Use](<C:/Users/PEMARA TECH/.codex/plugins/cache/openai-bundled/computer-use/26.928.31416/skills/computer-use/SKILL.md>). Perfil de ensaio separado, fixture de dois clipes e fonte gerada, sem alterar projetos do usuário.

Clique em Sync Lock V1 seguido de Espaço, Espaço, Ctrl+Z e Espaço manteve o controle funcional; a flag foi respectivamente true/false/true/false/true e o transporte permaneceu parado. Não houve recolocação manual de foco. [Captura](../artifacts/delegates_20261001/native/space-toggle.jpg).

O arrasto da saída do primeiro clipe alterou a fonte `0..1` para `0..0,6`; o seguinte iniciou em `0,6`, preservando fonte `1..2`. Undo restaurou exatamente os clipes iniciais e redo restaurou os recortes. O fader V1 chegou a 1,53; uma operação de undo retornou a 1 sem desfazer o trim. [Estados e asserções](reports/DELEGATES-NATIVE-2026-10-01.json), [trim](../artifacts/delegates_20261001/native/trim.jpg), [redo](../artifacts/delegates_20261001/native/redo.jpg), [fader](../artifacts/delegates_20261001/native/fader.jpg).

Baseline antes de abrir o projeto: revisão 6. A abertura/descoberta de streams acrescentou uma revisão; a sequência capturada dos gestos começa em 8, avançando até 17. O gesto de trim ocupou uma revisão; QTest também verificou uma entrada de histórico por edição e agrupamento de movimentos do fader.

Exportação iniciada na interface com TV box 480p, CPU. A janela mostrou 100% e vídeo pronto. Resultado H.264 854×480/30, AAC estéreo, A/V de 1,6 s. Todos os 48 quadros foram comparados com a concatenação independente `0..0,6 + 1..2` da origem; maior erro médio 2,328/255. FFT confirmou aproximadamente 440 Hz e razão RMS 0,496 preservou volume 0,5 do primeiro clipe. SHA-256 do MP4 `C32179FA1FB7F538A7E6C69166718197EECEA2B9F10237B69287191992FB643E`. [Verificação](reports/DELEGATES-NATIVE-MIDIA-2026-10-01.json), [captura](../artifacts/delegates_20261001/native/export.jpg).

A janela foi fechada pela interface e os processos da candidata encerraram. O `pvs.log` desta sessão ficou sem WARNING/ERROR, incluindo o fechamento; o monitor continuou registrando mensagens Qt de informação. Não foi apenas silenciado o erro de controller nulo.

## Jev e próximas pendências

Jev foi usado pelo agente conforme a skill TypeSafe e a [API atual](https://docs.typesafe.ai/api), com quatro julgamentos independentes. Credencial JSON decodificada e carregada somente no processo da revisão; nenhum segredo no editor/Windows/repositório. `jev-1.13.0`: foco sustentado 0,61; gesto/encerramento 0,87; toda timeline homologada 0,05; editor completo 0,13. A avaliação de foco é incerta e recebeu apenas um resumo; os estados, gestos e testes são as evidências objetivas. Estes valores não são percentual de acabamento nem substituem gates. [Revisão](reports/JEV-DELEGATES-2026-10-01.json).

Próxima frente: recortes de sequências aninhadas, duração real com velocidade, split temporal e automação; depois monitor/dynamic/JKL trim (328–330). A expansão atual escala duração da filha em vez de respeitar a janela da fonte, e a normalização zera a entrada. F04/F05, projetos longos, composição, multicam, IA/busca e release completo continuam abertos. A reordenação foi exercitada em QTest; o ensaio físico deste lote cobre trim, foco e fader, não toda a matriz da timeline.

Foi iniciado o diagnóstico executável dessa próxima frente com a fonte real gerada de 2 s, em projetos de ensaio separados. Três falhas foram reproduzidas: pedir a janela `0,5..1,5` mantém `0..2`; dividir o aninhado em 1 s cria duas janelas `0..1`, repetindo o início; aninhar uma filha com velocidade 2× cria duração de 2 s em vez de 1 s. [Reprodução](reports/NESTED-REPRODUCAO-2026-10-01.json), script `artifacts/delegates_20261001/probe_nested.py`. A reprodução confirma pendências, não aprova esses recursos; o gate anterior não exercitava esses contratos.

Nenhum agente, commit ou automação criado; trabalho existente preservado.
