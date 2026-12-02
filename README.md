# Pemara Video Studio

Editor de vídeo desktop nativo para **Windows (x64)** construído com **Python + PySide6 / Qt Quick (QML) + FFmpeg**, com pipeline completo de edição não-linear, composição aninhada, cor HDR/Wide Gamut e ferramentas locais de legenda, transcrição, áudio e voz.

---

## Principais Recursos (v1.1.0)

- **Timeline & Composições Aninhadas (`F04.06`):** cortes em sobreposições/transições com preservação por faixa, fontes recursivas editáveis, achatamento `mapped` com preservação de `freeze`, efeitos pós-composição, automações, vínculos A/V e histórico `undo`/`redo` compartilhado.
- **Pipeline de Cor `version=3` (`F07.02`):** saída nativa 10-bit HEVC HDR10 PQ (`smpte2084` + metadados SEI Mastering Display / MaxCLL), HLG (`arib-std-b67`), Wide Gamut Rec.2020 10-bit e Display P3 (`smpte432`), compressão perceptual de gamut preservando neutros, alfa gerenciado (`gbrap16le` / `yuva444p16le`), presets de grade com `exposure` calibrado e escopos de luminância HDR/nits.
- **Busca Local por Conteúdo (`F12.03`, `P127`, `P129`):** estado agregado e por mídia (`empty`/`ready`/`partial`/`stale`/`pending`/`unindexed`/`missing`), origem explícita dos resultados, exposição de incerteza e rótulos alternativos em eventos sonoros e módulo de avaliação quantitativa em corpus rotulado.
- **Precisão de Transporte & Exportação (`F05.01`, `F13.06`):** scrub/seek frame-accurate em 7 taxas de FPS (`24000/1001` a `60`), base de tempo A/V unificada e exportações multi-formato (`MP4`/`MKV`/`MOV` SDR e `MP4` HEVC 10-bit HDR10 PQ) verificadas por FFprobe, decode integral e reprodução/seek em player Qt independente.
- **Áudio & Multicam:** mesa de mixagem, curvas de automação por amostra, pilha de efeitos DSP, alinhamento A/V em conversão de voz e monitoramento multicam.
- **Legendas & IA 100% Local:** transcrição offline (`faster-whisper` CPU/int8), edição textual em Programa com atualização da timeline, busca semântica em cenas/frames, diarização e revisão sincronizada.
- **Workspace & Acessibilidade:** docking adaptativo por resolução/DPI com piso lógico por painel, paleta de comandos com atalhos customizáveis e escala de texto.

---

## Download e Instalação (Release `v1.1.0`)

Acesse a página de [**Releases**](../../releases/latest) do repositório para baixar os binários oficiais:

### Opção 1 — Instalador Atômico Completo (Recomendado)
1. Baixe **`PemaraVideoStudio-v1.1.0-win64-instalador.zip`** e confira a integridade em `SHA256SUMS.txt`.
2. Extraia o arquivo `.zip` em uma pasta temporária.
3. Dê duplo-clique em **`INSTALAR.bat`** (ou execute `.\INSTALAR.ps1` no PowerShell).
   - O instalador verifica o hash SHA-256 de cada arquivo via `release.json`, cria backup automático de qualquer versão anterior e instala por padrão em `%LOCALAPPDATA%\Programs\PemaraVideoStudio`.
   - Para escolher outro diretório:
     ```powershell
     .\INSTALAR.ps1 -Destino "C:\Apps\PemaraVideoStudio"
     ```
   - Para reverter para a versão anterior preservada em backup:
     ```powershell
     .\INSTALAR.ps1 -RestaurarRecibo "<caminho-do-receipt.json>"
     ```

### Opção 2 — Executável Único Portátil
- Baixe **`PemaraVideoStudio.exe`** (e mantenha uma pasta `bin/` com `ffmpeg.exe` e `ffprobe.exe` ao lado ou no `PATH` do sistema) para executar diretamente sem instalação.

---

## Executar e Validar a partir dos Fontes (Windows)

```powershell
# 1. Crie e ative um ambiente virtual Python 3.11+
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. Instale dependências de execução e qualidade
pip install -r requirements.txt -r requirements-dev.txt PySide6 numpy

# 3. Abra a interface desktop
python app/main.py

# 4. Rode lint e testes rápidos de UI / núcleo
ruff check .
$env:QT_QPA_PLATFORM = "offscreen"
$env:QT_QUICK_CONTROLS_STYLE = "Fusion"
pytest -q tests/test_slots_declarados.py tests/test_grade_controller.py::test_qml_painel_compila tests/test_release_manager.py tests/test_hdr_pipeline.py
```

---

## Documentação e Estrutura

- `app/` — Entrada desktop (`app/main.py`), bootstrap, paths e instalador atômico (`app/release_manager.py`).
- `backend/` — Núcleo NLE (`backend/editor_core/`), renderização FFmpeg (`render.py`, `render_graph.py`, `color_pipeline.py`) e API local (`server.py`).
- `desktop/` — Controllers Qt/Python (`desktop/controllers/`) e interface Qt Quick (`desktop/qml/`).
- `engines/` e `copilot/` — Motores de mídia/áudio e orquestração assistida.
- `packaging/` — Receitas PyInstaller (`pvs_raiz.spec`) e script base do instalador (`INSTALAR-RELEASE.ps1`).
- `docs/` — Especificações, relatórios técnicos, [organização dos arquivos](docs/ORGANIZACAO-ARQUIVOS.md) e [consolidação contratual](docs/CONCLUSAO-CONSOLIDADA-2026-10-20.md).
