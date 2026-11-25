"""Private HTTP, queued Qt callbacks and provider-context cache ownership."""
import json
import re
import threading
import time
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QCoreApplication, QObject, QMetaObject, QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlComponent, QQmlEngine
from PySide6.QtQuick import QQuickWindow

import ai_bridge
from config import AiSettings
from provider_readiness import verify_readiness
from providers import ProviderError
from desktop.controllers import settings_controller as settings_module
from desktop.controllers.settings_controller import SettingsController


def until(predicate, timeout=5):
    end=time.monotonic()+timeout
    while time.monotonic()<end:
        QCoreApplication.processEvents()
        if predicate():return
        time.sleep(.01)
    assert predicate()


@pytest.fixture
def qt():
    app=QGuiApplication.instance() or QGuiApplication([])
    yield app


@pytest.fixture
def endpoint():
    requests=[]

    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def reply(self,data,status=200):
            body=json.dumps(data).encode()
            self.send_response(status);self.send_header('Content-Type','application/json')
            self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
        def do_GET(self):
            requests.append((self.path,None))
            if self.path.startswith('/denied'):
                self.reply({'error':'private-test-key-123456'},401)
            else:self.reply({'data':[{'id':'private-model'}]})
        def do_POST(self):
            payload=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            requests.append((self.path,payload))
            content=(payload['contents'][-1]['parts'][0]['text'] if 'contents' in payload
                     else payload['messages'][-1]['content'])
            token=re.search(r'\{"pemaraProbe":"([a-f0-9]+)"\}',content)[1]
            answer={'pemaraProbe':token} if not self.path.startswith('/wrong') else {'other':'value'}
            if 'contents' in payload:self.reply({'candidates':[{'content':{'parts':[{'text':json.dumps(answer)}]}}]})
            elif 'system' in payload:self.reply({'content':[{'type':'text','text':json.dumps(answer)}]})
            else:self.reply({'choices':[{'message':{'content':json.dumps(answer)}}]})

    server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    try:yield f'http://127.0.0.1:{server.server_port}',requests
    finally:server.shutdown();server.server_close();thread.join(3)


def draft(url,**kw):
    return AiSettings(mode='local',provider='local-openai',base_url=url,model='private-model',**kw)


def test_real_http_verifies_only_text_json(endpoint):
    url,requests=endpoint
    report=verify_readiness(draft(url+'/v1'))
    assert report['state']=='ready' and report['ok'] and report['modelListed']
    assert report['capabilities']==dict(textJson=True,vision=False,imageGeneration=False,videoGeneration=False,voiceGeneration=False)
    assert len(requests)==2 and requests[-1][1]['model']=='private-model'
    assert len(requests[-1][1]['messages'])==2 and all('image' not in row for row in requests[-1][1]['messages'])


def test_listing_does_not_approve_bad_json_model(endpoint):
    url,_=endpoint;report=verify_readiness(draft(url+'/wrong'))
    assert report['modelListed'] and report['state']=='incompatible'
    assert not report['ok'] and not any(report['capabilities'].values())


@pytest.mark.parametrize('provider',['anthropic','gemini'])
def test_catalogue_is_labelled_and_chat_still_verified_privately(endpoint,provider):
    url,requests=endpoint
    report=verify_readiness(replace(draft(url),provider=provider,mode='cloud',api_key='private-catalog-key'))
    assert report['ok'] and report['modelSource']=='catalog'
    assert len(requests)==1 and requests[0][1] is not None


def test_auth_failure_never_returns_key_or_response_body(endpoint):
    url,requests=endpoint;report=verify_readiness(draft(url+'/denied',api_key='private-test-key-123456'))
    assert report['state']=='error' and report['code']=='HTTP_ERROR'
    assert 'private-test-key' not in json.dumps(report) and len(requests)==1


@pytest.mark.parametrize('change,state', [({'mode':'none'},'disabled'),({'model':''},'no_model'),({'base_url':'http://[bad'},'invalid')])
def test_disabled_or_incomplete_never_connects(endpoint,change,state):
    url,requests=endpoint
    assert verify_readiness(replace(draft(url),**change))['state']==state
    assert not requests


def test_controller_is_async_and_rejects_stale_result(qt,monkeypatch):
    import provider_readiness
    entered,release=threading.Event(),threading.Event()
    monkeypatch.setattr(settings_module.config_module,'load_config',lambda:SimpleNamespace(ai=draft('http://private')))
    def verify(settings):
        entered.set();assert release.wait(3)
        return dict(state='ready',ok=True,message='private ready')
    monkeypatch.setattr(provider_readiness,'verify_readiness',verify)
    ctl=SettingsController();start=time.monotonic()
    assert ctl.verifyAi('local','local-openai','http://private','','private-model')
    assert time.monotonic()-start<.3 and entered.wait(1)
    assert ctl.aiVerification()['busy'] and not ctl.verifyAi('local','local-openai','http://private','','private-model')
    ctl.invalidateAiVerification();release.set()
    until(lambda:not ctl.aiVerification()['busy'])
    assert not ctl.aiVerification()['ok'] and ctl.aiVerification()['state']=='unknown'


def test_blank_key_never_reuses_other_endpoint_secret(qt,monkeypatch):
    import provider_readiness
    observed=[]
    monkeypatch.setattr(settings_module.config_module,'load_config',lambda:SimpleNamespace(ai=draft('http://one',api_key='private-secret-one')))
    monkeypatch.setattr(provider_readiness,'verify_readiness',lambda settings:(observed.append(settings) or dict(state='ready',ok=True,message='done')))
    ctl=SettingsController();assert ctl.verifyAi('local','local-openai','http://two','','private-model')
    until(lambda:not ctl.aiVerification()['busy'])
    assert observed[0].api_key==''


