# Transporte reverso e J/K/L — 30/10/2026

EXE instalado: SHA-256 `b70c9f33517bb439048260db6d93763e315d49eff3891051eabd1ab7902d36e0`, 205738758 bytes. [Recibo](reports/ENTREGA-TRANSPORTE-2026-10-30.json). Base completa: `entrega/PemaraVideoStudio-2026-10-30-transporte`. Backup da biblioteca: `artifacts/release_transport-clock-20261030-r1/root_before`.

## Problema e correção

O reverso subtraía tempo do playhead já arredondado a cada tick e ainda forçava um quadro quando o tempo decorrido era zero. O piso podia consumir quase um quadro extra por tick, alterando a velocidade e acumulando deriva. Agora o relógio conserva a posição fracionária; somente a posição apresentada é quantizada pela política de piso existente. Busca durante reverso reancora esse relógio; pausa, troca de modo e retomada o reinicializam. Nenhuma regra de edição ou render foi substituída.

O baseline inicial tinha tolerância de meio quadro e FPS de projeto/preview do fixture distintos. Seu negativo permanece preservado. O fixture final usa FPS alinhado e tolera um quadro, coerente com o piso do produto. Executado contra os bytes preservados do controlador anterior, ele registra 10 falhas em 14 casos, sem erro de construção. A prova negativa foi privada, sem reverter o editor instalado.

## Uso

J: reverso 1×, 2× e 4× ao repetir. K: pausa. L: avanço 1×, 2× e 4×; após pausar, volta a 1×. Shift+J/L inicia shuttle a 2×. O indicador do Programa mostra a velocidade. Reverso é navegação por quadros/buscas e fica **sem áudio**; ao pausar ou retornar, a vontade de mudo do usuário continua respeitada.

## Evidência e limites

Vinte casos únicos focados aprovados: 24/25/30/60 fps, velocidades 1/2/4×, tempo zero, busca/pausa/retomada, forward/gap, mute, invalidação de prévia e J/K/L/shuttle pela janela QML. Repetições não são somadas. A execução real e a prova no EXE usaram duas mídias H.264/AAC, uma vermelha e outra azul, com gap preto; o sink efetivo capturou vermelho→preto→azul e azul→preto→vermelho. Indicadores, fim/zero, pausa, retorno a 1× e histórico sem alterações foram verificados.

Saída de áudio privada forçada em zero preservou os flags reais de mute para medir que o reverso silencia; nenhuma escuta ocorreu. Foram medidas as seis combinações direção/velocidade e seus desvios com tolerância de partida/timer. O backend pode não sustentar 4× exatos sob carga; isso não certifica desempenho prolongado nem qualidade auditiva.

Prévia e exportação retidas passaram FFprobe/decode e todos os 60 quadros em 2,5 s: 24 vermelhos, 12 pretos e 24 azuis. 476 fontes congelados/420 Python compilados, Ruff e bundle CodeType/QML aprovados. Instalados os mesmos bytes da jornada, com backup; quatro configurações de runtime permaneceram iguais. Não houve reexecução de corpus, suíte ampla, IA/voz ou instalador inalterados.

P292/P293 entregues tecnicamente neste monitor/timeline; F04.05 avança parcialmente por abranger também outros atalhos, ferramentas, menus e contextos. F05 amplo, outras rotas de edição/reprodução, avaliação física/auditiva, DPI/monitores e o objetivo completo continuam abertos. O objetivo permanece ativo.
