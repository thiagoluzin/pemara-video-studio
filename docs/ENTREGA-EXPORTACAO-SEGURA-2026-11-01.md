# Exportação segura — entrega de01/11/2026

Executável instalado SHA-256 `2e63df5a2be95d5a1009cf5a9e45fdca9e4378c175a84852f74cb20e0a7a7347`, 206369390 bytes. Base `entrega/PemaraVideoStudio-2026-11-01-exportacao-segura`; backup `D:\Pemara_editor\artifacts\release_export-safety-20261101-r1\root_before`. Configurações e originais preservados.

Corrigidos dois defeitos reais: capacidade só era consultada na raiz, mesmo com destino externo, e os.replace podia sobrescrever arquivo concorrente criado durante render. Agora confere reserva mínima512MB na raiz/trabalho e destino antes de enfileirar e ao iniciar. Publicação final Windows rename sem substituir/POSIX link exclusivo, retry com sufixo; não usa teste de existência seguido de replace. Preview continua substituindo somente seu cache. ENOSPC/EACCES informam erro e removem apenas parcial/trabalho próprios; exportações existentes ficam intactas.

10 focados próprios em600fontes/531Python, compilação/Ruff e bundle CodeType/QML passaram. Incluem worker real FFmpeg com arquivo concorrente, dois publicadores concorrentes, capacidade antes da fila e ao iniciar, falhas de permissão/espaço/publicação, limpeza e cancelamento FFmpeg real; nenhum disco da máquina preenchido nem ACL alterada. Próprio EXE checkpoint/export480p/60quadros/2s/H264/AAC/FFprobe/decode passou; não é segunda execução de todos os cenários de falha no EXE.

Negativos conservados: negative-r1 segundo caso enfileirava com destino sem espaço; primeiro só indicava helper ausente. negative-worker-r1 é import incorreto do harness. negative-worker-r2 reproduziu sobrescrita pelo worker real; reparo passou nos focados-r1/r2 e conjunto congelado. Não transferir aprovação para outros bytes.

F13.04 parcial: estes caminhos entregues; matriz completa de fila e demais rotas de exportação ainda não comprovada. Reserva512MB não garante espaço para render longo/CRF, nem reserva volume contra outros programas; falta de espaço durante render continua recuperável. Sem tela/entradas/microfone/som/integral/afetados amplos/corpus/stress. Editor completo e voz permanecem abertos.
