"""Ordered linked A/V selection survives delete and a rejected edit."""
import pytest
from PySide6.QtGui import QGuiApplication
from tests.test_generated_proxy_audio import bilingual as shared_bilingual
from desktop.controllers.timeline_controller import TimelineController
from editor_suite import SourceAVAssembly

bilingual = shared_bilingual


@pytest.mark.parametrize('member', [0, 1])
def test_linked_pair_history_keeps_relevant_selection_and_one_action(bilingual, member):
    app = QGuiApplication.instance() or QGuiApplication([])
    assert app
    suite, pid, asset, _ = bilingual
    suite.assemble_source_av(pid, SourceAVAssembly(expectedRevision=suite.get_project(pid)['revision'],
        assetId=asset['assetId'], sourceStart=.3, sourceEnd=1.5, audioStream=1, audioTrackId='voice'))
    controller = TimelineController(suite)
    controller.setProjectId(pid)
    clips = suite.get_project(pid)['clips']
    controller.selectClip(clips[member]['clipId'])
    selected = controller.selectedClipIds
    assert len(selected) == 2
    assert controller.deleteSelected()
    assert controller.historyIndex == 1 and not suite.get_project(pid)['clips']
    assert controller.undoLast()['ok']
    assert controller.selectedClipIds == selected and suite.get_project(pid)['clips'] == clips
    assert controller.redoLast()['ok']
    assert controller.selectedClipIds == [] and not suite.get_project(pid)['clips']
