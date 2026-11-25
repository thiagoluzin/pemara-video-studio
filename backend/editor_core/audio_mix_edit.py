"""Strict user mix edits and scoped, conflict-aware shared history.

Legacy loading remains tolerant. Explicit output choices never silently repair
cycles. Bus deletion accounts for routes in inactive sequences too.
"""
from __future__ import annotations
import copy
from dataclasses import dataclass, field
import json
import re

from .common import EditorSuiteError, SubmixCreate, SubmixPatch
from .edit_commands import EditCommand
from .sequences import _ensure_sequences, _sync_active_sequence
from .submix import BUS_POR_TIPO, MASTER, MAX_SUBMIXES, normalize_submixes
from .audio_registry import AUDIO_EFFECTS, MAX_AUDIO_EFFECTS, normalize_audio_values
from .effect_stack import editable_effects


def _error(message):
    raise EditorSuiteError('AUDIO_MIX_CONFLICT', message, 409)


def prepare_mix(suite, project):
    suite._ensure_tracks(project)
    suite._ensure_submixes(project)
    _ensure_sequences(project)
    _sync_active_sequence(project)


def _routes(project):
    return {json.dumps([s['sequenceId'], t['trackId']]): t
            for s in project['sequences'] for t in s.get('tracks', [])}


def capture_mix(project):
    return copy.deepcopy(dict(buses={b['id']: b for b in project['submixes']},
        routes={key: dict(present='submixId' in t, value=t.get('submixId'))
                for key, t in _routes(project).items()}))


def mix_changes(before, after):
    undo = {};redo = {}
    for scope in ('buses', 'routes'):
        undo[scope] = {};redo[scope] = {}
        for key in before[scope].keys() | after[scope].keys():
            old, new = before[scope].get(key), after[scope].get(key)
            if old != new:
                undo[scope][key] = dict(expected=copy.deepcopy(new), restore=copy.deepcopy(old))
                redo[scope][key] = dict(expected=copy.deepcopy(old), restore=copy.deepcopy(new))
    return undo, redo


def merge_mix_changes(earlier, latest):
    """Return a coalesced delta only for an uninterrupted same-field gesture."""
    if set(earlier) != {'buses', 'routes'}:
        return None
    result = copy.deepcopy(earlier)
    for scope in ('buses', 'routes'):
        for key, change in latest[scope].items():
            old = result[scope].get(key)
            if old is not None:
                if old['expected'] != change['restore']:
                    return None
                old['expected'] = copy.deepcopy(change['expected'])
            else:
                result[scope][key] = copy.deepcopy(change)
    redo = {scope: {key: dict(expected=copy.deepcopy(c['restore']), restore=copy.deepcopy(c['expected']))
                   for key,c in rows.items()} for scope,rows in result.items()}
    return result, redo


def _validate_graph(project, removed=()):
    buses = {b['id']: b for b in project['submixes']}
    if MASTER not in buses:
        _error('O Master não pode ser removido.')
    for bus in buses.values():
        output = bus.get('output') or MASTER
        if bus['id'] == MASTER:
            if output != MASTER:
                _error('O Master é a saída final e não pode ser reencaminhado.')
            continue
        seen = {bus['id']}
        while output != MASTER:
            if output not in buses:
                _error('Destino de bus inexistente; escolha outra saída.')
            if output in seen:
                _error('Este roteamento cria um ciclo entre buses.')
            seen.add(output)
            output = buses[output].get('output') or MASTER
    for track in _routes(project).values():
        default = BUS_POR_TIPO.get(track.get('kind'), MASTER)
        destination = track.get('submixId') or (default if default in buses else MASTER)
        if destination in removed:
            _error('Uma faixa ainda usa o bus removido; desfaça seu roteamento antes.')


