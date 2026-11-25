# Duplicação de sequência com estado local — 01/11/2026

Baseline instalado: entrega de cache, EXE `ee42eaa06abc1925049a26cc6e5f47bfd9fc74778278c777d3c3033445b5a1be`. O lote anterior foi progresso real; P357/P366 foram entregues, não o editor completo.

Ao avançar na matriz de composição, foi reproduzida perda do estado local persistido/importado de uma sequência na duplicação. O método copiava só clipes/faixas/settings/compositionGroups, omitindo grade/captionStyle/timecode/submixes e outros metadados. O teste negativo real está em `artifacts/sequence_duplicate_20261101/legacy-r1`; o hash de sequences.py coincide com as fontes do baseline. Campos de grade comuns da UI continuam globais do projeto: a falha e esta correção tratam os campos locais explícitos que o renderer hierárquico já lê.

O reparo clona o descritor persistido completo e altera somente os IDs próprios e o nome, renovando IDs dos clipes como antes. Referências a sequências filhas continuam compartilhadas, conforme o comportamento existente; não se trata de duplicar recursivamente toda a árvore de fontes. Não tenta reconstruir metadados de cópias antigas já salvas sem eles.

Cinco focados de desenvolvimento passaram: sequência ativa/fechada, campos vazios explícitos, dois casos existentes de identidade/cópia de composição. Falta jornada curta QML/mídia própria, congelamento, pacote e instalação. O plano continua completo; F04.06 permanece parcial, inclusive operação mapped cruzando zero e matriz de edições em vários níveis. Preservar baseline, mídias, WIP e negativos. Sem tela/entradas/mic/som/integral/corpus/stress; testes mínimos e manual fora da agenda autorizados.
