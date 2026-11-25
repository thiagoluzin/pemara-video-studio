# Prévia composta — 24/09/2026

Estado: lote validado e promovido ao EXE principal. O produto inteiro continua em desenvolvimento.

## Defeito reproduzido e alteração

O monitor escolhia um único arquivo da timeline. No cenário com vídeo base, overlay reduzido, legenda, grade global e música, o monitor mostrava o overlay vermelho em tela inteira. A exportação já compunha as camadas corretamente.

O desktop agora usa o renderizador de prévia existente no backend, que compartilha o grafo de composição da exportação. `PreviewController` coordena debounce, job, cancelamento, progresso, erro e cache. A imagem e o áudio compostos entram no mesmo decoder Qt. As legendas queimadas não recebem uma segunda camada QML.

O cache identifica versão do pipeline, projeto, revisão, divisor de resolução e tamanho/data de modificação dos arquivos de origem. Mudar a edição invalida a imagem anterior; um job antigo não pode entregar a nova revisão. Cada arquivo tem metadados de resolução, FPS e mapa de tempo. A geração não altera a revisão do projeto. O vídeo é ocultado enquanto o cache atual está indisponível, inclusive quando o Qt retém internamente o último quadro.

Total, 1/2, 1/4 e 1/8 passam a alterar as dimensões do arquivo de prévia e do decoder, preservando o FPS do projeto. A composição acontece na geometria do projeto e a redução é aplicada ao final: compor diretamente na resolução menor aumentava proporcionalmente fontes com mínimo em pixels e poderia alterar efeitos/máscaras. Isso reduz o trabalho de encode/decode, mas ainda não reduz o custo da composição dos efeitos. O modo legado da API mantém o limite anterior de 480 pixels / 24 fps quando não há divisor explícito. A exportação conserva sua configuração própria.

O playhead usa a posição do decoder e converte o mapa temporal do render nas sequências com transições. O seek pausado decodifica um quadro com áudio silenciado. O fim normal do arquivo deixa de cair no aviso de timeout de carga.

Também foram ligados os dados do projeto à barra de estado e reorganizados os cartões da biblioteca em duas linhas, para dar espaço ao nome da mídia. A barra de ferramentas do monitor passa a quebrar linha quando o painel estreita. O tamanho de cache exibido inclui os arquivos de prévia do projeto.

## Evidências executadas

- Ruff geral passou; `git diff --check` sem erro de whitespace.
- Afetados rápidos: 26,0 s, código 0.
- Afetados com lentos: 42,3 s, código 0; 294 testes, incluindo os três novos testes de prévia.
- `tests/test_preview_desktop.py`: FFmpeg real e QVideoSink Qt. Comparação do quadro inteiro com exportação, incluindo texto; erro médio de RGB inferior a 4 e diferença nos pixels amostrados até 10. FFT verifica tons de 440 e 880 Hz tanto no cache quanto na exportação.
- Resolução Total → 1/2 → Total: 640×360 → 320×180 → reutilização do cache. FPS 25 preservado e revisão inalterada.
- Mudança de grade, cancelamento, retry, mudança do timestamp da fonte, troca de projeto, seek pausado e término da reprodução cobertos. Retry com o arquivo aberto no decoder validado no Windows.
- Transição entre dois clipes: duração de saída 3,5 s para timeline de 4 s; seek em 3 s posicionado em 2,5 s do arquivo; fim da reprodução em 4 s da timeline.
- Teste QML de reset de painéis passou após substituir a espera fixa de 30 ms por espera limitada pela condição de layout. O caso havia falhado sob carga e passado isolado.
- Gate completo: 678,6 s, código 0. Ajustes finais da inspeção nativa e redução após composição passaram os afetados com lentos em 59,0 s (código 0). Não foi repetida a suíte inteira a cada edição. Há avisos de depreciação de Starlette/httpx/anyio; não houve falha de teste no gate.
- Cinco testes finais de `test_preview_desktop.py` passaram isoladamente após ampliar a cobertura: timestamp do QVideoFrame no seek de 0,8 s, divisores 1/4 e 1/8 e mídia temporariamente ausente com recuperação automática. Em 1/8 o arquivo codificado é 80×44 (dimensões pares); o decoder aplica o SAR e entrega imagem 80×45 para manter 16:9.
- Teste QML adicional confirma que o VideoOutput fica oculto durante composição e invalidação, voltando apenas com a composição atual.

