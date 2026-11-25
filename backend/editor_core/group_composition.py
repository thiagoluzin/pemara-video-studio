"""Composicao hierarquica em um filtergraph e um unico encoder final."""
from __future__ import annotations

import copy
import hashlib
import math
import re
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .common import EditorSuiteError
from .render_graph import (clip_output_duration, clip_chain_timing, continuity_runs,
                           timeline_time_map, to_output_time)

STREAM = re.compile(r"^(\d+):([va])(?::(\d+))?$")
COMPOSED_SOURCE_CLOCK = "composed-v1"
SOURCE_CANVAS_DURATION = 'sourceCanvasDuration'


def source_canvas_duration(context):
    value=context.get(SOURCE_CANVAS_DURATION,0)
    if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value) or value<0:
        raise EditorSuiteError('COMPOSITION_CANVAS_INVALID','A duração do canvas da composição é inválida.')
    return float(value)


def _check_composed_window(parent,total):
    from .temporal_map import ClipTimeMap
    try:timing=ClipTimeMap.from_clip(parent)
    except (TypeError,ValueError) as exc:
        raise EditorSuiteError('COMPOSITION_TIME_MAP_INVALID','Janela temporal da composição inválida.') from exc
    if timing.source_start<0 or timing.source_start>=total or (not timing.freeze and timing.source_end>total+1e-6):
        raise EditorSuiteError('TRIM_OUT_OF_RANGE','O corte ultrapassa a fonte composta da sequência.')


@dataclass
class SequenceClock:
    duration: float
    time_map: list[tuple[float, float]]


def sequence_source_clock(sequence: dict) -> SequenceClock:
    """Tempo da fonte composta, usando as mesmas regras do builder nativo.

    O fim cronologico da filha continua disponivel em _sequence_duration;
    o recorte do pai usa o stream apos xfade, vazios e camadas da filha.
    Nao executa FFmpeg nem cria arquivos ao validar uma edicao.
    """
    from .program_source_scope import lane
    policy=lane(sequence)
    if policy:return SequenceClock(float(policy['duration']),[tuple(p) for p in policy['timeMap']])
    if sequence.get("compositionGroups"):
        sequence = prepare_flatten_groups(sequence)
    video = []
    for run in continuity_runs([c for c in sequence.get("clips") or [] if c.get("track") == "video"]):
        descriptor = copy.deepcopy(run[0])
        if len(run) > 1:
            descriptor.update(duration=sum(clip_output_duration(c) for c in run), speed=1,
                              speedRamp=[], freeze=False)
        video.append(descriptor)
    video = sorted(video,
                   key=lambda c: (float(c.get("timelineStart") or 0), int(c.get("order") or 0),
                                  str(c.get("clipId") or "")))
    tracks = sorted((t for t in sequence.get("tracks") or [] if t.get("kind") == "video"),
                    key=lambda t: int(t.get("index") or 0))
    groups = [[c for c in video if str(c.get("trackId")) == str(t.get("trackId"))] for t in tracks]
    groups = [g for g in groups if g] if tracks else ([video] if video else [])
    bottom = groups[0] if groups else video
    points = timeline_time_map(bottom)
    if len(groups) > 1:
        total = max((to_output_time(float(c.get("timelineStart") or 0), points)
                     + clip_output_duration(c) for g in groups for c in g), default=0.0)
    elif video:
        _, total = clip_chain_timing(video)
    else:
        total = 0.0
    # Canvas sem video e cauda de texto/audio sao parte da fonte composta.
    tail = max((float(c.get("timelineStart") or 0)+clip_output_duration(c)
                for c in sequence.get("clips") or [] if c.get("track") != "video"), default=0.0)
    total = max(total, to_output_time(tail, points), source_canvas_duration(sequence))
    return SequenceClock(round(total, 6), points)


def capture_copy_compositions(project: dict, clips: list[dict]) -> list[dict]:
    """Capture only outer owners; their nested definitions live inside them."""
    ids = {c['compositionGroupIds'][-1] for c in clips if c.get('compositionGroupIds')}
    groups = [copy.deepcopy(g) for g in project.get('compositionGroups') or [] if g['groupId'] in ids]
    if {g['groupId'] for g in groups} != ids:
        raise EditorSuiteError('COMPOSITION_NOT_FOUND', 'A composição copiada não está disponível.')
    from .composition_copy import capture_window
    for group in groups:capture_window(project,group,clips)
    return groups


