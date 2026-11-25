"""Copiloto autonomo (FASE 24, secoes 50-51 do plano).

Somente com tools estaveis. Pipeline:

    Planner   instruction -> [(tool, args)] (via `assist` real ou injetada)
    Executor  router.call por etapa, embrulhado num task group (FASE 16)
    Observer  verifica efeito (revisao andou? clips esperados existem?)
    Recovery  falha -> undo do grupo -> relata sem deixar sujeira

Exemplo: "edite esta aula" vira plano executado de uma vez, e UM CTRL+Z
desfaz o grupo inteiro. Sem mouse, sem clique (secao 46).
"""

from __future__ import annotations

import sys
import copy
from pathlib import Path
from typing import Any, Callable

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "backend"))
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from copilot.tool_router import available_tools, call  # noqa: E402
from editor_suite import AssistantCreate, EditorSuiteError  # noqa: E402


def default_propose(suite: Any, project_id: str, instruction: str, *, provider_context_token=None, expected_revision=None) -> list[dict]:
    """Propoe via `assist` real (LLM configurado). Retorna acoes do schema."""
    revision = int(expected_revision if expected_revision is not None else suite.get_project(project_id).get("revision") or 0)
    response = suite.assist(
        project_id,
        AssistantCreate(expectedRevision=revision, instruction=instruction[:4000],providerContextToken=provider_context_token),
    )
    if response.get("requiresReview"):
        raise EditorSuiteError(
            "REVIEW_REQUIRED",
            "A interpretação exige revisão. Envie o pedido no modo assistido para conferir a proposta.",
            409,
        )
    proposal = response.get("proposal") or {}
    actions = []
    for action in proposal.get("actions") or []:
        actions.append(
            {
                "tool": str(action.get("type") or ""),
                "args": {k: v for k, v in action.items() if k != "type"},
            }
        )
    return actions


def build_plan(actions: list[dict]) -> list[dict]:
    """Valida o plano: tools registradas, args dict. Nada executa aqui."""
    known = set(available_tools())
    legacy = {
        "rename_project",
        "trim_clip",
        "move_clip",
        "set_volume",
        "delete_clip",
        "add_text",
        "split_clip",
        "set_speed",
        "add_transition",
        "clear_transition",
        "set_effect",
        "clear_effects",
        "reorder_clip",
    }
    plan = []
    for pos, action in enumerate(actions):
        if not isinstance(action, dict):
            raise EditorSuiteError("INVALID_PLAN", f"Passo {pos} invalido.", 422)
        tool = str(action.get("tool") or "")
        args = action.get("args") or {}
        if tool not in known and tool not in legacy:
            raise EditorSuiteError("UNKNOWN_TOOL", f"Plano usa {tool} desconhecida.", 404)
        if not isinstance(args, dict):
            raise EditorSuiteError("INVALID_PLAN", f"Args do passo {pos} invalidos.", 422)
        plan.append({"tool": tool, "args": args})
    if not plan:
        raise EditorSuiteError("EMPTY_PLAN", "Nada a executar.", 422)
    return plan


