# Prévia 4K — busca na entrada — 27/09/2026

## Estado

**Entregue em 27/09/2026 às 07:48 (Brasília).** Executável principal:
SHA-256 `904F8CB895FB892F1A6E91E38BB1222DF3BA6D5D1C178606F2EA8BAFDC98CF23`.
Backup imediato: `artifacts/backups/PemaraVideoStudio_20260927_pre_seek.exe`,
SHA-256 `D03EA568C4D9413FF9F8E4D4E5B9FD072B4491CB72ED02D2930842CB73C42A50`.
O clone continua com as pendências do plano de conclusão.

Evidências: `artifacts/validation/20260927_seek/`. O status inicial do Git,
hash do EXE e cópias anteriores de `render.py`/`preview_cache.py` estão ali.
Nenhum projeto do usuário ou mídia original foi alterado.

## Alteração e limites

O grafo anterior abria cada ocorrência do vídeo no começo do arquivo e só
depois descartava o prefixo por `trim`. A prévia segmentada agora pode buscar
antes da decodificação de vídeo, mantendo um segundo anterior ao corte. O
`sourceStart` do grafo é compensado numa estrutura temporária; projeto,
histórico e relógio da timeline permanecem iguais.

A elegibilidade reaproveita a prova de CFR de todos os pacotes e a análise
conservadora do grafo: uma faixa, sem transição/retiming, cortes representáveis
na grade e efeitos espaciais auditados. A prova adicional exige H.264 em MP4
com origem zero, áudio ausente ou AAC-LC a 48 kHz e streams com origem zero.
Timeout, erro, aviso do FFprobe ou dados incompletos mantêm o caminho anterior.
Provas são limitadas por tempo e guardadas por caminho/tamanho/mtime da mídia.

O áudio de uma entrada com busca de vídeo é lido por outra entrada, **sem
busca**. O render de exportação não solicita essa otimização. Cache mantém
versão 5; promover requer comprovar equivalência da composição e do áudio.

## Tentativa rejeitada e correção

A primeira implementação aplicava a busca à entrada compartilhada de vídeo
e áudio. Passou com tons sintéticos, mas falhou no FF8: o hash do bitstream de
vídeo ficou idêntico, e o hash do PCM decodificado mudou. Resultados privados
`seek_*` e `benchmark_attempt1.json` ficam preservados como evidência de falha;
não usar esse perfil para entrega.

