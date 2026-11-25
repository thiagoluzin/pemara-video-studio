"""GradeController — camada global de cor via chamada direta ao nucleo.

Backend pronto desde a Onda 7 (`editor_core/grade_graph.py` +
`storage.grade_options/set_grade`). Faltava a ponte para o desktop: este
controller e ela. O QML so desenha sliders; faixas, presets, conversao de
escala e clamps continuam no backend (secao 120: nada de regra na UI).

Escala: a interface trabalha em PORCENTAGEM (o que o usuario ve) e o core
guarda a escala do FFmpeg -- a conversao e `ui_to_grade`/`grade_to_ui`.
"""

from __future__ import annotations

import sys
import math
import uuid
import copy
import threading
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, Property, Signal, Slot

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

sys.path.insert(0, str(REPO_ROOT / "backend"))

from editor_core.edit_commands import EditCommandManager, SetGradeCommand  # noqa: E402
from editor_core.grade_graph import COLOR_BLOCK_KEYS  # noqa: E402
from editor_core.color_graph import CURVE_CHANNELS,WHEEL_BANDS,HSL_BANDS,normalize_wheels,normalize_hsl_secondary  # noqa: E402
from editor_core.grade_controls import bounded_number,curve_points,import_lut  # noqa: E402
from editor_core.color_pipeline import normalize_pipeline,interpretation,TONE_DEFAULTS,effective_pipeline  # noqa: E402
from copilot.task_groups import get_history  # noqa: E402

try:
    from editor_core.grade_graph import (  # noqa: E402
        GRADE_DEFAULTS,
        GRADE_FIELD_KEYS,
        GRADE_PRESETS,
        TONE_MAP_MODES,
        grade_is_neutral,
        grade_to_ui,
        normalize_grade,
        ui_to_grade,
    )
except ImportError:  # pragma: no cover - backend sempre presente no repo
    GRADE_FIELD_KEYS = ()
    GRADE_DEFAULTS = {"enabled": False}
    GRADE_PRESETS = {}


