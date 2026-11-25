# Plano de execução para finalizar o Pemara Video Studio — 21/10/2026

Este plano organiza a execução; **não declara o programa concluído nem inicia implementação**. A fonte de estado permanece [a lista consolidada](CONCLUSAO-CONSOLIDADA-2026-10-20.md). [Mapa dos 166 critérios por lote](reports/PLANO-EXECUCAO-FINAL-2026-10-21.json).

Baseline instalado conferido: SHA-256 `686676000c1035579b6d1e21b3833abb6b575729390d6a605ff217d65d76cbdd`. Busca semântica responsiva e recuperação de conexão entregues e verificadas; preservar suas provas.

## Escopo e regra de conclusão

Estado atual: 33 entregues, 34 parciais, 91 pendentes, cinco com evidência histórica, um com homologação humana pendente e dois adiados. São critérios, com sobreposições entre fluxos e IDs, não 166 funcionalidades independentes. Pendente pode significar falta de prova. Uma mesma jornada pode fechar mais de um critério quando demonstra todos os requisitos envolvidos.

O objetivo é fechar o contrato ativo, sem reduzir recursos nem reabrir entregas válidas. As três frentes prioritárias não esgotam o contrato: persistência, render/export, áudio, IA, distribuição e aceite também precisam de fechamento. A contagem da matriz não é percentual de produto concluído.

## Ordem e dependências

L0 → L1 trim → L2 Auto Reframe → L3 layouts → L4 integridade/edição → L5 imagem/exportação → L6 áudio/legendas/multicam → L7 IA/voz → L8 distribuição → L9 aceite. Essa é a fila de trabalho, não uma afirmação de que todos os módulos dependem tecnicamente do anterior. Dependências técnicas descobertas e falhas concretas críticas podem antecipar um reparo limitado.

### L0 — Conferir evidências e fechar a fila

**Trabalho:** Comparar módulos/provas aos bytes atuais; distinguir ausência de implementação, falha concreta, prova reaproveitável e aceite humano. Registrar cada lacuna em termos verificáveis, sem transformar pendente em função ausente.

**Condição de saída:** Cada critério aberto tem diagnóstico, responsável, dependência, próxima ação e prova de fechamento. Reconciliar documentos sem promover estados por inferência.

**Critérios principais:** Todos os 166, para triagem e reaproveitamento de evidências..

### L1 — Trim avançado

**Trabalho:** Implementar Trim Monitor com as duas bordas; depois Dynamic Trim e JKL Trim. Reutilizar comandos existentes, limites de fonte e histórico. Entrar/sair do modo deve restaurar transporte e foco.

**Condição de saída:** Corte válido e corte recusado nos limites; vínculos A/V, faixa travada e Sync Lock respeitados; gesto com undo/redo coerente; prévia e exportação curta concordam. Revisar impactos em seleção, playhead, clip model, split, trim, ripple, delete, undo/redo, preview, áudio, sincronização A/V, decoder, cache, render e exportação; executar apenas provas necessárias ao caminho alterado.

**Critérios principais:** P292, P293, P315, P325, P328, P329, P330.

### L2 — Auto Reframe

**Trabalho:** Analisar o alvo/movimento e gerar enquadramento revisável por keyframes em 16:9 e 9:16; cancelamento e identidade do cache. Reaproveitar tracking existente quando adequado; concluir a dependência necessária antes do recurso.

**Condição de saída:** Um trecho curto com alvo móvel, correção manual, cancelamento e salvar/reabrir; arquivo vertical preserva trajetória, duração e legendas. Escala de overlay sozinha não fecha Auto Reframe.

**Critérios principais:** F09.05, P340.

### L3 — Painéis e layouts completos

**Trabalho:** Redimensionar, destacar, reencaixar e salvar visibilidade/posição/tamanho. Migrar preferências existentes; recuperar painel quando a tela desaparece. Unificar paleta, menus e atalhos e conferir foco/acessibilidade.

**Condição de saída:** Layout persiste após reinício; nenhuma janela órfã ou duplicação de estado do projeto; ações têm disponibilidade correta. Geometrias/DPI podem ser exercitados offscreen; interação física e desconexão real de monitor ficam para aceite autorizado.

**Critérios principais:** F14.01, F14.02, F14.03, F14.04, F14.05, P237, P291, P326, P371, P372, P373, P404, P405, P406, P407, P408, P409, P410.

### L4 — Projetos, montagem e recuperação

