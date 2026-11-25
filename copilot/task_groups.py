"""Task groups + undo/redo (FASE 16, secoes 51 e 95 do plano).

Toda mutacao vira um grupo `{label, before, after}` (clipes + revisao).
Um CTRL+Z desfaz o grupo inteiro — inclusive "AI TASK #n" do Copiloto,
que aplica N acoes numa revisao so. Redo refaz. Cap 50 por projeto.

Gesto continuo nao e N mutacoes. `Slider.onMoved` dispara a cada passo do
arrasto, e cada passo virava um grupo: medido, UM arrasto do slider de
volume (0.05 por passo, de 1.00 ate 0.00) criava **21 grupos** e 21
gravacoes em disco — o usuario precisava de 21 CTRL+Z para voltar ao
comeco, e o resto do desfazer ficava soterrado. O parametro `coalesce`
resolve: commits do mesmo alvo, sem pausa entre eles, viram UM grupo.

Implementado SOBRE a API publica (`get_project` + `restore_project`,
que revalida cada clipe): nenhum atalho que burle validacao, nenhum
mecanismo paralelo de estado. Os controllers compartilham UMA instancia
via `get_history(suite)` (pingada na suite pelo bootstrap).

Desvinculacao A/V usa um delta interno dos campos de relacao, capturado na
sessao. Pode restaurar a inconsistencia anterior deliberadamente, sem afrouxar
ProjectRestore publico nem reverter edicoes independentes de clipes/projeto.
"""

from __future__ import annotations

import sys
import copy
import time
import weakref
from pathlib import Path
from typing import Any, Callable

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "backend"))

from editor_suite import ProjectRestore  # noqa: E402

MAX_GROUPS = 50

# Quanto tempo sem novidade ainda conta como "o mesmo gesto".
#
# Os passos de um arrasto chegam a dezenas por segundo (a 60 Hz, ~17 ms);
# entre dois arrastos de verdade existe soltar o mouse e voltar a mao, que
# custa muito mais que isso. 0.9 s separa os dois casos com folga dos dois
# lados. Nao existe limiar perfeito: o pior caso e um arrasto lento, com
# pausa longa no meio, virar dois grupos — degrada para o comportamento
# antigo, nunca para algo errado.
GESTO_SEGUNDOS = 0.9


