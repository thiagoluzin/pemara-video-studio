"""OCR of extracted media frames using Windows' installed OCR languages."""
import base64


def command(image_path):
    # Literal is JSON encoded then base64: no shell interpolation of file names.
    import json
    payload=base64.b64encode(json.dumps(str(image_path)).encode()).decode()
    script=r'''
$ErrorActionPreference='Stop'
$ProgressPreference='SilentlyContinue'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
[Windows.Storage.StorageFile,Windows.Storage,ContentType=WindowsRuntime] > $null
[Windows.Graphics.Imaging.BitmapDecoder,Windows.Graphics.Imaging,ContentType=WindowsRuntime] > $null
[Windows.Graphics.Imaging.SoftwareBitmap,Windows.Graphics.Imaging,ContentType=WindowsRuntime] > $null
[Windows.Media.Ocr.OcrEngine,Windows.Foundation,ContentType=WindowsRuntime] > $null
function Await($operation,$type) {
  $method=[System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.IsGenericMethod -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' } | Select-Object -First 1
  $task=$method.MakeGenericMethod($type).Invoke($null,@($operation))
  try { $task.Wait() } catch { throw $task.Exception.Flatten().InnerExceptions[0].ToString() }
  $task.Result
}
$path=ConvertFrom-Json ([Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('PAYLOAD')))
$engine=[Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
if (!$engine) { throw 'Instale um idioma de OCR nas configurações do Windows.' }
$memory=[IO.MemoryStream]::new([IO.File]::ReadAllBytes($path))
$stream=[System.IO.WindowsRuntimeStreamExtensions]::AsRandomAccessStream($memory)
try {
 $decoder=Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
 $bitmap=Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
 try {
  $gray=[Windows.Graphics.Imaging.SoftwareBitmap]::Convert($bitmap,[Windows.Graphics.Imaging.BitmapPixelFormat]::Gray8)
  try { $result=Await ($engine.RecognizeAsync($gray)) ([Windows.Media.Ocr.OcrResult]) } finally { $gray.Dispose() }
  [Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
  @{text=$result.Text;language=$engine.RecognizerLanguage.LanguageTag}|ConvertTo-Json -Compress
 } finally { $bitmap.Dispose() }
} finally { $stream.Dispose(); $memory.Dispose() }
'''.replace('PAYLOAD',payload)
    return ['powershell.exe','-NoProfile','-NonInteractive','-EncodedCommand',
            base64.b64encode(script.encode('utf-16le')).decode()]