def clone_copy_compositions(groups: list[dict], clips: list[dict], shift: float) -> tuple[list[dict], dict]:
    """Give each copied outer composition a private identity and source clock."""
    import uuid
    remap, copies = {}, []
    for original in groups:
        gid = original['groupId']
        members = [c for c in clips if (c.get('compositionGroupIds') or [None])[-1] == gid]
        if not members:
            continue
        clone = copy.deepcopy(original)
        new_id = remap[gid] = uuid.uuid4().hex
        clone['groupId'] = new_id
        origin = composition_origin(original, members) + shift
        clone['timelineOrigin'] = max(0.0, round(origin, 6))
        if 'memberOrigin' in clone:
            clone['memberOrigin'] = composition_member_origin(original,members)+shift
        if origin < 0:
            if clone.get('windowMode') == 'mapped':
                raise EditorSuiteError('COMPOSITION_TIME_MAP_INVALID', 'Cole a composição inteira sem cortar sua origem.')
            clone['sourceOffset'] = round(float(clone.get('sourceOffset') or 0)-origin, 6)
        clone['parent']['timelineStart'] = clone['timelineOrigin']
        copies.append(clone)
    ids = {c['compositionGroupIds'][-1] for c in clips if c.get('compositionGroupIds')}
    if set(remap) != ids:
        raise EditorSuiteError('COMPOSITION_NOT_FOUND', 'Falta a definição capturada da composição.')
    return copies, remap


def prepare_flatten_groups(project: dict) -> dict:
    """Fecha composicoes herdadas com os membros atuais, nunca um snapshot.

    A timeline persiste fontes e edicoes de cada membro. Somente a copia do
    grafo ganha fontes virtuais, para aplicar os atributos do antigo pai
    depois de compor suas faixas. Nenhum arquivo intermediario e criado.
    """
    groups = {g["groupId"]: g for g in project.get("compositionGroups") or []}
    if not groups:
        if any(c.get("compositionGroupIds") for c in project.get("clips") or []):
            raise EditorSuiteError("COMPOSITION_NOT_FOUND", "Composicao herdada nao encontrada.")
        return project
    result = copy.deepcopy(project)
    members = {}
    prepared = []
    for clip in result.get("clips") or []:
        path = clip.get("compositionGroupIds") or []
        if not path:
            prepared.append(clip)
            continue
        gid = path[-1]
        if gid not in groups:
            raise EditorSuiteError("COMPOSITION_NOT_FOUND", "Composicao herdada nao encontrada.")
        members.setdefault(gid, []).append(clip)
    for gid, group in groups.items():
        clips=members.get(gid,[])
        if not clips and not (group.get('windowMode')=='mapped' and source_canvas_duration(group)>0):
            continue
        child, parent = composition_context(group, clips)
        result.setdefault("sequences", []).append(child)
        prepared.append(parent)
    result["clips"] = prepared
    result.pop("compositionGroups", None)
    return result


def mapped_flatten_group(sequence: dict, parent: dict) -> tuple[dict, list[dict]]:
    """Prepara a composicao viva sem projetar/retemporizar cada contribuinte.

    Base interna para integrar as vistas de edicao; nao ativa o Achatar
    publico. Mantem tambem contribuintes fora da janela e handles de efeito.
    """
    gid = uuid.uuid4().hex
    origin = float(parent.get("timelineStart") or 0)
    members = copy.deepcopy(sequence.get("clips") or [])
    for member in members:
        member["timelineStart"] = round(float(member.get("timelineStart") or 0)+origin, 6)
        member["compositionGroupIds"] = [*(member.get("compositionGroupIds") or []), gid]
    group = {
        "groupId": gid, "name": sequence.get("name") or "Composicao herdada",
        "timelineOrigin": origin, "sourceOffset": 0, "windowMode": "mapped",
        SOURCE_CANVAS_DURATION: sequence_source_clock(sequence).duration,
        "parent": copy.deepcopy(parent),
        "sequence": {k: copy.deepcopy(v) for k, v in sequence.items()
                     if k not in ("clips", "sequenceId", "name")},
    }
    composition_context(group, members)
    return group, members


