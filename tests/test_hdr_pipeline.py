"""Known 10-bit PQ levels, explicit interpretation and pre-composition conversion."""
from pathlib import Path
import subprocess
import json

import numpy as np
import pytest

from editor_core.color_pipeline import normalize_pipeline,resolve_profile,source_filters,read_color_info,effective_pipeline
from editor_core.color_graph import normalize_color_management
from editor_core.grade_graph import normalize_grade,build_grade_filters


def config(**values):
    return normalize_pipeline(dict(version=2,enabled=True,**values))


def info(transfer='smpte2084'):
    return dict(color_primaries='bt2020',color_space='bt2020nc',color_transfer=transfer,color_range='tv',pix_fmt='yuv420p10le')


@pytest.mark.parametrize('bad',[
    {'inputTransfer':'log'}, {'working':'bt2020'}, {'sourcePeakNits':float('nan')}, {'outputTransfer':'smpte2084'},
])
def test_explicit_unsupported_configs_are_refused_instead_of_discarded(bad):
    with pytest.raises(ValueError):config(**bad)


def test_pq_hlg_and_sdr_are_distinct_and_unknown_tags_require_explicit_policy():
    cfg=config();pq=resolve_profile(info(),cfg);hlg=resolve_profile(info('arib-std-b67'),cfg)
    assert pq['transfer']=='smpte2084' and hlg['transfer']=='arib-std-b67'
    assert source_filters(pq,cfg)!=source_filters(hlg,cfg)
    with pytest.raises(ValueError,match='Metadados'):resolve_profile({},cfg)
    fallback=resolve_profile({},config(unknownPolicy='sdr709'))
    assert set(fallback['fallbackFields'])=={'primaries','matrix','transfer','range'}
    with pytest.raises(ValueError,match='não suportada'):
        resolve_profile({**info(),'color_primaries':'smpte432'},config(unknownPolicy='sdr709'))
    with pytest.raises(ValueError,match='incompletos'):
        resolve_profile({**info(),'color_range':''},config(unknownPolicy='sdr709'))


def test_asset_override_can_reinterpret_only_one_source_and_no_hdr_without_tonemap():
    cfg=config(inputOverrides={'A':dict(input='bt709',inputTransfer='bt709',inputRange='full')})
    assert resolve_profile(info(),cfg,'A')['transfer']=='bt709'
    assert resolve_profile(info(),cfg,'B')['transfer']=='smpte2084'
    with pytest.raises(ValueError,match='exige tone mapping'):source_filters(resolve_profile(info(),cfg),config(toneMap='none'))
    with pytest.raises(ValueError,match='alfa'):source_filters(resolve_profile(info(),cfg),cfg,alpha=True)
    with pytest.raises(ValueError,match='Dolby Vision'):resolve_profile({**info(),'dynamicHdr':['DOVI configuration record']},cfg)


def test_creative_before_after_does_not_disable_technical_conversion_or_repeat_it_globally():
    before=normalize_grade(dict(enabled=False,colorManagement=config()))
    after=normalize_grade(dict(enabled=True,colorManagement=config(),exposure=1))
    assert effective_pipeline(before)==effective_pipeline(after)
    assert build_grade_filters(before,'v')[0]==[]
    graph,_=build_grade_filters(after,'v')
    assert 'exposure=' in ','.join(graph) and 'tonemap=' not in ','.join(graph) and 'zscale=' not in ','.join(graph)
    explicit=normalize_color_management(dict(version=2,enabled=True,input='bt2020',inputTransfer='smpte2084',inputRange='limited'))
    assert explicit['inputTransfer']=='smpte2084' and explicit['inputRange']=='limited'


