# Cache reutilizável configurável — 27/09/2026

Continuação do plano F05. O limite fixo dos trechos da prévia passou a ser uma
preferência persistente, acessível em **Configurações → Cache de prévia**.

## Comportamento

- Limite de 0 a 65.536 MiB, padrão 2.048 MiB, aplicado por projeto após cada
  composição. A preferência é comum aos projetos do mesmo perfil de dados.
- Zero descarta os trechos depois da composição, preservando o MP4 pronto.
- A limpeza atua somente em NUT, M4A e metadados JSON da pasta de segmentos
  do projeto aberto. Originais, exportações e a prévia pronta não são alvos.
- O diálogo mostra o uso atual e informa explicitamente que prévias prontas
  e temporários de renderização não entram no orçamento. O pico durante a
  composição pode ultrapassar o limite; não é uma reserva rígida de disco.
- Um lock por projeto serializa o acesso dos renders aos segmentos. A
  manutenção recusa limpar enquanto esse cache está em uso, inclusive por
  um render substituído que ainda esteja encerrando. Outros projetos podem
  continuar renderizando.
- Falhas de exclusão são apresentadas ao usuário; preferências inválidas
  recuperam o padrão. Diretórios redirecionados por links são rejeitados na
  manutenção. Revisão, edição e histórico do projeto não são alterados.

## Implementação

`backend/editor_core/cache_policy.py` concentra persistência, sincronização
e limpeza; `preview_cache.py` consulta o orçamento nos caminhos de composição
nova e reutilização integral. `CacheController`, acessível por
`ProjectController.cache`, fornece os controles do `Settings.qml`.

## Validação

Evidências em `artifacts/cache_config_20260927/`:

- Compilação Python e Ruff dos novos módulos passaram.
- Primeiro loop afetado passou em 50,9 s, incluindo a janela QML real.
- Casos cobrem persistência, recuperação de configuração inválida, exclusão
  limitada, arquivo bloqueado, concorrência e rejeição de redirecionamento.
- Teste QML aciona os sinais dos botões reais, verifica persistência ao reabrir
  o diálogo, mensagem de cache ocupado e limpeza posterior sem avisos QML.
- Prévia real de 12 s/428×240 com legenda foi gerada e passou FFprobe e
  decodificação integral com `-xerror`; detalhes em `preview_ffprobe.json`.

- O gate afetado ampliado executou 218 testes: 217 passaram e um revelou uma
  corrida na espera de callbacks do teste de seek. A imagem chegava antes da
  lista de timestamps ser preenchida. A espera foi corrigida sem relaxar a
  tolerância de posição/tempo; os 141 testes da repetição serial passaram em
  322,7 s. A suíte completa passou: **2.151 testes aprovados, 1 ignorado,
  zero falhas**, em **825,0 s**. Permanecem apenas avisos de depreciação das
  dependências Starlette/httpx/anyio.
- PyInstaller concluiu; o conferidor verificou os módulos novos, os QML e os
  símbolos `saveBudget`/`clearPreviewCache` dentro do executável candidato.
- Checkpoint do executável passou: importar, timeline, split, volume, reabrir,
  exportar e reproduzir.
- Janela nativa da candidata: vídeo avançou de 0,1 a 5,7 e 12 s; legenda visível.
  Configurações sem texto cortado; 4.096 MiB salvos por clique, confirmados no
  JSON e ao reabrir o diálogo. Janela de QA fechada após a conferência.
- Após fechar a janela, a chamada real ao controlador removeu 20 arquivos
  (8.577.095 bytes). O projeto permaneceu idêntico e hashes SHA-256 confirmaram
  a preservação das prévias prontas. `native_validation.json` registra tudo.
- Log nativo sem ERROR/CRITICAL/Traceback. A falha anterior da ferramenta de
  controle ao identificar a janela Python não ocorreu na candidata empacotada.

## Implantação concluída às 14:56

`D:\Pemara_editor\PemaraVideoStudio.exe` atualizado. SHA-256:
`6D97A7202C00A1DEC68B4507C7497EE49C953F3D7863FCB89F515F80D372FAE4`.

Backup imediato em
`artifacts/cache_config_20260927/PemaraVideoStudio.anterior.exe`, SHA-256:
`520915642E73F569426914A346A53B60772572B3D9C33E6F1AE4BEB6ED21CEA3`.

`source_manifest.json` foi reconferido antes da substituição atômica;
`promotion.json` registra hashes, horário e gate. Uma primeira chamada de
`File.Replace` rejeitou a conversão PowerShell de `$null` para string vazia,
sem alterar o principal; a repetição com `NullString.Value` concluiu. Nenhuma
instância de QA ficou aberta. Não houve commit nem descarte de alterações
anteriores do usuário.

## Escopo restante

Orçamento global de todas as prévias/temporários, limpeza das composições prontas,
composição restrita à região alterada, projetos de horas/muitas fontes e demais
marcos do plano continuam pendentes. A importação local acima de 2 GB e a
compressão do filme de 22 GB foram entregues no lote anterior, documentado em
`IMPORTACAO-GRANDE-2026-09-27.md`.
