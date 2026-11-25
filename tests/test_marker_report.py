from __future__ import annotations

import csv
import io
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
for path in (ROOT, ROOT / 'backend'):
    sys.path.insert(0, str(path))

from app.bootstrap import create_suite, shutdown_suite  # noqa: E402
from editor_core.common import EditorSuiteError  # noqa: E402
from editor_core.marker_report import HEADERS, marker_csv  # noqa: E402
from editor_suite import MarkerCreate, ProjectCreate  # noqa: E402


@pytest.fixture
def project(tmp_path, monkeypatch):
    import config
    monkeypatch.setattr(config, 'CONFIG_PATH', tmp_path / 'config.json')
    config.update_config(ai={'mode': 'none'})
    suite = create_suite(tmp_path / 'editor_suite')
    pid = suite.create_project(ProjectCreate(name='Revisão, São Paulo'))['projectId']
    for time, label in [(3.0, 'Último'), (1.0, '=1+1')]:
        suite.add_marker(pid, MarkerCreate(expectedRevision=suite.get_project(pid)['revision'], time=time,
                                          label=label, description='Linha 1\nLinha 2, "aspas"', kind='review', duration=0.5))
    yield suite, pid
    shutdown_suite(suite)


def test_csv_export_has_unicode_sorted_markers_frames_and_no_mutation(project, tmp_path):
    suite, pid = project
    source = suite._project_path(pid)
    before = source.read_bytes()
    output = tmp_path / 'revisão.csv'
    result = suite.export_markers_csv(pid, str(output))
    assert result['markers'] == 2 and result['bytes'] == output.stat().st_size
    assert output.read_bytes().startswith(b'\xef\xbb\xbf')
    with output.open(encoding='utf-8-sig', newline='') as stream:
        rows = list(csv.DictReader(stream))
    assert list(rows[0]) == list(HEADERS)
    assert rows[0]['Projeto'] == 'Revisão, São Paulo'
    assert rows[0]['Nome'] == "'=1+1"
    assert rows[0]['Descrição'] == 'Linha 1\nLinha 2, "aspas"'
    assert rows[0]['Estado'] == 'pending'
    assert rows[0]['Início (s)'] == '1.000000'
    assert rows[0]['Fim (s)'] == '1.500000'
    assert rows[0]['Quadro inicial'] == '30' and rows[0]['Quadro final'] == '45'
    assert rows[1]['Nome'] == 'Último'
    assert source.read_bytes() == before
    assert not list(tmp_path.glob('.pvs-markers-*'))


@pytest.mark.parametrize('name', ['arquivo.mp4', '', 'https://example.com/report.csv'])
def test_invalid_output_path_is_rejected(project, name):
    suite, pid = project
    with pytest.raises(EditorSuiteError) as error:
        suite.export_markers_csv(pid, name)
    assert error.value.code == 'INVALID_OUTPUT_PATH'


def test_overwrite_is_explicit_and_internal_project_paths_are_protected(project, tmp_path):
    suite, pid = project
    output = tmp_path / 'report.csv'
    output.write_bytes(b'user content')
    with pytest.raises(EditorSuiteError) as error:
        suite.export_markers_csv(pid, str(output))
    assert error.value.code == 'OUTPUT_EXISTS' and output.read_bytes() == b'user content'
    suite.export_markers_csv(pid, str(output), overwrite=True)
    assert output.read_bytes() != b'user content'
    with pytest.raises(EditorSuiteError) as error:
        suite.export_markers_csv(pid, str(suite.root / 'report.csv'), overwrite=True)
    assert error.value.code == 'PROTECTED_OUTPUT_PATH'
    assert not list(tmp_path.glob('.pvs-markers-*'))


def test_atomic_failure_preserves_previous_report(project, tmp_path, monkeypatch):
    import editor_core.marker_report as module
    suite, pid = project
    output = tmp_path / 'report.csv'
    output.write_bytes(b'original')

    def denied(*args):
        raise PermissionError('test denied')

    monkeypatch.setattr(module.os, 'replace', denied)
    with pytest.raises(EditorSuiteError) as error:
        suite.export_markers_csv(pid, str(output), overwrite=True)
    assert error.value.code == 'OUTPUT_WRITE_FAILED'
    assert output.read_bytes() == b'original' and not list(tmp_path.glob('.pvs-markers-*'))


@pytest.mark.parametrize('text', ['=1+1', '+1', '-1', '@SUM(1)', '\t =1+1'])
def test_formula_escape_covers_all_text_columns(text):
    project = {'name': text, 'markers': [{key: text for key in ('markerId', 'label', 'description', 'kind', 'color', 'status', 'clipId', 'url')} ]}
    row = list(csv.reader(io.StringIO(marker_csv(project).decode('utf-8-sig'))))[1]
    assert all(value == "'" + text for value in row[:9])
    assert row[9] == '0.000000'


@pytest.mark.parametrize('time', [float('nan'), float('inf'), -1, 'invalid'])
def test_invalid_times_never_export_as_zero(time):
    with pytest.raises(EditorSuiteError) as error:
        marker_csv({'markers': [{'time': time}]})
    assert error.value.code == 'INVALID_MARKER_TIME'


def test_frame_boundary_uses_same_rounding_as_timeline():
    raw = marker_csv({'settings': {'fps': 30}, 'markers': [{'time': 5.033333}]})
    rows = list(csv.DictReader(io.StringIO(raw.decode('utf-8-sig'))))
    assert rows[0]['Quadro inicial'] == '151'


def test_no_markers_produces_header_and_oversized_data_is_rejected():
    assert len(list(csv.reader(io.StringIO(marker_csv({}).decode('utf-8-sig'))))) == 1
    with pytest.raises(EditorSuiteError) as error:
        marker_csv({'markers': [{'time': 0}] * 501})
    assert error.value.code == 'TOO_MANY_MARKERS'
    with pytest.raises(EditorSuiteError) as error:
        marker_csv({'markers': [{'description': 'á' * (5 * 1024 * 1024)}]})
    assert error.value.code == 'REPORT_TOO_LARGE'
