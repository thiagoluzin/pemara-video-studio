param(
    [string]$Destino = (Join-Path $env:LOCALAPPDATA 'Programs\PemaraVideoStudio'),
    [string]$RestaurarRecibo
)
$ErrorActionPreference = 'Stop'
$exe = Join-Path $PSScriptRoot 'PemaraVideoStudio.exe'
$manifest = Join-Path $PSScriptRoot 'release.json'
if (-not (Test-Path -LiteralPath $exe)) { throw 'O pacote não contém PemaraVideoStudio.exe.' }
$output = Join-Path $PSScriptRoot ('installation-' + [Guid]::NewGuid().ToString('N') + '.json')
$errors = $output + '.stderr.log'
if ($RestaurarRecibo) {
    $arguments = @('--rollback-release', ('"' + [IO.Path]::GetFullPath($RestaurarRecibo) + '"'))
} else {
    if ([IO.Path]::GetFullPath($Destino).TrimEnd('\') -eq $PSScriptRoot.TrimEnd('\')) { throw 'Escolha uma pasta de destino diferente da pasta deste pacote.' }
    $arguments = @('--install-release', ('"' + $manifest + '"'), '--install-dir', ('"' + [IO.Path]::GetFullPath($Destino) + '"'))
}
$previousTemp = $env:TEMP
$previousTmp = $env:TMP
try {
    $privateTemp = Join-Path $PSScriptRoot '.pvs-install-temp'
    New-Item -ItemType Directory -Path $privateTemp -Force | Out-Null
    $env:TEMP = $privateTemp
    $env:TMP = $privateTemp
    $process = Start-Process -FilePath $exe -ArgumentList $arguments -WindowStyle Hidden -PassThru -RedirectStandardOutput $output -RedirectStandardError $errors
    $null = $process.Handle
    $deadline = (Get-Date).AddMinutes(15)
    while (-not $process.WaitForExit(1000)) {
        if ((Get-Date) -ge $deadline) {
            taskkill /PID $process.Id /T /F | Out-Null
            throw "Prazo de instalação esgotado; staging e recibos preservados em $output."
        }
    }
} finally {
    $env:TEMP = $previousTemp
    $env:TMP = $previousTmp
}
if ($process.ExitCode -ne 0) { throw "Instalação não concluída; versão anterior preservada. Detalhes: $output e $errors" }
$result = Get-Content -LiteralPath $output -Raw -Encoding UTF8 | ConvertFrom-Json
if (-not $result.ok) { throw $result.error }
Write-Host "Operação concluída: $($result.status)"
Write-Host "Destino: $($result.destination)"
Write-Host "Recibo para restauração: $($result.receipt)"