@pytest.fixture(scope='module')
def pq_source(tmp_path_factory):
    from app.bootstrap import resolve_ffmpeg
    path=tmp_path_factory.mktemp('hdr-levels');ff=str(resolve_ffmpeg())
    codes=np.array([64,128,256,384,512,640,768,940],dtype='<u2')
    y=np.tile(np.repeat(codes,32),(64,1));chroma=np.full((32,128),512,dtype='<u2')
    raw=path/'PQ.yuv';raw.write_bytes(y.tobytes()+chroma.tobytes()*2)
    source=path/'PQ.mkv'
    subprocess.run([ff,'-v','error','-f','rawvideo','-pixel_format','yuv420p10le','-video_size','256x64','-framerate','1',
                    '-color_primaries','bt2020','-color_trc','smpte2084','-colorspace','bt2020nc','-color_range','tv','-i',str(raw),'-c:v','ffv1',str(source)],
                   check=True,capture_output=True,timeout=15,creationflags=subprocess.CREATE_NO_WINDOW)
    return ff,source,codes


@pytest.mark.parametrize('algorithm',['clip','hable'])
def test_known_pq_levels_against_independent_eotf_and_tone_curve(pq_source,algorithm):
    ff,source,codes=pq_source;cfg=config(toneMap=algorithm)
    chain=','.join(source_filters(resolve_profile(info(),cfg),cfg))
    p=subprocess.run([ff,'-v','error','-i',str(source),'-vf',chain,'-frames:v','1','-pix_fmt','yuv444p16le','-f','rawvideo','-'],
                     check=True,capture_output=True,timeout=15,creationflags=subprocess.CREATE_NO_WINDOW)
    observed=np.frombuffer(p.stdout[:256*64*2],'<u2').reshape(64,256)
    # Independent ST2084 EOTF, then the published Hable/clip tone curve.
    e=(codes.astype(float)-64)/876;m1=2610/16384;m2=2523/32
    x=np.maximum(e**(1/m2)-3424/4096,0)/(2413/128-2392/128*e**(1/m2))
    nits=10000*x**(1/m1);linear=nits/100
    def hable(v):return (v*(.15*v+.1*.5)+.2*.02)/(v*(.15*v+.5)+.2*.3)-.02/.3
    mapped=np.minimum(linear,1) if algorithm=='clip' else np.minimum(hable(linear)/hable(10),1)
    # Display-referred SDR: zimg selects BT.1886, not the camera OETF.
    # ITU-R BT.1886 zero-black EOTF is L = V**2.4.
    encoded=mapped**(1/2.4)
    expected=(16+219*encoded)*256
    means=np.array([observed[:,n:n+32].mean() for n in range(0,256,32)])
    assert np.max(abs(means-expected))<16,(means,expected,nits)
    assert observed.min()>=4096 and observed.max()<=60160
    assert means[0]==4096 and np.all(np.diff(means)>=0)


def test_probe_reads_actual_transfer_and_cache_tracks_replaced_source(pq_source,tmp_path):
    from app.bootstrap import resolve_ffprobe
    from types import SimpleNamespace
    import shutil
    _,source,_=pq_source;copy=tmp_path/'replaced.mkv';shutil.copy2(source,copy)
    suite=SimpleNamespace(ffprobe=str(resolve_ffprobe()));first=read_color_info(suite,copy)
    assert first['color_transfer']=='smpte2084' and first['color_range']=='tv'
    assert read_color_info(suite,copy)==first and len(suite._color_stream_cache)==1
    copy.write_bytes(b'invalid media')
    with pytest.raises(ValueError,match='metadados'):read_color_info(suite,copy)


