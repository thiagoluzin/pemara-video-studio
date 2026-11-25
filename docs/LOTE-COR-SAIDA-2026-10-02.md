# Matriz de cor na saída — 02/10/2026

**Resultado posterior:** V2 encerrou 486 casos com seis falhas; combinado cor/revisão encerrou 489 com as mesmas seis falhas. Não há gate lento aprovado de cor. Correção independente de comandos/cache integrada e validada na raiz; ver [lote atual](LOTE-COMANDOS-CACHE-2026-10-02.md). Handles 63181/67241 mencionados abaixo são históricos.

**Revisões posteriores:** o lento desta primeira implementação terminou com 12 falhas/486 casos. A V2 mantém a conversão somente na saída final e passou provas direcionadas, por quadro e físicas. A prova física encontrou disputa de revisão por metadados; o reparo combinado passou três testes, 185 rápidos e seis paletas na janela real. Lentos V2/combinado seguem em execução, sem integração. [Lote posterior e limites](LOTE-COR-REVISAO-2026-10-02.md). As descrições abaixo pertencem à primeira revisão e seus checkpoints históricos.

A raiz continua em 373 fontes durante o integral 78829. A correção de cor está em `artifacts/composicao_herdada_20261001/output_color_stage`, com 374 fontes e seis arquivos diferentes. **Não foi integrada à raiz ou ao executável.** [Estado, hashes e gates](reports/COR-SAIDA-ESTADO-2026-10-02.json).

## Defeito e ensaio causal

A janela normal da raiz reproduziu RGB `(0,15,255)` no azul HD. O arquivo da prévia não identifica matriz/range/transferência/primárias. Cópias novas receberam apenas a identificação da matriz H.264, sem reencodar: todos os bytes YUV decodificados foram iguais. No caminho real RHI/D3D11, original e identificação BT.709 exibiram `(0,15,255)`; a identificação BT.601 exibiu `(1,0,255)`. A interpretação BT.601 corresponde à referência FFmpeg neste arquivo. O ensaio inicial sem janela não reproduziu essa diferença; ele permanece no registro e não substitui o caminho RHI.

Arquivos: `color_metadata_diagnostic/proof.json`, `original-rhi.json`, `tag601-rhi.json` e `tag709-rhi.json`, no diretório de artefatos do lote de composição. São provas de um arquivo azul específico, não uma homologação de todo o gerenciamento de cor. Os parâmetros e identificações seguem a [documentação do FFmpeg](https://www.ffmpeg.org/ffmpeg-filters.html#scale-1) e a [descrição de formatos do Qt](https://doc.qt.io/qt-6/qvideoframeformat.html).

## Implementação isolada

O final do grafo passa a converter a matriz YCbCr e identificar a matriz/range no quadro codificado. A saída padrão usa matriz BT.709; o gerenciamento de cor habilitado conserva o espaço de saída escolhido. A conversão usa a identificação da entrada, em vez de apenas trocar uma etiqueta. Não inventa primárias ou transferência para fontes sem esses dados. O mesmo caminho atende prévia/exportação e a reaplicação de texto sobre trechos em cache. A geração do cache de trechos passou de 15 para 16, e a identidade de prévia de 8 para 9; mídia do cache anterior não deve ser reunida com a saída corrigida. Exportação de imagem permanece fora dessa alteração.

O teste novo verifica fonte sem identificação, BT.601/BT.709, composição por camadas, transição e saídas gerenciadas BT.2020/BT.601-625. É registrado como FFmpeg/lento e incluído no acoplamento de `render.py`.

## Evidência atual e limites

- Regressão antes: fonte sem identificação gerou prévia sem `color_space`; falha objetiva em `COR-SAIDA-ANTES-V4-2026-10-02.xml`. Tentativas anteriores tinham erros de preparação e foram preservadas.
- Depois: oito cenários passaram, com prévia/exportação, identificação conferida por FFprobe e paleta comparada. `COR-SAIDA-DEPOIS-V2-2026-10-02.xml`.
- Gate rápido atual: 185 casos individuais aprovados, zero falhas/erros/ignorados. Primeiro rápido tinha 193 casos, pois o teste FFmpeg novo ainda não estava excluído do loop; o registro antigo é histórico.
- Doze arquivos SDR passaram todos os quadros, seis amostras de paleta por quadro e decode A/V completo. [Relatório de todos os quadros](reports/COR-SAIDA-TODOS-QUADROS-2026-10-02.json). A referência de cor é a paleta de entrada; as saídas gerenciadas estão fora dessa comparação independente.
- Lento 64772 permanece ativo e já contém marcador F. Detalhes e contagem final dependem do encerramento/XML. Não há aprovação lenta deste reparo.
- Os fixtures da paleta não concluíram captura/pintura em janela D3D11. Ativar a janela mostrou superfície branca e não resolveu a espera. Espera em QEventLoop ou dentro de `app.exec` também falhou. Essas falhas foram preservadas; não houve redimensionamento, relaxamento de pixels ou remendo de produção para forçar aprovação.

Faltam diagnosticar a falha lenta, provar a paleta corrigida na apresentação real, ampliar referência independente das saídas gerenciadas e validar caches/corpus amplo. Depois disso, integração com backup, gates da raiz e candidata empacotada. O contrato global da timeline, HDR real, desempenho com mídia longa e os demais marcos do plano continuam abertos.