def composition_context(group: dict, members: list[dict]) -> tuple[dict, dict]:
    """Mesmo contexto vivo para render e vistas; sem recortar membros.

    `windowMode=mapped` e preparado somente na revisao isolada: a ativacao
    publica de Achatar depende de integrar todas as operacoes das vistas.
    """
    base = composition_origin(group, members)
    storage = composition_member_origin(group, members)
    offset = float(group.get("sourceOffset") or 0)
    for member in members:
        path = member.get("compositionGroupIds") or []
        if len(set(path)) != len(path):
            raise EditorSuiteError("SEQUENCE_CYCLE", "Ciclo na composicao herdada.")
        if not path or path[-1] != group["groupId"]:
            raise EditorSuiteError("COMPOSITION_NOT_FOUND", "Membro fora do contexto da composicao.")
    child_clips = copy.deepcopy(members)
    for clip in child_clips:
        clip["timelineStart"] = float(clip.get("timelineStart") or 0)-storage+offset
        clip["compositionGroupIds"] = (clip.get("compositionGroupIds") or [])[:-1]
        if not clip["compositionGroupIds"]:
            clip.pop("compositionGroupIds")
    sid = "flatten_"+group["groupId"]
    from .composition_support import local_support
    child_clips.extend(local_support(group,members))
    child = {**copy.deepcopy(group["sequence"]), "sequenceId": sid, "clips": child_clips}
    if group.get('windowMode')=='mapped':child[SOURCE_CANVAS_DURATION]=source_canvas_duration(group)
    total = sequence_source_clock(child).duration
    parent = copy.deepcopy(group["parent"])
    parent.update(clipId=sid, sequenceId=sid, assetId=None, timelineStart=base,
                  sequenceSourceClock=COMPOSED_SOURCE_CLOCK)
    if group.get("windowMode") == "mapped":
        if offset:
            raise EditorSuiteError("COMPOSITION_TIME_MAP_INVALID", "O recorte coletivo desta janela requer seu mapa de saida.")
        _check_composed_window(parent,total)
    else:
        parent.update(duration=total-offset, sourceStart=offset, sourceEnd=total)
        if offset:
            from .keyframes import slice_keyframes
            parent["keyframes"] = slice_keyframes(parent.get("keyframes"), offset, total)
    return child, parent


def composition_origin(group: dict, members: list[dict]) -> float:
    """Origem persistida, ou resultado legado antes de sua migracao."""
    if group.get("timelineOrigin") is not None:
        return float(group["timelineOrigin"])
    earliest = min((float(c.get("timelineStart") or 0) for c in members),
                   default=float((group.get("parent") or {}).get("timelineStart") or 0))
    return max(0.0, earliest-float(group.get("firstStart") or 0))


def composition_member_origin(group: dict, members: list[dict]) -> float:
    """Physical member namespace, independent of the parent's placement."""
    if 'memberOrigin' not in group:return composition_origin(group,members)
    value=group['memberOrigin']
    if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value):
        raise EditorSuiteError('COMPOSITION_ORIGIN_INVALID','A origem dos membros da composição é inválida.')
    return float(value)


def ensure_member_storage(project: dict) -> None:
    """Rebase only physical coordinates; all child logical clocks stay fixed."""
    for group in project.get('compositionGroups') or []:
        members=[c for c in project.get('clips') or [] if (c.get('compositionGroupIds') or [None])[-1]==group['groupId']]
        prefix=-min((float(c.get('timelineStart') or 0) for c in members),default=0)
        if prefix<=0:continue
        group['memberOrigin']=composition_member_origin(group,members)+prefix
        for member in members:member['timelineStart']=float(member['timelineStart'])+prefix
        # A namespace correction is not an all-members ripple. Preserve any
        # operation already being tracked, without introducing a root shift.
        state=(project.get('_compositionShiftState') or {}).get(group['groupId'])
        if state:
            state['positions']={cid:start+prefix for cid,start in state['positions'].items()}


def set_composition_placement(group: dict, members: list[dict], at: float) -> None:
    """Move a whole owner without moving or discarding its hidden source."""
    delta=at-composition_origin(group,members)
    if 'memberOrigin' in group or any(float(c.get('timelineStart') or 0)+delta<0 for c in members):
        group['memberOrigin']=composition_member_origin(group,members)
    else:
        for member in members:member['timelineStart']=float(member.get('timelineStart') or 0)+delta
    group['timelineOrigin']=at
    group['parent']['timelineStart']=at


def upgrade_composition_origins(context: dict) -> bool:
    """Migra na copia carregada sem inventar a origem historica perdida."""
    changed = False
    clips = context.get("clips") or []
    for group in context.get("compositionGroups") or []:
        members = [c for c in clips if (c.get("compositionGroupIds") or [None])[-1] == group["groupId"]]
        origin = composition_origin(group, members)
        storage = composition_member_origin(group, members)
        if group.get("timelineOrigin") is None:
            group["timelineOrigin"] = origin
            changed = True
        local = copy.deepcopy(members)
        for clip in local:
            clip["timelineStart"] = float(clip.get("timelineStart") or 0)-storage+float(group.get("sourceOffset") or 0)
            clip["compositionGroupIds"] = clip["compositionGroupIds"][:-1]
        child = {**(group.get('sequence') or {}),'clips':local}
        changed = upgrade_composition_origins(child) or changed
        if group.get('windowMode')=='mapped':
            if SOURCE_CANVAS_DURATION not in group and members:
                duration=sequence_source_clock(child).duration
                _check_composed_window(group['parent'],duration)
                group[SOURCE_CANVAS_DURATION]=duration;changed=True
            else:source_canvas_duration(group)
    return changed


def validate_composition_windows(project):
    """Check live composed sources before any project bytes are published."""
    prepare_flatten_groups(project)
    active=str(project.get('activeSequenceId') or '')
    for sequence in project.get('sequences') or []:
        if str(sequence.get('sequenceId') or '')!=active:prepare_flatten_groups(sequence)


