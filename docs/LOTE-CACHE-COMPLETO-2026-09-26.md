# Reutilização de prévias completas — 26/09/2026

## Estado

**Validado e entregue em 26/09/2026 às 16:42 (Brasília).** O usuário liberou o computador para continuar o desenvolvimento. Nenhum projeto do usuário foi alterado; testes e medições usam perfis separados em `build/cache_completo_20260926/`.

- Principal: `PemaraVideoStudio.exe`, SHA-256 **`1F1B90B42ACC7B3147C1D8F5FD076627EB7BB73458BAB3C14E5EAC8A82FD0B93`**.
- Backup anterior: `PemaraVideoStudio_20260926_pre_cache_completo.exe`, SHA-256 **`C8B922E17D6367055F1624E0A893225DDB38F56A6CAA1ED66F6F2E913FE3BFEB`**.
- Principal idêntico à candidata validada. Substituição por arquivo temporário conferido, após preservar e conferir o backup. Registro em `delivery.json`. Nenhum commit criado; mudanças anteriores preservadas.

## Escopo e dependências

Fluxos F04/F05 do plano: histórico da timeline e monitor composto. O cache por trechos já evitava renderizar todos os quadros em undo/redo, mas ainda verificava os trechos e remontava o MP4 inteiro.

- `preview_cache.py`: identidade da composição deriva da lista ordenada de chaves dos trechos, que inclui dependências visuais, de áudio, fontes, geometria e resolução. Revisão administrativa não muda essa identidade.
- Antes de procurar trechos, confere tamanho e SHA-256 de uma composição publicada equivalente. A leitura permite cancelamento. MP4 parcial, metadados inválidos, arquivo ausente ou corrompido seguem para o cache por trechos/render.
- Quando válido, cria hard link com nome da nova revisão no mesmo diretório. Sem suporte a hard links, copia em blocos canceláveis. A publicação continua atômica, condicionada ao job atual e não cancelado. Cada revisão tem seu sidecar.
- `render.py`: limpeza guarda duas composições distintas. A recência usa a publicação do sidecar, pois hard links compartilham timestamps do vídeo. O leitor da última prévia usa o mesmo critério. Repetir a mesma composição não expulsa a outra versão do histórico.
- `preview_controller.py`: monitor informa “composição completa reutilizada”. Versão de cache desktop 4 permite registrar integridade ao abrir prévias anteriores; os trechos permanecem no formato 4 e podem ser reaproveitados na migração.
- “Atualizar prévia” continua forçando reconstrução. Não modifica seleção, playhead, clip model, split, trim, ripple, undo/redo, mixagem, decoder ou grafo de exportação. As regressões desses fluxos fazem parte dos gates.

## Evidências

- Compilação Python e Ruff passaram.
- Onze testes de arquivo/integridade: hard link, cópia alternativa, remoção de revisão antiga, preservação de composição diferente, leitura da revisão mais recente, cancelamento, tamanho, conteúdo corrompido, fonte alterada durante hash, JSON e identidade inválidos.
- Primeiro gate rápido: código 0 em 17,8 s, antes dos últimos testes de limpeza/recência.
- Testes reais adicionados: undo/redo com igualdade de todos os bytes, reconstrução de MP4 corrompido a partir de trechos válidos e cancelamento sem publicar uma revisão nova.
- Dois ajustes no harness durante testes direcionados: referências que seriam removidas pela limpeza agora são preservadas fora do cache ou lidas antes da limpeza. Esses erros eram de referência inexistente no teste; os gates posteriores passaram.
- Gate dos 15 módulos afetados com lentos: **código 0 em 678,1 s**. Inclui os casos reais acima, regressões de efeitos, áudio, transições, limites dos trechos, QML e slots. Depois desse gate, o laço de espera dos testes de cache foi atualizado para processar eventos Qt e dormir 10 ms entre consultas; evita reter o GIL dos workers. A suíte completa usa esse harness atualizado, sem mudar as asserções.
- Build candidata: **código 0 em 257,230 s**. Inspeção do bundle passou, incluindo `_reuse_composition`, `compositionCache`, `wholeReused` e a mensagem do monitor. Teste do EXE passou: importar, timeline, split, volume, reabrir, exportar e reproduzir. FFprobe e decodificação de H.264/AAC 854×480/30 fps, 2 s, sem erro.
- Janela nativa: projeto H3 de 41 s, seek perto de 18 s, seleção do trecho 17–19 s e adição de brilho pelo inspector. Edição reaproveitou 10/11 trechos. Desfazer restaurou imagem sem brilho; refazer restaurou brilho. Ambos mostraram “composição completa reutilizada”. Playhead e seleção foram preservados. Reprodução a partir de 39,3 s chegou a 41 s, retendo o último quadro. Janela fechada antes da medição longa. Jobs registrados em `native_short_jobs.json`; undo `91cfd8a23b0743c9a3190ae44623d567`, redo `dba5c87eb29745c1898bdaf150137213`.
- Segunda inspeção nativa: projeto de 8min12s abriu reutilizando a composição completa, com primeiro quadro correto. Seek para 7min57,5s exibiu brilho e legenda; reprodução de 8min09,2s até 8min12s preservou o último quadro. Troca para o projeto curto voltou a 00:00/00:41 com a imagem correta. Fechado por Alt+F4; sem traceback, erro QML ou erro de decoder nos logs. O histórico de edição do benchmark não foi restaurado como uma pilha de undo na nova sessão; o clique em Desfazer não alterou o projeto longo. O teste nativo de undo/redo deste lote foi o da sessão curta descrita acima; os três ciclos longos foram pelo controller no benchmark.
- **Suíte completa: código 0 em 809,1 s (13min29s)**, `suite_completa.log`. Inclui o harness atualizado. O log tem um teste pulado e avisos de depreciação TestClient/AnyIO. A validação de mídia e a segunda inspeção nativa coincidiram com parte da suíte; seu tempo não é benchmark isolado.
- Ruff, compileall e manifesto de 38 fontes passaram; fontes inalteradas ao encerrar a validação. Nenhum processo do executável estava aberto na promoção. Sem novo agendamento, goal ou agente paralelo.

