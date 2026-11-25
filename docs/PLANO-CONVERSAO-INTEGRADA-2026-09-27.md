# Plano de execução — conversão integrada, 27/09/2026

Janela autorizada: até 02:00 de 28/09/2026 (Brasília). Jev será usado somente
pelo agente para avaliar critérios e evidências; credencial apenas no processo
de validação, carregada do arquivo privado indicado em AGENTS.md.

1. **Seleção de áudio no clipe:** metadados de todas as streams, escolha explícita
   no inspetor, persistência, validação de índice e histórico. Manter projetos
   antigos compatíveis e rejeitar escolha inexistente.
2. **Coerência:** exportação, prévia composta e transcrição da timeline usam a
   mesma escolha. Cache invalida quando ela muda. Conferir cortes/split/undo,
   timestamps e eventual diferença de duração entre vídeo e áudio.
3. **Conversão TV Box integrada:** preset verificável de H.264 8 bits + AAC estéreo,
   resolução/FPS compatíveis, seleção de idioma e HDR->SDR pelo pipeline existente.
   Não substituir o editor por scripts externos nem apagar originais.
4. **Provas:** MKV sintético com idiomas/tons distintos e defasagem conhecida;
   comparação objetiva da saída e preparação ASR; amostra real HDR autorizada;
   interface nativa, cancelamento, reabertura e logs. FFprobe e decode integral.
5. **Entrega:** testes afetados rápidos por item, lentos antes de fechar item,
   gate completo por lote, build isolado, conferência do bundle e promoção com
   backup apenas quando a candidata estiver validada. Registrar o que faltar.

Revisão Jev real (`jev-plan-review.json`): priorizou áudio e apontou divergência
entre componentes como risco principal. Esses julgamentos orientam a inspeção;
não substituem execução do app nem testes de mídia.

Pendências posteriores: desempenho da prévia, orçamento global de temporários,
projetos de horas/60 GB e acabamento geral. Não prometer encerrar todo o produto
nesta janela; encerrar o lote com estado recuperável até o horário combinado.
