# Monitor Multicam sincronizado — 30/10/2026

EXE instalado SHA-256 `36c043aac19befd820ea7584615151d6a751f1147f2204fdb9b89e251e0d001a`, 205835031 bytes.
[Recibo](reports/ENTREGA-MULTICAM-MONITOR-2026-10-30.json).
Base completa `entrega/PemaraVideoStudio-2026-10-30-multicam`.
Backup `artifacts/release_multicam-monitor-20261030-r1/root_before`.

## Entrega

Reproduzidos dois defeitos reais: o Multicam continuava tocando oculto; Espaço comandava o Programa. Agora Fonte/Programa/Multicam têm propriedade independente do transporte. Ao sair, o player oculto pausa, sem perder seleção, posição, câmera ou faixa escolhida. O Multicam recebe J/K/L, shuttle, passos ±1/±10, Home/End e nove comandos de câmera remapeáveis pelo catálogo comum, menu e paleta. Campo de texto e popup não trocam câmera nem editam timeline. Refresh conserva câmera e cortes locais por fonte.

O tempo global considera sourceTime=tempo-offset+inPoint. Troca ao vivo conserva esse instante, consulta PTS reais no novo arquivo e só então retoma; fps diferente não inventa quadros. Intervalos sem imagem ficam pretos/silenciosos enquanto o relógio global anda; não pula ao início de outra câmera. Reverso é sem áudio, com restauração do mute/1×. Cada ângulo usa o URL codificado e compatível com a faixa escolhida fornecido pelo MediaController, incluindo espaços, acentos, # e %. Carregamento é adiado até sourceChanged terminar de invalidar o worker anterior, com prazo de carga e encerramento explícito dos processos/decoder próprios. O probe limitado é o mesmo do Fonte, sem índice proporcional ao tamanho do arquivo.

A janela mínima de 1000×720 revelou também controles fora do painel 411×293 e seletor com 558 px. A área rolável e a quebra da linha de gravação tornam os sete controles verificados acessíveis sem overflow horizontal. Repeater é verificado pela árvore visual, não apenas pela posse de QObject. Isto é geometria offscreen, sem aceite físico/DPI.

## Provas mínimas

22 casos únicos direcionados, zero falhas/erros/skips: relógio/offsets e fps distintos, troca ao vivo, gaps antes/depois, EOF/reverso, áudio escolhido decodificado (660 Hz), seleção real de clipe e cursor oculto, refresh, URLs especiais, comandos remapeados, menu por clique e paleta por busca sem acento, popup/texto, geometria e lifecycle. Os vinte caminhos normais precedem apenas duas guardas de estado fechado; o recibo conserva a versão por hash e explicita a reutilização de escopo. O caso de encerramento testa essas guardas; um caso externo carrega os três monitores simultaneamente e confirma recorte/tempo/áudio/seleção independentes. A jornada final roda os bytes finais do EXE. Sem integral, afetados amplos, corpus ou stress.

Jornada do EXE: áudio selecionado 660 Hz, câmera seguinte azul/880 Hz, offset 1 s, quadro observado local 550000 µs no tempo global 1,55 s, seleção/cursor/projeto intactos, gap inicial/final, retorno reverso e restauração de mute/velocidade. Três outputs volume zero e captura digital de buffers; nenhum som, microfone ou tela. Prévia/export da timeline preservada: 60 quadros/2 s/H.264/AAC, export 854×480, tom original 440 Hz, FFprobe e decode integral limpos. Essa exportação não aprova política de áudio mestre nem aplicação de cortes multicam.

Compilação/Ruff, 495 fontes congeladas, CodeType/QML/entrada exatos, mesmo EXE ensaiado/instalado/distribuído e backup verificado. Configurações/perfis e EXE anterior preservados. Queda nativa 0xC0000005 do monitor-r2 permanece negativa: ocorreu durante processamento Qt na preparação de caso posterior a uma asserção falha; causa específica não comprovada. Não reapareceu nas verificações finais citadas; não se declara codec ou falha nativa corrigidos por inferência.

## Continuação

F03.02 entregue tecnicamente. F04.05 entregue tecnicamente pela composição das provas de Programa/Fonte, ferramentas e foco anteriores com os novos caminhos Multicam do catálogo compartilhado. F10.02/F10.03 e o contrato completo continuam abertos. Próxima frente: revisar offsets/áudio mestre e aplicação/edição dos cortes, com travas, pares A/V e histórico únicos; o núcleo antigo de aplicação ainda precisa dessa verificação própria. Nenhum aceite de voz geral ou hardware físico é inferido.
