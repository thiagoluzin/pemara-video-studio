"""Focused offscreen QML tests for F14.01, F14.03, and F14.04."""
from __future__ import annotations

import json
from pathlib import Path
import re
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
for directory in (ROOT, ROOT / 'backend', ROOT / 'tests'):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from PySide6.QtCore import QMetaObject, QObject, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

import config as config_module  # noqa: E402
from desktop.controllers.command_controller import SUPPORTED  # noqa: E402
from desktop.controllers.settings_controller import SettingsController  # noqa: E402
from editor_core.common import ProjectCreate  # noqa: E402
from editor_suite import ShortcutPatch  # noqa: E402
from tests.test_commands_desktop import (  # noqa: E402
    _reveal_timeline_item,
    _visual_item,
    evaluate,
    key,
    project,
    stage as shared_stage,
)

stage = shared_stage


def _find_qml_info(stage, object_name: str) -> dict:
    script = f"""(function() {{
        var seen = [];
        var queue = [contentItem];
        if (typeof settingsDialog !== "undefined" && settingsDialog.contentItem) queue.push(settingsDialog.contentItem);
        if (typeof commandPalette !== "undefined" && commandPalette.contentItem) queue.push(commandPalette.contentItem);
        if (typeof shortcutEditor !== "undefined" && shortcutEditor.contentItem) queue.push(shortcutEditor.contentItem);
        while (queue.length > 0) {{
            var node = queue.shift();
            if (!node || seen.indexOf(node) >= 0) continue;
            seen.push(node);
            if (node.objectName === {json.dumps(object_name)}) {{
                var labelUnderline = false;
                if (node.children) {{
                    for (var j = 0; j < node.children.length; j++) {{
                        if (node.children[j] && node.children[j].font && node.children[j].font.underline)
                            labelUnderline = true;
                    }}
                }}
                return {{
                    found: true,
                    enabled: !!node.enabled,
                    visible: !!node.visible,
                    activeFocus: !!node.activeFocus,
                    tip: String((node.ToolTip && node.ToolTip.text) || ""),
                    accDesc: String((node.Accessible && node.Accessible.description) || ""),
                    accName: String((node.Accessible && node.Accessible.name) || ""),
                    accChecked: !!(node.Accessible && node.Accessible.checked),
                    borderWidth: node.border ? Number(node.border.width || 0) : -1,
                    underline: labelUnderline
                }};
            }}
            if (node.children) {{
                for (var i = 0; i < node.children.length; i++) queue.push(node.children[i]);
            }}
            if (node.contentItem && node.contentItem !== node) queue.push(node.contentItem);
        }}
        return {{ found: false }};
    }})()"""
    val = evaluate(stage, script)
    return val.toVariant() if hasattr(val, 'toVariant') else dict(val)


def _focus_qml_item(stage, object_name: str) -> dict:
    script = f"""(function() {{
        var seen = [];
        var queue = [contentItem];
        while (queue.length > 0) {{
            var node = queue.shift();
            if (!node || seen.indexOf(node) >= 0) continue;
            seen.push(node);
            if (node.objectName === {json.dumps(object_name)}) {{
                node.forceActiveFocus();
                return {{ found: true, activeFocus: !!node.activeFocus }};
            }}
            if (node.children) {{
                for (var i = 0; i < node.children.length; i++) queue.push(node.children[i]);
            }}
            if (node.contentItem && node.contentItem !== node) queue.push(node.contentItem);
        }}
        return {{ found: false, activeFocus: false }};
    }})()"""
    val = evaluate(stage, script)
    return val.toVariant() if hasattr(val, 'toVariant') else dict(val)


