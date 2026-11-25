# Entrega técnica — abertura segura de projetos legados

EXE instalado: `b2f1f108fde776b5fa2285af54b62466a14ea2c23ba3bffc579f5fb738fa6aa8`, 205905327 bytes. Pacote completo: `D:\Pemara_editor\entrega\PemaraVideoStudio-2026-10-31-projetos`. Backup anterior: `D:\Pemara_editor\artifacts\release_project-open-20261031-r2\root_before`. Recibo `docs/reports/ENTREGA-ABERTURA-PROJETOS-2026-10-31.json`.

## Defeito e resultado

A abertura aceitava seis formas de estrutura inválida antes dos normalizadores: lista de sequências substituída por objeto, sequência ativa inexistente, IDs duplicados/ausentes, clipes da sequência com contêiner inválido e revisão booleana. Isso permitia admitir dados que não deveriam ser convertidos implicitamente. A validação agora ocorre antes dos defaults legados e do upgrade das composições; recusa com CORRUPT_STATE e mensagem de original mantido. Recuperação usa a mesma validação e não oferece um snapshot malformado como se fosse íntegro.

O formato plano legado schema 1, inclusive sem schemaVersion/sequences/tracks, continua suportado. Abrir só converte em memória, sem regravar; a próxima edição válida salva a estrutura atual. Metadados desconhecidos e recortes/ganho/formato são preservados. Versões desconhecidas, incluindo futuras, continuam recusadas com PROJECT_VERSION_UNSUPPORTED, sem oferecer conversão por reparo. Recusa mantém o projeto já aberto e os bytes do candidato.

## Evidências mínimas

25 testes focados passaram, zero skips/falhas/erros: 20 de abertura/legado/estrutura e cinco de recuperação (falha de backup/publicação, corrente/histórico/estado saudável alterados após oferta). Índice `artifacts/project_open_20261031/focused-acceptance.json`. Negativo original-r1 conserva as seis admissões incorretas; o sétimo caso tinha erro de fixture, corrigido. recovery-r3 foi erro de seleção de nome de teste; não é aprovado. Preparação r1 conservada por lint de binding QA sem uso; r2 compilou/Ruff e congelou 510 fontes.

A jornada do próprio EXE abriu um legado com mídia real sem regravar, renomeou/salvou/reabriu e preservou corte .2–1.8 s, ganho .25 e metadado com acentos. Recusou estrutura inválida mantendo o projeto corrente; Cancelar preservou o original; Restaurar explicitamente guardou cópia byte a byte e abriu o backup íntegro. Uma versão futura foi recusada sem reparo. Prévia e exportação retidas: 48 quadros/1.6 s, H.264/AAC, imagem vermelha em todos os quadros, fonte 440 Hz e ganho .25, FFprobe/decode completos. Bundle compara os módulos/entrada/QML exatos.

Sem tela, entrada nativa, microfone, áudio audível, integral, afetados amplos, corpus ou stress. Não repetir jornadas anteriores inalteradas por pendência histórica. F01.05 técnico entregue no formato suportado; F01 inteiro e demais critérios do editor não são aprovados por inferência. Objetivo completo permanece ativo.
