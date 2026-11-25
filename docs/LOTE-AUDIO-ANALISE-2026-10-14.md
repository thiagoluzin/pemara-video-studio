# Análise do áudio selecionado — 14/10/2026

**Revisão mais recente:** [filha de identidade da fonte](LOTE-AUDIO-IDENTIDADE-2026-10-14.md). A integral R2 deste pai terminou: 3.372 aprovados/nove skips, 3.381 casos JUnit, 92 subtestes, zero falhas/erros, 2.118,95 s do supervisor. Porém o diagnóstico posterior de religação aceitou uma variante antiga de 440 Hz depois de mudar a fonte para 880 Hz, alterando o projeto. O negativo real está em `identity-r1-state.json` e `relinked_variant_diagnostic_r1/`; este pai não foi empacotado/promovido. Nenhuma fonte congelada foi editada. A filha exige seus próprios gates.

Retomada diária às 01:03, America/Sao_Paulo. Conferidos os 461 arquivos congelados do pai de 13/10, seus XMLs focados/afetados/integral, mídia retida, EXE candidato e backup da raiz. Nenhum gate aprovado do pai foi repetido ou transferido para a filha. A raiz instalada de 11/10 permanece preservada.

## Falhas reproduzidas

Uma mídia MKV real com primeiro áudio contínuo em 440 Hz e segundo áudio em 880 Hz, mais baixo e silencioso até 1,2 segundo, demonstra a falha: selecionar o segundo áudio no inspetor e clicar **Detectar silêncios** retorna o primeiro áudio, sem a pausa. A análise também omitia a identidade do projeto e do stream. Um WAV corrompido fazia a análise de silêncios retornar lista vazia sem comunicar falha do FFmpeg. Os três negativos estão preservados em `artifacts/audio_analysis_20261014/baseline-r1.xml` e log. A verificação de RMS por decode independente confirma a fixture antes de cada assert.

## Correção privada

Filha `artifacts/audio_analysis_20261014/source`, 462 arquivos congelados e sete caminhos diferentes do pai: núcleo, motor FFmpeg, controlador, inspetor, fixture, novo módulo de testes e mapa de afetados. Silêncio e loudness usam `-map 0:a:N` explicitamente e desativam vídeo, legendas e dados; falhas de processo e medição ausente/incompleta são comunicadas. Ordinais inválidos ou inexistentes são recusados. A resposta registra projeto, asset e stream. O método separado de detecção de pausas conserva a assinatura anterior e permite selecionar ordinal.

O controlador publica resultados na thread Qt, limpa resultados antigos ao solicitar nova análise e ignora resultados/erros de solicitações superadas. O inspetor passa o stream escolhido e mostra somente resultados compatíveis com a seleção atual. Nenhuma operação de análise escreve projeto, altera histórico, corte, ganho ou faixa. O botão de legendas continua com sua seleção padrão de asset; este lote não aprova sua seleção de idioma nem transcrição completa.

## Evidências e limites

**Integral R1 negativa:** caiu após 34,98 s com `0xC0000005` em `ProjectController.openProject`, chamado pela preparação de um caso de ordinal inválido. Não produziu JUnit terminal; contadores vazios não significam zero falhas. A árvore própria já saiu e nenhuma entrada nativa foi emitida. A causa permanece desconhecida, sem atribuição ao FFmpeg, ao novo stream ou aos relatos históricos de Windows. Consulta de eventos não encontrou Application Error atual; os WER BlueScreen consultados citam minidumps de dias anteriores e não provam crash da máquina nesta execução.

Diagnóstico nos mesmos 462 bytes, importando/coletando a suíte toda, executou os dez casos novos em processo novo e passou sem skips/falhas/erros. O seletor amplo de prefixo mais famílias de áudio passou 305 casos em 62,25 s. Uma repetição com nomes de módulos exatos confere a sequência anterior à falha; estes resultados não aprovam a integral nem demonstram correção da exceção nativa. Nenhuma fonte de produto foi alterada para esconder o negativo.

O prefixo exato terminou: **106 aprovados**, zero skips/falhas/erros em 38,01 s, com a coleta de todos os 3.381 casos. A integral R2 foi iniciada em seguida, nos mesmos fontes/runtime, com identificação de cada caso no log. Esta repetição responde ao crash real anterior; não é repetição rotineira de um gate aprovado. Consulte o estado terminal antes de pacote.

