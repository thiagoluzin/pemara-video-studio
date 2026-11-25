"""User-started local microphone recording; never opens a device on construction."""
from __future__ import annotations

import array
import json
import math
from pathlib import Path
import threading
import time
import uuid
import wave
import struct

from PySide6.QtCore import QObject, Property, QTimer, Signal, Slot
from PySide6.QtMultimedia import QAudioFormat, QAudioSink, QAudioSource, QMediaDevices, QtAudio


def pcm16(data: bytes, sample_format: QAudioFormat.SampleFormat) -> tuple[bytes, float]:
    """Convert complete native samples and measure peak; no sound device is needed."""
    if sample_format==QAudioFormat.SampleFormat.Int16:
        values=array.array('h');values.frombytes(data)
    elif sample_format==QAudioFormat.SampleFormat.Float:
        raw=array.array('f');raw.frombytes(data)
        values=array.array('h',(round(max(-1,min(1,v if math.isfinite(v) else 0))*32767) for v in raw))
    elif sample_format==QAudioFormat.SampleFormat.Int32:
        raw=array.array('i');raw.frombytes(data);values=array.array('h',(max(-32768,min(32767,v>>16)) for v in raw))
    elif sample_format==QAudioFormat.SampleFormat.UInt8:
        values=array.array('h',((v-128)<<8 for v in data))
    else:raise ValueError('Formato de entrada de áudio não suportado.')
    return values.tobytes(),max((abs(v)/32768 for v in values),default=0)


def repair_recording_header(path: Path, rate: int, channels: int) -> int:
    """Recover our PCM16 WAV after a crash, retaining every original data byte."""
    with path.open('r+b') as file:
        header=file.read(44)
        if (len(header)!=44 or header[:4]!=b'RIFF' or header[8:16]!=b'WAVEfmt '
                or header[36:40]!=b'data' or struct.unpack('<H',header[20:22])[0]!=1
                or struct.unpack('<H',header[34:36])[0]!=16):
            raise ValueError('Cabeçalho da tomada inválido; arquivo original preservado.')
        if struct.unpack('<HI',header[22:28])!=(channels,rate):raise ValueError('Formato da tomada mudou.')
        size=path.stat().st_size-44
        frames=size//(channels*2);data_size=frames*channels*2
        if data_size>0xffffffff-36:raise ValueError('Tomada muito longa para este formato WAV.')
        if struct.unpack('<I',header[40:44])[0]!=data_size:
            backup=path.with_suffix('.header-before-repair.bin')
            if not backup.exists():backup.write_bytes(header)
            file.seek(4);file.write(struct.pack('<I',36+data_size))
            file.seek(40);file.write(struct.pack('<I',data_size))
    return frames


