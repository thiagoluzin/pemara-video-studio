"""Divide backend/editor_suite.py em mixins dentro de backend/editor_core/.

Por que mixins: a classe tem 70 metodos e 2984 linhas, mas todos os corpos usam
`self`. Movendo os metodos para mixins e herdando deles, nenhum ponto de chamada
muda e nao existe import circular. A API publica continua identica.

Roda uma vez. Faz snapshot antes e depois para provar que nada se perdeu.
"""

from __future__ import annotations

import ast
import hashlib
import shutil
import sys
from pathlib import Path

BASE = Path(r"D:/Pemara_editor/backend")
SRC = BASE / "editor_suite.py"
PKG = BASE / "editor_core"

GRUPOS = {
    "storage": ("StorageMixin", "Projetos: criar, listar, carregar, salvar, revisao.", [
        "_project_dir", "_project_path", "_load_project", "_check_revision",
        "_save_project", "_decorate_project", "create_project", "list_projects",
        "get_project", "patch_project",
    ]),
    "assets": ("AssetsMixin", "Biblioteca: upload, sondagem com ffprobe, caminho do asset.", [
        "_probe", "_kind_for_suffix", "add_upload", "_asset", "asset_path",
    ]),
    "timeline": ("TimelineMixin", "Clipes e trilhas: inserir, ajustar, remover, reflow.", [
        "_normalize_clip", "_reflow_video", "_timeline_duration",
        "add_clip", "patch_clip", "delete_clip",
    ]),
    "jobs": ("JobsMixin", "Fila de trabalhos: criar, acompanhar, cancelar.", [
        "_job_path", "_mark_interrupted_jobs", "_create_job", "_update_job",
        "get_job", "list_jobs", "cancel_job",
    ]),
    "captions": ("CaptionsMixin", "Legendas automaticas (Faster Whisper em CPU).", [
        "_valid_whisper_model_dir", "_offline_whisper_models",
        "_resolve_offline_whisper_model", "_caption_audio_clips",
        "_prepare_caption_audio", "_transcribe_cpu", "transcribe_short_audio",
        "start_captions", "_captions_worker",
    ]),
    "render": ("RenderMixin", "Render e exportacao com FFmpeg, handoff CapCut.", [
        "_asset_local_path", "_filter_path", "_render_command", "start_render",
        "_render_worker", "export_path", "capcut_local_handoff_path",
        "_ffmpeg_has_encoder", "_ffmpeg_has_filter",
    ]),
    "voice": ("VoiceMixin", "Voz: perfis, SAPI, Chatterbox, ElevenLabs.", [
        "_elevenlabs_provider", "_elevenlabs_capabilities", "_voice_profile_path",
        "list_voice_profiles", "create_voice_profile", "_chatterbox_python",
        "_system_voices", "_comfy_voice_request", "_free_vram_gb",
        "_chatterbox_gpu_status", "_voice_preview_text", "_voice_gpu_error",
        "_voice_reference", "start_voice", "_voice_worker",
    ]),
    "assistant": ("AssistantMixin", "Copiloto: schema, contexto, validacao, aplicacao.", [
        "_ollama_models", "_assistant_schema", "_project_context",
        "_validate_assistant_actions", "_apply_assistant_actions", "assist",
        "apply_assistant_proposal",
    ]),
    "capabilities": ("CapabilitiesMixin", "Vitrine de recursos que a interface consulta.", [
        "capabilities",
    ]),
}

ORDEM = ["storage", "assets", "timeline", "jobs", "captions", "render",
         "voice", "assistant", "capabilities"]


def _module_names(body) -> list:
    """Nomes ligados no escopo do modulo (sem entrar em funcoes/classes)."""
    found = []

    def visit(nodes):
        for node in nodes:
            if isinstance(node, ast.Import):
                for alias in node.names:
                    found.append(alias.asname or alias.name.split(".")[0])
            elif isinstance(node, ast.ImportFrom):
                for alias in node.names:
                    if alias.name == "annotations":
                        continue
                    found.append(alias.asname or alias.name)
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                found.append(node.name)
            elif isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        found.append(target.id)
            elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
                found.append(node.target.id)
            elif isinstance(node, (ast.If, ast.Try, ast.With)):
                visit(node.body)
                visit(getattr(node, "orelse", []))
                visit(getattr(node, "finalbody", []))
                for handler in getattr(node, "handlers", []):
                    visit(handler.body)

    visit(body)
    seen, unique = set(), []
    for name in found:
        if name not in seen:
            seen.add(name)
            unique.append(name)
    return unique


def _seg(lines, node):
    first = node.decorator_list[0].lineno if node.decorator_list else node.lineno
    return "\n".join(lines[first - 1:node.end_lineno])