def test_hlg_neutral_reference_ootf_before_hable_and_bt1886(pq_source,tmp_path):
    ff,pq,codes=pq_source;source=tmp_path/'HLG.mkv'
    subprocess.run([ff,'-v','error','-f','rawvideo','-pixel_format','yuv420p10le','-video_size','256x64','-framerate','1',
                    '-color_primaries','bt2020','-color_trc','arib-std-b67','-colorspace','bt2020nc','-color_range','tv','-i',str(pq.parent/'PQ.yuv'),'-c:v','ffv1',str(source)],
                   check=True,capture_output=True,timeout=15,creationflags=subprocess.CREATE_NO_WINDOW)
    cfg=config();chain=','.join(source_filters(resolve_profile(info('arib-std-b67'),cfg),cfg))
    raw=subprocess.run([ff,'-v','error','-i',str(source),'-vf',chain,'-frames:v','1','-pix_fmt','yuv444p16le','-f','rawvideo','-'],
                       check=True,capture_output=True,timeout=15,creationflags=subprocess.CREATE_NO_WINDOW).stdout
    y=np.frombuffer(raw[:256*64*2],'<u2').reshape(64,256)
    encoded=(codes.astype(float)-64)/876
    # Neutral BT.2100 HLG, nominal 1000-nit reference and system gamma 1.2.
    scene=np.where(encoded<=.5,encoded**2/3,(np.exp((encoded-.55991073)/.17883277)+.28466892)/12)
    linear=scene**1.2*1000/100
    def hable(v):return (v*(.15*v+.1*.5)+.2*.02)/(v*(.15*v+.5)+.2*.3)-.02/.3
    expected=(16+219*np.minimum(hable(linear)/hable(10),1)**(1/2.4))*256
    observed=np.array([y[:,n:n+32].mean() for n in range(0,256,32)])
    assert np.max(abs(observed-expected))<16,(observed,expected)


def test_full_range_sdr_is_normalized_before_mixing_with_limited_sources(tmp_path):
    from app.bootstrap import resolve_ffmpeg
    y=np.tile(np.array([0]*32+[255]*32,dtype='u1'),(32,1));c=np.full((16,32),128,dtype='u1')
    source=tmp_path/'full.yuv';source.write_bytes(y.tobytes()+c.tobytes()*2)
    cfg=config();profile=resolve_profile(dict(color_primaries='bt709',color_transfer='bt709',color_space='bt709',color_range='pc',pix_fmt='yuv420p'),cfg)
    raw=subprocess.run([str(resolve_ffmpeg()),'-v','error','-f','rawvideo','-pixel_format','yuv420p','-video_size','64x32','-framerate','1','-i',str(source),'-vf',','.join(source_filters(profile,cfg)),'-frames:v','1','-pix_fmt','yuv444p16le','-f','rawvideo','-'],
                       check=True,capture_output=True,timeout=15,creationflags=subprocess.CREATE_NO_WINDOW).stdout
    observed=np.frombuffer(raw[:64*32*2],'<u2').reshape(32,64)
    assert np.max(abs(observed[:,:32].astype(int)-4096))<=1
    assert np.max(abs(observed[:,32:].astype(int)-60160))<=1


def test_render_graph_places_conversion_before_effects_and_eight_bit_format():
    from editor_core.render_graph import build_video_graph
    cfg=config();chain=source_filters(resolve_profile(info(),cfg),cfg)
    graph,_,_=build_video_graph([dict(input=0,kind='video',duration=1,inputColorFilters=chain,effects=[dict(type='brightness',value=.1)])],256,64,30)
    text=';'.join(graph)
    assert text.index('transferin=smpte2084')<text.index('eq=')<text.index('format=yuv420p')


@pytest.fixture()
def editor(tmp_path,pq_source):
    from PySide6.QtGui import QGuiApplication
    from editor_suite import EditorSuite,ProjectCreate,ClipCreate
    from desktop.controllers.grade_controller import GradeController
    app=QGuiApplication.instance() or QGuiApplication([])
    suite=EditorSuite(tmp_path/'editor')
    pid=suite.create_project(ProjectCreate(name='HDR',width=320,height=240,fps=30))['projectId']
    asset=suite.add_local_file(pid,pq_source[1]);aid=asset['assetId']
    suite.add_clip(pid,ClipCreate(expectedRevision=suite.get_project(pid)['revision'],assetId=aid,track='video',sourceStart=0,sourceEnd=1,timelineStart=0))
    controller=GradeController(suite);controller.setProjectId(pid)
    yield suite,pid,aid,controller,app
    controller.shutdown();suite.shutdown()


