# Encerramento de processos — 01/11/2026

Objetivo: fechar a janela entre criação e registro dos workers na coleta do shutdown. Alteração usa o mesmo process_lock, mantém factories/flags e recusa tarefa terminal/cancelada/serviço fechado. Sem mudar open_path/Explorer. Registro legado continua disponível para compatibilidade; sondagem NVENC já usa seu próprio bloqueio atômico.

Negativo original-r2 reproduziu shutdown retornando enquanto filho privado já existia mas aguardava registro; finally recolheu o filho. original-r1 falhou por API ausente, não é reprodução da corrida. Não atribuir WER histórico a esta condição. Não promete recolher descendentes após morte forçada do processo principal; Job Object Windows foi considerado e não implementado neste lote.

Apenas testes focados e pacote/checkpoint silencioso. Nenhuma suíte ampla, tela, microfone ou som. Executável instalado permanece baseline até gates reais. Recuperação/disco e demais critérios F15 continuam parciais fora da prova deste lote.


Jornada forced-reopen-r2 aprovada: árvore própria do EXE encerrada à força durante export, revisão11/cortes/ganho/asset/mídia/dez revisões por bytes, reabertura pelo núcleo congelado e job interrupted. Não morte dentro da escrita, gesto não confirmado ou coleta automática de descendentes. R1 negativo comparou asset público e bruto; diagnóstico mostra somente url derivada. R2 confere a URL explicitamente e compara restante exato, produto inalterado. Preservar ambos.
