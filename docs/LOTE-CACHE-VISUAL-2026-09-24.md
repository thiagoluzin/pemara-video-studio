# Cache local de efeitos espaciais — 24/09/2026, noite

Estado: **validado nos cenários descritos e entregue em 25/09/2026 às 00:42 de Brasília**. Retomada autorizada pelo usuário com “PC TA LIVRE PRA VC”, iniciada em 24/09 às 23:29. Nenhum commit criado; alterações anteriores preservadas. O clone completo continua pendente.

Executável principal: `PemaraVideoStudio.exe`, SHA-256 **`C8B922E17D6367055F1624E0A893225DDB38F56A6CAA1ED66F6F2E913FE3BFEB`**. Candidata validada: `dist_release_candidate_20260924_visual/PemaraVideoStudio.exe`. Backup anterior: `PemaraVideoStudio_20260924_pre_cache_visual.exe`, SHA-256 `23E7FB626DCF8209FFC3C300BEAEAC465B5CE43C2E68AA583BC150EDCB9A9EAA`. Cópias conferidas por hash; `build/cache_visual_20260924/delivery.json` registra a promoção.

## Escopo e dependências

O cache por trechos já reutilizava texto/legenda, mas qualquer mudança no vídeo alterava a chave global. Agora os campos `effects` e `fillFrame` do clipe podem ser dependências locais. As bases sem texto também incluem esses campos locais, evitando reaplicar legendas sobre uma imagem antiga. A chave do áudio contínuo não muda quando só esses campos visuais mudam.

A prova de independência é deliberadamente limitada:

- Uma faixa de vídeo ocupada, começando em zero, sem sobreposições entre clipes.
- Cortes e posições alinhados ao frame sem deslocamento adicional na escrita de seis casas decimais do grafo FFmpeg; velocidade 1, sem reverse, freeze, rampas, interpolação temporal ou transições. Por exemplo, cortes em frações de 1/60 que não são exatas nessa escrita conservam a invalidação global; ampliar esses casos exige normalizar o relógio do render.
- Somente os seis efeitos espaciais auditados: brilho, contraste, saturação, desfoque, temperatura e vinheta. Efeitos de mestre/faixa/ajuste desconhecidos também impedem o caminho local.
- Fontes de vídeo com FPS igual ao projeto e grade de timestamps CFR confirmada por FFprobe, para H.264/HEVC; imagens não precisam de grade de pacotes. FPS médio sozinho não é aceito. Fontes sem prova, VFR, origem deslocada, timestamps ausentes/repetidos ou clipes que excedem a fonte usam invalidação global.
- A prova de pacotes é reutilizada por caminho/tamanho/mtime/FPS, com limite de 128 entradas em memória. Sondagens têm timeout e orçamento por planejamento; falha da otimização não bloqueia o render global.
- Uma margem de um frame invalida também vizinhos tocados pela borda.

Estrutura, split/trim/ripple/delete, fonte, grade, áudio e efeitos não auditados continuam conservadores. Transições e várias faixas exigem uma etapa própria. Os trechos alterados ainda são gerados pelo grafo completo até sua janela; este lote não elimina o custo do prefixo nem a remontagem do MP4.

O formato de identidade do cache passou para versão 4. O primeiro uso dos trechos após a atualização pode exigir nova preparação. Os arquivos e projetos existentes não são apagados; caches antigos continuam sujeitos ao orçamento LRU de 2 GiB.

## Módulos

