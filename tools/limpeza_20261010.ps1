param([switch]$Execute)
$ErrorActionPreference = 'Stop'
$taskRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$taskOut = Join-Path $taskRoot 'artifacts\cleanup\20261010'
$taskInventory = Get-Content -LiteralPath (Join-Path $taskOut 'inventory-before.json') -Raw | ConvertFrom-Json
$taskPlanPath = Join-Path $taskOut 'cleanup-plan.json'
$taskActions = Join-Path $taskOut 'cleanup-actions.jsonl'
function Safe-Path([string]$relative) {
    $full = [IO.Path]::GetFullPath((Join-Path $taskRoot $relative))
    if (-not $full.StartsWith($taskRoot + '\', [StringComparison]::OrdinalIgnoreCase)) { throw "Outside workspace: $full" }
    $current = $full
    while ($current -ne $taskRoot) {
        if (Test-Path -LiteralPath $current) {
            $item = Get-Item -LiteralPath $current -Force
            if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw "Reparse path: $current" }
        }
        $current = Split-Path -Parent $current
    }
    return $full
}
function Check-Descendants([string]$path) {
    $stack = [Collections.Generic.Stack[string]]::new()
    $stack.Push($path)
    while ($stack.Count -gt 0) {
        $dir = $stack.Pop()
        foreach ($child in [IO.DirectoryInfo]::new($dir).EnumerateFileSystemInfos()) {
            if ($child.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw "Reparse descendant: $($child.FullName)" }
            if ($child.Attributes -band [IO.FileAttributes]::Directory) { $stack.Push($child.FullName) }
        }
    }
}
function Assert-Protected {
    if ((Get-FileHash -LiteralPath (Safe-Path 'PemaraVideoStudio.exe')).Hash -ne '1127D8A809CFA4626659C778B233850461A8EEFED021372B58A6D26C7AD86660') { throw 'Installed EXE changed.' }
    if ((Get-FileHash -LiteralPath (Safe-Path 'omnivoice_runtime.json')).Hash -ne 'C95067C8FA1001F1726D3274554314D10BE93DCFBE6E89A06B78308E51F67BE9') { throw 'Active voice configuration changed.' }
    $cfg = Get-Content -LiteralPath (Safe-Path 'omnivoice_runtime.json') -Raw | ConvertFrom-Json
    foreach ($name in @('runtimeRoot','pythonPath','workerPath','modelPath','modelManifestPath')) {
        if (-not $cfg.$name.StartsWith((Safe-Path 'dados\runtime') + '\', [StringComparison]::OrdinalIgnoreCase)) { throw "Runtime dependency outside stable data: $name" }
        if (-not (Test-Path -LiteralPath $cfg.$name)) { throw "Missing active dependency: $name" }
    }
}
if (-not $Execute) {
    if (Test-Path -LiteralPath $taskPlanPath) { throw 'Plan exists; review it instead of overwriting.' }
    $items = @{}
    foreach ($row in $taskInventory.files) {
        $rel = $row.path
        $parts = $rel.Split('/')
        $target = $null; $reason = $null
        if ($parts[0] -match '^build_.+' -or $parts[0] -match '^dist_release_candidate_.+') {
            $target=$parts[0]; $reason='Obsolete PyInstaller output/candidate; installed EXE and recent original rollback backup retained.'
        } elseif ($parts[0] -match '^pip-(build-tracker|ephem-wheel-cache|install|metadata|unpack)-' -or $parts[0] -eq 'pytest-of-PEMARA TECH' -or $parts[0] -in @('.pytest_cache','.ruff_cache')) {
            $target=$parts[0]; $reason='Discarded installer/test/cache temporary directory.'
        } elseif ($parts.Length -gt 2 -and $parts[0] -eq '.workbuddy-ai' -and $parts[1] -in @('tmp','flaky')) {
            $target=$parts[0]+'/'+$parts[1]; $reason='Historical disposable test data; agent memory/scripts/reports retained.'
        } elseif ($parts.Length -gt 3 -and $parts[0] -eq 'artifacts' -and $parts[1] -eq 'composicao_herdada_20261001' -and ($parts[2] -match '^staging_' -or $parts[2] -match '_pyz(_|$)')) {
            $target=($parts[0..2] -join '/'); $reason='Regenerable build/staging/pytest/extracted archive; immutable source revisions, original backups and reports retained.'
        } elseif ($parts.Length -gt 4 -and $parts[0] -eq 'artifacts' -and $parts[1] -eq 'archive' -and $parts[2] -eq '20260926' -and $parts[3] -match '^(build_|dist_|\.tmp_)') {
            $target=($parts[0..3] -join '/'); $reason='Old build distribution or temporary session already superseded by installed release.'
        } elseif ($parts.Length -gt 4 -and $parts[0] -eq 'artifacts' -and $parts[1] -eq 'composicao_herdada_20261001' -and $parts[2] -eq 'voice_runtime_20261009' -and $parts[3] -in @('venv','models','pip-cache','corpus-pip-cache','tmp','cuda-cache','hf-cache','profiler_deps','corpus_reader_deps')) {
            $target=($parts[0..3] -join '/'); $reason='Superseded private neural environment/download/test cache; active runtime/models/licenses in dados/runtime retained, along with corpus and proofs.'
        } elseif ($parts[0] -notin @('.git','.venv','dados') -and $parts -contains '__pycache__') {
            $index=[array]::IndexOf($parts,'__pycache__'); $target=($parts[0..$index] -join '/'); $reason='Regenerable Python bytecode cache.'
        } elseif ($parts[0] -eq 'artifacts' -and $parts -contains 'preview') {
            $index=[array]::IndexOf($parts,'preview'); $target=($parts[0..$index] -join '/'); $reason='Regenerable isolated-test preview; project files, media and final exports retained.'
        }
        if ($target) {
            if (-not $items.ContainsKey($target)) { $items[$target]=[ordered]@{path=$target; reason=$reason; bytes=[long]0; files=0} }
            $items[$target].bytes += $row.bytes; $items[$target].files++
        }
    }
    $all=@($items.Values | Sort-Object { $_.path.Length })
    $filtered=[Collections.Generic.List[object]]::new()
    foreach ($entry in $all) {
        $owner=@($filtered | Where-Object { $entry.path.StartsWith($_.path+'/',[StringComparison]::OrdinalIgnoreCase) })
        if ($owner.Count) { $owner[0].bytes += $entry.bytes; $owner[0].files += $entry.files }
        else { $filtered.Add($entry) }
    }
    foreach ($dir in $taskInventory.candidateDirectories) {
        if (-not @($filtered | Where-Object { $_.path -eq $dir -or $dir.StartsWith($_.path+'/',[StringComparison]::OrdinalIgnoreCase) }).Count) {
            $filtered.Add([ordered]@{path=$dir; reason='Empty discarded build/installer/test/cache directory.';bytes=[long]0;files=0})
        }
    }
    $total=[long]0
    foreach ($entry in $filtered) { $total += $entry.bytes }
    $plan=[ordered]@{root=$taskRoot; status='planned_not_executed'; directories=$filtered.ToArray(); protected=@('dados','.venv','.git','source code/tests/docs','approved voice audio','immutable source snapshots','recent original backups','artifacts/media'); logicalBytes=$total}
    $plan | ConvertTo-Json -Depth 7 | Set-Content -LiteralPath $taskPlanPath -Encoding utf8
    [ordered]@{directories=$filtered.Count; gb=[math]::Round($plan.logicalBytes/1GB,3); largest=@($filtered | Sort-Object { [long]$_.bytes } -Descending | Select-Object -First 25)} | ConvertTo-Json -Depth 7
    exit
}
if (Test-Path -LiteralPath $taskActions) { throw 'Actions already recorded; do not repeat blindly.' }
$plan=Get-Content -LiteralPath $taskPlanPath -Raw | ConvertFrom-Json
if ($plan.root -ne $taskRoot -or $plan.status -ne 'planned_not_executed') { throw 'Invalid cleanup plan.' }
$active=@(Get-CimInstance Win32_Process | Where-Object { $_.Name -match '^(ffmpeg|ffprobe|pytest|PemaraVideoStudio)\.exe$' -or ($_.Name -match '^python(w)?\.exe$' -and $_.CommandLine -like '*Pemara_editor*') })
if ($active.Count) { throw 'Editor/media/test process active. Inspect before cleanup.' }
Assert-Protected
$tracked=@(& git -c core.quotepath=false ls-files)
foreach ($entry in $plan.directories) {
    $prefix=$entry.path.TrimEnd('/')+'/'
    if (@($tracked | Where-Object { $_ -eq $entry.path -or $_.StartsWith($prefix,[StringComparison]::OrdinalIgnoreCase) }).Count) { throw "Tracked content in cleanup: $($entry.path)" }
    $path=Safe-Path $entry.path
    if (-not (Test-Path -LiteralPath $path -PathType Container)) { throw "Target disappeared: $path" }
    if (@($taskInventory.reparsePointsSkipped | Where-Object { $_.StartsWith($path+'\',[StringComparison]::OrdinalIgnoreCase) }).Count) { throw "Reparse descendant recorded: $path" }
    Check-Descendants $path
}
$before=(Get-PSDrive D).Free
$removed=[long]0; $count=0
foreach ($entry in $plan.directories) {
    $path=Safe-Path $entry.path
    [ordered]@{action='delete-planned';path=$path;bytes=$entry.bytes;reason=$entry.reason;utc=[datetime]::UtcNow.ToString('o')} | ConvertTo-Json -Compress | Add-Content -LiteralPath $taskActions -Encoding utf8
    Remove-Item -LiteralPath $path -Recurse -Force
    if (Test-Path -LiteralPath $path) { throw "Deletion incomplete: $path" }
    [ordered]@{action='deleted';path=$path;bytes=$entry.bytes;reason=$entry.reason;utc=[datetime]::UtcNow.ToString('o')} | ConvertTo-Json -Compress | Add-Content -LiteralPath $taskActions -Encoding utf8
    $removed += $entry.bytes; $count++
}
Assert-Protected
$result=[ordered]@{status='cleanup_completed_protected_dependencies_verified'; directoriesDeleted=$count; logicalBytesRemoved=$removed; driveFreeBefore=$before; driveFreeAfter=(Get-PSDrive D).Free; utc=[datetime]::UtcNow.ToString('o')}
$result | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $taskOut 'cleanup-result.json') -Encoding utf8
$result | ConvertTo-Json
