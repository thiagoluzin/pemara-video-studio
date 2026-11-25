"""CPU conversion proof is distinct from neural text-synthesis acceptance."""
import json
from pathlib import Path
from .voice_conversion_runtime import sha


def load_cpu_fallback(config,config_path):
    entry=config.get('cpuFallback')
    if entry is None:return None
    if entry['schemaVersion']!=1:raise ValueError('CPU conversion configuration version')
    path=Path(entry['validationPath']);path=path if path.is_absolute() else config_path.parent/path
    path=path.resolve(strict=True)
    if sha(path)!=entry['validationSha256']:raise ValueError('CPU conversion validation changed')
    report=json.loads(path.read_bytes())
    manifest=Path(config['runtimeRoot'])/'manifest.json'
    if (report['status']!='cpu_conversion_signal_and_text_passed' or report['device']!='cpu'
            or report['workerSha256']!=config['workerSha256'] or report['pythonSha256']!=sha(config['pythonPath'])
            or report['modelManifestSha256']!=sha(manifest) or report['fullDecode'] is not True
            or not 0<=report['werAgainstSourceAsr']<=.25):raise ValueError('CPU conversion proof mismatch')
    output=Path(report['outputPath']);output=output if output.is_absolute() else path.parent/output
    if not output.is_file() or sha(output)!=report['outputSha256']:raise ValueError('CPU conversion output changed')
    minimum=max(6.0,float(entry.get('minimumFreeRamGb',6)))
    if not 6<=minimum<=1024:raise ValueError('CPU conversion memory')
    return {**entry,'validationPath':str(path),'minimumFreeRamGb':minimum}
