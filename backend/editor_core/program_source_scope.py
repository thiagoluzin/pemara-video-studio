"""Local render controls for independent, captured Program source sequences.

Legacy sequences retain their shared global controls. A captured source must
expose its own original mix/grade while it is active, then restore the outer
controls when the user returns to a normal sequence.
"""

import copy
from .common import EditorSuiteError

FIELDS = (
    "grade",
    "timecode",
    "captionStyle",
    "submixes",
    "colorPipeline",
    "sourceCanvasDuration",
    "renderSupportClips",
    "markers",
    "region",
    "programLaneContext",
)
STATE = "_programSourceScope"


def _policy(sequence, key):
    policy = sequence.get(key)
    if policy is None:
        return False
    if (
        not isinstance(policy, dict)
        or set(policy) != {"version"}
        or type(policy.get("version")) is not int
        or policy["version"] != 1
    ):
        raise EditorSuiteError(
            "PROGRAM_SOURCE_POLICY",
            "Política de composição capturada inválida ou desconhecida.",
            422,
        )
    return True


def captured(sequence):
    return _policy(sequence, "programRenderContext")


def lane(sequence):
    policy = sequence.get("programLaneContext")
    if policy is None:
        return None
    if (
        not isinstance(policy, dict)
        or set(policy) != {"version", "layered", "multiTrack", "freeOverlap", "timeMap", "duration"}
        or type(policy.get("version")) is not int
        or policy["version"] != 1
        or type(policy.get("layered")) is not bool
        or type(policy.get("multiTrack")) is not bool
        or type(policy.get("freeOverlap")) is not bool
    ):
        raise EditorSuiteError(
            "PROGRAM_SOURCE_POLICY", "Política de faixa capturada inválida.", 422
        )
    import math

    points = policy["timeMap"]
    duration = policy["duration"]
    if (
        not isinstance(points, list)
        or len(points) > 10000
        or type(duration) not in (int, float)
        or not math.isfinite(duration)
        or duration <= 0
        or any(
            not isinstance(p, (list, tuple))
            or len(p) != 2
            or any(type(x) not in (int, float) or not math.isfinite(x) for x in p)
            for p in points
        )
    ):
        raise EditorSuiteError("PROGRAM_SOURCE_POLICY", "Relógio da faixa capturada inválido.", 422)
    return policy


def scoped(sequence):
    return captured(sequence) or bool(lane(sequence)) or _policy(sequence, "programEditScope")


def work_geometry(suite, project, kwargs):
    spec = kwargs.get("spec") or {}
    width, height, fps, _ = suite._export_geometry(project["settings"], spec)
    if kwargs.get("preview") and spec.get("resolutionDivisor") not in (1, 2, 4, 8):
        width, height = suite._preview_size(width, height)
        fps = min(float(fps), 24)
    return width, height, fps


def sync(project, sequence):
    if not scoped(sequence):
        return
    for field in FIELDS:
        if field in project:
            sequence[field] = copy.deepcopy(project[field])
        else:
            sequence.pop(field, None)


def activate(project, sequence):
    state = project.get(STATE)
    if scoped(sequence):
        if state is None:
            project[STATE] = {
                "normal": {k: copy.deepcopy(project[k]) for k in FIELDS if k in project}
            }
        elif not isinstance(state, dict) or not isinstance(state.get("normal"), dict):
            raise ValueError("O contexto externo da sequência capturada está inválido.")
        for field in FIELDS:
            if field in sequence:
                project[field] = copy.deepcopy(sequence[field])
            else:
                project.pop(field, None)
    elif state is not None:
        if not isinstance(state, dict) or not isinstance(state.get("normal"), dict):
            raise ValueError("O contexto externo da sequência capturada está inválido.")
        for field in FIELDS:
            if field in state["normal"]:
                project[field] = copy.deepcopy(state["normal"][field])
            else:
                project.pop(field, None)
        project.pop(STATE, None)
