# Entrega técnica — prévias e proxies canceláveis

EXE instalado: `b7f2a79dcb3712e1be586042a95f5d59a2f33cd1c3e733708264069de53d6d80`, 205946916 bytes. Base completa: `D:\Pemara_editor\entrega\PemaraVideoStudio-2026-10-31-previas-proxies`. Backup conferido: `D:\Pemara_editor\artifacts\release_media-tasks-20261031-r2\root_before`. Recibo `docs/reports/ENTREGA-PREVIAS-PROXIES-2026-10-31.json`.

## Resultado

Um supervisor de mídia reúne o backfill automático, a geração de proxy e a recuperação manual de miniatura/forma de onda. A Biblioteca mostra etapa, arquivo, progresso, Cancelar processamento e Tentar novamente. Prévias por asset também têm entrada explícita. IO fica no worker; propriedades e refresh são entregues por signal enfileirado na thread Qt. Trocar projeto e shutdown cancelam a tarefa própria; o worker é aguardado com limite. Importação agora pode cancelar também durante prévias/proxy automático, não apenas na cópia.

O runner próprio usa Popen oculto, deadline e polling de cancelamento; encerra e recolhe seu processo FFmpeg/FFprobe antes de retornar. Progresso vem de out_time_us do FFmpeg em arquivo temporário privado e é removido ao terminar. A waveform continua limitada a 600 s/mono 8 kHz; o progresso corresponde a esse trecho, não ao arquivo inteiro quando maior. Nenhum processo do usuário é encerrado.

Miniaturas e JSON de waveform usam temporário mais replace, com limpeza em falha/cancelamento. Um ENOSPC não trunca a waveform anterior. JSON corrompido/valores não numéricos não derrubam o leitor e são regenerados. Cache-lock espera de forma cancelável; geração alterada recusa publicação de metadados. Proxy continua em arquivo de geração novo, com validação de catálogo e CAS, mantendo versões anteriores. Etapas já concluídas podem permanecer após um pedido tardio de cancelamento; não há rollback de resultados já comprometidos.

Uma falha por asset não interrompe os demais do lote. O resultado relata falha e a nova tentativa inclui somente IDs reprovados; derivados válidos dos demais permanecem. Erros não são convertidos em sucesso nem repetidos automaticamente em laço.

## Provas mínimas

11 focados finais aprovados nos mesmos bytes congelados, zero skips/falhas/erros, 16.64 s. Cobrem falha de escrita com cache anterior intacto, waveform corrompida regenerada, FFmpeg real cancelado após progresso e por timeout com processo recolhido, proxy anterior preservado, falha/retry pela janela, shutdown durante encoder, isolamento de erro em lote e retry só dos reprovados, caches reais e importação/troca de projeto. Índice `artifacts/media_tasks_20261031/focused-acceptance.json`.

A jornada no próprio EXE gerou miniatura e waveform automaticamente; criou proxy 540p, cancelou um encoder real na troca para 720p pelo botão, preservou projeto/cache/proxy anteriores e gerou 720p ao tentar de novo. Forçou FFmpeg ausente apenas no perfil/objeto privado para o waveform e recuperou pelo retry, mantendo thumb/clipes. JPEG/peaks e proxy 720p foram conferidos, incluindo decode. Prévia/exportação retidas: 60 quadros/2 s/H.264/AAC, todos vermelhos, 440 Hz/ganho .25, FFprobe/decode completos. Originais/derivados/configs/backup/base foram conferidos por SHA; bundle e entrada exatos dos 517 fontes.

Negativos preservados: original-r1 reproduz cache parcialmente sobrescrito; batch-original-r6 reproduz interrupção indevida do lote após o primeiro erro. A preparação r1/final-r5 pertence a bytes anteriores e foi conservada; somente r2/final-r7 aprova a correção de lote. Sem integral, afetados amplos, corpus, stress, tela, entrada nativa, microfone ou som audível.

F02.04 técnico entregue no escopo descrito. Não aprova F02 inteiro, seletor/drop físico, religação F02.05 nem o editor completo. Objetivo permanece ativo.