def remember_composition_shifts(project: dict) -> None:
    """Retem apenas posicoes durante uma operacao de ripple/insert."""
    if "_compositionShiftState" in project or not project.get("compositionGroups"):
        return
    by_group = {}
    for clip in project.get("clips") or []:
        path = clip.get("compositionGroupIds") or []
        if path:
            by_group.setdefault(path[-1], {})[clip["clipId"]] = float(clip.get("timelineStart") or 0)
    project["_compositionShiftState"] = {g["groupId"]: {
        "origin": composition_origin(g, []), "positions": by_group.get(g["groupId"], {})}
        for g in project["compositionGroups"]}


def finish_composition_shifts(project: dict) -> None:
    """Move o relogio somente se a operacao deslocou todos os membros.

    A captura e transitoria: nunca e persistida nem usada pelo render.
    Uma parte movida continua uma edicao dentro da composicao.
    """
    states = project.pop("_compositionShiftState", {})
    by_group = {}
    for clip in project.get("clips") or []:
        path = clip.get("compositionGroupIds") or []
        if path:
            by_group.setdefault(path[-1], {})[clip["clipId"]] = float(clip.get("timelineStart") or 0)
    for group in project.get("compositionGroups") or []:
        state = states.get(group["groupId"])
        if not state or not state["positions"]:
            continue
        old, current = state["positions"], by_group.get(group["groupId"], {})
        if current.keys() != old.keys():
            continue
        deltas = [current[cid]-start for cid, start in old.items()]
        delta = deltas[0]
        if any(abs(d-delta) > 1e-6 for d in deltas) or abs(delta) < 1e-9:
            continue
        origin = state["origin"]+delta
        if 'memberOrigin' in group:group['memberOrigin']=composition_member_origin(group,[])+delta
        group["timelineOrigin"] = max(0.0, round(origin, 6))
        if origin < 0:
            # Conservar a fase ao retirar somente o trecho fora da timeline.
            group["sourceOffset"] = round(float(group.get("sourceOffset") or 0)-origin, 6)
        group["parent"]["timelineStart"] = group["timelineOrigin"]


def upgrade_legacy_windows(project: dict) -> bool:
    """Corrige descriptors antigos que prometiam quadros depois do EOF.

    O renderer hierarquico ja recortava em segundos do stream composto.
    Janelas validas conservam seus instantes; somente o excesso alem do
    stream e retirado. Executado na copia carregada, sem escrever arquivos.
    O proximo save/historico persiste a versao junto com a edicao normal.
    Tambem atualiza handles quando uma filha editada fica mais curta.
    """
    sequences = {str(s.get("sequenceId")): s for s in project.get("sequences") or []}
    active = str(project.get("activeSequenceId") or "")
    if active in sequences:
        sequences[active].update({k: project.get(k) or [] for k in ("clips", "tracks", "compositionGroups")})
    visited, changed = set(), upgrade_composition_origins(project)
    for sid, sequence in sequences.items():
        if sid != active:
            changed = upgrade_composition_origins(sequence) or changed

    def visit(sid, stack):
        nonlocal changed
        if sid in stack or len(stack) >= 9:
            raise EditorSuiteError("SEQUENCE_CYCLE", "Ciclo ou limite de aninhamento excedido.")
        if sid in visited:
            return
        if sid not in sequences:
            raise EditorSuiteError("SEQUENCE_NOT_FOUND", "Sequencia aninhada nao encontrada.", 404)
        sequence = sequences[sid]
        clips = sequence.get("clips") or []
        tracks = sorted((t for t in sequence.get("tracks") or [] if t.get("kind") == "video"),
                        key=lambda t: int(t.get("index") or 0))
        primary = next((str(t.get("trackId")) for t in tracks
                        if any(c.get("track") == "video" and str(c.get("trackId")) == str(t.get("trackId"))
                               for c in clips)), None)
        shortened = []
        for clip in clips:
            child_sid = str(clip.get("sequenceId") or "")
            if not child_sid:
                continue
            visit(child_sid, (*stack, sid))
            limit = sequence_source_clock(sequences[child_sid]).duration
            start = float(clip.get("sourceStart") or 0)
            end = float(clip.get("sourceEnd") or start+float(clip.get("duration") or 0))
            if (clip.get("sequenceSourceClock") == COMPOSED_SOURCE_CLOCK
                    and (clip.get("freeze") or end <= limit+1e-6)):
                continue
            # Um quadro inexistente nao vira preto nem outro quadro por
            # migracao. Manter o descriptor para diagnostico/edicao explicita.
            if limit <= start:
                continue
            old_length = clip_output_duration(clip)
            if not clip.get("freeze"):
                clip["sourceEnd"] = round(min(end, limit), 6)
                clip["duration"] = round(clip["sourceEnd"]-start, 6)
            clip["sequenceSourceClock"] = COMPOSED_SOURCE_CLOCK
            changed = True
            delta = old_length-clip_output_duration(clip)
            if delta > 1e-6 and (primary is None or str(clip.get("trackId")) == primary):
                shortened.append((float(clip.get("timelineStart") or 0)+old_length, delta, clip))
        # Os instantes dentro de uma janela valida nao mudam. Retirar o EOF
        # fantasma de uma faixa base desloca somente os eventos que a seguem.
        if shortened:
            remember_composition_shifts(sequence)
        for clip in (clips if shortened else []):
            start = float(clip.get("timelineStart") or 0)
            end = start+clip_output_duration(clip)
            clip["timelineStart"] = round(start-sum(d for t, d, owner in shortened if owner is not clip and start >= t-1e-6), 6)
            if clip.get("track") in ("text", "caption"):
                new_end = end-sum(d for t, d, _ in shortened if end >= t-1e-6)
                clip["duration"] = max(.05, round(new_end-clip["timelineStart"], 6))
                clip["sourceEnd"] = clip["duration"]
        if shortened:
            finish_composition_shifts(sequence)
        if sid == active and shortened:
            for marker in project.get("markers") or []:
                time = float(marker.get("time") or 0)
                marker["time"] = round(time-sum(d for t, d, _ in shortened if time >= t-1e-6), 6)
            for key in ("in", "out"):
                if (project.get("region") or {}).get(key) is not None:
                    time = float(project["region"][key])
                    project["region"][key] = round(time-sum(d for t, d, _ in shortened if time >= t-1e-6), 6)
        visited.add(sid)

    for sid in sequences:
        visit(sid, ())
    return changed


