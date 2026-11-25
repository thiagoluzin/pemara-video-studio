# Mapa de implantação — clonagem de voz PEMARA Voice

**Estado observado de 10/10, após integração:** V7 está na raiz, com executável conferido, runtime isolado e configuração padrão validada. Dois perfis brasileiros licenciados apareceram no pacote e na instalação; geração neural, ouvir, adicionar/undo/redo e exportação completa de vídeo foram demonstrados na janela Windows. Ensaio instalado de 5.000 caracteres gerou 334,21 segundos de áudio, com decode e liberação de GPU aprovados. [Lote e limites atuais](FINALIZACAO-MANUAL-EDITOR-2026-10-10.md), [aceite instalado](reports/RENDER-TAIL-V7-INSTALLED-ACCEPTANCE-R1-2026-10-10.json), [matriz atual](reports/MATRIZ-ACEITE-PVS-VOICE-2026-10-10.json). Duas referências e métricas de texto não aprovam timbre/naturalidade/sotaque ou conversão do vídeo. Não solicitar gravação pessoal: o usuário quer perfis de diferentes pessoas. As fases descritas abaixo conservam o histórico.

Data: 04/10/2026. Projeto: `D:\Pemara_editor`. Alvo principal: RTX 5060 Ti de 16 GB, Windows. Idioma do recurso: **exclusivamente português brasileiro**.

Este documento registra o diagnóstico do working tree e o trabalho necessário. Não certifica clonagem instalada. Complementa o [plano inicial](PLANO-PEMARA-VOICE-PTBR-2026-10-01.md) e a [validação de 01/10](VALIDACAO-PEMARA-VOICE-2026-10-01.md); os gates daqueles documentos não aprovam as mudanças posteriores do editor.

**Execução unificada:** o [plano mestre PVS + PEMARA Voice](PLANO-EXECUCAO-FINAL-PVS-2026-10-04.md), especialmente a seção 10, governa a ordem, agenda, integração e gates. Este mapa é o anexo técnico da voz, não uma fila independente. V01 acompanha L00; V02–V06 entram depois do áudio base em L05; V08 entra depois dos contratos A/V/seqüências/jobs em L08; V07 fecha distribuição conjunta em L09. A regra de 01:00–05:00 America/Sao_Paulo também vale para instalação, ensaios de GPU e testes da voz.

## 1. Resultado esperado

O usuário abre Ferramentas → Voz, cadastra diferentes perfis a partir de gravações de referência, escolhe a voz, escreve em PT-BR, gera, ouve e adiciona à timeline. A geração acontece localmente. A interface apresenta progresso, cancelamento, erros recuperáveis e resultado; parâmetros técnicos ficam em configurações internas.

Correção de escopo em 09/10/2026: a clonagem atende vozes de diferentes pessoas e não apenas a voz do usuário. Não exigir uma gravação pessoal dele para desenvolver ou validar o recurso; usar referências PT-BR licenciadas nos ensaios. Preservar a confirmação de autorização já existente. O rótulo atual “Cadastrar minha voz” deve ser generalizado na próxima revisão controlada da interface; a candidata temporal congelada permanece intacta durante sua validação.

Uma segunda entrega permitirá selecionar fala de um vídeo e convertê-la para o perfil escolhido, preservando conteúdo, pausas, atuação e sincronização tanto quanto o motor demonstrar nos testes. Ambientes, música e efeitos devem continuar separados da voz convertida. Esse modo possui dependências adicionais; TTS por referência sozinho não comprova conversão de atuação.

O sotaque resulta dos pesos do modelo, da voz de referência, de sua língua/prosódia e da preparação da entrada. A regra `locale=pt-BR` não altera magicamente um modelo genérico. A aprovação requer referência brasileira e audição de resultados brasileiros, além das verificações automáticas.

## 2. Estado observado agora

**Atualização após as mudanças de 05/10:** o [remapeamento conjunto](REMAPEAMENTO-PVS-VOICE-2026-10-05.md) registra avanços privados de histórico/clipboard/Slip/retime e a integral R3 reprovada, inclusive SAPI/jornada. Runtime neural continua ausente na `.venv` e `cloneReady=False` na raiz. A retomada atual é R00/R01 em U01/U02; preservar o mapa técnico abaixo sem tomar a jornada SAPI antiga como aprovação atual nem integrar voz antes dos contratos de áudio.

HEAD consultado: `b1ce6f2`. Há numerosas alterações locais e arquivos novos, inclusive trabalho de A/V, histórico e composição. Esse hash sozinho **não identifica os bytes analisados**. Antes de implementar, congelar manifest dos arquivos relevantes em uma cópia/worktree que preserve as alterações necessárias; não partir cegamente de HEAD nem apagar o working tree.

