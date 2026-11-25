# Conversão de fala — investigação documental

Pesquisa independente durante a validação da revisão V7. Não altera os fontes congelados nem instala dependências. TTS local já demonstrado e conversão de fala do vídeo são critérios diferentes; V08 permanece aberto.

O [repositório original Seed-VC](https://github.com/Plachtaa/seed-vc) descreve conversão de voz usando referência curta e está arquivado desde novembro de 2025, com licença declarada GPL-3.0. A documentação oferece modos de fala, canto e conversão de sotaque. Esses resultados publicados não homologam português brasileiro, atuação ou sincronização no editor.

O [código de inferência](https://raw.githubusercontent.com/Plachtaa/seed-vc/main/inference.py) mostra modelos adicionais para conteúdo, identidade e vocoder, além do checkpoint principal. A implantação offline precisa fixar e verificar todos esses arquivos e impedir downloads durante jobs. Ajuste de duração e crossfade de chunks exigem medição independente de amostras, pausas e alinhamento com a fonte.

Os [requisitos publicados](https://raw.githubusercontent.com/Plachtaa/seed-vc/main/requirements.txt) misturam instruções CUDA nightly e versões Torch 2.4/Transformers 4.46.3. Não usar esse arquivo diretamente no runtime OmniVoice já validado para a RTX 5060 Ti. Qualquer ensaio futuro precisa de ambiente separado e prova real de compatibilidade nessa GPU.

Antes de exposição na UI: ensaiar fala brasileira real de pessoas diferentes; separar voz/ambiente quando necessário; conferir conteúdo, duração, pausas, timbre e atuação; demonstrar áudio convertido com vídeo original; implementar publicação atômica e undo/redo sobre os vínculos A/V. Nenhum motor de conversão foi aprovado nesta investigação.

A orientação TypeSafe permanece aplicada: regras de tempo, arquivo, histórico e execução ficam determinísticas. A consulta à documentação atual não adiciona sua API ao projeto nem certifica qualidade de áudio.

## Alternativa examinada: OpenVoice

O [repositório oficial OpenVoice](https://github.com/myshell-ai/OpenVoice) publica V1/V2 sob MIT. A lista de idiomas nativos da V2 contém inglês, espanhol, francês, chinês, japonês e coreano; não demonstra aprovação PT-BR. A alegação de conversão entre idiomas precisa ser ensaiada com fala brasileira antes de habilitar o recurso.

A [API oficial](https://raw.githubusercontent.com/myshell-ai/OpenVoice/main/openvoice/api.py) permite extrair representações de fonte/referência e converter um arquivo de áudio diretamente, com um componente de marcação. Essa rota é distinta da síntese por texto. Inferência da leitura do código: avaliar o áudio completo, seus silêncios e o relógio é necessário; a API sozinha não garante sincronização com cortes e vínculos do editor.

O [setup publicado](https://raw.githubusercontent.com/myshell-ai/OpenVoice/main/setup.py) fixa dependências antigas de NumPy, librosa, ASR e interface. Um ensaio deve isolar essas dependências e verificar arquivos/modelos, sem reinstalar o runtime OmniVoice aprovado. Nenhuma instalação, conversão ou homologação OpenVoice foi feita; essa consulta amplia as opções documentadas de V08.
