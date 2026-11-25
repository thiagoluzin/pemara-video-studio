# Mapeamento do Pemara Video Studio — 02/11/2026

Atualização posterior ao levantamento: [entrega de cortes em sobreposições/transições](ENTREGA-CORTES-SOBREPOSICOES-2026-11-02.md). O texto abaixo preserva o diagnóstico das05:35; o estado posterior está no recibo da entrega e na lista consolidada.

Retrato de leitura às 05:35, horário de São Paulo. Objetivo: orientar o fechamento do editor com o escopo contratado preservado. Este documento não substitui a lista consolidada nem promove critérios por inspeção de código.

## Situação geral

O editor possui implementação extensa e uma entrega operacional rastreável. O trabalho restante mistura integração ainda incompleta, recursos que precisam de reconciliação de evidências e aceites físicos/auditivos. Não há base para declarar o produto completo nem estimar prazo apenas pela contagem de critérios.

| Estado registrado | Quantidade |
| --- | ---: |
| Entregue tecnicamente | 114 |
| Entregue parcial | 30 |
| Pendente | 17 |
| Homologação humana pendente | 2 |
| Evidência histórica | 1 |
| Adiado | 2 |
| Total | 166 |

Os 72 critérios de fluxo têm 51 entregues, 15 parciais, cinco pendentes e um aguardando homologação humana. Os demais critérios incluem IDs originais e voz, com sobreposição de assuntos: não representam 166 funcionalidades independentes de igual esforço. Os 114/166 correspondem a cerca de 69% das linhas do contrato, não a 69% do trabalho ou do prazo.

Fonte vigente: [conclusão consolidada](CONCLUSAO-CONSOLIDADA-2026-10-20.md), apesar da data antiga no nome. Seu JSON aponta para a entrega de 02/11. Todos os caminhos de evidência declarados nas 166 linhas foram encontrados; isso verifica existência, não qualidade ou aprovação de cada prova.

## Localização e versões

- Pasta vinculada a este chat: `D:\Perfil_PEMARA\Documents\ChatGPT\Pemara_editor`. Está sem fontes, com Git sem commits e sem remoto.
- Repositório efetivo: `D:\Pemara_editor`, branch `master`, último commit `76ecde6` de busca semântica. Nenhum remoto Git configurado foi encontrado nesse repositório.
- Executável da raiz: 207.947.915 bytes; SHA-256 `d460094688f1996f556fd472515ea290b61530c746f99907b5df7e07bc6056f1`. Confere com a entrega de miniaturas de 02/11.
- Distribuição: `entrega/PemaraVideoStudio-2026-11-02-miniaturas-busca`.
- Manifesto da entrega: 734 arquivos de fontes. Os sete recibos de evidência direta da entrega existem e seus hashes conferem.
- Git antes deste relatório: 151 arquivos rastreados modificados e 456 entradas não rastreadas. Entradas não rastreadas podem ser diretórios inteiros; o número não mede arquivos nem defeitos.

Há muito trabalho recente fora do último commit. Isso exige uma consolidação revisada do versionamento antes do fechamento; não apagar ou adicionar indiscriminadamente dados, runtimes, artefatos ou alterações de outras frentes.

### Diferença real entre fontes e executável

A comparação com o manifesto instalado encontrou seis arquivos alterados:

1. `backend/editor_core/group_composition.py`
2. `backend/editor_core/preview_cache.py`
3. `backend/editor_core/render.py`
4. `backend/editor_core/render_graph.py`
5. `backend/editor_core/sequences.py`
6. `desktop/controllers/preview_controller.py`

E dois módulos novos no conjunto de pastas de fontes do manifesto:

- `backend/editor_core/program_source_scope.py`
- `backend/editor_core/program_splice.py`

Nenhum arquivo do manifesto estava ausente. A sintaxe Python desses oito arquivos foi analisada com AST sem erros; não se trata de teste funcional.

