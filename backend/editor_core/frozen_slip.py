"""An observed physical-frame decision prepared outside project locks."""
from dataclasses import dataclass

from .common import EditorSuiteError
from .frame_index import _fingerprint


@dataclass(frozen=True)
class FrozenSlipAdmission:
    project_id: str
    revision: int
    clip_id: str
    desired: float
    limit: float
    fingerprint: tuple
    source_start: float

    def resolve(self, suite, project, clip, desired, limit):
        valid = (self.project_id == project['projectId'] and self.revision == project['revision']
                 and self.clip_id == clip['clipId'] and self.desired == desired and self.limit == limit)
        try:
            valid = valid and self.fingerprint == _fingerprint(
                suite._asset_local_path(project, clip['assetId']))
        except OSError:
            valid = False
        if not valid:
            raise EditorSuiteError('SLIP_FRAME_STALE',
                'O contexto ou a fonte do Slip mudou. Reabra o diálogo.', 409)
        return self.source_start


def prepare_frozen_slip(suite, project, clip, delta, cancelled):
    from .trim_ops import _frozen_source_start
    desired = max(0.0, float(clip.get('sourceStart') or 0)+delta)
    limit = max(.05, suite._clip_source_limit(project,clip))
    path = suite._asset_local_path(project,clip['assetId'])
    fingerprint = _fingerprint(path)
    start = _frozen_source_start(suite,project,clip,desired,limit,cancelled=cancelled)
    if cancelled.is_set() or fingerprint != _fingerprint(path):
        raise EditorSuiteError('SLIP_FRAME_STALE','A consulta foi cancelada ou a fonte mudou.',409)
    return FrozenSlipAdmission(project['projectId'],project['revision'],clip['clipId'],
        desired,limit,fingerprint,start)
