"""Actual Inspector route, shared undo/redo and refusal with QML signals."""
import json
from PySide6.QtCore import QObject
from PySide6.QtTest import QTest
from editor_suite import ClipCreate, ProjectCreate, TrackPatch
from tests.test_tracks import _inject_asset
from tests.test_commands_desktop import stage as shared_stage

stage = shared_stage


def setup_scene(stage):
    s = stage['suite']
    pid = s.create_project(ProjectCreate(name='Variante no inspetor'))['projectId']
    for aid in ('originalaudio','processedone'):
        _inject_asset(s, pid, aid, 'audio', 10)
    path = s.projects_root / pid / 'project.json'
    data = json.loads(path.read_bytes())
    for item in data['assets']:
        item['hasAudio'] = True
    data['assets'][-1].update(source='audio-process',sourceAssetId='originalaudio')
    path.write_text(json.dumps(data),encoding='utf-8')
    result = s.add_clip(pid,ClipCreate(expectedRevision=s.get_project(pid)['revision'],track='music',
        assetId='originalaudio',sourceStart=2,sourceEnd=4,timelineStart=3,volume=.25,speed=2))
    cid = result['clips'][0]['clipId']
    assert stage['projectController'].openProject(pid)
    stage['timelineController'].selectClip(cid)
    QTest.qWait(30)
    button = stage['win'].findChild(QObject,'useLatestAudioVariant')
    assert button and button.property('enabled')
    return pid,cid,button


def test_inspector_variant_updates_current_selection_and_history(stage):
    pid,cid,button = setup_scene(stage)
    s,ctl = stage['suite'],stage['timelineController']
    old = s.get_project(pid)['clips'][0]
    button.clicked.emit()
    QTest.qWait(30)
    assert s.get_project(pid)['clips'] == [{**old,'assetId':'processedone'}]
    assert ctl.selectedClipId == cid
    actual = next(c for lane in ctl.tracks for c in lane['clips'] if c['clipId'] == cid)
    assert actual['assetId'] == 'processedone' and actual['volume'] == .25
    assert ctl.canUndo()
    assert ctl.undoLast()['ok']
    assert s.get_project(pid)['clips'] == [old]
    assert ctl.redoLast()['ok']
    assert not stage['warnings']


def test_inspector_variant_refusal_shows_error_and_preserves_locked_lane(stage):
    pid,cid,button = setup_scene(stage)
    s,ctl = stage['suite'],stage['timelineController']
    s.patch_track(pid,'music',TrackPatch(expectedRevision=s.get_project(pid)['revision'],locked=True))
    ctl.refresh()
    path = s.projects_root/pid/'project.json'
    before = path.read_bytes()
    errors = []
    stage['audioController'].errorOccurred.connect(errors.append)
    button.clicked.emit()
    QTest.qWait(30)
    assert path.read_bytes() == before
    assert errors and 'travada' in errors[0]
    assert 'travada' in stage['win'].property('lastError'), 'Recusa deve aparecer na mensagem visível da janela'
    assert not ctl.canUndo()
    assert not stage['warnings']
