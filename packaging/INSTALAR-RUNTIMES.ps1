param(
    [Parameter(Mandatory=$true)][string]$Destino,
    [string]$EditorExe,
    [string]$DiretorioDadosOFM,
    [string]$RetomarRecibo
)
$ErrorActionPreference = 'Stop'
$destinationRoot = [IO.Path]::GetFullPath($Destino).TrimEnd('\')
if (-not $EditorExe) { $EditorExe = Join-Path $destinationRoot 'PemaraVideoStudio.exe' }
if (-not (Test-Path -LiteralPath $EditorExe)) { throw 'Instale primeiro o pacote base ou informe -EditorExe.' }
$relocation = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'relocation.json') -Raw -Encoding UTF8 | ConvertFrom-Json
$manifestPath = Join-Path $PSScriptRoot 'runtime-release.json'
$manifest = Get-Content -LiteralPath $manifestPath -Raw -Encoding UTF8 | ConvertFrom-Json
$private = Join-Path $PSScriptRoot ('.install-' + [Guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $private | Out-Null
$previousTemp=$env:TEMP; $previousTmp=$env:TMP
$env:TEMP=$private; $env:TMP=$private
$runtimeReceipt=$null
$configReceipt=$null
function File-Sha([string]$Path) {
    $stream=[IO.File]::OpenRead($Path)
    $hasher=[Security.Cryptography.SHA256]::Create()
    try { return [BitConverter]::ToString($hasher.ComputeHash($stream)).Replace('-','').ToLowerInvariant() }
    finally { $hasher.Dispose(); $stream.Dispose() }
}
function Run-Editor([string[]]$Arguments,[string]$Label,[int]$Seconds=2100) {
    $output = Join-Path $private ($Label + '.json')
    $errors = $output + '.stderr.log'
    $quoted = @($Arguments | ForEach-Object { '"' + $_ + '"' })
    $process = Start-Process -FilePath $EditorExe -ArgumentList $quoted -WindowStyle Hidden -PassThru -RedirectStandardOutput $output -RedirectStandardError $errors
    $null = $process.Handle
    $deadline = (Get-Date).AddSeconds($Seconds)
    while (-not $process.WaitForExit(1000)) {
        if ((Get-Date) -ge $deadline) {
            taskkill /PID $process.Id /T /F | Out-Null
            throw "Prazo esgotado em $Label. Cópias parciais e recibos preservados em $private"
        }
    }
    $response = Get-Content -LiteralPath $output -Raw -Encoding UTF8 | ConvertFrom-Json
    if ($process.ExitCode -ne 0 -or -not $response.ok) { throw "Falha em $Label`: $($response.error)" }
    return $response
}
function Rebase-Value($Value) {
    if ($null -eq $Value) { return $null }
    if ($Value -is [string]) {
        $newRuntime = Join-Path $destinationRoot 'runtime'
        return $Value.Replace($relocation.sourceRuntimeRoot,$newRuntime).Replace($relocation.sourceRuntimeRoot.Replace('\','/'),$newRuntime.Replace('\','/'))
    }
    if ($Value -is [System.Management.Automation.PSCustomObject]) {
        $object = [ordered]@{}
        foreach ($property in $Value.PSObject.Properties) {
            $name = $property.Name.Replace($relocation.sourceRuntimeRoot, (Join-Path $destinationRoot 'runtime')).Replace($relocation.sourceRuntimeRoot.Replace('\','/'),(Join-Path $destinationRoot 'runtime').Replace('\','/'))
            $object[$name] = Rebase-Value $property.Value
        }
        return [pscustomobject]$object
    }
    if ($Value -is [System.Collections.IEnumerable]) {
        $array=@()
        foreach ($item in $Value) { $array += ,(Rebase-Value $item) }
        return ,$array
    }
    return $Value
}
try {
    Write-Output 'Instalando interpretador e modelos verificados; projetos e perfis não fazem parte do pacote.'
    if ($RetomarRecibo) {
        $resumePath=[IO.Path]::GetFullPath($RetomarRecibo)
        if (-not $resumePath.StartsWith((Join-Path $destinationRoot '.pvs-releases')+'\',[StringComparison]::OrdinalIgnoreCase)) { throw 'Recibo fora da instalação.' }
        $resume=Get-Content -LiteralPath $resumePath -Raw -Encoding UTF8 | ConvertFrom-Json
        $manifestHash=File-Sha $manifestPath
        if ($resume.status -ne 'installed' -or $resume.destination -ne $destinationRoot -or $resume.manifestSha256 -ne $manifestHash -or $resume.files.Count -ne $manifest.files.Count) { throw 'Recibo não corresponde ao complemento instalado.' }
        $recorded=@{}
        foreach ($entry in $resume.files) { $recorded[$entry.path]=$entry.sha256 }
        foreach ($entry in $manifest.files) {
            $target=[IO.Path]::GetFullPath((Join-Path $destinationRoot $entry.path))
            if (-not $target.StartsWith($destinationRoot+'\',[StringComparison]::OrdinalIgnoreCase)) { throw 'Arquivo fora da instalação.' }
            if ($recorded[$entry.path] -ne $entry.sha256 -or (Get-Item -LiteralPath $target).Length -ne $entry.size -or (File-Sha $target) -ne $entry.sha256) { throw "Arquivo instalado não confere: $($entry.path)" }
        }
        $runtimeReceipt=[pscustomobject]@{receipt=$resumePath}
    } else {
        $runtimeReceipt = Run-Editor @('--install-release',$manifestPath,'--install-dir',$destinationRoot) 'runtime'
    }
    # Validators pin nanosecond mtimes as well as hashes. Restore exact NTFS
    # timestamps (100 ns) with integer arithmetic, avoiding double rounding.
    foreach ($entry in $manifest.files) {
        $target = [IO.Path]::GetFullPath((Join-Path $destinationRoot $entry.path))
        if (-not $target.StartsWith($destinationRoot + '\',[StringComparison]::OrdinalIgnoreCase)) { throw 'Timestamp fora da instalação.' }
        $ticks = [System.Numerics.BigInteger]::Divide([System.Numerics.BigInteger]$entry.mtimeNs,[System.Numerics.BigInteger]100)
        $utc = [DateTime]::new([long]($ticks + [System.Numerics.BigInteger]621355968000000000),[DateTimeKind]::Utc)
        [IO.File]::SetLastWriteTimeUtc($target,$utc)
    }
    $generated = Join-Path $private 'configs'
    New-Item -ItemType Directory -Path $generated | Out-Null
    $entries=@()
    # The model inventory also embeds absolute model locations. Its files and
    # hashes remain pinned; rebase locations and record the resulting hash.
    $omniTemplate = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'templates\omnivoice_runtime.json') -Raw -Encoding UTF8 | ConvertFrom-Json
    $modelManifestSource = $omniTemplate.modelManifestPath.Replace($relocation.sourceRuntimeRoot,(Join-Path $PSScriptRoot 'payload\runtime'))
    $modelManifestValue = Rebase-Value (Get-Content -LiteralPath $modelManifestSource -Raw -Encoding UTF8 | ConvertFrom-Json)
    $modelManifestGenerated = Join-Path $generated 'model-manifest.json'
    [IO.File]::WriteAllText($modelManifestGenerated,($modelManifestValue | ConvertTo-Json -Depth 40),[Text.UTF8Encoding]::new($false))
    $modelManifestRelative = $omniTemplate.modelManifestPath.Replace($relocation.sourceRuntimeRoot,'runtime')
    $newModelManifestHash = File-Sha $modelManifestGenerated
    $entries += @{path=$modelManifestRelative;source=$modelManifestGenerated;size=(Get-Item -LiteralPath $modelManifestGenerated).Length;sha256=$newModelManifestHash}
    foreach ($name in $relocation.configs) {
        $template = Join-Path $PSScriptRoot ('templates\' + $name)
        $expected = $relocation.templates.PSObject.Properties[$name].Value
        if ((File-Sha $template) -ne $expected) { throw 'Template de configuração mudou.' }
        $config = Rebase-Value (Get-Content -LiteralPath $template -Raw -Encoding UTF8 | ConvertFrom-Json)
        if ($name -eq 'omnivoice_runtime.json') {
            $config.modelManifestPathSha256=$newModelManifestHash
            $config.generationValidation.reportPath=Join-Path $destinationRoot $relocation.omniValidationPath
        }
        if ($name -eq 'voice_conversion_runtime.json') {
            $config.validationPath=Join-Path $destinationRoot $relocation.conversionValidationPath
        }
        if ($name -eq 'ofm_runtime.json') {
            $config.nodePath = Join-Path $destinationRoot 'runtime\node\node.exe'
            if ($DiretorioDadosOFM) { $config.dataDir = [IO.Path]::GetFullPath($DiretorioDadosOFM) }
            elseif (-not (Test-Path -LiteralPath $config.dataDir)) { $config.dataDir = Join-Path $env:APPDATA 'PemaraVideoStudio\ofm' }
        }
        $source=Join-Path $generated $name
        [IO.File]::WriteAllText($source,($config | ConvertTo-Json -Depth 30),[Text.UTF8Encoding]::new($false))
        $entries += @{path=$name;source=$source;size=(Get-Item -LiteralPath $source).Length;sha256=(File-Sha $source)}
    }
    $venvConfig=Join-Path $generated 'pyvenv.cfg'
    $pythonBase=Join-Path $destinationRoot 'runtime\python312'
    [IO.File]::WriteAllText($venvConfig,"home = $pythonBase`ninclude-system-site-packages = false`nversion = $($relocation.pythonVersion)`nexecutable = $pythonBase\python.exe`n",[Text.UTF8Encoding]::new($false))
    $entries += @{path=$relocation.venvConfig;source=$venvConfig;size=(Get-Item -LiteralPath $venvConfig).Length;sha256=(File-Sha $venvConfig)}
    $configManifest=Join-Path $private 'config-release.json'
    @{schemaVersion=1;release='PVS-runtime-relocated-2026-10-26';files=$entries} | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath $configManifest -Encoding utf8
    $configReceipt=Run-Editor @('--install-release',$configManifest,'--install-dir',$destinationRoot) 'configs' 120
    foreach ($folder in @('tmp','hf-cache','numba-cache','cuda-cache')) {
        New-Item -ItemType Directory -Force -Path (Join-Path $destinationRoot ('runtime\omnivoice-0.2.1-r2\'+$folder)) | Out-Null
    }
    $result=@{status='installed';destination=$destinationRoot;runtimeReceipt=$runtimeReceipt.receipt;configReceipt=$configReceipt.receipt;pythonBase=$pythonBase;userProfilesCopied=$false;originalsChanged=$false}
    $result | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $private 'result.json') -Encoding utf8
    $result | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $PSScriptRoot 'last-install.json') -Encoding utf8
    Write-Output ($result | ConvertTo-Json)
} catch {
    if ($configReceipt) { Run-Editor @('--rollback-release',$configReceipt.receipt) 'rollback-configs' 120 | Out-Null }
    if ($runtimeReceipt) { Run-Editor @('--rollback-release',$runtimeReceipt.receipt) 'rollback-runtime' 2100 | Out-Null }
    throw
} finally {
    $env:TEMP=$previousTemp; $env:TMP=$previousTmp
}