**Trabalho:** Conferir primeiro o que já existe em importação, biblioteca, Fonte, A/V vinculado, sequências, seleção e histórico. Corrigir apenas lacunas demonstradas. Fechar salvamento atômico, migração, autosave, recuperação, falhas de disco e religação de mídia.

**Condição de saída:** Projeto curto importado/editado/salvo/reaberto mantém cortes, vínculos, efeitos e referências. Falha de gravação preserva último estado íntegro. Alterações fora do escopo não são apagadas. Defeito concreto de corrupção/crash/exportação tem prioridade imediata e pode antecipar este lote.

**Critérios principais:** F01.01, F01.02, F01.03, F01.04, F01.05, F02.01, F02.02, F02.03, F02.04, F02.05, F03.01, F03.02, F03.03, F04.01, F04.02, F04.03, F04.04, F04.05, F04.06, F15.01, F15.02.

### L5 — Prévia, composição, cor e exportação

**Trabalho:** Conferir paridade preview/export, keyframes, transições, máscaras, tracking/estabilização/rolling shutter, warp, scopes/HDR, decoder, resoluções, caches, indicador de quadros e Smart Rendering. Fechar fila/cancelamento/erros de exportação e codecs efetivamente anunciados.

**Condição de saída:** Reutilizar padrões e saídas válidas; produzir somente comparações curtas para as lacunas. FFprobe, decode e sinais/quadros demonstram duração, A/V e cor. H.264/AAC 1080p/4K e CPU/NVENC só recebem aceite com evidência correspondente. Cache de prévia não substitui prova de Smart Rendering. Hardware não disponível permanece limitado, sem aprovação inventada.

**Critérios principais:** F05.01, F05.02, F05.03, F05.04, F05.05, F05.06, F06.01, F06.02, F06.03, F06.04, F06.05, F07.01, F07.02, F07.03, F07.04, F13.01, F13.02, F13.03, F13.04, F13.05, F13.06, P69, P218, P231, P233, P238, P239, P240, P241, P242, P357, P358, P361, P365, P366, P367, P368, P369, P370.

### L6 — Áudio, legendas e multicâmera

**Trabalho:** Fechar mixagem/buses/medidores, legendas queimadas/sidecar/nenhuma, texto manual, importação/exportação de formatos e multicam com áudio mestre. Preparar gravação e ajuste de sincronismo; separar recuperação sintética de captura/latência reais.

**Condição de saída:** Arquivo curto confirma áudio, tempos e legendas; corte multicam salva/reabre/exporta mantendo offsets. Microfone, monitoramento e latência física exigem aceite humano posterior. Não gravar nem reproduzir áudio automaticamente.

**Critérios principais:** F08.01, F08.02, F08.03, F08.04, F09.01, F09.02, F09.03, F09.04, F10.01, F10.02, F10.03, P200, P201, P202.

### L7 — IA, busca e voz restantes

**Trabalho:** Preservar correções semânticas entregues. Conferir modo Sem IA, capacidades reais, propostas obsoletas, cancelamento e publicação de jobs; miniaturas da busca; falantes/sons; recuperação de motores de voz e publicação atômica. Provedores generativos opcionais só são anunciados conforme capacidade comprovada.

**Condição de saída:** Casos dirigidos demonstram fallback, contexto atual, ausência de publicação parcial e recuperação de erro. Qualidade de paráfrases/voz fica delimitada ao material avaliado. Corpus de 40 textos, séries repetidas e audição cega permanecem requisitos históricos não executados nesta rota mínima; não iniciar automaticamente nem declarar satisfeitos por amostra curta. Para fechamento contratual total, obter evidência suficiente ou decisão humana explícita sobre ajuste desses critérios.

**Critérios principais:** F11.01, F11.02, F11.03, F11.04, F11.05, F11.06, F12.03, P113, P127, P129, P130, P396, V02.04, V04.05, V04.06, V06.01, V06.03, V06.04, V08.03.

### L8 — Instalação, atualização e pacote final

**Trabalho:** Fechar instalador/reparo reiniciável, dependências e modelos, staging/hashes/licenças, interrupção de download e rollback, caminhos com acentos/espaços e perfil limpo. Preservar projetos, perfis, preferências e EXE anterior. Consolidar fontes/configurações em revisão Git identificável.

**Condição de saída:** Pacote funciona sem depender da .venv de desenvolvimento; instalação/reparo/rollback preservam dados. Se a distribuição continuar limitada a este computador, isso deve ser declarado e os critérios de instalação em outra máquina permanecem abertos até decisão explícita. Congelar candidata, conferir bundle e executar uma jornada essencial curta; não regenerar sem mudança real.

