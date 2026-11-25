# Interpretação HDR por mídia — WIP de 31/10/2026

Objetivo completo segue ativo. Este lote não está instalado nem aprovado no EXE. Baseline instalado é a entrega dos scopes `e62ba8251c5c172b061efa173caf34c8ec7f6a310557f5e48fa5609d12085cf2`.

Diagnóstico real anterior: `artifacts/video_scopes_20261031/hdr-audit/result.json`. Configuração descartava `inputTransfer`/`inputRange` e forçava BT.2020 SDR para PQ. `zscale` explícito produziu quadros neste runtime, contradizendo a limitação histórica de um ensaio sem os parâmetros necessários. Os dois resultados do diagnóstico diferem, mas o segundo não foi tratado como referência radiométrica aprovada.

Novo pipeline v2 interpreta a fonte atual antes de interpolação/efeitos/geometria/composição/8 bits. PQ/HLG são linearizados em float; tone mapping usa algoritmo/pico/branco explícitos; saída intermediária 16 bits e identificação SDR Rec.709. Faixa completa YUV SDR também é normalizada antes da mistura. Metadados por mídia são lidos num FFprobe próprio/oculto/15 s, com cache por path/tamanho/mtime e recusa se fonte mudou. Importação/religação catalogam os campos; dados antigos desconhecidos continuam desconhecidos até leitura, sem inventar PQ.

Painel: modo por metadados ou interpretação explícita global/por asset, política para SDR sem metadados, algoritmo/pico/branco/parâmetro, um histórico comum e Undo/Redo. Antes/depois criativo não desliga conversão técnica. O antigo HDR explícito salvo é interpretado pelos metadados por fonte, antes da composição, mesmo ao comparar camada criativa desligada. HDR sem gerenciamento recusa; Log genérico não representa Log de câmera e é recusado. Fontes modificadas invalidam a sonda; caches passam a22/29. Estes são novos bytes, não recebem aprovação do EXE pai.

Limites abertos: v2 trabalha/exporta SDR Rec.709/BT.1886; não oferece HDR nativo, espaço de trabalho amplo ou adaptação de monitor. Fonte HDR/Rec.2020 com metadados incompletos exige interpretação explícita; fallback SDR não se aplica. Primárias conhecidas não suportadas recusam, mesmo com fallback. Dolby Vision, fonte composta gerenciada e conversões de alfa não suportadas recusam sem descartar informação. HLG usa referência nominal1000 nits do backend; pico de tone mapping é um parâmetro explícito, não MaxCLL medido. Gamut é conversão matricial/clipping, não compressão perceptual completa. F07.02/F07.03 e editor completo permanecem abertos; a extensão incremental não redefine o objetivo.

Verificações de desenvolvimento: primeiro conjunto matemático falhou por usar OETF de câmera Rec.709 como referência de exibição. Conferência nas fontes primárias identificou BT.1886 no zimg; produto não foi alterado para acomodar o teste. Referência independente corrigida para EOTF PQ → Hable/Clip → BT.1886; tolerância16 códigos de16bits, mais apertada que a anterior80. PQ e HLG neutro passaram em quadros reais. O negativo foi preservado com o teste original. Focados de integração R1 usaram projeto256×64 abaixo do mínimo320×240; R2 omitiu profile obrigatório e não registrou wrappers QtQuick para percorrer controles; R3 aprovou os dois renders/recusas e falhou na busca visual do harness; QMLR4 importou QQuickItem e passou sem alterar produto. Ruff também detectou colisão de nome com variável local de áudio; alias corrigido antes do primeiro render. Negativos não são aprovação.

20 selecionados de desenvolvimento passaram antes da normalização adicional de faixa completa; esta passou isolada depois. Próximo gate é21 selecionados nos bytes congelados e uma jornada silenciosa conjunta de PQ+SDR com mídia durável/controles/histórico/antes-depois, depois pacote/checkpoint/reabertura do próprio EXE. Sem suíte integral/afetados amplos/corpus/stress/tela/entradas nativas/microfone/som audível.

Fontes técnicas primárias consultadas:

- [FFmpeg: tonemap e dados float lineares](https://ffmpeg.org/ffmpeg-filters.html#tonemap).
- [zimg: escolha da função de transferência e BT.1886](https://github.com/sekrit-twc/zimg/blob/master/src/zimg/colorspace/gamma.cpp).
- [ITU-R BT.1886](https://www.itu.int/dms_pubrec/itu-r/rec/bt/R-REC-BT.1886-0-201103-I!!PDF-E.pdf).
- [ITU-R BT.2124, fórmula PQ baseada em BT.2100](https://www.itu.int/dms_pubrec/itu-r/rec/bt/R-REC-BT.2124-0-201901-I!!PDF-E.pdf).

A conformidade matemática de códigos/padrões não aprova monitor físico, RHI, QtCPU/toImage ou escuta.


Entrega posterior: `docs/ENTREGA-HDR-POR-MIDIA-2026-10-31.md` e recibo. FonteR3/23selecionados/cenaR2/pacote próprios aprovados e instalados. R1/R2 são revisões superadas não instaladas. F07.02/F07.03 parciais; objetivo completo ativo.
