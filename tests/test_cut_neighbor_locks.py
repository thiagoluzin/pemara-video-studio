"""A neighbor's audio lane can be locked while the clicked target is unlocked."""
import pytest
from tests.test_generated_proxy_audio import bilingual as shared_bilingual
from editor_suite import SourceAVAssembly, ClipPatch, TrackPatch, ClipRoll, ClipSlide, EditorSuiteError

bilingual = shared_bilingual


@pytest.mark.parametrize('mode', ['roll', 'slide'])
@pytest.mark.parametrize('lock', ['clip', 'track'])
def test_neighbor_partner_lock_refuses_whole_temporal_edit(bilingual, mode, lock):
    suite, pid, asset, _ = bilingual
    def pair(at, lane):
        before = {c['clipId'] for c in suite.get_project(pid)['clips']}
        p = suite.assemble_source_av(pid, SourceAVAssembly(expectedRevision=suite.get_project(pid)['revision'],
            assetId=asset['assetId'], sourceStart=.3, sourceEnd=1.5, atSeconds=at,
            audioStream=1, audioTrackId=lane))
        return [c for c in p['clips'] if c['clipId'] not in before]
    if mode == 'roll':
        target_pair = pair(0, 'voice'); neighbor = pair(1.2, 'music')
    else:
        neighbor = pair(0, 'music'); target_pair = pair(1.2, 'voice'); pair(2.4, 'music')
    target = next(c for c in target_pair if c['avLinkRole'] == 'video')
    partner = next(c for c in neighbor if c['avLinkRole'] == 'audio')
    revision = suite.get_project(pid)['revision']
    if lock == 'clip': suite.patch_clip(pid, partner['clipId'], ClipPatch(expectedRevision=revision, locked=True))
    else: suite.patch_track(pid, 'music', TrackPatch(expectedRevision=revision, locked=True))
    before = suite._project_path(pid).read_bytes(); revision = suite.get_project(pid)['revision']
    with pytest.raises(EditorSuiteError) as error:
        if mode == 'roll': suite.roll_clip(pid, target['clipId'], ClipRoll(expectedRevision=revision, delta=.2))
        else: suite.slide_clip(pid, target['clipId'], ClipSlide(expectedRevision=revision, delta=.2))
    assert error.value.code == ('CLIP_LOCKED' if lock == 'clip' else 'TRACK_LOCKED')
    assert suite._project_path(pid).read_bytes() == before