O checkpoint de desenvolvimento das 05:20 ainda descreve apenas `sequences.py` e `program_source_scope.py`. Portanto, já está atrasado em relação aos fontes observados. Existe também `product-policy-r1.xml`, às 05:24, com três casos aprovados. O ensaio usa construção privada do protótipo e o renderer de produto modificado: é avanço sobre os adapters anteriores, sem comprovar o comando público, sua interface, histórico completo ou pacote. Não transferir essa prova aos fontes atuais sem conferir seus hashes.

## Arquitetura e caminhos principais

```text
ABRIR_PEMARA.bat / PemaraVideoStudio.exe
  app/main.py -> desktop/window.py
    desktop/qml/Main.qml e painéis
      desktop/controllers/*
        app/bootstrap.py -> backend/ai_bridge.py (PemaraEditorSuite)
          backend/editor_suite.py (EditorSuite + mixins editor_core)
            projetos / sequências / timeline / mídia / jobs
            grafos de vídeo e áudio -> FFmpeg / FFprobe
            ASR / busca / voz -> workers e runtimes opcionais
```

O desktop chama o núcleo no processo. FastAPI em `backend/server.py` permanece uma rota opcional/legada; não é requisito para abrir a interface nativa.

| Camada | Responsabilidade e arquivos relevantes |
| --- | --- |
| Entrada e ciclo de vida | `app/main.py`, `app/bootstrap.py`, `app/paths.py`; inicialização, diagnóstico, caminhos e shutdown |
| Interface | `desktop/window.py`, `desktop/qml/`, `desktop/controllers/`; QML, foco, comandos, jobs e ligação com o núcleo |
| Projetos e persistência | `storage.py`, `project_recovery.py`, `sequences.py`; JSON, revisão, recuperação e sequências |
| Edição e tempo | `timeline.py`, `trim_ops.py`, `root_clock.py`, `temporal_map.py`, `composition_*.py`, `video_sampling.py`; régua ROOT, fonte local, retiming e identidades |
| Histórico e copiloto | `copilot/task_groups.py`, `backend/ai_bridge.py`, `backend/assistant_transport.py`, `assistant_edits.py`; planos, contexto, publicação e undo/redo |
| Prévia e reprodução | `preview_controller.py`, `player_controller.py`, `preview_cache.py`, `engines/player/`; Qt Multimedia, transporte e ponte mpv disponível |
| Render e exportação | `render.py`, `render_graph.py`, `group_composition.py`, `smart_export.py`, `encoder_probe.py`; composição real, mix, encoder e publicação |
| Legendas e texto | `captions.py`, `sequence_transcript.py`, `transcript_edit.py`, `transcript_ranges.py`; Whisper local e tempos de arquivo/Programa |
| Busca de conteúdo | `content_index.py`, `content_index_worker.py`, `content_search_controller.py`, `content_thumbnail_controller.py`; índice, consultas e miniaturas |
| Voz | `voice.py`, `voice_conversion.py`, `voice_cpu.py`, `conversion_cpu.py`, `voice_workers/`; síntese, conversão, dispositivos e proveniência |
| Entrega | `tools/empacotar_release.py`, `packaging/pvs_raiz.spec`, instaladores PowerShell; congelamento, bundle, jornada, backup e instalação |
| Estado do usuário | `dados/`; projetos, preferências e runtimes. `artifacts/` preserva provas, negativos e backups |

Dependências: Python, PySide6/Qt, FFmpeg/FFprobe; FastAPI/Pydantic no núcleo e API opcional; faster-whisper para ASR. Os requisitos desktop ficam separados em `packaging/requirements-desktop.txt`. Runtimes de voz e provedores de IA possuem configurações próprias. A simples presença de arquivos não comprova disponibilidade do dispositivo.

## O que já possui entrega técnica registrada

