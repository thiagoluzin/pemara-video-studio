# Próxima investigação de voz — 02/11/2026

O lote de movimento por quadros foi instalado e distribuído. Provas em `artifacts/nudge_scope_20261102/final-audit.json`; EXE59c15d3b...,713fontes. Não repetir os gates desse lote sem motivo. Objetivo completo continua ativo.

Observação somente de leitura em `artifacts/nudge_scope_20261102/voice-device-observation.json`: WMI expõe Intel UHD Graphics750, aproximadamente32GiB de RAM física e11–12GiB livres naquele momento. O worker OmniVoice configurado exige `torch.cuda.is_available()`, `device_map='cuda:0'` e float16. Seu SHA corresponde à configuração preservada. Esta observação não é aprovação de geração/voz/dispositivo.

O pacote instalado `omnivoice/models/omnivoice.py` usa o dispositivo do modelo e aceita posicionamento do tokenizer; a simples leitura não prova que toda inferência funcione em CPU. Próxima ação segura: conferir a implementação/tokenizer e a capacidade do runtime existente; se compatível, experimentar uma cópia privada do worker com CPU/float32, processo próprio limitado e sem rede. Não alterar o worker/configuração instalados antes de prova real. Não instalar modelos/runtimes/drivers. Não anunciar ready por arquivos ou por remover o assert CUDA.

Se a prova privada for viável: uma amostra curta PT-BR com referência existente autorizada, sem microfone/reprodução audível; validar WAV/duração/ausência de falha e registrar custo/limites. Só então propor suporte explícito CPU nos guards/adaptador/UI, respeitando cancelamento/publicação/hashes do runtime e mínimos focados. Não inferir qualidade auditiva, identidade geral, corpus ou V08 por um WAV válido. Se não for viável, preservar o negativo concreto e continuar os requisitos de software restantes; não declarar editor/voz completos.

TypeSafe consultado apenas como orientação externa; nenhuma API/chave/serviço integrada. Tela/entradas nativas/microfone/som audível/integrais/amplas/corpus/stress continuam proibidos. Trabalho manual em segundo plano fora da agenda permanece autorizado.
