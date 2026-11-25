# Reparo de release — 06/10/2026

Janela autorizada: 01:00–05:00 America/Sao_Paulo. Continuação R00/R01/R02 em U01/U02 do plano unificado; EXE principal e revisões anteriores preservados.

## Base e reconciliação

A base correta é `artifacts/composicao_herdada_20261001/source_linked_commands_repair_v1_20261005`, com 428 fontes e runtime declarado. A cópia ativa é `source_release_repair_v2_20261006`. A conferência inicial encontrou zero divergências nos manifests das três revisões posteriores ao antigo checkpoint: Slip desktop, baseline de comandos vinculados e reparo dos comandos vinculados.

O R3 antigo terminou reprovado. XML/log registram 3158 nós de caso, 17 pais com falha, 29 nós de falha e seis casos ignorados; o resumo do pytest contabiliza subtestes separadamente. Rootdir e versões foram associados nominalmente. Exit code capturado e hashes comprovados no instante daquela execução continuam desconhecidos. A integral nova não transfere aprovação para o R3 antigo.

O protótipo inicial `source_slip_desktop_v1_draft_20261006` foi preservado, mas foi superado pela descoberta da implementação posterior do Slip. Seus testes parciais não aprovam uma release; não deve substituir a base atual nem ser empacotado por engano.

## Alterações da cópia ativa

- HyperFrames usa perfil headless privado, timeout e encerramento de árvore própria. Edge recebe o argumento observado de prevenção do relançamento de compatibilidade: antes o launcher saía com código zero antes da imagem; o filho produzia a imagem posteriormente. Chrome e Edge reais passaram com pixels vermelhos/azuis, FFprobe e decode integral. Nenhum perfil pessoal foi usado.
- Capturas de composição agora preservam duração e FPS solicitados. O comando antigo limitava os quadros codificados à quantidade de capturas; uma captura para um segundo a 24 FPS produzia apenas um quadro. Agora uma captura produz 24 quadros em um segundo e uma ou três capturas produzem 48 quadros em dois segundos, confirmados pelo FFprobe.
- Os 13 modos de blend mantêm os mesmos contratos e verificações de pixels; cada teste escreve em diretório próprio, evitando os destinos compartilhados que deram `Permission denied`. Nenhuma ACL foi alterada.
- Descoberta SAPI PT-BR verifica seleção efetiva, em vez de apenas enumerar vozes instaladas. Maria está instalada, mas `SelectVoice` falha nos contextos privados atuais de 32 e 64 bits. A interface informa indisponibilidade e desabilita geração; o backend não cria asset/job vazio. Os três testes de síntese/jornada real ficam explicitamente ignorados nesse contexto: **síntese não validada**. Isso não fecha voz Windows nem voz neural.
- Faders/pan de faixa e slider de efeito identificam o gesto do pressionar ao soltar. Uma pausa longa não fragmenta uma ação de desfazer; outro pressionamento e uma alteração externa de revisão não são absorvidos. Foram verificados controller/histórico, undo/redo e ponte QML offscreen com movimento real de ponteiro.
- O runner dos afetados limita a execução e encerra somente sua árvore de processos em timeout/interrupção. Um teste real confirma encerramento do filho/neto próprio; entradas de limite inválidas são recusadas antes de iniciar processo.

## Provas e limites atuais

Compilação de 388 arquivos Python e Ruff dos alterados passaram. Focados finais R5: 121 aprovados, três ignorados e 13 subtestes aprovados; zero falhas/erros, 58,8 segundos. Inclui QML e slots. Afetados R1: 58 módulos, 1004 aprovados/três ignorados, zero falhas/erros, 715,1 segundos. A ausência de texto do pytest no log expôs a perda de stdout/stderr do processo oculto; o runner passou a encaminhar os streams explicitamente, e um filho real verifica ambos.

Somente o runner e seu teste mudaram após os afetados R1. A reutilização dos demais bytes foi comprovada por comparação integral dos manifests. Afetados R2 com lentos/fumaça validaram o delta: seis módulos, 87 aprovados, zero falhas/erros/ignorados, 35,3 segundos, com cabeçalho/progresso/log legíveis. O relatório R2 registra o SHA do gate R1 reutilizado e os dois arquivos distintos, sem atribuir os 1004 casos à execução do delta.

