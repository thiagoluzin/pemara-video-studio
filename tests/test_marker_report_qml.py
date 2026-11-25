"""Janela QML real e controles novos, com dados privados de teste."""
from __future__ import annotations

import csv
import json

from PySide6.QtCore import QMetaObject, QObject, QUrl, Qt
from PySide6.QtQml import QQmlEngine, QQmlExpression
from PySide6.QtTest import QTest

from test_commands_desktop import project, evaluate, _click_project_button
pytest_plugins = ['test_commands_desktop', 'test_provider_transport']


def expression(obj, source):
    expr = QQmlExpression(QQmlEngine.contextForObject(obj), obj, source)
    value = expr.evaluate()
    assert not expr.hasError(), expr.error().toString()
    return value[0] if isinstance(value, tuple) else value


def test_csv_button_picker_and_export_preserve_edit_state(stage, tmp_path):
    ctl = project(stage)
    assert ctl.addMarkerAt(2.0)
    marker = ctl.markers[0]
    assert ctl.updateMarker(marker['markerId'], {'label': 'Revisão João', 'description': 'Corrigir cor'})
    before = stage['suite']._project_path(ctl.projectId).read_bytes()
    selected = list(ctl.selectedClipIds)
    playhead = ctl.playhead
    dialog = stage['win'].findChild(QObject, 'markersSaveCsvDialog')
    assert dialog
    expression(dialog, 'options = FileDialog.DontUseNativeDialog')
    _click_project_button(stage, 'exportMarkersCsvButton')
    QTest.qWait(60)
    assert dialog.property('visible')
    assert dialog.property('sourceProjectId') == ctl.projectId
    assert dialog.property('defaultSuffix') == 'csv'
    destination = tmp_path / 'Revisão João.csv'
    assert dialog.setProperty('selectedFile', QUrl.fromLocalFile(str(destination)))
    # Aciona o mesmo aceite QML usado pelo seletor. Arquivo real, sem stub do core.
    assert QMetaObject.invokeMethod(dialog, 'accepted', Qt.DirectConnection)
    QMetaObject.invokeMethod(dialog, 'close', Qt.DirectConnection)
    QTest.qWait(30)
    with destination.open(encoding='utf-8-sig', newline='') as stream:
        rows = list(csv.DictReader(stream))
    assert rows[0]['Nome'] == 'Revisão João'
    assert rows[0]['Quadro inicial'] == '60'
    assert ctl.playhead == playhead and list(ctl.selectedClipIds) == selected
    assert stage['suite']._project_path(ctl.projectId).read_bytes() == before
    assert not [w for w in stage['warnings'] if 'ReferenceError' in w or 'TypeError' in w]


def test_picker_rejects_export_after_project_changed(stage, tmp_path):
    ctl = project(stage)
    assert ctl.addMarkerAt(1.0)
    dialog = stage['win'].findChild(QObject, 'markersSaveCsvDialog')
    assert dialog
    expression(dialog, 'options = FileDialog.DontUseNativeDialog')
    _click_project_button(stage, 'exportMarkersCsvButton')
    ctl.setProperty('projectId', '')
    destination = tmp_path / 'wrong-project.csv'
    dialog.setProperty('selectedFile', QUrl.fromLocalFile(str(destination)))
    QMetaObject.invokeMethod(dialog, 'accepted', Qt.DirectConnection)
    QMetaObject.invokeMethod(dialog, 'close', Qt.DirectConnection)
    assert not destination.exists()


def test_dsh_settings_preserve_actual_gateway_port_and_selected_model(stage, monkeypatch):
    controller = stage['settingsController']
    assert controller.saveAi('cloud', 'dsh', 'http://127.0.0.1:18905/v1', 'test-gateway-key', 'combo:editor')
    evaluate(stage, 'settingsDialog.open()')
    QTest.qWait(40)
    settings = evaluate(stage, 'settingsDialog')
    assert expression(settings, 'currentCloud.id') == 'dsh'
    assert expression(settings, 'cur.ai.base_url') == 'http://127.0.0.1:18905/v1'
    assert expression(settings, 'modelIds[modelIndex]') == 'combo:editor'
    assert controller.currentSettings()['ai']['api_key'] != 'test-gateway-key'
    assert 'online' in expression(settings, 'currentCloud.note')
    assert expression(settings, 'cur.ai.has_api_key') is True
    evaluate(stage, 'settingsDialog.close()')


def test_dsh_model_refresh_retains_selection_and_distinguishes_namespaces(stage, gateway, monkeypatch):
    # Isola a atualização explícita do catálogo das sondagens periódicas do
    # painel. A requisição do botão continua usando o transporte HTTP real.
    monkeypatch.setattr(stage['suite'], '_refresh_models_async', lambda: None)
    provider, handler = gateway
    settings = provider.settings
    model = 'publisher-b/free'
    controller = stage['settingsController']
    assert controller.saveAi('cloud', 'dsh', settings.base_url, settings.api_key, model)
    evaluate(stage, 'settingsDialog.open()')
    QTest.qWait(40)
    dialog = evaluate(stage, 'settingsDialog')
    assert expression(dialog, 'modelLabels[modelIndex]') == model
    handler.replies.append((200, json.dumps({'data': [{'id': 'publisher-a/free'}, {'id': model}]}), 'application/json'))
    expression(dialog, 'atualizarModelos()')
    assert expression(dialog, 'modelIds[modelIndex]') == model
    assert expression(dialog, 'modelLabels.join(";")') == 'publisher-a/free;publisher-b/free'
    assert len(handler.requests) == 1
    evaluate(stage, 'settingsDialog.close()')


def test_copilot_provider_display_follows_saved_configuration(stage):
    panel = next(item for item in stage['win'].findChildren(QObject)
                 if item.metaObject().className().startswith('CopilotPanel_'))
    assert stage['settingsController'].saveAi('cloud', 'dsh', 'http://127.0.0.1:18904/v1', 'test-key', 'publisher/free')
    assert panel.property('setup')['model'] == 'publisher/free'
    assert 'dsh' in panel.property('setup')['providerLabel']
