"""An import batch belongs to its original project, even across GUI switches."""
from threading import Event
import pytest
from PySide6.QtCore import QThread,QUrl,QObject
from tests.test_commands_desktop import evaluate,_visual_item
from tests.test_multicam_monitor_qml import stage as stage,files as files
from tests.test_media_remove_qml import wait


@pytest.mark.ffmpeg
def test_switch_during_import_cancels_remaining_files_without_cross_project_writes(stage,files,monkeypatch):
    suite=stage['suite'];projects=stage['projectController'];media=stage['mediaController']
    first=projects.createProject('Import origin');second=projects.createProject('Keep untouched')
    assert projects.openProject(first)
    entered=Event();release=Event();done=[];refresh_threads=[]
    original_preview=suite.ensure_asset_previews
    def gated(pid,aid,**kwargs):
        if pid==first and not entered.is_set():
            entered.set()
            assert release.wait(8),'Test must release the import worker.'
        return original_preview(pid,aid,**kwargs)
    monkeypatch.setattr(suite,'ensure_asset_previews',gated)
    media.importFinished.connect(lambda ok,bad:done.append((ok,bad)))
    media.assetsChanged.connect(lambda:refresh_threads.append(QThread.currentThread()))
    before=suite._project_path(second).read_bytes()
    try:
        media.importFiles([QUrl.fromLocalFile(str(files['original'])),QUrl.fromLocalFile(str(files['replacement']))])
        wait(entered.is_set)
        assert projects.openProject(second)
    finally:release.set()
    wait(lambda:bool(done))
    assert suite._project_path(second).read_bytes()==before
    assert not suite.get_project(second)['assets'] and not media.assets
    assert len(suite.get_project(first)['assets'])==1
    assert done==[(1,0)]
    assert all(thread==media.thread() for thread in refresh_threads)
    assert not stage['warnings'],stage['warnings']


@pytest.mark.ffmpeg
def test_library_reports_existing_disabled_and_missing_proxy_files(stage,tmp_path):
    from tests.test_media_bin import _make_hd
    suite=stage['suite'];projects=stage['projectController'];media=stage['mediaController']
    pid=projects.createProject('Real proxy state');assert projects.openProject(pid)
    source=tmp_path/'HD para proxy.mp4';_make_hd(source)
    asset=suite.add_local_file(pid,source);aid=asset['assetId']
    suite.create_proxy(pid,aid,'540p');media.refresh()
    row=next(a for a in media.assets if a['assetId']==aid)
    assert row['hasProxy'];states=[row.get('proxyState')]
    suite.set_proxy_settings(pid,{'expectedRevision':suite.get_project(pid)['revision'],'proxyEnabled':False});media.refresh()
    row=next(a for a in media.assets if a['assetId']==aid)
    assert row['hasProxy'];states.append(row.get('proxyState'))
    # Delete only this generated private proxy, never an input or project file.
    project=suite.get_project(pid);stored=next(a for a in project['assets'] if a['assetId']==aid)
    (suite._project_dir(pid)/stored['proxyPath']).unlink();before=suite._project_path(pid).read_bytes()
    media.refresh();row=next(a for a in media.assets if a['assetId']==aid)
    assert not row['hasProxy']
    assert states==['active','disabled'] and row['proxyState']=='missing'
    assert suite._project_path(pid).read_bytes()==before


@pytest.mark.ffmpeg
def test_qml_selection_drop_handler_and_real_metadata(stage,tmp_path):
    import json
    from tests.test_import_timeline_qml import make_media
    projects=stage['projectController'];media=stage['mediaController']
    assert projects.openProject(projects.createProject('Metadata and paths'))
    folder=tmp_path/'Pasta externa ação # 100% +'
    image=make_media(folder/'Imagem','image');audio=make_media(folder/'Áudio','audio');video=make_media(folder/'Vídeo','video')
    done=[];media.importFinished.connect(lambda ok,bad:done.append((ok,bad)))
    dialog=stage['win'].findChild(QObject,'mediaImportFileDialog')
    assert dialog is not None and not dialog.property('visible')
    urls=[QUrl.fromLocalFile(str(p)).toString() for p in [image,audio]]
    evaluate(stage,'libraryPane.importSelection('+json.dumps(urls)+')')
    wait(lambda:len(done)==1);assert done==[(2,0)]
    encoded=QUrl.fromLocalFile(str(video)).toString()
    assert evaluate(stage,'libraryPane.importDropped({hasUrls:true,urls:['+json.dumps(encoded)+']})')
    wait(lambda:len(done)==2);assert done==[(2,0),(1,0)]
    bykind={a['kind']:a for a in media.assets};assert set(bykind)=={'image','audio','video'}
    assert (bykind['video']['width'],bykind['video']['height'])==(320,180)
    assert bykind['video']['duration']==pytest.approx(2,abs=.05) and bykind['video']['fps']==pytest.approx(25)
    assert bykind['audio']['duration']==pytest.approx(2,abs=.05)
    assert (bykind['image']['width'],bykind['image']['height'])==(320,180)
    metadata=evaluate(stage,'JSON.stringify(mediaController.assets.map(a => ({kind:a.kind,text:libraryPane.assetMeta(a)})))')
    texts={a['kind']:a['text'] for a in json.loads(metadata)}
    assert '320×180' in texts['video'] and '25.00 fps' in texts['video'] and '2.0s' in texts['video']
    assert '2.0s' in texts['audio'] and '320×180' in texts['image']
    media.library.query=video.name
    from PySide6.QtTest import QTest
    QTest.qWait(100)
    label=_visual_item(stage,'assetProxyState_'+bykind['video']['assetId']);assert label.property('text')=='Original'
    assert not stage['warnings'],stage['warnings']