As 430 fontes foram congeladas. Integral própria R1: **3163 aprovados, nove ignorados e 92 subtestes aprovados**, zero falhas/erros, 2040,8 segundos, dois workers/loadscope. Nove ignorados: três jornadas SAPI; cinco jornadas de fala/Whisper/legendas/tradução local sem fixture TTS offline; um caso de symlink não permitido na plataforma. Esses caminhos permanecem sem validação. Quatro avisos são de depreciação de dependências (httpx/Starlette e alias anyio nos dois workers). O dump de faulthandler aos 180 s pertence a uma composição que depois passou em 339,49 s; não foi tratado como deadlock aberto.

Build isolado passou em 210 s. Candidata: `dist_release_candidate_20261006_release_repair_v2/PemaraVideoStudio.exe`, 205480935 bytes, SHA-256 `07672087cf5934a9f117d3a256806e52859d25e974d729ec2a8347a39c7eff54`. Bundle: **150 módulos Python, 40 arquivos QML/JS e entrypoint iguais às fontes**. O renderizador web standalone foi incluído explicitamente como hiddenimport; isso não comprova sua rota na UI. Quatro fontes não importadas estão inventariadas, sem aprovação implícita. O aviso de hiddenimport tzdata ausente foi observado; CLI/decoder/export dos fluxos exercitados passaram, sem atualização de dependências fora do lote.

EXE CLI em perfis novos e temporários próprios: smoke 15,2 s; checkpoint 9,9 s, ambos aprovados. Jornada: importar, split, volume, reproduzir/seek, salvar/reabrir e exportar. FFprobe/decode: 480p H.264/yuv420p, 30 FPS, 60 quadros/2 s, AAC mono/48 kHz, decode integral sem erro. **Gestos novos e Slip pela UI empacotada/física não estão aprovados.** EXE principal não foi promovido; raiz e 17 revisões anteriores e seus relatórios foram reconferidos. Auditoria: nenhum processo próprio restante no fechamento deste lote, 22,24 GiB livres.

TypeSafe/Jev foi usado somente pelo agente para conferir alcance das provas. Confirmou gates privados e sugeriu diagnóstico de contexto Slip; não foi usado como prova funcional. A associação histórica de hashes/exit code continua desconhecida, mesmo quando uma classificação do serviço chama a afirmação de contradita. Credencial não foi copiada nem integrada ao editor.

Checkpoint: [CHECKPOINT-REPARO-RELEASE-2026-10-06.json](reports/CHECKPOINT-REPARO-RELEASE-2026-10-06.json). Matriz derivada mantém 166 linhas, limites/aceites físicos pendentes e percentual de esforço desconhecido. A tentativa de atualizar o texto do agendamento falhou no MCP do app; arquivo de automação permaneceu intacto e janela 01:00–05:00 preservada. Ler este checkpoint e o plano real antes das notas antigas do disparo.

Relatórios desta revisão usam o prefixo `RELEASE-REPAIR-V2` em `docs/reports`, com comando, PID próprio, limite, exit code, manifest e XML por tentativa. R1/R2 negativos e o diagnóstico SAPI anterior com erro de parsing permanecem preservados; o checkpoint final deve reconciliar processos encerrados e distinguir erro de parser de síntese.

Sequência privada deste lote concluída: afetados/delta → congelamento → integral própria → build isolado → bundle → CLI/FFprobe. Só os gates efetivamente executados recebem aceite. Interface empacotada dos novos gestos, homologação física, integração na raiz e editor completo permanecem separados.

Após os gates privados, diagnosticar primeiro o contexto do diálogo Slip e a digitação real QML conforme [o roteiro de leitura](ROTEIRO-CONTEXTO-SLIP-2026-10-06.md); são hipóteses ainda não reproduzidas. Depois seguir R03: rotas desktop de roll/slide/extend/rate stretch, junção de pares, política de ripple, nest/flatten/agrupamento e retime audível, com travas e undo/redo atômicos. Voz permanece na posição prevista no plano unificado; não instalar motor neural durante a integral do editor.
