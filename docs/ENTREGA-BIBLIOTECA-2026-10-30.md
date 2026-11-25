# Biblioteca utilizável na janela mínima — 30/10/2026

EXE instalado: `D:\Pemara_editor\PemaraVideoStudio.exe`, SHA-256 `abfa7922e50232bf10fbd7607840b54cf4bb15aa31f02a5287bd787940031193`, 205728292 bytes. [Recibo](reports/ENTREGA-BIBLIOTECA-2026-10-30.json). Base completa em `entrega/PemaraVideoStudio-2026-10-30`; modelos continuam no complemento de 26/10. Backup anterior verificado em `artifacts/release_library-fit-20261030-r2/root_before`.

## Correção e alcance

Reproduzida a falha histórica da biblioteca em 1000×720: o mínimo de 80 px era aplicado à área externa e suas margens de 6 px deixavam apenas 68 px para a lista. O mínimo agora soma as margens; o viewport útil tem 80×248 px e os controles de busca, ordenação, filtro e criação/exclusão de pastas permanecem dentro do painel. Não se aumentou o tamanho mínimo da janela nem se ocultaram controles para obter aprovação.

F02.03 foi exercitado por caminhos reais: criar/mover/renomear/reabrir/excluir pastas; busca/ordenação e adição do asset filtrado correto; favorito pelo botão; cancelar/confirmar remoção sem perder mídia, seleção ou cursor; dependência em sequência inativa informada e aberta pelo botão. Destaque/reencaixe e foco de texto também passaram. São oito casos únicos aprovados, incluindo o teste específico do retorno JSON de falha da jornada; rodadas repetidas não são somadas. Uma rodada com dois observadores reprovados contém um terceiro caso aprovado e é preservada como rodada parcial, não como gate verde.

Os observadores de remoção foram corrigidos: uma ListView virtual não precisa criar o botão de um asset fora do viewport. O teste agora rola até o índice atual e solicita layout antes de localizar/clicar no botão. A correção desses dois ensaios não alterou o código de produção.

## Prova no executável

474 fontes congelados, 418 Python compilados e Ruff aprovado. Bundle comparado aos fontes por CodeType e textos QML/JS. A jornada do EXE final confirmou o viewport na janela 1000×720, cinco controles dentro dos limites, edição de volume, uma ação por gesto, undo/redo, reabertura independente, prévia e exportação H.264/AAC 854×480/30 fps/90 quadros/três segundos. FFprobe, decode integral e níveis PCM da prévia/exportação passaram. Arquivos retidos e hashes conferidos no fechamento.

A primeira candidata privada falhou ao importar QtTest, excluído da distribuição. Sua árvore própria foi encerrada após o traceback; não foi promovida. A jornada final processa eventos QtCore, sem QtTest. Seu wrapper captura falhas Python de inicialização e retorna JSON/exit 1, evitando propagá-las ao tratamento gráfico do bootloader; o caso de regressão passou. O negativo inicial permanece intacto.

Instalação nativa somente do EXE, após backup e conferência dos bytes; os quatro JSONs de runtime permaneceram iguais. Nenhum processo do usuário foi encerrado. O pacote base novo reutiliza FFmpeg/FFprobe e instalador idênticos aos da entrega de 26/10: hashes conferidos, sem nova bateria de instalador, IA ou voz. O EXE instalado é exatamente o da jornada aprovada.

## Limites e objetivo

F02.03 pode ser reconciliado como entregue tecnicamente neste alcance. Não é aprovação de todos os fluxos, monitores, DPI, qualidade de voz/IA ou do editor completo. Sem suíte integral/afetados amplos/corpus, tela controlada, microfone ou reprodução audível. A primeira exceção privada pertence ao negativo descrito; não se afirma que nenhum diálogo do bootloader poderia ter surgido antes de encerrar aquela árvore.

O objetivo completo permanece ativo. A lista consolidada continua distinguindo implementação ausente, evidência ausente e aceite humano; este lote não altera critérios não cobertos por suas provas.