def execute_plan(
    suite: Any,
    project_id: str,
    plan: list[dict],
    label: str = "AI TASK",
    is_canceled: Callable[[], bool] | None = None,
    *, expected_revision: int | None = None,
) -> dict:
    """One history group, guarded steps and truthful recovery status."""
    from copilot.task_groups import get_history as _history
    from editor_core.grade_edit import capture_grade
    history=_history(suite)
    with suite.lock:
        revision=int(suite.get_project(project_id)['revision'])
        if expected_revision is not None and revision!=int(expected_revision):
            raise EditorSuiteError('REVISION_CONFLICT','O projeto mudou desde a proposta; revise o plano.',409)
        before=history.capture_task(suite,project_id)
        group_label=history.next_ai_label(project_id) if label=='AI TASK' else label
    last_revision=revision;done=[];plan=copy.deepcopy(plan)
    try:
        for step in plan:
            with suite.lock:
                if is_canceled is not None and is_canceled():
                    raise EditorSuiteError('TASK_CANCELED','Tarefa cancelada.',409)
                if int(suite.get_project(project_id)['revision'])!=last_revision:
                    raise EditorSuiteError('REVISION_CONFLICT','O projeto mudou entre os passos; aplicação interrompida.',409)
                try:
                    result=call(suite,project_id,step['tool'],step['args'])
                finally:
                    # The lock prevents interleaved edits during this tool.
                    # A failing tool may already have committed part of its work.
                    try:last_revision=int(suite.get_project(project_id)['revision'])
                    except Exception:pass
                done.append(dict(tool=step['tool'],ok=True,revision=(result.get('project') or {}).get('revision')))
        with suite.lock:
            if is_canceled is not None and is_canceled():
                raise EditorSuiteError('TASK_CANCELED','Tarefa cancelada.',409)
            if int(suite.get_project(project_id)['revision'])!=last_revision:
                raise EditorSuiteError('REVISION_CONFLICT','O projeto mudou antes de registrar a tarefa.',409)
            observed=_observe(suite,project_id,before,done)
            group=history.commit(suite,project_id,group_label,copy.deepcopy(before))
        return dict(ok=True,label=group_label,steps=done,observed=observed,undone=False,historyRecorded=bool(group))
    except Exception as exc:
        rollback_error=None;rollback_status='failed'
        try:
            with suite.lock:
                project=suite.get_project(project_id)
                if int(project['revision'])!=last_revision:
                    raise EditorSuiteError('ROLLBACK_CONFLICT','Há alterações posteriores; a reversão automática foi recusada para preservá-las.',409)
                now=history.capture_task(suite,project_id)
                domains=('name','clips','tracks','settings','markers','region','sequenceState','taskGradeCapture')
                if all(now.get(key)==before.get(key) for key in domains):
                    rollback_status='unchanged'
                else:
                    history._restore(suite,project_id,copy.deepcopy(before))
                    restored=suite.get_project(project_id)
                    if capture_grade(restored)!=before['taskGradeCapture']:
                        raise EditorSuiteError('ROLLBACK_INCOMPLETE','A correção de cor não foi restaurada.',500)
                    rollback_status='restored'
        except Exception as recovery_exc:
            code=getattr(recovery_exc,'code','ERRO')
            rollback_error=f'[{code}] {recovery_exc}'[:300]
        code=getattr(exc,'code','ERRO')
        report=dict(ok=False,label=group_label,steps=done,error=f'[{code}] {exc}'[:300],undone=rollback_status!='failed',rollbackStatus=rollback_status,historyRecorded=False)
        if rollback_error:report['rollbackError']=rollback_error
        return report


def _observe(suite: Any, project_id: str, before: dict, done: list) -> dict:
    """Observer: revisao andou? clips mudaram? Sem adivinhar conteudo."""
    from editor_core.grade_edit import capture_grade
    after = suite.get_project(project_id)
    return {
        "steps": len(done),
        "revisionBefore": before.get("revision"),
        "revisionAfter": after.get("revision"),
        "clipsBefore": len(before.get("clips", [])),
        "clipsAfter": len(after.get("clips", [])),
        "gradeChanged": before.get('taskGradeCapture') != capture_grade(after),
    }


def run_autonomous(
    suite: Any,
    project_id: str,
    instruction: str,
    propose: Callable[[Any, str, str], list[dict]] | None = None,
    is_canceled: Callable[[], bool] | None = None,
    expected_revision: int | None = None,
) -> dict:
    """Planner -> Executor -> Observer -> Recovery (quando preciso)."""
    propose_fn = propose or default_propose
    instructions = str(instruction or "").strip()
    if not instructions:
        raise EditorSuiteError("INVALID_INSTRUCTION", "Instrucao vazia.", 422)
    source_revision=int(suite.get_project(project_id)['revision'])
    if expected_revision is not None and source_revision!=int(expected_revision):
        raise EditorSuiteError('REVISION_CONFLICT','O projeto mudou desde o pedido; revise o plano.',409)
    actions = propose_fn(suite, project_id, instructions[:4000])
    plan = build_plan(actions)
    return execute_plan(suite, project_id, plan, is_canceled=is_canceled,expected_revision=source_revision)
