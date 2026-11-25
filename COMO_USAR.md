# Pemara Video Studio — como usar

## Abrir o programa

**Duplo-clique em `PemaraVideoStudio.exe`** (está nesta pasta).

É um arquivo só. Não precisa de pasta ao lado, nem de instalação.
Pode copiar para o Desktop, um pen drive, ou mandar para outra pessoa.

Alternativa: duplo-clique em `ABRIR_PEMARA.bat` (faz o mesmo, com aviso
se o `.exe` não estiver por perto).

> Na **primeira** abertura o programa demora alguns segundos: ele se
> descompacta num temporário. Depois disso abre rápido.

## Tela cheia e saída limpa — candidata de 01/10/2026

Esses controles também estão na candidata `dist_release_candidate_20261001_delegates/PemaraVideoStudio.exe`. O executável principal da raiz ainda é a versão anterior.

Abra um projeto, adicione vídeo à timeline e aguarde a prévia do Programa ficar pronta. Use **F11** ou o botão **Tela cheia** para ampliar na tela do editor. Para outra tela, escolha o destino no seletor do monitor Programa e use **Saída limpa** ou **Shift+F11**.

**Escape**, o mesmo atalho ou duplo clique retornam ao editor. Os atalhos de reprodução continuam disponíveis e podem ser personalizados em **Configurar atalhos**. A saída limpa mostra apenas a imagem final, sem guias ou painéis. O som sai pelo dispositivo de áudio já usado pelo editor; selecionar outra tela não troca esse dispositivo.

A saída exige a prévia pronta da timeline; o monitor Fonte e os demais modos de mídia não usam esse controle nesta candidata. Segundo monitor físico, DPI misto e desconexão real ainda aguardam homologação. O [relatório do lote](docs/LOTE-SAIDA-PROGRAMA-2026-10-01.md) registra os testes e limites.

## Sync Lock e ripple trim — candidata de 01/10/2026

Na candidata `dist_release_candidate_20261001_delegates/PemaraVideoStudio.exe`, o botão **↔** de cada faixa ativa **Sync Lock**. A faixa que você edita sempre participa; as demais acompanham inserções e ripple quando habilitadas e destravadas. O controle começa desligado e é salvo no projeto. Mudo e solo não substituem Sync Lock.

Após clicar no **↔**, **Espaço** alterna o botão focado. Arraste as bordas para aparar e o corpo do clipe para mover. O ganho da faixa aceita arrasto contínuo e uma operação de desfazer restaura o valor anterior. [Validação desta candidata](docs/LOTE-DELEGATES-2026-10-01.md).

**Ripple delete** remove a seleção inteira em uma operação de desfazer. **Fechar vazio** considera a faixa concreta. O fechamento pode ser limitado por conteúdo de uma faixa acompanhante; ele não apaga conteúdo não selecionado para forçar o encaixe. **Extrair trecho** é a operação para retirar conteúdo de um intervalo.

Ative **Ripple trim** na barra da timeline para aparar uma borda e deslocar os clipes seguintes junto com as acompanhantes. Desligue para voltar ao trim comum. O áudio embutido acompanha a janela da imagem; áudio externo depende do controle de sua faixa. Limites de mídia, locks e colisões são informados sem salvar uma edição parcial. Ctrl+Z/Ctrl+Shift+Z desfazem/refazem a operação. [Evidências e limitações](docs/LOTE-SYNC-LOCK-2026-10-01.md).

## Controlar o cache de prévia

Em **Configurações → Cache de prévia**, ajuste o limite dos trechos reutilizáveis
por projeto (padrão: 2.048 MiB). A preferência vale para todos os projetos do
perfil e é aplicada ao terminar cada composição. Use **0** para descartar os
trechos após cada renderização.

**Limpar trechos do projeto** libera esse cache do projeto aberto. Se uma prévia
estiver sendo composta, aguarde o término. Originais, exportações e a prévia
pronta para reprodução são preservados. As prévias prontas e os temporários de
renderização ficam fora desse limite; o uso durante a composição pode ser maior.

## Buscar na biblioteca (e encontrar por paráfrase)

Na **Biblioteca → Busca por conteúdo**, o painel indexa a mídia localmente e depois procura
nela por falas, sons, descrições de cena, texto na imagem e agrupamentos de pessoas.

A busca normal é **literal**: todos os termos escritos precisam aparecer no texto do trecho.
"gravação de amanhã" não acha "Amanhã vamos gravar uma nova história", porque a escrita não
bate palavra por palavra.

Para isso há a caixa **Semântica (paráfrases)**, desligada por padrão. Ligada, o modelo local
(Ollama, o mesmo que descreve as cenas) entende a consulta e devolve termos equivalentes; os
trechos que casam com essa paráfrase aparecem **depois** dos literais, marcados com
"· paráfrase". A busca literal continua valendo e o trecho abre no tempo certo.

Ligar a caixa custa o tempo de uma resposta do modelo (de menos de um segundo a alguns
segundos, conforme a máquina). Sem o modelo local no ar, a busca volta a ser literal e
continua funcionando. Nada da busca sai do computador: o modelo é o local.

Antes de procurar, indexe a biblioteca: **Indexar / retomar** (mantém o que já foi
analisado), **Reconstruir** (refaz do zero). A indexação pode ser pausada e cancelada;
**Limpar órfãos** apaga registros de mídia que já não está na biblioteca, sem tocar na
mídia.

