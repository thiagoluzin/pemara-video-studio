# Copiloto: interpretação Jev e revisão — 27/09/2026

Prioridade escolhida pelo usuário: tornar a interpretação do copiloto mais confiável.
Orientação: skill TypeSafe/Jev e contrato oficial consultado em 27/09/2026;
referências arquivadas em `artifacts/jev_reliable_20260927/docs/`.

## Alterações

- Respostas Jev precisam conter os quatro julgamentos tipados, opções válidas,
  distribuição completa e probabilidades finitas entre zero e um. Confiança
  ausente ou zero não recebe mais um valor artificial de 85%.
- Falha de rede, resposta inválida ou julgamento incerto aciona regras locais
  e exige revisão. Os julgamentos válidos originais ficam na telemetria.
- Sinais locais de risco e necessidade de transcrição não são rebaixados pelo
  serviço remoto. Jev recebe pedido e resumo de metadados, sem imagem/áudio.
- A consulta de rede ocorre fora do lock do projeto; revisão e cancelamento
  são conferidos ao retornar, antes de continuar a preparação da proposta.
- Ações que exigem clipe são descartadas também quando não informam clipId.
  Propostas filtradas ou truncadas exigem revisão.
- O modo automático conserva o cartão da proposta e apresenta aviso quando
  a revisão é necessária. A aplicação manual explícita continua disponível.
  O modo autônomo interrompe antes da execução e orienta usar o modo assistido.

## Limites

Sem `TYPESAFE_API_KEY` neste ambiente: testes do contrato remoto usam respostas
controladas; não demonstram acurácia do modelo Jev real. Os limiares são política
conservadora do aplicativo, ainda sem calibração empírica para edição de vídeo.
As heurísticas locais continuam aproximadas e podem exigir revisão em excesso.
A revisão protege a aplicação das ações; análise/transcrição pode ocorrer para
preparar a proposta. Esta entrega não conclui o produto inteiro.

## Evidências

Pasta `artifacts/jev_reliable_20260927/`: testes afetados, gate completo, build,
verificação do bundle e validação da candidata. Estado final registrado abaixo
após concluir as verificações.

### Resultado dos testes

- 148 testes afetados iniciais aprovados.
- Suíte completa: 2.184 aprovados, 1 ignorado, zero falhas, 865,5 s.
- A validação nativa encontrou um defeito anterior no histórico: o nome do
  projeto não fazia parte do snapshot. Corrigido em `TaskHistory`, com
  atualização da lista ao aplicar e ao desfazer/refazer.
- Após essa correção final, 389 testes afetados (incluindo timeline, histórico,
  integração e janela QML real) passaram em 89,2 s. O gate completo antecedeu
  essa correção; não foi repetido inteiro. Os módulos afetados foram repetidos.
- O provedor Ollama real (`gemma4-balanced:12b`) produziu uma proposta de
  renomeação em 18,67 s. A API manteve o projeto intacto com `apply=True` e
  `requiresReview=True`.
- Na primeira candidata, o painel no modo automático mostrou a revisão e
  aguardou o botão Aplicar; a alteração só então apareceu no arquivo do projeto.
- Compilação Python e Ruff passaram. Bundle da primeira candidata conferido.
  O executável final recebe também a correção do histórico; validação abaixo.

### Entrega final

Executável principal atualizado em 2026-09-27T19:10:38.4626396-03:00.
SHA-256: `7CDA2FAC797C67F398576A6D42FAFC2FB71EF8F7F460A00409CDBC7D4AD4429A`. Backup: `artifacts/jev_reliable_20260927/PemaraVideoStudio.anterior.exe`.

Na candidata final, o modelo local real gerou a proposta em 11,56 s.
O modo automático preservou o nome e exibiu revisão; aplicação manual gravou
Nova Cena Revisada na revisão 4, Ctrl+Z restaurou Cena de Teste na revisão 5,
e Refazer restaurou Nova Cena Revisada na revisão 6. A lista exibiu o nome
correto nas três etapas. Logs sem ERROR, Traceback ou ReferenceError.
Bundle final e manifesto de 143 fontes conferidos. Janela de QA fechada.

Pendente: calibrar Jev com serviço real e corpus representativo quando houver
chave configurada. A interface ainda pode compactar o histórico do chat quando
o painel é baixo; melhorar a apresentação detalhada das ações em lote é uma
frente posterior. Nenhum projeto ou vídeo do usuário foi alterado neste lote.

### Atualização — chave configurada e Jev real validado

Após a entrega, o usuário forneceu a chave pela área de transferência.
Configurada na variável TYPESAFE_API_KEY do usuário Windows, sem gravá-la
no repositório nem exibi-la nos logs. Novos processos do editor devem herdar
o ambiente atualizado; processos já abertos precisam ser reabertos.

Três chamadas reais ao serviço retornaram HTTP 200 (293–484 ms): renomeação
seguiu a rota direta; exclusão e pedido vago exigiram revisão. O contrato
real foi aceito pelo validador. Evidência sem credencial em
`artifacts/jev_reliable_20260927/live-jev.json`. Isso supera a limitação de
conectividade/autenticação indicada acima; três exemplos não constituem
calibração abrangente ou medida de acurácia. Nenhuma edição foi executada.


### Correção de escopo solicitada pelo usuário

O usuário esclareceu que a chave era destinada ao uso da skill Jev pelo agente
para validar o editor, não à configuração do aplicativo. A variável
TYPESAFE_API_KEY criada no ambiente do usuário Windows foi removida, assim como
a variável do processo usado na operação. Não foi gravada credencial no código
ou nos relatórios. A configuração anterior descrita acima foi desfeita.
Uso futuro da credencial deve ficar restrito à validação do agente, sem
persistência no editor ou no ambiente global do usuário.