class TaskHistory:
    """Pilha undo/redo por projeto (sessao; sem persistencia nesta fase)."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._undo: dict[str, list[dict]] = {}
        self._redo: dict[str, list[dict]] = {}
        self._ai_counter: dict[str, int] = {}
        # Injetavel para o teste nao depender de `sleep`.
        self._clock = clock
        self._selection_readers = []
        self._restored_selection = {}
        self._blocked_projects = {}

    def bind_selection_reader(self, reader) -> None:
        """Optional session-only view state. Readers must not access Qt or write."""
        self._selection_readers = [ref for ref in self._selection_readers if ref() is not None]
        self._selection_readers.append(weakref.WeakMethod(reader))

    def capture_stack(self,project_id):
        """Session-only checkpoint for a non-coalesced atomic task."""
        return dict(undo=list(self._undo.get(project_id,[])),redo=list(self._redo.get(project_id,[])),
                    counter=self._ai_counter.get(project_id),undoPresent=project_id in self._undo,
                    redoPresent=project_id in self._redo,counterPresent=project_id in self._ai_counter)

    def restore_stack(self,project_id,state):
        for mapping,key,present in ((self._undo,'undo','undoPresent'),(self._redo,'redo','redoPresent'),
                                    (self._ai_counter,'counter','counterPresent')):
            if state[present]:mapping[project_id]=list(state[key]) if key!='counter' else state[key]
            else:mapping.pop(project_id,None)

    def block(self,project_id,message):
        """Preserve session entries but refuse replay over an uncertain partial edit."""
        self._blocked_projects[project_id]=str(message)

    def _check_replay(self,project_id):
        if project_id in self._blocked_projects:
            from editor_suite import EditorSuiteError
            raise EditorSuiteError('HISTORY_RECOVERY_REQUIRED',self._blocked_projects[project_id],409)

    def capture_selection(self, suite, project_id, project=None):
        for ref in reversed(self._selection_readers):
            reader = ref()
            if reader is None:
                continue
            ids = reader(project_id)
            if ids is None:
                continue
            project = project if project is not None else suite.get_project(project_id)
            owner=ids.get('compositionGroupId') if isinstance(ids,dict) else None
            ids=ids.get('clipIds',[]) if isinstance(ids,dict) else ids
            alive = {c['clipId'] for c in project.get('clips', [])}
            state={'sequenceId': project.get('activeSequenceId'),
                   'clipIds': [cid for cid in ids if cid in alive]}
            if owner:
                from editor_core.composition_owner_scope import OwnerScope
                try:
                    scope=OwnerScope(project,owner)
                    if any(g['groupId']==scope.group_id for g in scope.project.get('compositionGroups') or []):
                        state.update(clipIds=[],compositionGroupId=owner)
                except Exception:
                    pass  # Removed/stale owner selections are not restored.
            return state
        return None

    def restored_selection(self, project_id):
        return copy.deepcopy(self._restored_selection.get(project_id))

    def _snapshot(self, suite: Any, project_id: str) -> dict:
        capture = getattr(suite, "get_edit_state", None)
        project = capture(project_id) if callable(capture) else suite.get_project(project_id)
        # `markers`/`region` entram no snapshot junto com os clipes: sao
        # edicao do usuario como qualquer outra, e sem eles aqui o marcador
        # que a timeline acabou de criar ficaria fora do CTRL+Z -- o desfazer
        # pularia para a ultima mexida em clipe, que nao e o que o usuario
        # acabou de fazer.
        snapshot = {
            "revision": int(project.get("revision") or 0),
            "name": project.get("name"),
            "clips": [dict(c) for c in project.get("clips", [])],
            # `tracks` entrou aqui porque a mesa de audio (itens 58/59) edita
            # a FAIXA: sem isso, mudo/solo/ganho/pan ate entravam na pilha
            # (a revisao subia) mas o CTRL+Z devolvia os clipes antigos e
            # DEIXAVA a faixa como esta -- desfazer que nao desfaz.
            "tracks": [dict(t) for t in (project.get("tracks") or []) if isinstance(t, dict)],
            # `settings` entrou aqui porque trocar a proporcao (item 32)
            # mexe em width/height: sem isso o CTRL+Z devolvia as marcas
            # d'agua ao tamanho antigo mas DEIXAVA o quadro em 9:16 -- a
            # metade do gesto desfeita.
            "settings": dict(project.get("settings") or {}),
            "markers": [dict(m) for m in (project.get("markers") or []) if isinstance(m, dict)],
            "region": dict(project.get("region") or {}),
        }
        if isinstance(project.get("sequenceState"), dict):
            snapshot["sequenceState"] = copy.deepcopy(project["sequenceState"])
        snapshot['selectionState'] = self.capture_selection(suite, project_id, project)
        return snapshot

    def clear_project(self, project_id: str) -> None:
        """Uma restauração de disco invalida os estados da sessão anterior."""
        self._undo.pop(project_id, None)
        self._redo.pop(project_id, None)
        self._ai_counter.pop(project_id, None)
        self._restored_selection.pop(project_id, None)
        self._blocked_projects.pop(project_id,None)

    def _restore(self, suite: Any, project_id: str, snapshot: dict) -> dict:
        current = suite.get_project(project_id)
        if 'transcriptChange' in snapshot:
            from editor_core.transcript_edit import restore
            return restore(suite,project_id,int(current.get('revision') or 0),copy.deepcopy(snapshot['transcriptChange']))
        if 'captionDefaultChange' in snapshot and 'clips' not in snapshot:
            from editor_core.caption_edit import restore_default
            return restore_default(suite,project_id,int(current.get('revision') or 0),copy.deepcopy(snapshot['captionDefaultChange']))
        if 'gradeChange' in snapshot and 'clips' not in snapshot:
            from editor_core.grade_edit import restore_grade
            return restore_grade(suite,project_id,int(current.get('revision') or 0),copy.deepcopy(snapshot['gradeChange']))
        if 'audioMixChange' in snapshot:
            from editor_core.audio_mix_edit import restore_mix
            return restore_mix(suite,project_id,int(current.get('revision') or 0),
                               copy.deepcopy(snapshot['audioMixChange']))
        if 'masterEffectsChange' in snapshot:
            from editor_core.effect_stack import restore_master_effects
            return restore_master_effects(suite,project_id,int(current.get('revision') or 0),
                                          copy.deepcopy(snapshot['masterEffectsChange']))
        if 'multicamChange' in snapshot:
            return suite.restore_multicam_history(project_id,int(current.get('revision') or 0),copy.deepcopy(snapshot['multicamChange']))
        if 'avUnlinkChange' in snapshot:
            return suite._restore_av_unlink_history(
                project_id, int(current.get('revision') or 0), copy.deepcopy(snapshot['avUnlinkChange']))
        if 'libraryChange' in snapshot:
            return suite.restore_library_organization(
                project_id, int(current.get('revision') or 0), copy.deepcopy(snapshot['libraryChange']))
        payload = dict(current)
        if 'captionDefaultChange' in snapshot:
            payload['captionDefaultHistoryChange']=copy.deepcopy(snapshot['captionDefaultChange'])
        if 'gradeChange' in snapshot:
            from editor_core.grade_edit import restored_grade
            payload['grade']=restored_grade(current,snapshot['gradeChange'])
        elif 'taskGradeCapture' in snapshot:
            payload['grade']=copy.deepcopy(snapshot['taskGradeCapture'])
        if 'mediaChange' in snapshot:
            # A library action changes one asset's presence, never later edits
            # to clips, sequences, project name, tracks, markers or settings.
            payload['mediaChange'] = copy.deepcopy(snapshot['mediaChange'])
            return suite.restore_project(project_id, ProjectRestore(
                expectedRevision=int(current.get('revision') or 0), project=payload))
        if snapshot.get("name") is not None:
            payload["name"] = snapshot["name"]
        payload["clips"] = [dict(c) for c in snapshot["clips"]]
        # Snapshot antigo (sem `tracks`) nao apaga as faixas atuais.
        if "tracks" in snapshot:
            payload["tracks"] = [dict(t) for t in snapshot["tracks"]]
        # Snapshot antigo (sem `settings`) mantem os ajustes atuais.
        if "settings" in snapshot:
            payload["settings"] = dict(snapshot["settings"] or {})
        payload["markers"] = [dict(m) for m in snapshot.get("markers", [])]
        payload["region"] = dict(snapshot.get("region") or {})
        if "sequenceState" in snapshot:
            payload["sequenceState"] = copy.deepcopy(snapshot["sequenceState"])
        return suite.restore_project(
            project_id,
            ProjectRestore(
                expectedRevision=int(current.get("revision") or 0),
                project=payload,
            ),
        )

    def commit(
        self,
        suite: Any,
        project_id: str,
        label: str,
        before: dict,
        coalesce: str | None = None,
        *,
        gesture_token: str | None = None,
    ) -> dict:
        """Fecha um grupo: `before` capturado antes da mutacao.

        `coalesce` e a chave do gesto continuo (`"volume:<clipId>"`,
        `"overlay:<clipId>:<campo>"`, ...). Se o grupo do TOPO da pilha tem
        a MESMA chave e acabou de ser gravado, os dois viram um so: fica o
        `before` do primeiro (o valor de antes do arrasto comecar) e o
        `after` do ultimo (onde o mouse parou). Um arrasto = um CTRL+Z.

        A chave carrega o ALVO, entao arrastar o volume do clipe A e depois
        o do clipe B continua sendo dois grupos. `coalesce=None` (o padrao)
        nunca funde: acao discreta e sempre um grupo proprio.
        """
        if 'transcriptCapture' in before:
            from editor_core.audio_streams import media_source_key
            original=before.pop('transcriptCapture');current=suite._load_project(project_id)
            if original.get('source')=='project':
                from editor_core.sequence_transcript import history_target
                asset=history_target(suite,current,original)
            else:
                asset=next(a for a in current['assets'] if a['assetId']==original['assetId'])
                if media_source_key(asset)!=original['sourceKey']:
                    raise ValueError('Transcript source changed before history commit')
            target=copy.deepcopy(asset.get('transcript'))
            common={'assetId':original['assetId'],'sourceKey':original['sourceKey']}
            if original.get('source')=='project':common={k:original[k] for k in ('assetId','source','sequenceId','sourceKey')}
            before['transcriptChange']={**common,'expected':target,'restore':original['value']}
            after={'revision':int(current['revision']),'transcriptChange':{
                **common,'expected':copy.deepcopy(original['value']),'restore':copy.deepcopy(target)}}
        elif 'captionDefaultCapture' in before:
            from editor_core.caption_edit import capture_default
            original=before.pop('captionDefaultCapture');current=suite.get_project(project_id)
            target=capture_default(current)
            after=self._snapshot(suite,project_id) if 'clips' in before else {'revision':int(current.get('revision') or 0)}
            if original==target and ('clips' not in before or before['clips']==after['clips']):return {}
            if original!=target:
                before['captionDefaultChange']={'expected':copy.deepcopy(target),'restore':copy.deepcopy(original)}
                after['captionDefaultChange']={'expected':copy.deepcopy(original),'restore':copy.deepcopy(target)}
        elif 'gradeCapture' in before:
            from editor_core.grade_edit import capture_grade,grade_changes,inverse_changes
            original=before.pop('gradeCapture');current=suite.get_project(project_id)
            undo=grade_changes(original,capture_grade(current))
            if not undo:return {}
            before['gradeChange']=undo
            after={'revision':int(current.get('revision') or 0),'gradeChange':inverse_changes(undo)}
        elif 'audioMixCapture' in before:
            from editor_core.audio_mix_edit import capture_mix, prepare_mix, mix_changes
            current = suite._load_project(project_id);prepare_mix(suite,current)
            original = before.pop('audioMixCapture')
            undo, redo = mix_changes(original, capture_mix(current))
            if not any(undo.values()):return {}
            before['audioMixChange'] = undo
            after = {'revision':int(current.get('revision') or 0),'audioMixChange':redo}
        elif 'masterEffectsCapture' in before:
            from editor_core.effect_stack import master_effect_state
            original=before.pop('masterEffectsCapture');current=suite.get_project(project_id)
            target=master_effect_state(current,original['assetId'])
            if original['state']==target:return {}
            before['masterEffectsChange']={'assetId':original['assetId'],
                'expected':copy.deepcopy(target),'restore':copy.deepcopy(original['state'])}
            after={'revision':int(current.get('revision') or 0),'masterEffectsChange':{
                'assetId':original['assetId'],'expected':copy.deepcopy(original['state']),
                'restore':copy.deepcopy(target)}}
        elif 'avUnlinkCapture' in before:
            from editor_core.av_links import unlink_history_changes
            current = suite._load_project(project_id)
            after = {'revision': int(current.get('revision') or 0)}
            original = before.pop('avUnlinkCapture')
            undo, redo = unlink_history_changes(original, current)
            before['avUnlinkChange'], after['avUnlinkChange'] = undo, redo
        elif 'multicamCapture' in before:
            from editor_core.multicam_edit import capture_source
            original=before.pop('multicamCapture')
            current=capture_source(suite,project_id,original['multicamId'])
            target=current['multicamCapture']
            if original==target:return {}
            before['multicamChange']=original
            after={'revision':current['revision'],'multicamChange':target}
        elif 'libraryCapture' in before:
            from editor_core.media_org import capture_library_organization, library_organization_changes
            current = suite.get_project(project_id)
            after = {'revision': int(current.get('revision') or 0)}
            original = before.pop('libraryCapture')
            undo, redo = library_organization_changes(original, capture_library_organization(current))
            if not undo['bins'] and not undo['assets']:
                return {}
            before['libraryChange'], after['libraryChange'] = undo, redo
        else:
            after = self._snapshot(suite, project_id)
            if 'taskGradeCapture' in before:
                from editor_core.grade_edit import capture_grade,grade_changes,inverse_changes
                original=before.pop('taskGradeCapture')
                changes=grade_changes(original,capture_grade(suite.get_project(project_id)))
                domains=('name','clips','tracks','settings','markers','region','sequenceState')
                if not changes and all(before.get(k)==after.get(k) for k in domains):return {}
                if changes:
                    before['gradeChange']=changes
                    after['gradeChange']=inverse_changes(changes)
                    domains=('name','clips','tracks','settings','markers','region','sequenceState')
                    if all(before.get(k)==after.get(k) for k in domains):
                        before={k:before[k] for k in ('revision','selectionState','gradeChange') if k in before}
                        after={k:after[k] for k in ('revision','selectionState','gradeChange') if k in after}
        if 'mediaChange' in before:
            aid = before['mediaChange']['assetId']
            present = any(str(asset.get('assetId') or '') == aid
                          for asset in suite.get_project(project_id).get('assets') or [])
            after['mediaChange'] = {'assetId': aid, 'present': present}
        if 'selectionState' not in after:
            after['selectionState'] = self.capture_selection(suite, project_id)
        if after["revision"] == before["revision"]:
            return {}  # nada mudou: sem grupo fantasma
        agora = self._clock()
        stack = self._undo.setdefault(project_id, [])
        if coalesce is not None and stack:
            topo = stack[-1]
            parado = agora - float(topo.get("at") or 0.0)
            continuous = bool(gesture_token and topo.get('gesture_token') == gesture_token
                              and topo['after']['revision'] == before['revision'])
            timed = not gesture_token and not topo.get('gesture_token') and parado <= GESTO_SEGUNDOS
            if topo.get("coalesce") == coalesce and (continuous or timed):
                can_merge = True
                if 'gradeChange' in before:
                    from editor_core.grade_edit import merge_grade_changes,inverse_changes
                    merged=merge_grade_changes(topo['before'].get('gradeChange',{}),before['gradeChange'])
                    if merged is None:can_merge=False
                    elif not merged:
                        stack.pop();self._redo[project_id]=[];return {}
                    else:
                        topo['before']['gradeChange']=merged
                        after['gradeChange']=inverse_changes(merged)
                if 'audioMixChange' in before:
                    from editor_core.audio_mix_edit import merge_mix_changes
                    merged = merge_mix_changes(topo['before'].get('audioMixChange', {}), before['audioMixChange'])
                    if merged is None:
                        can_merge = False
                    else:
                        topo['before']['audioMixChange'], after['audioMixChange'] = merged
                if can_merge:
                    if 'masterEffectsChange' in before:
                        topo['before']['masterEffectsChange']['expected']=copy.deepcopy(after['masterEffectsChange']['restore'])
                        after['masterEffectsChange']['expected']=copy.deepcopy(topo['before']['masterEffectsChange']['restore'])
                    topo["after"] = after
                    topo["label"] = label
                    topo["at"] = agora
                    self._redo[project_id] = []
                    return topo
        group = {
            "label": label,
            "before": before,
            "after": after,
            "coalesce": coalesce,
            "gesture_token": gesture_token,
            "at": agora,
        }
        stack.append(group)
        del stack[:-MAX_GROUPS]
        self._redo[project_id] = []
        return group

    def capture(self, suite: Any, project_id: str) -> dict:
        """Snapshot `before` (chamar antes de mutar)."""
        return self._snapshot(suite, project_id)

    def capture_task(self, suite: Any, project_id: str) -> dict:
        """Task rollback needs grade too; ordinary timeline snapshots stay scoped."""
        from editor_core.grade_edit import capture_grade
        with suite.lock:
            self._check_replay(project_id)
            snapshot=self._snapshot(suite,project_id)
            snapshot['taskGradeCapture']=capture_grade(suite.get_project(project_id))
            return snapshot

    def next_ai_label(self, project_id: str) -> str:
        self._ai_counter[project_id] = self._ai_counter.get(project_id, 0) + 1
        return f"AI TASK #{self._ai_counter[project_id]}"

    def can_undo(self, project_id: str) -> bool:
        return project_id not in self._blocked_projects and bool(self._undo.get(project_id))

    def can_redo(self, project_id: str) -> bool:
        return project_id not in self._blocked_projects and bool(self._redo.get(project_id))

    def undo(self, suite: Any, project_id: str) -> dict:
        self._check_replay(project_id)
        stack = self._undo.get(project_id) or []
        if not stack:
            raise _empty("Nada a desfazer.")
        group = stack[-1]
        self._restore(suite, project_id, group["before"])
        self._restored_selection[project_id] = copy.deepcopy(group['before'].get('selectionState'))
        # Gravação recusada mantém o estado e a ação disponível para tentar
        # novamente. As pilhas só avançam depois do commit em disco.
        stack.pop()
        # O novo topo nao pode receber o proximo arrasto: se o usuario desfaz
        # e mexe de novo, isso e uma acao NOVA, nao a continuacao da antiga.
        if stack:
            stack[-1]["coalesce"] = None
        self._redo.setdefault(project_id, []).append(group)
        return group

    def redo(self, suite: Any, project_id: str) -> dict:
        self._check_replay(project_id)
        stack = self._redo.get(project_id) or []
        if not stack:
            raise _empty("Nada a refazer.")
        group = stack[-1]
        self._restore(suite, project_id, group["after"])
        self._restored_selection[project_id] = copy.deepcopy(group['after'].get('selectionState'))
        stack.pop()
        novo = self._undo.setdefault(project_id, [])
        novo.append(group)
        # Mesma razao do `undo`: grupo que passou por desfazer/refazer nao
        # volta a absorver gesto.
        novo[-1]["coalesce"] = None
        return group

    def states(self, project_id: str) -> dict:
        """Item 294: a linha do tempo de estados para o painel de Historico.

        O estado 0 e o inicial; cada acao aplicada vira um estado seguinte.
        `index` e a posicao ATUAL (fim da pilha de desfazer). Os estados a
        frente do atual ainda existem na pilha de refazer, entao o painel os
        mostra esmaecidos em vez de esconder: o usuario precisa ver para onde
        o "refazer" volta.
        """
        undo = self._undo.get(project_id) or []
        redo = self._redo.get(project_id) or []
        entries: list[dict] = [{"index": 0, "label": "Estado inicial", "current": False}]
        for group in undo:
            entries.append(
                {"index": len(entries), "label": str(group.get("label") or "Acao"), "current": False}
            )
        # A pilha de refazer guarda o proximo a refazer no TOPO; para listar os
        # estados futuros em ordem cronologica, ela entra invertida.
        for group in reversed(redo):
            entries.append(
                {"index": len(entries), "label": str(group.get("label") or "Acao"), "current": False}
            )
        atual = len(undo)
        if entries:
            entries[atual]["current"] = True
        return {
            "entries": entries,
            "index": atual,
            "canUndo": self.can_undo(project_id),
            "canRedo": self.can_redo(project_id),
            "recoveryMessage": self._blocked_projects.get(project_id,''),
        }

    def jump_to(self, suite: Any, project_id: str, index: int) -> dict:
        """Item 294: salta direto para um estado (clique no painel).

        Desfaz ou refaz o numero de passos necessario. O alvo e preso ao
        intervalo valido: clicar num item ja esmaecido nao pode estourar.
        """
        total = len(self.states(project_id)["entries"]) - 1
        alvo = max(0, min(int(index), total))
        atual = len(self._undo.get(project_id) or [])
        self._restored_selection.pop(project_id, None)
        while atual < alvo:
            self.redo(suite, project_id)
            atual += 1
        while atual > alvo:
            self.undo(suite, project_id)
            atual -= 1
        return dict(self.states(project_id), selectionState=self.restored_selection(project_id))

    def library_only_between(self, project_id: str, index: int) -> bool:
        undo, redo = self._undo.get(project_id) or [], self._redo.get(project_id) or []
        groups = [*undo, *reversed(redo)]
        target = max(0, min(int(index), len(groups)))
        selected = groups[min(len(undo), target):max(len(undo), target)]
        return bool(selected) and all('libraryChange' in group.get('before', {}) for group in selected)


def _empty(message: str):
    from editor_suite import EditorSuiteError  # noqa: E402

    return EditorSuiteError("HISTORY_EMPTY", message, 409)


def get_history(suite: Any) -> TaskHistory:
    """Instancia compartilhada (uma por suite/processo)."""
    history = getattr(suite, "task_history", None)
    if not isinstance(history, TaskHistory):
        history = TaskHistory()
        try:
            suite.task_history = history
        except Exception:
            pass
    return history
