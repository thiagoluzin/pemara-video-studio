$ErrorActionPreference = 'Stop'
$taskRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$taskOut = Join-Path $taskRoot 'artifacts\cleanup\20261010'
New-Item -ItemType Directory -Path $taskOut -Force | Out-Null
if (Test-Path -LiteralPath (Join-Path $taskOut 'inventory-before.json')) { throw 'Inventory exists.' }
$taskRows = [Collections.Generic.List[object]]::new()
$taskLinks = [Collections.Generic.List[string]]::new()
$taskGroups = @{}
$taskStack = [Collections.Generic.Stack[string]]::new()
$taskCandidates = [Collections.Generic.List[string]]::new()
foreach ($item in Get-ChildItem -Force -LiteralPath $taskRoot -Directory) {
    if ($item.Name -match '^(build_|dist_release_candidate_|pip-(build-tracker|ephem-wheel-cache|install|metadata|unpack)-)' -or $item.Name -in @('pytest-of-PEMARA TECH','.pytest_cache','.ruff_cache')) { $taskCandidates.Add($item.FullName) }
}
foreach ($relative in @('.workbuddy-ai\tmp','.workbuddy-ai\flaky')) {
    $candidate=Join-Path $taskRoot $relative
    if (Test-Path -LiteralPath $candidate -PathType Container) { $taskCandidates.Add($candidate) }
}
$taskBase=Join-Path $taskRoot 'artifacts\composicao_herdada_20261001'
foreach ($item in Get-ChildItem -LiteralPath $taskBase -Directory) {
    if ($item.Name -match '^staging_|_pyz(_|$)|^__pycache__$') { $taskCandidates.Add($item.FullName) }
}
$taskOldRuntime=Join-Path $taskBase 'voice_runtime_20261009'
foreach ($name in @('venv','models','pip-cache','corpus-pip-cache','tmp','cuda-cache','hf-cache','profiler_deps','corpus_reader_deps')) {
    $candidate=Join-Path $taskOldRuntime $name
    if (Test-Path -LiteralPath $candidate -PathType Container) { $taskCandidates.Add($candidate) }
}
$taskArchive=Join-Path $taskRoot 'artifacts\archive\20260926'
foreach ($item in Get-ChildItem -LiteralPath $taskArchive -Directory) {
    if ($item.Name -match '^(build_|dist_|\.tmp_)') { $taskCandidates.Add($item.FullName) }
}
foreach ($taskCandidate in $taskCandidates) { $taskStack.Push($taskCandidate) }
$taskDone=0
while ($taskStack.Count -gt 0) {
    $taskDir = $taskStack.Pop()
    foreach ($taskItem in [IO.DirectoryInfo]::new($taskDir).EnumerateFileSystemInfos()) {
        if ($taskItem.Attributes -band [IO.FileAttributes]::ReparsePoint) {
            $taskLinks.Add($taskItem.FullName); continue
        }
        if ($taskItem.Attributes -band [IO.FileAttributes]::Directory) {
            $taskStack.Push($taskItem.FullName); continue
        }
        $taskRel = [IO.Path]::GetRelativePath($taskRoot, $taskItem.FullName).Replace('\','/')
        $taskParts = $taskRel.Split('/')
        $taskRow = [ordered]@{path=$taskRel; bytes=$taskItem.Length}
        $taskRows.Add($taskRow)
        $taskKeys = @($taskParts[0])
        if ($taskParts[0] -in @('artifacts','dados','.workbuddy-ai') -and $taskParts.Length -gt 2) {
            $taskKeys += ($taskParts[0] + '/' + $taskParts[1])
            if ($taskParts[0] -eq 'artifacts' -and $taskParts[1] -in @('composicao_herdada_20261001','archive','build','validation','candidates') -and $taskParts.Length -gt 3) {
                $taskKeys += ($taskParts[0] + '/' + $taskParts[1] + '/' + $taskParts[2])
            }
        }
        foreach ($taskKey in $taskKeys) {
            if (-not $taskGroups.ContainsKey($taskKey)) { $taskGroups[$taskKey] = [ordered]@{path=$taskKey; bytes=[long]0; files=0} }
            $taskGroups[$taskKey].bytes += $taskItem.Length
            $taskGroups[$taskKey].files++
        }
    }
    $taskDone++
    if ($taskDone % 1000 -eq 0) { Write-Output ('Scanned ' + $taskDone + ' directories; ' + $taskRows.Count + ' disposable-candidate files.') }
}
$taskOrderedGroups = @($taskGroups.Values | Sort-Object { [long]$_.bytes } -Descending)
$taskInventory = [ordered]@{root=$taskRoot; scope='Explicit obsolete build/installer/test/cache candidates only; active runtime, user data and source trees excluded.'; recordedUtc=[datetime]::UtcNow.ToString('o'); files=$taskRows.ToArray(); candidateDirectories=@($taskCandidates | ForEach-Object { [IO.Path]::GetRelativePath($taskRoot,$_).Replace('\','/') }); reparsePointsSkipped=$taskLinks.ToArray(); summary=$taskOrderedGroups; driveFreeBefore=(Get-PSDrive D).Free}
$taskInventory | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath (Join-Path $taskOut 'inventory-before.json') -Encoding utf8
& git status --short | Set-Content -LiteralPath (Join-Path $taskOut 'git-status-before.txt') -Encoding utf8
& git ls-files | Set-Content -LiteralPath (Join-Path $taskOut 'git-tracked-before.txt') -Encoding utf8
$taskOrderedGroups | Select-Object -First 85 | ForEach-Object { [ordered]@{path=$_.path; gb=[math]::Round($_.bytes/1GB,3); files=$_.files} } | ConvertTo-Json -Depth 4
'Reparse points: ' + $taskLinks.Count