def main() -> int:
    source = SRC.read_text(encoding="utf-8")
    lines = source.splitlines()
    tree = ast.parse(source)

    suite = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "EditorSuite")
    prefix = "\n".join(lines[:suite.lineno - 1])
    suffix = "\n".join(lines[suite.end_lineno:])
    methods = {n.name: n for n in suite.body
               if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}

    # Snapshot: prova de que nenhum metodo se perdeu ou mudou de corpo.
    antes = {name: hashlib.sha256(_seg(lines, node).encode()).hexdigest()[:12]
             for name, node in methods.items()}
    print(f"metodos encontrados: {len(antes)}")

    mapeados = [m for _, _, members in GRUPOS.values() for m in members]
    faltando = sorted(set(antes) - set(mapeados) - {"__init__"})
    sobrando = sorted(set(mapeados) - set(antes))
    if faltando or sobrando:
        print("ERRO de mapeamento")
        print("  nao mapeados:", faltando)
        print("  inexistentes :", sobrando)
        return 1

    if PKG.exists():
        shutil.rmtree(PKG)
    PKG.mkdir(parents=True)

    # common.py: tudo o que vinha antes da classe.
    indice = next(i for i, n in enumerate(tree.body) if n is suite)
    nomes = _module_names(tree.body[:indice])
    (PKG / "common.py").write_text(
        "# Gerado pela divisao de editor_suite.py -- nao editar a mao sem motivo.\n"
        "# Reune constantes, modelos Pydantic e funcoes auxiliares compartilhadas\n"
        "# pelos mixins de backend/editor_core/.\n\n"
        + prefix
        + "\n\n__all__ = [\n"
        + "".join(f'    "{n}",\n' for n in sorted(nomes))
        + "]\n",
        encoding="utf-8",
    )
    print(f"editor_core/common.py: {len(nomes)} nomes exportados")

    (PKG / "__init__.py").write_text(
        '"""Partes do nucleo do editor, divididas por assunto."""\n',
        encoding="utf-8",
    )

    for chave in ORDEM:
        classe, resumo, membros = GRUPOS[chave]
        corpo = "\n\n".join(_seg(lines, methods[m]) for m in membros)
        (PKG / f"{chave}.py").write_text(
            f'"""{resumo}"""\n\n'
            "from __future__ import annotations\n\n"
            "from .common import *  # noqa: F401,F403\n\n"
            f'__all__ = ["{classe}"]\n\n\n'
            f"class {classe}:\n{corpo}\n",
            encoding="utf-8",
        )
        print(f"editor_core/{chave}.py: {classe} com {len(membros)} metodos")

    # editor_suite.py enxuto: monta a classe e mantem a API antiga.
    bases = ", ".join(GRUPOS[c][0] for c in ORDEM)
    imports = "\n".join(f"from editor_core.{c} import {GRUPOS[c][0]}" for c in ORDEM)
    doc_antigo = ast.get_docstring(tree) or ""
    (SRC).write_text(
        '"""Nucleo do editor: timeline, projetos, render, voz e legendas.\n\n'
        "A implementacao fica dividida em backend/editor_core/, um modulo por\n"
        "assunto. Aqui ficam a classe montada, o construtor e as rotas HTTP.\n"
        "Tudo o que este modulo exportava antes continua exportado.\n"
        '"""\n\n'
        "from __future__ import annotations\n\n"
        "from editor_core.common import *  # noqa: F401,F403\n"
        f"{imports}\n\n\n"
        f"class EditorSuite({bases}):\n"
        f"{_seg(lines, methods['__init__'])}\n\n\n"
        + suffix.lstrip("\n"),
        encoding="utf-8",
    )
    print("editor_suite.py reescrito")

    # Conferencia final: reimporta e compara.
    sys.path.insert(0, str(BASE))
    for nome in list(sys.modules):
        if nome.startswith(("editor_suite", "editor_core")):
            del sys.modules[nome]
    import editor_suite as novo

    import inspect

    depois = {}
    for nome in antes:
        funcao = getattr(novo.EditorSuite, nome, None)
        if funcao is None:
            print(f"  PERDIDO: {nome}")
            return 1
        depois[nome] = hashlib.sha256(
            inspect.getsource(funcao).strip().encode()
        ).hexdigest()[:12]
    antes = {n: hashlib.sha256(_seg(lines, methods[n]).strip().encode()).hexdigest()[:12]
             for n in antes}

    divergentes = [n for n in antes if antes[n] != depois[n]]
    print()
    if divergentes:
        print(f"ATENCAO: {len(divergentes)} metodos com hash diferente:")
        for nome in divergentes[:10]:
            print(f"  {nome}: {antes[nome]} -> {depois[nome]}")
        return 1
    print(f"OK: os {len(antes)} metodos estao identicos apos a divisao")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
