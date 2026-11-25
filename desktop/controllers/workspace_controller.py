"""Geometria do desktop, separada dos dados e da revisão do projeto."""

from __future__ import annotations

import json
import math
import copy

from PySide6.QtGui import QGuiApplication

from PySide6.QtCore import QObject, Property, Signal, Slot

from editor_core.common import _atomic_json


DEFAULT_GEOMETRY = {"library": 0.23, "inspector": 0.27, "timeline": 0.42}
# P405: limites mínimos em pixels lógicos, independentes do DPI da tela.
MIN_PANEL_PX = {"library": 320, "monitor": 260, "inspector": 260, "timeline": 180}


class WorkspaceController(QObject):
    geometryChanged = Signal()
    errorOccurred = Signal(str)
    panelsChanged = Signal()
    layoutsChanged = Signal()
    layoutApplied = Signal("QVariantMap")
    focusChanged = Signal()
    closingChanged = Signal()

    def __init__(self, suite, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._suite = suite
        self._path = suite.root / "desktop_layout.json"
        self._geometry = dict(DEFAULT_GEOMETRY)
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
            values = [float(raw[key]) for key in DEFAULT_GEOMETRY]
            if self._valid(*values):
                self._geometry = dict(zip(DEFAULT_GEOMETRY, values, strict=True))
        except (OSError, ValueError, TypeError, KeyError):
            # Uma preferência danificada não pode impedir a abertura.
            pass
        self._closing = False
        self._panels = self._default_panels()
        self._layouts = {}
        self._ui = {}
        self._flags = {}
        self._factory_names = set()
        self._screen_geometry = {}
        self._load_panels()
        app = QGuiApplication.instance()
        if app:
            app.screenRemoved.connect(self.recoverPanels)
            app.screenAdded.connect(self._watch_screen)
            for screen in app.screens():self._watch_screen(screen)
            app.focusObjectChanged.connect(self.focusChanged)

    def _watch_screen(self,screen):
        screen.availableGeometryChanged.connect(self.recoverPanels)

    @staticmethod
    def _screen_rects():
        app = QGuiApplication.instance()
        if not app:return []
        result = []
        for idx, screen in enumerate(app.screens()):
            g = screen.availableGeometry()
            name = (screen.name() or '').strip() or f'screen-{idx}'
            result.append((name, g.x(), g.y(), g.width(), g.height()))
        return result

    @staticmethod
    def _screen_key(x, y, screens):
        """P407: nome da tela que contém (x,y), com fallback por sobreposição."""
        for name, sx, sy, sw, sh in screens:
            if sx <= x < sx + sw and sy <= y < sy + sh:return name
        for name, sx, _sy, sw, _sh in screens:
            if x + 48 > sx and x < sx + sw - 48:return name
        return screens[0][0] if screens else ''

    def dockedGeometry(self, width, height, dpi=96.0):
        """P405: converte proporções guardadas em pixels lógicos para o DPI atual."""
        try:
            width = float(width); height = float(height); dpi = float(dpi)
        except (TypeError, ValueError):return {}
        if width <= 0 or height <= 0 or not math.isfinite(dpi) or dpi <= 0:return {}
        scale = min(4.0, max(0.5, dpi / 96.0))
        weights = {**self._geometry,
                   'monitor': max(0.0, 1.0 - self._geometry['library'] - self._geometry['inspector'])}
        min_px = {key: max(float(MIN_PANEL_PX[key]), MIN_PANEL_PX[key] * scale) for key in MIN_PANEL_PX}
        horiz = ('library', 'monitor', 'inspector')
        raw_h = {key: max(min_px[key], weights[key] * width) for key in horiz}
        total_min_h = sum(min_px[key] for key in horiz)
        if sum(raw_h.values()) > width and width >= total_min_h:
            slack = {key: raw_h[key] - min_px[key] for key in horiz}
            total_slack = sum(slack.values())
            avail = width - total_min_h
            for key in horiz:
                raw_h[key] = min_px[key] + (slack[key] * avail / total_slack if total_slack > 0 else 0.0)
        timeline_px = max(min_px['timeline'], weights['timeline'] * height)
        if height >= min_px['timeline'] + min_px['monitor']:
            timeline_px = min(timeline_px, height - min_px['monitor'])
        return {'library': raw_h['library'], 'inspector': raw_h['inspector'],
                'monitor': raw_h['monitor'], 'timeline': timeline_px, 'scale': scale}

    @staticmethod
    def _valid(library: float, inspector: float, timeline: float) -> bool:
        return (all(math.isfinite(v) for v in (library, inspector, timeline))
                and 0.1 <= library <= 0.5 and 0.1 <= inspector <= 0.5
                and library + inspector <= 0.8 and 0.15 <= timeline <= 0.75)

    @Property("QVariantMap", notify=geometryChanged)
    def geometry(self) -> dict:
        return dict(self._geometry)

    @Slot(float, float, float, result=bool)
    def saveGeometry(self, library: float, inspector: float, timeline: float) -> bool:
        if not self._valid(library, inspector, timeline):
            self.errorOccurred.emit("Proporções de painéis inválidas.")
            return False
        values = dict(zip(DEFAULT_GEOMETRY, (library, inspector, timeline), strict=True))
        try:
            self._store(self._state(geometry=values))
            self._geometry = values
            # O gesto já ajustou a UI. Evitar realimentar bindings durante drag.
            return True
        except Exception as exc:
            self.errorOccurred.emit(str(exc)[:300])
            return False

    @Slot(result=bool)
    def resetGeometry(self) -> bool:
        if not self.saveGeometry(**DEFAULT_GEOMETRY):
            return False
        self.geometryChanged.emit()
        return True

    @Slot(float,float,float,result='QVariantMap')
    def dockedSizes(self, width: float, height: float, dpi: float = 96.0) -> dict:
        """P405: tamanhos mínimos/proporcionais para o DPI informado."""
        return self.dockedGeometry(width, height, dpi)

    @Slot(result='QVariantMap')
    def screenGeometry(self) -> dict:
        """P407: geometria salva por monitor, usada ao reconectar/recuperar."""
        return copy.deepcopy(self._screen_geometry)

    @Slot(str,result='QVariantMap')
    def geometryForScreen(self, name: str) -> dict:
        return copy.deepcopy(self._screen_geometry.get(str(name), {}))

    @Slot(str,int,int,int,int,result=bool)
    def saveScreenGeometry(self, name: str, x: int, y: int, width: int, height: int) -> bool:
        if not name or min(width,height) < 1:return False
        key = str(name)[:120]
        record = {'x':int(x),'y':int(y),'width':max(260,min(4096,int(width))),
                  'height':max(MIN_PANEL_PX['timeline'],min(4096,int(height)))}
        state = self._state()
        state['screenGeometry'][key] = record
        try:self._store(state);return True
        except Exception as exc:self.errorOccurred.emit(str(exc)[:300]);return False

    @staticmethod
    def _default_panels():
        return {key: {'visible':True,'detached':False,'x':80,'y':80,'width':size[0],'height':size[1]}
                for key,size in {'library':(440,650),'monitors':(720,540),'tools':(460,680),'timeline':(960,360)}.items()}

    def _state(self, **updates):
        return {**self._geometry,'panels':copy.deepcopy(self._panels),'layouts':copy.deepcopy(self._layouts),
                'ui':dict(self._ui),'flags':dict(self._flags),
                'screenGeometry':copy.deepcopy(self._screen_geometry),
                **(updates.pop('geometry',{})),**updates}

    def _store(self,state):
        _atomic_json(self._path,state)
        self._geometry={k:state[k] for k in DEFAULT_GEOMETRY}
        self._panels=state['panels'];self._layouts=state['layouts'];self._ui=state['ui'];self._flags=state['flags']
        raw_screens=state.get('screenGeometry')
        if isinstance(raw_screens,dict):self._screen_geometry=copy.deepcopy(raw_screens)

    @staticmethod
    def _valid_ui(raw):
        result={}
        for key,limit in (('tools',9),('monitor',3)):
            try:result[key]=max(0,min(limit,int(raw.get(key,0))))
            except (ValueError,TypeError,OverflowError,AttributeError):result[key]=0
        return result

    def _validate_panels(self, raw):
        result=self._default_panels()
        for key,default in result.items():
            record=raw.get(key,{}) if isinstance(raw,dict) else {}
            if isinstance(record,bool):default['visible']=record;continue
            if not isinstance(record,dict):continue
            for flag in ('visible','detached'):default[flag]=bool(record.get(flag,default[flag]))
            for field in ('x','y','width','height'):
                try:
                    value=float(record.get(field,default[field]))
                    if math.isfinite(value):default[field]=int(max(-32000,min(32000,value)))
                except (ValueError,TypeError):pass
            default['width']=max(260,min(4096,default['width']))
            default['height']=max(180,min(4096,default['height']))
            if isinstance(record.get('screen'),str) and record['screen'].strip():
                default['screen']=str(record['screen']).strip()[:120]
        return result

    def _legacy(self, flags):
        panels=self._default_panels()
        panels['library']['visible']=bool(flags.get('media',True))
        panels['timeline']['visible']=bool(flags.get('timeline',True))
        panels['monitors']['visible']=any(flags.get(k,True) for k in ('source','program'))
        panels['tools']['visible']=any(flags.get(k,True) for k in ('inspector','effects','audio','captions','copilot','qc'))
        return panels

    def _load_panels(self):
        try:raw=json.loads(self._path.read_text(encoding='utf-8'))
        except (OSError,ValueError):raw={}
        if not isinstance(raw,dict):raw={}
        try:
            legacy=self._suite.list_workspaces()
            for item in legacy['items']:
                flags=item['layout']
                ui={'tools':{'color':0,'audio':8,'graphics':3,'captions':0}.get(item['id'],0),'monitor':0}
                name=item['name']
                if item.get('builtin'):self._factory_names.add(name)
                elif name in self._factory_names:name=self._imported_name(name)
                self._layouts[name]={'geometry':dict(DEFAULT_GEOMETRY),'panels':self._legacy(flags),'ui':ui,'flags':flags}
                if item['id']==legacy['active'] and 'panels' not in raw:
                    self._panels=self._legacy(flags);self._flags=flags
        except Exception:pass
        if 'panels' in raw:self._panels=self._validate_panels(raw['panels'])
        if isinstance(raw.get('flags'),dict):self._flags={k:bool(v) for k,v in raw['flags'].items()}
        if isinstance(raw.get('ui'),dict):self._ui=self._valid_ui(raw['ui'])
        if isinstance(raw.get('screenGeometry'),dict):
            for name, entry in raw['screenGeometry'].items():
                if not isinstance(entry,dict):continue
                record = {}
                for key in ('x','y','width','height'):
                    try:
                        value = float(entry.get(key, 0))
                        if math.isfinite(value):record[key] = int(max(-32000,min(32000,value)))
                    except (TypeError,ValueError,OverflowError):pass
                if len(record)==4:
                    record['width'] = max(260,min(4096,record['width']))
                    record['height'] = max(MIN_PANEL_PX['timeline'],min(4096,record['height']))
                    self._screen_geometry[str(name)[:120]] = record
        for name,layout in (raw.get('layouts') or {}).items() if isinstance(raw.get('layouts'),dict) else []:
            if isinstance(layout,dict):
                geometry=layout.get('geometry') or {}
                try:
                    if not self._valid(*(float(geometry[k]) for k in DEFAULT_GEOMETRY)):continue
                except (ValueError,TypeError,KeyError):continue
                normalized={'geometry':{k:float(geometry[k]) for k in DEFAULT_GEOMETRY},'panels':self._validate_panels(layout.get('panels')),
                    'ui':self._valid_ui(layout.get('ui')),
                    'flags':layout.get('flags') if isinstance(layout.get('flags'),dict) else {}}
                if name in self._factory_names:
                    if normalized==self._layouts[name]:continue
                    name=self._imported_name(name)
                self._layouts[str(name)[:60]]=normalized

    def _imported_name(self,name):
        number=1
        while True:
            suffix=' (importado)' if number==1 else f' (importado {number})'
            candidate=str(name)[:60-len(suffix)]+suffix
            if candidate not in self._layouts:return candidate
            number+=1

    @Property('QVariantMap',notify=panelsChanged)
    def panels(self):return copy.deepcopy(self._panels)

    @Property('QVariantList',notify=layoutsChanged)
    def layouts(self):return sorted(self._layouts)

    @Property(bool,notify=focusChanged)
    def textInputActive(self):
        app=QGuiApplication.instance();obj=app.focusObject() if app else None
        while obj is not None:
            if obj.property('cursorPosition') is not None or obj.property('consumesTimelineKeys') is True:return True
            obj=obj.parentItem() if hasattr(obj,'parentItem') else None
        return False

    @Slot(str,result=bool)
    def legacyVisible(self,key):return bool(self._flags.get(key,True))

    def _change_panel(self,key,**values):
        if key not in self._panels:return False
        state=self._state();state['panels'][key].update(values)
        if state['panels']==self._panels:return True
        try:self._store(state);self.panelsChanged.emit();return True
        except Exception as exc:self.errorOccurred.emit(str(exc)[:300]);return False

    @Slot(str,bool,result=bool)
    def setDetached(self,key,value):return self._change_panel(key,detached=bool(value))

    @Slot(str,bool,result=bool)
    def setPanelVisible(self,key,value):return self._change_panel(key,visible=bool(value))

    @staticmethod
    def fitWindow(record, screens):
        record=dict(record)
        if not screens:return record
        # Coordenadas lógicas: a escala DPI pertence ao Qt.
        visible=any(record['x']+record['width']>x+48 and record['x']<x+w-48
                    and record['y']+record['height']>y+48 and record['y']<y+h-48 for x,y,w,h in screens)
        x,y,w,h=next((s for s in screens if s[0]<=record['x']<s[0]+s[2] and s[1]<=record['y']<s[1]+s[3]),screens[0])
        record['width']=min(record['width'],w);record['height']=min(record['height'],h)
        if not visible:
            record['x']=x;record['y']=y
        record['x']=max(x,min(record['x'],x+w-record['width']))
        record['y']=max(y,min(record['y'],y+h-record['height']))
        return record

    @Slot(str,result='QVariantMap')
    def windowGeometry(self,key):
        record=self._panels.get(key,{})
        if not record:return {}
        app=QGuiApplication.instance()
        screens=[(s.availableGeometry().x(),s.availableGeometry().y(),s.availableGeometry().width(),s.availableGeometry().height()) for s in app.screens()] if app else []
        return self.fitWindow(record,screens)

    @Slot()
    def recoverPanels(self,*_):
        state=self._state()
        screens=self._screen_rects()
        active_names={s[0] for s in screens}
        for key in state['panels']:
            raw=self._panels.get(key,{})
            record=self.windowGeometry(key)
            if screens and record:
                raw_visible=any(raw.get('x',0)+raw.get('width',0)>sx+48 and raw.get('x',0)<sx+sw-48
                                and raw.get('y',0)+raw.get('height',0)>sy+48 and raw.get('y',0)<sy+sh-48
                                for _n,sx,sy,sw,sh in screens)
                saved_screen=str(raw.get('screen') or '')
                lost_screen=bool(saved_screen and saved_screen not in active_names)
                at_default=(not saved_screen and raw.get('x')==80 and raw.get('y')==80)
                if not raw_visible or lost_screen or at_default:
                    screen_name=self._screen_key(record['x'],record['y'],screens)
                    saved=self._screen_geometry.get(f"{key}@{screen_name}") or self._screen_geometry.get(screen_name)
                    # P407: se a tela de origem saiu, usar a geometria da tela atual
                    # como fallback antes de recortar para os limites visíveis.
                    if saved:
                        rect=dict(saved)
                        rect=self.fitWindow(rect, [(s[1],s[2],s[3],s[4]) for s in screens])
                        record.update(rect)
            state['panels'][key]=record
        try:self._store(state);self.panelsChanged.emit()
        except Exception as exc:self.errorOccurred.emit(str(exc)[:300])

    @Slot(str,int,int,int,int,result=bool)
    def saveWindow(self,key,x,y,width,height):
        if key not in self._panels or min(width,height)<1:return False
        w=max(260,min(4096,int(width)))
        h=max(180,min(4096,int(height)))
        screens=self._screen_rects()
        updates={'x':int(x),'y':int(y),'width':w,'height':h}
        if screens:
            screen=self._screen_key(int(x),int(y),screens)
            if screen:
                updates['screen']=screen
                state=self._state()
                state['panels'][key].update(updates)
                state['screenGeometry'][f"{key}@{screen}"]={'x':int(x),'y':int(y),'width':w,'height':h}
                if state['panels']==self._panels and state['screenGeometry']==self._screen_geometry:return True
                try:self._store(state);self.panelsChanged.emit();return True
                except Exception as exc:self.errorOccurred.emit(str(exc)[:300]);return False
        return self._change_panel(key,**updates)

    @Slot(str,'QVariantMap',result=bool)
    def saveLayout(self,name,ui):
        name=str(name).strip()
        if not name or len(name)>60 or (name not in self._layouts and len(self._layouts)>=60):return False
        if name in self._factory_names:
            self.errorOccurred.emit('Use outro nome para preservar o layout de fábrica.');return False
        state=self._state()
        state['ui']=self._valid_ui(ui)
        state['layouts'][name]={'geometry':dict(self._geometry),'panels':copy.deepcopy(self._panels),'ui':dict(state['ui']),'flags':dict(self._flags)}
        try:self._store(state);self.layoutsChanged.emit();return True
        except Exception as exc:self.errorOccurred.emit(str(exc)[:300]);return False

    @Slot(str,result=bool)
    def isCustomLayout(self,name):
        return name in self._layouts and name not in self._factory_names

    @Slot(str,result=bool)
    def removeLayout(self,name):
        if not self.isCustomLayout(name):return False
        state=self._state();state['layouts'].pop(name)
        try:self._store(state);self.layoutsChanged.emit();return True
        except Exception as exc:self.errorOccurred.emit(str(exc)[:300]);return False

    @Slot('QVariantMap',result=bool)
    def saveUiState(self,ui):
        ui=self._valid_ui(ui)
        if ui==self._ui:return True
        try:self._store(self._state(ui=ui));return True
        except Exception as exc:self.errorOccurred.emit(str(exc)[:300]);return False

    @Slot('QVariantMap','QVariantMap',result=bool)
    def saveDockSizes(self,widths,heights):
        """Resize visible groups without overwriting the weight of absent groups."""
        try:
            widths={k:float(widths.get(k,0)) for k in ('library','monitor','inspector')}
            heights={k:float(heights.get(k,0)) for k in ('timeline','workspace')}
            if any(not math.isfinite(v) or v<0 for v in (*widths.values(),*heights.values())):return False
            weights={**self._geometry,'monitor':1-self._geometry['library']-self._geometry['inspector']}
            active=[k for k,v in widths.items() if v>0]
            if len(active)>1:
                old_total=sum(weights[k] for k in active);new_total=sum(widths[k] for k in active)
                for key in active:weights[key]=old_total*widths[key]/new_total
            if all(v>0 for v in heights.values()):weights['timeline']=heights['timeline']/sum(heights.values())
            return self.saveGeometry(weights['library'],weights['inspector'],weights['timeline'])
        except (TypeError,ValueError,KeyError):return False

    @Slot(str,result=bool)
    def applyLayout(self,name):
        if name not in self._layouts:return False
        item=copy.deepcopy(self._layouts[name]);state=self._state(geometry=item['geometry'],panels=item['panels'],ui=item.get('ui',{}),flags=item.get('flags',{}))
        try:
            self._store(state);self.geometryChanged.emit();self.panelsChanged.emit();self.layoutApplied.emit(dict(self._ui));return True
        except Exception as exc:self.errorOccurred.emit(str(exc)[:300]);return False

    @Slot(result=bool)
    def resetLayout(self):
        state=self._state(geometry=dict(DEFAULT_GEOMETRY),panels=self._default_panels(),ui={},flags={})
        try:self._store(state);self.geometryChanged.emit();self.panelsChanged.emit();self.layoutApplied.emit({});return True
        except Exception as exc:self.errorOccurred.emit(str(exc)[:300]);return False


    @Property('QVariantMap',notify=panelsChanged)
    def uiState(self):return dict(self._ui)

    @Property('QVariantMap',notify=panelsChanged)
    def legacyPanels(self):return dict(self._flags)

    @Property(bool,notify=closingChanged)
    def closing(self):return self._closing

    @Slot()
    def beginShutdown(self):
        self._closing=True
        self.closingChanged.emit()