**Critérios principais:** F15.03, F15.04, F15.05, V07.01, V07.02, V07.04.

### L9 — Aceite e encerramento

**Trabalho:** Preparar roteiro curto para o usuário: abrir projeto, editar e ouvir, salvar/reabrir, exportar, avaliar vozes escolhidas; microfone/dispositivos/monitor/DPI somente quando autorizados. Registrar o que foi aprovado e eventuais falhas concretas.

**Condição de saída:** Entrega técnica e aceite humano são estados distintos. Todos os critérios ativos têm prova correspondente ou mudança de escopo aprovada explicitamente. Nenhum bug conhecido de perda de dados, crash principal ou exportação incorreta permanece. Documentar limites, versão, backup e recuperação; critérios adiados permanecem fora da versão, sem serem marcados como implementados.

**Critérios principais:** V03.05, V06.02, V06.07, V07.05, V08.05.

## Método de execução por item

1. Conferir Git e baseline; localizar módulos, dependências e prova existente. Não tratar WIP do usuário como material descartável.
2. Registrar lacuna concreta e critério de aceite antes de alterar código. Se só faltar prova, não reimplementar.
3. Implementar uma unidade funcional; compilar e rodar apenas o teste que demonstra a correção e os caminhos diretamente afetados. Para QML/slots, incluir a checagem correspondente.
4. Exercitar o comportamento final em ambiente privado/offscreen; examinar logs/exceções e usar FFprobe quando gerar vídeo. Teste interrompido permanece incompleto.
5. Atualizar a lista pelo gerador com evidência e alcance reais; manter resultado negativo. Não inventar aprovação física/auditiva.
6. Reunir subitens coerentes em uma candidata. Empacotar nos marcos funcionais L1/L2/L3 e na entrega integrada final, conforme mudanças de produção; não a cada edição. Repetir pacote só quando houver novos bytes a entregar.
7. Instalar apenas bytes conferidos, com backup, confirmação de hash e uma verificação curta do caminho alterado. Registrar revisão Git e recibo da release.

## Política de verificação e limites

- Sem suíte integral, afetados amplos, stress, reconversões ou corpus extenso automáticos. Provas válidas dos mesmos bytes são reaproveitadas.
- Sem acesso à tela, microfone ou reprodução automática de áudio. Testes físicos ficam explicitamente separados para o usuário ou para autorização posterior.
- A janela 01:00–05:00 permanece; este pedido de planejamento não cria automação nem amplia agenda. Uma futura ordem explícita de execução manual vale no alcance autorizado.
- Uma implementação por vez no working tree; sem grandes refatorações laterais.
- Critérios extensos incompatíveis com a política mínima não são silenciosamente dispensados ou aprovados. Registrar evidência histórica reaproveitável ou pendência; ajuste contratual só por decisão humana.
- Critérios V09.01/V09.02 seguem adiados. Não incluí-los automaticamente na fila desta versão.
- Não há data de conclusão confiável antes de L0 identificar quanto é código ausente versus prova ausente. Ao fechar L0, estimar esforço por lote; revisar a estimativa somente por fatos novos.

## Controle para evitar trabalho interminável

Cada item terá: ID do contrato, defeito/lacuna, módulos, responsável (implementação ou humano), dependência, condição de aceite, evidência, versão/hash e próximo passo. O responsável de execução técnica é o agente; aprovação perceptual/física e decisões de escopo pertencem ao usuário. O mapa JSON atribui todos os IDs a um lote principal; isso evita contagem duplicada e não impede provas compartilhadas.

Interromper ampliação de um item quando seu aceite estiver demonstrado. Novas melhorias sem relação com o contrato vão para backlog separado. Se surgir defeito, corrigir e repetir só o caminho afetado; não reiniciar o plano inteiro.

## Entrega final esperada

EXE identificado por hash, fontes/configurações rastreáveis, backup/rollback, instruções de uso e recuperação, lista reconciliada, recibo de jornada essencial e limites conhecidos. Pode-se entregar tecnicamente com aceite humano pendente, mas a conclusão integral do contrato só pode ser declarada após resolver esses aceites e qualquer divergência de escopo.

**Primeiro trabalho ao iniciar a execução:** L0 direcionado ao trim e às dependências, reaproveitando o inventário existente; em seguida L1. Não passar dias recriando uma auditoria global antes de começar o primeiro recurso.
