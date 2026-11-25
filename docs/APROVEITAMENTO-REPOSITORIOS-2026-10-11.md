# Utilidades dos repositórios no Pemara

Análise e implantação em 11/10/2026. O link `storytold` é de uma organização; o projeto pertinente escolhido foi [FilmCraft](https://github.com/storytold/filmcraft). A segunda referência é [dsh Our Free Model](https://github.com/Ebony-Vinyl/dsh-our-free-model).

## Recursos implementados

| Origem | Aproveitamento | Uso no editor |
| --- | --- | --- |
| FilmCraft | Relatório de marcadores e notas de revisão | Com um projeto aberto e marcadores adicionados, clique em **CSV Marcadores**, na timeline, e escolha onde salvar. |
| Our Free Model | Serviço independente compatível com OpenAI, catálogo de modelos e encaminhamento | Em **Configurações → Inteligência artificial → Nuvem**, selecione **dsh Our Free Model**, clique em **Iniciar / conectar Our Free Model**, depois **Atualizar**, escolha um modelo e clique em **Salvar IA**. |
| Our Free Model | Contratos de transmissão de respostas | O copiloto reconhece JSON e respostas SSE pelo corpo, mesmo quando o servidor informa um cabeçalho incorreto. Respostas interrompidas ou limitadas são recusadas. |

O CSV inclui nome, descrição, estado, vínculo de clipe, URL, segundos, quadros e FPS. Usa UTF-8 com BOM para preservar acentos em planilhas, escapa fórmulas em campos de texto e grava atomicamente. A operação não altera o projeto, seleção, playhead ou histórico.

A ponte tem credencial própria, guardada localmente. O editor não expõe a chave ao QML nem segue redirecionamentos HTTP que poderiam encaminhá-la para outro endereço. A porta real é preservada na configuração; chave vazia mantém uma credencial existente somente para o mesmo provedor e endereço. Erros de autenticação, quota ou servidor não provocam a repetição automática do pedido por fallback de formato JSON.

O OFM pode encaminhar solicitações a provedores externos. A janela identifica essa opção como online. Catálogo, disponibilidade, preços e limites dependem do provedor; não se promete acesso ilimitado. Foram validados o Ollama local e um pedido sintético no modelo online `mimo-v2.6-flash-free`, sem conteúdo de projetos do usuário. Não foram testados todos os modelos online.

## Instalação e procedência

- FilmCraft: revisão `4e2d0bc2d3646f9cf27ef7aa8b2095c6858c7efe`, licenças MIT ou Apache-2.0. Adaptação independente em Python do contrato de exportação de marcadores; não há dependência de seu motor Rust.
- Our Free Model: revisão `7e3a1da5407a4206b2c672f6845ada3244fb300e`, licença MIT. Serviço independente instalado em `dados/runtime/ofm-7e3a1da5407a/`, aproximadamente 20 MB. Os 511 arquivos obtidos foram conferidos contra os hashes Git da revisão.
- `ofm_runtime.json` aponta para o Node instalado e para esse serviço. Preserve o arquivo e a pasta de runtime. O estado e os logs próprios ficam em `dados/ofm/` após o primeiro uso.
- Correção local registrada em `packaging/patches/ofm-aggregate-model.patch`: o agregador enviava ao Ollama o prefixo `ollama/` junto do nome do modelo, resultando em “model not found”. O patch mantém o identificador público do catálogo e envia ao servidor o nome interno correto. O gerenciador confere o hash do arquivo corrigido antes de iniciar.
- Para encerrar o serviço iniciado pelo Pemara: `.venv\Scripts\python.exe tools/ofm_local.py stop`. A parada só atua na instância identificada pelo estado privado do editor.

Os recursos existentes de renderização, codecs, relógio da timeline, clonagem de voz e confirmações de aplicação do copiloto continuam com a implementação do Pemara. A instalação da skill TypeSafe não solicitou nem exigiu uma nova integração de API neste lote.

## Evidências

Registros em `artifacts/repo_review_20261011/`:

- `focused-final.xml`: 83 testes focados aprovados, incluindo janela QML real sem tela, relatório CSV, transmissão HTTP, isolamento de credenciais e localização do serviço no pacote. `qml-final-r2.xml` confirma os cinco casos QML após a correção da importação da fixture de teste.
- `affected-final.xml`: 170 casos nos módulos afetados pelo relatório e transporte IA, 165 aprovados e cinco skips. `runner-final.xml`: 14 contratos existentes de testes, isolamento de navegador e renderização aprovados. O mapa de testes agora inclui os novos casos ao alterar Settings, CopilotPanel e timeline.
- `ofm-real-validation-r3.json`: serviço OFM real, catálogo real e resposta JSON real do Gemma instalado no Ollama, com tráfego de geração em loopback e encerramento confirmado.
- `Revisão João nativa.csv`: relatório salvo pelo seletor nativo do Windows, com acentos e quadro inicial 60 para o marcador em 2 segundos a 30 FPS.
- `native-validation.json`: projeto intacto, zero avisos QML e serviço próprio encerrado depois da validação das configurações e do salvamento CSV na janela Windows.
- `ofm-online-validation.json`: catálogo online com oito modelos e resposta JSON real de `mimo-v2.6-flash-free`; mensagem sintética sem dados de projetos.
- `candidate-final-verification.json`: EXE final compilado, seis módulos Python conferidos por igualdade de bytecode e quatro arquivos QML/Node conferidos byte a byte contra os fontes atuais. Os comandos de fumaça e checkpoint passaram; o MP4 H.264/AAC tem 60 quadros, 854×480 e dois segundos, e passou FFprobe e decode integral.
- `Revisão João EXE.csv`: salvamento pelo seletor nativo na candidata anterior, com conteúdo idêntico ao CSV dos fontes. A ponte real também iniciou a partir do wrapper extraído do EXE e o copiloto exibiu uma proposta real de renomeação do projeto privado. A aplicação da proposta não foi executada; o projeto permaneceu intacto.
- Depois desse teste físico foram corrigidos os nomes de modelos que apareciam todos como “free”, a preservação da seleção ao atualizar o catálogo e o modelo antigo exibido no painel do copiloto. Os testes QML sem tela aprovaram os ajustes e o EXE final contém os arquivos exatos. Não houve nova sessão de interface nativa após o usuário solicitar o computador livre.
- As primeiras tentativas de validação OFM foram preservadas e documentam o erro corrigido, não constituem aceites.

`full-final-state.json` registra a integral serial: saída zero, 3.342 aprovados, nove skips e zero falhas/erros em 3.407,1 segundos. Contagem extraída do progresso do pytest em `full-r1.log`; esse gate não gerou JUnit. Dois novos casos QML foram acrescentados após sua coleta e passaram separadamente nos relatórios focados finais. A tentativa anterior dos afetados em paralelo foi interrompida por espera do QtMultimedia; os 13 casos de áudio passaram isolados e a integral serial concluiu, sem substituir o decoder ou mascarar resultados.

`installation.json` confirma o EXE instalado em `D:/Pemara_editor/PemaraVideoStudio.exe`, SHA-256 `b2def0cef3a27194cb4e0c1d22d478b0126721934520cd73fb9f4421acc1a6b4`. A versão anterior, SHA-256 `1127d8a809cfa4626659c778b233850461a8eefed021372b58a6d26c7ad86660`, está preservada em `artifacts/repo_review_20261011/before/PemaraVideoStudio.exe`.

`installed-final-verification.json` confirma os mesmos dez arquivos exatos dentro do EXE da raiz, fumaça e checkpoint com saída zero, importação/split/persistência/reprodução, exportação H.264/AAC com 60 quadros e decode integral sem erro. Foram usados exclusivamente dados de teste privados e execução sem janela. A configuração OFM padrão e os hashes do runtime corrigido também foram conferidos, sem iniciar serviço ou alterar a configuração de IA do usuário.

`cleanup-final.json` registra a remoção de 11 diretórios temporários próprios, liberando 3.365.426.828 bytes (aproximadamente 3,13 GiB). Foram preservados o EXE da raiz, o backup anterior, os relatórios, as mídias pequenas que comprovam as exportações e os runtimes estáveis. A candidata duplicada e os intermediários de compilação/pytest foram retirados após o aceite instalado.

Estas melhorias não certificam a conclusão de todas as funcionalidades do editor. A opção de salvar WAV dos fontes anteriores acompanha o pacote, com testes automatizados; seu aceite pelo seletor nativo permanece pendente, conforme o acompanhamento manual. O usuário solicitou o computador livre e não foi aberta outra janela para essa validação.
