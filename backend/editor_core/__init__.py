"""Partes do nucleo do editor, divididas por assunto.

Cada modulo traz um mixin. `EditorSuite`, em backend/editor_suite.py, herda
todos eles e continua sendo a unica classe que o resto do sistema conhece.
Todos os metodos usam `self`, entao a divisao nao mudou nenhum ponto de
chamada -- so o lugar onde o codigo mora.

    common.py        constantes, modelos Pydantic e funcoes auxiliares
    storage.py       projetos: criar, carregar, salvar, revisao
    assets.py        upload e sondagem com ffprobe
    timeline.py      clipes e trilhas
    jobs.py          fila de trabalhos
    captions.py      legendas automaticas (Whisper em CPU)
    render.py        render e exportacao com FFmpeg
    voice.py         voz: SAPI, Chatterbox, ElevenLabs
    assistant.py     copiloto
    capabilities.py  vitrine de recursos

Regra ao mexer: um metodo mora em um unico mixin. Se precisar de algo de outro
assunto, chame o metodo do outro mixin por `self` -- e o mesmo objeto.
"""
