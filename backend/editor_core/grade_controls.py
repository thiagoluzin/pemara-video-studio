"""Strict UI edits and managed LUT resources; legacy project normalization stays tolerant."""
import hashlib
import math
import os
import uuid
from pathlib import Path
from .common import EditorSuiteError


def bounded_number(value,low,high):
    try:number=float(value)
    except (ValueError,TypeError) as exc:raise ValueError('Informe um número válido.') from exc
    if not math.isfinite(number) or not low<=number<=high:raise ValueError(f'Informe um valor entre {low:g} e {high:g}.')
    return number


def curve_points(points):
    if not isinstance(points,(list,tuple)) or not 2<=len(points)<=32:raise ValueError('A curva exige de 2 a 32 pontos.')
    result=[]
    for p in points:
        if not isinstance(p,(list,tuple)) or len(p)!=2:raise ValueError('Cada ponto exige entrada e saída.')
        result.append([bounded_number(p[0],0,1),bounded_number(p[1],0,1)])
    if any(a[0]>=b[0] for a,b in zip(result[:-1],result[1:],strict=True)):raise ValueError('As entradas da curva devem crescer, sem pontos repetidos.')
    return result


def lut_resource_state(project):
    raw=(project.get('grade') or {}).get('lut') or {};path=str(raw.get('path') or '')
    if not path:return None
    try:
        stat=Path(path).stat();return (str(Path(path).resolve()),stat.st_size,stat.st_mtime_ns)
    except OSError:return (path,'missing')


def validate_lut_resource(project):
    grade=project.get('grade') or {};lut=grade.get('lut') or {}
    if not grade.get('enabled') or not lut.get('sha256'):return
    path=Path(lut['path'])
    with path.open('rb') as stream:data=stream.read(16*1024*1024+1)
    if hashlib.sha256(data).hexdigest()!=lut['sha256']:
        raise EditorSuiteError('LUT_RESOURCE_CHANGED','A LUT interna mudou depois da importação. Desative ou remova a LUT e importe uma referência válida.',409)


def import_lut(suite,project_id,path):
    source=Path(path).expanduser().resolve()
    if source.suffix.lower()!='.cube':raise ValueError('Escolha uma LUT 3D no formato .cube.')
    with source.open('rb') as stream:data=stream.read(16*1024*1024+1)
    if len(data)>16*1024*1024:raise ValueError('A LUT ultrapassa 16 MB.')
    text=data.decode('utf-8-sig');size=None;rows=[];minimum=[0,0,0];maximum=[1,1,1]
    for line in text.splitlines():
        line=line.strip()
        if not line or line.startswith('#') or line.upper().startswith('TITLE '):continue
        cells=line.split('#',1)[0].split()
        if not cells:continue
        key=cells[0].upper()
        if key=='LUT_3D_SIZE':
            if size is not None or len(cells)!=2:raise ValueError('Tamanho de LUT 3D inválido.')
            size=int(cells[1])
            if not 2<=size<=65:raise ValueError('LUT 3D aceita tamanhos de 2 a 65.')
        elif key in ('DOMAIN_MIN','DOMAIN_MAX'):
            values=[float(x) for x in cells[1:]]
            if len(values)!=3 or not all(math.isfinite(x) for x in values):raise ValueError('Domínio da LUT inválido.')
            if key=='DOMAIN_MIN':minimum=values
            else:maximum=values
        else:
            if key.startswith('LUT_'):raise ValueError('Escolha uma LUT 3D; LUT 1D não é aceita por este efeito.')
            values=[float(x) for x in cells]
            if len(values)!=3 or not all(math.isfinite(x) for x in values):raise ValueError('Linha de LUT inválida.')
            rows.append(values)
    if size is None or len(rows)!=size**3 or any(a>=b for a,b in zip(minimum,maximum,strict=True)):
        raise ValueError('A LUT não contém a grade 3D completa ou tem domínio inválido.')
    digest=hashlib.sha256(data).hexdigest();directory=suite._project_dir(project_id)/'luts';directory.mkdir(exist_ok=True)
    target=directory/(digest+'.cube')
    if target.exists():
        if hashlib.sha256(target.read_bytes()).hexdigest()!=digest:
            raise EditorSuiteError('LUT_RESOURCE_CHANGED','A cópia interna da LUT foi alterada; preserve o arquivo e importe outra referência.',409)
    else:
        staging=directory/(uuid.uuid4().hex+'.tmp')
        try:
            with staging.open('xb') as stream:stream.write(data)
            os.replace(staging,target)
        finally:staging.unlink(missing_ok=True)
    return dict(path=str(target),intensity=1.0,name=source.name,sha256=digest)