## Medição em Full HD

`build/cache_completo_20260926/benchmark.json`: montagem H3 de 492 s (8min12s), 1920×1080/60 fps, doze usos de 41 s da mesma fonte. Brilho no trecho 477–479 s e legenda “H3 - efeito local”. Encoder CPU, cache aquecido. Nenhum teste, build ou outra renderização desta tarefa concorreu com a medição; a janela de QA estava fechada. A leitura periódica dos logs e a gravação de um pequeno resumo de QA ocorreram durante a preparação.

Hardware registrado em `hardware.json`: CPU reportada como `Genuine Intel(R) 0000 @ 3.40GHz`, 8 núcleos/16 threads, aproximadamente 32 GB de RAM; D: em Samsung HD502HJ SATA de 500 GB; RTX 5060 Ti com driver 32.0.16.1088 e Intel UHD 750. O encoder da medição foi CPU; os resultados não homologam NVENC/4K.

| Operação | Tempo do job |
|---|---:|
| Preparação inicial | 183,069 s |
| Edição inédita: brilho | 56,633 s |
| Desfazer, três passagens | 1,428 / 2,375 / 1,295 s |
| Refazer, três passagens | 4,418 / 2,647 / 1,174 s |
| Desfazer com remontagem anterior, uma passagem | 10,367 s |
| Refazer com remontagem anterior, uma passagem | 11,949 s |

O controle de comparação desativa somente a reutilização de composição completa no processo de benchmark; mantém o cache por trechos e todos os demais códigos novos. Todos os 123 trechos estavam disponíveis. Tempos incluem o job inteiro, excluem as cópias de preservação e o hash adicional de conferência do harness. A verificação de integridade do produto está incluída no tempo.

Os seis arquivos de undo/redo foram idênticos por SHA-256 aos arquivos das respectivas edições de origem. Resultados indicam **1,2–4,4 s com reutilização**, contra **10,4–11,9 s remontando** neste cenário. Não generalizar para qualquer projeto/disco/cache frio. A preparação inicial e uma edição inédita continuam custosas.

`validation.json: ok=true`: os dois arquivos preservados têm 29.520 quadros, 1920×1080/60 fps, 492 s e áudio estéreo. FFprobe e decodificação integral com `-xerror` passaram. Contra a referência integral já validada do lote anterior, 60 quadros amostrados em cinco janelas ao redor da edição tiveram erro médio absoluto máximo **2,1912/255** (limite <8). Áudio em cinco janelas estéreo de um segundo: correlação mínima **0,993632**, RMS máximo de diferença **0,010557** (limites >0,98/<0,02). Esses valores não significam identidade com a exportação; a identidade por hash foi entre a prévia reutilizada e sua própria composição de origem.

## Limites

O reaproveitamento completo se aplica às composições ainda guardadas. A primeira composição e uma edição inédita continuam usando o render/cache por trechos. Verificação integral do MP4 tem custo de leitura proporcional ao arquivo. O limite de dois MP4 é independente do orçamento de 2 GiB dos trechos, como antes. Arquivos mantidos abertos pelo Windows podem atrasar a limpeza.

Permanecem pendentes: custo do prefixo de efeitos inéditos, cortes fracionários, invalidação incremental mais ampla, orçamento configurável, projetos de horas/centenas de fontes e material 4K real. Este lote não conclui o clone.