- Criação, abertura, recuperação e gerenciamento de projetos; diagnóstico e modo Sem IA.
- Biblioteca, metadados, religação, proxies, waveforms e miniaturas.
- Monitor Fonte, transporte, seleção/grupos, cortes vinculados A/V, trim e histórico.
- Muitas operações em composições aninhadas, com preservação de curvas, amostragem, mix e undo/redo nos casos documentados.
- Efeitos de vídeo/áudio, keyframes, máscaras, cor SDR e tratamento explícito de parte do material HDR.
- Mixagem técnica, medidores, transições, multicam e gravação de cortes multicam.
- Transcrição do Programa, revisão de palavras, legendas, edição por texto em intervalos admitidos e fluxo vertical.
- Busca semântica local e miniaturas no instante do resultado; não equivale a qualidade global medida.
- Síntese e conversão de voz CPU com provas reais pontuais; qualidade e identidade gerais continuam abertas.
- Exportação CPU, validação de mídia e entrega com backup/rollback nos escopos documentados.

Estas afirmações descrevem entregas registradas e código localizado. Não houve nova execução funcional neste mapeamento.

## Bloqueios e ordem recomendada para concluir

### 1. Fechar a edição temporal integrada — prioridade técnica principal

Critério F04.06. O problema aberto envolve cortes/extrações durante sobreposições e transições, sequências aninhadas, curvas, áudio automatizado, FPS e mapas temporais. A rota pública de sobreposição continua recusada; o achatamento mapped permanece bloqueado. São limitações explícitas, não prova de conclusão.

O WIP avança no recorte do Programa em duas fontes independentes. As provas privadas antigas atingiram RGB/PCM exatos em três casos; os três casos posteriores de política no renderer também passaram no XML retido. Ainda é necessário concluir/revisar:

- Contexto de canvas/FPS/saída herdado e preservação de pixels, mix e efeitos com estado.
- Captura completa de dependências, IDs, suportes, metadados, marcadores e região.
- Travas, revisão e uma operação atômica com histórico compartilhado.
- Abrir cada Fonte, editar os fragmentos independentemente, voltar à ROOT e reabrir o projeto.
- Ligar o comando público apenas com comparação de imagem/PCM, undo/redo e jornada QML apropriados ao caminho alterado.

Antes de continuar esse WIP, atualizar seu checkpoint para os arquivos e hashes efetivamente presentes. Não recomeçar do protótipo antigo nem empacotar como pronto apenas pelos três testes.

### 2. Reconciliar os comandos e a interface anunciada

F14.01/F14.03/F14.04 e P410. Inventariar ações do catálogo, menus, paleta, atalhos e menus de contexto. Cada ação precisa executar o mesmo caminho e explicar indisponibilidade; foco, conflitos e mensagens devem ser consistentes.

Há implementação concreta em `command_controller.py`, `CommandMenu.qml` e `Main.qml`. O estado pendente do contrato não significa ausência integral. Primeiro fazer a reconciliação por ação, corrigir falhas encontradas e promover somente com evidência específica.

### 3. Finalizar a saída de vídeo e o layout

F05.06, P367/P371/P372/P373, F14.02/F14.05, P405/P407. Existem `program_output_controller.py`, `ProgramOutput.qml` e testes de fanout/recuperação; fullscreen/clean feed já estão ligados em `Main.qml`.

Faltam fechar critérios de frames realmente apresentados/perdidos, foco/Escape, seleção e desconexão de tela, áudio sem duplicação e persistência de geometria/DPI. Separar o que pode ser demonstrado offscreen do aceite em monitor físico. Não apresentar essa área como recurso inteiramente por fazer.

### 4. Resolver pendências reais de hardware e aceites humanos

F02.01: seletor e drop nativos. F08.01: escuta da mixagem. F08.02–F08.04/P200–P202: entrada real, latência e troca de dispositivo. V03.05/V06.02/V06.07/V07.05/V08.05: qualidade, perfis e sincronização de voz.

As restrições registradas impedem tratar QA offscreen/PCM sintético como teste de microfone, tela ou audição. Esses critérios exigem sessões específicas quando o usuário autorizar o recurso necessário; não são resolvidos com mais testes unitários.