def labels(graph: str, transform: Callable[[str], str]) -> str:
    """Reescreve somente rotulos, preservando texto/expressoes com colchetes."""
    out = []
    i, quoted = 0, False
    while i < len(graph):
        ch = graph[i]
        if ch == "\\" and i+1 < len(graph):
            out.append(graph[i:i+2])
            i += 2
            continue
        if ch == "'":
            quoted = not quoted
        if ch == "[" and not quoted:
            end = graph.find("]", i+1)
            if end < 0:
                raise EditorSuiteError("GROUP_GRAPH_INVALID", "Rotulo incompleto na composicao.")
            out.append("["+transform(graph[i+1:end])+"]")
            i = end+1
        else:
            out.append(ch)
            i += 1
    return "".join(out)


@dataclass
class Graph:
    inputs: list[list[str]]
    filters: str
    outputs: dict[str, str]


def _graph_option(command: list[str]) -> int:
    options = [i for i, value in enumerate(command) if value in ('-filter_complex', '-filter_complex_script')]
    if len(command) < 5 or command[1:3] != ["-hide_banner", "-y"] or len(options) != 1:
        raise EditorSuiteError("GROUP_GRAPH_INVALID", "Comando de composicao invalido.")
    return options[0]


def command_graph(command: list[str]) -> Graph:
    at = _graph_option(command)
    if at + 1 >= len(command):
        raise EditorSuiteError("GROUP_GRAPH_INVALID", "Grafo de composicao ausente.")
    inputs, pending = [], []
    # O builder nativo inicia ffmpeg -hide_banner -y, depois suas entradas.
    cursor = 3
    while cursor < at:
        item = command[cursor]
        if item == "-i":
            if cursor+1 >= at:
                raise EditorSuiteError("GROUP_GRAPH_INVALID", "Entrada de composicao incompleta.")
            inputs.append(pending+[item, command[cursor+1]])
            pending = []
            cursor += 2
        else:
            pending.append(item)
            cursor += 1
    if pending:
        raise EditorSuiteError("GROUP_GRAPH_INVALID", "Opcoes inesperadas antes do grafo.")
    outputs = {}
    for i in range(at+2, len(command)-1):
        if command[i] == "-map":
            side = "v" if not outputs else "a"
            outputs[side] = command[i+1].strip("[]")
    graph = (Path(command[at+1]).read_text(encoding='utf-8')
             if command[at] == '-filter_complex_script' else command[at+1])
    return Graph(inputs, graph, outputs)


