# Entrega técnica — volume, instalação e busca local — 26/10/2026

EXE atualizado em `D:\Pemara_editor\PemaraVideoStudio.exe`, SHA-256 `cf546e1a7aa850822ba9c6b2de5afb37911553cf7c60456dc8c76524ccc84e1d`, 205727310 bytes. [Recibo](reports/ENTREGA-FECHAMENTO-2026-10-26.json). Pacote em `entrega/PemaraVideoStudio-2026-10-26`. Backup anterior (L3) verificado em `artifacts/release_finish-r2/root_before_native`.

## O que mudou

- Curvas de volume para clipes com áudio na aba Curvas: criar/mover/remover, encaixe, faixa/clipe travado, uma operação de histórico por arrasto e proteção contra mudança de clipe/projeto durante captura. O gesto QML é capturado por um item estável, preservado ao redesenhar pontos. A seleção agora notifica o gráfico; antes, a curva podia continuar vazia após selecionar um clipe.
- Volume é preservado junto aos demais keyframes em edição de transform, corte e retiming. Pontos em quadros consecutivos de 60 fps permanecem separados. As seis verificações dirigidas iniciais e o caso específico de 60 fps têm recibos próprios; as rodadas não são somadas como casos únicos.
- Instalador/reparo via manifesto, staging e SHA-256, retomada HTTP por Range, bloqueio de instalação concorrente, backup verificado, recuperação de ativação interrompida e rollback que recusa sobrescrever configuração alterada. Projetos, vozes e perfis não são caminhos de pacote. Nove casos dirigidos passaram; a rodada anterior sem TESTES_COMPLETOS=1 foi ignorada e não aprova nada.
- O pacote base inclui FFmpeg/FFprobe; o app resolve também o bin ao lado do EXE. Instalação e jornada foram executadas sem PATH da .venv de desenvolvimento. O complemento separado de voz/análise de áudio foi instalado e exercitado em outro caminho neste Windows; outra máquina física permanece fora do ensaio.
- Inferência local foi executada de verdade: o modelo gemma4-balanced:12b levou 137,6 s para carregar (requisição total 142 s), enquanto o limite anterior era 45 s. Busca e descrição agora permitem 180 s no worker; a busca literal continua imediata e retornos obsoletos são descartados. Indexação de um quadro vermelho e expansão da consulta foram exercitadas. Um teste de sinônimo específico não encontrou resultado e ficou como negativo; isso não aprova qualidade geral de busca.

## Prova do produto

473 arquivos congelados, 417 Python compilados, Ruff e bundle conferidos por igualdade de CodeType/QML. O EXE instalado em pasta privada com espaços/acentos passou pela jornada --volume-check: controles QML, histórico, reabertura, prévia e exportação H.264/AAC 854×480, 90 quadros/três segundos, FFprobe e decode. Níveis medidos na prévia e no export coincidiram (modelo .25/.75; cadeia de áudio medida aproximadamente .263/.789). Rollback privado preservou o projeto WIP.

Uma prova curta adicional exerceu duas câmeras, gravação/reabertura dos cortes e saída H.264/AAC em 1080p por libx264 e 4K por h264_nvenc, 90 quadros/três segundos. Pixels confirmaram 45 quadros vermelhos seguidos de 45 azuis; FFprobe e decode passaram. Isso não aprova todos os métodos de sincronização, HDR, efeitos ou desempenho prolongado. Sete casos dirigidos de recuperação de projeto e sequências também passaram.

Os primeiros launches de instalação na raiz e smoke instalado usaram TEMP/TMP sem permissão de gravação e excederam seus limites antes da atualização. Os negativos estão preservados. O mesmo EXE instalado passou pelo smoke após usar temporário privado; o script INSTALAR.ps1 foi ajustado e seu rollback idempotente executado. Não houve mudança global de ambiente/proteções. A instalação da raiz foi feita por cópia nativa controlada, com backup e hashes dos sete arquivos; o recibo da tentativa CLI continua reprovado.

