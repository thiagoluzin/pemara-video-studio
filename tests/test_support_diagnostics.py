"""Support diagnostics retain actionable context without credentials."""
import json
import zipfile

import pytest

from app.logging_setup import setup_logging, get_logger, log_exception


def test_log_exception_removes_credentials_and_preserves_operation(tmp_path):
    logs = setup_logging(tmp_path/'data')
    try:
        raise RuntimeError('provider https://user:private-password@host/v1?api_key=private-key '
                           'Authorization: Bearer private-bearer {"access_token":"private-token"}')
    except RuntimeError as exc:
        log_exception('copilot', 'proposal-apply revision=7', exc)
    content = (logs/'copilot.log').read_text(encoding='utf-8')
    for secret in ('private-password', 'private-key', 'private-bearer', 'private-token'):
        assert secret not in content
    assert 'proposal-apply revision=7' in content and 'Traceback' in content


def test_known_key_is_removed_from_unlabelled_format_args_and_exception(tmp_path):
    from app.log_safety import register_secret
    register_secret('opaque-support-sentinel-123')
    logs = setup_logging(tmp_path/'data')
    get_logger('pvs').warning('failed route %s for operation render-start', 'opaque-support-sentinel-123')
    assert 'opaque-support-sentinel-123' not in (logs/'pvs.log').read_text(encoding='utf-8')
    assert 'operation render-start' in (logs/'pvs.log').read_text(encoding='utf-8')


def test_broken_configuration_does_not_disable_logging(tmp_path, monkeypatch):
    import config
    def fail():
        raise RuntimeError('unreadable configuration')
    monkeypatch.setattr(config, 'load_config', fail)
    logs = setup_logging(tmp_path/'data')
    get_logger('pvs').error('operation=settings-read unavailable')
    assert 'operation=settings-read unavailable' in (logs/'pvs.log').read_text(encoding='utf-8')


def test_bundle_sanitizes_legacy_logs_and_excludes_config_media_and_environment(tmp_path, monkeypatch):
    from app.support_bundle import export_support_bundle
    data = tmp_path/'profile'/'data'
    logs = setup_logging(data)
    (logs/'render.log.1').write_text('render failed api_key="legacy-private-value" operation=export jobId=17', encoding='utf-8')
    (data.parent/'config.json').write_text('{"api_key":"config-private-value"}', encoding='utf-8')
    (logs/'private.wav').write_bytes(b'private media')
    monkeypatch.setenv('PRIVATE_SUPPORT_SENTINEL', 'environment-private-value')
    output = tmp_path/'suporte com acento ç.zip'
    result = export_support_bundle(data, output, {'operation':'support-export','password':'metadata-private-value'})
    assert result['ok'] and output.is_file()
    with zipfile.ZipFile(output) as archive:
        assert set(archive.namelist()) == {'manifest.json','logs/pvs.log','logs/render.log','logs/copilot.log','logs/render.log.1'}
        combined = b'\n'.join(archive.read(name) for name in archive.namelist()).decode('utf-8')
        for secret in ('legacy-private-value','config-private-value','environment-private-value','metadata-private-value'):
            assert secret not in combined
        assert 'jobId=17' in combined and 'support-export' in combined
        assert json.loads(archive.read('manifest.json'))['schemaVersion'] == 1


def test_bundle_refuses_existing_path_and_cleans_its_staging_after_failure(tmp_path, monkeypatch):
    from app.support_bundle import export_support_bundle
    output = tmp_path/'kept.zip'
    output.write_bytes(b'keep my file')
    with pytest.raises(FileExistsError):
        export_support_bundle(tmp_path/'data', output, {})
    assert output.read_bytes() == b'keep my file'
    before = set(tmp_path.iterdir())
    def fail(*args, **kwargs):
        raise OSError('destination unavailable')
    monkeypatch.setattr(zipfile.ZipFile, 'writestr', fail)
    with pytest.raises(OSError):
        export_support_bundle(tmp_path/'data', tmp_path/'new.zip', {})
    assert set(tmp_path.iterdir()) == before


def test_diagnostics_are_available_even_when_the_active_project_is_broken(tmp_path):
    from PySide6.QtGui import QGuiApplication
    from desktop.controllers.app_controller import AppController
    app = QGuiApplication.instance() or QGuiApplication([])
    assert app
    class BrokenSuite:
        root = tmp_path/'data'
        def get_project(self, _pid):
            raise OSError('cannot read project api_key=broken-private-secret')
    controller = AppController(BrokenSuite(), BrokenSuite.root)
    controller._current_project_id = 'broken-project'
    try:
        output = tmp_path/'broken-project.zip'
        result = controller.exportDiagnostics(str(output))
        assert result['ok']
        with zipfile.ZipFile(output) as archive:
            manifest = json.loads(archive.read('manifest.json'))
            assert 'cannot read project' in manifest['metadata']['projectError']
            assert 'broken-private-secret' not in json.dumps(manifest)
    finally:
        controller._timer.stop()
        controller._media_dependencies.shutdown()


def test_failed_edit_logs_the_actual_operation_and_project_without_mutating(ctl):
    from editor_core.edit_commands import SetClipFieldsCommand
    suite, timeline, pid = ctl
    before = suite._project_path(pid).read_bytes()
    index = timeline.historyIndex
    assert not timeline._execute(SetClipFieldsCommand(clip_id='missing-clip-123', fields={'volume': .5}))
    content = (suite.root.parent/'logs/pvs.log').read_text(encoding='utf-8')
    assert 'operation=SetClipFieldsCommand' in content and 'project='+pid in content and 'Traceback' in content
    assert suite._project_path(pid).read_bytes() == before and timeline.historyIndex == index


from tests.test_timeline_edicao import ctl as shared_ctl  # noqa: E402

ctl = shared_ctl