@pytest.mark.parametrize('field',['base_url','api_key'])
def test_cache_clears_on_context_change_and_failure(tmp_path,monkeypatch,field):
    config=SimpleNamespace(ai=draft('http://one'))
    monkeypatch.setattr(ai_bridge,'load_config',lambda:config)
    class Provider:
        def model_inventory(self,timeout):return dict(models=self.list_models(timeout),source='server')
        def list_models(self,timeout):
            if getattr(config.ai,field)=='changed':raise ProviderError('OFFLINE','private offline')
            return ['from-one']
    monkeypatch.setattr(ai_bridge,'build_provider',lambda settings:Provider())
    suite=ai_bridge.PemaraEditorSuite(tmp_path/'suite')
    try:
        assert suite._probe_models_now()==['from-one']
        config.ai=replace(config.ai,**{field:'changed'})
        assert suite._cached_models()==[] and suite._probe_models_now()==[]
        assert suite._model_cache['state']=='unavailable'
        config.ai=replace(config.ai,mode='none')
        assert suite._ollama_models()==[] and suite._model_cache['state']=='disabled'
    finally:suite.shutdown()


def test_old_async_cache_response_cannot_replace_new_provider(tmp_path,monkeypatch):
    config=SimpleNamespace(ai=draft('http://one'))
    entered,release,finished=threading.Event(),threading.Event(),threading.Event()
    monkeypatch.setattr(ai_bridge,'load_config',lambda:config)
    first=[True]
    class Provider:
        def __init__(self,settings):self.settings=settings
        def model_inventory(self,timeout):return dict(models=self.list_models(timeout),source='server')
        def list_models(self,timeout):
            if self.settings.base_url=='http://one':
                if first[0]:
                    first[0]=False
                    entered.set();assert release.wait(3);finished.set();return ['from-one-old']
                return ['from-one-new']
            return ['from-two']
    monkeypatch.setattr(ai_bridge,'build_provider',Provider)
    suite=ai_bridge.PemaraEditorSuite(tmp_path/'suite')
    try:
        suite._refresh_models_async();assert entered.wait(1)
        config.ai=replace(config.ai,base_url='http://two')
        assert suite._probe_models_now()==['from-two']
        config.ai=replace(config.ai,base_url='http://one')
        assert suite._probe_models_now()==['from-one-new']
        release.set();assert finished.wait(2)
        # Worker writes only under its original opaque context, never this one.
        time.sleep(.05)
        assert suite._cached_models()==['from-one-new']
    finally:release.set();suite.shutdown()


def test_saved_choice_and_blank_matching_key_use_private_config(qt,endpoint,monkeypatch,tmp_path):
    url,_=endpoint
    path=tmp_path/'config.json'
    monkeypatch.setattr(settings_module.config_module,'CONFIG_PATH',path)
    ctl=SettingsController()
    assert ctl.saveAi('cloud','custom',url+'/v1','private-saved-key-12345','private-model')
    saved=settings_module.config_module.load_config()
    assert saved.ai.model=='private-model' and saved.ai.provider=='custom'
    assert 'private-saved-key' not in json.dumps(ctl.currentSettings())
    assert ctl.verifyAi('cloud','custom',url+'/v1','','private-model')
    until(lambda:not ctl.aiVerification()['busy'])
    assert ctl.aiVerification()['ok']
    assert not ctl.saveAi('cloud','custom',url+'/other','','private-model')
    assert settings_module.config_module.load_config().ai.base_url==url+'/v1'


def test_settings_qml_verify_and_edit_invalidate(qt,endpoint,monkeypatch):
    from pathlib import Path
    url,_=endpoint
    ai=draft(url+'/v1')
    monkeypatch.setattr(settings_module.config_module,'load_config',lambda:SimpleNamespace(ai=ai))
    ctl=SettingsController()
    monkeypatch.setattr(ctl,'currentSettings',lambda:{'ai':dict(mode='cloud',provider='custom',model='private-model',base_url=ai.base_url),'media':{}})
    engine=QQmlEngine();warnings=[]
    engine.warnings.connect(lambda rows:warnings.extend(e.toString() for e in rows))
    component=QQmlComponent(engine,QUrl.fromLocalFile(str(Path(__file__).resolve().parents[1]/'desktop/qml/Settings.qml')))
    obj=component.createWithInitialProperties({'controller':ctl});assert obj,[e.toString() for e in component.errors()]
    window=QQuickWindow();window.resize(900,900);obj.setProperty('parent',window.contentItem());window.show()
    try:
        QMetaObject.invokeMethod(obj,'open');QCoreApplication.processEvents()
        button=obj.findChild(QObject,'verifyProviderButton');assert button
        assert QMetaObject.invokeMethod(button,'click')
        until(lambda:not ctl.aiVerification()['busy'])
        assert ctl.aiVerification()['ok'],ctl.aiVerification()
        obj.setProperty('modelIds',['other-model'])
        QCoreApplication.processEvents();assert not ctl.aiVerification()['ok']
        obj.setProperty('modelIds',['private-model'])
        assert QMetaObject.invokeMethod(button,'click')
        until(lambda:not ctl.aiVerification()['busy'])
        assert ctl.aiVerification()['ok'],ctl.aiVerification()
        field=obj.findChild(QObject,'providerBaseField');field.setProperty('text',url+'/different')
        QCoreApplication.processEvents();assert not ctl.aiVerification()['ok']
        assert not warnings,warnings
    finally:
        QMetaObject.invokeMethod(obj,'close');window.close();obj.deleteLater();QCoreApplication.processEvents()