def test_controller_metadata_modes_overrides_one_history_and_before_after(editor):
    from copilot.task_groups import get_history
    suite,pid,aid,c,_=editor;history=get_history(suite)
    original=suite.get_project(pid)['clips']
    assert 'smpte2084' in c.colorSources[0]['tags']
    assert c.setColorPipelineMode('metadata');state=c.colorPipeline
    assert state['mode']=='metadata' and state['enabled']
    assert c.setSourceColorProfile(aid,'sdr709full')
    assert c.colorSources[0]['override']=='sdr709full'
    history.undo(suite,pid);c.refresh();assert c.colorPipeline==state and c.colorSources[0]['override']=='inherit'
    history.redo(suite,pid);c.refresh();assert c.colorSources[0]['override']=='sdr709full'
    assert c.setEnabled(False) and effective_pipeline(suite.get_project(pid)['grade']) is not None
    assert suite.get_project(pid)['clips']==original
    revision=suite.get_project(pid)['revision'];assert not c.setSourceColorProfile('other-project-asset','pq')
    assert suite.get_project(pid)['revision']==revision


def test_invalid_peak_output_and_algorithm_parameters_have_no_write(editor):
    from editor_suite import GradePatch,EditorSuiteError
    suite,pid,_,c,_=editor;assert c.setColorPipelineMode('metadata')
    assert c.setColorPipelineOption('toneMap','reinhard') and c.colorPipeline['toneMapParam']==.5
    before=suite._project_path(pid).read_bytes();rev=suite.get_project(pid)['revision']
    assert not c.setColorPipelineOption('toneMapParam','100')
    assert not c.setColorPipelineOption('sourcePeakNits','nan')
    with pytest.raises(EditorSuiteError) as exc:suite.set_grade(pid,GradePatch(expectedRevision=rev,colorManagement=dict(version=2,enabled=True,working='bt2020')))
    assert exc.value.code=='COLOR_CONFIG' and suite._project_path(pid).read_bytes()==before


def test_qml_options_and_per_source_profile_use_the_real_controller(editor):
    from PySide6.QtCore import QUrl,QObject,QCoreApplication
    from PySide6.QtQml import QQmlEngine,QQmlComponent,QQmlExpression
    from PySide6.QtQuick import QQuickItem
    _,_,aid,c,_=editor
    engine=QQmlEngine();warnings=[];engine.warnings.connect(lambda rows:warnings.extend(e.toString() for e in rows))
    component=QQmlComponent(engine,QUrl.fromLocalFile(str(Path(__file__).resolve().parents[1]/'desktop/qml/ColorManagementPanel.qml')))
    obj=component.create();assert isinstance(obj,QQuickItem),[e.toString() for e in component.errors()]
    assert obj.setProperty('controller',c)
    def activate(name,index):
        def find(node):
            if node.objectName()==name:return node
            for child in getattr(node,'childItems',lambda:[])():
                found=find(child)
                if found is not None:return found
            return None
        control=obj.findChild(QObject,name)
        if control is None:control=find(obj)
        assert control is not None,(warnings,obj.property('sources'),obj.property('config'),[child.objectName() for child in obj.childItems()])
        control.setProperty('currentIndex',index)
        expression=QQmlExpression(QQmlEngine.contextForObject(control),control,f'activated({index})');expression.evaluate()
        assert not expression.hasError(),expression.error().toString()
        QCoreApplication.processEvents()
    activate('colorPipelineMode',1);assert c.colorPipeline['mode']=='metadata'
    activate('colorSource_'+aid,2);assert c.colorSources[0]['override']=='pq'
    activate('colorUnknownPolicy',1);assert c.colorPipeline['unknownPolicy']=='sdr709'
    activate('colorToneAlgorithm',1);assert c.colorPipeline['toneMap']=='reinhard' and c.colorPipeline['toneMapParam']==.5
    obj.setProperty('controller',None);QCoreApplication.processEvents();assert not warnings,warnings
    obj.deleteLater();QCoreApplication.processEvents()


