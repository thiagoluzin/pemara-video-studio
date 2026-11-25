"""Proxy replacement must preserve the current generation and live decoder."""
import hashlib
from pathlib import Path
import sys

TREE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(TREE), str(TREE / 'backend'), str(TREE / 'tests')]
import pytest  # noqa: E402
from PySide6.QtCore import QObject, QUrl  # noqa: E402
from test_commands_desktop import evaluate  # noqa: E402
from test_media_remove_qml import wait  # noqa: E402
from test_source_assembly_qml import stage as shared_stage, files as shared_files, open_source  # noqa: E402
from editor_core.common import EditorSuiteError  # noqa: E402
from test_media_relink import case as shared_case  # noqa: E402

stage, files, case = shared_stage, shared_files, shared_case
pytestmark = pytest.mark.ffmpeg


def decoder_color(source, blue):
    sink = source.findChild(QObject, 'sourceVideoOutput').property('videoSink')
    frame = sink.videoFrame()
    if not frame.isValid():
        return False
    image = frame.toImage()
    if image.isNull():
        return False
    color = image.pixelColor(image.width() // 2, image.height() // 2)
    return (color.blue() > 180 and color.red() < 40) if blue else (color.red() > 180 and color.blue() < 40)


def test_live_proxy_replacement_publishes_a_new_generation(stage, files, tmp_path):
    _, assets, _, source, mp = open_source(stage, files, tmp_path)
    aid = assets[0]['assetId']
    ctl = stage['mediaController']
    assert ctl.attachProxyFile(aid, QUrl.fromLocalFile(str(files['replacement'])).toString())
    first = Path(ctl.playablePath(aid))
    wait(lambda: Path(QUrl(mp.property('source')).toLocalFile()) == first
         and evaluate(stage, 'sourceMonitor.pendingReload === null'))
    wait(lambda: decoder_color(source, blue=True))
    digest = hashlib.sha256(first.read_bytes()).hexdigest()
    evaluate(stage, 'sourceMonitor.irPara(1)')
    wait(lambda: mp.property('position') == 1000)
    assert ctl.attachProxyFile(aid, QUrl.fromLocalFile(str(files['original'])).toString())
    second = Path(ctl.playablePath(aid))
    assert second != first
    wait(lambda: Path(QUrl(mp.property('source')).toLocalFile()) == second
         and evaluate(stage, 'sourceMonitor.pendingReload === null') and mp.property('position') == 1000)
    wait(lambda: decoder_color(source, blue=False))
    assert first.exists() and hashlib.sha256(first.read_bytes()).hexdigest() == digest
    assert source.property('assetId') == aid and not stage['warnings']


def test_failed_proxy_replacement_preserves_the_existing_file_and_project(stage, files, tmp_path):
    pid, assets, _, _, _ = open_source(stage, files, tmp_path)
    aid = assets[1]['assetId']  # This proxy is not open in either decoder.
    suite = stage['suite']
    suite.attach_proxy(pid, aid, files['replacement'])
    proxy, _ = suite.proxy_path(pid, aid)
    digest = hashlib.sha256(proxy.read_bytes()).hexdigest()
    document = suite._project_path(pid).read_bytes()
    with pytest.raises(EditorSuiteError):
        suite.attach_proxy(pid, aid, files['corrupt'])
    assert suite._project_path(pid).read_bytes() == document
    assert proxy.exists() and hashlib.sha256(proxy.read_bytes()).hexdigest() == digest
    assert suite.proxy_path(pid, aid)[0] == proxy


def test_proxy_save_failure_preserves_old_generation_and_removes_uncommitted_copy(case, monkeypatch):
    suite, pid, aid, document, _, files = case
    suite.attach_proxy(pid, aid, files['replacement'])
    old, _ = suite.proxy_path(pid, aid)
    digest = hashlib.sha256(old.read_bytes()).hexdigest()
    before = document.read_bytes()
    entries = set(old.parent.iterdir())
    def fail(project):
        raise OSError('falha de gravação privada')
    monkeypatch.setattr(suite, '_save_project', fail)
    with pytest.raises(EditorSuiteError):
        suite.attach_proxy(pid, aid, files['original'])
    assert document.read_bytes() == before
    assert set(old.parent.iterdir()) == entries
    assert hashlib.sha256(old.read_bytes()).hexdigest() == digest


def test_exception_after_proxy_commit_preserves_both_referenced_generations(case, monkeypatch):
    suite, pid, aid, _, _, files = case
    suite.attach_proxy(pid, aid, files['replacement'])
    old, _ = suite.proxy_path(pid, aid)
    original = suite._save_project
    def save(project):
        original(project)
        raise RuntimeError('falha inesperada posterior ao commit')
    monkeypatch.setattr(suite, '_save_project', save)
    with pytest.raises(EditorSuiteError):
        suite.attach_proxy(pid, aid, files['original'])
    current, _ = suite.proxy_path(pid, aid)
    assert current != old and current.is_file() and old.is_file()
    assert hashlib.sha256(current.read_bytes()).hexdigest() == hashlib.sha256(files['original'].read_bytes()).hexdigest()


def test_asset_relinked_during_proxy_copy_rejects_stale_publication(case, monkeypatch):
    suite, pid, aid, _, _, files = case
    original = suite._probe
    def probe(path):
        result = original(path)
        if path.name.endswith('_custom.mp4'):
            from editor_core.common import AssetRelink
            suite.relink_media(pid, aid, AssetRelink(
                expectedRevision=suite.get_project(pid)['revision'], path=str(files['replacement'])))
        return result
    monkeypatch.setattr(suite, '_probe', probe)
    with pytest.raises(EditorSuiteError) as error:
        suite.attach_proxy(pid, aid, files['original'])
    assert error.value.code == 'MEDIA_CHANGED'
    asset = suite._asset(suite.get_project(pid), aid)
    assert asset.get('mediaGeneration') and not asset.get('proxyPath')
    assert not list((suite._project_dir(pid) / 'proxies').glob('*_custom.mp4'))


def test_source_changed_during_proxy_copy_preserves_registered_generation(case, monkeypatch, tmp_path):
    import os
    import shutil
    suite, pid, aid, document, _, files = case
    suite.attach_proxy(pid, aid, files['replacement'])
    old, _ = suite.proxy_path(pid, aid)
    before = document.read_bytes()
    origin = tmp_path / 'proxy-mutavel.mkv'
    shutil.copy2(files['original'], origin)
    probe = suite._probe
    def read(path):
        result = probe(path)
        stamp = origin.stat()
        os.utime(origin, ns=(stamp.st_atime_ns, stamp.st_mtime_ns + 1_000_000_000))
        return result
    monkeypatch.setattr(suite, '_probe', read)
    with pytest.raises(EditorSuiteError) as error:
        suite.attach_proxy(pid, aid, origin)
    assert error.value.code == 'MEDIA_CHANGED'
    assert document.read_bytes() == before and suite.proxy_path(pid, aid)[0] == old
    assert list(old.parent.glob('*_custom.mp4')) == [old]


def test_saved_revisions_keep_old_and_new_proxy_files(case):
    from editor_core.common import VersionRestore
    suite, pid, aid, _, _, files = case
    suite.attach_proxy(pid, aid, files['replacement'])
    old, _ = suite.proxy_path(pid, aid)
    first = suite.get_project(pid)['revision']
    suite.attach_proxy(pid, aid, files['original'])
    new, _ = suite.proxy_path(pid, aid)
    second = suite.get_project(pid)['revision']
    suite.restore_revision(pid, VersionRestore(expectedRevision=second, revision=first))
    assert suite.proxy_path(pid, aid)[0] == old
    suite.restore_revision(pid, VersionRestore(expectedRevision=suite.get_project(pid)['revision'], revision=second))
    assert suite.proxy_path(pid, aid)[0] == new
    assert old.is_file() and new.is_file()
    assert hashlib.sha256(old.read_bytes()).hexdigest() == hashlib.sha256(files['replacement'].read_bytes()).hexdigest()
    assert hashlib.sha256(new.read_bytes()).hexdigest() == hashlib.sha256(files['original'].read_bytes()).hexdigest()
