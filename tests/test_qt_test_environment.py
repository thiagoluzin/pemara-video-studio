"""Worker settings and Qt application lifetime must be isolated and stable."""
import gc
from pathlib import Path
import os

from PySide6.QtGui import QGuiApplication
from PySide6.QtCore import QThread


def test_worker_profile_is_private_and_settings_are_bound_before_import(pytestconfig):
    import config
    profile = pytestconfig._pvs_worker_profile
    assert profile.is_dir()
    assert profile.is_relative_to(pytestconfig._tmp_path_factory.getbasetemp())
    assert config.CONFIG_PATH.resolve() == (profile / 'config.json').resolve()
    assert Path(os.environ['PEMARA_EDITOR_CONFIG']).resolve() == config.CONFIG_PATH.resolve()


def test_qgui_application_is_retained_across_fixture_garbage_collection(pytestconfig):
    original = pytestconfig._pvs_gui_app
    assert QGuiApplication.instance() is original
    gc.collect()
    assert QGuiApplication.instance() is original
    assert original.thread() == QThread.currentThread()
