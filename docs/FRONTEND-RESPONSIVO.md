# Pemara Video Studio — revisão do frontend

O editor usa toda a largura disponível, com biblioteca à esquerda, prévia ao centro, ferramentas à direita e timeline abaixo. A grade acompanha a resolução CSS, incluindo zoom e escala do sistema; não depende das polegadas do monitor.

- Controles principais com altura mínima de 44 px, fontes legíveis, foco visível e contraste reforçado.
- Painéis e formulários com fundo, bordas, espaçamento e agrupamento consistentes.
- Desktop amplo: altura distribuída entre área de trabalho e timeline; rolagem restrita ao conteúdo dos painéis.
- Notebook/tablet: ferramentas passam para uma linha própria quando necessário.
- Celular: painéis em uma coluna e navegação fixa para prévia, mídias, edição e timeline.
- Prévia vazia sem players sobrepostos; alternar repetidamente entre arquivo e timeline preserva a mídia selecionada.
- Timeline ocupa a largura disponível e recalcula sua geometria ao redimensionar.
- Tela cheia, menu de recursos, contagem atualizada de clipes e avisos visíveis nas ferramentas de mídia.

## Organização

`frontend/assets/editor-layout.css` é a camada de apresentação exclusiva do editor, carregada após os estilos existentes. `editor-layout.js` gerencia tela cheia. Os IDs de integração dos controles existentes foram preservados. O layout da página de configuração da IA não foi alterado.

## Verificação

Com o servidor local em execução, Playwright disponível para o Node e FFmpeg no PATH:

```powershell
node tests/frontend-layout.cjs
$env:EDITOR_BROWSER = 'msedge'
node tests/frontend-layout.cjs
```

O teste usa um contexto de navegador isolado, cria um projeto temporário, importa uma imagem gerada localmente, adiciona clipe e texto, renderiza a prévia e remove somente o projeto que criou. Verifica também diálogos, teclado, abas, navegação móvel e tela cheia.

Resoluções: 2560×1440, 1920×1080, 1366×768, 1024×768, 768×1024, 390×844 e 360×800. São cinco abas por resolução, com verificações de transbordamento horizontal, sobreposição de painéis, contenção dos controles da prévia e tamanho de botões. Capturas e resultados ficam em `docs/frontend-review/<navegador>/`.

Resultado atualizado após a refatoração do backend: Chromium e Microsoft Edge passaram nos 35 cenários cada, executados sequencialmente em servidor de teste isolado, incluindo a geração real da prévia. `node tests/assistant-workflow.cjs` inicia esse servidor e executa o fluxo da IA e os dois navegadores.

A suíte Python completa passou com 189 testes e cinco subtestes. Os testes de frontend não exercitam geração de voz em nuvem nem todas as combinações de codecs de exportação. O fluxo de IA usa respostas e transcrição sintéticas para validar as operações sem depender dos modelos do usuário.
