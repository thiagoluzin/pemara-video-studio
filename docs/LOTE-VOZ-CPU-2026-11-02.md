> Fechamento02/11: EXE85bb18920f9baa7296b25585fa4314d192df3158c16d4f0e0366c14681e16cf1 instalado/distribuído com CPUfallback e recursos externos; veja ENTREGA-VOZ-CPU-2026-11-02.md e recibo SHA4c6e5c494eb0c33b45b30e9f2ac477ae13bb9ca6d7338a751848b179727a5b17. As seções WIP/checklist abaixo registram o planejamento anterior, não fases ainda pendentes. Qualidade/escuta/conversão/editor completo continuam abertos.

# Voz neural por CPU — WIP de02/11/2026

Objetivo completo ativo. Sem tela/entradas nativas/microfone/som/amplas/integral/corpus/stress/downloads/modelos/drivers novos. TypeSafe consultado como orientação externa; nenhuma chave/API integrada. EXE instalado59c15d3b...,206807650bytes, permanece o da entrega de movimento. **CPU ainda não empacotada/instalada no EXE.**

## Prova real

Observação WMI: Intel UHD750/32GiBRAM. Worker original exigia CUDA. Em vez de alterar esse motor, foi feita uma cópia privada CPU/float32/duas threads, com modelos/runtime existentes. Referência PT-BR autorizada/transcrição conferida já registrada em10/10; cópia privada, sem pedir gravação nova. Protótipo terminou com saída zero em166,38s, gerou WAV3,04s/24kmono/PCM16, RMS.184264/peak1.0. FFprobe/decode limpos. FraçãoPCM saturada.0012883772: qualidade/identidade/conteúdo/escuta não aprovados. Leitura do sinal não comprova fala correta.

Prova em artifacts/voice_cpu_20261102/probe-r1/cpu-validation.json; bytes do worker fb069db97241abe5d9935e19a02746ea087aeacfaf331b7b8d16112a4052a25a. Monitor do intérprete real observou5,7487GB privados e3,9901GB de picoWorkingSet; valor de843776bytes no raw result pertence só ao launcher, não ao worker. A amostragem de memória privada começou depois da inicialização; não é garantia de pico vitalício privado. Processo próprio limitado300s/floor2GiB livres; não houve pressão artificial.

Fila real do editor: app-r1 gerou/publicou/inseriu a mesma frase por CPU, proveniência generationDevice=cpu/generationSeconds102,515, WAV normalizado SHA80dac23ff383b4d395dbb3e3ef11378a99cc0c59665ec6626dfe8cd77cf2f052. A primeira exportação falhou EMPTY_TIMELINE porque o harness só tinha áudio — recusa correta, negativo mantido. **Sem repetir síntese**, app-export-r2 reabriu esse projeto, acrescentou vídeo preto e exportou120quadros4s480p30H264/AAC, SHA f400f10310e6d2f1303ab0cf615bbf1b3630976d534462c94e19b0d6e07069d7, FFprobe/decode limpos. Voz3,04s em0,5s da timeline, asset/clipe/proveniência reais. Originais/EXE/config/GPUworker estavam exatos durante os ensaios.

## Implementação em fontes

voice_cpu.py verifica prova real retida/hash de worker/modelmanifest/Python/WAV; RAM livre mínima10GiB. Probe existente agora observa também operaçãoTorchCPU e CUDAfalse explicitamente. Alternativa CPU opcional não se anuncia por arquivos apenas, preserva GPU e não se transfere a Chatterbox/conversão. Admissão e geração compartilham o slot local; memória livre abaixo2GiB encerra só o processo próprio. Cancelamento/publicação/hashes/normalização continuam no caminho existente. Indica CPU lenta; proveniência registra dispositivo. --voice-readiness apenas verifica motor/dispositivo em perfil privado, sem gerar/tocar áudio.

26focadosR2/compilação/Ruff passaram, zero falhas/erros/skips (nove CPU e17 publicação). R1 tinha quatro asserções de teste procurando código de erro no texto da exceção; R2 confere error.code real, sem alterar condição de recusa. CLI fonteR1 importava backend antes do bootstrap, corrigido; R2 retornou cloneReady/CPUConfigured/cpuAvailable true e CUDAfalse. Não é teste de síntese no EXE.

## Estado de recursos

Após a prova real, os mesmos bytes de CPUworker/WAV/prova foram copiados para voice_workers/{omnivoice_cpu_v1.py,cpu-proof.wav,cpu-validation.json}. A prova colocada conserva todos os fatos e liga-se ao relatório original por SHA; só outputPath virou relativo à cópia byte-idêntica. Modelo/runtime/GPUworker não foram instalados nem alterados. omnivoice_runtime.json recebeu cpuFallback opcional, SHA702b6673e910517cc0cb98372c8774d5054560c50c686577a1909bcf504a07ec; original GPUcfg SHA c95067c8fa1001f1726d3274554314d10be93dcfbe6e89a06b78308e51f67be9 em artifacts/voice_cpu_20261102/before. EXE antigo ignora a opção; não anunciar CPU entregue antes do pacote próprio.

## Próxima fase concreta

1. Conferir checkpoint/recursos/estado real. Não repetir geração neural válida dos mesmos bytes. Nenhum processo deste lote ficou ativo ao checkpoint.
2. Preparar release_cpu-voice-20261102-r1 com fontes/config atuais. voice_workers é **recurso externo**, não móduloPYZ: congelar/hash separado dos três arquivos e conferir em cada fase. Não adicionar worker externo à lista de módulos Python exigidos no PYZ.
3. Build/bundle exatos. Copiar os três recursos byte a byte para dist/voice_workers antes da jornada. Usar próprio EXE --checkpoint/--volume-check e --voice-readiness em perfis privados; a última deve comprovar CPUConfigured/cpuAvailable/CUDAfalse/cloneReady sem sintetizar novamente. Não repetir integrais/amplas/corpus/stress.
4. Instalação exige backup do EXE59c... e **config OmniVoice original** de before/ (c950...), mais três configs inalteradas. Novo CPUcfg702... é mudança intencional: não marcar configsPreserved global como true. Em falha, restaurar EXE e originalCPUcfg; preservar recursos/provas. Demais configurações continuam exatas.
5. Publicação deve usar CPUcfg novo, adicionar os três voice_workers ao release.json/distribuição/instalador e conferir todos SHA. O helper antigo copia configurações da distribuição anterior: adaptar para não entregar cfgGPU antigo nem omitir recursos. Recibo/checkpoint devem separar CPU técnico de qualidade/audição/voz completa; não afirmar V08/corpus/editor completos.

Persistem conversão fala-fala/dispositivos/qualidade/corpus/aceite humano e demais critérios do editor. Não transferir prova CPU à GPU ou a outros motores. Não habilitar Achatar mapped por este lote.
