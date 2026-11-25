# Conversão integrada — 27/09/2026

Estado: implantado em 27/09/2026 às 23:26 (Brasília), após testes e validação nativa.

Principal: `D:\Pemara_editor\PemaraVideoStudio.exe`, SHA-256
`E401A2BDA9F879D2C469B5FFE3E0476E7F3A267887C7D85B570A2DE7AA766149`.
Backup: `artifacts/conversao_integrada_20260927/PemaraVideoStudio.anterior.exe`,
SHA-256 `7CDA2FAC797C67F398576A6D42FAFC2FB71EF8F7F460A00409CDBC7D4AD4429A`.

## O que mudou

- Biblioteca registra todas as faixas de áudio: idioma, título, codec e canais.
- Inspetor permite escolher a faixa por clipe. Projetos antigos têm a ação
  **Identificar faixas de áudio**, executada em segundo plano, sem recópia.
- A escolha é persistida, validada e acompanha divisão, desfazer/refazer,
  prévia composta, exportação e transcrição da timeline.
- O áudio desvinculado de um vídeo deixa de entrar na transcrição da timeline.
- O silêncio inicial de uma faixa atrasada é preservado. Cada trecho de áudio
  recebe a duração do clipe antes de velocidade/efeitos; áudio curto não antecipa
  os clipes seguintes na concatenação. Versões de cache foram incrementadas.
- Exportar oferece **TV box leve**: MP4, 854×480, FPS do projeto limitado a 30,
  H.264 Constrained Baseline nível 3.1, yuv420p, CRF 25, preset fast, VBV
  1.200 kb/s, AAC-LC estéreo 48 kHz/128 kb/s. Essas restrições prevalecem sobre
  as opções comuns enquanto o perfil estiver marcado.
- O painel de cor agora expõe a conversão existente no núcleo. Para material
  HDR PQ, escolher **HDR PQ → SDR (Rec.709)**. A conversão é da sequência
  inteira e aparece tanto na prévia quanto na exportação; não é detecção
  automática por clipe nem tratamento seletivo de uma sequência HDR/SDR mista.

## Como usar

1. Importar o vídeo e colocá-lo na timeline.
2. Selecionar o clipe e, no inspetor, escolher a faixa `por`. Se as faixas ainda
   não aparecerem, usar **Identificar faixas de áudio**.
3. Se a fonte for HDR PQ, escolher a conversão HDR→SDR no painel de cor.
4. Abrir Exportar, marcar **TV box leve**, escolher CPU/NVIDIA e destino.
5. Exportar. O áudio faz parte do próprio arquivo produzido pelo editor.

A escolha de faixa pertence ao clipe. O monitor de fonte e ferramentas que
operam diretamente sobre o arquivo da biblioteca continuam com seu próprio
fluxo de áudio; não representam a escolha feita na timeline.

## Evidências já obtidas

`artifacts/conversao_integrada_20260927/` contém plano revisto pelo Jev, logs e
resultados. Jev foi usado apenas pelo agente, com credencial privada no ambiente
do processo; não foi configurado no produto.

- MKV sintético com inglês 440 Hz e português 880 Hz: conteúdo confirmado na
  prévia, exportação e WAV de preparação da transcrição; cache invalidado.
- Seleção inválida recusada sem alterar o projeto; split, undo/redo e reabertura
  preservam a escolha. Descoberta de faixas em ativo antigo validada.
- Faixa com 1 s de atraso: teste falhou antes da correção e passou depois;
  silêncio e áudio também verificados após corte de 0,5 s.
- ExportController real gerou o perfil TV box mesmo recebendo opções comuns
  incompatíveis. FFprobe confirmou codecs, perfil, nível, resolução e canais;
  decode integral sem erro.
- Amostra de 15 s do filme real HEVC HDR PQ/BT.2020, áudio português E-AC-3:
  exportada pelo controlador em CPU e NVENC. Saídas Rec.709/yuv420p, 854×480,
  ~23,976 FPS, AAC estéreo. Correlação de áudio com a fonte: 0,99776. Nenhuma
  etapa externa de finalização de áudio ou remux da saída.

Seis verificações antigas de cache exigiam `atrim` como primeiro filtro. Foram
atualizadas para conferir a entrada e o tempo de corte, mantendo comparação
exata de quadros e amostras decodificadas. A prova de migração de cache também
foi atualizada para a versão 6.

O gate revelou uma corrida do player: um quadro de 0,04 s, ainda na fila,
concluía uma busca por 3,96 s. Outra ocorrência mostrou relógio em 1,2 s após
pedido de 0,8 s. A validação nativa também encontrou imagem antiga ao voltar:
o caminho Windows com barras invertidas era comparado como string ao caminho
normalizado pelo Qt, e isso recarregava a mesma URL. A comparação agora usa
QUrl, preserva a última busca durante o carregamento e busca mantendo a pausa.
O transporte pendente é aplicado após o sinal LoadedMedia, evitando reentrada
no backend Qt. O preroll só termina com quadro próximo do pedido atual.
Os testes incluem avanço, retorno, início e pedidos durante o carregamento.
88 testes de player, prévia e dependências passaram após a correção final.
Gate final: **2.283 aprovados, 1 ignorado, zero falhas/erros**, 854,9 s.
O teste ignorado é tradução inglês→português via Ollama, sem o modelo Qwen
disponível para ele. Compilação, Ruff dos módulos novos/player e conferência do
bundle passaram. Manifesto de 166 fontes e hash do executável conferidos antes
da promoção; janela de QA fechada.

Na primeira candidata empacotada, validação pela janela: escolha POR,
undo/redo, exportação TV box com tom final de 880 Hz, reabertura com escolha
persistida, seletor HDR→SDR, cancelamento de prévia/exportação e logs limpos.
O cancelamento não publicou MP4 final. A candidata final também foi validada
na janela: avanço/retorno/início mostram os quadros correspondentes, reprodução
termina em 12 s conservando o último quadro e a busca após o fim funciona.
Nova exportação pela janela: 12 s, tom de 880 Hz, perfil TV box confirmado por
FFprobe e decode integral sem erro. Idioma POR persistido e visível no inspetor.
Logs finais sem traceback, TypeError, ReferenceError ou binding loop.

A revisão final real com **Jev 1.13.0** avaliou a compatibilidade entre o texto
da entrega e as evidências/limites (noul 0,94) e indicou prévia/cache como próxima
frente. Trata-se de julgamento semântico do agente, não de prova de funcionamento
nem substituto dos testes. Registro: `jev-delivery-review.json`.

## Limites deste lote

Não prova reprodução no aparelho físico de 1 GB, importação real de 60 GB ou
conversão integral do filme pela nova versão. A prova HDR integrada usa amostra
real; os vídeos completos entregues anteriormente continuam preservados.
Também não conclui otimização da prévia, orçamento global de cache, testes de
sessões de muitas horas ou recuperação de falha elétrica.

Nenhum original do usuário foi apagado, nenhum commit foi criado e nenhuma
nova integração Jev foi introduzida no runtime do editor.
