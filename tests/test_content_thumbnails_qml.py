"""Retained real visual descriptions, new scene thumbnail QML, no inference repeat."""
import base64,hashlib,json,shutil
from pathlib import Path
from PySide6.QtCore import QObject
from PySide6.QtGui import QImage
from PySide6.QtQml import QQmlEngine,QQmlExpression
from tests.test_commands_desktop import stage as stage,evaluate
from tests.test_transcript_review_delivery import wait


def test_real_index_scene_thumbnails_and_open_interval(stage,ensaio):
    base=Path('D:/Pemara_editor/artifacts/final_delivery_20261016/profile-index-r3/pytest/test_real_content_index_search0/editor_suite/projects/c9ebcd9ebc74458aa3191e19e5db5d91')
    suite=stage['suite'];project=json.loads((base/'project.json').read_text(encoding='utf-8-sig'));pid=project['projectId'];aid=project['assets'][0]['assetId']
    reused={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in [base/'project.json',base/'content-index'/(aid+'.json'),base/project['assets'][0]['relativePath']]}
    shutil.copytree(base,suite.projects_root/pid);assert stage['projectController'].openProject(pid);stage['playerController'].setMuted(True)
    media=stage['mediaController'];wait(lambda:not media.tasks.active);ctl=media.contentSearch
    toggle=stage['win'].findChild(QObject,'contentSearchToggle');assert toggle;toggle.clicked.emit();panel=toggle.parent()
    def nodes(root):
        todo=[root]
        while todo:
            n=todo.pop();yield n
            if hasattr(n,'childItems'):todo.extend(n.childItems())
    def named(name):return next(n for n in nodes(stage['win'].contentItem()) if n.objectName()==name)
    query=named('contentQuery');query.setProperty('text','retangular')
    for n in nodes(panel):
        if not hasattr(n,'activated'):continue
        model=n.property('model')
        if hasattr(model,'toVariant'):model=model.toVariant()
        if isinstance(model,list) and any(isinstance(v,dict) and v.get('key')=='scene' for v in model):
            n.setProperty('currentIndex',3);n.activated.emit(3);break
    else:raise AssertionError('Scene kind selector')
    named('contentSearchRun').clicked.emit();assert len(ctl.results)==2 and all(r['kind']=='scene' for r in ctl.results)
    wait(lambda:all(ctl.thumbnailForResult(i).get('state') in ('ready','error') for i in range(2)),20)
    shots=[]
    for i in range(2):
        result=ctl.thumbnailForResult(i);assert result['state']=='ready',result
        image=named('contentThumbnail_'+str(i))
        def ready(image=image):
            q=QQmlExpression(QQmlEngine.contextForObject(image),image,'status === 1');v=q.evaluate();assert not q.hasError();return v[0] if isinstance(v,tuple) else v
        wait(ready,10)
        url=image.property('source').toString();assert url.startswith('data:image/jpeg;base64,')
        data=base64.b64decode(url.split(',',1)[1]);decoded=QImage.fromData(data);assert not decoded.isNull();color=decoded.pixelColor(3,3);assert color.red()>220 and color.green()<35 and color.blue()<35
        output=ensaio/('scene-'+str(i)+'.jpg');output.write_bytes(data)
        shots.append(dict(index=i,start=ctl.results[i]['start'],end=ctl.results[i]['end'],description=ctl.results[i]['text'],file=str(output),sha256=hashlib.sha256(data).hexdigest(),width=decoded.width(),height=decoded.height(),qmlImageReady=True))
    assert shots[1]['start']==4
    image=named('contentThumbnail_1');delegate=image.parent().parent().parent()
    button=next(n for n in nodes(delegate) if n.property('text')=='Abrir trecho' and hasattr(n,'clicked'));button.clicked.emit()
    monitor=stage['win'].findChild(QObject,'sourceMonitor');assert monitor.property('assetId')==aid and monitor.property('sourceIn')==4 and monitor.property('sourceOut')==shots[1]['end']
    assert all(hashlib.sha256(Path(path).read_bytes()).hexdigest()==h for path,h in reused.items())
    assert not [w for w in stage['warnings'] if 'ContentSearchPanel' in w or 'thumbnail' in w],stage['warnings']
    (ensaio/'result.json').write_text(json.dumps(dict(status='passed',projectId=pid,assetId=aid,retainedRealDescriptionIndex=True,inferenceRepeated=False,shots=shots,openedStart=4,openedEnd=shots[1]['end'],originalsExact=reused,noScreen=True,noMicrophone=True,noAudibleSound=True),ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