def restore_mix(suite, project_id, revision, change):
    with suite.lock:
        project = suite._load_project(project_id)
        suite._check_revision(project, revision);prepare_mix(suite, project)
        current = capture_mix(project)
        for scope, entries in change.items():
            for key, entry in entries.items():
                if current[scope].get(key) != entry['expected']:
                    _error('A mixagem mudou depois desta ação; restauração recusada.')
        buses = {b['id']: b for b in project['submixes']}
        for key, entry in change['buses'].items():
            if entry['restore'] is None:
                buses.pop(key, None)
            else:
                buses[key] = copy.deepcopy(entry['restore'])
        project['submixes'] = list(buses.values())
        routes = _routes(project)
        for key, entry in change['routes'].items():
            if key not in routes or entry['restore'] is None:
                _error('A sequência/faixa do roteamento não existe mais.')
            target = entry['restore']
            if target['present']:
                routes[key]['submixId'] = target['value']
            else:
                routes[key].pop('submixId', None)
        _validate_graph(project, set(current['buses']) - set(buses))
        project['submixes'] = normalize_submixes(project['submixes'])
        return suite._save_project(project)


def _effects(raw, owner):
    if not isinstance(raw, list) or len(raw) > MAX_AUDIO_EFFECTS:
        _error('A cadeia de áudio excede o limite de efeitos.')
    entries = editable_effects(raw, owner)
    if len(entries) != len(raw):
        _error('Efeito de áudio inválido.')
    for entry in entries:
        if entry.get('type') not in AUDIO_EFFECTS:
            _error('Efeito de áudio desconhecido.')
        entry['params'] = normalize_audio_values(entry['type'], entry.get('params') or {})
    return entries


@dataclass
class AudioMixCommand(EditCommand):
    operation: str = 'patch'
    target: str = ''
    changes: dict = field(default_factory=dict)
    label: str = 'Editar mixagem'

    def run(self, suite, project_id, revision):
        with suite.lock:
            project = suite._load_project(project_id)
            suite._check_revision(project, revision);prepare_mix(suite, project)
            buses = {b['id']: b for b in project['submixes']}
            payload = copy.deepcopy(self.changes)
            if self.operation == 'create':
                if not re.fullmatch('[a-z0-9_]{1,32}', self.target) or self.target in buses:
                    _error('Identidade de bus inválida ou já existente.')
                if len(buses) >= MAX_SUBMIXES:
                    _error('Limite de buses atingido.')
                spec = SubmixCreate(expectedRevision=revision, id=self.target, **payload)
                item = spec.model_dump(exclude_none=True);item.pop('expectedRevision')
                item.setdefault('output', MASTER)
                if 'effects' in item:item['effects'] = _effects(item['effects'], self.target)
                project['submixes'].append(item)
            elif self.operation == 'patch':
                if self.target not in buses:_error('Bus não encontrado.')
                spec = SubmixPatch(expectedRevision=revision, **payload)
                item = spec.model_dump(exclude_none=True);item.pop('expectedRevision')
                if 'effects' in item:item['effects'] = _effects(item['effects'], self.target)
                buses[self.target].update(item)
            elif self.operation == 'remove':
                if self.target == MASTER:_error('O Master não pode ser removido.')
                if self.target not in buses:_error('Bus não encontrado.')
                project['submixes'] = [b for b in project['submixes'] if b['id'] != self.target]
                for bus in project['submixes']:
                    if bus.get('output') == self.target:bus['output'] = MASTER
                for track in _routes(project).values():
                    default = BUS_POR_TIPO.get(track.get('kind'), MASTER)
                    if (track.get('submixId') or default) == self.target:
                        track['submixId'] = default if default in buses and default != self.target else MASTER
            elif self.operation == 'route':
                destination = payload.get('submixId')
                if destination not in buses:_error('Destino de bus inexistente.')
                track = next((t for t in project['tracks'] if t['trackId'] == self.target), None)
                if track is None:_error('Faixa não encontrada.')
                track['submixId'] = destination
            else:
                _error('Operação de mixagem desconhecida.')
            _validate_graph(project)
            project['submixes'] = normalize_submixes(project['submixes'])
            return suite._decorate_project(suite._save_project(project))
