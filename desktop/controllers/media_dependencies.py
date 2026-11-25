"""Sondas de FFmpeg/FFprobe assíncronas, limitadas e independentes da IA."""
from __future__ import annotations

from pathlib import Path
import shutil

from PySide6.QtCore import QObject, QProcess, QTimer, Signal


class MediaDependencies(QObject):
    changed = Signal()

    def __init__(self, parent: QObject | None = None, *, timeout_ms: int = 3000):
        super().__init__(parent)
        self._timeout_ms = timeout_ms
        self._processes: dict[str, QProcess] = {}
        self._timers: dict[str, QTimer] = {}
        self._output: dict[str, bytes] = {}
        self._closed = False
        self._generation = 0
        self.state = {'checked':False,'checking':False,'ready':False,'items':[],'message':''}

    def refresh(self, commands: dict[str, str]) -> bool:
        if self._closed or self.state['checking'] or any(p.state() != QProcess.NotRunning for p in self._processes.values()):
            return False
        self._generation += 1
        generation = self._generation
        for process in self._processes.values():
            process.deleteLater()
        for timer in self._timers.values():
            timer.deleteLater()
        self._processes, self._timers, self._output = {}, {}, {}
        rows = [{'id':name,'label':label,'path':str(commands.get(name) or name),
                 'available':False,'status':'checking','version':'','detail':''}
                for name,label in (('ffmpeg','FFmpeg'),('ffprobe','FFprobe'))]
        self.state = {'checked':False,'checking':True,'ready':False,'items':rows,'message':''}
        self.changed.emit()
        for row in rows:
            name, requested = row['id'], row['path']
            resolved = shutil.which(requested)
            if not resolved and Path(requested).is_file():
                resolved = str(Path(requested).resolve())
            if not resolved:
                self._finish(name, 'missing', 'Não encontrado no computador.')
                continue
            row['path'] = resolved
            process = QProcess(self)
            timer = QTimer(self)
            timer.setSingleShot(True)
            self._processes[name], self._timers[name], self._output[name] = process, timer, b''
            process.setProgram(resolved)
            process.setArguments(['-version'])
            process.setStandardErrorFile(QProcess.nullDevice())
            process.readyReadStandardOutput.connect(lambda key=name, gen=generation:self._dispatch(gen,self._drain,key))
            process.finished.connect(lambda code, status, key=name, gen=generation:self._dispatch(gen,self._exited,key,code,status))
            process.errorOccurred.connect(lambda error, key=name, gen=generation:self._dispatch(gen,self._failed,key,error))
            timer.timeout.connect(lambda key=name, gen=generation:self._dispatch(gen,self._timeout,key))
            timer.start(self._timeout_ms)
            process.start()
        return True

    def _dispatch(self, generation, operation, *args):
        if not self._closed and generation == self._generation:
            operation(*args)

    def _row(self, name: str) -> dict:
        return next(row for row in self.state['items'] if row['id'] == name)

    def _drain(self, name: str) -> None:
        # Apenas o prefixo de identificação interessa; não acumular a saída.
        chunk = bytes(self._processes[name].readAllStandardOutput())
        self._output[name] = (self._output.get(name,b'') + chunk)[:4096]

    def _exited(self, name: str, code: int, status: QProcess.ExitStatus) -> None:
        self._drain(name)
        if self._row(name)['status'] != 'checking':
            return
        lines = self._output[name].decode('utf-8',errors='replace').splitlines()
        version = lines[0][:250] if lines else ''
        if code == 0 and status == QProcess.NormalExit and version.startswith(name + ' version '):
            self._row(name)['version'] = version
            self._finish(name, 'available', '')
        else:
            self._finish(name, 'invalid', 'A ferramenta não respondeu com uma versão válida.')

    def _failed(self, name: str, error: QProcess.ProcessError) -> None:
        self._finish(name, 'invalid', 'Não foi possível executar a ferramenta.')

    def _timeout(self, name: str) -> None:
        self._finish(name, 'timeout', 'A ferramenta não respondeu no tempo esperado.')
        self._processes[name].kill()

    def _finish(self, name: str, status: str, detail: str) -> None:
        row = self._row(name)
        if self._closed or row['status'] != 'checking':
            return
        if name in self._timers:
            self._timers[name].stop()
        row.update(status=status,available=status == 'available',detail=detail)
        checking = any(item['status'] == 'checking' for item in self.state['items'])
        missing = [item['label'] for item in self.state['items'] if not item['available']]
        self.state.update(checking=checking,checked=not checking,
                          ready=not checking and not missing,
                          message='' if checking or not missing else 'Ferramentas de mídia indisponíveis: ' + ', '.join(missing) + '.')
        self.changed.emit()

    def shutdown(self) -> None:
        self._closed = True
        for timer in self._timers.values():
            timer.stop()
        for process in self._processes.values():
            process.blockSignals(True)
            if process.state() != QProcess.NotRunning:
                process.kill()
                process.waitForFinished(250)
