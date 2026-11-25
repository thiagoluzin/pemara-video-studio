$ErrorActionPreference = 'Stop'
$taskRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$taskOut = Join-Path $taskRoot 'artifacts\validation\20260926_4k'
$taskManifest = Join-Path $taskOut 'cleanup_actions.jsonl'
$taskInventory = Get-Content -LiteralPath (Join-Path $taskOut 'inventory_before.json') -Raw | ConvertFrom-Json
if (Test-Path -LiteralPath $taskManifest) { throw 'Manifest already exists; do not repeat cleanup blindly.' }
function Safe-Path([string]$relative) {
    $full = [IO.Path]::GetFullPath((Join-Path $taskRoot $relative))
    if (-not $full.StartsWith($taskRoot + '\', [StringComparison]::OrdinalIgnoreCase)) { throw "Outside workspace: $full" }
    $current = $full
    while ($current -ne $taskRoot) {
        if (Test-Path -LiteralPath $current) {
            $item = Get-Item -LiteralPath $current -Force
            if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw "Reparse point: $current" }
        }
        $current = Split-Path -Parent $current
    }
    return $full
}
function Record-Action($entry) { $entry | ConvertTo-Json -Compress -Depth 8 | Add-Content -LiteralPath $taskManifest -Encoding utf8 }
$principal = Safe-Path 'PemaraVideoStudio.exe'
$backup = Safe-Path 'PemaraVideoStudio_20260926_pre_cache_completo.exe'
if ((Get-FileHash -LiteralPath $principal -Algorithm SHA256).Hash -ne '1F1B90B42ACC7B3147C1D8F5FD076627EB7BB73458BAB3C14E5EAC8A82FD0B93') { throw 'Current executable mismatch' }
if ((Get-FileHash -LiteralPath $backup -Algorithm SHA256).Hash -ne 'C8B922E17D6367055F1624E0A893225DDB38F56A6CAA1ED66F6F2E913FE3BFEB') { throw 'Backup mismatch' }
$taskFreeBefore = (Get-PSDrive D).Free
# Explicit historical test families only. Keep all JSON, manifests, sources and preserved reference exports.
foreach ($entry in $taskInventory.files) {
    $rel = $entry.path
    $preview = $rel -match '^build/(cache_visual_20260924|cache_trechos_20260924|cache_completo_20260926)/.+/projects/[^/]+/preview/.+\.(mp4|nut|aac|m4a|wav)$'
    $pack = $rel -match '^(build/(pvs_raiz|cache_completo_20260926/pyinstaller/pvs_raiz)|build_(audit_20260923_1|clean_20260923_1|diag_20260923_1|release_candidate_20260923_1|i121|i76|novo)/pvs_raiz)/' -and $rel -match '\.(pkg|pyz|pyc|zip)$'
    if (-not ($preview -or $pack)) { continue }
    $path = Safe-Path $rel
    $item = Get-Item -LiteralPath $path
    if ($item.Length -ne $entry.bytes) { throw "Changed size: $path" }
    $reason = if ($preview) { 'Historical isolated test preview cache; projects/media/reference exports retained' } else { 'PyInstaller regenerable intermediate; TOC/warnings/build logs retained' }
    Record-Action @{ action='delete-planned'; path=$path; bytes=$item.Length; reason=$reason; originalLinks=$entry.links }
    Remove-Item -LiteralPath $path -Force
    Record-Action @{ action='deleted'; path=$path; bytes=$item.Length; reason=$reason }
}
# Moves are within the same filesystem, with every descendant checked before recursive directory moves.
$moveItems = @(Get-ChildItem -LiteralPath $taskRoot -Force | Where-Object {
    ((-not $_.PSIsContainer) -and $_.Name -match '^PemaraVideoStudio_.+\.exe$|^\.gitignore\.backup-') -or
    ($_.PSIsContainer -and $_.Name -match '^dist_.+$|^build_.+$|^saida_.+$|^\.tmp_.+$')
})
foreach ($item in $moveItems) {
    $source = Safe-Path $item.Name
    $category = if ($item.Name -match '^PemaraVideoStudio_') { 'backups' } else { 'archive\20260926' }
    $dest = Safe-Path ('artifacts\' + $category + '\' + $item.Name)
    if (Test-Path -LiteralPath $dest) { throw "Destination exists: $dest" }
    if ($item.PSIsContainer) {
        $stack = [Collections.Generic.Stack[string]]::new(); $stack.Push($source)
        while ($stack.Count -gt 0) {
            $dir = $stack.Pop()
            foreach ($child in Get-ChildItem -LiteralPath $dir -Force) {
                if ($child.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw "Reparse descendant: $($child.FullName)" }
                if ($child.PSIsContainer) { $stack.Push($child.FullName) }
            }
        }
    }
    $hash = if (-not $item.PSIsContainer) { (Get-FileHash -LiteralPath $source -Algorithm SHA256).Hash } else { $null }
    New-Item -ItemType Directory -Path (Split-Path -Parent $dest) -Force | Out-Null
    Record-Action @{action='move-planned'; from=$source; to=$dest; sha256=$hash}
    Move-Item -LiteralPath $source -Destination $dest
    if ($hash -and (Get-FileHash -LiteralPath $dest -Algorithm SHA256).Hash -ne $hash) { throw "Move integrity: $dest" }
    Record-Action @{action='moved'; from=$source; to=$dest; sha256=$hash}
}
Record-Action @{action='summary'; freeBefore=$taskFreeBefore; freeAfter=(Get-PSDrive D).Free; note='Concurrent upscale writes affect volume delta; deleted logical bytes recorded separately.'}
Get-Content -LiteralPath $taskManifest | ForEach-Object { $_ | ConvertFrom-Json } | Where-Object action -eq 'deleted' | Measure-Object -Property bytes -Sum | Format-List Count,Sum
