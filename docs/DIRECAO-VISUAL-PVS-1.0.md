# Pemara Video Studio — direção visual e interação

Data: 23/09/2026. Estado: proposta para implementação QML. Relacionado a [PLANO-CONCLUSAO-PVS-1.0.md](PLANO-CONCLUSAO-PVS-1.0.md).

## Intenção

Um editor em que o vídeo e a timeline dominam a tela. A biblioteca fica à esquerda; o monitor, ao centro; o inspetor contextual, à direita. As áreas de trabalho mudam a distribuição dos painéis, preservando projeto, playhead e seleção. IA aparece quando o usuário a escolhe e pode permanecer desativada.

A proposta navegável mostra estados ilustrativos de Projetos, Edição, Cor, Áudio, Legendas, Copiloto e Exportação. É uma especificação visual; seleção, ajustes e navegação simulados não importam mídia nem executam render, captura ou IA.

## 1. Identidade e componentes

Preservar Segoe UI, superfícies escuras azuladas, laranja para a ação principal e as cores semânticas das trilhas. Consolidar os valores em Theme.qml ao implementar. A proposta permite explorar densidade confortável/compacta e cor do acento, sem alterar configurações do editor.

| Elemento | Proposta | Regra |
|---|---|---|
| Fundo | Base #0c1017, painéis #151b25, superfície elevada #1e2836 | Monitor da imagem usa fundo neutro escuro; nenhuma borda decorativa sobre o vídeo |
| Ação principal | Laranja #ff9850, texto escuro #151007 | Exportar no shell; ação principal local só quando necessária |
| Texto | Principal #f1f5fb, secundário #b2bdce | 13 px base, 12 px auxiliar, 11 px mínimo somente para metadados densos |
| Tipografia | Segoe UI, regular e semibold conforme suporte do componente | Números de timecode alinhados; sem títulos grandes dentro do editor |
| Espaçamento | Grade de 4 px; 8/12/16 px entre grupos | Controles 32–36 px no desktop; área clicável adequada à escala Windows |
| Cantos | 6–8 px nos controles; 4 px nos clipes | Divisores discretos; mais área útil para edição |
| Vídeo / áudio / legenda | Azul / verde / violeta | Rótulo de tipo e nome sempre presentes; seleção com contorno e foco |
| Ícones | Um único conjunto coerente | Tooltip com nome/atalho; ações críticas também têm rótulo |

A visualização acompanha aparência clara/escura do ambiente com equivalentes de contraste. No aplicativo, o tema escuro existente continua a base desta proposta; um tema claro completo exige homologação própria.

## 2. Shell e organização

Barra superior: marca, nome do projeto, estado de salvamento, área de trabalho e Exportar. Menu de projeto contém abrir, salvar como, duplicar e empacotar; exclusão fica fora do trajeto principal. A paleta de comandos é acessível pelo atalho e pelo menu.

Áreas de trabalho: Edição, Cor, Áudio e Legendas. O Copiloto abre painel contextual e não substitui a timeline. Projetos e Configurações ficam na navegação global. Histórico, trabalhos em andamento e diagnósticos são painéis auxiliares.

O editor inicia com biblioteca de aproximadamente 22%, monitor de 50% e inspetor de 28% da largura útil em telas amplas; a timeline recebe cerca de 35% da altura. São proporções iniciais, ajustáveis por divisores. Não codificar tamanhos fixos que comprimam o monitor em janelas pequenas.

## 3. Telas e estados

### V01 — Projetos

Mostrar Novo projeto, Abrir projeto e recentes com nome, miniatura, proporção e última abertura. Criar projeto permite nome/local e formato inicial; configurações detalhadas podem ser ajustadas depois. Sem IA é um caminho direto. Estado vazio ensina a iniciar com uma única ação. Se um recente não existir, oferecer localizar/remover da lista sem excluir arquivos.

### V02 — Edição

Biblioteca com busca, importação, bins e filtro por tipo. Tiles/lista mostram mídia real e estado de proxy. Seleção no bin abre o Fonte; inserir ou arrastar coloca mídia na timeline. Selecionar clipe na timeline destaca bordas e carrega suas propriedades no inspetor.

Programa mostra imagem, timecode por frame, qualidade efetiva, margens e transporte. Fonte e Programa têm estados de reprodução distintos, com foco claro. Sobreposições da interface não entram na exportação.

Inspetor contextual: Vídeo, Áudio e Animação. Grupos de transformação, composição e efeitos recolhíveis. Controles numéricos aceitam digitação e reset por propriedade. Sem seleção: mensagem curta com ação útil. Seleção múltipla: mostrar valores mistos e editar somente propriedades compatíveis.

Timeline: ferramentas com nome/atalho, régua, In/Out, playhead, nomes de trilha, lock/mute/solo, clipes com thumbs/waveforms e vínculos A/V. A interação distingue mover clipe, aparar borda, selecionar região e rolar viewport. Gesto cancelado não cria undo.

### V03 — Cor

Manter monitor e timeline. Lado direito reúne correção básica, curvas e LUT; painel auxiliar exibe scopes reais. Comparação antes/depois usa estados de imagem diferentes e alinhados no tempo. Seleção troca a correção do clipe correto; layer de ajuste é identificado. Expor entrada/trabalho/saída de cor em grupo avançado.

### V04 — Áudio

Trocar biblioteca por roteamento/entradas e ampliar mesa de mixagem. Mostrar Dialogue, Music, Effects e Master quando presentes no projeto. Medidores mostram sinal medido; valor numérico acompanha fader. Gravação de voz tem dispositivo, monitoramento, pré/pós-rolagem e botão gravar com estado inequívoco. Falta de dispositivo não impede tocar a timeline.

