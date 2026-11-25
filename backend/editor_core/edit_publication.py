"""One saved edit and its undo group either publish together or roll back."""

import copy
import json
import os
import uuid
from contextlib import contextmanager

from .common import EditorSuiteError, _replace_com_espera


def _write_bytes(path, value):
    temp = path.with_name("." + path.name + "." + uuid.uuid4().hex + ".tmp")
    try:
        with temp.open("xb") as stream:
            stream.write(value)
            stream.flush()
            os.fsync(stream.fileno())
        _replace_com_espera(temp, path)
    finally:
        if temp.exists():
            temp.unlink()


@contextmanager
def atomic_publication(suite, project_id):
    from copilot.task_groups import get_history

    with suite.lock:
        suite._check_project_lock(project_id)
        path = suite._project_path(project_id)
        raw = path.read_bytes()
        original = json.loads(raw)
        versions = {p: p.read_bytes() for _, p in suite._history_files(project_id)}
        history = get_history(suite)
        stack = copy.deepcopy(history.capture_stack(project_id))
        expected = {}
        try:
            yield expected
        except Exception as exc:
            try:
                now = path.read_bytes()
                if now != raw:
                    current = json.loads(now)
                    if (
                        current.get("revision") != original["revision"] + 1
                        or current.get("projectId") != project_id
                    ):
                        raise ValueError(
                            "Uma revisão posterior impede restaurar os bytes anteriores."
                        )
                    if "project" in expected:
                        if suite._version_token(current) != suite._version_token(
                            expected["project"]
                        ):
                            raise ValueError("O conteúdo salvo mudou após a edição.")
                    else:
                        version = next(
                            (
                                p
                                for r, p in suite._history_files(project_id)
                                if r == current["revision"]
                            ),
                            None,
                        )
                        if version is None or version.read_bytes() != now:
                            raise ValueError(
                                "A gravação não possui recibo de revisão correspondente."
                            )
                    _write_bytes(path, raw)
                for _, version in suite._history_files(project_id):
                    if version not in versions:
                        if (
                            version.parent != suite._history_dir(project_id)
                            or int(version.stem[1:]) != original["revision"] + 1
                        ):
                            raise ValueError("Histórico mudou fora da transação.")
                        version.unlink()
                for version, value in versions.items():
                    if not version.exists() or version.read_bytes() != value:
                        _write_bytes(version, value)
                history.restore_stack(project_id, stack)
            except Exception as recovery:
                history.block(
                    project_id,
                    "A publicação falhou e exige recuperação antes de continuar o histórico.",
                )
                raise EditorSuiteError(
                    "EDIT_RECOVERY_REQUIRED",
                    "A publicação falhou; não foi possível restaurar o estado completo.",
                    500,
                    {"publication": str(exc), "recovery": str(recovery)},
                ) from exc
            raise