def merge(command: list[str], children: dict[str, list[str]], *, work_dir=None) -> list[str]:
    """Encaixa cada stream composto onde o pai usaria uma entrada de midia."""
    parent = command_graph(command)
    inputs, filters, mapping = [], [], {}
    for index, entry in enumerate(parent.inputs):
        path = entry[-1]
        if path not in children:
            mapping[index] = len(inputs)
            inputs.append(entry)
            continue
        if len(entry) != 2:
            raise EditorSuiteError("GROUP_INPUT_OPTIONS", "Busca externa em sequencia composta nao suportada.")
        child = command_graph(children[path])
        offset, prefix = len(inputs), f"group{index}_"
        inputs.extend(child.inputs)

        def rename(token, offset=offset, prefix=prefix):
            match = STREAM.fullmatch(token)
            if match:
                return str(offset+int(match[1]))+token[len(match[1]):]
            return prefix+token

        filters.append(labels(child.filters, rename))
        consumers = {"v": [], "a": []}

        def collect(token, index=index, consumers=consumers):
            match = STREAM.fullmatch(token)
            if match and int(match[1]) == index:
                consumers[match[2]].append(token)
            return token

        labels(parent.filters, collect)
        ports = {}
        for side, output in child.outputs.items():
            count = len(consumers[side])
            if not count:
                filters.append(f"[{rename(output)}]"+("nullsink" if side == "v" else "anullsink"))
                ports[side] = []
            elif count == 1:
                ports[side] = [rename(output)]
            else:
                ports[side] = [f"{prefix}{side}port{n}" for n in range(count)]
                filters.append(f"[{rename(output)}]"+("split" if side == "v" else "asplit")+
                               f"={count}"+"".join(f"[{p}]" for p in ports[side]))
        mapping[index] = ports

    def connect(token):
        match = STREAM.fullmatch(token)
        if not match:
            return token
        route = mapping[int(match[1])]
        if isinstance(route, int):
            return str(route)+token[len(match[1]):]
        if match[3] not in (None, "0") or not route.get(match[2]):
            raise EditorSuiteError("GROUP_STREAM_INVALID", "Stream composto indisponivel.")
        return route[match[2]].pop(0)

    filters.append(labels(parent.filters, connect))
    at = _graph_option(command)
    graph = ';'.join(filters)
    graph_option = ['-filter_complex', graph]
    if len(graph) > 8000:
        directory = Path(work_dir) if work_dir is not None else Path(command[at+1]).parent if command[at] == '-filter_complex_script' else Path(command[-1]).parent
        path = directory / ('composed-'+hashlib.sha256(graph.encode()).hexdigest()[:16]+'.ffgraph')
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(graph, encoding='utf-8')
        graph_option = ['-filter_complex_script', str(path)]
    return command[:3]+[part for entry in inputs for part in entry]+graph_option+command[at+2:]


def _prepare_continuity_spans(project):
    """Compoe fragmentos editaveis antes de aplicar a transicao externa.

    As fontes continuam nos clipes do projeto. Sequencias temporarias existem
    apenas na copia de render, sem arquivo de midia intermediario ou encoder.
    Ganho/efeitos de faixa e master continuam aplicados uma unica vez no pai.
    """
    result = copy.deepcopy(project)
    prepared = []
    for run in continuity_runs(result.get("clips") or []):
        if len(run) < 2:
            prepared.extend(run)
            continue
        first = run[0]
        start = float(first.get("timelineStart") or 0)
        duration = sum(clip_output_duration(c) for c in run)
        sid = "span_"+hashlib.sha256(":".join(c["clipId"] for c in run).encode()).hexdigest()[:24]
        child_clips = copy.deepcopy(run)
        for child in child_clips:
            child["timelineStart"] = round(float(child.get("timelineStart") or 0)-start, 6)
            child.pop("renderSpanId", None)
        child_clips[0]["transitionIn"] = None
        result.setdefault("sequences", []).append({"sequenceId": sid, "clips": child_clips,
            "tracks": [{"trackId": first.get("trackId") or "video", "kind": "video", "index": 0,
                        "volume": 1.0, "pan": 0.0, "submixId": "master"}],
            "settings": copy.deepcopy(project["settings"]),
            "submixes": [{"id": "master", "volume": 1.0, "pan": 0.0, "effects": []}]})
        prepared.append({"clipId": first["clipId"], "sequenceId": sid, "sequenceSourceClock": COMPOSED_SOURCE_CLOCK,
            "track": "video", "trackId": first.get("trackId") or "video", "order": first.get("order", 0),
            "timelineStart": start, "sourceStart": 0, "sourceEnd": duration, "duration": duration,
            "speed": 1.0, "volume": 1.0, "audioLinked": True,
            "transitionIn": copy.deepcopy(first.get("transitionIn")), "transitionClock": first.get("transitionClock")})
    result["clips"] = prepared
    return result


