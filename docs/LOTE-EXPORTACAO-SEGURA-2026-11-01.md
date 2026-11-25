# Exportação segura —01/11/2026

Baseline730347d83eef5745cd15dbae94a1e7f0590c9d9aa94589e9e5dd11a13ad1bfcf preservado. Anterior goal turn: progresso, scopes instalados/verificados. Objetivo completo ativo.

Defeitos: start_render conferia somente disco da raiz; teste com capacidade insuficiente somente no destino enfileirou indevidamente. Worker escolhia nome antes do render e os.replace apagava arquivo concorrente. negative-worker-r2 reproduziu no worker real com FFmpeg; negative-r1 primeiro caso só demonstra helper ausente e segundo prova capacidade. negative-worker-r1 é erro de import do harness, não produto. Conservar todos.

Agora conferência mínima512MB no destino e raiz antes da fila e ao iniciar. Não é reserva nem estimativa do tamanho CRF; falta de espaço posterior continua erro recuperável. Publicação Windows rename atômico sem substituir (inclusive volumes sem hard links); POSIX link exclusivo/unlink. Retry de colisão escolhe sufixo; preview mantém replace para seu cache. Nomes existentes inclusive symlinks quebrados contam ocupados. Falha EACCES/ENOSPC não publica parcial, preserva existentes e limpa somente trabalho privado. FFmpeg ENOSPC explícito informa causa; outros erros mantêm detalhes.

10 focados: oito novos (worker com colisão real, concorrência de dois publishers, capacity antes da fila, três falhas no worker, falha de publicação e nome existente) mais duas regressões de recusa de pasta/cancelamento FFmpeg real. focused-r1 sete passou; focused-r2 dez passou. Próximo congelar/pacote/checkpoint curto próprio; não integral/afetados amplos/stress/corpus. Nenhuma tela/entrada nativa/microfone/som ou ACL alterada. Não declarar todoF13.04/editor completo por esses casos.