**Mais** amplia a lista de resultados. O botão **Abrir trecho** leva o trecho ao monitor
Fonte, no tempo exato; **Cenas parecidas** compara o trecho com as demais cenas indexadas.

## O que precisa estar no computador

| Item | Obrigatório? | Observação |
|---|---|---|
| Windows 10/11 64 bits | Sim | — |
| FFmpeg e FFprobe no PATH | Sim, para trabalhar com vídeo | Necessários para importar, preparar a prévia e exportar vídeo. Projetos ainda podem ser abertos/configurados sem eles |
| Placa NVIDIA (NVENC) | Não | Acelera o render. Sem ela, renderiza na CPU |

Não precisa de Python instalado. Não precisa de internet.

Para instalar as ferramentas de mídia, obtenha uma distribuição para Windows nos links do [site oficial do FFmpeg](https://ffmpeg.org/download.html) que inclua `ffmpeg.exe` e `ffprobe.exe`. Adicione ao PATH a pasta que contém os dois arquivos e reinicie o editor. Alternativa pelo WinGet: `winget install Gyan.FFmpeg`.

## Onde ficam seus projetos

O programa **não** guarda nada nesta pasta. Seus projetos e mídia ficam em:

```
%APPDATA%\PemaraVideoStudio\
├── editor_suite\
│   ├── projects\    ← seus projetos
│   ├── jobs\        ← fila de render
│   └── voices\      ← vozes geradas
├── config.json
└── logs\            ← pvs.log, render.log, copilot.log
```

Para achar rapidinho: aperte `Win+R` e cole `%APPDATA%\PemaraVideoStudio`.

**Faça backup da pasta `projects\`.** É lá que está seu trabalho.

## Configurar a IA (primeira abertura)

Na primeira vez o programa abre um assistente. **Você não digita nome de
modelo:** o assistente procura sozinho os servidores de IA que já estão
rodando nesta máquina e mostra uma lista para escolher.

Ele sonda as portas onde esses programas costumam aparecer:

| Programa | Porta |
|---|---|
| Ollama | 11434 |
| llama.cpp, KoboldCpp, Hermes | 8080 |
| LM Studio | 1234 |

Se não aparecer nada:

- **Ollama instalado mas sem modelo** — o assistente avisa. Baixe um:
  `ollama pull qwen3:4b`
- **llama.cpp / LM Studio** — abra o programa primeiro (ele é que sobe o
  servidor) e clique em **Procurar de novo**.
- Só quer editar sem IA? Escolha **Sem IA**. Dá para configurar depois em
  **Configurações → Inteligência artificial**.

## Se quiser gerar o .exe de novo

Depois de alterar o código, duplo-clique em **`BUILD_RAIZ.bat`**.

Leva de 5 a 15 minutos. No fim ele já roda um auto-teste e diz se deu certo.
Requer a pasta `.venv` (criada pelo `INSTALAR.bat`).

## Testes rápidos (sem abrir a janela)

O programa é `windowed` (não abre console), então a saída precisa ir
para um arquivo. Abra o Prompt de Comando nesta pasta e rode:

```bat
PemaraVideoStudio.exe --smoke       > saida.txt 2>&1
PemaraVideoStudio.exe --checkpoint  > saida.txt 2>&1
PemaraVideoStudio.exe --check       > saida.txt 2>&1
```

- `--smoke` — cria/renomeia/exclui um projeto. Testa o núcleo.
- `--checkpoint` — importa → monta timeline → exporta um MP4 de verdade.
- `--check` — diagnóstico de hardware e mídia.

Em todos, procure por `"ok": true`.

## Problemas comuns

**Uma janela preta aparece e some.**
Rode o comando pelo Prompt de Comando com `> saida.txt 2>&1` (acima)
para ler o erro.

**"o programa não abre" / nada acontece.**
1. Espere ~30 segundos na primeira abertura: o programa se descompacta
   num temporário antes de mostrar a janela.
2. Veja o log — ele diz o motivo:
   ```
   %APPDATA%\PemaraVideoStudio\logs\pvs.log
   ```
   Procure por linhas com `QML:` (erro ao montar a tela) ou `ERROR`.
3. Antivírus às vezes bloqueia `.exe` recém-gerado. Autorize o arquivo.

**Abre e fecha sozinho, sem mensagem.**
O código de saída `2` significa que a tela não conseguiu carregar.
O motivo exato fica em `pvs.log` (linha `QML:`).

**Importar vídeo falha.**
Confira o FFmpeg: `ffmpeg -version` no Prompt. Se não achar, instale com
`winget install Gyan.FFmpeg` e reabra o programa.

**Detalhes técnicos e histórico de build:** ver `packaging/pvs_raiz.spec`
e `docs/reports/MIGRATION_REPORT.md`. Veja também [Organização dos arquivos](docs/ORGANIZACAO-ARQUIVOS.md) para backups, mídias de validação e relatórios atuais.


## Duplicar um projeto

Abra o projeto e clique em **Duplicar** na barra de projetos. Confira o nome e confirme. A cópia guarda a edição e seus arquivos de mídia em outro projeto; usa espaço de disco e pode ser cancelada pelo botão **Cancelar cópia**. Se o original ou a mídia mudar durante a cópia, o editor pede repetir a operação. Ao terminar, a cópia abre automaticamente. Seu histórico começa na edição copiada; exportações anteriores ficam no original. Renomear atualiza também os recentes, inclusive após reiniciar.