def test_f14_01_all_supported_commands_and_unavailable_reasons(stage):
    stage['win'].resize(1400, 960)
    QTest.qWait(40)

    commands = stage['projectController'].commands
    assert {row['action'] for row in commands.actions} == SUPPORTED
    for action in SUPPORTED:
        assert stage['win'].findChild(QObject, 'commandMenuItem_' + action) is not None, action
    assert evaluate(stage, 'commandPalette.matches.length') == len(SUPPORTED)

    main_qml = (ROOT / 'desktop' / 'qml' / 'Main.qml').read_text(encoding='utf-8')
    cases = set(re.findall(r'case\s+"([^"]+)"', main_qml))
    missing_cases = [
        a for a in SUPPORTED
        if a not in cases and not a.startswith(('multicam.angle_', 'timeline.nudge_'))
    ]
    assert missing_cases == []

    # Without a project, TopBar CC & Export buttons are disabled and explain why.
    assert stage['projectController'].currentProjectId == ''
    for name in ('topBarCaptionsChip', 'topBarExportButton'):
        info = _find_qml_info(stage, name)
        assert info['found'] and not info['enabled'], (name, info)
        assert info['tip'].strip() and info['accDesc'].strip(), (name, info)

    # Open an empty project: Program outputs and selection/history buttons explain why unavailable.
    suite = stage['suite']
    pid = suite.create_project(ProjectCreate(name='F14.01 Vazio', width=320, height=240, fps=10))['projectId']
    assert stage['projectController'].openProject(pid)
    QTest.qWait(60)

    for name in (
        'programFullscreenButton',
        'programCleanFeedButton',
        'resetDroppedFrameIndicator',
        'toolbarUndo',
        'toolbarRedo',
        'toolbarDelete',
        'toolbarSplitSelected',
        'toolbarJoin',
        'nestSelected',
        'flattenSelected',
    ):
        info = _find_qml_info(stage, name)
        assert info['found'] and not info['enabled'], (name, info)
        assert info['tip'].strip() and info['accDesc'].strip(), (name, info)

    # Locking a clip disables mutating toolbar actions with explicit lock reason.
    ctl = stage['timelineController']
    assert ctl.addTextClip('Bloqueio', 0.0, 2.0)
    cid = suite.get_project(pid)['clips'][0]['clipId']
    ctl.selectClip(cid)
    assert ctl.toggleClipLock(cid)
    QTest.qWait(40)

    for name in ('toolbarDelete', 'toolbarSplitSelected', 'nestSelected'):
        info = _find_qml_info(stage, name)
        assert info['found'] and not info['enabled'], (name, info)
        assert 'Destrave' in info['tip'] and 'Destrave' in info['accDesc'], (name, info)

    assert not stage['warnings'], stage['warnings']


def test_f14_03_palette_token_search_unavailable_status_and_shortcut_conflicts(stage):
    stage['win'].resize(1400, 960)
    ctl = project(stage)
    ctl.setPlayhead(2.0)
    QTest.qWait(40)

    # Tokenized search matches singular unaccented query against plural command label.
    key(stage, Qt.Key_P, Qt.ControlModifier | Qt.ShiftModifier)
    assert evaluate(stage, 'commandPalette.visible') is True
    search = stage['win'].findChild(QObject, 'commandSearch')
    search.setProperty('text', 'dividir clipe selecionado')
    QTest.qWait(40)
    assert evaluate(stage, 'commandPalette.matches.length') >= 1
    key(stage, Qt.Key_Return)
    QTest.qWait(40)
    assert evaluate(stage, 'commandPalette.visible') is False
    assert len(stage['suite'].get_project(ctl.projectId)['clips']) == 2

    # Executing an unavailable command in palette keeps it open and shows explicit status.
    empty_pid = stage['suite'].create_project(ProjectCreate(name='F14.03 Vazio', width=320, height=240, fps=10))['projectId']
    assert stage['projectController'].openProject(empty_pid)
    QTest.qWait(50)

    key(stage, Qt.Key_P, Qt.ControlModifier | Qt.ShiftModifier)
    assert evaluate(stage, 'commandPalette.visible') is True
    search.setProperty('text', 'desfazer')
    QTest.qWait(40)
    key(stage, Qt.Key_Return)
    QTest.qWait(30)
    assert evaluate(stage, 'commandPalette.visible') is True
    status_label = stage['win'].findChild(QObject, 'commandPaletteStatus')
    assert status_label is not None and bool(status_label.property('visible'))
    assert 'Indisponível' in str(status_label.property('text') or '')
    key(stage, Qt.Key_Escape)
    QTest.qWait(30)

    # Duplicate shortcut conflict details and visible banner in ShortcutEditor.
    stage['suite'].set_shortcut(ShortcutPatch(action='timeline.delete', keys='ctrl+k'))
    commands = stage['projectController'].commands
    commands.refresh()
    rows = {row['action']: row for row in commands.actions}
    assert rows['timeline.delete']['conflict'] is True
    assert rows['timeline.split']['conflict'] is True
    assert 'Dividir clipes no playhead' in rows['timeline.delete']['conflictLabels']
    assert 'Conflito com:' in rows['timeline.delete']['conflictDetail']

    evaluate(stage, 'executeCommand("view.shortcuts")')
    QTest.qWait(40)
    summary = stage['win'].findChild(QObject, 'shortcutConflictSummary')
    assert summary is not None and bool(summary.property('visible'))

    evaluate(stage, 'shortcutEditor.selectAction("timeline.delete")')
    QTest.qWait(20)
    selected_conflict = stage['win'].findChild(QObject, 'shortcutSelectedConflict')
    assert selected_conflict is not None and bool(selected_conflict.property('visible'))
    assert 'Dividir clipes no playhead' in str(selected_conflict.property('text') or '')

    evaluate(stage, 'shortcutEditor.save("Ctrl+K")')
    QTest.qWait(20)
    feedback = stage['win'].findChild(QObject, 'shortcutFeedback')
    assert feedback is not None
    assert 'Erro:' in str(feedback.property('text') or '')
    assert 'em uso' in str(feedback.property('text') or '')

    evaluate(stage, 'shortcutEditor.save("F8")')
    QTest.qWait(20)
    assert 'Confirmado:' in str(feedback.property('text') or '')

    assert commands.resetShortcuts()
    evaluate(stage, 'shortcutEditor.close()')
    QTest.qWait(30)
    assert not stage['warnings'], stage['warnings']


