# Atualização do monitor Fonte — 03/10/2026

**Checkpoint posterior de 03/10 — atualização do Fonte:** religar mídia e alternar proxy agora atualizam o decoder independente do Fonte com URL codificada, preservam a posição e os In/Out válidos e mantêm reprodução pausada. Fonte removida fecha o decoder; duração menor limpa marcas inválidas; troca de projeto cancela restauração pendente; mídia indisponível informa religação. Metadados/favoritos e religação recusada não reiniciam a fonte. **43 direcionados e 137 afetados com lentos aprovados**, zero falhas/erros/ignorados; oito novos cenários com Qt/FFmpeg reais. 405 fontes congelados, três diferenças do transporte V3. Baseline que mantinha o arquivo antigo preservado. Investigação adicional comprovou dois defeitos na substituição de proxy (mesmo caminho e perda da cópia válida após arquivo corrompido); reparo em nova árvore privada, ainda sem aprovação de lote/pacote. Raiz/EXE principal preservados; janela Windows, integração/promoção e editor completo pendentes. [Provas](LOTE-FONTE-ORIGEM-2026-10-03.md).

## Defeito e correção

O MediaPlayer próprio do SourceMonitor não seguia a geração registrada por religação. O teste externo contra transporte V3 mostrou que a operação terminou com progresso 100 e arquivo novo, enquanto o Fonte ainda lia Zebra.mkv. A conexão assetsChanged compara a URL efetiva e recarrega apenas quando ela muda. URLs atribuídas ao player conservam a codificação de acentos, espaços, # e %.

A restauração aguarda loaded/duration por Qt.callLater: o callback imediato de status consultava a binding loaded antes de sua atualização. Executar diretamente no callback da binding restaurou a posição, mas produziu aviso de loop; a forma diferida passou sem avisos QML. Arquivo/asset/projeto são conferidos antes de aplicar uma posição pendente; Stop, outra fonte, erro e troca de projeto descartam essa restauração. Uma troca de arquivo pausa a reprodução.

## Validação e limites

Oito cenários reais: religação com marcas/seek, favoritos/undo sem reload, attach/toggle/detach de proxy, origem reduzida com marcas inválidas, remoção/undo, arquivo corrompido recusado, projeto trocado durante recarga e mídia movida antes da seleção com recuperação por religação. Windows bloqueou a tentativa inicial de renomear a mídia decodificada (WinError 32); a fixture correta move um arquivo privado ainda não aberto. O relatório dessa tentativa foi mantido. Nenhum arquivo do usuário foi movido/apagado.

- [Baseline do arquivo antigo](reports/FONTE-RELIGACAO-BASELINE-2026-10-03.xml).
- [405 fontes congelados](reports/FONTE-ORIGEM-FONTES-ESTADO-2026-10-03.json).
- [43 direcionados](reports/FONTE-ORIGEM-DIRECTED-ESTADO-2026-10-03.json).
- [137 afetados com lentos](reports/FONTE-ORIGEM-AFFECTED-ESTADO-2026-10-03.json).
- [Dois defeitos de proxy, baseline separado](reports/PROXY-TROCA-BASELINE-2026-10-03.xml).

Ruff/compilação passaram. Esta revisão não tem integral/pacote próprios; serão combinados na revisão final do lote de proxy. Seleção de stream de áudio no Fonte, transporte exato por quadro/reverse, áudio vinculado, duração editável da imagem e Multicam continuam pendentes. Controle nativo continua interrompido após Esc; não houve entrada de Computer Use. F02/F03 amplos e editor completo permanecem abertos.
