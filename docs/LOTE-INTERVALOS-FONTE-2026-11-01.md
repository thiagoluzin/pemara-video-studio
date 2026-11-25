# Intervalos na fonte — lote de 01/11/2026

Escopo autorizado: continuar a conclusão em segundo plano, sem tela/entradas/microfone/som, com testes mínimos. Sem integrais, afetados amplos, corpus ou stress. Nenhuma API/chave TypeSafe integrada.

O diagnóstico original recusava a faixa interna no Source Monitor. Insert/overwrite e extract trabalhavam sobre a lista física de clipes, sem o contexto de cada dono. O lote usa Workspace e OwnerScope: prepara donos como unidades, executa uma operação no relógio local e recompõe membros/descritores em um commit no projeto ROOT. ClipInsert/Overwrite/SourceAVAssembly transportam caminho, borda de entrada e ponto ROOT observado; extração transporta caminho/faixas/Sync Lock. Guarda a revisão observada antes de usar geometria e recusa sem escrever se ficar obsoleta.

Source Monitor oferece faixas internas com nomes dos ancestrais, mantém vídeo e áudio separado no mesmo contexto e usa Extrair In/Out para a faixa interna explícita. Marcas usadas são as da timeline; não confundir com o In/Out do arquivo da Fonte. Extração fecha no relógio da fonte: uma exibição reversa conserva esse relógio, não muda a direção do algoritmo. Janelas externas/canvas continuam fixos. Mudanças em marcadores internos ficam no descritor local, sem alterar marcadores ROOT.

A geometria reversa usa a borda final do trecho como entrada. Uma calibração limitada refaz candidatos a partir da mesma origem, nunca persiste tentativas intermediárias, e exige entrada visível na posição ROOT solicitada. Casos ambíguos ou que exigiriam início negativo recusam; cruzamento de zero e toda a matriz temporal permanecem abertos. FrameSamplingWindow é criado antes dos cortes, sem novo DSP/cache33/39. Curvas vazias são removidas antes do commit para corresponder ao histórico, sem arredondar valores temporais.

706 fontes/633 Python congelados, SHA do manifesto439b634413637ccebc0ef4122a3b370f3ac7a8bffd62b3aebae70148af0a8152. Ruff/compilação e30 focados, zero skips/falhas/erros:17 novos de contexto e13 regressões específicas ROOT/A/V. Não repetir gates dos mesmos bytes.

Mídia final própria media-final-r4: oito MP4 480p/210quadros/7s/30fps/H264/AAC, FFprobe/decode completo/hashes. QML offscreen real, composição reversa aninhada e testemunha ROOT. Inserir/sobrescrever produzem verde+990Hz na posição solicitada; extrair atravessa vermelho/azul e muda660→880Hz no trecho medido. Par A/V separado conserva RGB e PCM exatamente contra inserção embutida. Undo/redo modelo/RGB/PCM exatos, fontes sintéticas intactas e zero avisos QML. Não é escuta, dispositivo de áudio ou validação física Windows.

Negativos preservados: negative-r1 recusa original; focused-r2 falha de codificação UTF-8 na edição (nenhum teste executado); focused-r3/r4 diferença real de campos vazios no redo; media-r1/r2 fixture de faixas não normalizada e loop QML do botão adicional. Fixture normalizada e botão Extrair existente reaproveitado; sem relaxar comparação. media-r3 aprovou sete arquivos nos mesmos produtos; R4 acrescenta oráculo concreto de extração e par separado, oito arquivos.

Checkpoint: artifacts/interval_source_20261101/development-checkpoint.json. Pacote próprio release_interval-source-20261101-r1 instalado/distribuído, EXE SHA 8fa76a350633a88f3cd4cfad10391c747c38ceb710e6f1258ff8f76497aa9f50; próprio EXE essencial e backup passaram. Recibo docs/reports/ENTREGA-INTERVALOS-FONTE-2026-11-01.json SHA 78a51952751da3d883ad10f981b5800329e87afeaee98417bab712f22e81d5d7. Não confundir com a base b70e... preservada no backup.

F04.06/editor completo/voz continuam abertos; Achatar mapped público bloqueado. Demais combinações temporais, FPS/ordinais/transições/overlays/rampas/áudio variáveis e diagnóstico PCM inativo anterior não são aprovados por este lote.