def render_groups(suite, project, output, native_render, kwargs, *, stack=(), child_source=False):
    """Prepara fontes virtuais e combina os grafos sob o encoder final unico."""
    previous_ids = {s.get("sequenceId") for s in project.get("sequences") or []}
    project = prepare_flatten_groups(project)
    synthetic_spans = {s["sequenceId"] for s in project.get("sequences") or []}-previous_ids
    if any(c.get("renderSpanId") for c in project.get("clips") or []):
        project = _prepare_continuity_spans(project)
        synthetic_spans = {s["sequenceId"] for s in project.get("sequences") or []}-previous_ids
    if not child_source and not any(c.get("sequenceId") for c in project.get("clips", [])):
        return native_render(project, output, **kwargs)
    prepared = copy.deepcopy(project)
    children = {}
    composition_inputs = {}
    for clip in prepared.get("clips", []):
        sid = str(clip.get("sequenceId") or "")
        if not sid:
            continue
        if sid in stack or sid == str(project.get("activeSequenceId") or "") or (len(stack) >= 8 and sid not in synthetic_spans):
            raise EditorSuiteError("SEQUENCE_CYCLE", "Ciclo ou limite de aninhamento excedido.")
        sequence = next((s for s in project.get("sequences", []) if str(s.get("sequenceId")) == sid), None)
        if sequence is None:
            raise EditorSuiteError("SEQUENCE_NOT_FOUND", "Sequencia aninhada nao encontrada.", 404)
        from .program_source_scope import captured,lane,work_geometry
        program_source=captured(sequence)
        lane_source=lane(sequence)
        child = copy.deepcopy(project)
        child.update(activeSequenceId=sid, clips=copy.deepcopy(sequence.get("clips") or []),
                     tracks=copy.deepcopy(sequence.get("tracks") or []),
                     settings=copy.deepcopy(sequence.get("settings") or project["settings"]),
                     compositionGroups=copy.deepcopy(sequence.get("compositionGroups") or []),
                     sourceCanvasDuration=source_canvas_duration(sequence))
        if lane_source:child['programLaneContext']=copy.deepcopy(lane_source)
        else:child.pop('programLaneContext',None)
        if program_source or lane_source:
            if program_source:child['programRenderContext']=copy.deepcopy(sequence['programRenderContext'])
            else:child.pop('programRenderContext',None)
            width,height,fps=work_geometry(suite,project,kwargs)
            child['settings'].update(width=width,height=height,fps=fps)
            if 'colorPipeline' in sequence:child['colorPipeline']=copy.deepcopy(sequence['colorPipeline'])
            else:child.pop('colorPipeline',None)
        else:child.pop('programRenderContext',None)
        clip['_programNativePixels']=program_source or bool(lane_source and not lane_source['layered'])
        lane_effects=clip.get('sourceLaneEffectsTrackId')
        if lane_effects:
            source_track=next((t for t in prepared.get('tracks') or []
                               if str(t.get('trackId'))==str(clip.get('trackId') or 'video')), {})
            target=next((t for t in child['tracks'] if str(t.get('trackId'))==str(lane_effects)),None)
            if target is None:
                raise EditorSuiteError('COMPOSITION_TRACK_NOT_FOUND','A faixa do contexto da transição não existe.')
            target['effects']=[*copy.deepcopy(target.get('effects') or []),*copy.deepcopy(source_track.get('effects') or [])]
        # Grade/timecode do projeto fecham a composicao raiz, uma vez.
        child["grade"] = copy.deepcopy(sequence.get("grade") or {})
        parent_cm = (project.get("grade") or {}).get("colorManagement")
        if isinstance(parent_cm, dict) and parent_cm.get("version") == 3 and parent_cm.get("enabled"):
            child_cm = child["grade"].get("colorManagement")
            if not child_cm:
                child["grade"] = dict(child["grade"], colorManagement=copy.deepcopy(parent_cm))
            elif (
                child_cm.get("working") != parent_cm.get("working")
                or child_cm.get("outputTransfer") != parent_cm.get("outputTransfer")
            ):
                raise EditorSuiteError(
                    "COLOR_NESTED_INPUT",
                    "A sequência filha usa espaço de trabalho de cor diferente do projeto pai.",
                    422,
                )
        child["timecode"] = copy.deepcopy(sequence.get("timecode") or {})
        child["captionStyle"] = copy.deepcopy(sequence.get("captionStyle") or project.get("captionStyle") or {})
        # O master do projeto fecha o resultado raiz; buses locais continuam
        # processando as faixas da filha antes do ganho do clipe pai.
        child["submixes"] = copy.deepcopy(sequence.get("submixes") or project.get("submixes") or [])
        if not sequence.get("submixes"):
            for bus in child["submixes"]:
                if str(bus.get("id")) == "master":
                    bus.update(volume=1.0, pan=0.0, muted=False, solo=False, effects=[])
        if lane_source:
            audio_tid=clip.get('sourceAudioTrackId')
            if audio_tid:
                for source_clip in child['clips']:
                    if str(source_clip.get('trackId') or source_clip['track'])!=str(audio_tid):
                        if source_clip['track']=='video':source_clip['audioLinked']=False
                        elif source_clip['track'] in ('voice','music','sfx'):source_clip['muted']=True
        metadata = {}
        routing=sid+"/"+str(clip.get("sourceAudioTrackId") or "")+"/"+str(clip.get("sourceLaneEffectsTrackId") or "")
        # Cada nivel chamava render_groups com o work_dir do pai, produzindo
        # group-A/group-B/group-C... e estourando MAX_PATH no Windows. O
        # routing ja identifica o grupo; um hash curto e estavel evita
        # acumular diretorios sem perder a unicidade entre niveis.
        work_root = Path(kwargs["work_dir"])
        work = work_root/("group-"+hashlib.sha256(routing.encode()).hexdigest()[:24])
        if len(str(work)) > 200:
            import tempfile
            work = Path(tempfile.gettempdir())/("pvs-g"+hashlib.sha256(routing.encode()).hexdigest()[:16])
        work.mkdir(parents=True, exist_ok=True)
        options = dict(profile="quality", encoder="cpu", work_dir=work, preview=False,
                       metadata=metadata, spec={"burnCaptions": (kwargs.get("spec") or {}).get("burnCaptions", True)})
        child_command, total = render_groups(suite, child, work/"unused.mp4", native_render,
            options, stack=stack if sid in synthetic_spans else stack+(sid,), child_source=True)
        start = float(clip.get("sourceStart") or 0)
        end = float(clip.get("sourceEnd") or start+float(clip.get("duration") or 0))
        if start >= total or (not clip.get("freeze") and end > total+1e-6):
            raise EditorSuiteError("TRIM_OUT_OF_RANGE", "O corte ultrapassa a fonte composta da sequencia.")
        marker = str(work/"virtual-source.mkv")
        graph = command_graph(child_command)
        asset_id = "composition_"+clip["clipId"]
        prepared.setdefault("assets", []).append({"assetId": asset_id, "kind": "video", "duration": total,
            "fps": metadata["fps"], "hasAudio": "a" in graph.outputs,
            "audioStreams": [{"index": 0, "codec": "composed"}] if "a" in graph.outputs else []})
        clip.pop("sequenceId", None)
        clip["assetId"] = asset_id
        children[marker] = child_command
        composition_inputs[asset_id] = ["-i", marker]
    options = dict(kwargs)
    if child_source:
        duration = sequence_source_clock(prepared).duration
        options["composition_duration"] = duration
        if not suite._video_clips(prepared) and duration > 0:
            width, height, fps, _ = suite._export_geometry(prepared["settings"], None)
            canvas_id = "composition_canvas"
            prepared.setdefault("assets", []).append({"assetId": canvas_id, "kind": "video", "hasAudio": False})
            track = next((t for t in prepared.get("tracks", []) if t.get("kind") == "video"), None)
            if track is None:
                track = {"trackId": canvas_id, "kind": "video", "index": 0}
                prepared.setdefault("tracks", []).append(track)
            prepared.setdefault("clips", []).append({"clipId": canvas_id, "assetId": canvas_id,
                "track": "video", "trackId": track["trackId"], "timelineStart": 0,
                "sourceStart": 0, "duration": duration, "speed": 1})
            composition_inputs[canvas_id] = ["-f", "lavfi", "-i", f"color=c=black:s={width}x{height}:r={fps}:d={duration}"]
    options["composition_inputs"] = composition_inputs
    command, total = native_render(prepared, output, **options)
    return (merge(command, children, work_dir=kwargs['work_dir']) if children else command), total


