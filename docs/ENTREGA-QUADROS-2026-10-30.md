# Navegação por quadros — 30/10/2026

EXE instalado SHA-256 `909be1c6919cca41b973bed78056c665a3043017ebcb73b080456a0c322b488c`, 205758724 bytes.
[Recibo](reports/ENTREGA-QUADROS-2026-10-30.json).
Base completa: `entrega/PemaraVideoStudio-2026-10-30-quadros`.
Backup: `artifacts/release_frame-navigation-20261030-r1/root_before`.

Dois defeitos foram reproduzidos. Passos de um/dez quadros durante reprodução mantinham o transporte em movimento. Após busca livre, a navegação partia do quadro arredondado mais próximo, embora o decoder exibisse o quadro que contém o tempo; assim podia saltar um quadro ou voltar para o mesmo. Um passo zero também encaixava o cursor sem pedido.

O despacho QML agora pausa antes de mover. Playhead.frame usa o índice do quadro exibido (piso), mantendo o encaixe explícito por arredondamento quando solicitado. Passo zero é uma operação sem efeito. Trinta casos matemáticos a 24/25/29,97/30/59,94/60 fps e os negativos originais estão preservados.

53 casos únicos focados passaram, sem skips/falhas/erros: os quatro passos em avanço/reverso, Playhead, limites, teclado, paleta, texto, diálogo e saída destacada. A jornada no EXE captura PTS no sink efetivo: oito combinações de direção/passo e mais teclado/paleta, todos correspondendo ao quadro pedido em menos de 1 ms de tolerância, com transporte pausado, tempo do player/timeline alinhado e histórico intacto. Prévia/export retidas: H.264/AAC, 60 quadros/2 s, export 854×480, FFprobe e decode completos. Saída privada de áudio em zero.

Compilação/Ruff, 480 fontes congeladas, bundle CodeType/QML e EXE iguais aos bytes instalados. Backup verificado, quatro configurações preservadas. Sem suíte ampla/corpus, tela, microfone ou som. F04.05 avança parcialmente; menus, outras ferramentas e contextos continuam sem aprovação por este lote. Aceite físico/auditivo e o contrato completo permanecem abertos.