A diferença é compatível com estado do decoder AAC/PNS, que usa um gerador
pseudoaleatório persistente no [código do FFmpeg](https://ffmpeg.org/doxygen/9.0/aacdec__proc__template_8c.html).
Um pré-roll curto não comprova equivalência desse estado. Separar a entrada de
áudio preserva exatamente sua leitura anterior. Regressão ampliada com AAC de
ruído, além dos tons, compara todos os quadros e todas as amostras e verifica
que o grafo usa entradas de áudio sem busca.

## Protocolo real

FF8 ampliado de 1440p para UHD/60, 150,25 s, 9.015 quadros; não é captura 4K
nativa. Duas divisões em 72/76 s, brilho 0,15 no clipe intermediário. Perfis
isolados; medições sequenciais sem teste/build pesado concorrente. RAM é soma
do processo de medição e filhos, amostrada a cada 250 ms; não é VRAM.

Referência sem busca, cache versão 5: primeira composição **179,689 s**,
edição inédita **73,293 s**, 35/38 trechos reutilizados. A tentativa rejeitada
mediu 145,712/40,432 s, mas seus números não são a entrega final.

Repetição corrigida em `benchmark_fixed.json`, perfil `seek_fixed/`.
Validação exige FFprobe, decodificação integral sem erros, igualdade de todos
os pacotes de vídeo e extradata, grade CFR e igualdade de todo o PCM do áudio.
Isso evita calcular SHA256 sobre mais de 100 GB de vídeo raw por arquivo.
A tentativa anterior desse método raw foi interrompida por custo excessivo,
após já identificar separadamente a diferença no áudio; script preservado.

### Resultado corrigido

| Caso | Antes | Depois | Redução de tempo |
|---|---:|---:|---:|
| Composição inicial Total | 179,689 s | 156,667 s | 12,8% |
| Brilho inédito em 72–76 s | 73,293 s | 45,297 s | 38,2% |
| Undo | — | 1,192 s | composição inteira reutilizada |
| Redo | — | 2,055 s | composição inteira reutilizada |
| Primeira composição 1/4 | não medida neste A/B | 72,503 s | sem comparação isolada |

Pico de RAM da árvore de processos: inicial 3.067→2.810 MiB; edição
3.103→2.787 MiB; 1/4 corrigido 1.028 MiB. Uma medição por caso; não é garantia
de ganho em qualquer projeto. O campo `inputSkippedSeconds=146` soma posições
de busca solicitadas, não segundos de tempo real economizados.

**Validação de mídia passou**: os dois MP4 finais Total (inicial e editado)
são idênticos byte a byte aos respectivos arquivos de referência, inclusive
SHA-256 do arquivo completo. FFprobe e decode integral dos cinco arquivos
passaram, cada um com 9.015 quadros e 150,25 s. Grade CFR de todos os pacotes,
extradata, bitstream de vídeo e todo o áudio PCM conferidos. Ver
`media_validation.json`. A equivalência justifica manter o cache versão 5.

## Gates concluídos

- [x] Medição final e equivalência do FF8 corrigido.
- [x] Testes afetados/lentos e suíte completa do lote.
- [x] Build candidato, checkpoint e inspeção do conteúdo empacotado.
- [x] Janela nativa: edição, qualidade reduzida, seek, undo/redo e exportação real.
- [x] Promoção com backup e hashes, documentação final.

Ruff/compilação passaram. Sete regressões reais específicas de busca passaram,
com tons e ruído AAC. Gate final de afetados: **26,2 s**; afetados/lentos:
**266,8 s**; suíte completa: **1.050,9 s**, saída zero, uma omissão e avisos de
depreciação de dependências. Medições da suíte concorreram com build/QA;
não usar esses tempos como benchmark da aplicação. Os testes de desempenho
do A/B acima foram isolados.

Build em **393,3 s**, candidato em `artifacts/candidates/20260927_seek/`.
Checkpoint empacotado passou importação, split, volume, reabertura, exportação
e reprodução. FFprobe/decode do checkpoint e inspeção dos 32 QML obrigatórios
passaram; funções de busca confirmadas no bytecode. Manifesto de 51 arquivos
fonte conferido antes da promoção.

### Interface e exportação nativas

- Projeto de QA abriu na candidata, mostrou o primeiro quadro e reproduziu
  Total/4K. Mudança pausada para 1/4 manteve o ponto e usou 960×540/60 reais.
- Corte pela régua em 10,016667 s concluiu pelo caminho conservador, sem busca
  otimizada. Ctrl+Z e Refazer da timeline restauraram 3/4 clipes e reutilizaram
  a composição inteira. Uma repetição pela régua manteve o mesmo tempo;
  o atalho de quadro anterior posicionou o corte seguinte em 10,0 s exatos.
- Corte exato concluiu com **três entradas de vídeo otimizadas**, áudio sem
  busca e reprodução reduzida funcional. Seu MP4 é idêntico byte a byte à
  referência anterior ao corte (o conteúdo não mudou). Hash:
  `59745FBD7C833826BEAEB907C8D4F1B2DCFB603C57C4445F8100128AACE3C21F`.
- Undo final restaurou os três clipes, brilho 0,15 somente em 72–76 s.
  Exportação por clique, UHD/60 NVENC, job `1f37650164a74938b3c81eb838983e0c`,
  concluiu às **07:46:21**. Caminho e botões ficaram dentro do diálogo.
- MP4 nativo: FFprobe 3840×2160/60, 9.015 quadros, 150,25 s, AAC estéreo
  48 kHz; decode integral passou. As 42 imagens comparadas à exportação
  homologada de 26/09 tiveram MAE zero; dez comparações de áudio com o original
  tiveram deslocamento zero. `native_export_validation.json` guarda resultados.
- `native_ui.json` verifica jobs dos dois caminhos, timeline restaurada e logs
  sem novos erros. Janela de QA fechada e nenhum processo da candidata ficou
  aberto na promoção. Original FF8 e cópia ampliada tiveram hashes reconferidos.

Substituição atômica do EXE e backup conferidos em `promotion.json`.

## Pendências

Ainda faltam reduzir a composição do prefixo anterior à região editada,
ampliar casos elegíveis, orçamento/limpeza de cache configuráveis e projetos
de horas/centenas de fontes, além das demais pendências do plano.
