"""Verified reuse of composed interpolated pixels, not a second decoder.

All used media/runtime/font/LUT bytes are checked in the media worker. The
completed MP4 and independently reusable clean/text segments keep the existing
composition semantics; unrelated effects may conservatively invalidate them.
"""
from __future__ import annotations

import os

from .cache_policy import budget_mib, cache_lock, segment_directory, total_budget_mib
from .common import EditorSuiteError
from .preview_cache import _check, _checked_digest, _digest, _reuse_composition, prune_segments, segment_plan


def uses_interpolation(project):
    from .group_composition import sequence_dependencies
    sequences = [project, *sequence_dependencies(project).values()]
    return any(c.get('timeInterpolation', 'sampling') in ('blending', 'optical_flow', 'ai')
               for sequence in sequences for c in sequence.get('clips') or [])


def resources(suite, project, job_id):
    from .smart_export import dependencies
    suite._update_job(job_id, message='Conferindo fontes e recursos da interpolação…')
    return dependencies(suite, project, job_id)


def verify_resources(suite, project, job_id, expected):
    if resources(suite, project, job_id) != expected:
        raise EditorSuiteError('INTERPOLATION_SOURCE_CHANGED',
            'Uma fonte ou recurso da interpolação mudou. Atualize a prévia.', 409)


def prepare(suite, project, spec, job_id, work_dir, output, metadata):
    if not uses_interpolation(project):
        return None, False
    captured = resources(suite, project, job_id)
    spec['_interpolationResources'] = captured
    plan = segment_plan(suite, project, spec, metadata)
    options = {k:v for k,v in spec.items() if k not in
               ('expectedRevision', 'sourceKey', 'rebuildCache', '_interpolationResources')}
    key = _digest(('interpolated-composition-v1', [item['key'] for item in plan], options,
                   metadata.get('outputStart'), metadata.get('outputEnd')))
    details = dict(stage='composed-interpolated-frames', sourceHashesVerified=True,
                   verifiedResourceCount=len(captured), wholeReused=False)
    metadata['interpolationCache'] = details
    enabled = spec.get('segmentCache') and budget_mib(suite) and total_budget_mib(suite)
    if enabled and not spec.get('rebuildCache'):
        with cache_lock(suite, project['projectId']):
            cached = _reuse_composition(suite, job_id, suite._preview_dir(project['projectId']),
                                        output, key, cache_field='interpolationCompositionCache')
        if cached:
            metadata['interpolationCompositionCache'] = cached
            details['wholeReused'] = True
            return (captured, key, enabled), True
    return (captured, key, enabled), False


def finish(suite, project, job_id, output, metadata, state, *, verified=False):
    if state is None:
        return
    captured, key, enabled = state
    if not verified:
        verify_resources(suite, project, job_id, captured)
    if enabled:
        metadata['interpolationCompositionCache'] = dict(key=key, size=output.stat().st_size,
            sha256=_checked_digest(suite, job_id, output))


def transactional_segments(suite, project, spec, job_id, work_dir, output, metadata, command, render):
    """Unverified intermediates stay private even if the process is killed.

    Known published cache entries are linked/copied into a job-local directory.
    Only after the full source/resource recheck do new entries become visible
    to another job. A failed/canceled verification leaves the public cache as-is.
    Caller holds the project cache lock throughout this transaction.
    """
    canonical = segment_directory(suite, project['projectId'])
    staged = work_dir/'verified-interpolation-segments'
    staged.mkdir()
    plan = segment_plan(suite, project, spec, metadata)
    names = set()
    for item in plan:
        for key in (item['key'], item['cleanKey']):
            names.update((key+'.nut', key+'.json'))
    names.update(('audio-'+plan[0]['base']+'.m4a', 'audio-'+plan[0]['base']+'.json'))
    for name in sorted(names):
        _check(suite, job_id)
        path = canonical/name
        if not path.is_file() or path.is_symlink():
            continue
        target = staged/name
        try:
            os.link(path, target)
        except OSError:
            with path.open('rb') as source, target.open('xb') as destination:
                while data := source.read(1024*1024):
                    _check(suite, job_id)
                    destination.write(data)
    render(suite, project, spec, job_id, work_dir, output, metadata, command, cache_directory=staged)
    verify_resources(suite, project, job_id, spec['_interpolationResources'])
    canonical.mkdir(parents=True, exist_ok=True)
    # Data first, sidecars last; all access through this render path is locked.
    for name in sorted(names, key=lambda name:name.endswith('.json')):
        path = staged/name
        if path.is_file():
            _check(suite, job_id)
            os.replace(path, canonical/name)
    metadata['segmentCache']['bytes'] = prune_segments(canonical, budget=budget_mib(suite)*1024**2)
    return True
