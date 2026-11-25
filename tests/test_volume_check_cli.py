"""A background QA failure must return through the CLI, not the bootloader."""
import json

from desktop import volume_check


def test_volume_check_import_failure_returns_json_and_nonzero(monkeypatch, capsys):
    def missing_dependency(_data_dir):
        raise ModuleNotFoundError("Missing private QA dependency")

    monkeypatch.setattr(volume_check, '_run', missing_dependency)
    assert volume_check.run('private-check') == 1
    captured = capsys.readouterr()
    assert json.loads(captured.out) == {
        'ok': False, 'mode': 'volume-check', 'error': 'Missing private QA dependency',
    }
    assert 'ModuleNotFoundError' in captured.err
