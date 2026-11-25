# Cortes multicam e áudio mestre — lote iniciado em 30/10/2026

EXE instalado SHA-256 `53b9cece88bf9866baff3683d223d0d29ac80022731063d823f1d65f33a41a66`, 205867534 bytes.
[Recibo](reports/ENTREGA-CORTES-MESTRE-2026-10-30.json).
Base completa `entrega/PemaraVideoStudio-2026-10-30-cortes-mestre`.
Backup `artifacts/release_multicam-edit-20261030-r1/root_before`.

## Defeitos e implementação

Cinco negativos reais reproduziram perda de sobras/ganho, desrespeito a travas de clipe/faixa, exclusão em outra faixa e clamp de câmera sem imagem naquele instante. A aplicação antiga foi substituída pelo mesmo planejador de overwrite A/V do Fonte, sobre clone validado. O lote inteiro escreve uma vez; uma recusa tardia não deixa alteração nem grupo de histórico. Clipes alterados são normalizados para redo idêntico; intactos permanecem exatos. Intervalos fora de câmera/recorte/mestre e cortes sobrepostos são recusados com mensagem, sem inventar outro instante.

Fonte/cortes têm modelos tipados: offsets, In/Out, stream por câmera e modo follow/master/none. Câmera/stream mestre geram áudio separado e silenciam os novos visuais, com mapa sourceTime=tempo-offset+inPoint. O mestre cobre a união dos cortes em blocos contíguos, preservando gaps não selecionados e seus pares A/V. Destinos vídeo/áudio são explícitos; o primeiro corte cai no cursor e os demais mantêm distâncias globais. Ajustes da fonte usam histórico esparso; aplicar usa uma entrada compartilhada com a timeline. Undo de ajustes não apaga clipes.

A interface agora permite criar uma fonte com 2–16 vídeos, escolher alinhamento de inícios/finais, marcador, timecode inicial informado ou áudio, revisar offsets/In/Out e escolher áudio para a timeline. Criação/sincronização é worker cancelável, sem prender o lock do editor durante decode; fechamento cancela/encerra seus processos e ignora callbacks atrasados. Correlação usa até 120 s, grade de 50 ms e lag de até 20 s; silêncio/áudio sem correspondência não recebe offset fabricado. Timecode inicial usa inicial-min(iniciais), enquanto marcador/áudio usam o instante comum da fonte. Stored offsets antigos não são recalculados. Marcador e timecode exigem valores explícitos; não há promessa de leitura automática de qualquer tag/drop-frame.

Gravar trecho pausa/espera quadro confirmado, registra a faixa ouvida e avança a fila. Duração aceita centésimos. A escuta do Multicam continua na câmera e o mestre é aplicado à timeline, como explicado no diálogo; o Programa permite conferir esse resultado. A linha de controles se adapta por quebra e rolagem à janela mínima.

## Evidência mínima

29 casos únicos, zero falhas/erros/skips: 28 direcionados finais em 25.63 s e uma integração externa de duas câmeras reais por áudio em 4.29 s. Incluem sobras/ganho, travas/targets, lacunas e pares A/V, lote sem escrita parcial, mestre/offsets/cursor, histórico esparso e redo, timecode pelo formulário, modelo de fontes, edição na janela, cancelamento sem lock da UI, fechamento com callbacks pendentes, geometria mínima e alternância dos três monitores. O teste externo gera câmeras com o mesmo envelope e um segundo de atraso; o worker produz offsets correspondentes sem editar a timeline. Não é corpus de qualidade geral.

A jornada do próprio EXE passou: faixa do mestre travada recusa mantendo JSON/fila/histórico; lote destravado preserva ganho 0,25 fora da região; configura câmera/stream mestre 1; aplica dois vídeos em 0,5/1,7 s e mestre 1–3,4 s da fonte; undo/redo do lote; roll de 100 ms após aplicação; novo undo/redo; reabertura conserva modelo/configuração. Prévia/export retidas: H.264/AAC, 90 quadros/3 s, export 854×480. Todos os quadros: 57 vermelhos e 33 azuis no corte ajustado. FFT do mestre ~660 Hz, ganho ~1, vazamento da câmera ~1,24e-6, FFprobe e decode integral limpos. Somente captura digital, outputs volume zero, sem tela/microfone/som.

502 fontes congeladas, compilação/Ruff e bundle CodeType/QML/entrada exatos. Mesmo EXE ensaiado/instalado/distribuído; backup e configurações verificados. Sem integrais, afetados amplos, stress ou corpus. Negativos e limites ficam no recibo. Falha nativa histórica de lote anterior não é atribuída nem declarada corrigida por inferência.

## Limites e continuação

F10.02 entregue tecnicamente no suporte explícito acima; F10.03 permanece parcial, com aplicação/roll comprovados e gravação automática ao vivo pendente. Não é aceite físico/auditivo, de todos os formatos de timecode, de gravação automática dos gestos ao vivo, de todas as ferramentas pós-corte ou de desfazer/remover a criação da fonte. Fonte ajustada depois não reescreve silenciosamente clipes já aplicados. O contrato completo de editor/voz permanece aberto; próximos itens seguem a lista consolidada, com provas mínimas por caminho.
