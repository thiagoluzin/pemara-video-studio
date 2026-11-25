# Cota global do cache de prévia — primeira etapa — 29/09/2026

> Atualização: a cobertura foi ampliada para miniaturas, formas de onda e temporários de render. O executável instalado e a validação atual estão em [Cobertura da cota global de cache](/D:/Pemara_editor/docs/LOTE-COBERTURA-CACHE-2026-09-29.md). O restante desta nota registra a primeira etapa, antes da ampliação.

Na primeira etapa, o editor foi atualizado para aplicar uma cota global configurável às prévias prontas e aos caches de segmentos. A configuração padrão é 8 GiB; o intervalo aceito é de 0 a 64 GiB. Quando o uso passa da cota, a limpeza LRU percorre projetos válidos, conta payloads com hardlink uma vez e protege a prévia mais recente de cada projeto e arquivos em uso.

O painel de Configurações mostra a cota e o uso. A limpeza não alcança originais nem exportações. O orçamento inclui os MP4 de prévia e os segmentos NUT, M4A e JSON. Proxies, thumbnails e temporários de renderização em andamento ficam fora; por isso, o pico durante um render ainda pode ultrapassar a cota.

## Credencial e copiloto

A chamada remota TypeSafe/Jev e a leitura de `TYPESAFE_API_KEY` foram removidas do runtime do editor. O copiloto continua com regras locais determinísticas. Um teste injeta uma chave falsa no ambiente e verifica que o caminho local não inicia uma chamada de rede. A chave real foi lida somente pelo processo do agente para a revisão Jev; não foi copiada para o aplicativo nem para o repositório.

O Jev avaliou a descrição da entrega como compatível com as evidências (0,95) e a fronteira entre agente e aplicativo como correta (0,94). Para a próxima frente, apontou cobertura dos demais caches (0,55) à frente de validação em hardware (0,45), com confiança geral baixa (0,32). Isso é uma indicação para priorizar inventário e política segura de proxies, thumbnails e temporários; a validação física deve continuar no plano.

## Validação e implantação

- Os testes focados passaram: 19 testes; Ruff passou.
- `python tools/testes_afetados.py` passou em 114,4 s; `--lentos` passou em 311,8 s. A suíte `--tudo` terminou em 1.023,2 s sem falhas na saída, com avisos de depreciação de Starlette/httpx.
- O conferidor leu 1.764 módulos do executável e confirmou os 32 QML obrigatórios. Encontrou os símbolos da cota global e não encontrou `TYPESAFE_API_KEY`, `api.typesafe.ai` nem `resolve_api_key` no bundle.
- O executável final passou smoke e checkpoint: criar/importar, timeline, split, volume, reabrir, exportar e reproduzir. O FFprobe confirmou a saída de 2 s em 854×480, H.264/yuv420p e AAC-LC.
- Depois da promoção, o executável instalado também passou smoke usando um perfil isolado em `artifacts/cache_global_20260929/installed-smoke-data`.
- A janela nativa não pôde ser inspecionada visualmente nesta sessão: a ferramenta CUA não expôs inventário de janelas nativas. Os testes automatizados de QML e slots passaram.
- Duas instâncias de QA do build intermediário continuam abertas em `artifacts/cache_global_20260929/dist/PemaraVideoStudio.exe`; elas não são o executável instalado. Como a CUA não forneceu IDs de janelas nativas, o encerramento visual não pôde ser confirmado.
- Retorno posterior do usuário em 29/09/2026: os arquivos convertidos para 480p tocaram perfeitamente em seu TV Box fraco. A medição de RAM foi dispensada pelo usuário e fica marcada **OK por dispensa**, sem valor numérico; a reprodução relatada não valida a cota global de cache deste lote.

O candidato que foi promovido na primeira etapa está em [PemaraVideoStudio.exe](/D:/Pemara_editor/artifacts/cache_global_20260929/dist-final/PemaraVideoStudio.exe), SHA-256 `4ACCAB2F5855E793682C05BB7FFD20BBED9FF05526E18573C60516ADD81F9E00`. O executável anterior está preservado em [PemaraVideoStudio.anterior.exe](/D:/Pemara_editor/artifacts/cache_global_20260929/PemaraVideoStudio.anterior.exe), SHA-256 `E401A2BDA9F879D2C469B5FFE3E0476E7F3A267887C7D85B570A2DE7AA766149`. Os hashes e o registro daquela promoção estão em [promotion.json](/D:/Pemara_editor/artifacts/cache_global_20260929/promotion.json); o retorno Jev está em [jev-delivery-review.json](/D:/Pemara_editor/artifacts/cache_global_20260929/jev-delivery-review.json).

## Próxima fase

O lote de ampliação já foi entregue; a recomendação Jev agora é testar importação e uso de mídia 4K de até 60 GB, verificar recuperação e exportação, sem medição de RAM. A reprodução dos arquivos 480p foi relatada pelo usuário. A medição de RAM está **OK por dispensa do usuário**, sem leitura registrada.

As alterações preexistentes do workspace foram preservadas; não houve commit nem limpeza de arquivos do usuário.