### V05 — Legendas

Lista de frases com In/Out e texto editável, sincronizada ao playhead. Selecionar frase destaca o trecho no monitor e na timeline. Corrigir texto manualmente é independente do provedor de transcrição. Estilo, margem segura, posição, export sidecar e burn-in têm controles próprios. Ação de transcrever mostra idioma/provedor antes de iniciar e permanece cancelável.

### V06 — Copiloto

Modo Sem IA / Local / Online explícito. Mostrar provedor/modelo ativo e capacidades. Usuário descreve a edição; proposta lista operações e trechos afetados, permite revisar e aplicar. Aplicação atualiza histórico e seleção. Erros de rede, modelo ausente e revisão desatualizada aparecem junto à tarefa; o resto do editor continua funcional.

Na proposta navegável, pedidos e operações são exemplos previamente definidos. A implementação precisará consultar o provedor e o estado real do projeto.

### V07 — Exportação

Janela focada com nome/destino, intervalo (sequência/In-Out/seleção), formato, resolução, FPS, qualidade, áudio e legendas. Resumo final mostra duração e configurações efetivas. Estimativa de tamanho deve ser identificada como estimativa. Escolha de hardware só aparece quando há suporte.

Ao iniciar, criar job real e permitir seguir editando conforme a política de snapshot da sequência. Progresso mostra etapa, tempo decorrido e cancelamento. Conclusão só aparece após validar a saída; ações Abrir arquivo e Abrir pasta usam o resultado do job.

## 4. Estados transversais obrigatórios

| Situação | Resposta da interface |
|---|---|
| Nenhum projeto | Tela inicial com criar/abrir e recentes |
| Projeto sem mídia | Importar e área de drop; timeline vazia sem falsa duração |
| Nenhum clipe selecionado | Inspetor orienta a selecionar; controles de edição indisponíveis |
| Mídia offline | Identificação por asset e ação Religar; cortes e efeitos preservados |
| Operação lenta | Progresso real, cancelamento e edição liberada quando segura |
| Capacidade indisponível | Explicar dependência/alternativa; não exibir sucesso fictício |
| Falha de salvar/exportar | Mensagem persistente com ação e detalhes acessíveis |
| Projeto recuperado | Explicar origem e horário; permitir comparar/guardar antes de substituir |
| Alteração pela IA | Proposta revisável, alterações localizadas e desfazer acessível |
| Nome de saída existente | Decisão explícita entre substituir, renomear e cancelar |

## 5. Geometria, foco e múltiplos monitores

- Desktop compacto: manter monitor e timeline disponíveis; biblioteca/inspetor podem virar painéis alternáveis.
- Desktop amplo: três colunas e divisores arrastáveis; restaurar layout padrão em uma ação.
- Múltiplos monitores: distinguir painel destacado de saída limpa. Geometria salva usa tela disponível; retirar monitor traz janelas de volta à tela principal.
- Escala Windows: componentes respeitam DPI, texto e hit areas. Não usar proporção de screenshot como substituta da validação em escala real.
- Diálogos: foco inicial útil, Escape/cancelamento consistente e retorno ao controle de origem. Texto e modais suspendem atalhos destrutivos da timeline.
- Teclado: ordem de foco previsível; paleta e menus expõem nomes das ações e combinações efetivas configuradas.

A visualização na conversa adapta-se à largura pequena empilhando painéis. Isso permite examinar a proposta no celular; não define uma versão móvel do aplicativo.

## 6. Plano de integração visual

1. Consolidar tokens e componentes existentes PvsButton/PvsPanel; ligar nomes de ações, tooltips e estados de disponibilidade.
2. Aplicar shell e regiões redimensionáveis no Main.qml com uma ponte de workspace, preservando controllers existentes.
3. Integrar biblioteca, monitor, inspetor e timeline na área Edição; validar uma jornada inteira antes de expandir.
4. Construir disposições de Cor/Áudio/Legendas sobre os mesmos modelos e seleção.
5. Integrar Copiloto e Exportação com jobs reais, revisar estados de erro e recuperação.
6. Homologar mouse, teclado, DPI e múltiplos monitores; registrar imagens da aplicação real e diferenças da proposta.

## 7. Como avaliar a proposta navegável

Trocar a área de trabalho deve mudar o painel apropriado sem perder a sequência. Selecionar um clipe deve atualizar o inspetor. Trocar 16:9/9:16 deve revelar a diferença no monitor. Selecionar frase deve atualizar o texto exibido. Exportação deve apresentar resumo coerente com formato e resolução. O controle de design permite explorar densidade e acento.

Essas interações são apenas demonstração visual. Nesta etapa não há reprodução de vídeo real, gravação, chamada de IA nem geração de arquivo final. A conclusão funcional segue os gates do plano, e não a aparência da proposta.

## 8. Verificação da proposta nesta entrega

Navegação conferida no navegador: Projetos, Edição, Cor, Áudio, Legendas, Copiloto e Exportação. Seleção de clipe atualizou o inspetor; edição de frase atualizou o monitor; mudança para 9:16 atualizou dimensões; exportação 4K vertical com In/Out mostrou 2160×3840 e 15 s. O modo Sem IA desabilitou a proposta de exemplo, e Local a habilitou. Criação demonstrativa abriu a área de edição com o nome e formato informados.

Geometria conferida em larguras úteis de aproximadamente 290, 736 e 1009 px, sem transbordamento horizontal do conteúdo. Foram inspecionados rótulos dos controles, IDs/referências e console sem erros de JavaScript. Essa verificação é da proposta navegável; não substitui homologação do aplicativo Qt.
