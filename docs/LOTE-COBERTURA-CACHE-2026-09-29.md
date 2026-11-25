# Cobertura da cota global de cache — 29/09/2026

O segundo lote estende a cota global de 8 GiB padrão (configurável de 0 a 64 GiB) a prévias MP4 prontas, segmentos NUT/M4A/JSON, miniaturas JPG, formas de onda JSON e temporários de trabalho de render. A política LRU conta payloads com hardlink uma vez, protege a última prévia de cada projeto, o cache de mídia do projeto aberto e tarefas ativas, e pode remover diretórios de tarefas encerradas e parciais órfãos.

Originais e exportações permanecem fora da limpeza automática. Proxies, inclusive os anexados, e temporários de exportação também ficam fora da cota por poderem ser referências de reprodução ou resultados ainda em uso. Nesse caso o uso pode exceder o teto; a tela de Configurações mostra os bytes protegidos e informa as classes incluídas e excluídas.

O controlador de mídia recria miniaturas e formas de onda removidas quando o projeto volta a ser aberto, em trabalho de fundo. Locks por asset e por render impedem a poda de apagar arquivos durante geração ou finalização. A enumeração valida os manifestos e caminhos gerenciados e recusa links simbólicos e árvores de trabalho inseguras.

## Validação

- `python tools/testes_afetados.py`: passou em 108,7 s.
- `python tools/testes_afetados.py --lentos`: passou em 339,6 s.
- `python tools/testes_afetados.py --tudo`: suíte completa passou em 813,0 s. Os avisos foram de depreciação Starlette/httpx.
- Ruff e `py_compile` passaram nos módulos e testes alterados. A compilação QML e a verificação de slots passaram na fumaça.
- O verificador leu 1.764 módulos do PYZ, encontrou os 32 QML obrigatórios e os símbolos da nova política; `TYPESAFE_API_KEY`, `api.typesafe.ai` e `resolve_api_key` não aparecem no bundle.
- O candidato isolado e o executável instalado passaram `--smoke` e `--checkpoint`. O checkpoint importou mídia, editou a timeline, dividiu clipe, alterou volume, reabriu o projeto, exportou e reproduziu o resultado.
- O FFprobe confirmou a exportação instalada: 2 s, H.264 High, 854×480, yuv420p e AAC-LC, 48 kHz mono.

O build mostrou avisos para uma DLL do módulo opcional `Qt.labs.assetdownloader` e para o import opcional `tzdata`. Não há referência a esses módulos no código/QML do editor; os 32 QML necessários, a abertura do player empacotado e os checkpoints passaram.

## Retorno do TV Box e memória

O usuário informou que os arquivos convertidos para 480p tocaram perfeitamente em um TV Box fraco. O modelo do aparelho não foi registrado. **Memória: OK por dispensa do usuário**; não foi feita leitura nem registrado valor numérico. A reprodução relatada valida aqueles arquivos convertidos, mas não valida a cota global nem arquivos 4K de 60 GB.

## Jev e próxima frente

A skill TypeSafe foi usada apenas pelo processo do agente, com as instruções e a API HTTP oficiais atuais. A credencial não foi copiada para o editor nem para o repositório; o bundle instalado continua sem o caminho de API TypeSafe. Jev avaliou as alegações como sustentadas (0,96), a descrição da dispensa como correta (0,98) e escolheu teste de mídia grande como próxima frente (0,99): exercitar importação e uso de arquivo 4K de até 60 GB, sem alegar medição de RAM. A avaliação completa está em [jev-cache-coverage-review.json](/D:/Pemara_editor/artifacts/cache_coverage_20260929/jev-cache-coverage-review.json).

## Implantação

O executável instalado [PemaraVideoStudio.exe](/D:/Pemara_editor/PemaraVideoStudio.exe) tem SHA-256 `7A64DCCCE6C641AF565611875ED0DFF08008334172AB827294E9354862618D30` e 205.199.891 bytes. A substituição foi atômica, após confirmar o hash anterior e que o executável instalado não estava em execução. A versão anterior foi preservada em [PemaraVideoStudio.previous-4ACCAB2F.exe](/D:/Pemara_editor/artifacts/cache_coverage_20260929/PemaraVideoStudio.previous-4ACCAB2F.exe), SHA-256 `4ACCAB2F5855E793682C05BB7FFD20BBED9FF05526E18573C60516ADD81F9E00`. O registro de promoção e a saída da inspeção estão em [promotion.json](/D:/Pemara_editor/artifacts/cache_coverage_20260929/promotion.json) e [installed-bundle-check.log](/D:/Pemara_editor/artifacts/cache_coverage_20260929/installed-bundle-check.log).

A inspeção visual da janela nativa não ficou disponível pela CUA nesta sessão; a validação da interface foi automatizada via QML, slots e checkpoint empacotado. Duas janelas antigas de QA, executadas do diretório intermediário `artifacts/cache_global_20260929/dist`, continuam separadas do executável instalado. Nenhum arquivo do usuário foi apagado, e não foi feito commit.
