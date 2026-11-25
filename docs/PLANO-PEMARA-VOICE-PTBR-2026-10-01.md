# PEMARA Voice — criação e implantação local em PT-BR

Data: 1 de outubro de 2026. Hardware principal: RTX 5060 Ti de 16 GB; RTX 5090 como máquina secundária. Este documento distingue decisões de projeto, relatos externos e recursos efetivamente entregues.

## 1. Produto e regras fixas

Criar uma experiência local de clonagem e produção de voz comparável aos recursos de voz do ElevenLabs, integrada ao Pemara Video Studio. O produto final deve permitir cadastrar perfis de diferentes pessoas a partir de gravações de referência, escolher uma voz, gerar narração por texto e substituir a fala de vídeos mantendo interpretação e ambiente. O usuário recebe uma operação simples, sem ter de testar modelos ou ajustar parâmetros de inferência.

Esclarecimento do usuário em 09/10/2026: “A clonagem de voz não é pra ser uma voz minha, é pra ser a clonagem de qualquer pessoa”. O recurso não depende de uma gravação pessoal do usuário. Cadastro e seleção devem atender múltiplos perfis; preservar a confirmação de autorização já existente no projeto. Ensaios podem usar referências PT-BR licenciadas para esse uso.

**Somente português brasileiro.** Português de Portugal e outras variantes estão excluídos dos modelos selecionados, referências, menus, corpus de aprovação e saídas aceitas. Um identificador interno genérico `pt` não comprova PT-BR: os pesos, a referência e o resultado precisam ser brasileiros. Um fallback com pronúncia não brasileira reprova o trecho.

Qualidade igual ou superior ao ElevenLabs é objetivo de comparação, ainda não resultado comprovado. As etapas neurais só recebem o estado “pronto” após inferência real, escuta comparativa e teste de integração. Música, efeitos sonoros e agentes conversacionais não fazem parte do primeiro lançamento.

## 2. O que o editor já oferece

| Área | Evidência no código | Reaproveitamento |
|---|---|---|
| Perfis | `backend/editor_core/voice.py`: cadastro, consentimento, normalização, hash e armazenamento | Banco de vozes; evoluir seleção da referência |
| TTS | `VoiceCreate`, `start_voice`, `_voice_worker` | Contratos, jobs, cancelamento e pós-processamento |
| Provedores | `backend/voice_providers.py` | Separação entre contrato e motor; configurações atuais são específicas de ElevenLabs/Chatterbox |
| Mídia | `AssetsMixin`, `audio_analysis`, `process_audio` | Importação, metadados, variantes e análises determinísticas |
| Timeline | `TimelineController`, comandos e histórico | Inserção pelo caminho existente, undo/redo e revisões |
| Render | `render.py`, `render_graph.py`, streams de áudio | Mixagem e exportação; validar A/V e trilhas |
| Desktop | PySide6/QML, controllers e polling | Aba Voz, progresso, escuta e biblioteca |

Nesta instalação, o worker `backend/editor_core/chatterbox_cli.py` referenciado pelo TTS não existe; o ambiente principal não contém Torch ou Chatterbox. A documentação antiga registra outro ambiente e um teste na RTX 5090. Esses registros não validam o sistema atual.

Há muitas alterações existentes no working tree. Fazer mudanças incrementais e preservar todo esse trabalho. Usar ambiente neural isolado; evitar misturar Transformers/Torch com as dependências do editor.

## 3. Aproveitamento do OmniVoice BRPT enviado pelo usuário

