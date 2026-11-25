# Validação da aba Voz — 1 de outubro de 2026

## Entrega

- Plano completo: `PLANO-PEMARA-VOICE-PTBR-2026-10-01.md`.
- Aba **Ferramentas → Voz** no desktop QML, ligada ao `VoiceController`.
- Cadastro real de referência com consentimento e metadado `locale=pt-BR`; a listagem da aba só oferece perfis brasileiros confirmados.
- Consulta local de vozes SAPI por cultura exata `pt-BR`, revalidada antes de gerar.
- Narração na biblioteca, acompanhamento/cancelamento, escuta e inserção na timeline pelo comando existente, com undo/redo.
- Proteção contra apresentar como resultado do projeto atual um job iniciado em outro projeto.
- Execução pesada fora da thread da UI; resultados recebidos por sinal Qt.

Clonagem neural OmniVoice, conversão de vídeo, avaliação de sotaque por áudio e QA automático de voz ainda não foram implementados. A tela mostra o estado de implantação e não apresenta SAPI como voz clonada. O áudio usado na jornada foi uma referência sintética de teste, não a voz pessoal do usuário.

## Verificação dirigida

1. `compileall` dos módulos alterados: aprovado.
2. Ruff dos novos controllers/testes e de `voice.py`: aprovado.
3. Compilação QML incluindo `VoicePanel.qml`/`Main.qml`, guarda de slots e contratos/construtores de voz: 44 testes aprovados.
4. Quatro cenários iniciais da aba na janela QML real: aprovados. Depois, a jornada SAPI/FFmpeg foi separada em `test_voice_jornada.py`, mantendo os testes sem síntese em `test_voice_desktop.py`.
5. Runner de afetados sem lentos: aprovado. Runner `--lentos` com voz, QML principal e núcleo: aprovado em cerca de 51 segundos, incluindo `test_editor_suite` e a jornada desktop existente.
6. Jornada real: narração SAPI brasileira → WAV validado por FFprobe → cadastro via file URL/slot QML → metadado PT-BR → inserção na timeline → desfazer → refazer. A geração na biblioteca não alterou a timeline antes do comando de inserção.
7. Captura visual da janela carregada: `artifacts/voice/aba-voz.png`. A fonte do Windows foi carregada explicitamente no teste, pois o plugin Qt offscreen não a descobre sozinho. A aba e seus bindings não registraram avisos específicos de Voz.

## Executável de prévia

Arquivo: `D:/Pemara_editor/artifacts/voice/preview/PemaraVideoStudio.exe`.

Tamanho: 205.243.947 bytes. SHA-256:

```text
63F2A7E25728006E781A39A6E393B350B3CD51C28DCC42CE3FD3FB0ABCEDFD19
```

Build PyInstaller concluído. `tools/verifica_exe.py` confirmou o controller de Voz, os 33 QML obrigatórios e os símbolos `voice_workspace_state`, `voiceTab` e `generateSystem` dentro do pacote. A verificação inclui o código de todas as alterações que já estavam no working tree; este executável é uma prévia, não uma versão promovida para produção.

O executável abriu em um diretório isolado (`artifacts/voice/preview-runtime`), permaneceu respondendo e gravou inicialização do núcleo sem erros QML no log. A instância de teste foi encerrada. A validação de ações da aba foi feita na janela QML de teste com áudio real; a checagem do executável foi de pacote e inicialização, sem declarar uma jornada neural inexistente.

## Gate completo: reprovado

Executado `python tools/testes_afetados.py --tudo`, em série, como definido pelo runner. Duração: aproximadamente 1.012 segundos. A coleta atual contém 2.204 testes; o gate reportou **10 falhas**. Os casos de Voz não estão na lista de falhas.

Falhas registradas:

1. `test_desktop_bootstrap.py::test_tooltip_nao_usa_hovered_solto`: `MediaBin.qml` usa `ToolTip.visible: hovered` sem qualificação. Reproduzido isoladamente.
2. `test_drop_timeline.py::test_o_qml_carrega_sem_avisos`: aviso em `Player.qml:127` no gate e `Player.qml:134` na repetição isolada, acesso a `compositionCacheHit` de um objeto nulo. Reproduzido com os testes lentos habilitados.
3. `test_preview_cache.py::test_cancel_never_publishes_and_qt_seeks_across_seams`: timeout de preroll/decoder, acompanhado de exceções do monitor de aceleração.
4. `test_preview_desktop.py::test_composed_matches_export_image_audio_and_paused_seek`.
5. `test_preview_desktop.py::test_quality_cache_invalidation_cancel_and_project_switch`.
6. `test_preview_desktop.py::test_playback_and_paused_resolution_are_independent_and_keep_playhead`.
7. `test_preview_desktop.py::test_playback_resolution_measures_composition_and_decoder_without_changing_export`.
8. `test_preview_desktop.py::test_transition_time_map_end_and_retry_with_open_decoder`.
9. `test_preview_desktop.py::test_quarter_eighth_and_failure_recovery[4-dimensions0-display0]`.
10. `test_preview_desktop.py::test_quarter_eighth_and_failure_recovery[8-dimensions1-display1]`.

Nos testes de preview, o log registra `RuntimeError: libshiboken: Internal C++ object (DecoderAccelerationMonitor) already deleted`, em `desktop/controllers/decoder_acceleration.py:39`, ao agendar `QTimer.singleShot` para um monitor destruído. Esses caminhos estão fora das alterações realizadas para Voz. O módulo do decoder e as alterações em MediaBin/Player foram preservados; este lote não os corrigiu nem estabelece uma comparação completa com o estado anterior do working tree.

Também houve avisos de depreciação de Starlette/httpx/anyio, sem falhas específicas de Voz. O `git diff --check` dos arquivos tocados neste lote passou; a varredura global acusou uma linha vazia final em `tests/test_jev.py`, fora deste lote.

## Condição para promoção

A interface e os fluxos existentes de voz testados estão entregues. A prévia não deve ser tratada como clonagem equivalente ao ElevenLabs, nem como release com regressão geral aprovada. Próximos gates: resolver os problemas de UI/decoder no trabalho correspondente, implementar e medir o adaptador OmniVoice BRPT na GPU de 16 GB, executar o corpus de voz e validar a exportação de vídeo final com FFprobe.