def test_hdr_without_management_is_refused_and_managed_render_tags_sdr(editor,tmp_path):
    from editor_suite import EditorSuiteError
    from app.bootstrap import resolve_ffprobe
    suite,pid,_,c,_=editor;before=suite._project_path(pid).read_bytes();work=tmp_path/'work';work.mkdir()
    with pytest.raises(EditorSuiteError) as exc:suite._render_command(suite.get_project(pid),tmp_path/'bad.mp4',work_dir=work,profile='quality',encoder='cpu',spec={'resolution':'source'})
    assert exc.value.code=='COLOR_MANAGEMENT' and suite._project_path(pid).read_bytes()==before
    assert c.setColorPipelineMode('metadata')
    metadata={};output=tmp_path/'sdr.mp4'
    command,total=suite._render_command(suite.get_project(pid),output,work_dir=work,profile='quality',encoder='cpu',spec={'resolution':'source'},metadata=metadata)
    assert total==1 and metadata['colorPipeline']['inputs'][0]['interpretation']['transfer']=='smpte2084'
    subprocess.run(command,check=True,capture_output=True,timeout=20,creationflags=subprocess.CREATE_NO_WINDOW)
    probe=json.loads(subprocess.run([str(resolve_ffprobe()),'-v','error','-show_streams','-of','json',str(output)],check=True,capture_output=True,timeout=10,creationflags=subprocess.CREATE_NO_WINDOW).stdout)
    video=next(s for s in probe['streams'] if s['codec_type']=='video')
    assert (video['color_primaries'],video['color_transfer'],video['color_space'],video['color_range'])==('bt709','bt709','bt709','tv')
    subprocess.run([suite.ffmpeg,'-v','error','-xerror','-i',str(output),'-f','null','-'],check=True,capture_output=True,timeout=15,creationflags=subprocess.CREATE_NO_WINDOW)


def test_old_explicit_hdr_mode_moves_before_composition_without_two_tonemaps(editor,tmp_path):
    from editor_suite import GradePatch
    suite,pid,_,_,_=editor
    suite.set_grade(pid,GradePatch(expectedRevision=suite.get_project(pid)['revision'],toneMap='hdr_to_sdr',enabled=False))
    work=tmp_path/'work';work.mkdir();metadata={}
    command,_=suite._render_command(suite.get_project(pid),tmp_path/'legacy.mp4',work_dir=work,profile='quality',encoder='cpu',spec={'resolution':'source'},metadata=metadata)
    assert metadata['colorPipeline']['version']==2
    graph=command[command.index('-filter_complex')+1]
    assert graph.count('tonemap=tonemap=hable')==1 and 'hdr_to_sdr' not in graph


def test_old_explicit_hdr_mode_is_shown_as_active_without_rewriting_the_project(editor):
    from editor_suite import GradePatch
    suite,pid,_,controller,_=editor
    suite.set_grade(pid,GradePatch(expectedRevision=suite.get_project(pid)['revision'],toneMap='hdr_to_sdr',enabled=False))
    controller.refresh();before=suite._project_path(pid).read_bytes()
    assert effective_pipeline(suite.get_project(pid)['grade']) is not None
    assert controller.colorPipeline['enabled'] and controller.colorPipeline['mode']=='metadata'
    assert controller.colorPipeline['legacy'] and suite._project_path(pid).read_bytes()==before


def test_custom_source_profile_is_not_mislabeled_as_inherited(editor):
    from editor_suite import GradePatch
    suite,pid,aid,controller,_=editor
    cfg=config(inputOverrides={aid:dict(input='bt2020',inputTransfer='smpte2084',inputRange='full')})
    suite.set_grade(pid,GradePatch(expectedRevision=suite.get_project(pid)['revision'],colorManagement=cfg))
    controller.refresh();before=suite._project_path(pid).read_bytes()
    assert controller.colorSources[0]['override']=='custom'
    assert suite._project_path(pid).read_bytes()==before
