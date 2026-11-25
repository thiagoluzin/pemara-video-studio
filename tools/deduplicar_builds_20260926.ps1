$ErrorActionPreference = 'Stop'
$taskRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$taskArchive = (Resolve-Path -LiteralPath (Join-Path $taskRoot 'artifacts\archive\20260926')).Path
$taskManifest = Join-Path $taskRoot 'artifacts\validation\20260926_4k\cleanup_actions.jsonl'
$taskKept = @{}
$taskFiles = @(Get-Item -LiteralPath (Join-Path $taskRoot 'PemaraVideoStudio.exe')) + @(Get-ChildItem -LiteralPath (Join-Path $taskRoot 'artifacts\backups') -File -Filter '*.exe')
foreach ($item in $taskFiles) { $taskKept[(Get-FileHash -LiteralPath $item.FullName -Algorithm SHA256).Hash] = $item.FullName }
$taskCandidates = @(Get-ChildItem -LiteralPath $taskArchive -Directory | Where-Object { $_.Name -match '^dist_|^saida_' })
$taskFreeBefore = (Get-PSDrive D).Free
foreach ($dir in $taskCandidates) {
    if ($dir.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Reparse directory' }
    $path = [IO.Path]::GetFullPath((Join-Path $dir.FullName 'PemaraVideoStudio.exe'))
    if (-not $path.StartsWith($taskArchive + '\', [StringComparison]::OrdinalIgnoreCase)) { throw 'Outside archive' }
    if (-not (Test-Path -LiteralPath $path)) { continue }
    $item = Get-Item -LiteralPath $path
    if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Reparse file' }
    $hash = (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash
    if (-not $taskKept.ContainsKey($hash)) { continue }
    $kept = $taskKept[$hash]
    if ((Get-FileHash -LiteralPath $kept -Algorithm SHA256).Hash -ne $hash) { throw 'Retained duplicate changed' }
    @{action='delete-planned';path=$path;bytes=$item.Length;sha256=$hash;identicalRetained=$kept;reason='Byte-identical obsolete build copy'} | ConvertTo-Json -Compress | Add-Content -LiteralPath $taskManifest
    Remove-Item -LiteralPath $path
    @{action='deleted';path=$path;bytes=$item.Length;sha256=$hash;identicalRetained=$kept;reason='Byte-identical obsolete build copy'} | ConvertTo-Json -Compress | Add-Content -LiteralPath $taskManifest
}
@{action='dedup-summary';freeBefore=$taskFreeBefore;freeAfter=(Get-PSDrive D).Free} | ConvertTo-Json -Compress | Add-Content -LiteralPath $taskManifest