CUDA/voz e NVENC: a documentação atual registra indisponibilidade no runtime observado, enquanto CPU tem provas. Não assumir a GPU pela descrição histórica de hardware, nem instalar driver/modelo por inferência. F13.03 e V02.03 requerem evidência própria no ambiente disponível.

### 5. Fechar qualidade, falhas e limites ainda sem prova

Busca/diarização/eventos: F12.03/P113/P127/P129. Movimento: F06.05/P239. Cor: F07.02. Voz: V02.04/V04.05/V04.06/V06.01/V06.03/V06.04/V08.03. Instalação: F15.03/F15.04/V07.01. Seek e comparação externa: F05.01/F13.06.

Algumas dessas lacunas são qualidade/corpus, falhas operacionais e desempenho, não uma implementação ausente. A rota vigente suspende suítes amplas, corpus e stress: manter essas pendências explícitas e não ampliar ensaios neste mapeamento. Não é possível encerrar o contrato inteiro enquanto requisitos preservados continuarem sem aceite.

P396 continua pendente para geração/extensão opcional de mídia. Não habilitar capacidades só porque existe um adaptador. V09.01/V09.02 estão adiados e devem conservar esse estado até mudança explícita de escopo.

### 6. Consolidar uma candidata final e seu estado de entrega

Consolidar alterações de código/documentação no Git com revisão, preservando WIP, dados e evidências. A CI atual instala requisitos base/dev, mas não os requisitos desktop; o conjunto rápido já contém módulos Qt. O lint da CI também cobre menos pastas que o aplicativo. É uma lacuna de configuração observada, sem execução da CI nesta auditoria.

O `BUILD_RAIZ.bat` ainda encerra instâncias do aplicativo e remove o EXE antes de compilar; suas instruções de instalação também remetem ao fluxo antigo de requisitos. Para a candidata final, usar a ferramenta de release com congelamento, fases, backup e verificação já existente, após revisar os pré-requisitos. Não executei build nem interrompi processos.

Fechamento por lote: corrigir uma falha concreta, validar o caminho mínimo, preservar negativos, congelar fontes, conferir bundle, executar jornada essencial própria e instalar com rollback. Reutilizar apenas provas válidas dos mesmos bytes. Atualizar a matriz com evidências e lacunas reais, sem fabricar um estado de editor completo.

## Diagnóstico de exportação que não deve virar retrabalho

O relato de exportação intermitente não prova deadlock. Um ensaio instrumentado concluiu em 37,49 s, com 37,39 s de CPU e avanço de quadros; os arquivos coincidiram com a referência. A causa do ensaio original permanece sem confirmação. Não mudar threads, filas ou timeouts indiscriminadamente. Fonte: [diagnóstico limitado](DIAGNOSTICO-EXPORT-INTERMITENTE-2026-11-02.md).

## IA e orientação TypeSafe

A busca e o copiloto já têm provedores/execução locais e validação determinística. `backend/jev.py` declara triagem local por regras; o nome não comprova uma integração com a API TypeSafe. A documentação oficial foi consultada pelo índice atual. Mantém-se a separação entre julgamento semântico e execução determinística, conforme a orientação global. Não foi lida credencial nem feita chamada autenticada, e uma integração nova não é pré-requisito inferido para finalizar o editor.

Referência externa consultada: https://docs.typesafe.ai/llms.txt.

## Evidência e limites deste mapeamento

Inspeção de estrutura, instruções, entradas, módulos, CI, instaladores, matriz e recibos; hash do executável, confronto dos 734 itens do manifesto, existência das evidências da matriz, hashes de sete recibos diretos e análise de sintaxe dos oito arquivos WIP observados.

Nenhum teste funcional novo, build, inferência, tela, microfone ou áudio foi executado. As provas funcionais citadas são retidas. Não houve alteração no produto, runtime, configuração ou projeto do usuário. O retrato pode envelhecer se outra frente continuar editando esse repositório.

Inventário verificável, com os 52 critérios que não estão em estado entregue, incluindo históricos e adiados: [JSON deste mapeamento](reports/MAPEAMENTO-SISTEMA-2026-11-02.json).
