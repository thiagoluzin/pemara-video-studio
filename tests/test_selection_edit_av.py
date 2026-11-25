import pytest
from PySide6.QtGui import QGuiApplication
from tests.test_generated_proxy_audio import bilingual as shared_bilingual
from desktop.controllers.timeline_controller import TimelineController
from editor_suite import SourceAVAssembly, ClipCreate

bilingual = shared_bilingual


@pytest.mark.parametrize('member', [0, 1])
def test_grouped_move_and_copy_preserve_linked_audio_and_independent_identity(bilingual, member):
    app = QGuiApplication.instance() or QGuiApplication([])
    assert app
    suite, pid, asset, _ = bilingual
    p = suite.assemble_source_av(pid, SourceAVAssembly(expectedRevision=suite.get_project(pid)['revision'],
        assetId=asset['assetId'], sourceStart=.3, sourceEnd=1.5, audioStream=1, audioTrackId='voice'))
    suite.add_clip(pid, ClipCreate(expectedRevision=p['revision'], track='video', assetId=asset['assetId'], timelineStart=4))
    controller = TimelineController(suite); controller.setProjectId(pid); controller.setSnapEnabled(False)
    clips = suite.get_project(pid)['clips']
    related = [c for c in clips if c.get('avLinkId')]
    other = next(c for c in clips if not c.get('avLinkId'))
    anchor = related[member]['clipId']
    controller.selectClip(anchor); controller.addToSelection(other['clipId'])
    assert controller.groupSelected()
    controller.selectClip(anchor)
    assert len(controller.selectedClipIds) == 3
    assert controller.dragBegin(anchor); assert controller.dragTo(1) == 1; assert controller.dragCommit()
    moved = suite.get_project(pid)['clips']
    assert sorted(c['timelineStart'] for c in moved) == [1, 1, 5]
    audio = next(c for c in moved if c.get('avLinkRole') == 'audio')
    video = next(c for c in moved if c.get('avLinkRole') == 'video')
    assert audio['audioStream'] == 1 and audio['avLinkId'] == video['avLinkId']
    assert controller.copySelected() and controller.pasteAt(8)
    copied = [c for c in suite.get_project(pid)['clips'] if c['clipId'] in controller.selectedClipIds]
    assert len(copied) == 3 and sorted(c['timelineStart'] for c in copied) == [8, 8, 12]
    assert copied[0]['groupId'] != moved[0]['groupId']
    copy_audio = next(c for c in copied if c.get('avLinkRole') == 'audio')
    copy_video = next(c for c in copied if c.get('avLinkRole') == 'video')
    assert copy_audio['avLinkId'] == copy_video['avLinkId'] != audio['avLinkId']
    assert copy_audio['audioStream'] == 1