| Componente | Situação verificada | Falta para clonagem |
| --- | --- | --- |
| Aba dedicada Voz | `desktop/qml/VoicePanel.qml`, conectada em `Main.qml` e `desktop/window.py` | Seleção efetiva de perfil e botão de geração clonada |
| Controller desktop | `desktop/controllers/voice_controller.py`: cadastro, refresh, SAPI, polling, cancelamento | Slots de prévia/final clonada, preparo do perfil e gerenciamento |
| Cadastro local | `VoiceMixin.create_voice_profile`: consentimento, upload limitado, FFprobe, WAV mono 24 kHz, hash e JSON | Selecionar trecho limpo, transcrição exata, qualidade e cache do condicionamento |
| Idioma na aba | Cadastro envia `pt-BR`; lista filtra perfis/vozes brasileiras | Aplicar a regra também no contrato e nas rotas do backend |
| Disponibilidade | `voice_workspace_state()` fixa `cloneReady=False` | Preflight real de runtime/modelo/GPU/perfil e evidência de homologação |
| Solicitação de geração | `VoiceCreate` suporta auto/chatterbox/system/elevenlabs_cloud | Engine `omnivoice_brpt`, locale estrito, capacidades próprias |
| Motor neural legado | `start_voice` exige Chatterbox para perfil; worker aponta para `chatterbox_cli.py` | Esse arquivo não existe no caminho consultado; adaptar o fluxo para OmniVoice |
| Narração atual | Windows SAPI; não usa timbre do perfil | Não considerar essa jornada um teste de clonagem |
| Saída e biblioteca | Worker normaliza WAV 48 kHz estéreo e salva asset com proveniência | Validar áudio neural e registrar modelo/versão/QA/segmentos |
| Timeline | Aba usa `addClipFromAsset("voice", ...)`; controller de comandos já tem histórico | Reutilizar essa ação; ampliar regressões e política de aplicação de jobs |
| ASR | Faster Whisper existente, CPU/int8, arquivos locais e timestamps | Transcrição revisável do trecho de referência e QA do áudio gerado |
| Jobs | Serviço central com estados, subprocessos, cancelamento e interrupção no reinício | IPC/progresso do motor, timeout e publicação atômica do resultado |
| Empacotamento | Spec já contempla VoiceController | Runtime/modelos externos ao EXE, instalador e manifest compatíveis |

### Máquina e ambiente consultados

- GPU: NVIDIA GeForce RTX 5060 Ti, 16.311 MiB totais; 16.050 MiB livres no instante da consulta; driver 610.88. Memória livre muda com outros aplicativos.
- RAM física: aproximadamente 31,6 GiB. Disco D: aproximadamente 87 GiB livres no instante da consulta.
- Python do editor: `.venv`, 3.13.14. `faster_whisper` encontrado; `torch`, `torchaudio`, `transformers`, `omnivoice`, `chatterbox` e `soundfile` não encontrados nesse ambiente.
- `ferramentas/chatterbox/.venv/Scripts/python.exe` ausente; variável `MAESTRO_CHATTERBOX_PYTHON` não retornou caminho; `backend/editor_core/chatterbox_cli.py` ausente.
- Cache Hugging Face padrão consultado: apenas Faster Whisper small foi localizado entre os modelos. Isso não prova ausência dos arquivos do usuário em outro PC/pasta. Localizar os três arquivos existentes e conferir seus hashes antes de baixar novamente.
- Nenhum modelo ou pacote neural foi instalado durante este mapeamento.

## 3. Motor e reutilização dos arquivos

**Candidato principal para o primeiro protótipo real:** `edwixx/omnivoice-brpt-v15`, carregado pelo runtime OmniVoice. A escolha é condicionada à homologação do timbre, sotaque e desempenho neste PC.

