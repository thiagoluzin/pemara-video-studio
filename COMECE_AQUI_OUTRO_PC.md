# Transferência do Pemara — 12/11/2026

**Atualização de 17/11/2026:** a pedido do usuário, foram removidos builds, distribuições antigas, ambientes duplicados e mídias geradas/importadas para ensaios históricos. O recibo é `artifacts/cleanup/20261117/result.json`; o manifesto foi atualizado. O total anterior de 279 GiB ficou obsoleto. Código atual, dados ativos, modelos em uso, originais e última entrega foram preservados. Relatórios históricos podem citar arquivos de QA que foram descartados; não tente recriá-los para conferir a transferência.

**Copie a pasta real inteira `D:\Pemara_editor`, incluindo pastas ocultas.** A pasta `D:\Perfil_PEMARA\Documents\ChatGPT\Pemara_editor` não é o checkout de trabalho. Não transfira apenas o EXE, o Git ou a distribuição: há fontes não commitados, modelos, projetos e evidências fora deles.

O material de continuidade fica em `TRANSFERENCIA_2026-11-12/`. É privado: inclui projetos, perfil do aplicativo e configurações do usuário. Não publique esse material em repositório público. Credenciais globais do Codex/TypeSafe não foram incluídas.

## Antes de copiar

1. Feche o editor e os processos de renderização/voz de sua sessão para não copiar projetos em gravação. O preparador não encerra processos humanos.
2. Copie **toda esta pasta**, sem apagar nada no computador antigo. Inclua `.git`, `.agents`, `.pvs-releases`, `dados`, `artifacts`, `entrega`, `bin`, `voice_workers` e `TRANSFERENCIA_2026-11-12`.
3. Prefira manter `D:\Pemara_editor` no computador novo. Outro caminho é possível, mas exige revisar as referências absolutas documentadas. Não basta renomear a pasta.
4. Não apague a cópia antiga antes de conferir a transferência e abrir seus projetos no destino.

Exemplo de cópia no PowerShell, alterando apenas o destino para seu disco de transporte:

```powershell
robocopy 'D:\Pemara_editor' 'E:\Pemara_editor' /E /COPY:DAT /DCOPY:DAT /R:2 /W:2 /XJ
if ($LASTEXITCODE -ge 8) { throw 'A cópia falhou; confira o relatório do robocopy.' }
```

Não use `/MIR`, `/PURGE` ou `/MOVE`. `/XJ` evita seguir junções; os recursos externos conhecidos foram copiados como arquivos reais pelo preparador. Consulte `externos.json` e `caminhos-absolutos.json` para os recursos e referências encontrados; caminhos ausentes na origem não podem ser recuperados pela transferência.

## Entregue isto à próxima IA

> Estou continuando o Pemara Video Studio em outro computador. Leia COMECE_AQUI_OUTRO_PC.md, AGENTS.md e a skill .agents/skills/pemara-editor-delivery/SKILL.md, nesta ordem. Consulte TRANSFERENCIA_2026-11-12/CONTINUIDADE_IA.md. Primeiro confira a transferência e adapte somente o ambiente, preservando projetos, WIP, configurações, negativos e backups. O fluxo principal de cortes em sobreposições/transições foi entregue; o editor inteiro e a matriz F04.06 continuam incompletos. Não recomece pelo encapsulamento integral do Programa. Não faça reset/clean nem use contagens antigas como prova. Não execute inferência, testes amplos ou nova instalação de release para simplesmente conferir a cópia. Depois da conferência, apresente as pendências reais e prossiga conforme minha orientação.

## No computador novo

