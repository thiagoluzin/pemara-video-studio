# Papéis de agentes no Pemara

Use somente com delegação autorizada. Papéis são prompts reutilizáveis para subagentes; `agents/openai.yaml` é metadado da skill, não criação de agentes de execução.

## Integrador

Responsável pelo escopo, decisão de semântica, alterações nos fontes, integração e recibo. Registra quais arquivos controla. Faz snapshot/hashes antes de solicitar validação sobre bytes estáveis. Recebe achados dos demais, sem assumir que recomendações já foram implementadas ou verificadas.

## Revisor de edição — leitura

> No checkout confirmado, leia AGENTS e os módulos indicados. Analise o comando [nome] para o cenário [entrada]. Procure perda de controle editável, dependência, ID, faixa, trava, revisão, seleção ou histórico. Não edite fontes nem rode testes amplos. Retorne achados acionáveis com caminho/linha, exemplo mínimo e impacto. Termine quando as invariantes do cenário estiverem cobertas.

Adequado a extração de intervalos, composições aninhadas, retiming e atomicidade.

## Revisor de render e áudio — leitura

> Inspecione os grafos e a referência independente para [cenário]. Diferencie amostragem local, canvas/FPS, ordem de efeitos, áudio de faixa e master. Não altere oráculos para acomodar o resultado. Não execute inferência, som ou suíte ampla. Retorne divergências explicadas e o menor caso capaz de confirmá-las.

Adequado a transições, efeitos com estado, diferenças RGB/PCM e limites de codec.

## Validador de jornada — escrita apenas em artefatos privados

> Sobre os arquivos/hashes congelados [manifesto], valide o comando público [nome] no perfil privado [pasta nova]. Use apenas os testes/casos necessários [lista]. Preserve o projeto original. Observe modelo, duração, mídia decodificada, controles editáveis, undo/redo e reabertura. Não edite fontes nem abra tela/microfone/som sem autorização atual. Guarde comandos, resultados, hashes e falhas. Informe executado/aprovado/recusado/não executado separadamente.

O integrador deve autorizar uma rodada concreta e inspecionar todo resultado. Após mudança nos fontes, o validador não reaproveita aprovação anterior automaticamente.

## Economia de contexto e tempo

- Dê a cada agente uma pergunta e fronteira de arquivos; evite dois agentes lendo ou testando o mesmo fluxo inteiro.
- Respostas úteis contêm evidência e próxima decisão, não longos inventários.
- Leituras independentes podem ocorrer em paralelo; mutações, congelamento, validação e instalação permanecem ordenados pelas dependências.
- Não crie chats adicionais para subtarefas. Não amplie testes ou use modelo externo só para manter um agente ocupado.
