# Como usar a IA no editor

## Editar por pedido: Assistente

1. Importe seus arquivos e adicione os clipes à timeline.
2. Para pedidos que dependem da fala, clique em **Analisar áudio**. A transcrição fica como contexto de consulta e não insere legendas nem altera a montagem.
3. Em **Assistente**, escreva o que deseja e clique em **Gerar proposta de edição**. Os exemplos ajudam a começar. O modelo pode ser escolhido nas configurações avançadas; o provedor precisa estar configurado e disponível.
4. Leia as ações propostas e aplique quando estiverem corretas. Gerar a proposta não modifica a timeline. Se você editar o projeto durante a revisão, gere uma nova proposta antes de aplicar.

O assistente consulta transcrição e informações dos clipes. Ele não assiste aos quadros do vídeo; pedidos sobre objetos, expressões ou composição visual não contam com análise de imagem. Quando necessário, o pedido pode iniciar uma transcrição de consulta automaticamente.

## Colocar texto sincronizado: Legendas

Use **Legendas → Gerar e inserir legendas** para transcrever e inserir clipes de texto na timeline. Essa ação modifica o projeto. Requer o mecanismo de reconhecimento de fala disponível na instalação.

## Criar voz: Narração

Use **Narração** para escrever o texto e escolher o mecanismo e a voz disponíveis. A geração de áudio é independente do modelo usado pelo Assistente. Configurar um modelo de conversa não configura automaticamente voz ou reconhecimento de fala.

## Progresso e cancelamento

Pedidos demorados aparecem como tarefas com progresso. Cancelar um pedido de edição impede que a proposta tardia apareça como resultado válido; o provedor pode continuar processando uma chamada já recebida até ela terminar ou expirar. Tarefas interrompidas pelo fechamento do servidor ficam registradas e devem ser iniciadas novamente.
