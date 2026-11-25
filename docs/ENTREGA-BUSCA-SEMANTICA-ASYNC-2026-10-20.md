# Busca semântica responsiva e recuperação — 20/10/2026

Executável atualizado e instalado em `D:\Pemara_editor\PemaraVideoStudio.exe`.
SHA-256 `686676000c1035579b6d1e21b3833abb6b575729390d6a605ff217d65d76cbdd`, 205.633.120 bytes. [Recibo](reports/ENTREGA-BUSCA-SEMANTICA-ASYNC-2026-10-20.json).
Backup do EXE anterior e das quatro configurações: `artifacts/release_20261020-semantica-async/root_before/`.

## Correções

- Resultados literais publicados antes da inferência; expansão executada em worker separado, com retorno por sinal Qt na thread da interface.
- Indicador e cancelamento de busca. Um worker por controlador, mantendo somente a consulta mais recente na fila.
- Consulta, projeto, revisão, cancelamento, cenas parecidas e encerramento protegem a publicação contra respostas antigas.
- Falha de transporte/JSON não entra no cache de sucesso: repetir a mesma consulta tenta novamente. Expansões válidas continuam reutilizáveis.

## Verificação mínima

33 testes passaram: busca semântica, regressão das 500 cenas, slots e compilação QML. Eventos Qt continuaram sendo processados com uma inferência deliberadamente bloqueada; mudança de consulta/projeto/revisão, cancelamento e encerramento impediram retorno antigo. Transporte simulado falhou, recuperou e a mesma consulta teve nova tentativa; sucesso posterior foi reutilizado. JUnit em `artifacts/semantic_async_fix_tests.xml`.

458 arquivos congelados, Ruff/compilação aprovados; bundle conferido por igualdade de código e QML. Build, bundle, jornada e instalação têm recibos próprios em `artifacts/release_20261020-semantica-async/`.

No EXE instalado, a consulta real ao modelo local foi despachada em 0.0061 s, e o timer Qt disparou 154 vezes durante a espera. A paráfrase encontrou a cena em 10 s. Busca e abertura da cena 590 em índice de 600 cenas passaram. Exportação H.264/AAC 854×480, 60 quadros/2 s, FFprobe e decode completo passaram. Logs da jornada sem erro no caminho da busca.

## Limites

Sem tela, microfone, áudio reproduzido, suíte ampla ou homologação física. Cancelar invalida a publicação e limpa a consulta pendente; a requisição HTTP já iniciada pode continuar até responder ou atingir seu timeout. Uma consulta nova pode aguardar essa requisição, com a interface livre e resultados literais disponíveis. Qualidade ampla das paráfrases continua limitada pelas evidências já declaradas.