class RecordingController(QObject):
    stateChanged=Signal()
    errorOccurred=Signal(str)
    assetReady=Signal(str,str,float)  # captured project, asset, insertion time
    _published=Signal(object)

    def __init__(self,suite,parent=None):
        super().__init__(parent)
        self._suite=suite;self._project='';self._phase='idle';self._message='Microfone desligado.'
        self._inputs=[];self._source=None;self._sink=None;self._io=None;self._monitor_io=None
        self._wave=None;self._path=None;self._pending=b'';self._frames=0;self._level=0.0
        self._capture={};self._format=None;self._deadline=0;self._seconds=0;self._closing=False
        self._checkpoint_time=0
        self._work=Path(suite.runtime_root)/'recordings';self._work.mkdir(exist_ok=True)
        self._devices=QMediaDevices(self);self._devices.audioInputsChanged.connect(self.refreshInputs)
        self._timer=QTimer(self);self._timer.setInterval(50);self._timer.timeout.connect(self._tick)
        self._published.connect(self._accept_publication)
        self.refreshInputs()

    inputs=Property('QVariantList',lambda s:s._inputs,notify=stateChanged)
    busy=Property(bool,lambda s:s._phase not in {'idle','error'},notify=stateChanged)
    phase=Property(str,lambda s:s._phase,notify=stateChanged)
    message=Property(str,lambda s:s._message,notify=stateChanged)
    level=Property(float,lambda s:s._level,notify=stateChanged)
    duration=Property(float,lambda s:s._frames/max(1,s._format.sampleRate()) if s._format else 0,notify=stateChanged)
    countdown=Property(int,lambda s:max(0,math.ceil(s._deadline-time.monotonic())) if s._phase=='countdown' else 0,notify=stateChanged)

    @Slot(str)
    def setProjectId(self,project_id):
        if self.busy and project_id!=self._project:
            self._finish(True)
        self._project=project_id

    @Slot()
    def refreshInputs(self):
        devices=QMediaDevices.audioInputs()
        self._inputs=[{'id':bytes(d.id()).hex(),'name':d.description()} for d in devices]
        if self._phase in {'recording','postroll'} and not any(d['id']==self._capture.get('deviceId') for d in self._inputs):
            self._message='O microfone foi desconectado. A tomada será preservada.'
            self._finish(True)
        self.stateChanged.emit()

    @Slot(str,float,int,int,bool,int,result=bool)
    def startRecording(self,device_id,target_seconds,preroll_seconds,postroll_seconds,monitor,alignment_ms):
        if self.busy:return False
        if not self._project or not math.isfinite(target_seconds) or target_seconds<0:
            self.errorOccurred.emit('Abra um projeto e escolha a posição da gravação.');return False
        if not 0<=preroll_seconds<=10 or not 0<=postroll_seconds<=10 or not -2000<=alignment_ms<=2000:
            self.errorOccurred.emit('Use até dez segundos de contagem/cauda e ajuste de ±2000 ms.');return False
        devices=QMediaDevices.audioInputs()
        device=next((d for d in devices if bytes(d.id()).hex()==device_id),None)
        if device is None:
            self.errorOccurred.emit('O microfone selecionado não está disponível. Atualize os dispositivos.');return False
        self._device=device;self._frames=0;self._pending=b'';self._path=None;self._level=0
        self._capture={'projectId':self._project,'deviceId':device_id,'deviceName':device.description(),
            'timelineStart':max(0,target_seconds-alignment_ms/1000),'alignmentMs':alignment_ms,
            'postrollSeconds':postroll_seconds,'monitor':bool(monitor),'canceled':False}
        self._deadline=time.monotonic()+preroll_seconds;self._phase='countdown'
        self._message='Preparando gravação…';self._timer.start();self.stateChanged.emit()
        if preroll_seconds==0:self._begin()
        return self._phase!='error'

    def _begin(self):
        try:
            self._suite.get_project(self._capture['projectId'])
            fmt=self._device.preferredFormat()
            preferred=QAudioFormat(fmt);preferred.setSampleFormat(QAudioFormat.SampleFormat.Int16)
            preferred.setChannelCount(min(2,fmt.channelCount()))
            if self._device.isFormatSupported(preferred):fmt=preferred
            if fmt.channelCount()>2 or fmt.sampleRate()<=0:raise ValueError('Use uma entrada mono ou estéreo.')
            self._format=fmt;self._path=self._work/(uuid.uuid4().hex+'.wav')
            self._wave=wave.open(str(self._path),'wb');self._wave.setnchannels(fmt.channelCount())
            self._wave.setsampwidth(2);self._wave.setframerate(fmt.sampleRate())
            self._capture.update(path=str(self._path),sampleRate=fmt.sampleRate(),channels=fmt.channelCount())
            self._checkpoint_time=time.monotonic()
            self._save_metadata()
            self._source=QAudioSource(self._device,fmt,self)
            self._source.stateChanged.connect(self._audio_state)
            self._phase='recording';self._io=self._source.start()
            if self._io is None or self._source.error()!=QtAudio.Error.NoError:
                raise ValueError('O microfone não abriu. Confira a permissão de gravação do Windows e o dispositivo.')
            self._io.readyRead.connect(self._drain)
            if self._capture['monitor']:
                self._sink=QAudioSink(fmt,self);self._sink.setVolume(.5);self._monitor_io=self._sink.start()
            self._message='Gravando…';self.stateChanged.emit()
        except Exception as exc:
            self._finish(False);self._phase='error';self._message=str(exc);self.errorOccurred.emit(str(exc));self.stateChanged.emit()

    def _audio_state(self,state):
        if self._phase in {'recording','postroll'} and self._source and self._source.error()!=QtAudio.Error.NoError:
            self._message='A entrada de áudio falhou; a tomada disponível será preservada.'
            self._finish(True)

    def _drain(self):
        if self._io is None or self._wave is None:return
        try:
            raw=self._pending+bytes(self._io.readAll())
            alignment=self._format.bytesPerFrame();size=len(raw)//alignment*alignment
            self._pending=raw[size:];raw=raw[:size]
            if not raw:return
            data,self._level=pcm16(raw,self._format.sampleFormat())
            self._wave.writeframesraw(data);self._frames+=len(data)//(2*self._format.channelCount())
            if self._monitor_io is not None:self._monitor_io.write(raw)
        except Exception as exc:
            self._message='A gravação foi interrompida: '+str(exc)
            self._finish(True)

    def _tick(self):
        if self._phase=='countdown' and time.monotonic()>=self._deadline:self._begin()
        elif self._phase=='postroll' and time.monotonic()>=self._deadline:self._finish(True)
        elif self._phase=='recording' and self.duration>=3600:self._finish(True)
        if self._phase in {'recording','postroll'} and time.monotonic()-self._checkpoint_time>=2:
            try:
                self._wave.writeframes(b'')
                self._capture['frames']=self._frames;self._save_metadata();self._checkpoint_time=time.monotonic()
            except OSError as exc:
                self._message='Falha ao gravar a tomada: '+str(exc);self._finish(True)
        self.stateChanged.emit()

    @Slot(result=bool)
    def stopRecording(self):
        if self._phase=='countdown':self._finish(False);return True
        if self._phase not in {'recording','postroll'}:return False
        if self._capture.get('postrollSeconds',0) and self._phase=='recording':
            self._phase='postroll';self._deadline=time.monotonic()+self._capture['postrollSeconds']
            self._message='Concluindo a cauda da gravação…';self.stateChanged.emit()
        else:self._finish(True)
        return True

    @Slot(result=bool)
    def cancelRecording(self):
        if self._phase not in {'countdown','recording','postroll'}:return False
        self._capture['canceled']=True;self._finish(False);return True

    def _save_metadata(self):
        if self._path is None:return
        from editor_core.common import _atomic_json
        _atomic_json(self._path.with_suffix('.json'),self._capture)

    def _finish(self,publish):
        if self._phase in {'idle','error','finalizing'}:return
        self._phase='finalizing';self._timer.stop()
        if self._io is not None:
            try:self._io.readyRead.disconnect(self._drain)
            except (RuntimeError,TypeError):pass
            self._drain()
        if self._source is not None:self._source.stop();self._source.deleteLater();self._source=None
        if self._sink is not None:self._sink.stop();self._sink.deleteLater();self._sink=None
        self._io=None;self._monitor_io=None;self._level=0
        if self._wave is not None:
            try:self._wave.close()
            except OSError:pass
            self._wave=None
        self._capture.update(frames=self._frames,finished=True)
        try:self._save_metadata()
        except OSError as exc:self.errorOccurred.emit('A tomada foi mantida, mas o registro falhou: '+str(exc))
        if publish and self._path is not None and self._frames>0 and not self._closing:
            self._publish(dict(self._capture))
        else:
            self._phase='idle';self._message='Gravação mantida para recuperação.' if self._frames else 'Gravação cancelada.'
        self.stateChanged.emit()

    def _publish(self,metadata):
        def worker():
            try:
                source=Path(metadata['path']).resolve(strict=True)
                if not source.is_relative_to(self._work.resolve()):raise ValueError('Caminho de gravação inválido.')
                asset=self._suite.register_recording(metadata['projectId'],source,metadata)
                metadata['importedAssetId']=asset['assetId']
                from editor_core.common import _atomic_json
                _atomic_json(source.with_suffix('.json'),metadata)
                self._published.emit({'metadata':metadata,'asset':asset})
            except Exception as exc:self._published.emit({'error':str(exc),'metadata':metadata})
        threading.Thread(target=worker,name='pvs-recording-publish',daemon=True).start()

    @Slot(object)
    def _accept_publication(self,result):
        self._phase='idle'
        if result.get('error'):
            self._message='A gravação foi preservada para recuperação: '+result['error']
            self.errorOccurred.emit(self._message)
        else:
            item=result['metadata'];self._message='Tomada salva na biblioteca.'
            self.assetReady.emit(item['projectId'],result['asset']['assetId'],float(item['timelineStart']))
        self.stateChanged.emit()

    @Slot(result=int)
    def recoverRecordings(self):
        if self.busy:return 0
        for path in self._work.glob('*.json'):
            try:metadata=json.loads(path.read_bytes())
            except (ValueError,OSError):continue
            if (metadata.get('projectId')==self._project
                    and not metadata.get('canceled') and not metadata.get('importedAssetId')):
                try:
                    source=Path(metadata['path']).resolve(strict=True)
                    if not source.is_relative_to(self._work.resolve()):continue
                    metadata['frames']=repair_recording_header(source,int(metadata['sampleRate']),int(metadata['channels']))
                    if not metadata['frames']:continue
                except (ValueError,OSError,KeyError):continue
                self._phase='finalizing';self._message='Recuperando a tomada…';self._publish(metadata)
                self.stateChanged.emit();return 1
        self._message='Nenhuma tomada pendente neste projeto.';self.stateChanged.emit();return 0

    def shutdown(self):
        self._closing=True
        if self._phase in {'countdown','recording','postroll'}:self._finish(False)