- `backend/editor_core/preview_cache.py`: elegibilidade local, prova de timestamps, identidade por intervalo e metadados.
- `tests/test_preview_dependencies.py`: provas puras, fallback, identidade do áudio e substituição da fonte.
- `tests/test_preview_cache.py`: render real, emendas, Total/1/2, desfazer/refazer e comparação de imagem/áudio.
- `tools/testes_afetados.py` e `tests/conftest.py`: inclusão das novas provas no ciclo rápido.
- `desktop/qml/Player.qml` e `tests/test_commands_desktop.py`: retenção do último quadro no fim da prévia, com limpeza explícita quando a composição é invalidada. Suporte confirmado no `plugins.qmltypes` do QtMultimedia instalado (`endOfStreamPolicy`, `KeepLastFrame`, `clearOutput`); validação nativa descrita abaixo.
- `packaging/requirements-desktop.txt`: mínimo PySide6/Qt 6.9 para esses recursos (revision 1545 no qmltypes); ambiente/bundle deste lote usa 6.11.2. Corrigidos também nomes inválidos com espaços (`python - mpv` e `opencv - python - headless`); as quatro linhas passaram no parser `packaging.requirements.Requirement`. Nenhuma dependência do aplicativo foi instalada ou alterada na `.venv`. `psutil` foi colocado somente na pasta de diagnóstico em `build/` para ler o nome do teste ativo, sem integrar o aplicativo ou o bundle.

## Validação

Artefatos em `build/cache_visual_20260924/`. Os testes direcionados de brilho passaram em Total/1/2, inclusive reconstrução de 1/3 trechos, mudança visível de pixels, comparação com render integral, áudio e restauração por undo/redo. A versão com prova CFR também passou os dois casos em 53,86 s. O gate final incluiu encaixe em quadro quadrado, os demais efeitos espaciais e testes conservadores adicionais.

- Gate dos afetados com lentos: seis módulos, **código 0 em 441,9 s** (`affected_slow.log`), incluindo render de efeitos/encaixe em Total e 1/2, desfazer/refazer, emendas, texto, transições, corrupção, cancelamento e QML/slots. Avisos de depreciação do TestClient/AnyIO, sem falhas.
- Provas puras finais: **34 casos passaram** (`dependencies_final.log`), incluindo fallback adicional para arredondamento de timestamps; essa guarda passou também no gate completo.
- **Suíte completa: código 0 em 1412,1 s (23min32s)**, `suite_completa.log`. Avisos de depreciação TestClient/AnyIO, sem falhas. Build e verificação de mídia coincidiram com parte da execução; o tempo não é um benchmark de duração da suíte isolada.
- Ruff, compileall e manifesto final de fontes passaram. Os 37 arquivos registrados em `source_manifest.json` permaneceram iguais após a validação. Benchmark real corrigido abaixo.

### Revisão do método de medição

Os primeiros tempos de `benchmark.json` (346,317 s frio; 189,887 s efeito; 172,241 s referência; 129,249/127,695 s undo/redo) **não são referência de desempenho do aplicativo**. O laço de acompanhamento usava `QTest.qWait(50)`, e a instrumentação registrou forte interferência dessa espera na execução dos workers. O diagnóstico em `warm_profile.txt` inclui inclusive uma reconstrução conservadora após a prova opcional expirar; parte final desse diagnóstico coincidiu com testes de QML. Não usar seu tempo como benchmark isolado.

A medição foi repetida com `app.processEvents()` e `time.sleep(.05)`, configuração Sem IA isolada e projeto novo em `measured/`. Os dados preliminares foram preservados. A comparação de desempenho usa somente os resultados dessa repetição.

- Retenção do quadro: 14 testes direcionados QML/slots passaram; sete módulos afetados passaram com lentos em **34,5 s** (`ui_affected.log`). Inspeção nativa passou, descrita abaixo.

### Medição corrigida, concluída às 00:17 de 25/09

`measured/benchmark.json`: montagem Full HD 1920×1080/60 fps, **492 s (8min12s)**, doze usos de 41 s de um take H3. O trecho 477–479 s recebeu brilho +0,15, com legenda sobreposta. Mesma fonte e composição para a referência integral. Projeto isolado, Sem IA; nenhum outro teste, build ou render desta tarefa durante a medição (apenas leituras/revisão e uma checagem estática breve).

| Operação | Tempo total do job | Trechos reaproveitados | Áudio |
|---|---:|---:|---|
| Preparação inicial | 158,304 s | 0/123 | preparado |
| Aplicar brilho no trecho | 50,318 s | 122/123 | reaproveitado |
| Referência integral com efeito | 172,548 s | sem segmentação | renderizado |
| Desfazer | 20,757 s | 123/123 | reaproveitado |
| Refazer | 17,035 s | 123/123 | reaproveitado |

