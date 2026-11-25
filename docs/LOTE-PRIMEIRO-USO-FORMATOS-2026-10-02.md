# Primeiro uso e formatos — homologação nativa, 02/10/2026

Dois critérios de F01 foram exercitados no EXE candidato real, sem alterar fontes: iniciar em perfil vazio, escolher Sem IA e criar projeto sem conta/modelo/chave; criar horizontal 16:9, vertical 9:16 e proporção personalizada, definir resolução/FPS e reabrir com os mesmos valores.

Candidata: `dist_release_candidate_20261002_project_repair_v2/PemaraVideoStudio.exe`, SHA256 `368727989e68a59aa1b765c57dc003dad787c19a8ee952ad2d87bc071facdffd`. Bundle anteriormente conferido: 140 módulos Python, 35 QML e entrada iguais aos 381 fontes congelados. O lançamento usa o EXE empacotado e PATH sem `.venv`/runtime de desenvolvimento, com FFmpeg disponível em `bin`; não simula máquina sem dependências. EXE principal preservado.

Perfil próprio `artifacts/composicao_herdada_20261001/first_use_formats_native_profile`, inicialmente sem config, sessão ou projetos. O assistente apareceu; Sem IA e Salvar e começar abriram o editor manual. Não foi necessário escolher servidor, modelo, conta ou chave. Configuração persistiu `initialized=true` e `ai.mode=none`; nenhum valor de credencial foi impresso, copiado ou inserido.

Projetos criados pelos controles reais:

| Nome | Formato | Resolução | FPS |
|---|---|---|---|
| Horizontal | 16:9 | 1920×1080 | 30 |
| Vertical | 9:16 | 1080×1920 | 25 |
| Personalizado | 4:3 livre | 1000×750 | 29,97 |

Após fechar e reiniciar o EXE, o painel de recentes mostrou os três. Horizontal foi aberto pelo botão do painel; Vertical e Personalizado pelo seletor. Nome e valores da barra de estado corresponderam aos projetos salvos. Os três `project.json` mantiveram exatamente os hashes anteriores ao reinício. A timeline arredonda o FPS no resumo visual; o FPS fracionário correto permanece na barra de estado e no arquivo do projeto.

Duas saídas normais com código zero: primeira sessão 344,6 s, reabertura 95,1 s. Sessão limpa, nenhum processo da candidata restante, logs sem WARNING/ERROR/CRITICAL/Traceback/TypeError/QML. Treze capturas e respectivos estados foram guardados. [Relatório nativo](reports/PRIMEIRO-USO-FORMATOS-NATIVO-2026-10-02.json).

Essa homologação fecha somente os dois critérios descritos de F01, nesta revisão da candidata. Não comprova duplicação/exclusão, migração, ausência de FFmpeg/FFprobe, exportação desses três formatos, todos os layouts/escalas ou todas as capacidades do modo Sem IA. Os demais critérios de F01, F11/F15 amplos e o editor completo continuam abertos. A integral de recuperação V2 posteriormente passou (2.690 aprovados/um ignorado); a proteção do histórico normal foi integrada depois, em dois arquivos, com 213 afetados aprovados. Essa integral pertence à revisão anterior ao delta. Não houve promoção de executável.