## Estado e limites

Entrega técnica utilizável neste computador. Não representa encerramento integral dos 166 critérios nem aprovação física/auditiva. Não foram executadas suíte integral, afetados amplos, stress ou corpus. Não houve tela, microfone ou som audível. Os runtimes/modelos locais existentes foram preservados, TypeSafe/Jev permaneceu apenas como apoio externo do agente e nenhuma chave foi integrada ao produto.

Aceites físicos/auditivos, qualidade ampla de IA/voz, homologação em outra máquina física e critérios não cobertos por estas provas continuam abertos. Os documentos históricos e todos os resultados negativos foram mantidos.


## Complemento portátil de voz e análise de áudio

`entrega/Pemara-Runtimes-2026-10-26` inclui Python 3.12.10, venv OmniVoice, modelos PT-BR, OpenVoice/HDemucs, AST e Node/OFM: 34816 arquivos, 12349893943 bytes. Não inclui projetos, perfis pessoais, referências de voz ou chaves. O serviço Ollama/modelo visual continua separado. [Recibo de realocação](reports/ENTREGA-RUNTIMES-PORTATEIS-2026-10-26.json).

O instalador foi executado com o EXE entregue, em `Editor com espaços`, com dados OFM privados. Ajustou home/executable do venv, caminhos e inventário dos modelos, hashes dos manifestos e timestamps NTFS exigidos pelos validadores. Os validadores reais de narração, conversão e análise de áudio aceitaram as configurações realocadas. O Python executado reportou base_prefix no interpretador incluído e módulos Torch/OmniVoice dentro da nova pasta, sem PATH/PYTHONHOME/PYTHONPATH de desenvolvimento. O projeto marcador permaneceu intacto.

Uma narração real offline gerou WAV PCM16 de 3.200 s; o worker reportou SHA conferido e FFprobe/decode passaram. Uma conversão fala-fala real com HDemucs/OpenVoice produziu estéreo 44,1 kHz, mesmo número de quadros do trecho de entrada, preservação de fundo habilitada e decode limpo. A conversão usa a mesma referência na origem/destino como smoke de execução/realocação; não aprova troca de identidade ou naturalidade. Nenhuma reprodução de áudio ocorreu.

O primeiro orçamento de 900 s revelou-se insuficiente para transferir e ativar 12,35 GB/34 mil arquivos. A execução própria foi interrompida na pasta privada; a seguinte recuperou o journal applying, restaurou o estado, reutilizou o staging e concluiu com limite de 2100 s. Os negativos e seus arquivos foram preservados. A tentativa adicional do pacote base com orçamento de 180 s ficou incompleta no staging; a cópia nativa dos binários privados conferiu por SHA. Isso não altera a aprovação anterior da jornada do EXE nem transforma a tentativa interrompida em sucesso.

O CLI concluiu a instalação dos modelos, mas o wrapper PowerShell inicialmente leu ExitCode nulo por não conservar o handle do processo. O handle passou a ser retido antes da espera; o mesmo wrapper concluiu o CLI das configurações e o rollback idempotente da base. A retomada explícita `-RetomarRecibo` verifica recibo, manifesto e SHA/tamanho de todos os arquivos antes de concluir a configuração. O primeiro ensaio de retomada encontrou Get-FileHash indisponível nesse PowerShell; foi substituído por SHA-256 do .NET e leitura explícita de JSON UTF-8. As falhas permanecem registradas, sem recópia do lote. O primeiro harness de voz aprovou o interpretador, mas falhou no import do backend do observador; o ajuste foi somente no ensaio e a prova válida do interpretador foi reutilizada.

Não foram executados corpus de qualidade, avaliação auditiva ou ensaio em segundo computador físico. Os fontes do produto empacotado permanecem os mesmos; o gerador da lista consolidada e os scripts/documentos de distribuição foram atualizados depois do build, sem mudar os módulos do EXE.