A edição específica levou cerca de **71% menos tempo** que a referência integral. Os tempos incluem o job até a conclusão, excluindo a cópia posterior do artefato para preservação. Uma passagem por caso, sem estatística de repetições; não representa qualquer projeto longo. O custo do prefixo e da leitura/remontagem continua relevante. Verificação de quadros/áudio, gate completo, build e interface nativa passaram.

O gate completo incluiu render real de todos os seis efeitos permitidos, comparação com referência e undo/redo. Brilho e encaixe também cobrem divisor 2; o encaixe usa projeto quadrado para tornar a diferença observável.

### Arquivos finais e interface — evidências já concluídas

- Os três arquivos (frio, efeito local e referência) têm 29.520 quadros, 1920×1080/60 fps, duração 492 s; FFprobe e decodificação integral com `-xerror` passaram, sem stderr de erro.
- Comparação integral: SSIM All **0,980612** (limiar pré-definido >0,98). Nos 60 quadros amostrados em janelas ao redor das bordas e do efeito, erro médio absoluto máximo **2,192/255**, abaixo do limite 8. A imagem é recodificada; não se afirma identidade de pixels.
- Áudio estéreo em cinco janelas de 1 s: correlação mínima **0,993632**, RMS de diferença máximo **0,010557**; todos os dez casos passaram os limites >0,98/<0,02. Brilho no quadro 478 s aumentou a média em **42,364/255**, comprovando que não foi exibido cache antigo.
- O script de verificação teve um erro de argumento do próprio harness (`-t .2`, recusado pelo FFmpeg). Corrigido para `0.2` e retomado após as decodificações/SSIM já concluídas. Resultado final `measured/validation.json: ok=true`, `validation_final.log`. Não houve correção adicional no produto por esse erro do script.
- Build passou em **479,856 s**, simultânea à suíte/verificação, sem uso desse tempo como benchmark do editor. Bundle inspecionado: 1.760 módulos e QML, incluindo a prova local e `KeepLastFrame`/`clearOutput`.
- Checkpoint do EXE: `ok=true`; importação, timeline, split, volume, reabertura, exportação e reprodução passaram. H.264/AAC 854×480, 2 s; FFprobe e decode final passaram (`checkpoint_ffprobe.json`, `checkpoint_decode.log` vazio).
- Interface nativa em perfil isolado, projeto curto H3 de 41 s: abriu com 11/11 trechos; seleção 17–19 s e seek perto de 18 s; adicionar Brilho pelo inspector limpou o quadro antigo durante composição e exibiu quadro visivelmente mais claro, 10/11 trechos reutilizados, áudio reutilizado (job `15d47b916e344b84b648a379a0653250`). Desfazer restaurou a imagem e refazer restaurou o brilho, ambos 11/11. No fim em 00:41, último quadro permaneceu visível; K adicional preservou o fim; Reproduzir reiniciou em 00:00 com a imagem correta. Capturas da sessão Computer Use e logs documentam a inspeção.
- Montagem longa aberta no EXE com **123/123 trechos reutilizados** e áudio reutilizado (job `29ad89c08b8f4325a1e7cb97db7f264e`). Seek em 07:57,5 exibiu brilho e legenda “H3 - efeito local”; reprodução a partir de 08:09,2 chegou a 08:12 e conservou o último quadro. Troca de projeto zerou os contadores e limpou a imagem anterior. Janela fechada via Alt+F4 ao terminar.

Hardware registrado em `hardware.json`: CPU reportada pelo sistema como `Genuine Intel(R) 0000 @ 3.40GHz`, 8 núcleos/16 threads; cerca de 32 GB RAM; diretório D: no SATA Samsung HD502HJ; RTX 5060 Ti, driver Windows 32.0.16.1088. O benchmark usou encoder CPU. Não extrapolar para NVENC/4K ou outras máquinas.

O material permanece Full HD. Este lote não homologa 4K/HDR, projetos de horas/centenas de fontes ou todos os efeitos existentes. O clone completo continua pendente.