Experimento preservado em `build/validacao_preview_20260924/probe_preview.py`; resultados em `parity/result.json`, `preview-decoder.png`, `export-frame.png` e `out/`. O centro agora é RGB 91/106/122 no decoder e 90/105/121 no export; antes era 255/0/0 no decoder. FFprobe confirmou H.264, 640×360, 25 fps, AAC mono 48 kHz, 2 s.

## Limites e próximos critérios

- Esta solução prepara a timeline inteira em segundo plano. A edição pode continuar durante o job, mas a imagem atualizada exige terminar a composição. Ainda é necessário cache por trechos e medição em projetos longos/4K para interação mais rápida.
- A prévia composta exige uma imagem ou vídeo na faixa de vídeo, como o renderizador atual. Projetos só com áudio/texto continuam no caminho anterior. Não declarar paridade nesses casos.
- A comparação cobre mídias sintéticas curtas. Não homologa automaticamente todos os efeitos, máscaras, HDR, formatos, multicâmera, sequências aninhadas ou decodificação por hardware.
- O mapa de transições preserva o comportamento existente do export, que encurta a saída. A ambiguidade de tempos na região de overlap ainda exige decisão de produto/modelo de timeline.
- A resolução pausada ainda usa o mesmo divisor da reprodução. O fingerprint usa metadados do arquivo; alteração de bytes preservando tamanho e timestamp exige Atualizar prévia.
- A poda automática guarda duas prévias recentes e tolera arquivo ainda aberto pelo decoder no Windows. O comando de limpeza de cache de mídia existente ainda abrange thumbnails/waveforms/proxies; falta integrar a limpeza explícita de prévias e limites por espaço ao fluxo completo F05.
- Os demais fluxos e 52 itens históricos do plano continuam com seus critérios próprios; este lote não encerra o clone.

## Entrega do executável

- Build final: `dist_release_candidate_20260924_preview/PemaraVideoStudio.exe`, concluída em 191,2 s. Bundle validado com 1.759 módulos, QML e símbolos novos.
- Checkpoint final do EXE: importação, timeline, split, volume, reabertura com dois clipes, exportação e reprodução, código 0. FFprobe: H.264, 854×480, 30 fps, AAC mono 48 kHz, 2 s. Logs `checkpoint-final.log/.err` e `ffprobe-checkpoint-final.json`.
- Inspeção nativa do EXE final: projeto sintético em perfil Sem IA, composição visível, Atualizar prévia ocultando o quadro antigo e retornando o atual, Total → 1/2 com dimensões corretas e texto proporcional. Cache mostrou 72,6 KB; barra de estado 640×360 / 25 fps. Divisor arrastado na primeira build permaneceu na posição ao reabrir a final; toolbar quebrou linha sem perder controles e nomes da biblioteca ficaram legíveis. Na primeira build do lote também foi verificado play até 2 s sem timeout falso.
- Logs finais da UI sem Traceback, ReferenceError, TypeError ou erro QML. Janela de validação encerrada após a conferência.
- Promovido para `D:\Pemara_editor\PemaraVideoStudio.exe` com hash SHA-256 **E0FFFA04131839756CC6B9D914631509277B18CABA76A3E37A6D9B28002AEFBF**, idêntico à candidata testada.
- Backup do lote anterior: `PemaraVideoStudio_20260924_pre_previa_composta.exe`, hash **A94608193DDF40BD0857168087979E7AF0148F80F8D87A74712D5E3CC5AEC99A**. Backups anteriores preservados.
- Ambiente medido: CPU reportada como Genuine Intel 0000 @ 3,40 GHz (8 núcleos / 16 threads), RAM 31,6 GiB, RTX 5060 Ti, driver 32.0.16.1088. Dados em `hardware.txt`; isto não constitui benchmark 4K.

Os artefatos de validação ficam em `build/validacao_preview_20260924/`. As imagens anteriores em `parity/` documentam a comparação em Total; a última inspeção nativa e os cinco testes usam a revisão final do pipeline.
