"""One real local index path; no screen, microphone, speaker or broad suite."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import shutil
import time

import pytest
from PySide6.QtCore import QObject
from PySide6.QtTest import QTest

from editor_core.content_index import fingerprint,runtime
from tests.test_commands_desktop import stage as stage,evaluate

BASE=Path('D:/Pemara_editor/artifacts/final_delivery_20261016')
# Ensaio de aceite: le os recibos da entrega de 16/10 (entradas retidas) e
# grava o recibo da rodada em uma pasta nova (fixture `ensaio`). Sem os
# artefatos no disco, o ensaio e ignorado em vez de reprovar.
pytestmark=pytest.mark.skipif(not BASE.exists(),
    reason='Recibos da entrega de 16/10 ausentes no disco (artifacts/ nao e versionado).')


def wait(predicate,seconds=420):
    deadline=time.monotonic()+seconds
    while time.monotonic()<deadline:
        if predicate():return
        QTest.qWait(30)
    assert predicate(),'Local index did not finish in the bounded acceptance window'


def test_real_content_index_search_open_speakers_reuse_and_orphans(stage,tmp_path,ensaio):
    suite=stage['suite'];media=stage['mediaController'];ctl=media.contentSearch
    folder=ensaio
    # Resume the failed path using its actual retained ASR and neural inference,
    # without regenerating outputs that already completed successfully in R2.
    previous=BASE/'profile-index-r2/pytest/test_real_content_index_search0/editor_suite'
    project_path=next((previous/'projects').glob('*/project.json'))
    project=json.loads(project_path.read_bytes());pid=project['projectId'];asset=project['assets'][0]
    shutil.copytree(project_path.parent,suite.projects_root/pid)
    original=BASE/'index-path-r2/source.mp4'
    source,asset=suite.asset_path(pid,asset['assetId']);config=runtime()
    settings={key:True for key in ('speech','sounds','scenes','ocr','speakers')}
    settings.update(audioStream=0,sampleSeconds=4,visionModel=config['visionModel'],runtime=config['workerSha256']+config['modelSignature'])
    request_path=next((previous/'runtime').glob('*/request.json'))
    request=json.loads(request_path.read_bytes());analysis_path=request_path.parent/'analysis.json'
    analysis=json.loads(analysis_path.read_bytes())
    checkpoint={'key':{'source':fingerprint(source,asset),'settings':settings,'schema':1},'assetId':asset['assetId'],
        'complete':False,'rows':[],'completedChunks':0,'centroids':[],
        'current':{'number':0,'segments':request['segments'],'analysis':analysis,'frames':{}}}
    suite._index_path(pid,asset['assetId'],'pending.json').write_text(json.dumps(checkpoint),encoding='utf-8')
    reused={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in (request_path,analysis_path)}
    (folder/'reused-inference.json').write_text(json.dumps(reused,indent=2),encoding='utf-8')
    original_sha=hashlib.sha256(original.read_bytes()).hexdigest()
    assert stage['projectController'].openProject(pid)
    button=stage['win'].findChild(QObject,'contentSearchToggle');assert button;button.clicked.emit()
    assert ctl.startIndex([asset['assetId']],{'speech':True,'sounds':True,'speakers':True,'scenes':True,'ocr':True,'sampleSeconds':4},False)
    wait(lambda:not ctl.busy)
    assert ctl.status=='completed',ctl.message
    index_path=suite._index_path(pid,asset['assetId']);indexed=index_path.read_bytes()
    data=json.loads(indexed);kinds={r['kind'] for r in data['rows']}
    assert kinds=={'speech','sound','speaker','scene','ocr'},kinds
    assert ctl.search('história','speech') and ctl.results
    speech=ctl.results[0];assert 0<=speech['start']<speech['end']<=8
    assert ctl.openResult(0)
    wait(lambda:evaluate(stage,'abaMonitor')==1,10)
    monitor=stage['win'].findChild(QObject,'sourceMonitor')
    assert monitor.property('assetId')==asset['assetId']
    assert abs(monitor.property('sourceIn')-speech['start'])<.001
    assert ctl.search('PEMARA','ocr') and ctl.results
    assert ctl.search('fala','sound') and ctl.results
    assert ctl.search('','scene') and len(ctl.results)==2
    assert ctl.similar(asset['assetId'],0) and ctl.results and ctl.results[0]['score']>.99
    assert ctl.search('','speaker') and ctl.results
    assert ctl.correctSpeaker(0,'Narrador brasileiro')
    assert ctl.search('Narrador brasileiro','speaker') and ctl.results
    assert ctl.startIndex([asset['assetId']],{'speech':True,'sounds':True,'speakers':True,'scenes':True,'ocr':True,'sampleSeconds':4},False)
    wait(lambda:not ctl.busy,15)
    assert ctl.status=='completed' and index_path.read_bytes()==indexed,'Unchanged media must reuse exact index'
    assert ctl.search('Narrador brasileiro','speaker') and ctl.results,'Manual correction survives reuse'
    orphan=suite._index_folder(pid)/('d'*32+'.json')
    orphan.write_text('{}');assert ctl.cleanOrphans()==1 and not orphan.exists() and original.exists()
    assert hashlib.sha256(original.read_bytes()).hexdigest()==original_sha
    assert not [w for w in stage['warnings'] if 'ContentSearchPanel' in w or 'contentSearch' in w],stage['warnings']
    result={'status':'real_content_index_path_passed','project_id':pid,'index_path':str(index_path),
        'index_sha256':hashlib.sha256(indexed).hexdigest(),'source_sha256':original_sha,'rows':len(data['rows']),
        'kinds':sorted(kinds),'speech_result':speech,'reused_real_inference_sha256':reused,
        'physical_ui':False,'audio_played':False,'microphone_opened':False}
    (folder/'result.json').write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding='utf-8')