O [checkpoint `edwixx/omnivoice-brpt-v15`](https://huggingface.co/edwixx/omnivoice-brpt-v15) é o **primeiro candidato de TTS a avaliar**, por já ser um ajuste brasileiro do OmniVoice. A página o classifica como experimental e publica WER 0,0400 e CER 0,0379 em 20 prompts. São resultados do autor em uma amostra pequena: medem inteligibilidade por ASR, não equivalência ao ElevenLabs, sotaque regional ou identidade vocal.

O arquivo `model.safetensors` contém os pesos; `config.json` descreve a arquitetura; `tokenizer.json` codifica texto. A [árvore publicada](https://huggingface.co/edwixx/omnivoice-brpt-v15/tree/main) também contém `tokenizer_config.json` e `chat_template.jinja`: conservar os auxiliares de inferência do snapshot completo. Reaproveitar os arquivos da mesma versão, se já disponíveis localmente. Não misturar tokenizer/config de outra versão com os pesos. Registrar revisão do repositório, hashes SHA-256, licença declarada e versão do runtime em um manifesto. O tamanho em disco, cerca de 2,45 GB, não é a memória total de inferência.

**Esses três arquivos não constituem o runtime completo.** O [carregador oficial](https://github.com/k2-fsa/OmniVoice/blob/main/omnivoice/models/omnivoice.py) também carrega um tokenizer/codec de áudio: usa `audio_tokenizer` local ou resolve `eustlb/higgs-audio-v2-tokenizer`. O tokenizer de texto é carregado por `AutoTokenizer`. O preflight deve inventariar os arquivos auxiliares e o codec necessários à versão escolhida. Transcrição automática também introduz dependência de ASR; preferir nossa transcrição local explícita da referência para evitar carregar outro modelo inesperadamente.

O model card usa `pt` e a instrução `portuguese accent` porque essa combinação aparece no treinamento do ajuste. Não interpretar essa instrução como autorização para usar português europeu. Comparar o ajuste com e sem a instrução e com referências brasileiras; fixar a combinação que passar na avaliação PT-BR.

Fonte do runtime: [OmniVoice oficial](https://github.com/k2-fsa/OmniVoice). A [documentação de referência](https://github.com/k2-fsa/OmniVoice#voice-cloning) recomenda amostras de 3–10 segundos e alerta para transferência de sotaque entre idiomas. O cadastro atual normaliza até 30 segundos: evoluir para conservar o áudio original e escolher trechos curtos e limpos internamente, em vez de cortar indiscriminadamente os primeiros segundos.

## 4. Por que o sotaque muda

1. **Pesos e dados de treinamento:** o checkpoint aprende pronúncia, ritmo e distribuição de sotaques. Um pacote multilíngue com `pt` pode misturar variantes.
2. **Referência:** idioma, região, qualidade da gravação, maneira de falar e transcrição condicionam a voz. Timbre parecido não implica sotaque correto.
3. **Condicionamento do motor:** força da referência, instruções, duração e amostragem alteram a competição entre a referência e os padrões aprendidos.
4. **Texto:** pontuação, nomes, siglas, números e normalização podem gerar pronúncia estranha mesmo com voz correta.
5. **Pós-processamento:** velocidade e pitch podem deformar a voz, mas não resolvem a base linguística de um modelo inadequado.

Portanto, escolher pesos BRPT e uma referência brasileira vem antes de calibrar parâmetros. Sotaque brasileiro e identidade da pessoa serão avaliados separadamente.

## 5. Pesquisa na comunidade e consequências de engenharia

As observações abaixo são relatos dos próprios usuários em issues/discussões. São evidências para criar testes, não garantias de que todas as versões atuais tenham o mesmo defeito.

| Fonte | Observação | Decisão para o PEMARA |
|---|---|---|
| [Chatterbox #281](https://github.com/resemble-ai/chatterbox/issues/281), setembro/2025 | Usuários relatam sotaque europeu e dificuldades com nasalização, mesmo com referência brasileira | Reprovar esses resultados; incluir “coração”, “milhões”, “visualizações” e “amanhã” no corpus |
| [Chatterbox #368](https://github.com/resemble-ai/chatterbox/issues/368), novembro/2025 | Relato de degradação entre chamadas e erros de acentuação | Repetir gerações no mesmo processo; testar reinício e estabilidade de versão |
| [OmniVoice #199](https://github.com/k2-fsa/OmniVoice/issues/199), junho/2026 | Relato de crescimento de VRAM na 5060 Ti de 16 GB, em ambiente Docker/nightly | Medir a versão fixada no Windows; supervisionar memória, reiniciar worker e retomar sem perder trechos |
| [OmniVoice #253](https://github.com/k2-fsa/OmniVoice/issues/253), agosto/2026 | Partes do texto podem ser omitidas | ASR sobre a saída, alinhamento e verificação de cobertura |
| [OmniVoice #256](https://github.com/k2-fsa/OmniVoice/issues/256), agosto/2026 | Relato de clique/pico no início do áudio | Verificar transientes de borda antes de concatenar e tratar apenas quando necessário |
| [OmniVoice #268](https://github.com/k2-fsa/OmniVoice/issues/268), setembro/2026 | Pedido de maior precisão de dialeto e expressão | Não presumir que semelhança de timbre mede sotaque ou atuação |
| [OmniVoice #21](https://github.com/k2-fsa/OmniVoice/issues/21), abril/2026, fechado | Geração poderia recitar texto da referência | Manter texto de referência e texto solicitado distintos e testar vazamento entre eles |
| [F5-TTS discussão #774](https://github.com/SWivid/F5-TTS/discussions/774), fevereiro/2025 | Usuário de ajuste PT-BR relata timbre clonado com conteúdo ininteligível; discussão de uso da CLI | Validar configuração, vocabulário e alinhamento; nunca avaliar apenas timbre |
| [Comparação independente no Reddit](https://www.reddit.com/r/tts/comments/1t7oths/i_ran_omnivoice_and_qwen3tts_through_the_same/) | Experimento em inglês com OmniVoice/Qwen/Chatterbox, mesma GPU e referência | Aproveitar o desenho pareado; não extrapolar suas notas para PT-BR |
| [Discussão recente no LocalLLaMA](https://www.reddit.com/r/LocalLLaMA/comments/1wceiz6/what_tts_models_do_you_recommend_as_today/) | Opiniões sobre identidade, sotaques, velocidade e emoção variam | Usar apenas como hipótese; benchmark brasileiro decide a seleção |

Não usar posts promocionais de aplicativos como benchmark. Manter os exemplos que falharem no corpus de regressão. A pesquisa consultou também código oficial, model cards, dependências, instalação e candidatos de conversão/separação.

## 6. Seleção de motores

| Candidato | Papel | Decisão inicial |
|---|---|---|
| OmniVoice BRPT v1.5 | TTS com voz de referência brasileira | Primeiro benchmark; prioridade de implementação após preflight |
| [Chatterbox PT-BR](https://huggingface.co/ResembleAI/Chatterbox-Multilingual-pt-br) | Segundo candidato de TTS | Usar somente pacote brasileiro; comparar sem alternar voz silenciosamente |
| [F5-TTS PT-BR](https://github.com/Cataldir/f5-tts-pt-br) | Pesquisa adicional | Esse projeto ainda deixa benchmarks como metas sem resultados e declara pesos CC-BY-NC-4.0; não promovê-lo como contingência pronta |
| [Qwen3-TTS](https://github.com/QwenLM/Qwen3-TTS) | Candidato adicional | A documentação lista português; isso não garante PT-BR. Só entra com validação brasileira |
| [Seed-VC](https://github.com/Plachtaa/seed-vc) | Conversão fala → fala | Candidato para preservar atuação; repositório arquivado, exige versão fixada e manutenção própria |
| [Fish Audio S2](https://github.com/fishaudio/fish-speech/blob/main/docs/en/install.md) | Comparação futura na 5090 | Documentação recomenda 24 GB e Linux/WSL; fora do padrão de 16 GB |
| SAPI Windows, cultura `pt-BR` | Narração simples já disponível | Opção explicitamente separada da clonagem |

Os [pesos/código do Fish](https://github.com/fishaudio/fish-speech/blob/main/docs/pt/index.md) usam licença de pesquisa específica; não tratá-los como substituição permissiva automática. O [Chatterbox oficial](https://github.com/resemble-ai/chatterbox) oferece um pacote brasileiro, mas aprovação depende de resultados locais. Um segundo motor aumenta manutenção, armazenamento e variabilidade: ativá-lo como contingência somente depois de demonstrar benefício medido.

## 7. Arquitetura prevista

```text
Aba Voz (QML) → VoiceController → serviço de jobs de voz
                                    ↓
                          supervisor local de GPU
                                    ↓
             worker isolado → adaptador → modelo/cache local
                                    ↓
                       WAV + tempos + proveniência
                                    ↓
                      QA → regeneração limitada
                                    ↓
                  biblioteca → comandos da timeline → export
```

Criar uma camada local de provedores com capacidades explícitas: TTS, conversão de fala, referência, controle de duração, idioma, necessidade de VRAM e cancelamento. Evitar reaproveitar nomes de parâmetros do ElevenLabs como se tivessem o mesmo significado em todos os motores.

Cada resultado terá: engine/revisão, hashes de referência/texto/modelo, locale, seed quando suportada, parâmetros internos, duração, QA e tentativas. Nenhuma chave cloud é necessária. A orientação TypeSafe é aplicada à decomposição de julgamentos; o requisito local mantém a inferência de voz e o QA sem serviço externo.

Inicialmente usar processo isolado por trabalho ou lote pequeno, encerrável pelo cancelamento. Só manter worker aquecido quando estabilidade, consumo e ganho de latência forem comprovados. Encerrar o processo é recuperação confiável de memória; `empty_cache()` sozinho não comprova liberação de tensores vivos.

## 8. Fluxos do produto final

### Cadastro de perfis de voz

Selecionar áudio/vídeo brasileiro → confirmar autorização e PT-BR → analisar qualidade → escolher referências representativas → transcrever localmente → guardar perfil reutilizável. Conservar referência normalizada e origem privada; não retreinar todo o modelo por padrão. Clonagem por referência e fine-tuning personalizado são processos diferentes.

Testar voz normal, emotiva e baixa intensidade sem misturar falantes. Rejeitar silêncio, música dominante, clipping e várias pessoas. Não remover respiração e características vocais agressivamente. O perfil poderá guardar referências internas diferentes para contextos expressivos, sem exigir que o usuário escolha parâmetros.

### Narração por texto

Selecionar o perfil da pessoa cadastrada → escrever/importar texto → gerar prévia → gerar completo → conferir automaticamente → ouvir → inserir na timeline ou exportar WAV. Processar por frases, preservar contexto útil e normalizar números, datas, moeda e siglas em PT-BR. Dicionário de pronúncia para nomes do projeto, com comportamento específico do motor validado.

### Voz do perfil escolhido no vídeo

Selecionar vídeo → identificar faixa e falante → separar fala do ambiente quando necessário → converter a fala por trechos → recompor com música/efeitos → validar sincronização → criar variante → disponibilizar MP4 e/ou clipe no projeto. Preservar original e edições; mudanças de fonte entram como comandos reversíveis.

TTS refeito a partir de transcrição não garante preservação da atuação original. Para esse recurso, avaliar conversão direta de voz. Separadores musicais como [Demucs](https://github.com/adefossez/demucs) são candidatos, não garantia de fala limpa em cinema; testar diálogos com trilha, reverb, sobreposição e efeitos. Não publicar uma separação ruim como pronta.

### Edição e regeneração

Mostrar trechos e seu estado. Regenerar apenas o trecho solicitado ou reprovado, conservar tomadas aprovadas, refazer junções e tempo do segmento. Dublagem com mais de um falante exige identificação e escolha explícita de qual pessoa converter. Não trocar automaticamente todas as vozes por uma única pessoa.

## 9. Perfil de execução da placa de 16 GB

- Começar com batch 1 e FP16/BF16 apenas quando o runtime escolhido suportar a combinação.
- Fazer teste CUDA real na Blackwell: nome da GPU e `is_available()` não comprovam execução dos kernels.
- Usar ASR/medidas auxiliares em CPU quando apropriado; gerar voz e separar fontes sequencialmente.
- Consultar VRAM livre e estimar por duração/tokens, mantendo margem para desktop/preview. O limite antigo de 8 GB livres é provisório, não uma medida deste modelo.
- Não descarregar o Ollama, interromper trabalhos ou mexer em outro aplicativo silenciosamente. Coordenar reservas e informar espera quando outro motor ocupar a GPU.
- Determinar tamanho de trecho por benchmark; reduzir lote/trecho em OOM e reiniciar worker com retomada.
- Não impor quantização no primeiro teste de qualidade. Comparar antes de otimizar.
- Fixar versões de Python, Torch/CUDA, runtime, codec e modelo. Não instalar dependências neurais na `.venv` principal.

## 10. QA e critérios de aprovação

| Dimensão | Verificação | Critério de promoção |
|---|---|---|
| Arquivo | FFprobe, canais, sample rate, duração e decodificação | Arquivo íntegro e legível; sem saída vazia |
| Texto | ASR + alinhamento + normalização PT-BR | Sem palavras críticas omitidas/trocadas; investigar divergências de ASR |
| Identidade | Embeddings de falante + comparação auditiva | Limiares calibrados com as pessoas do corpus autorizado; nunca universalizar uma nota de cosine |
| Sotaque | Corpus fonético/regional e escuta pareada | Português brasileiro preservado; sotaque de Portugal reprova |
| Expressão | Ritmo, pausas, contorno de pitch/energia e escuta | Preservação perceptível de intenção; variação natural |
| Artefatos | Clipping, silêncio anormal, transientes, repetição | Sem estalos, texto da referência ou looping perceptível |
| A/V | Tempos por segmento e duração final | Sem drift acumulado; meta inicial de erro de fronteira ≤1 frame, sujeita a validação perceptiva |
| Memória | Série repetida e recuperação | Sem crescimento persistente/OOM não tratado; retorno de VRAM após encerramento |

Não afirmar que ASR valida sotaque, que similaridade de falante valida interpretação, ou que uma única métrica substitui escuta. O sistema deve automatizar defeitos mensuráveis e registrar limites de confiança. A calibração inicial fica com a engenharia, sem transformar o usuário em operador de laboratório.

Política inicial de regeneração: até duas novas tentativas além da original, registrando motivo. Reprocessar referência ou trocar para outro motor **já aprovado para PT-BR** quando isso beneficiar a falha. Ao esgotar tentativas, marcar “precisa regenerar” com motivo. Evitar loops sem fim ou entregar um trecho reprovado como pronto.

## 11. Corpus comparativo

Montar pelo menos 60 frases PT-BR distribuídas entre nasalização/acentos, nomes, moeda, datas, siglas, fala coloquial, narrativa, emoção e frases longas. Incluir textos inéditos em relação às referências. Gerar três tomadas por condição, com a mesma referência e texto, registrando seeds quando disponíveis.

Separar avaliações de timbre, sotaque, naturalidade e expressão. Fazer comparação pareada e cega com os motores candidatos e, se houver exemplos existentes autorizados, com ElevenLabs. A comparação inicial local não exige contratar serviço ou enviar referências à nuvem.

Adicionar vídeos curtos e longos com fala limpa, música, ruído, reverb, múltiplos falantes e pausas. Medir tempo de carga, RTF de geração, pico de VRAM, RAM, erros e tempo total incluindo QA. Não extrapolar benchmarks em H100 ou inglês para esta placa e idioma.

## 12. Fases de criação e implantação

| Fase | Entrega concreta | Gate antes de avançar |
|---|---|---|
| 0 — Base e interface | Aba Voz real; perfis PT-BR; narração SAPI brasileira; biblioteca e histórico | QML carregado, slots corretos, importação, WAV e undo/redo |
| 1 — Inventário e preflight | Manifesto dos arquivos já baixados, runtime separado, codec, teste CUDA e diagnóstico | Snapshot íntegro, dependências fixadas e funcionamento offline após preparação |
| 2 — OmniVoice BRPT real | Adaptador TTS, referência/transcrição local, primeira tomada e cache de perfil | WAV real com voz alvo, PT-BR, consumo/tempo medidos e nenhuma omissão crítica |
| 3 — Benchmark e seleção | Corpus pareado; comparar OmniVoice BRPT com Chatterbox brasileiro | Motor principal escolhido por dados; contingência só se trouxer ganho |
| 4 — Produção TTS | Trechos, QA, retomada, regeneração, dicionário e fila | Narração longa consistente, cancelamento limpo, sem vazamento de VRAM |
| 5 — Conversão no vídeo | Separação, conversão fala→fala, atuação e reconstrução | Ambiente preservado, comparação de voz e sincronização aprovadas |
| 6 — Integração final | Seleção de trecho/falante, variantes, histórico, preview e MP4 | Sem regressão em split/trim/ripple/delete/undo/redo/preview/áudio/export |
| 7 — Implantação | Empacotamento do editor, instalador neural separado, migração e rollback | Teste em instalação limpa na 5060 Ti; FFprobe do MP4 e logs sem exceções |
| 8 — Segundo PC | Mesmo manifesto na 5090 e perfil de desempenho independente | Mesmo perfil vocal e corpus; mudar desempenho sem mudar timbre/sotaque |

Estimativas de prazo serão definidas após a fase 2 medir instalação, runtime e qualidade. O gate pode exigir mudança de candidato; não declarar calendário de produção antes dessa evidência.

## 13. Implantação, atualização e recuperação

1. Resolver um diretório de engines/modelos fora do EXE e do Git, com inventário de disco antes de baixar.
2. Reaproveitar snapshot existente por hash; baixar só componentes ausentes. Preparação pode usar internet; geração precisa funcionar offline.
3. Criar ambiente neural separado com lock de dependências e smoke CUDA/codec/TTS. Empacotar QML/controller no EXE sem incorporar gigabytes de modelos ao executável.
4. Gravar configuração do runtime e manifesto; disponibilidade só aparece após preflight completo. Atualizações ficam em diretório versionado, mantendo versão anterior recuperável.
5. Migrar perfis existentes sem apagar referências; exigir confirmação de idioma quando ausente. A nova aba não oferece perfis sem PT-BR confirmado.
6. Persistir checkpoints por trecho e aplicar assets completos atomicamente. Reabrir editor deve retomar ou informar interrupção, nunca inventar sucesso.
7. Logs técnicos incluem versão, duração, memória e códigos de erro; proteger áudio/texto privados e não registrar credenciais.
8. Rodar testes afetados, incluindo lentos pertinentes; suíte completa no gate de lote. Executar UI real e exportar amostra final, validando com FFprobe.

## 14. Estado de entrega deste lote

A fase 0 adiciona a aba **Voz** na área Ferramentas, com cadastro de referência brasileira, listagem de perfis com locale confirmado, seleção exclusiva de vozes SAPI cuja cultura é `pt-BR`, geração na biblioteca, progresso/cancelamento, escuta e inserção pelo histórico existente da timeline. Trabalho de cadastro e preparação roda fora da thread da UI. Resultado de um projeto não aparece como resultado do projeto aberto depois.

O motor OmniVoice e a conversão de vídeos ainda pertencem às fases seguintes; a interface informa que a clonagem está em implantação. Nenhum pacote multilíngue genérico é anunciado como clone brasileiro pronto. A validação, o executável de prévia, as capturas e as falhas do gate geral estão no [relatório deste lote](VALIDACAO-PEMARA-VOICE-2026-10-01.md).

## 15. Fontes adicionais e manutenção da pesquisa

- [OmniVoice: dependências e entrypoints](https://github.com/k2-fsa/OmniVoice/blob/main/pyproject.toml)
- [OmniVoice: parâmetros e segmentação](https://github.com/k2-fsa/OmniVoice/blob/main/docs/generation-parameters.md)
- [OmniVoice: projetos da comunidade](https://github.com/k2-fsa/OmniVoice/blob/main/docs/community-projects.md)
- [F5-TTS: projeto oficial e ajustes por idioma](https://github.com/SWivid/F5-TTS)
- [Seed-VC: modelos, CLI e conversão](https://github.com/Plachtaa/seed-vc)

Rever issues, revisões e licenças antes de fixar cada runtime. Preservar o manifesto usado na aprovação: uma versão nova não substitui automaticamente o motor validado.