Sonda Win32 privada `native_fault_probe.py` preparada para registrar exceções e minidumps de uma árvore criada pela própria sonda, sem anexar a processos do usuário, manipular tela ou alterar WER/configurações da máquina. O selftest deliberado com ponteiro nulo capturou três eventos de acesso inválido e gravou três minidumps; Python/ctypes encerrou com saída 1 esperada. É teste da instrumentação, não falha nem aprovação do editor. A sonda passa exceções ao alvo; não converte crash em sucesso. O depurador altera timing, logo eventual não reprodução não prova correção. Referências de implementação: [eventos de debug](https://learn.microsoft.com/en-us/windows/win32/api/debugapi/nf-debugapi-waitfordebugeventex) e [minidump externo](https://learn.microsoft.com/en-us/windows/win32/api/minidumpapiset/nf-minidumpapiset-minidumpwritedump).

Jev recebeu apenas resumos das provas sintéticas, durante a R2, e sustentou análise do ordinal selecionado e preservação do projeto. Contradisse correção da exceção, promoção do EXE e conclusão de todo o editor. `jev-advisory.json` registra hashes dos relatos consultados e que a integral ainda estava em andamento naquele momento. Não é gate; nenhuma chave ou API foi integrada ao aplicativo.

**Afetados:** 599 casos JUnit, 594 aprovados, cinco skips por fixture TTS offline ausente, zero falhas/erros, saída zero em 322,74 s. **Mídia R4:** seis arquivos duráveis: MKV dual original, dois WAVs decodificados independentemente e três MP4s antes/depois/prévia, todos com hashes registrados. MP4s H.264/AAC 854×480/30 fps/90 quadros/3 s, vermelho em todos os quadros, segundo áudio em 880 Hz e silêncio inicial, FFprobe/decode limpos. Antes e depois têm o mesmo SHA; a análise dos dois ordinais preservou exatamente project.json.

Mídia R1/R2 usou argumentos inválidos em ClipCreate (`mediaComponent=video`, `muted`), recusados pela validação de schema. R3 comparou project.json capturado antes de uma exportação com o estado que legitimamente registra o export. Negativos e arquivos conservados. R4 observa o intervalo da análise depois do primeiro render, retém snapshots antes/depois e verifica que os clipes permanecem iguais depois das exportações/prévia. Não altera produto ou schema para aprovar o helper.

Manifesto de runtime capturado durante os afetados e usado como guarda pré/pós nos gates subsequentes: 427 arquivos de Python/Qt/numpy/FFmpeg/FFprobe/Node/configuração. Não recebe aprovação retroativa de runtimes antigos nem homologa corpus neural. O primeiro ensaio do helper assumiu Python311.dll; a implementação corrigida deriva o nome real do Python 3.13.14 em uso, sem modificar a instalação.

Compilação/Ruff passaram. Focados congelados R2: **42 aprovados, zero falhas/erros/skips**, incluindo QML real offscreen, loudness confrontado com comando independente, recusa de ordinais, chegada fora de ordem e erro atrasado. R1 tinha 40 aprovados antes dos dois casos adicionais; não é usado para congelar os novos bytes. Afetados lentos estão em execução, consultáveis nos estados reais.

Gates de mídia, integral e pacote próprios seguem os resultados efetivos; o [checkpoint](reports/CHECKPOINT-AUDIO-ANALISE-2026-10-14.json) é índice, não aprovação do produto. A integral serial exige pelo menos 60 minutos mais 15 de reserva, considerando a medição histórica de 57 minutos. Cada árvore de testes/build tem timeout e deve terminar antes das 05:00.

TypeSafe orienta manter seleção e validação determinísticas e conferir cada afirmação contra prova específica, conforme a [documentação de verificação](https://docs.typesafe.ai/cookbooks/citation_check). Nenhuma chave, SDK ou integração de serviço foi adicionada ao produto. A consulta Jev do pai continua aconselhamento sobre os fatos daquele lote, sem transferir aprovação à filha.

Nenhuma entrada nativa foi retomada após Escape/pedido de computador livre. A pergunta feita em 13/10 para retomar homologação física permanece pendente, sem repetição. Não houve integração desta filha nem promoção do EXE. Windows físico, gravação de voice-over, fala→fala, corpus/qualidade neural e os demais critérios completos F01–F15/52 IDs/V01–V08 continuam abertos.
