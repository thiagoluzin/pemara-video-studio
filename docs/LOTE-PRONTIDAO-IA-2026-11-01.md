# Prontidão de provedor — 01/11/2026

F11.02: configuração escolhe provedor/modelo; diferenciar catálogo/listagem/resposta JSON real do modelo escolhido. Acrescentar verificação explícita assíncrona no Settings, com pedido mínimo sem projeto/mídia, estados/rejeições claros, segredos omitidos e resultado invalidado ao editar. Não prometer visão/geração de imagem/vídeo/voz por presença em catálogo. Cache da bridge deve ser por contexto de provedor/endereço/credencial, sem aceitar resposta atrasada de outra configuração nem modelos velhos após falha.

Testes mínimos com HTTP privado controlado e QML offscreen, pacote/checkpoint próprio. Não fazer requisição de nuvem com chave real, não tocar configuração real, nenhuma integração TypeSafe/Jev. Listagem/detecção síncronas legadas de SetupWizard/Settings permanecem fora da nova verificação; não declarar esse desempenho resolvido por inferência.


Revisão R2 antes de build: draft-refresh-negative-r1 reproduziu verificação verde mantida quando a lista trocava o modelo no mesmo índice. onModelIdsChanged agora invalida; preservar congelamento R1/17focados como bytes superados, sem build/instalação. A filha R2 exige próprios17 e pacote. R1 do desenvolvimento também mostrou fallback de catálogo escondendo401; model_inventory separa fonte/server estrito e catálogo, mantendo list_models legado como sugestões. old-cache-negative-r1 reproduziu modelos do provedor anterior após falha nos bytes originais, sem rede.
