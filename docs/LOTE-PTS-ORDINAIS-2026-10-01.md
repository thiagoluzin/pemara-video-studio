# PTS por ordinal — revisão isolada de 01/10/2026

Foi implementado um índice SQLite de timestamps observados, necessário para localizar a identidade de quadros em vídeo longo e VFR em reverso sem uma lista integral de PTS em memória. A revisão está em `artifacts/composicao_herdada_20261001/ordinal_stage/`; a raiz e seu EXE não receberam esta integração.

## Comportamento e dependências

`frame_ordinals.py` percorre a fonte com FFprobe, grava lotes de 256 registros e publica o índice apenas após EOF real, status zero, confirmação da identidade do arquivo e verificação de cancelamento. Falha, alteração da fonte, cancelamento ou timeout deixam de publicar o temporário. O cache identifica a fonte por caminho, dispositivo/inode, tamanho e mtime; uma fonte alterada invalida também as consultas a páginas já carregadas.

Consultas guardam no máximo oito páginas de 128 timestamps. SQLite usa cache configurado de 2 MiB; o leitor de subprocesso tem fila e linhas limitadas. Isso delimita a estrutura de PTS em Python, sem medir RAM do decoder/processo. O índice ocupa disco proporcional ao número de quadros e a varredura integral pode ser demorada: deve rodar em worker, ainda não conectado ao controller.

`IndexedFrameSampleMap` preserva o relógio crescente de apresentação e troca as identidades pelo ordinal oposto em reverse. Espelhar segundos seria incorreto para VFR. O mapa usa a mesma quantização, retiming e duração do renderer. Foram acrescentados PTS exatos e ordinal; a interface compatível em segundos continua disponível, mas não deve servir para recuperar o ordinal por uma ida e volta em float.

O ensaio ampliado encontrou um defeito no mapa anterior: velocidade constante 0,5 declarava a duração original, deixando metade da comparação nativa fora do domínio. Os dois mapas agora usam `clip_output_duration`. Bordas contínuas de edição em `ClipTimeMap` permanecem separadas da identidade amostrada.

## Evidências da revisão V3

- **145 afetados lentos**, sem falhas, erros ou ignorados; inclui fumaça QML/slots, mapa temporal, vistas, leitor por janela, exportação de quadro e QC. Ruff e compilação passaram. [XML](reports/PTS-ORDINAIS-LENTOS-V3-2026-10-01.xml).
- Matriz nativa de 24 combinações: CFR/fracionário/VFR, FPS de saída diferentes, reverse, velocidades, rampa e freeze, agora com o domínio de saída corrigido.
- Fonte VFR sintética de 3.600 quadros: **1.716 quadros nativos** de reverse comparados por identidade codificada na luminância `Y=16+ordinal%200`. Limite observado de páginas: 1.024 PTS; não é medição de RAM do processo. [Prova](../artifacts/composicao_herdada_20261001/ordinal_native_v3/long_vfr_ordinals.json).
- Corpus pequeno preservado: **todos os 3.600 PTS** e seus ordinais foram comparados com um FFprobe integral independente. Índice de 106.496 bytes; arquivo gerado de 338.673 bytes. [Relatório](reports/PTS-ORDINAIS-CORPUS-INTEGRAL-2026-10-01.json). A lista integral de referência pertence apenas ao ensaio desse corpus pequeno.
- H.264: a fixture confirma a presença de imagens B por FFprobe, verifica todos os PTS e compara os bytes dos quadros de reverse/câmera lenta com a fonte decodificada independente. `-bf 3` sozinho não foi aceito como prova: a fixture inicial não produzia imagens B.
- Cache completo, corrupção/parcial, alteração da fonte, cancelamento durante scan real, timeout e fechamento de processos/páginas foram exercitados.

Os resultados iniciais foram preservados: execução direta com nativos ignorados; gate de 142 com duas falhas de fixture; V1 de 143 revelou o domínio de câmera lenta; V2 de 145 rejeitou a fixture sem B-frames. Não transferir esses registros para V3. [Manifesto atual com 342 hashes](reports/PTS-ORDINAIS-ESTADO-V3-2026-10-01.json).

Jev foi usado somente pelo agente, sem credencial/integracão nova no editor. Revisão semântica: estrutura de PTS delimitada 0,89; reversão por ordinal 0,94; editor completo comprovado 0,03. São julgamentos, não provas empíricas, aprovação ou percentual de conclusão. [Relatório](reports/JEV-PTS-ORDINAIS-2026-10-01.json).

## Trabalho ainda necessário

Conectar o índice a jobs/controllers e monitor da fonte, com cancelamento, progresso e descarte de respostas de projeto/mídia antigos; provar seek no quadro solicitado. Aplicar amostragem discreta a cada nível aninhado, incluindo holds, fades e contribuintes ponderados de blend/interpolação. Integrar vistas/gestos, ripple/pre-roll e controles herdados completos. Incorporar orçamento/limpeza do índice em disco. Ampliar corpus para mídia longa, 4K/HDR nativo e arquivos realmente grandes; este lote não comprova 60 GB nem pico de RAM.

Raiz: regressão freeze/cache v14 **33439 terminou com código 0**, 986 testes sem falhas/erros/ignorados; XML/log e 331 hashes conferidos. Integral serial **52674 confirmado vivo** na mesma revisão; fontes congelados. Pacote atual, janela física e o plano completo continuam pendentes. Não ativar o Achatar mapeado pela aprovação deste índice isolado.
