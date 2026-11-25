# Copiloto: histórico de cor e recuperação — 31/10/2026

EXE instalado SHA-256 `eb3cbf8dd6016722c06f3af5fa20c3508cd4c8f6c93623b7145f2ad97ea5f2b5`, 206293267 bytes. Base `entrega/PemaraVideoStudio-2026-10-31-copiloto`; backup `D:\Pemara_editor\artifacts\release_copilot-grade-20261031-r1\root_before`. Recibo `docs/reports/ENTREGA-COPILOTO-HISTORICO-2026-10-31.json`.

Falha real reproduzida nos bytes do pai: tarefa grade.set deixava contraste1,2 após Undo; grade.set seguido de ferramenta inválida informava undone=true e também deixava1,2. Os negativos e fontes originais estão preservados.

Tarefas agora capturam cor explicitamente. Cor isolada usa delta por campo e preserva outros parâmetros e trabalho posterior. Cor e timeline no mesmo plano compartilham uma entrada de histórico e são restauradas num commit validado. A execução confere revisão desde a proposta e entre passos. Falha/cancelamento tenta a reversão sob revisão válida; ferramenta que grava e depois falha também é considerada. Se não puder reverter, relata a falha de recuperação e atualiza o editor, sem afirmar que nada foi alterado. Plano sem alteração não cria histórico nem promete Ctrl+Z.

16 testes focados passaram nos 577 arquivos congelados, sem skips/falhas/erros: onze novos e cinco regressões selecionadas. Compilação/Ruff e igualdade do bundle passaram. Sem integral, afetados amplos, stress ou corpus.

Janela Qt privada com fontes congeladas executou uma proposta tipada injetada pelo controller, cor0,8→1,2, cache, Undo/Redo, tarefa mista cor/texto e falha com reversão real. Duas prévias e exports854×480/105quadros/3,5s/30fps/H264/AACestéreo48kHz, referências independentes RGB/PCM, planos BT709 do sink e decode passaram em 28.94s. A cena foi nas fontes, não no EXE; sete binários Python/Qt conferem byte a byte com o bundle. O próprio EXE passou checkpoint essencial com render480p/decode e reabertura do projeto em outro processo. Sem tela, entrada nativa, microfone ou som audível.

Limites: cada ferramenta ainda faz seu commit; uma entrada de histórico não significa uma revisão única por plano. Alteração independente entre passos impede rollback para não apagá-la: passos anteriores podem permanecer, e a falha é informada. Não se aprovam todas as ferramentas/jobs/assets por esta prova. Planos QA são determinísticos, sem avaliação de LLM/interpretação/provedor. F11.03/F11.04 ficam parciais; demais critérios, voz e editor completo continuam abertos.

Negativos: dois testes de controller foram recusados corretamente por IA desligada na configuração privada. QA passou a injetar modo local só em memória, mantendo o bloqueio do produto. CenaR1/R2 comparou dicionários crus de captionStyle e encontrou apenas caixa de letras em três cores hexadecimais; grade era exata. R3 compara essas cores por valor normalizado, mantendo todos os demais campos exatos e sem mudar produto. Relatórios brutos preservados. Cache18/25 mantido; negativos QtCPU/QML antigos não atribuídos continuam conservados.