1. Leia `TRANSFERENCIA_2026-11-12/CONTINUIDADE_IA.md` para o estado e o mapa técnico.
2. Com Python disponível, na raiz copiada execute `python tools/transferencia_pc.py conferir`. Esse comando só lê os arquivos e grava o relatório de conferência, sem abrir o editor, alterar configurações ou carregar modelos. O Python do `.venv` copiado pode não iniciar, pois depende de uma instalação do computador antigo. Use Python 3.11 ou mais recente para a conferência.
3. Restaure o conteúdo de `TRANSFERENCIA_2026-11-12/externos/perfil-exe` em `%APPDATA%\PemaraVideoStudio` do novo usuário. Faça backup de qualquer perfil já existente antes. O EXE usa esse perfil por padrão; os fontes usam `dados/`. Não misture ambos sem comparar os projetos. Alternativamente, aponte `PVS_DATA_DIR` para uma **cópia de trabalho** desse perfil restaurado (raiz que contém `editor_suite` e `config.json`).
4. Restaure o cache `externos/huggingface-hub` no cache Hugging Face do novo usuário, ou configure `HUGGINGFACE_HUB_CACHE` para essa pasta. Foram copiados modelos, sem tokens de autenticação do Hugging Face.
5. Use `externos.json` para identificar as bases Python 3.13 (desenvolvimento) e 3.12 (voz) copiadas. Os venvs Windows conservam caminhos do usuário antigo: reinstale/reconstitua as bases e recrie os ambientes em pastas novas quando necessário; não presuma que basta copiar `.venv`. Preserve os ambientes antigos até validar os novos. Os inventários de pacotes estão no pacote. As bases copiadas são recuperação auxiliar, não instaladores universais.
   O Node encontrado neste computador também acompanha o pacote em `externos/node/node.exe`, com versão em `ambiente-node.json`; configure seu PATH se for usar a integração OFM. Isso não inicia automaticamente o serviço.
6. Para desenvolvimento, consulte `requirements.txt`, `packaging/requirements-desktop.txt`, `requirements-dev.txt` e `requirements-observados-dev.txt`. O último registra versões observadas, sem prometer compatibilidade com outro SO/GPU. Voz tem inventário separado `ambiente-voz.json`; não substitua seu ambiente pelo de desenvolvimento. Windows x64 é o destino previsto; Linux/macOS exigem outra migração.
7. Examine `caminhos-absolutos.json`. Os quatro `*runtime.json` têm valores **e chaves** com caminhos absolutos. Projetos, mídias e relatórios de validação também podem apontar para a raiz/usuário antigos. Faça backup antes de adaptar configurações/projetos ativos; não faça substituição global em código, binários, provas ou recibos históricos. Hashes de conteúdo não devem ser recalculados para esconder divergências. Recibos antigos podem exigir adaptação explícita/revalidação de prontidão.
8. A configuração local referencia um modelo Gemma em `C:\ARMS_Models\...`; ele não foi encontrado na origem consultada. O servidor local `127.0.0.1:8080` é um serviço separado, não acompanha o EXE. Reconfigure o provedor conforme os recursos disponíveis. Não anuncie IA/voz pronta só porque os arquivos existem. Ollama, Node/OFM, GPU e drivers devem ser avaliados no destino, sem instalação automática indiscriminada.
   Mídias referenciadas fora do projeto, quando disponíveis, foram copiadas para `externos/midias`; o mapa `midias-externas.json` relaciona cada origem ao arquivo preservado. Religue-as explicitamente no editor ou restaure seu caminho. Uma mídia já ausente na origem permanece registrada como ausente; não foi fabricada uma substituta.
9. Depois da conferência, abra `ABRIR_PEMARA.bat` ou o EXE. Evite `INICIAR.bat`: ele inicia o servidor web legado. Não use `BUILD_RAIZ.bat` para conferir a cópia.

O manifesto compara tamanho dos arquivos inventariados e SHA256 onde indicado. Evidências históricas grandes têm conferência de tamanho, não hash integral. Caches Python/pytest/ruff foram omitidos do inventário; a cópia completa pode contê-los. Qualquer edição após o snapshot pode causar divergência legítima: registre-a antes de atualizar o manifesto.
