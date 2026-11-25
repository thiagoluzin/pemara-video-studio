---
name: pemara-editor-delivery
description: Implementar, revisar e entregar mudanças no Pemara Video Studio com preservação de edição, imagem, áudio e histórico. Use em tarefas deste editor; não se aplica a editores genéricos ou a conversões avulsas de mídia.
---

# Trabalhar no Pemara Video Studio

## Encontrar o estado real

O checkout deste computador costuma estar em `D:\Pemara_editor`. A pasta `D:\Perfil_PEMARA\Documents\ChatGPT\Pemara_editor` pode conter apenas um Git vazio. Confirme a raiz, os arquivos e o `git status` antes de operar; prefira o checkout correto existente.

Em outro computador, o caminho acima é histórico: comece por `COMECE_AQUI_OUTRO_PC.md` e `TRANSFERENCIA_2026-11-12/CONTINUIDADE_IA.md`, confira o manifesto e restaure o perfil/recursos externos antes de interpretar faltas de ambiente como bugs do editor.

Leia o `AGENTS.md` vigente e os documentos/checkpoints que seu início indicar. A fonte do contrato é `docs/CONCLUSAO-CONSOLIDADA-2026-10-20.md` e seu JSON em `docs/reports/`, embora a data no nome possa ser antiga. Compare fontes atuais, manifesto da última release e SHA do EXE: não derive o WIP de contagens ou prosa antiga. Um pedido humano atual para retomar revoga a pausa anterior dentro do escopo autorizado.

Não sobrescreva trabalho anterior para simplificar uma mudança. Preserve projetos, configurações, runtimes, mídias, negativos e backups. Ao retomar uma experiência privada, verifique se sua semântica ainda atende o produto antes de ligar sua rota pública.

## Dividir o trabalho sem criar conflito

Se a delegação estiver autorizada, use os papéis de [agentes](references/agent-roles.md) para perguntas independentes. Mantenha um único integrador editando os fontes no checkout compartilhado; revisores operam em leitura. Testes que geram arquivos devem usar pastas privadas e exclusivas. Edições paralelas exigem checkout/worktree separado ou propriedade explícita de arquivos sem sobreposição, conforme as instruções atuais do projeto.

Envie aos agentes uma pergunta concreta, arquivos de entrada e uma condição de término. Evite repetir o inventário inteiro ou pedir múltiplas suítes iguais. O integrador reúne os achados, resolve a mudança e congela os bytes antes da validação final.

## Preservar a semântica do editor

O desktop passa de `app/main.py` a `desktop/window.py`, controllers e QML. O núcleo é `backend/editor_suite.py` mais `backend/editor_core/`; renderização e mixagem passam por `render.py`, `render_graph.py` e `group_composition.py`. Histórico compartilhado vive também em `copilot/task_groups.py`. Encontre a rota real do comando antes de alterar apenas seu helper.

Em edição temporal, distinga régua ROOT, tempo de Programa e tempo local da fonte. Inspecione travas ancestrais, pares A/V, Sync Lock, seleção, revisão, curvas, dependências, IDs e efeitos de faixa/master. Uma captura que conserva pixels mas esconde controles editáveis não encerra o requisito. Evite assar mídia ou neutralizar controles para mascarar uma diferença.

Valide os participantes antes de publicar: operação recusada não pode deixar projeto ou histórico parcialmente modificado. A edição aceita deve conservar o escopo de seleção e uma unidade de undo/redo compatível com o gesto. Ao criar fontes independentes, prove também edição de cada fonte, retorno à raiz e reabertura.

## Validar somente o que a mudança exige

Releia a rota de testes vigente. O projeto possui autorização histórica para testes mínimos e restrições de tela, microfone, som, corpus e stress; não transforme essas restrições em novas proibições universais, nem presuma que um pedido de código as revogou. As instruções atuais do usuário prevalecem. Ensaios locais existentes podem exigir `PVS_ENSAIO=1` e uma pasta nova por rodada.

Para cortes/transições, compare saída decodificada contra uma referência independente da implementação: duração/quadros, RGB e PCM, antes/depois e undo/redo, com parâmetros explícitos. Distinga a preservação do conteúdo do trecho da aplicação correta dos controles globais após a edição; um oráculo não deve exigir restaurar estado DSP global removido se essa não for a semântica pedida. Preserve tolerâncias justificadas e os casos negativos. Verifique FFprobe/decode no arquivo final quando pertinente.

Inclua a rota pública e QML offscreen quando a mudança afetar comandos da interface. Sintaxe, compilação ou helper privado aprovado não provam o editor. Reutilize evidência apenas dos mesmos bytes e escopo; após falha concreta, repita o caminho necessário. Não repita integrais ou inferência neural por rotina.

## Entregar uma candidata rastreável

Para empacotar, leia `tools/empacotar_release.py`: congelamento de fontes, build, igualdade do bundle, jornada essencial do próprio EXE e instalação com backup/rollback têm recibos próprios. Não use automaticamente `BUILD_RAIZ.bat`, pois versões existentes podem encerrar instâncias e apagar o EXE antes do build. Preserve processos humanos e confira o comportamento do fluxo escolhido.

Atualize checkpoint e contrato apenas com provas reais, arquivos/hashes atuais, limites e negativos preservados. Separe claramente código integrado, pacote instalado, protótipo privado e homologação humana. Não promova F04.06 ou o editor inteiro por um subconjunto aprovado.

## IA

Respeite a orientação global TypeSafe em trabalho pertinente de interpretação semântica. Ela não solicita integração automática, substituição de provedor ou chamada à API. Mantenha cálculos temporais, travas, execução e confirmações operacionais em código determinístico; leia a documentação atual da skill TypeSafe antes de qualquer integração autorizada. Nunca exponha credenciais.