def sequence_dependencies(project):
    """Conteudo recursivo de filhas usadas, sem revisao/data de salvamento."""
    sequences = {str(s.get("sequenceId")): s for s in project.get("sequences") or []}
    dependencies = {}
    from .composition_support import support_records

    def visit(clips, stack):
        for clip in clips:
            sid = str(clip.get("sequenceId") or "")
            if not sid:
                continue
            if sid in stack or len(stack) > 8:
                raise EditorSuiteError("SEQUENCE_CYCLE", "Ciclo ou limite de aninhamento excedido.")
            if sid not in sequences:
                raise EditorSuiteError("SEQUENCE_NOT_FOUND", "Sequencia aninhada nao encontrada.", 404)
            if sid in dependencies:
                continue
            sequence = sequences[sid]
            dependencies[sid] = {k: sequence.get(k) for k in
                ("clips", "tracks", "settings", "grade", "timecode", "captionStyle", "submixes", "compositionGroups", "programRenderContext", "programEditScope", "programLaneContext", "colorPipeline", SOURCE_CANVAS_DURATION)}
            visit(sequence.get("clips") or [], (*stack, sid))
            visit([c for _gid,c in support_records(sequence)],(*stack,sid))

    visit(project.get("clips") or [], (str(project.get("activeSequenceId") or ""),))
    visit([c for _gid,c in support_records(project)],(str(project.get('activeSequenceId') or ''),))
    return dependencies