Os três arquivos informados pelo usuário são úteis: pesos, tokenizer e configuração. A [árvore do checkpoint](https://huggingface.co/edwixx/omnivoice-brpt-v15/tree/main) também contém `tokenizer_config.json` e `chat_template.jinja`. Preparar um snapshot coerente da mesma revisão, reutilizando arquivos locais somente após correspondência de hash. Relatórios e amostras do autor servem para investigação, não para execução.

O [model card BRPT](https://huggingface.co/edwixx/omnivoice-brpt-v15) declara ajuste experimental brasileiro do OmniVoice e licença Apache-2.0. Os resultados do autor não certificam identidade da voz do usuário, todos os sotaques regionais nem preservação da atuação. Arquivar licenças e metadados do motor, pesos e codec no pacote distribuído.

O [loader oficial](https://github.com/k2-fsa/OmniVoice/blob/main/omnivoice/models/omnivoice.py) carrega um tokenizer de áudio adicional. Sem subdiretório `audio_tokenizer`, resolve `eustlb/higgs-audio-v2-tokenizer`. O pacote offline deve conter esse codec completo, com revisão e hash próprios. Pesos de 2,45 GB não representam o download total nem o consumo de VRAM.

### Runtime separado

Proposta de organização, ainda não criada:

```text
ferramentas/voice/omnivoice/<runtime-version>/
  python/ ou .venv/
  requirements.lock
  runtime-manifest.json
  worker/
<raiz de dados configurada>/voice_models/<model-id>/<revision>/
  model.safetensors
  config.json
  tokenizer.json
  tokenizer_config.json
  chat_template.jinja
  audio_tokenizer/...
  model-manifest.json
<raiz de dados configurada>/voices/<profile-id>/
  profile.json
  reference.wav
  reference.txt
  conditioning/<fingerprint>/...
```

A raiz real de dados deve seguir a resolução existente do editor, ser gravável e não depender de CWD ou da pasta temporária do PyInstaller. Não gravar perfis dentro do EXE.

O [pyproject oficial consultado](https://github.com/k2-fsa/OmniVoice/blob/main/pyproject.toml) registra OmniVoice 0.2.1, Python >=3.10, torch/torchaudio >=2.4 e transformers >=5.3.0, além de accelerate, numpy, soundfile, librosa e outras dependências. A configuração uv fixa torch/torchaudio 2.8.0 e usa o índice CUDA 12.8. **São candidatos de ensaio, não um lock Windows aprovado.**

Preparar Python 3.11 ou 3.12 separado, confirmar wheels Windows e execução CUDA na arquitetura da RTX 5060 Ti, fixar todas as versões transitivas e a revisão do código. Não atualizar o Python/Qt/Faster Whisper do editor para acomodar o motor. Evitar nightly como padrão. Confirmar operações reais na GPU; `cuda.is_available()` sozinho não certifica kernels compatíveis.

Usar subprocesso sem shell, com arquivos JSON UTF-8 por job para entrada/resultado e eventos de progresso legíveis. O editor permanece sem import de torch. O worker recebe caminhos locais validados, executa e termina; isso libera a GPU entre jobs no primeiro desenho. Reuso residente só depois do teste de memória prolongado.

Não instalar Gradio como interface do produto: o pacote oficial pode trazê-lo como dependência, mas a UI continuará QML. Não iniciar servidor remoto nem expor porta de rede para gerar voz. Downloads pertencem à instalação/preparação; síntese homologada deve funcionar com rede indisponível.

### Chamada do adaptador

Contrato conceitual: `prepare_reference`, `synthesize`, `cancel`, `healthcheck`. A chamada atual da API usa `language="pt"`, `ref_audio` + `ref_text` ou `voice_clone_prompt`, e retorna arrays de áudio. O adaptador traduz `locale="pt-BR"` para esse código interno somente com snapshot BRPT aprovado. Não aceitar idioma automático, checkpoint genérico ou referência de variante não brasileira como fallback.

Obter sample rate do motor e normalizar a saída para o formato do editor. Não transpor automaticamente os parâmetros Chatterbox (`cfgWeight`, `exaggeration` etc.) para OmniVoice. Expor somente capacidades demonstradas. Em particular, não anunciar controles de emoção ou sotaque brasileiro baseados apenas em instruções textuais.

## 4. Cadastro reutilizável da voz

O cadastro atual aceita áudio ou vídeo e recorta os primeiros 30 segundos. Isso pode escolher silêncio, música ou vários falantes. A documentação oficial recomenda referência curta de 3–10 segundos, na mesma língua, e permite reutilizar o condicionamento entre sessões ([guia oficial](https://github.com/k2-fsa/OmniVoice#python-api)).

Pipeline proposto:

1. Importar ou gravar uma referência; gravação por microfone é complemento posterior, importação já existe.
2. Identificar o stream de áudio correto, silêncio e trechos falados; oferecer ouvir/selecionar um trecho de uma pessoa, inicialmente entre 3 e 10 segundos.
3. Medir clipping, duração útil, silêncio, nível, ruído e presença de fala. Limites precisam ser calibrados em referências reais; não inventar um detector infalível de qualidade ou sotaque.
4. Preservar um WAV de referência sem processamento destrutivo. Fazer ganho moderado quando necessário e registrar transformação; comparar a normalização atual com a versão sem loudnorm. Evitar remover características do timbre por denoise excessivo.
5. Transcrever localmente com Faster Whisper CPU/int8; mostrar o texto para correção. Fornecer exatamente o que foi dito, sem números/palavras diferentes da gravação.
6. Marcar PT-BR por declaração da referência e revisão auditiva quando houver dúvida. ASR com `language="pt"` não distingue com segurança Brasil de Portugal.
7. Criar/cachear o condicionamento; executar uma frase curta de aprovação; só então marcar perfil pronto para gerar.
8. Permitir renomear, ouvir, substituir referência, refazer preparo e remover perfil. Remover perfil não pode apagar áudios já incorporados aos projetos; esses continuam independentes.

### Schema e migração

Adicionar `schemaVersion`, `locale`, `status`, `referenceText`, `referenceTextVerified`, trecho original escolhido, métricas e avisos, fingerprint de referência, modelo/runtime/codec e revisão do condicionamento. Estados sugeridos: `imported`, `preparing`, `needs_review`, `ready`, `failed`.

O fingerprint deve incluir hash do WAV, texto exato, pré-processamento, pesos, codec e versão do adaptador. Trocar qualquer componente invalida somente o cache derivado. Perfil não equivale a fine-tuning: o MVP usa condicionamento por referência, sem treino de um modelo por pessoa.

Perfis legados sem locale não recebem `pt-BR` automaticamente. Preservar os arquivos, oferecer revisão e migração idempotente com backup. Nunca apagar silenciosamente referências existentes. A rota `POST /voices` atualmente não passa locale; atualizar esse contrato também, pois a regra na UI não cobre chamadas diretas.

A API oficial oferece persistência de prompt em `.pt`; definir formato local controlado e versionado, ou regenerar a partir do WAV/texto. Não aceitar arquivos de condicionamento externos como entrada executável; conferir opções de carregamento restrito da versão fixada. Escrita atômica, validação de caminhos e limites de upload continuam obrigatórios.

## 5. Mapa de arquivos e mudanças

Os nomes novos abaixo são propostas; os existentes foram localizados no editor.

| Arquivo/módulo | Trabalho necessário | Dependência/aceitação |
| --- | --- | --- |
| `backend/editor_core/common.py` / `VoiceCreate` | Engine BRPT, locale estrito, operação e parâmetros suportados; recusar variantes não BR | Contratos de validação e compatibilidade de projetos |
| `backend/editor_core/voice.py` | Trocar o acoplamento obrigatório ao Chatterbox por despacho de adaptador; cadastro/preparo/geração/proveniência | Contrato + runtime + perfis |
| `backend/editor_core/voice_runtime.py` (novo) | Descoberta, preflight, manifest, admissão GPU, invocação/cancelamento/timeout | Medição real no alvo de 16 GB |
| `backend/editor_core/voice_profiles.py` (novo, extração limitada) | Schema/migração/cache e gerenciamento de perfis | Preservação de perfis existentes |
| `backend/editor_core/voice_quality.py` (novo) | QA de áudio e comparação de texto, tentativas limitadas e relatório | Corpus brasileiro + ASR local |
| `ferramentas/voice/.../worker` (novo) | Carregar pesos/codec locais, preparar prompt, sintetizar e emitir eventos JSON | Compatibilidade exata do lock/modelo |
| `backend/editor_suite.py` | Rotas locale/preparo/estado/geração e inicialização do runtime | Mesma política no desktop e API |
| `backend/editor_core/capabilities.py` | Capabilities coerentes com `voice_workspace_state`; motivos de indisponibilidade | Não habilitar só porque pacote foi importado |
| `backend/editor_core/jobs.py`, `job_service.py` | Reutilizar jobs/processos; garantir cancelamento sem publicar resultado | Sem duplicar filas e estados existentes |
| `backend/editor_core/captions.py` | Reusar transcrição local/lock/abort; adapter `pt` interno | Não alterar línguas do recurso geral de legendas |
| `desktop/controllers/voice_controller.py` | Seleção de perfil, prepare/generateClone/preview/final, gerenciamento e estados de UI | @Slot e sinalização Qt corretos |
| `desktop/qml/VoicePanel.qml` | Perfil da pessoa selecionável, referência/transcrição revisável, gerar/ouvir/adicionar e erros | Ações reais; sem botão que simula clonagem |
| `desktop/qml/Main.qml`, `desktop/window.py` | Reusar ligação da aba, projeto e sinais; ampliar somente se necessário | Troca de projeto e fechamento sem callback órfão |
| `desktop/controllers/timeline_controller.py`, `command_controller.py`, `backend/editor_core/edit_commands.py` | Inserção/substituição via comandos existentes, ação atômica e histórico | Nenhuma gravação direta de clipes por um segundo caminho |
| `backend/editor_core/audio_streams.py`, `render.py`, `render_graph.py`, controllers de áudio/preview | Conferir streams, mistura, fonte A/V, cache e exportação | Regressões de áudio reais, especialmente conversão |
| `packaging/pvs_raiz.spec`, `tools/verifica_exe.py` | Incluir adaptadores/controller/QML; localizar runtime externo | Pacote iniciado fora da pasta de desenvolvimento |
| `tools/instalar_voice_ptbr.ps1`, `tools/validar_voice_ptbr.py` (novos) | Instalação verificável/reiniciável, hashes, diagnóstico e benchmark | Máquina limpa/offline e rollback |
| `tools/testes_afetados.py`, `tests/conftest.py` | Mapear módulos novos, separar GPU/lentos de fumaça | Seguir loadscope e gates do projeto |

Não é necessário refatorar toda a arquitetura de áudio para entregar TTS. Na fase de vídeo, conferir a candidata A/V vigente e seus contratos, inclusive `mediaComponent=audio`, vínculos, composição e mapas temporais. O [plano A/V atual](PLANO-FONTE-AV-VINCULADO-2026-10-04.md) e o [checkpoint de retomada](PLANO-RETOMADA-POS-AV-2026-10-04.md) contêm gates pendentes: não presumir que esses caminhos estejam homologados pelo teste da aba Voz.

## 6. Geração, GPU e publicação no projeto

Fluxo: validar pedido → reservar recursos → preparar referência → segmentar texto → gerar → avaliar → tentar correção limitada → juntar → normalizar → FFprobe → publicar asset → usuário ouvir → comando de timeline.

- Validar PT-BR, perfil pronto, projeto/seqüência, modelo aprovado e tamanho de texto também no backend.
- Manter o limite atual de 5.000 caracteres inicialmente. Dividir por frases/pontuação com limites medidos de tokens/duração; não cortar palavras. Controlar pausas entre segmentos e evitar reintroduzir texto da referência.
- Normalizar números, moeda, data, abreviações e nomes conforme convenção brasileira. Preservar texto original e texto falado para QA/proveniência. Não usar uma biblioteca genérica como garantia de regras brasileiras.
- Um job neural por GPU. Admissão/reserva deve ser atômica entre checagem e início; conferir chamadas simultâneas por API, não apenas a variável busy da UI. Medir margem de VRAM incluindo preview/export, Ollama/ComfyUI e outros processos; não herdar o limite Chatterbox de 8 GB como garantia OmniVoice.
- Não encerrar outros programas para liberar memória. Esperar ou informar recurso indisponível. Reusar a política existente de liberação voluntária de modelos ociosos quando aplicável e medir seu efeito.
- Worker isolado por job inicialmente, chunks em sequência, controle de memória entre chunks. Cancelar encerra somente o subprocesso registrado daquele job e filhos próprios. Timeouts finitos, OOM recuperável, nenhuma repetição infinita.
- QA verifica saída não vazia, duração plausível, NaN/Inf, silêncio, clipping, texto omitido/repetido, vazamento de referência e palavras finais. Sem evidência suficiente, marcar revisão em vez de aprovar automaticamente.
- Política inicial proposta: geração + até duas novas tentativas por trecho, com orçamento total por job. Se continuar ruim, manter o resultado anterior aprovado e explicar o trecho problemático. Validar os limites no benchmark.
- WAV final independente por geração, sem sobrescrever um asset já usado. Registrar engine, model/revision/hash, codec/runtime, locale, perfil/fingerprint, texto normalizado, seed quando suportado, chunks, transformações, QA e tempos.
- Job captura projeto/seqüência de origem. Ao terminar, revalidar destino/revisão antes de modificar projeto. Troca de projeto na UI não pode inserir áudio no projeto atual errado. Conflito precisa de comportamento definido: asset pronto para importação explícita ou recusa sem perder o WAV, nunca restauração de snapshot obsoleto.
- Publicar arquivo e metadata de forma consistente; falha de disco/cancelamento nessa janela não pode deixar asset sem mídia nem mídia corrompida anunciada como pronta. Conferir cancelamento imediatamente antes da publicação.
- Preferir gerar para biblioteca e adicionar via comando existente. O caminho legado `addToTimeline=True` no worker grava clipe diretamente: unificar a aplicação com histórico ou restringi-lo, em vez de transportar esse problema ao novo motor.
- Invalidar preview/cache somente das alterações necessárias; controlar ownership do áudio em reprodução e fechamento do app. Logs estruturados sem conteúdo integral da referência/roteiro por padrão.

## 7. Conversão da voz de vídeo: entrega posterior completa

Dependências próprias: seleção de fonte/stream/faixa → extração de fala → separação de música/ambiente quando misturados → identificação de falantes se houver mais de um → conversão por segmentos → alinhamento → recombinação → avaliação → aplicação atômica.

Homologar um motor de voice conversion separadamente; OmniVoice TTS não recebe automaticamente a performance completa de um vídeo. Comparar VC com ressíntese por transcrição somente por evidência de preservação de pausas, ritmo, entonação, emoção e conteúdo. Escolher implementação mantida e licença de distribuição adequada antes de integrar; não incluir motores não BR homologados no seletor.

Tratar áudio sobreposto e falantes múltiplos como condições explícitas; não converter toda a música como voz nem prometer diarização perfeita. Preservar o original e oferecer A/B. O primeiro escopo útil pode exigir um falante por trecho; ampliação não deve ser anunciada antes dos testes.

O alinhamento deve considerar sourceStart/sourceEnd, velocidade/rampa/reverso/freeze, posições da sequência e composição aninhada. Não aplicar atempo global como solução de sincronização e atuação. Para cada trecho, limites de ajuste temporal, bordas/fades, loudness e política de falha devem ser definidos; trechos sem fala preservam o ambiente original.

Aplicar voz convertida como asset novo com um comando de inserção/substituição/mute que preserve o vídeo e relações A/V. Fonte original nunca é sobrescrita. Undo/redo restaura voz, mute, clipes, relações e seleção em uma única ação. Vinculação danificada, parceiro bloqueado ou revisão conflitante deve causar recusa atômica.

## 8. Interface e regra exclusiva PT-BR

Fluxo de cadastro: Nome → Amostra da pessoa → Ouvir/selecionar trecho → Conferir transcrição → Preparar perfil. Fluxo de geração: Perfil escolhido → Texto → Gerar prévia ou final → Ouvir → Adicionar à timeline. Um botão de regeneração atua no resultado/trecho escolhido. Exibir prontidão do perfil e disponibilidade do motor separadamente.

Estados visíveis: preparando referência, aguardando GPU, gerando trecho N/M, avaliando, concluído, cancelado, falhou. Mensagens úteis para falta de espaço/modelo, amostra com pouca fala, transcrição em revisão e GPU ocupada. Instalação/configuração técnica pertence às configurações do recurso, sem obrigar escolha de modelo a cada geração.

Bloqueios PT-BR obrigatórios: perfis, pedidos API, listas de vozes, modelos elegíveis, referências, normalizador e resultados homologados. `pt`, `pt-PT` e outras variantes não são opções públicas da função. Não converter perfis sem locale silenciosamente. As funcionalidades gerais de legendas/tradução do editor mantêm seu próprio escopo; a exclusão aqui vale para todo o recurso Voz.

Nenhum fallback silencioso para SAPI ou nuvem quando o pedido é clonagem. SAPI pode continuar disponível como opção explícita brasileira. Gerar com o perfil escolhido deve usar a pessoa solicitada ou informar impossibilidade.

## 9. Homologação e testes objetivos

### Corpus e qualidade brasileira

Preparar corpus versionado com perfis de diferentes pessoas, somente referências brasileiras e pelo menos quatro perfis brasileiros autorizados para comparação em condições variadas. Uma primeira matriz de 40 textos deve cobrir frases curtas, parágrafos, números/datas/moeda, abreviações, nomes, perguntas, pausas e palavras finais. Acrescentar casos de silêncio, ruído, música, dois falantes e referência inadequada. A gravação pessoal do usuário não é requisito.

Ouvir resultados sem identificação do motor e registrar identidade/timbre, naturalidade, sotaque brasileiro, inteligibilidade, repetição/omissão, ruídos/clicks e continuidade entre trechos. Medir WER/CER com ASR e duração/níveis; métricas são auxiliares e não comprovam sotaque/timbre. Calibrar thresholds no corpus, documentar falhas e obter aceitação auditiva do usuário para os perfis escolhidos.

### Memória e desempenho

Medir instalação total, tempo de cold start/preparo/geração, real-time factor, pico de VRAM/RAM e liberação após cancelamento/fechamento. Ensaiar 20 gerações consecutivas curtas/médias, texto de 5.000 caracteres segmentado, cancelamento em cada etapa e outro consumidor de GPU ocupado. Testar um job em worker novo e muitos chunks no mesmo worker.

A [issue #199](https://github.com/k2-fsa/OmniVoice/issues/199) relata crescimento de VRAM na RTX 5060 Ti 16 GB, com PyTorch nightly/CUDA 12.8/Docker, em chamadas repetidas. É um relato útil para montar o ensaio; não prova falha no Windows com a versão estável fixada. Não tratar `empty_cache()` como correção universal nem prometer velocidade sem medição local.

### Matriz de testes por camada

| Camada | Casos mínimos |
| --- | --- |
| Contrato/PT-BR | Recusar variante não brasileira, idioma automático, modelo não homologado, perfil inválido; exercitar API e desktop |
| Perfis | Arquivo inválido, stream sem áudio, consentimento ausente, curto/silêncio, caminho fora da raiz, mudança de referência, migração e remoção sem apagar assets |
| Runtime real | Pesos+codec corretos, execução CUDA, sample rate, offline, falta de runtime/pesos/hash, OOM, timeout e recuperação |
| Jobs | Dois pedidos simultâneos, fila/cancelamento, cancel antes de registrar processo, encerramento do app, reinício, progresso, sem publicação após cancel |
| Assets/projeto | Disco cheio/falha de escrita, troca de projeto/seqüência, revisão conflitante, resultado independente e proveniência |
| QML/controller | Compilação, @Slot, perfil selecionável, estados de botão, prévia/final, erros, ouvir, adicionar e cancelamento sem congelar UI |
| Timeline | Seleção/playhead, split/trim/ripple/delete/undo/redo, faixas bloqueadas, cache e reprodução; ampliar para vínculo A/V na conversão |
| Áudio/export | Mistura/volume/mute/fades, sync, duração; render real WAV e vídeo com FFprobe e verificação de PCM/timestamps |
| Distribuição | EXE em pasta diferente, caminhos com espaços/acentos, perfil privado limpo, sem .venv de desenvolvimento, GPU alvo, offline, upgrade/rollback |

Criar testes dedicados de contrato, perfis, runtime/worker, geração e qualidade; manter casos GPU/rede/mídia pesada fora da fumaça e marcar corretamente. Mocks são úteis em contratos, não aceitam o motor neural. Ampliar `test_voice_desktop.py`, `test_voice_jornada.py`, builders/providers e os testes relevantes de áudio/export/history.

Durante edição: afetados + fumaça com `tools/testes_afetados.py`, loadscope; antes de fechar cada item: afetados `--lentos`; no lote congelado: `--tudo`, build, inspeção bundle, execução do pacote, logs e jornada real. Não transferir gates entre fontes/EXEs de hashes diferentes. Para UI empacotada, respeitar eventual restrição vigente de entrada nativa; offscreen não certifica legibilidade física.

## 10. Implantação em ordem e critérios de conclusão

| Etapa | Entregável | Só avançar quando |
| --- | --- | --- |
| V01 — Base | Snapshot preservando trabalho atual, mapa de dependências e baseline da voz | Arquivos/hash identificados; mudanças de A/V separadas e gates conhecidos |
| V02 — Runtime | Ambiente isolado, lock, modelo BRPT e codec completos, preflight | Geração real PT-BR na RTX 5060 Ti, sem modificar .venv do editor |
| V03 — Perfil | Trecho/transcrição revisáveis, schema/migração e preparo reutilizável | Perfil escolhido gera prévia reconhecível; perfil persiste após reiniciar |
| V04 — Backend | Adaptador, locale, jobs/GPU/cancelamento, chunks e publicação | Contratos e jornada neural reais, offline, sem fallback de voz |
| V05 — Aba Voz | Selecionar o perfil de qualquer pessoa cadastrada, gerar prévia/final, ouvir, regenerar e adicionar | QML/slots e interação completa; undo/redo e troca de projeto validados |
| V06 — Qualidade | Corpus, QA e tentativas limitadas, benchmark de memória | PT-BR/timbre aceitos, texto completo, orçamento finito e memória estável |
| V07 — Distribuição TTS | Instalador reiniciável, EXE/candidate, manifest, relatório e rollback | Máquina/perfil limpo, modo offline, export real e gates do mesmo snapshot |
| V08 — Conversão | Motor VC homologado + separação/alinhamento e comando atômico | Fala/atuação/ambiente/sync aceitos em vídeos reais |
| V09 — Ampliação | Microfone, múltiplos falantes, lotes e controles expressivos demonstrados | Cada capacidade tem evidência própria, sem promessas de motor |

Dependência crítica: V01 → V02 → V03 → V04 → V05 → V06 → V07. Investigar VC durante a homologação de TTS é possível; sua exposição na UI depende de V08 completo.

Essa cadeia descreve dependências técnicas de TTS; o plano mestre intercala os lotes restantes do editor e mantém V07 em L09. Investigação antecipada de VC pode ser documental; não autoriza workload concorrente, mudança de contratos em validação nem execução fora da agenda. V08 também integra o aceite conjunto, ainda que uma candidata TTS tenha sido disponibilizada antes.

Instalador deve verificar espaço antes de download, armazenar em staging, validar hashes, resolver licenças/manifests, ensaiar o motor e promover a versão por troca de ponteiro/configuração. Download interrompido não deve destruir instalação anterior. Conservar versão anterior e perfis para rollback; exportações continuam utilizáveis sem o modelo. O tamanho total e os requisitos mínimos de VRAM/espaço serão medidos em V02, sem número de marketing baseado apenas no safetensors.

Primeira entrega utilizável: cadastro reutilizável de diferentes pessoas + texto falado com o perfil escolhido em PT-BR + ouvir/adicionar/undo/exportar, funcionando offline. A conversão de vídeo tem seu próprio marco e não é encerrada por essa entrega.

## 11. Verificações feitas neste mapeamento e limites

Foram inspecionados contrato/router, cadastro/worker, controller/QML, jobs/processos, ASR, integração com timeline, empacotamento, ambiente GPU/Python e planos A/V atuais. `tests/test_voice_desktop.py` foi executado novamente: três casos aprovados (aba/estado, consentimento e contrato da narração); eles não executam clonagem neural. Nenhum teste de geração OmniVoice foi possível neste diagnóstico, pois o runtime consultado não o possui.

O mapeamento altera apenas documentação. Não reinstala dependências, não baixa pesos, não substitui EXE, não faz commit e não modifica os trabalhos atuais de timeline/A/V. As falhas da suíte de 01/10 permanecem como registro histórico; não foram tomadas como diagnóstico atual sem reprodução.

A [skill TypeSafe](<C:/Users/PEMARA TECH/.agents/skills/typesafe-ai/SKILL.md>) foi consultada conforme AGENTS. O índice de documentação ao vivo abriu; a página do guia retornou erro. Sua orientação de manter decisões determinísticas e evidência separadas de julgamentos foi aplicada ao mapa. Nenhuma integração/credencial foi adicionada; julgamentos semânticos não substituem audição PT-BR, FFprobe, hashes ou gates e não introduzem serviço online no caminho local de voz.

## 12. Fontes e comunidade

Fontes primárias atuais: [checkpoint BRPT](https://huggingface.co/edwixx/omnivoice-brpt-v15), [arquivos do checkpoint](https://huggingface.co/edwixx/omnivoice-brpt-v15/tree/main), [OmniVoice oficial](https://github.com/k2-fsa/OmniVoice), [dependências](https://github.com/k2-fsa/OmniVoice/blob/main/pyproject.toml), [loader/API](https://github.com/k2-fsa/OmniVoice/blob/main/omnivoice/models/omnivoice.py) e [relato de memória #199](https://github.com/k2-fsa/OmniVoice/issues/199).

Como contexto comunitário, foram encontrados relatos divergentes de timbre/qualidade e comparações sobretudo em outros idiomas, além de wrappers de TTS e dubbing. Eles ajudam a elaborar hipóteses de teste, não classificam um motor como melhor para o usuário brasileiro. Exemplos: [comparação comunitária de clones em inglês](https://www.reddit.com/r/tts/comments/1t7oths/i_ran_omnivoice_and_qwen3tts_through_the_same/), [relatos variados de alternativas](https://www.reddit.com/r/StableDiffusion/comments/1tur04c/which_tts_can_clone_voices_and_better_than/), [discussão de voice-to-voice](https://www.reddit.com/r/LocalLLaMA/comments/1uuc4dc/current_state_of_voicetovoice_models/). Referências a idiomas que não são PT-BR não tornam esses idiomas elegíveis no produto.

Decisões ainda dependentes de ensaio: combinação exata Python/PyTorch/Transformers/OmniVoice Windows; hashes dos arquivos já possuídos pelo usuário; duração ideal de sua referência; qualidade BRPT real; margem de VRAM e chunks; tolerâncias de QA; motor VC mantido e distribuível. Nenhuma dessas incertezas precisa impedir o protótipo isolado V02.
