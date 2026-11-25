# Áudio de proxies gerados — 03/10/2026

**Checkpoint posterior de 03/10 — áudio de proxies gerados:** baseline bilíngue conservado: proxy perdia a segunda faixa e os títulos. Geração agora mapeia todos os áudios, conserva idioma/título/ordinal, confere o arquivo com FFprobe e usa cópia distinta antes de publicar. Cache antigo incompatível regenera; a cópia válida é reutilizada. Mudança de fonte/projeto durante o job não publica na mídia/projeto errado; falhas preservam arquivos referenciados. **69 direcionados aprovados**, zero falhas/erros/ignorados: sete novos cenários, FFT de 440/660 Hz, decoder real do Fonte com dois áudios e seleção por API Qt, EOF/inserção válida e worker real com troca de projeto no sinal de início. 407 fontes congelados/cinco diferenças da candidata anterior. **Afetados com lentos: passed: 659 casos, 0 falhas, 0 erros e 1 ignorados.** Integral/pacote próprios ficam para o próximo lote combinado; candidata de 406 fontes não contém este reparo. Seleção de áudio pela interface do Fonte continua pendente. Raiz/EXE principal preservados; nenhuma promoção ou declaração de editor completo. [Provas e próxima etapa](LOTE-PROXY-AUDIO-2026-10-03.md).

## Defeito e implementação

Uma fonte real 1280×720, inglês/440 Hz e português/660 Hz, virou proxy 540p com apenas inglês e sem o título. O FFmpeg agora usa -map 0:v:0 e -map 0:a?; AAC é codificado para todas as faixas. Idioma é preservado e títulos individuais ficam em handler_name do MP4. O catálogo usa esse campo quando title não existe, ignorando o nome genérico SoundHandler. A sonda pede ambos os campos.

A geração lê o catálogo real fora do lock, valida os mesmos idiomas/títulos/canais no resultado e confere caminho/geração/proxy atuais antes de gravar. Usa nome único, preserva revisões/decoders antigos e limpa só arquivos não referenciados. Reuso de cache exige preset/altura, timestamp e catálogo compatíveis. A regeneração do proxy antigo de uma faixa foi comprovada; a segunda chamada conserva arquivo/timestamp.

O worker captura project_id antes de emitir proxyStarted; usa essa identidade para geração e previews. Só atualiza a biblioteca se ainda for o mesmo projeto. O teste real muda o projeto no callback de início e verifica conclusão no projeto original.

## Evidências

- [Baseline: faixa/títulos perdidos](reports/PROXY-AUDIO-BASELINE-2026-10-03.xml).
- [407 fontes congelados](reports/PROXY-AUDIO-FONTES-ESTADO-2026-10-03.json).
- [69 direcionados](reports/PROXY-AUDIO-DIRECTED-ESTADO-2026-10-03.json).
- [Afetados com lentos](reports/PROXY-AUDIO-AFFECTED-ESTADO-2026-10-03.json).

Ruff/compilação passaram. Sete cenários novos: catálogo/tons, regeneração/reuso, religação concorrente, gravação recusada, exceção após commit, decoder Fonte de dois áudios/EOF/inserção e worker real com mudança de projeto. A primeira fixture de cache envelhecia a fonte em só um segundo; sob carga o proxy era mais recente e o reuso era correto. Ela agora usa o timestamp máximo fonte/proxy antes de forçar regeneração; a falha inicial e ambos os relatórios foram conservados.

## Próxima etapa e limites

A seleção da segunda faixa no teste é uma chamada à API real de Qt: ainda falta o seletor do usuário e sua transferência para o clipe inserido. O pipeline manual completo não depende de Jev; nenhuma chave foi integrada/copiada para o editor. Não repetir integral/build por item nesta noite: a candidata anterior pertence aos 406 fontes e sua suíte/pacote não aprovam esta revisão de 407.

Próximo lote: seletor de áudio do Fonte com estado por origem; In/Out/posição conservados ao alternar monitores; aplicar o ordinal original ao inserir/sobrescrever com compatibilidade dos slots atuais; comparar preview/export com tons conhecidos e undo/redo. Proxy externo incompatível precisa usar áudio/fonte compatível sem escolher outra faixa silenciosamente. Só então integral/pacote do lote final. Áudio vinculado em faixas separadas, imagem com duração editável, transporte exato e Multicam continuam no F03.

A janela física continua sem nova entrada de Computer Use após Esc. Raiz, EXE principal, árvores e relatórios anteriores foram preservados. Nenhuma caixa ampla ou promoção foi aprovada.
