"""Decoder decisions have no player ID: ambiguity must never become hardware proof."""
from types import SimpleNamespace
from PySide6.QtCore import QObject, QUrl, Signal, QtMsgType, QCoreApplication
from PySide6.QtGui import QGuiApplication
from shiboken6 import delete
from desktop.controllers import decoder_acceleration as module

_APP=None
class Source(QObject):
    sourceChanged=Signal()
    def __init__(self):
        super().__init__();self.url=QUrl()
    def source(self):return self.url
    def open(self,name):self.url=QUrl.fromLocalFile(name) if name else QUrl();self.sourceChanged.emit()

def make():
    global _APP
    _APP=QGuiApplication.instance() or QGuiApplication([])
    a,b=Source(),Source();first,second=module.DecoderAccelerationMonitor(),module.DecoderAccelerationMonitor()
    first.attach_player(a);second.attach_player(b)
    return a,b,first,second

def message(text):
    module._message_handler(QtMsgType.QtDebugMsg,SimpleNamespace(category=module._CATEGORY),text)

def hardware():
    for line in ('Found potential codec "h264" for hw accel 7','Checking HW context: d3d11va','Selected format 171 for hw 7'):message(line)
    QCoreApplication.processEvents()

def cleanup(items):
    for item in items:delete(item)

def test_global_hardware_decision_cannot_be_attributed_to_two_loaded_players():
    items=make();a,b,first,second=items
    try:
        a.open('first.mp4');b.open('other.mkv');hardware()
        assert first.state==second.state=='unknown'
        assert 'vários players' in first.detail and 'não confirmada' in first.detail
    finally:cleanup(items)

def test_single_source_decision_belongs_only_to_its_registered_player():
    items=make();a,b,first,second=items
    try:
        a.open('first.mp4');hardware()
        assert first.state=='hardware' and first.backend=='d3d11va' and second.state=='unknown'
        b.open('other.mkv')
        assert first.state==second.state=='unknown'
        b.open('');hardware()
        assert first.state=='hardware' and second.state=='unknown'
    finally:cleanup(items)

def test_queued_decoder_message_is_rejected_after_another_source_opens():
    items=make();a,b,first,second=items
    try:
        a.open('first.mp4');hardware();message('Selected format with no conversion 0')
        b.open('other.mkv');QCoreApplication.processEvents()
        assert first.state==second.state=='unknown'
    finally:cleanup(items)

def test_software_fallback_explains_backend_evidence_without_claiming_nvenc():
    items=make();a,b,first,second=items
    try:
        a.open('cpu.mkv');message('No hw acceleration found for codec id 33');message('Selected format with no conversion 0');QCoreApplication.processEvents()
        assert first.state=='software' and second.state=='unknown'
        assert 'não encontrou aceleração compatível' in first.detail and 'exportação é independente' in first.detail
    finally:cleanup(items)


def test_no_hardware_support_requires_an_actual_decoded_frame_before_software_claim():
    items=make();a,b,first,second=items
    try:
        a.open('cpu.mkv');message('No hw acceleration found for codec id 33');QCoreApplication.processEvents()
        assert first.state=='unknown'
        first.decoded_frame(SimpleNamespace(isValid=lambda:False));assert first.state=='unknown'
        first.decoded_frame(SimpleNamespace(isValid=lambda:True));assert first.state=='software'
        first.reset();assert first.state=='unknown'
        first.decoded_frame(SimpleNamespace(isValid=lambda:True));assert first.state=='unknown'
        message('No hw acceleration found for codec id 33');QCoreApplication.processEvents()
        assert first.state=='software'
    finally:cleanup(items)


def test_selected_hardware_without_current_codec_and_backend_mapping_is_not_proof():
    items=make();a,b,first,second=items
    try:
        a.open('first.mp4');message('Selected format 171 for hw 7');QCoreApplication.processEvents()
        assert first.state=='unknown'
        hardware();assert first.state=='hardware'
        a.open('new.mp4');message('Selected format 171 for hw 7');QCoreApplication.processEvents()
        assert first.state=='unknown'
    finally:cleanup(items)
