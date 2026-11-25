# Consulta de timestamps por janelas

Leitor isolado em `artifacts/composicao_herdada_20261001/pts_stage/backend/editor_core/frame_index.py`. Nao esta conectado ao controller, match frame, vistas publicas ou pacote. O reparo de freeze foi aplicado separadamente na raiz; esses gates nao se transferem entre revisoes.

`BoundedFrameProbe` recebe uma janela de ate2s e mantem ate8 entradas de cache. Limites explicitos:2048 quadros,4096 pacotes,1MiB de saida textual,4096 bytes por linha, fila de16 linhas,15s e uma thread de decoder. Prefixo do GOP conta nos limites. Fonte/path/ID/tamanho/mtime determinam a validade; mudanca durante consulta/cancelamento/timeout/erro/limite nao armazena uma resposta parcial. Esses limites se referem aos dados controlados pelo leitor; nao sao medicao de pico de RAM do decoder nem da memoria do TV Box.

Metadata fornece timebase/origem; PTS sao normalizados para o relogio de entrada. Origem explicita divergente falha. O ultimo PTS anterior a borda e conservado separadamente, porque trim arredonda para ticks e pode aceita-lo. A consulta mantem a primeira imagem seguinte a janela, quando disponivel, e distingue EOF observado de corte por limite.

O ensaio com H.264/B-frames reproduziu perda de dois quadros quando o fim era determinado por PTS de pacote. A implementacao encerra depois de observar a imagem seguinte na ordem de apresentacao. O FFprobe8.1 instalado apresentou inconsistencias com `START%` sem fim; agora recebe fim explicito por guarda de pacotes. Chegar na guarda gera erro, nunca EOF ficticio. XML/logs anteriores e traces foram preservados. [Documentacao oficial de intervalos](https://ffmpeg.org/ffprobe.html#Main-options).

Gate serial final: **135 afetados lentos**, zero falhas/erros/ignorados,22,019s. Inclui18 cenarios reais de leitor (CFR/fracionario/VFR/B-frames/origem/cache/cancelamento/limites/mudanca/corrupcao/timeout), matriz de amostras/modelos e fumaca QML/slots. Ruff/compilacao passaram. [Estado/hashes](reports/PTS-JANELA-ESTADO-2026-10-01.json), recorder `artifacts/composicao_herdada_20261001/record_pts_stage.py`. Sessao20255 terminou0;74011 e95383 sao terminais historicas, nao aguardar.

Arquivo real `FF8 Intro - 4K60 ampliado de1440p.mp4`,1.665.023.529bytes: duas janelas em72,005–72,3s e149,8–150,3s,17 e27 PTS correspondentes ao corpus CFR/60. Consultas observaram135 e60 quadros com pre-roll; cerca de4,00 e2,15s. Bytes10137/4922 medem **saida textual do FFprobe**, nao bytes lidos do arquivo ou memoria. [Prova4K](reports/PTS-JANELA-4K-2026-10-01.json). Original preservado. Esse corpus e derivado e tem150,25s; nao prova HDR nativo, arquivo de60GB ou projeto longo.

Jev foi usado exclusivamente pelo agente: delimitacao dos bytes0,94; alinhamento da consulta limitada0,94; conclusao do workflow completo0,03. [Revisao semantica](reports/JEV-PTS-JANELA-2026-10-01.json). Probabilidades nao substituem testes nem autorizam fechamento ou definem percentual de conclusao. Nenhuma chave foi colocada no editor.

Faltam consulta paginada e identidade discreta atraves de todos os niveis/retimings/reversoVFR, mistura/interpolacao, conexao ao controller/UI, gestos completos, corpus amplo, pacote e homologacao fisica. Todos os requisitos do plano completo continuam no escopo.
