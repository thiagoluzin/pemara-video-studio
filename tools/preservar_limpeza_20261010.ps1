$ErrorActionPreference='Stop'
$taskRoot=(Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$taskOut=Join-Path $taskRoot 'artifacts\cleanup\20261010'
$taskZip=Join-Path $taskOut 'registros-builds-antigos.zip'
$taskReceipt=Join-Path $taskOut 'preservation.json'
if ((Test-Path -LiteralPath $taskZip) -or (Test-Path -LiteralPath $taskReceipt)) { throw 'Preservation already exists.' }
$taskInv=Get-Content -LiteralPath (Join-Path $taskOut 'inventory-before.json') -Raw | ConvertFrom-Json
$taskPlan=Get-Content -LiteralPath (Join-Path $taskOut 'cleanup-plan.json') -Raw | ConvertFrom-Json
$taskPrefixes=[Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
foreach ($entry in $taskPlan.directories) { [void]$taskPrefixes.Add($entry.path) }
$taskKept=[Collections.Generic.List[object]]::new()
Add-Type -AssemblyName System.IO.Compression
$taskArchive=[IO.Compression.ZipFile]::Open($taskZip,[IO.Compression.ZipArchiveMode]::Create)
try {
    foreach ($row in $taskInv.files) {
        $rel=$row.path
        if ($rel -match '^pip-|/voice_runtime_20261009/(venv|models|pip-cache|corpus-pip-cache|tmp|cuda-cache|hf-cache|profiler_deps|corpus_reader_deps)/|/__pycache__/') { continue }
        $ext=[IO.Path]::GetExtension($rel).ToLowerInvariant()
        if ($ext -notin @('.py','.qml','.js','.json','.md','.txt','.spec','.log','.xml','.toc','.jsonl','.yaml','.toml','.cfg','.ps1','.bat','.ini')) { continue }
        # Disposable pytest profiles can number in the tens of thousands.
        # Preserve source files there; terminal reports already live in docs/reports.
        if ($rel -match '(^pytest-of-|/pytest[^/]*/|/popen-gw)' -and $ext -notin @('.py','.qml','.js','.ps1','.bat')) { continue }
        $parent=$rel
        $covered=$false
        while ($parent.Contains('/')) {
            $parent=$parent.Substring(0,$parent.LastIndexOf('/'))
            if ($taskPrefixes.Contains($parent)) { $covered=$true; break }
        }
        if (-not $covered) { continue }
        $full=[IO.Path]::GetFullPath((Join-Path $taskRoot $rel))
        if (-not $full.StartsWith($taskRoot+'\',[StringComparison]::OrdinalIgnoreCase)) { throw 'Archive path escaped root.' }
        $item=Get-Item -LiteralPath $full -Force
        if (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -or $item.Length -ne $row.bytes) { throw "Archive input changed: $rel" }
        $hash=(Get-FileHash -LiteralPath $full -Algorithm SHA256).Hash
        [void][IO.Compression.ZipFileExtensions]::CreateEntryFromFile($taskArchive,$full,$rel,[IO.Compression.CompressionLevel]::Optimal)
        $taskKept.Add([ordered]@{path=$rel;bytes=$row.bytes;sha256=$hash})
    }
} finally { $taskArchive.Dispose() }
$taskRead=[IO.Compression.ZipFile]::OpenRead($taskZip)
try {
    foreach ($row in $taskKept) {
        $entry=$taskRead.GetEntry($row.path)
        if (-not $entry -or $entry.Length -ne $row.bytes) { throw 'Archive entry mismatch.' }
        $stream=$entry.Open(); $digest=[Security.Cryptography.SHA256]::Create()
        try { $hash=[Convert]::ToHexString($digest.ComputeHash($stream)) }
        finally { $stream.Dispose();$digest.Dispose() }
        if ($hash -ne $row.sha256) { throw "Archive integrity mismatch: $($row.path)" }
    }
} finally { $taskRead.Dispose() }
$taskProtected=[Collections.Generic.List[object]]::new()
$taskFiles=[Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
foreach ($rel in (& git -c core.quotepath=false ls-files)) {
    if (Test-Path -LiteralPath (Join-Path $taskRoot $rel) -PathType Leaf) { [void]$taskFiles.Add($rel) }
}
foreach ($dir in @('app','backend','desktop','copilot','engines','tests','tools','packaging')) {
    foreach ($file in Get-ChildItem -LiteralPath (Join-Path $taskRoot $dir) -Recurse -File | Where-Object { $_.Extension -in @('.py','.qml','.js','.toml','.txt','.bat','.ps1','.spec') -and $_.FullName -notmatch '\\__pycache__\\' }) {
        [void]$taskFiles.Add([IO.Path]::GetRelativePath($taskRoot,$file.FullName).Replace('\','/'))
    }
}
foreach ($rel in @('PemaraVideoStudio.exe','omnivoice_runtime.json',
 'artifacts/composicao_herdada_20261001/native_voice_v5_source_manual_20261010_r1/editor_suite/voices/43dd3d6616514f2b9870bb7f4e678783/reference.wav',
 'artifacts/composicao_herdada_20261001/native_voice_v5_source_manual_20261010_r1/editor_suite/projects/2a276960f1124cb08fe455240aab8771/media/9e3abb49d4ed451abf21f2328d748fa7_narracao.wav')) { [void]$taskFiles.Add($rel) }
foreach ($rel in $taskFiles) {
    $full=Join-Path $taskRoot $rel
    $taskProtected.Add([ordered]@{path=$rel;sha256=(Get-FileHash -LiteralPath $full -Algorithm SHA256).Hash})
}
$receipt=[ordered]@{status='verified_metadata_archive_and_protected_fingerprints'; archive=$taskZip;archiveBytes=(Get-Item -LiteralPath $taskZip).Length;archiveSha256=(Get-FileHash -LiteralPath $taskZip).Hash;entries=$taskKept.ToArray();protectedFiles=$taskProtected.ToArray()}
$receipt | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath $taskReceipt -Encoding utf8
[ordered]@{status=$receipt.status; archivedEntries=$taskKept.Count; archiveMb=[math]::Round($receipt.archiveBytes/1MB,2);protectedFiles=$taskProtected.Count} | ConvertTo-Json
