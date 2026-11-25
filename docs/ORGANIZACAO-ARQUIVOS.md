# Organização da pasta do editor

Atualizada em 11/10/2026. A limpeza preserva o aplicativo instalado, os dados do usuário e o trabalho de desenvolvimento em andamento.

## Abrir o editor

Use `D:/Pemara_editor/ABRIR_PEMARA.bat` ou `D:/Pemara_editor/PemaraVideoStudio.exe`.

`omnivoice_runtime.json` aponta para o ambiente de voz ativo em `dados/runtime/omnivoice-0.2.1-r2/`. Preserve essa pasta e essa configuração para continuar usando a clonagem local.

`ofm_runtime.json` e `dados/runtime/ofm-7e3a1da5407a/` são necessários à ponte Our Free Model adicionada em 11/10/2026. `dados/ofm/` guarda seu estado próprio após o primeiro uso. Consulte [as integrações de repositórios](APROVEITAMENTO-REPOSITORIOS-2026-10-11.md).

## O que ficou na raiz

| Arquivo ou pasta | Função |
| --- | --- |
| `PemaraVideoStudio.exe`, `ABRIR_PEMARA.bat` | Aplicativo atual e atalho de abertura |
| `dados/` | Projetos, mídias, configurações e ambiente de voz ativo |
| `bin/` | Ferramentas de mídia necessárias ao editor |
| `app/`, `backend/`, `desktop/`, `engines/`, `copilot/` | Código do editor |
| `tests/`, `tools/`, `packaging/`, `.venv/` | Testes, manutenção e recompilação |
| `docs/` | Planos, documentação e relatórios |
| `artifacts/` | Mídias preservadas, backups recentes e evidências |
| `_legado/`, `legacy/` | Código histórico ainda mantido e referências existentes |
| `.git/`, `.githooks/`, `.github/`, `.workbuddy-ai/` | Versionamento, verificações e registros de trabalho |
| Requisitos, configuração, planos e scripts `.bat` | Instalação, desenvolvimento e abertura pelos caminhos existentes |

Os planos da raiz continuam nos caminhos usados pelas ferramentas. As alterações existentes no Git foram preservadas.

## Mídias e backups

- A gravação pessoal está em `artifacts/media/originais/Gravando 2026-09-16 200547.mp4`. A movimentação foi conferida por SHA-256.
- As demais mídias em `artifacts/media/` e os dados em `dados/` foram preservados.
- O backup imediatamente anterior ao executável atual está em `artifacts/repo_review_20261011/before/PemaraVideoStudio.exe`, SHA-256 `1127d8a809cfa4626659c778b233850461a8eefed021372b58a6d26c7ad86660`. O backup precedente de 10/10 permanece em `artifacts/composicao_herdada_20261001/root_before_render_tail_v7_manual_integration_20261010/`.
- As cópias de código antes das alterações recentes e os snapshots usados nas validações continuam em `artifacts/composicao_herdada_20261001/`.
- As amostras de voz aprovadas continuam no perfil privado `native_voice_v5_source_manual_20261010_r1/`, nessa mesma pasta. O relatório `docs/reports/VOICE-SAMPLE-USER-LISTENING-R1-2026-10-10.json` identifica os arquivos.

## O que foi retirado

Foram removidos builds e candidatas antigas, os nove executáveis históricos de setembro em `artifacts/backups/`, temporários de pip e pytest, caches de ferramentas, diretórios de staging e extração, e o ambiente privado antigo de voz já substituído pelo ambiente ativo em `dados/runtime/`.

Os registros úteis desses builds foram compactados em `artifacts/cleanup/20261010/registros-builds-antigos.zip`. Foram conferidas 1.724 entradas do arquivo compacto contra os arquivos originais antes da remoção.

O relatório HTML antigo da raiz passou para `docs/reports/PROGRESSO_PLANO-20260923.html`. Também foram removidos o arquivo de texto vazio e a cobertura de testes antiga.

Relatórios históricos conservam os caminhos usados na data de cada execução; algumas candidatas e ambientes citados neles foram retirados nesta limpeza. O aplicativo atual é o EXE da raiz.

## Registro da limpeza

`artifacts/cleanup/20261010/` reúne inventário, plano, ações executadas, hashes dos arquivos protegidos e resultado das verificações. Os registros `deleted` e `moved` confirmam execução; registros `*-planned` representam apenas intenção.

Resultado: 90 diretórios removidos, totalizando 32.241.077.184 bytes (30,03 GiB), além dos dois arquivos descartáveis da raiz. A conferência final encontrou os 575 arquivos protegidos intactos e manteve todas as alterações existentes de arquivos rastreados pelo Git.

O teste do EXE em perfil isolado passou, incluindo criar, renomear e excluir um projeto. O FFmpeg gerou e decodificou um vídeo com áudio, cujo resultado foi conferido pelo FFprobe. O ambiente ativo de voz respondeu como disponível e seu Python encontrou o SDK dentro da pasta estável. Essas verificações estão em `validation-after.json`.

Em 11/10, a implantação FilmCraft/OFM retirou mais 11 diretórios temporários próprios (3.365.426.828 bytes, cerca de 3,13 GiB), após conferir o EXE atualizado instalado. O recibo é `artifacts/repo_review_20261011/cleanup-final.json`; os backups e runtimes necessários foram preservados.

Esta organização não altera o estado de conclusão das funcionalidades. Consulte [o acompanhamento atual](FINALIZACAO-MANUAL-EDITOR-2026-10-10.md) para o trabalho ainda pendente.
