# Vistas de membros e janela da composicao — prototipo isolado

Esta revisao esta em `artifacts/composicao_herdada_20261001/projection_stage/`. Nao foi aplicada a raiz nem ao comando publico de Achatar. O contrato completo de tempo/gestos e o editor continuam em implementacao.

O renderer e as vistas agora compartilham `composition_context`: a filha e montada dos membros vivos completos, e a janela/reverse/rampa/freeze do pai e aplicada depois dessa composicao. Modo `mapped` conserva a janela do pai; o comportamento de grupos inteiros da revisao anterior permanece separado. Nenhuma lista de membros e persistida na metadata da composicao. Mudar arquivo/fonte/efeito de um membro alimenta o contexto seguinte, sem copiar conteudo antigo oculto.

`CompositionView` guarda IDs de vista/membro e caminho de grupos, intervalos na saida e no relogio do membro/fonte. Fragmentos de rampa apontam para a mesma identidade viva; o gesto chega ao relogio correto. Membros fora da janela continuam acessiveis por seus IDs. Congelamento do pai retorna os contribuintes do quadro, sem escolher uma inversa temporal arbitraria; congelamento proprio do filho conserva o relogio editavel da espera.

A primeira ampliacao reproduziu dois erros de vistas: cauda coberta por corte seco aparecia como contribuinte, e quadro segurado para terminar xfade centralizado desaparecia. Reparo usa as mesmas cadeias/continuity runs, emendas e tolerancia de vazio do renderer. Intervalo normal da vista e separado do handle que segura o ultimo quadro. Nao recorta os membros para produzir o render. Fonte de um handle nao vira um instante editavel ficticio.

## Provas e revisoes

- Base isolada: 94 modelos/grafo/mapas passaram; quatro estados de referencia FFV1/PCM — crop dentro do fade, reverse, rampa e freeze — tiveram erro RGB/PCM zero em export e preview. Hashes em `reports/COMPOSICAO-VISTAS-PROTOTIPO-BASE-2026-10-01.json`.
- Bordas: 99 testes, dois defeitos de vistas reproduzidos e preservados em `COMPOSICAO-VISTAS-BORDAS-ISOLADO-2026-10-01.xml`. Replay de modelos passou depois do reparo; nao apagar a prova anterior.
- Revisao de oclusao/hold: 100 testes passaram sem falhas/erros/ignorados. Seis estados reais adicionam crop/freeze dentro do handle centralizado; 12 arquivos de export/preview com erro RGB/PCM zero, quadros 25/70/20/40/20/3. Resultado e hashes em `reports/COMPOSICAO-VISTAS-PROTOTIPO-REPLAY-2026-10-01.json`, midias em `projection_media_replay/`.
- Revisao seguinte retirou o limite artificial de oito grupos sinteticos. Modelos exercitam 2/8/9 niveis, com identidade/inversa mantidas. Gate afetado isolado 9690 passou **275 testes, zero falhas/erros/ignorados**; o XML confirma que executou tambem o ensaio nativo de seis estados (212,203 s), pois o runner de afetados habilita completos e o novo modulo ainda nao constava em PESADOS. A classificacao como pesado/FFmpeg foi corrigida depois, para os proximos loops rapidos. Ensaio adicional **85055 encerrou com codigo 0**: nove fronteiras sinteticas, 20 quadros/1 s em export/preview, RGB/PCM zero. Estado/hashes atuais em `reports/COMPOSICAO-VISTAS-ESTADO-2026-10-01.json`. Os fontes do nucleo permaneceram iguais entre 9690 e 85055; teste/runner receberam a nova prova/classificacao depois do gate anterior. Nao transferir hashes sem rastrear essas revisoes.

Jev foi usado somente no agente, conforme skill TypeSafe e documentacao atual da API/Noul. Julgou alinhamento da autoridade viva em 0,89, compartilhamento de relogio em 0,56 (incerto) e prova de recurso publico em 0,02. Registro `reports/JEV-COMPOSICAO-VISTAS-2026-10-01.json` refere-se a base anterior ao reparo de bordas. Julgamentos nao aprovam implementacao nem exprimem percentual de conclusao; medidas e testes prevalecem. Credencial permaneceu somente no processo do agente.

## Proximo trabalho obrigatorio

Separar mapeamento de bordas de edicao e amostragem de quadro: um handle de fonte invertida/retimada precisa corresponder ao quadro realmente segurado, nao ao endpoint continuo do arquivo. Fazer prova de pixels, FPS fracionario e fontes com FPS distinto. Resolver ripple coletivo em janelas mapeadas/zero/pre-roll; atualmente sourceOffset nao nulo nesse modo provoca erro explicito e ainda impede ativacao publica.

Integrar vistas e identidade inversa no modelo/controller/QML: selecao, playhead, Inspector, fontes fora da janela, contribuintes/freeze e espera, split/trim/ripple/roll/slip/slide/delete, undo/redo, audio/waveform e todas as saidas/cache. Substituir o Achatar legado com crop/reverse/ramp/freeze somente junto com esses gestos corretos. Completar settings/faixas/mix/grade/timecode/automacao herdados, contextos/transferencias, validacao de dados/erros/cancelamento, corpus amplo, gates, pacote e janela fisica. Nao reduzir o aceite aos seis casos do prototipo.

## Raiz preservada

Mapa/decimal da raiz passaram 575 afetados rapidos, 3 QML, 19 mapa/midia (34 arquivos) e 668 afetados lentos, zero falhas/erros/ignorados. Gate integral 65778 em execucao; 330 fontes congelados em `reports/COMPOSICAO-MAPA-INTEGRAL-ESTADO-2026-10-01.json`. Nao reiniciar por timeout, nao editar esses fontes e nao usar os gates desta raiz para aprovar o prototipo isolado. EXE preservado; nenhuma candidata nova.