class GradeController(QObject):
    """Ponte QML <-> camada global de cor do projeto."""

    gradeChanged = Signal()
    optionsChanged = Signal()
    errorOccurred = Signal(str)
    editApplied = Signal()
    copiedChanged = Signal()
    referenceStateChanged = Signal()
    _referenceFinished = Signal(object,object,object)

    def __init__(self, suite: Any, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._suite = suite
        self._commands = EditCommandManager(suite,get_history(suite))
        self._gesture = {}
        self._copied = None
        self._reference_request = None
        self._reference_message = ''
        self._threads = set()
        self._referenceFinished.connect(self._finish_reference)
        self._project_id = ""
        self._grade: dict = dict(GRADE_DEFAULTS)
        self._options: dict = {}
        self._load_options()

    def _load_options(self) -> None:
        """Silencioso de proposito: abrir o app sem projeto nao e erro."""
        try:
            self._options = self._suite.grade_options()
        except Exception:
            self._options = {"fields": [], "presets": [], "defaults": dict(GRADE_DEFAULTS)}
        self.optionsChanged.emit()

    # -- projeto ------------------------------------------------------
    def _get_project_id(self) -> str:
        return self._project_id

    def _set_project_id(self, project_id: str) -> None:
        project_id = str(project_id or "")
        if project_id == self._project_id:
            return
        if self._gesture:self._gesture['invalid']=True
        if self._reference_request:
            self._reference_request['cancel'].set();self._reference_request=None
            self._reference_message='';self.referenceStateChanged.emit()
        self._project_id = project_id
        self.refresh()

    projectId = Property(str, _get_project_id, _set_project_id, notify=gradeChanged)

    @Slot(str)
    def setProjectId(self, project_id: str) -> None:
        self._set_project_id(project_id)

    # -- leitura ------------------------------------------------------
    @Slot()
    def refresh(self) -> None:
        """Le a camada do projeto e converte para a escala da UI."""
        if not self._project_id:
            self._grade = dict(GRADE_DEFAULTS)
            self.gradeChanged.emit()
            return
        try:
            project = self._suite.get_project(self._project_id)
            self._grade = normalize_grade(project.get("grade"))
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300])
            self._grade = dict(GRADE_DEFAULTS)
        self.gradeChanged.emit()

    def _get_grade(self) -> dict:
        """Valores na escala da INTERFACE (porcentagem) + enabled."""
        out: dict = {"enabled": bool(self._grade.get("enabled"))}
        out["toneMap"] = self._grade.get("toneMap", "none")
        out["hasColorManagement"] = bool(self._grade.get("colorManagement"))
        for key in GRADE_FIELD_KEYS:
            out[key] = grade_to_ui(key, self._grade.get(key, GRADE_DEFAULTS.get(key)))
        return out

    grade = Property("QVariantMap", _get_grade, notify=gradeChanged)

    def _get_options(self) -> dict:
        return self._options

    options = Property("QVariantMap", _get_options, notify=optionsChanged)

    def _get_blocks(self):
        return dict(curves={k:copy.deepcopy((self._grade.get('curves') or {}).get(k,[[0,0],[1,1]])) for k in CURVE_CHANNELS},
                    wheels=normalize_wheels(self._grade.get('wheels')),hslSecondary=normalize_hsl_secondary(self._grade.get('hslSecondary')),
                    lut=copy.deepcopy(self._grade.get('lut') or {}))
    colorBlocks=Property('QVariantMap',_get_blocks,notify=gradeChanged)
    hasCopiedCorrection=Property(bool,lambda self:self._copied is not None,notify=copiedChanged)
    referenceBusy=Property(bool,lambda self:self._reference_request is not None,notify=referenceStateChanged)
    referenceMessage=Property(str,lambda self:self._reference_message,notify=referenceStateChanged)

    def _get_video_clips(self):
        if not self._project_id:return []
        try:project=self._suite.get_project(self._project_id)
        except Exception:return []
        assets={a['assetId']:a for a in project.get('assets',[])}
        return [dict(clipId=c['clipId'],label=str(c.get('label') or assets.get(c.get('assetId'),{}).get('name') or c['clipId'])+f" · {c.get('timelineStart',0):.2f}s")
                for c in project.get('clips',[]) if c['track'] in ('video','overlay') and c.get('assetId')]
    videoClips=Property('QVariantList',_get_video_clips,notify=gradeChanged)

    _INPUT_PROFILES={
        'metadata':dict(input='auto',inputTransfer='auto',inputRange='auto'),
        'pq':dict(input='bt2020',inputTransfer='smpte2084',inputRange='limited'),
        'hlg':dict(input='bt2020',inputTransfer='arib-std-b67',inputRange='limited'),
        'sdr709':dict(input='bt709',inputTransfer='bt709',inputRange='limited'),
        'sdr2020':dict(input='bt2020',inputTransfer='bt2020-10',inputRange='limited'),
        'sdr709full':dict(input='bt709',inputTransfer='bt709',inputRange='full'),
        'p3':dict(input='smpte432',inputTransfer='iec61966-2-1',inputRange='limited'),
    }
    _OUTPUT_PROFILES={
        'sdr709':dict(working='bt709',output='bt709',outputTransfer='bt709'),
        'hdr10_pq':dict(working='bt2020',output='bt2020',outputTransfer='smpte2084'),
        'hdr_hlg':dict(working='bt2020',output='bt2020',outputTransfer='arib-std-b67'),
        'sdr2020':dict(working='bt2020',output='bt2020',outputTransfer='bt2020-10'),
        'display_p3':dict(working='smpte432',output='smpte432',outputTransfer='iec61966-2-1'),
        'work2020_sdr709':dict(working='bt2020',output='bt709',outputTransfer='bt709'),
    }

    def _pipeline_base(self):
        raw=self._grade.get('colorManagement') or {}
        if raw.get('version') in (2,3):return normalize_pipeline(raw)
        migrated=effective_pipeline(self._grade)
        return migrated or normalize_pipeline(dict(version=2,enabled=False))

    def _pipeline_state(self):
        cfg=self._pipeline_base()
        ver=int(cfg.get('version',2))
        chosen=interpretation(cfg,version=ver)
        cfg['mode']='off' if not cfg['enabled'] else next((key for key,value in self._INPUT_PROFILES.items() if value==chosen),'custom')
        cm=self._grade.get('colorManagement') or {}
        cfg['legacy']=(bool(cm) and cm.get('version') not in (2,3)) or (not cm and self._grade.get('toneMap')=='hdr_to_sdr')
        out_tuple=dict(working=cfg['working'],output=cfg['output'],outputTransfer=cfg.get('outputTransfer','bt709'))
        cfg['outputMode']=next((key for key,value in self._OUTPUT_PROFILES.items() if value==out_tuple),'custom')
        cfg.setdefault('outputTransfer','bt709')
        cfg.setdefault('gamutCompression','clip')
        return cfg
    colorPipeline=Property('QVariantMap',_pipeline_state,notify=gradeChanged)

    def _color_sources(self):
        if not self._project_id:return []
        try:assets=self._suite.get_project(self._project_id).get('assets',[])
        except Exception:return []
        rows=[];overrides=self._pipeline_base()['inputOverrides']
        for asset in assets:
            if asset.get('kind') not in ('video','image'):continue
            data=asset.get('colorInfo') or {};override=overrides.get(asset['assetId'])
            mode='inherit' if override is None else next((k for k,v in self._INPUT_PROFILES.items() if v==override),'custom')
            tags=' / '.join(str(data.get(k) or '?') for k in ('color_primaries','color_transfer','color_space','color_range','pix_fmt'))
            rows.append(dict(assetId=asset['assetId'],label=asset.get('name') or asset['assetId'],tags=tags,override=mode))
        return rows
    colorSources=Property('QVariantList',_color_sources,notify=gradeChanged)

    @Slot(str,result=bool)
    def setColorPipelineMode(self,mode):
        if mode not in ('off',*self._INPUT_PROFILES):return False
        cfg=self._pipeline_base();cfg['enabled']=mode!='off'
        if mode=='p3':cfg['version']=3
        if mode!='off':cfg.update(self._INPUT_PROFILES[mode])
        return self._apply(colorManagement=normalize_pipeline(cfg),toneMap='none')

    @Slot(str,result=bool)
    def setColorOutputMode(self,mode:str)->bool:
        if mode not in self._OUTPUT_PROFILES:return False
        try:
            cfg=self._pipeline_base()
            if mode!='sdr709' or cfg.get('version')==3:cfg['version']=3
            cfg.update(self._OUTPUT_PROFILES[mode])
            if cfg.get('version',2)<3:cfg.pop('outputTransfer',None)
            cfg=normalize_pipeline(cfg)
        except ValueError as exc:self.errorOccurred.emit(str(exc));return False
        return self._apply(colorManagement=cfg,toneMap='none')

    @Slot(str,str,result=bool)
    def setColorPipelineOption(self,key,value):
        if key not in ('toneMap','unknownPolicy','sourcePeakNits','targetNits','toneMapParam','gamutCompression'):return False
        try:
            cfg=self._pipeline_base()
            if key=='gamutCompression':cfg['version']=3
            cfg[key]=value
            if key=='toneMap' and value in TONE_DEFAULTS:cfg['toneMapParam']=TONE_DEFAULTS[value]
            cfg=normalize_pipeline(cfg)
        except ValueError as exc:self.errorOccurred.emit(str(exc));return False
        return self._apply(colorManagement=cfg)

    @Slot(str,str,result=bool)
    def setSourceColorProfile(self,asset_id,mode):
        if mode not in ('inherit',*self._INPUT_PROFILES):return False
        if asset_id not in {a['assetId'] for a in self._color_sources()}:
            self.errorOccurred.emit('A mídia de interpretação não pertence ao projeto atual.');return False
        cfg=self._pipeline_base()
        if mode=='p3':cfg['version']=3
        if mode=='inherit':cfg['inputOverrides'].pop(asset_id,None)
        else:cfg['inputOverrides'][asset_id]=dict(self._INPUT_PROFILES[mode])
        return self._apply(colorManagement=normalize_pipeline(cfg))

    @Slot(str, result=float)
    def uiValue(self, key: str) -> float:
        """Valor atual de um campo na escala da interface."""
        return grade_to_ui(key, self._grade.get(key, GRADE_DEFAULTS.get(key)))

    @Slot(result=bool)
    def isNeutral(self) -> bool:
        return grade_is_neutral(self._grade)

    @Slot(result="QVariantList")
    def presetIds(self) -> list:
        return [str(item.get("id")) for item in (self._options.get("presets") or [])]

    # -- escrita ------------------------------------------------------
    @Slot(str, result=bool)
    def setToneMap(self, mode: str) -> bool:
        if mode not in TONE_MAP_MODES:
            self.errorOccurred.emit("Conversão de cor desconhecida.")
            return False
        if mode in ('hdr_to_sdr','wide_to_sdr'):
            return self.setColorPipelineMode('pq' if mode=='hdr_to_sdr' else 'sdr2020')
        if mode=='log_to_709':
            self.errorOccurred.emit('Log de câmera exige perfil ou LUT específico; não será tratado como Rec.709 genérico.')
            return False
        if self._grade.get("colorManagement"):
            self.errorOccurred.emit("O projeto usa gerenciamento de cor avançado. Ajuste essa configuração antes de trocar a conversão.")
            return False
        return self._apply(toneMap=mode)

    @Slot(str, result=bool)
    def beginGesture(self, key: str) -> bool:
        self._gesture={}
        if not self._project_id or key not in (*GRADE_FIELD_KEYS,*COLOR_BLOCK_KEYS):return False
        project=self._suite.get_project(self._project_id)
        self._gesture=dict(key=key,projectId=self._project_id,revision=int(project['revision']),token=uuid.uuid4().hex)
        return True

    @Slot()
    def endGesture(self) -> None:
        self._gesture={}

    def _apply(self, **fields: Any) -> bool:
        """Same shared history as timeline, with a delta limited to grade keys."""
        if not self._project_id:
            self.errorOccurred.emit("Nenhum projeto aberto.")
            return False
        try:
            revision=int(self._suite.get_project(self._project_id).get('revision') or 0)
            gesture=self._gesture
            if gesture and set(fields)=={gesture['key']}:
                if gesture.get('invalid') or gesture['projectId']!=self._project_id or gesture['revision']!=revision:
                    gesture['invalid']=True
                    raise ValueError('O contexto mudou durante o ajuste de cor. Inicie outro gesto.')
                token=gesture['token'];key='grade:'+gesture['key']
            else:
                self.endGesture();token=None;key=None
            command=SetGradeCommand(fields=fields,coalesce_key=key,gesture_token=token)
            updated=self._commands.execute(self._project_id,command,revision=revision)
            if token:self._gesture['revision']=int(updated['revision'])
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300])
            return False
        self.refresh()
        self.editApplied.emit()
        return True

    @Slot(str, float, result=bool)
    def setField(self, key: str, ui_percent: float) -> bool:
        """Slider: porcentagem da UI -> escala do FFmpeg -> core."""
        key = str(key or "").strip()
        if key not in GRADE_FIELD_KEYS:
            self.errorOccurred.emit(f"Campo de cor desconhecido: {key}")
            return False
        try:
            number=float(ui_percent)
            if not math.isfinite(number):raise ValueError('Valor não finito.')
            value = ui_to_grade(key, number)
        except (TypeError, ValueError):
            self.errorOccurred.emit("Valor invalido.")
            return False
        return self._apply(**{key: value})

    @Slot(str, result=bool)
    def applyPreset(self, preset_id: str) -> bool:
        preset_id = str(preset_id or "").strip().lower()
        if preset_id not in GRADE_PRESETS:
            self.errorOccurred.emit(f"Preset desconhecido: {preset_id}")
            return False
        return self._apply(preset=preset_id)

    @Slot(bool, result=bool)
    def setEnabled(self, enabled: bool) -> bool:
        """Ligar/desligar sem apagar os valores (antes/depois)."""
        return self._apply(enabled=bool(enabled))

    @Slot(result=bool)
    def reset(self) -> bool:
        """Preset neutro: volta tudo ao default mantendo a camada ligada."""
        return self._apply(enabled=True,**{k: GRADE_DEFAULTS[k] for k in GRADE_FIELD_KEYS},
                           **{key:{} for key in ('curves','wheels','hslSecondary','lut')})

    @Slot(str,'QVariantList',result=bool)
    def setCurve(self,channel,points):
        try:
            if channel not in CURVE_CHANNELS:raise ValueError('Canal de curva inválido.')
            values=curve_points(points)
            with self._suite.lock:
                current=normalize_grade(self._suite.get_project(self._project_id).get('grade'))
                curves=copy.deepcopy(current.get('curves') or {});curves[channel]=values
                return self._apply(curves=curves)
        except Exception as exc:self.errorOccurred.emit(str(exc)[:300]);return False

    @Slot(str,str,float,result=bool)
    def setWheel(self,band,channel,value):
        try:
            if band not in WHEEL_BANDS or channel not in ('r','g','b'):raise ValueError('Roda/canal de cor inválido.')
            number=bounded_number(value,-1,1)
            with self._suite.lock:
                values=normalize_wheels(self._suite.get_project(self._project_id).get('grade',{}).get('wheels'))
                values[band][channel]=number;return self._apply(wheels=values)
        except Exception as exc:self.errorOccurred.emit(str(exc)[:300]);return False

    @Slot(str,str,float,result=bool)
    def setHsl(self,band,field,value):
        try:
            if band not in HSL_BANDS or field not in ('hue','saturation','lightness'):raise ValueError('Faixa HSL inválida.')
            number=bounded_number(value,-180 if field=='hue' else -1,180 if field=='hue' else 1)
            with self._suite.lock:
                values=normalize_hsl_secondary(self._suite.get_project(self._project_id).get('grade',{}).get('hslSecondary'))
                values[band][field]=number;return self._apply(hslSecondary=values)
        except Exception as exc:self.errorOccurred.emit(str(exc)[:300]);return False

    @Slot(str,result=bool)
    def clearColorBlock(self,key):
        if key not in ('curves','wheels','hslSecondary','lut'):return False
        return self._apply(**{key:{}})

    @Slot(str,result=bool)
    def setLut(self,path):
        from desktop.local_paths import local_path
        try:
            with self._suite.lock:
                project_id=self._project_id
                if not project_id:raise ValueError('Abra um projeto antes de importar a LUT.')
                lut=import_lut(self._suite,project_id,local_path(path))
                return self._apply(lut=lut)
        except Exception as exc:self.errorOccurred.emit(str(exc)[:300]);return False

    @Slot(float,result=bool)
    def setLutIntensity(self,value):
        try:
            number=bounded_number(value,0,1)
            with self._suite.lock:
                lut=copy.deepcopy(self._suite.get_project(self._project_id).get('grade',{}).get('lut') or {})
                if not lut:raise ValueError('Importe uma LUT antes de ajustar sua intensidade.')
                lut['intensity']=number;return self._apply(lut=lut)
        except Exception as exc:self.errorOccurred.emit(str(exc)[:300]);return False

    @Slot(result=bool)
    def copyCorrection(self):
        if not self._project_id:return False
        self._copied={k:copy.deepcopy(v) for k,v in normalize_grade(self._suite.get_project(self._project_id).get('grade')).items() if k not in ('colorManagement','toneMap')}
        self.copiedChanged.emit();return True

    @Slot(result=bool)
    def pasteCorrection(self):
        if self._copied is None or not self._project_id:return False
        try:
            with self._suite.lock:
                grade=copy.deepcopy(self._copied);lut=grade.get('lut')
                if lut:
                    new=import_lut(self._suite,self._project_id,lut['path'])
                    if lut.get('sha256') and new['sha256']!=lut['sha256']:raise ValueError('A LUT copiada foi alterada; copie a correção novamente.')
                    new['intensity']=lut['intensity'];new['name']=lut.get('name',new['name']);grade['lut']=new
                return self._apply(**{**{key:{} for key in ('curves','wheels','hslSecondary','lut')},**grade})
        except Exception as exc:self.errorOccurred.emit(str(exc)[:300]);return False

    @Slot(str,str,float,result=bool)
    def matchReference(self,target_id,reference_id,strength=1.0):
        if not self._project_id or self._reference_request:return False
        from editor_suite import ClipColorMatch
        try:
            spec=ClipColorMatch(expectedRevision=int(self._suite.get_project(self._project_id)['revision']),referenceClipId=reference_id,strength=strength)
        except Exception as exc:self.errorOccurred.emit(str(exc)[:300]);return False
        request=dict(projectId=self._project_id,cancel=threading.Event());self._reference_request=request
        self._reference_message='Medindo a cor média dos arquivos no início dos recortes…';self.referenceStateChanged.emit()
        def worker():
            result=None;error=None
            try:
                from editor_core.color_reference import analyze_reference
                from editor_core.edit_commands import MatchColorCommand
                from engines.media.process import cancellable_lock
                analysis=analyze_reference(self._suite,request['projectId'],target_id,spec,request['cancel'])
                with cancellable_lock(self._suite.lock,request['cancel']):
                    result=self._commands.execute(request['projectId'],MatchColorCommand(clip_id=target_id,
                        reference_id=reference_id,analysis=analysis,cancel_event=request['cancel']),revision=spec.expectedRevision)
            except Exception as exc:error=f"[{getattr(exc,'code','ERRO')}] {exc}"[:300]
            self._referenceFinished.emit(request,result,error)
        thread=threading.Thread(target=worker,daemon=True);request['thread']=thread;self._threads.add(thread);thread.start()
        return True

    @Slot(object,object,object)
    def _finish_reference(self,request,result,error):
        self._threads.discard(request['thread'])
        if self._reference_request is not request:return
        self._reference_request=None
        if result:
            self._reference_message='Cor média aproximada; Desfazer restaura o clipe.'
            self.refresh();self.editApplied.emit()
        elif request['cancel'].is_set():self._reference_message='Análise de referência cancelada.'
        else:self._reference_message=error or 'Não foi possível analisar a referência.';self.errorOccurred.emit(self._reference_message)
        self.referenceStateChanged.emit()

    @Slot()
    def cancelReference(self):
        if self._reference_request:self._reference_request['cancel'].set()

    @Slot()
    def shutdown(self):
        if self._reference_request:self._reference_request['cancel'].set()
        for thread in list(self._threads):thread.join(timeout=2)
