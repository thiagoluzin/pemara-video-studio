"""Real seek thumbnails plus stale-result cancellation; no models or devices."""
import base64,json,subprocess,threading,time
import numpy as np
import pytest
from PySide6.QtGui import QGuiApplication,QImage
from tests.test_content_index_limits import _Midia
from tests.test_transcript_review_delivery import wait
from desktop.controllers.content_search_controller import ContentSearchController
from editor_core.content_index import fingerprint
from editor_suite import ProjectCreate
from app.bootstrap import create_suite,shutdown_suite,resolve_ffmpeg


def seed(suite,pid,aid,start=1.25):
    path,asset=suite.asset_path(pid,aid)
    row=dict(id='blue-scene',kind='scene',start=start,end=min(start+.25,2),text='cena azul')
    payload=dict(key=dict(source=fingerprint(path,asset),settings=dict(audioStream=0),schema=1),complete=True,assetId=aid,rows=[row])
    suite._index_path(pid,aid).write_text(json.dumps(payload),encoding='utf-8')
    return row


@pytest.fixture
def scene(tmp_path):
    app=QGuiApplication.instance() or QGuiApplication([]);assert app
    ff=resolve_ffmpeg();source=tmp_path/'red-blue.mkv'
    subprocess.run([ff,'-v','error','-f','lavfi','-i','color=red:s=160x90:r=10:d=1','-f','lavfi','-i','color=blue:s=160x90:r=10:d=1','-filter_complex','[0:v][1:v]concat=n=2:v=1:a=0[v]','-map','[v]','-c:v','ffv1',str(source)],capture_output=True,check=True,timeout=20,creationflags=subprocess.CREATE_NO_WINDOW)
    suite=create_suite(tmp_path/'suite');pid=suite.create_project(ProjectCreate(name='Thumb scenes'))['projectId'];aid=suite.add_local_file(pid,source)['assetId'];seed(suite,pid,aid)
    media=_Midia(suite,pid);controller=ContentSearchController(media)
    yield suite,pid,aid,media,controller,tmp_path
    controller.shutdown();shutdown_suite(suite)


def decoded(uri):
    image=QImage.fromData(base64.b64decode(uri.split(',',1)[1]));assert not image.isNull()
    color=image.pixelColor(image.width()//2,image.height()//2)
    return image,[color.red(),color.green(),color.blue()]


def test_real_scene_thumbnail_uses_result_time_and_preserves_source(scene):
    suite,pid,aid,_,ctl,folder=scene;original=suite._project_path(pid).read_bytes()
    assert ctl.search('azul','scene') and ctl.requestThumbnail(0)
    wait(lambda:ctl.thumbnailForResult(0).get('state') in ('ready','error'),15)
    row=ctl.thumbnailForResult(0);assert row['state']=='ready',row;image,color=decoded(row['url']);assert image.width()<=160 and image.height()<=96 and color[2]>230 and color[0]<15,color
    assert row['seconds']==1.25 and suite._project_path(pid).read_bytes()==original
    assert not list((suite.runtime_root/'content-thumbnails').glob('pvs-search-*'))
    image.save(str(folder/'result-blue.png'))


def test_changed_media_cannot_publish_late_thumbnail(scene,monkeypatch):
    import desktop.controllers.content_thumbnail_controller as module
    suite,pid,aid,_,ctl,_=scene;started=threading.Event();release=threading.Event();real=module.ensure_thumbnail
    def delayed(*args,**kwargs):started.set();assert release.wait(3);return real(*args,**kwargs)
    monkeypatch.setattr(module,'ensure_thumbnail',delayed)
    assert ctl.search('azul','scene') and ctl.requestThumbnail(0);assert started.wait(2)
    source,_=suite.asset_path(pid,aid);source.touch();release.set()
    wait(lambda:ctl.thumbnailForResult(0).get('state')=='error',10)
    assert not ctl.thumbnailForResult(0)['url']


def test_new_search_cancels_owned_decode_and_discards_old_rows(scene,monkeypatch):
    import desktop.controllers.content_thumbnail_controller as module
    _,_,_,_,ctl,_=scene;started=threading.Event();stopped=threading.Event()
    def blocked(*args,**kwargs):
        started.set();assert kwargs['cancel_event'].wait(3);stopped.set();raise RuntimeError('Canceled old thumbnail')
    monkeypatch.setattr(module,'ensure_thumbnail',blocked)
    assert ctl.search('azul','scene') and ctl.requestThumbnail(0);assert started.wait(2)
    assert ctl.search('inexistente','scene') and not ctl.results;assert stopped.wait(2)
    assert ctl.thumbnailForResult(0)=={}


def test_custom_timestamp_same_target_does_not_reuse_another_frame(scene):
    from engines.media.thumbnails import ensure_thumbnail
    suite,pid,aid,_,_,folder=scene;source,_=suite.asset_path(pid,aid);target=folder/'frame.jpg'
    assert ensure_thumbnail(suite.ffmpeg,source,target,seconds=.25,height=96)
    first=QImage(str(target)).pixelColor(20,20);assert first.red()>230 and first.blue()<15
    assert ensure_thumbnail(suite.ffmpeg,source,target,seconds=1.25,height=96)
    second=QImage(str(target)).pixelColor(20,20);assert second.blue()>230 and second.red()<15


def test_reused_thumbnail_revalidates_media_before_new_delegate(scene):
    suite,pid,aid,_,ctl,_=scene
    assert ctl.search('azul','scene') and ctl.requestThumbnail(0)
    wait(lambda:ctl.thumbnailForResult(0).get('state')=='ready',15)
    source,_=suite.asset_path(pid,aid);source.touch()
    assert not ctl.requestThumbnail(0)
    assert ctl.thumbnailForResult(0)['state']=='error' and not ctl.thumbnailForResult(0)['url']
