# Plano de refatoração — backend e assistente de edição

## Objetivo desta entrega

Concluir a base de confiabilidade e o fluxo de IA identificados na revisão: o editor continua respondendo durante tarefas demoradas; analisar não altera a timeline; propostas são aplicadas à revisão que foi analisada; todos os trabalhos compartilham persistência, progresso e cancelamento. Preservar projetos e operações existentes.

## Ordem de implementação

1. **Serviço de tarefas:** extrair armazenamento e ciclo de vida para um serviço compartilhado pelo núcleo e ferramentas. Persistir trabalhos das ferramentas, recuperar interrupções no reinício e impedir que cancelamentos sejam sobrescritos por resultados tardios.
2. **Execução e render:** retirar operações síncronas demoradas do event loop das rotas; executar pedidos de IA em segundo plano; isolar temporários por job e deduplicar prévias da mesma revisão.
3. **Análise e proposta:** guardar transcrição separadamente, com revisão de origem. O copiloto pode consultar essa análise sem criar legendas. Usar o modelo escolhido de fato; rejeitar propostas antigas e informar limitações de compreensão visual.
4. **Assistente de edição:** reunir edição por pedido, análise, legendas e narração em uma área com instruções claras, atalhos, progresso e cancelamento. Manter configurações avançadas recolhidas. Aplicar alterações somente na etapa explicitamente indicada.
5. **Verificação:** regressões de concorrência, persistência, modelo selecionado, análise sem mutação e revisão de propostas; testes Python e navegador com backend isolado, mídia sintética e provedor de teste. Registrar separadamente qualquer teste com modelo real.

## Critérios de aceite

- Consultar projeto/status enquanto uma solicitação de IA demora continua funcionando.
- Análise/transcrição de consulta não muda clipes, duração ou revisão do projeto.
- O modelo enviado ao provedor corresponde ao solicitado, sem alterar a configuração global.
- Cancelamento não publica proposta nem resultado tardio como sucesso.
- Ferramentas e editor consultam os mesmos jobs; tarefas interrompidas continuam identificáveis após reinício.
- Prévia repetida para uma revisão ativa reutiliza o trabalho; temporários de revisões/jobs diferentes não colidem.
- Aplicação de uma proposta após editar o projeto é recusada, pedindo nova análise.
- Usuário consegue distinguir editar por IA, gerar voz e transcrever/legendar.

## Evolução seguinte do produto

Camadas adicionais de vídeo, composição em tempo real, edição por transcrição, histórico durável de versões e exportação unificada são a próxima etapa de funcionalidades. Exigem evolução do formato de projeto e testes próprios; não são pré-requisitos para corrigir os cinco problemas e entregar o assistente desta refatoração.

## Execução

As cinco etapas desta entrega foram implementadas em 14/09/2026.

- Serviço `JobService` compartilhado, persistência das ferramentas, recuperação de interrupções e proteção contra resultados após cancelamento.
- Rotas síncronas fora do event loop, pedidos de edição por IA como tarefas em segundo plano e até dois processos de mídia simultâneos. Prévias usam temporários exclusivos e reutilizam trabalhos da mesma revisão.
- Transcrição de análise separada da timeline; modelo escolhido encaminhado ao provedor; propostas associadas ao projeto e à revisão, com validação ao aplicar.
- Abas Assistente, Narração e Legendas separadas, exemplos de pedidos, análise explícita e configurações avançadas recolhidas.
- Suíte Python completa: 189 testes e cinco subtestes aprovados. Navegador: 35 cenários de resolução/aba no Chromium e 35 no Edge, além de importação, renderização, análise, proposta, aplicação, revisão desatualizada, cancelamento e legendas.

O teste de navegador usou backend real isolado, FFmpeg real, provedor de IA determinístico e transcrição sintética. Não valida a qualidade de um modelo real, reconhecimento de fala real ou geração de voz. Dois avisos de depreciação de dependências apareceram na suíte Python.

Cancelar uma solicitação de IA descarta a proposta e impede sua publicação, mas uma chamada já enviada ao provedor pode continuar até retornar ou atingir seu timeout. O assistente usa transcrição e metadados; não analisa os quadros do vídeo.

Uso: [Como usar a IA](COMO-USAR-ASSISTENTE.md). Evidências: `docs/assistant-review/report.json` e `docs/frontend-review/`.