def test_f14_04_focus_ring_keyboard_activation_text_scale_and_non_color_states(stage):
    stage['win'].resize(1400, 960)
    suite = stage['suite']
    pid = suite.create_project(ProjectCreate(name='F14.04 A11y', width=320, height=240, fps=10))['projectId']
    assert stage['projectController'].openProject(pid)
    QTest.qWait(60)

    # PvsButton and PvsChip expose visible focus ring when focused.
    for btn_name in ('btnMenu', 'btnComandos', 'topBarCaptionsChip'):
        res = _focus_qml_item(stage, btn_name)
        assert res['found'] and res['activeFocus'], (btn_name, res)
        btn = stage['win'].findChild(QObject, btn_name)
        ring = btn.findChild(QObject, 'focusRing')
        assert ring is not None and bool(ring.property('visible')), btn_name

    # Interactive PvsChip carries non-color icon indicator while preserving text property.
    cc_chip = stage['win'].findChild(QObject, 'topBarCaptionsChip')
    assert cc_chip is not None and cc_chip.property('text') == 'CC'
    ai_chip = next(
        btn for btn in stage['win'].findChildren(QObject)
        if btn.property('text') == 'IA desligada'
    )
    ai_icon = ai_chip.findChild(QObject, 'chipStatusIcon')
    assert ai_icon is not None and bool(ai_icon.property('visible'))
    assert str(ai_icon.property('text') or '') in ('✓', '!', '✕')

    # Track Mute and Solo accept keyboard focus, toggle with Space, and show non-color underline + Accessible state.
    ctl = stage['timelineController']
    _reveal_timeline_item(stage, _visual_item(stage, 'trackHeader_video'))
    QTest.qWait(30)

    for obj_name, field in (('trackMute_video', 'muted'), ('trackSolo_video', 'solo')):
        res = _focus_qml_item(stage, obj_name)
        assert res['found'] and res['activeFocus'], (obj_name, res)
        info_before = _find_qml_info(stage, obj_name)
        assert info_before['borderWidth'] == 2
        key(stage, Qt.Key_Space)
        QTest.qWait(30)
        row = next(t for t in ctl.tracks if t['trackId'] == 'video')
        assert row[field] is True
        info_after = _find_qml_info(stage, obj_name)
        assert info_after['accChecked'] is True and info_after['underline'] is True, (obj_name, info_after)

    # Persistent UI text scale in Settings updates Theme tokens and persists across SettingsController.
    evaluate(stage, 'executeCommand("view.settings")')
    QTest.qWait(50)
    scale_box = stage['win'].findChild(QObject, 'uiTextScaleBox')
    save_btn = stage['win'].findChild(QObject, 'saveUiButton')
    assert scale_box is not None and save_btn is not None

    scale_box.setProperty('currentIndex', 2)  # 130%
    assert QMetaObject.invokeMethod(save_btn, 'click')
    QTest.qWait(40)

    assert evaluate(stage, 'Theme.textScale') == pytest.approx(1.3)
    assert evaluate(stage, 'Theme.fontMd') > 13
    assert evaluate(stage, 'Theme.buttonHeight') > 40
    assert SettingsController().textScale == pytest.approx(1.3)
    assert config_module.load_config().ui.text_scale == pytest.approx(1.3)

    # Restore default 100% scale cleanly.
    scale_box.setProperty('currentIndex', 0)
    assert QMetaObject.invokeMethod(save_btn, 'click')
    QTest.qWait(40)
    assert evaluate(stage, 'Theme.textScale') == pytest.approx(1.0)
    assert SettingsController().textScale == pytest.approx(1.0)

    evaluate(stage, 'settingsDialog.close()')
    QTest.qWait(30)
    assert not stage['warnings'], stage['warnings']
