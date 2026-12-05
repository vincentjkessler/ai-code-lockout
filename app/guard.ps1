# AI Code Lockout guard. Runs as SYSTEM (Windows itself) from a scheduled task,
# so programs running as the user (every AI) cannot stop it or edit it.
# - locks: Windows refuses changes; anything that slips through is put back
# - approvals arrive over a private Windows pipe ONLY from elevated Admin windows (1-key popup / uninstall; no PIN needed)
# - timed unlocks relock by themselves (with whatever was changed while open)
# - watched files (AI instruction files) may change, but every change is kept and reported
. (Join-Path $PSScriptRoot 'common.ps1')
. (Join-Path $PSScriptRoot 'safe_file.ps1')
$AppVersion = try { (Get-Content -LiteralPath (Join-Path $PSScriptRoot 'version.txt') -Encoding UTF8 -Raw -ErrorAction Stop).Trim() } catch { try { (Get-Content -LiteralPath (Join-Path (Split-Path $PSScriptRoot -Parent) 'version.txt') -Encoding UTF8 -Raw -ErrorAction Stop).Trim() } catch { '' } }
$ErrorActionPreference = 'Continue'

$mutex = New-Object Threading.Mutex($false, "Global\AICodeLockoutGuard$PipeName")
try { if (-not $mutex.WaitOne(0)) { exit 0 } } catch [System.Threading.AbandonedMutexException] {}

foreach ($d in $Secret, $Vault, $Public, $Caught, $History, $Inbox, (Join-Path $Secret 'watch'), (Join-Path $Secret 'blackbox')) { New-Item -ItemType Directory -Force $d | Out-Null }
$TrailF = Join-Path $Public 'request_trail.jsonl'
$BlackBoxDir = Join-Path $Secret 'blackbox'
function Write-Trail($p, $step, $detail) {
    try {
        if (-not $p) { return }
        $rid = if ($p.id) { "$($p.id)" } elseif ($p.request_id) { "$($p.request_id)" } else { '' }
        if (-not $rid) { return }
        $fnames = @(@($p.paths) | Select-Object -First 8 | ForEach-Object { [IO.Path]::GetFileName("$_") })
        $row = [ordered]@{
            t = [DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds() / 1000.0
            request_id = $rid
            step = "$step"
            detail = "$detail"
            kind = "$($p.kind)"
            series = "$($p.series)"
            series_num = if ($p.series_num) { [int]$p.series_num } else { 0 }
            project_name = "$($p.project_name)"
            files = $fnames
            by = "$($p.by)"
        }
        $line = ($row | ConvertTo-Json -Compress)
        [IO.File]::AppendAllText($TrailF, "$line`r`n", (New-Object Text.UTF8Encoding($false)))
    } catch {}
}
$state = Read-Json $StateF $null
if ((Test-Path -LiteralPath $StateF) -and $state -isnot [pscustomobject]) {
    Write-Log 'ERROR  Guard did not start because the saved state could not be read. The last saved locks have been preserved.'
    exit 1
}
if (-not $state) { $state = [pscustomobject]@{} }
function Get-Map($o) { $h = @{}; if ($o) { foreach ($p in $o.PSObject.Properties) { $h[$p.Name] = $p.Value } }; $h }
$locks = Get-Map $state.locks
$temp  = Get-Map $state.temp
$watch = Get-Map $state.watch
$pending = Get-Map $state.pending   # AI requests waiting for the user: unlock requests and lock proposals
$answers = [ordered]@{}             # recent answers, so a waiting AI learns the result
$sections = Get-Map $state.sections # locked parts of files (the rest of the file stays open)
$seals = Get-Map $state.seals       # "Seal What Works" snapshots
$seriesCounts = Get-Map $state.series_counts   # permanent per-project per-color popup counters (never reset)
$seriesBackfilled = [bool]$state.series_backfilled
$recent = @($state.recent | Where-Object { $_ })   # recent answers with their file, for "lockout.py result <file>"
$users = @($state.users | Where-Object { $_ })
$rootsRaw = if ($state.roots) { @($state.roots) } else { @() }   # set at install (the folder the user picked)
$roots = @($rootsRaw | ForEach-Object { (Key-Of $_).TrimEnd('\') + '\' })
$notices = @()                        # quiet corner notices for the approver (fixed kinds; it writes the words itself)
$noteSeen = @{}
$alerts = if ($state.alerts) { $state.alerts } else { [pscustomobject]@{ topic = '' } }
$stamp = @{}
$skipDirs = '.git','node_modules','__pycache__','dist','build','.venv','venv','.next','_internal','target','.turbo','.cache'

function Save-State {
    Write-JsonFile $StateF ([pscustomobject]@{ locks = [pscustomobject]$locks; temp = [pscustomobject]$temp; watch = [pscustomobject]$watch
        users = $users; roots = $rootsRaw; alerts = $alerts; pending = [pscustomobject]$pending; sections = [pscustomobject]$sections; seals = [pscustomobject]$seals; series_counts = [pscustomobject]$seriesCounts; series_backfilled = [bool]$seriesBackfilled; recent = @($recent) })
    $pub = [ordered]@{}; foreach ($k in $locks.Keys) { $e = $locks[$k]; $pub[$k] = [ordered]@{ path = $e.path; sha256 = $e.sha256; locked_at = $e.locked_at; by = $e.by; note = $e.note; chat = $e.chat; secret = [bool]$e.secret; human_only = [bool]$e.human_only } }
    $sp = [ordered]@{}; foreach ($k in $sections.Keys) { $e = $sections[$k]; $sp[$k] = [ordered]@{ path = $e.path; name = $e.name; by = $e.by; note = $e.note; chat = $e.chat; locked_at = $e.locked_at } }
    $tp = [ordered]@{}; foreach ($k in $temp.Keys) { $e = $temp[$k]; $tp[$k] = [ordered]@{ path = $e.path; relock_at = $e.relock_at; chat = $e.chat; lease_feature = "$($e.lease_feature)" } }
    $wp = [ordered]@{}; foreach ($k in $watch.Keys) { $wp[$k] = [ordered]@{ path = $watch[$k].path } }
    Write-JsonFile (Join-Path $Public 'locks.json') ([pscustomobject]@{ locks = [pscustomobject]$pub; temp = [pscustomobject]$tp; watch = [pscustomobject]$wp; alerts_on = [bool]$alerts.topic
        pending = [pscustomobject]$pending; answers = [pscustomobject]$answers; sections = [pscustomobject]$sp; seals = [pscustomobject]$seals; series_counts = [pscustomobject]$seriesCounts; recent = @($recent); notices = @($notices); roots = @($rootsRaw) })
}

function Get-SeriesColor($kind) {
    switch ("$kind".ToLowerInvariant()) {
        'propose_lock'     { return 'green' }
        'lock'             { return 'green' }
        'propose_section'  { return 'green' }
        'propose_edit'     { return 'amber' }
        'broken'           { return 'amber' }
        'ask_unlock'       { return 'red' }
        'publish'          { return 'red' }
        'seal'             { return 'blue' }
        'blackbox'         { return 'blue' }
        'alerts'           { return 'blue' }
        'rewind'           { return 'violet' }
        'blackbox_restore' { return 'violet' }
        'receipt_undo'     { return 'violet' }
        default            { return 'green' }
    }
}
# The counters arrived after the first requests. Count those once, from the guard's own log, so every project's numbers carry on.
function Add-OldRequests {
    $old = @{}
    try {
        foreach ($line in [IO.File]::ReadLines($LogF, [Text.Encoding]::UTF8)) {
            if ($line -notmatch '^(\S+ \S+)  ASKS TO (LOCK SECTION|LOCK|EDIT|UNLOCK|SEAL|REWIND|BRING BACK FILES)  (.+)$') { continue }
            $at = $Matches[1]; $what = $Matches[2]; $rest = $Matches[3]
            $col = switch ($what) { 'EDIT' { 'amber' } 'UNLOCK' { 'red' } 'SEAL' { 'blue' } 'REWIND' { 'violet' } 'BRING BACK FILES' { 'violet' } default { 'green' } }
            if ($rest -notmatch "([A-Za-z]:\\[^:*?""<>|]+?)(?=,\s[A-Za-z]:\\|\s\s\(|\s\(by |\sto '|$)") { continue }
            $root1 = Get-ProjectRoot $Matches[1].Trim() $rootsRaw
            if ($root1 -eq '_global') { continue }
            $k = (Key-Of $root1).TrimEnd('\')
            if (-not $old.ContainsKey($k)) { $old[$k] = @{ path = $root1; green = 0; amber = 0; red = 0; blue = 0; violet = 0; at = '' } }
            $old[$k][$col]++; $old[$k].at = $at
        }
    } catch { return }
    foreach ($k in $old.Keys) {
        $o = $old[$k]
        if (-not $seriesCounts.ContainsKey($k)) {
            $seriesCounts[$k] = [pscustomobject]@{ path = $o.path; name = [IO.Path]::GetFileName($o.path.TrimEnd('\')); green = 0; amber = 0; red = 0; blue = 0; violet = 0; last_ai = ''; last_at = $o.at }
        }
        foreach ($col in 'green','amber','red','blue','violet') {
            if ([int]$o.$col -gt [int]$seriesCounts[$k].$col) { $seriesCounts[$k] | Add-Member -Force $col ([int]$o.$col) }   # never lowers a number
        }
    }
}
function Stamp-RequestSeries($entry, $rawReq) {
    $series = Get-SeriesColor $entry.kind
    $p0 = if (@($entry.paths).Count -gt 0) { @($entry.paths)[0] } elseif ($rawReq -and $rawReq.cwd) { "$($rawReq.cwd)" } else { '' }
    $projPath = Get-ProjectRoot $p0 $rootsRaw
    $projKey = if ($projPath -eq '_global') { '_global' } else { (Key-Of $projPath).TrimEnd('\') }
    $projName = if ($projPath -eq '_global') { 'All Projects' } else { [IO.Path]::GetFileName($projPath.TrimEnd('\')) }
    if (-not $projName) { $projName = $projPath }
    if (-not $seriesCounts.ContainsKey($projKey)) {
        $seriesCounts[$projKey] = [pscustomobject]@{ path = $projPath; name = $projName; green = 0; amber = 0; red = 0; blue = 0; violet = 0; last_ai = ''; last_at = '' }
    }
    $rec = $seriesCounts[$projKey]
    foreach ($col in 'green','amber','red','blue','violet') {
        if ($null -eq $rec.$col) { $rec | Add-Member -Force $col 0 }
    }
    $nextNum = [int]$rec.$series + 1
    $rec.$series = $nextNum
    $rec | Add-Member -Force path $projPath
    $rec | Add-Member -Force name $projName
    $rec | Add-Member -Force last_ai "$($entry.by)"
    $rec | Add-Member -Force last_at (Now)
    $snap = [pscustomobject]@{ green = [int]$rec.green; amber = [int]$rec.amber; red = [int]$rec.red; blue = [int]$rec.blue; violet = [int]$rec.violet }
    $entry | Add-Member -Force series $series
    $entry | Add-Member -Force series_num $nextNum
    $entry | Add-Member -Force project_path $projPath
    $entry | Add-Member -Force project_name $projName
    $entry | Add-Member -Force project_counts $snap
}

# ---------- AI requests that wait for the user's one-key answer ----------
function Read-NoLock {
    $f = Join-Path $Public 'nolock.txt'   # only the guard writes this one; AIs can read it
    if (Test-Path -LiteralPath $f) { @(Get-Content -LiteralPath $f -Encoding UTF8 | Where-Object { $_.Trim() } | ForEach-Object { (Key-Of $_.Trim()).TrimEnd('\') }) } else { @() }
}
$MaxNoLock = 2000; $skipNew = New-Object 'Collections.Generic.List[string]'; $skipAt = 0; $skipBy = ''
# Any program may change the Don't Lock list, so the user always sees it happen, with an Undo. Changes close together share one notice: a real one can't drown in a pile.
function Send-SkipNotice {
    $now = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds()
    if (-not $skipNew.Count -or $now - $script:skipAt -lt 15) { return $false }
    $script:skipAt = $now; $all = @($skipNew | Select-Object -Unique); $skipNew.Clear()
    $script:notices = @(@($notices) + [pscustomobject]@{ id = [guid]::NewGuid().ToString('N').Substring(0, 10); t = $now; note = 'skip'; name = $script:skipBy; project = ''; paths = $all; open = $false } | Select-Object -Last 12)
    return $true
}
function Change-NoLock($add, $remove, $by, $tell = $false) {
    $cur = New-Object Collections.Generic.List[string]; foreach ($n in Read-NoLock) { if (-not $cur.Contains($n)) { $cur.Add($n) } }
    $in = @(); $out = @()
    foreach ($p in @($add)) { if ("$p".Trim() -and [IO.Path]::IsPathRooted("$p")) { $k = (Key-Of "$p".Trim()).TrimEnd('\'); if (-not $cur.Contains($k)) { if ($cur.Count -ge $MaxNoLock) { Note-Pipe 'nolockfull' "REFUSED  the Don't Lock list is full ($MaxNoLock)  ($by)"; break }; $cur.Add($k); $in += $k } } }
    foreach ($p in @($remove)) { if ("$p".Trim() -and [IO.Path]::IsPathRooted("$p")) { $k = (Key-Of "$p".Trim()).TrimEnd('\'); if ($cur.Remove($k)) { $out += $k } } }
    if (-not $in -and -not $out) { return }
    [IO.File]::WriteAllText((Join-Path $Public 'nolock.txt'), ((@($cur) -join "`r`n") + "`r`n"), (New-Object Text.UTF8Encoding($false)))
    if ($in) { Write-Log "NEVER LOCK  $($in -join ', ')  ($by)"; if ($tell) { $skipNew.AddRange([string[]]$in); $script:skipBy = Cut-Line $by 60 } }
    if ($out) { Write-Log "MAY LOCK AGAIN  $($out -join ', ')  ($by)" }
}
function Save-License($d, $mayReplace) {   # the Pro code: only its own text and name are kept
    $f = Join-Path $Public 'license.json'; $old = Read-Json $f $null; $key = "$($d.key)".Trim()
    if (-not $key -or $key.Length -gt 4000) { return $false }
    if ($old -and "$($old.key)" -and "$($old.key)" -ne $key -and -not $mayReplace) { Write-Log 'REFUSED  something tried to swap the Pro code'; return $false }
    if ($old -and "$($old.key)" -eq $key) { return $true }
    Write-JsonFile $f $d
    Write-Log 'PRO CODE  saved'
    return $true
}
# Lists that used to sit in the settings folder, where any program could change them, move here once.
function Move-OldSettings {
    $n = Join-Path $Public 'nolock.txt'; $o = Join-Path $Root 'settings\nolock.txt'
    if (-not (Test-Path -LiteralPath $n)) {
        [IO.File]::WriteAllText($n, '', (New-Object Text.UTF8Encoding($false)))
        if (Test-Path -LiteralPath $o) { Change-NoLock @(Get-Content -LiteralPath $o -Encoding UTF8) @() 'moved from the old list' }
    }
}
# A quiet notice in the corner. Anyone may ask for one, so: fixed kinds, short fields, real files only, never the same one twice an hour, six in ten minutes.
function Add-Notice($req) {
    $now = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds(); $note = "$($req.note)"
    if ($note -notin 'save', 'key') { return $false }
    $cut = { param($s, $n) $s = ("$s" -replace '[\x00-\x1f]', ' ').Trim(); if ($s.Length -gt $n) { $s.Substring(0, $n) } else { $s } }
    $files = @(@($req.paths) | Select-Object -First 12 | Where-Object { $_ -and ($k1 = Key-Of "$_") -and ($roots | Where-Object { $k1.StartsWith($_) }) -and (Test-Path -LiteralPath "$_" -PathType Leaf) })
    if (-not $files) { return $false }
    $sig = "$note|$(& $cut $req.name 60)|" + (($files | ForEach-Object { Key-Of $_ }) -join '|')
    foreach ($k in @($noteSeen.Keys)) { if ($now - $noteSeen[$k] -gt 3600) { $noteSeen.Remove($k) } }
    if ($noteSeen.ContainsKey($sig)) { return $false }
    if (@($noteSeen.Values | Where-Object { $now - $_ -lt 600 }).Count -ge 6) { return $false }
    $noteSeen[$sig] = $now
    $script:notices = @(@($notices) + [pscustomobject]@{ id = [guid]::NewGuid().ToString('N').Substring(0, 10); t = $now; note = $note; name = (& $cut $req.name 60); project = (Get-ProjectRoot $files[0] $rootsRaw); paths = $files; open = [bool]$req.open } | Select-Object -Last 12)
    return $true
}
# Which AI got this project's note, and when it last really used Lockout (shown under "Instructions for My AI").
$aiNotes = Get-Map (Read-Json (Join-Path $Public 'notes.json') $null)
function Note-AI($req) {
    $by = "$($req.by)"; $proj = "$($req.project)"
    if (-not $by -or $by.Length -gt 40 -or $proj.Length -gt 120) { return }
    $now = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds(); $k = "$by|$proj".ToLower()
    if ("$($req.step)" -eq 'sent') { $aiNotes[$k] = [pscustomobject]@{ ai = $by; project = $proj; sent = $now; used = $(if ($aiNotes[$k]) { $aiNotes[$k].used } else { 0 }); text = $(if ("$($req.text)".Length -gt 1500) { "$($req.text)".Substring(0, 1500) } else { "$($req.text)" }) } }
    elseif ($aiNotes[$k]) { if ($now - [long]$aiNotes[$k].used -lt 600) { return }; $aiNotes[$k] | Add-Member -Force used $now }
    else { return }
    foreach ($o in @($aiNotes.Keys | Sort-Object { [long]$aiNotes[$_].sent } -Descending | Select-Object -Skip 20)) { $aiNotes.Remove($o) }
    Write-JsonFile (Join-Path $Public 'notes.json') ([pscustomobject]$aiNotes)
}
function Is-NoLock($k) { foreach ($n in Read-NoLock) { if ($k -eq $n -or $k.StartsWith("$n\")) { return $true } }; $false }
function Stamp-ApprovalToken($p) {
    $snapshot = $p | ConvertTo-Json -Depth 24 -Compress
    $nonce = [guid]::NewGuid().ToString('N')
    $p | Add-Member -Force approval_token (Get-Sha ([Text.Encoding]::UTF8.GetBytes("$nonce$snapshot")))
}
function Is-ProjectRequestPath($path) {
    if (-not $path -or $path -isnot [string] -or -not [IO.Path]::IsPathRooted($path)) { return $false }
    $key = (Key-Of $path).TrimEnd('\') + '\'
    return [bool]($roots | Where-Object { $key.StartsWith($_) }) -and
        -not $key.StartsWith((Key-Of $Root).TrimEnd('\') + '\') -and
        -not (Get-LinkChain $path)
}
function Add-Request($req, $size = 0) {
    $id = $req.id
    if ($null -eq $id -or $id -eq '') {
        $id = [guid]::NewGuid().ToString('N')
        $req | Add-Member -Force id $id
    }
    if ($id -isnot [string] -or $id -cnotmatch '\A[A-Za-z0-9_-]{1,64}\z') {
        Write-Log 'REFUSED  invalid request identifier'
        return
    }
    if ($pending.Contains($id) -or $answers.Contains($id)) {
        Write-Log 'REFUSED  request identifier already in use'
        return
    }
    if ($crowd.n -ge $MaxWaiting -or $crowd.bytes + $size -gt $MaxWaitingBytes) {
        $answers[$id] = $TooMany; $flood.n++; $script:turnedAway = $true
        $now = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds()
        if ($now - $flood.at -ge 60) { Write-Log "REFUSED  too many requests are waiting ($($flood.n) turned away; the last one says it is from $($req.by))"; $flood.at = $now; $flood.n = 0 }
        return
    }
    if ($req.kind -in 'ask_unlock', 'propose_lock', 'propose_edit', 'propose_section', 'seal', 'rewind', 'blackbox_restore') {
        foreach ($path in @($req.paths)) {
            if (-not (Is-ProjectRequestPath $path)) {
                Set-Answer $id 'refused: select an existing file or folder inside a protected project' $null
                return
            }
        }
    }
    Add-Pending $req
    if ($pending.Contains($id)) {
        $pending[$id] | Add-Member -Force ask_size ([long]$size)
        $crowd.n++; $crowd.bytes += [long]$size
        Stamp-ApprovalToken $pending[$id]
    }
}

function Add-Pending($req) {
    $kind = "$($req.kind)"
    if ($kind -eq 'propose_edit') { Add-Edit $req; return }
    if ($kind -in 'seal', 'rewind', 'blackbox_restore', 'publish', 'broken', 'propose_section', 'alerts') { Add-Special $req; return }
    $files = @(Expand-Paths $req.paths)
    $splitRule = if ("$($req.by)" -eq 'You' -and "$($req.split_rule)" -in 'lock','keep') { "$($req.split_rule)" } else { '' }
    $leftOpen = @()
    if ($kind -ne 'ask_unlock') {   # a whole folder was picked: leave changelogs, logs, databases and tool settings open
        $dirsIn = @($req.paths | Where-Object { Test-Path -LiteralPath $_ -PathType Container } | ForEach-Object { (Get-Item -LiteralPath $_ -Force).FullName })
        $direct = @($req.paths | Where-Object { Test-Path -LiteralPath $_ -PathType Leaf } | ForEach-Object { Key-Of $_ })
        if ($dirsIn.Count) {
            $leftOpen = @($files | Where-Object { $f1 = $_; ($direct -notcontains (Key-Of $f1)) -and ($dirsIn | Where-Object { Is-Living $f1 $_ }) })
            if ($leftOpen.Count) { $files = @($files | Where-Object { $leftOpen -notcontains $_ }) }
        }
    }
    if ($kind -eq 'ask_unlock') { $files = @($files | Where-Object { $locks.ContainsKey((Key-Of $_)) -or ($splitRule -eq 'keep' -and $temp.ContainsKey((Key-Of $_))) }) }
    else { $files = @($files | Where-Object { $k = Key-Of $_; -not $locks.ContainsKey($k) -and ((-not (Is-NoLock $k)) -or ($splitRule -eq 'lock' -and -not @(Read-NoLock | Where-Object { $_ -ne $k -and $k.StartsWith($_.TrimEnd('\') + '\') }).Count)) -and ($roots | Where-Object { $k.StartsWith($_) }) }) }
    $id = "$($req.id)"
    if (-not $files) { $answers[$id] = $(if ($kind -eq 'ask_unlock') { 'not locked' } else { 'nothing to lock' }); return }
    $sig = $(if ($splitRule) { "$kind|$splitRule|" } else { "$kind|" }) + (($files | ForEach-Object { Key-Of $_ } | Sort-Object) -join '|')
    foreach ($p in $pending.Values) { if ($p.sig -eq $sig) { $answers[$id] = "same as $($p.id)"; return } }
    $pending[$id] = [pscustomobject]@{ id = $id; kind = $kind; paths = $files; by = "$($req.by)"; why = "$($req.why)"; minutes = [int]$req.minutes
        created = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds(); created_ms = [DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds(); sig = $sig; app = $req.app; chat = $req.chat; secret = [bool]$req.secret; lease_feature = "$($req.lease_feature)"; split_rule = $splitRule; force_popup = ([bool]$req.force_popup -or [bool]$splitRule) }
    Stamp-RequestSeries $pending[$id] $req
    Write-Trail $pending[$id] 'created' "$($pending[$id].series) #$($pending[$id].series_num) created"
    if ($leftOpen.Count) {
        $names = (@($leftOpen | Select-Object -First 6 | ForEach-Object { [IO.Path]::GetFileName($_) }) -join ', ') + $(if ($leftOpen.Count -gt 6) { " +$($leftOpen.Count - 6) more" })
        Write-Log "LEFT OPEN  $($leftOpen.Count) file(s) that change all the time: $names  (lock one by picking that file itself)"
    }
    $verb = if ($kind -eq 'ask_unlock') { 'ASKS TO UNLOCK' } else { 'ASKS TO LOCK' }
    Note-Event "$verb  $($files -join ', ')  (by $($req.by)$(if ($req.why) { ": $($req.why)" }))" "$($req.by) $($verb.ToLower()) $([IO.Path]::GetFileName($files[0]))"
}
function Answer-Pending($id, $choice, $minutes, $reason, $checkedPaths = $null, $perFileModes = $null, $leaseFeature = '') {
    if (-not $pending.Contains($id)) { return 'That request is gone (already answered or expired).' }
    $p = $pending[$id]; $pending.Remove($id)
    $allPaths = @($p.paths)
    $selected = $allPaths
    $skipped = @()
    if ($null -ne $checkedPaths) {
        $selSet = New-Object 'Collections.Generic.HashSet[string]' ([StringComparer]::OrdinalIgnoreCase)
        foreach ($cp in @($checkedPaths)) { if ($cp) { [void]$selSet.Add((Key-Of "$cp")) } }
        $selected = @($allPaths | Where-Object { $selSet.Contains((Key-Of $_)) })
        $skipped = @($allPaths | Where-Object { -not $selSet.Contains((Key-Of $_)) })
    }
    $exactOnly = @()
    if ($null -ne $perFileModes) {
        foreach ($pr in $perFileModes.PSObject.Properties) {
            if ("$($pr.Value)" -eq 'exact_only') { $exactOnly += [IO.Path]::GetFileName("$($pr.Name)") }
        }
    }
    if ($p.kind -in 'seal', 'rewind', 'blackbox_restore', 'publish', 'broken', 'propose_section', 'alerts' -and $choice -ne 'later') {
        $res = Answer-Special $p $choice $reason
        if ($choice -in 'allow', 'lock', 'apply', 'ok') {
            $tstep = switch ($p.kind) { 'seal' { 'sealed' } 'rewind' { 'rewound' } 'blackbox_restore' { 'rewound' } 'propose_section' { 'locked' } default { 'applied' } }
            Write-Trail $p $tstep $res
        } else { Write-Trail $p 'denied' $res }
    }
    elseif (($choice -in 'allow', 'lock') -and $null -ne $checkedPaths -and @($selected).Count -eq 0) {
        $res = 'denied (no files selected)'
        Write-Trail $p 'denied' $res
        Write-Log "DENIED (no files selected)  $($p.kind) $($allPaths -join ', ')  (by $($p.by))"
    }
    else { switch ($choice) {
        'allow' {
            $m = if ($minutes -ne $null) { [int]$minutes } else { 60 }
            $lf = if ($leaseFeature) { "$leaseFeature" } elseif ($p.lease_feature) { "$($p.lease_feature)" } else { '' }
            foreach ($f in $selected) {
                $k = Key-Of $f
                if ($locks.ContainsKey($k)) {
                    Unlock-Key $k $m "The user approved $($p.by)" ("$($p.by)" -ne 'You')
                    if ($lf -and $temp.ContainsKey($k)) { $temp[$k] | Add-Member -Force lease_feature $lf }
                }
            }
            if ($p.split_rule -eq 'keep' -and $m -eq 0) {
                foreach ($f in $selected) { $k = Key-Of $f; if ($temp.ContainsKey($k)) { $temp.Remove($k) }; if (-not $locks.ContainsKey($k)) { Change-NoLock @($f) @() 'The user' } }
            }
            $durTxt = if ($m -gt 0) { "for $m min" } else { 'until relocked' }
            if (@($skipped).Count -gt 0) {
                $keptNames = ($skipped | ForEach-Object { [IO.Path]::GetFileName($_) }) -join ', '
                $res = "allowed $(@($selected).Count) of $(@($allPaths).Count) file(s) $durTxt (kept locked: $keptNames)"
                if (@($exactOnly).Count -gt 0) { $res += "; send propose-edit for: $($exactOnly -join ', ')" }
            } else {
                $res = "allowed $durTxt"
            }
            Write-Trail $p 'unlocked' $res
        }
        'lock'  {
            $nLocked = 0
            foreach ($f in $selected) {
                if (Lock-One $f $p.by $p.why $true) {
                    if ($p.split_rule -eq 'lock') { Change-NoLock @() @($f) 'The user' }
                    $nLocked++
                    $locks[(Key-Of $f)] | Add-Member -Force chat $p.chat   # remember which chat it belongs to
                    $isSecFile = [bool]$p.secret -or ([IO.Path]::GetFileName($f).ToLowerInvariant().StartsWith('.env'))
                    if ($isSecFile) { $locks[(Key-Of $f)] | Add-Member -Force secret $true; Write-KeysFile $f }   # .env: AIs see only the key names
                }
            }
            $res = if (@($skipped).Count -gt 0) { "locked $nLocked of $(@($allPaths).Count) file(s)" } else { 'locked' }
            Write-Trail $p 'locked' $res
        }
        'never' {
            Change-NoLock $p.paths @() 'The user'; $res = 'never lock'
            Write-Trail $p 'denied' $res
        }
        'later' {
            # "Not now": the offer stays waiting (saved, so it survives a restart) and comes back by itself
            $m = if ($minutes) { [int]$minutes } else { 60 }
            $wake = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds() + $MinSec * $m
            $p | Add-Member -Force snooze_until $wake; $p | Add-Member -Force created $wake
            $pending[$id] = $p
            $res = 'not now'
            Write-Trail $p 'snoozed' "hidden for $m min"
        }
        'apply' { $res = Apply-Edit $p $reason }
        default {
            $res = if ($reason) { "denied: $reason" } else { 'denied' }
            Write-Trail $p 'denied' $res
            Write-Log "DENIED  $($p.kind) $($p.paths -join ', ')  (by $($p.by))$(if ($reason) { "  the user: $reason" })"
        }
    } }
    if ($p.kind -eq 'propose_edit' -and $choice -ne 'apply' -and $choice -ne 'later') { Remove-Item -LiteralPath (Join-Path $Proposals "$id.bin") -Force -ErrorAction SilentlyContinue }
    Set-Answer $id $res (@($p.paths)[0])
    Trim-Answers
    Save-State
    return $res
}

# ---------- exact edits ("patch-only"): the file never opens; Windows writes only the approved change ----------
$Proposals = Join-Path $Secret 'proposals'
New-Item -ItemType Directory -Force $Proposals | Out-Null
function Add-Edit($req) {
    $id = "$($req.id)"
    $file = @($req.paths)[0]; $k = Key-Of $file
    $isSec = $false
    if ($locks.ContainsKey($k)) { $e = $locks[$k]; $bytes = [IO.File]::ReadAllBytes((Join-Path $Vault "$($e.sha256).bin")) }
    elseif (@($sections.Values | Where-Object { (Key-Of $_.path) -eq $k }).Count -and (Test-Path -LiteralPath $file)) {
        # the file has locked sections: the change is checked against the file as it is now
        $isSec = $true; $h0 = Keep-Good $file
        $e = [pscustomobject]@{ path = (Get-Item -LiteralPath $file -Force).FullName; sha256 = $h0; note = (@($sections.Values | Where-Object { (Key-Of $_.path) -eq $k } | ForEach-Object { "section '$($_.name)': $($_.note)" }) -join '; ') }
        $bytes = [IO.File]::ReadAllBytes((Join-Path $Vault "$h0.bin"))
    } else { Set-Answer $id 'not locked' $file; return }
    $enc = New-Object Text.UTF8Encoding($false, $true)
    try { $text = $enc.GetString($bytes) } catch { Set-Answer $id 'refused: not a text file (use ask-unlock instead)' $file; return }
    $bom = $bytes.Length -ge 3 -and $bytes[0] -eq 0xEF -and $bytes[1] -eq 0xBB -and $bytes[2] -eq 0xBF
    if ($bom) { $text = $text.Substring(1) }
    $crlf = $text.Contains("`r`n")
    if ($null -ne $req.append) {
        $suffix = "$($req.append)"
        if ($crlf) { $suffix = [regex]::Replace($suffix, '(?<!\r)\n', "`r`n") }
        $new = $text + $suffix
    } elseif ($null -ne $req.content) { $new = "$($req.content)"; if ($crlf -and -not $new.Contains("`r`n")) { $new = $new.Replace("`n", "`r`n") } }
    else {
        $new = $text
        foreach ($ed in @($req.edits)) {
            $old = "$($ed.old)"; $rep = "$($ed.new)"
            if (-not $old) { Set-Answer $id 'refused: an edit has no "old" text' $file; return }
            if ($crlf -and -not $new.Contains($old) -and $new.Contains($old.Replace("`n", "`r`n"))) { $old = $old.Replace("`n", "`r`n"); $rep = $rep.Replace("`n", "`r`n") }
            $at = $new.IndexOf($old, [StringComparison]::Ordinal)
            if ($at -lt 0) { Set-Answer $id "refused: this text isn't in the locked file: $($old.Substring(0, [math]::Min(60, $old.Length)))" $file; return }
            if ($ed.all) { $new = $new.Replace($old, $rep) }
            else {
                if ($new.IndexOf($old, $at + 1, [StringComparison]::Ordinal) -ge 0) { Set-Answer $id 'refused: that text appears more than once; include more of the lines around it' $file; return }
                $new = $new.Substring(0, $at) + $rep + $new.Substring($at + $old.Length)
            }
        }
    }
    if ($new -ceq $text) { Set-Answer $id 'no change' $file; return }
    $out = $enc.GetBytes($new); if ($bom) { $out = [byte[]](0xEF, 0xBB, 0xBF) + $out }
    $nsha = Get-Sha $out
    $sig = "edit|$k|$nsha"
    foreach ($p in $pending.Values) { if ($p.sig -eq $sig) { Set-Answer $id "same as $($p.id)" $file; return } }
    [IO.File]::WriteAllBytes((Join-Path $Proposals "$id.bin"), $out)
    $pending[$id] = [pscustomobject]@{ id = $id; kind = 'propose_edit'; paths = @($e.path); by = "$($req.by)"; why = "$($req.why)"; minutes = 0
        created = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds(); created_ms = [DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds(); sig = $sig; app = $req.app; chat = $req.chat; base_sha = $e.sha256; new_sha = $nsha; note = $e.note; section = $isSec }
    Stamp-RequestSeries $pending[$id] $req
    Write-Trail $pending[$id] 'created' "$($pending[$id].series) #$($pending[$id].series_num) created"
    Note-Event "ASKS TO EDIT  $($e.path)  (by $($req.by)$(if ($req.why) { ": $($req.why)" }))" "$($req.by) asks to edit $([IO.Path]::GetFileName($e.path))"
}
function Write-Locked($k, [byte[]]$bytes) {
    # Windows itself (the guard) writes the new version; the file never opens for anyone else
    $e = $locks[$k]; $p = $e.path
    $h = Get-Sha $bytes
    $vf = Join-Path $Vault "$h.bin"; if (-not (Test-Path -LiteralPath $vf)) { [IO.File]::WriteAllBytes($vf, $bytes) }
    $hold = Hold-Locked $e
    try {
        $p = $hold.Path
        if ($Test) { foreach ($sid in $users) { & (Join-Path ([Environment]::SystemDirectory) 'icacls.exe') "$p" /remove:d "*$sid" /q 2>$null | Out-Null } }
        [IO.File]::WriteAllBytes($p, $bytes)
        Set-Deny $p
    } finally { $hold.Dispose() }
    $e | Add-Member -Force prev_sha $e.sha256; $e.sha256 = $h
    $fi = Get-Item -LiteralPath $p -Force; $stamp[$k] = "$($fi.LastWriteTimeUtc.Ticks)|$($fi.Length)"
}
function Apply-Edit($p, $reason) {
    $k = Key-Of @($p.paths)[0]; $pf = Join-Path $Proposals "$($p.id).bin"
    if (-not $p.section -and $locks.ContainsKey($k) -and "$($p.new_sha)" -cmatch '\A[0-9a-f]{64}\z' -and $locks[$k].sha256 -ceq $p.new_sha) {
        $e = $locks[$k]; $f = $e.path
        $same = $false
        try {
            $same = ((Get-LinkChain $f) -ceq $e.chain) -and ((Get-Sha ([IO.File]::ReadAllBytes($f))) -ceq $p.new_sha)
        } catch {}
        if (-not $same) {
            Write-Trail $p 'conflict' 'The file no longer matches the already-applied change'
            return 'not applied: the file changed since you reviewed it; review the new change'
        }
        # If a saved proposal exists it must still pass integrity verification.
        if ((Test-Path -LiteralPath $pf -PathType Leaf) -and ((Get-Sha ([IO.File]::ReadAllBytes($pf))) -cne $p.new_sha)) {
            Write-Trail $p 'conflict' 'The saved proposal failed its integrity check'
            return 'not applied: the saved proposal could not be verified; request a new edit'
        }
        Remove-Item -LiteralPath $pf -Force -ErrorAction SilentlyContinue
        Write-Trail $p 'already_applied' 'Change was already written safely'
        Note-Event "ALREADY APPLIED (idempotent retry)  $f  (by $($p.by))" $null
        return 'applied (already in place)'
    }
    if (-not (Test-Path -LiteralPath $pf -PathType Leaf)) {
        Write-Trail $p 'conflict' 'The saved proposal is missing'
        return 'not applied: the saved proposal could not be verified; request a new edit'
    }
    $approvedBytes = [IO.File]::ReadAllBytes($pf)
    if (-not $p.new_sha -or (Get-Sha $approvedBytes) -cne $p.new_sha) {
        Write-Trail $p 'conflict' 'The saved proposal failed its integrity check'
        return 'not applied: the saved proposal could not be verified; request a new edit'
    }
    if ($p.section) {   # a file with locked sections (not locked as a whole)
        $f = @($p.paths)[0]
        try { $hold = Hold-File $f -fresh } catch { Write-Trail $p 'conflict' "$($_.Exception.Message)"; return "not applied: $($_.Exception.Message)" }
        try {
        $curSha = Get-Sha $hold.Read()
        if ($p.new_sha -and $curSha -eq $p.new_sha) {
            Remove-Item -LiteralPath $pf -Force -ErrorAction SilentlyContinue
            Write-Trail $p 'already_applied' 'Change was already written safely'
            Note-Event "ALREADY APPLIED (idempotent retry, locked section)  $f  (by $($p.by))" $null
            return 'applied (already in place)'
        }
        if ($curSha -ne $p.base_sha) {
            Remove-Item -LiteralPath $pf -Force -ErrorAction SilentlyContinue
            Write-Trail $p 'conflict' 'File changed since you reviewed it'
            return 'not applied: the file changed since you reviewed it; review the new change'
        }
        [IO.File]::WriteAllBytes($f, $approvedBytes)
        } finally { $hold.Dispose() }
        Update-Sections $k
        Remove-Item -LiteralPath $pf -Force -ErrorAction SilentlyContinue
        Write-Trail $p 'applied' 'Exact change written to file'
        Note-Event "EDITED (exact change approved, locked section)  $f  (by $($p.by)$(if ($reason) { "; $reason" }))" $null
        return $(if ($reason) { "applied ($reason)" } else { 'applied' })
    }
    if (-not $locks.ContainsKey($k)) {
        Write-Trail $p 'conflict' 'File is no longer locked'
        return 'not applied: the file is no longer locked'
    }
    $curSha = $locks[$k].sha256
    if ($curSha -ne $p.base_sha) {
        Remove-Item -LiteralPath $pf -Force -ErrorAction SilentlyContinue
        Write-Trail $p 'conflict' 'File changed since you reviewed it'
        return 'not applied: the file changed since you reviewed it; review the new change'
    }
    try { Write-Locked $k $approvedBytes; Update-Sections $k } catch { Write-Trail $p 'conflict' "$($_.Exception.Message)"; return "not applied: $($_.Exception.Message)" }
    Remove-Item -LiteralPath $pf -Force -ErrorAction SilentlyContinue
    Write-Trail $p 'applied' 'Exact change written to file'
    Note-Event "EDITED (exact change approved)  $(@($p.paths)[0])  (by $($p.by)$(if ($reason) { "; $reason" }))" $null
    return $(if ($reason) { "applied ($reason)" } else { 'applied' })
}
function Undo-Edit($path) {
    $k = Key-Of $path
    if (-not $locks.ContainsKey($k) -or -not $locks[$k].prev_sha) { return 'Nothing to undo.' }
    $vf = Join-Path $Vault "$($locks[$k].prev_sha).bin"
    if (-not (Test-Path -LiteralPath $vf)) { return 'The earlier version is missing.' }
    Write-Locked $k ([IO.File]::ReadAllBytes($vf)); Save-State
    Note-Event "UNDONE  last approved edit to $path" $null
    return 'Undone: the file is back to before that edit.'
}

# ---------- v7.2-7.3: sections, seals, go-live gate, broken-feature notices, secret files ----------
$SealDir = Join-Path $Secret 'seals'
New-Item -ItemType Directory -Force $SealDir | Out-Null
function Set-Answer($id, $res, $path) {
    $answers[$id] = $res
    $script:recent = @(@($recent) + [pscustomobject]@{ id = $id; path = "$path"; answer = $res; t = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds() } | Select-Object -Last 50)
}
function Read-Text($p) { $hold = Hold-File $p; try { $b = $hold.Read() } finally { $hold.Dispose() }; $r = New-Object IO.StreamReader((New-Object IO.MemoryStream(,$b)), [Text.Encoding]::UTF8, $true); try { $r.ReadToEnd() } finally { $r.Dispose() } }
function Has-Bom($p) { $b = [IO.File]::ReadAllBytes($p); $b.Length -ge 3 -and $b[0] -eq 0xEF -and $b[1] -eq 0xBB -and $b[2] -eq 0xBF }
function Keep-Good($path) { $hold = Hold-File $path; try { $b = $hold.Read() } finally { $hold.Dispose() }; $h = Get-Sha $b; $vf = Join-Path $Vault "$h.bin"; if (-not (Test-Path -LiteralPath $vf)) { [IO.File]::WriteAllBytes($vf, $b) }; $h }

function Write-KeysFile($path) {
    try {
        $out = foreach ($l in (Get-Content -LiteralPath $path -Encoding UTF8)) {
            if ($l -match '^\s*(export\s+)?([A-Za-z_][\w\.]*)\s*[=:]') { "$($Matches[2])=<locked by AI Code Lockout>" } elseif ($l -match '^\s*#') { $l }
        }
        $hold = Hold-File "$path.keys" -make -fresh   # an AI could have put a link to some other file there first
        try { [IO.File]::WriteAllLines($hold.Path, [string[]]@($out), (New-Object Text.UTF8Encoding($false))) } finally { $hold.Dispose() }
    } catch {}
}

# Pro (private add-on, pro\guard_pro.ps1): section locks, Seal What Works + Rewind. Without it these do nothing.
function Update-Sections($k) {}
function Check-Sections {}
# Bringing back deleted files is free. guard_pro.ps1 has its own versions of these two, which do this as well.
function Add-Special($req) {
    $id = "$($req.id)"; $f0 = @($req.paths | Where-Object { $_ })[0]
    if ("$($req.kind)" -ne 'blackbox_restore') { Set-Answer $id 'refused: this is an AI Code Lockout Pro feature' $f0; return }
    if (-not $f0 -or -not (Test-Path -LiteralPath $f0 -PathType Container)) { Set-Answer $id 'refused: not a folder' $f0; return }
    $f0 = (Get-Item -LiteralPath $f0 -Force).FullName.TrimEnd('\'); $sig = "blackbox_restore|$(Key-Of $f0)"
    foreach ($p in $pending.Values) { if ($p.sig -eq $sig) { $answers[$id] = "same as $($p.id)"; return } }
    $pending[$id] = [pscustomobject]@{ id = $id; kind = 'blackbox_restore'; paths = @($f0); by = "$($req.by)"; why = "$($req.why)"; minutes = 0
        created = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds(); sig = $sig; app = $req.app; chat = $req.chat; count = $(if ($req.count) { [int]$req.count } else { 0 }) }
    Stamp-RequestSeries $pending[$id] $req
    Write-Trail $pending[$id] 'created' "$($pending[$id].series) #$($pending[$id].series_num) created"
    Note-Event "ASKS TO BRING BACK FILES  $f0  (by $($req.by))" "$($req.by): asks to bring back files"
}
function Answer-Special($p, $choice, $reason) {
    if ($p.kind -ne 'blackbox_restore') { return 'refused: this is an AI Code Lockout Pro feature' }
    if ($choice -in 'allow', 'lock', 'apply', 'ok') { return Do-BlackBoxRestore $p }
    Write-Log "DENIED  blackbox_restore $($p.paths -join ', ')  (by $($p.by))$(if ($reason) { "  the user: $reason" })"
    if ($reason) { "denied: $reason" } else { 'denied' }
}
foreach ($proF in (Join-Path $PSScriptRoot 'guard_pro.ps1'), (Join-Path $PSScriptRoot '..\pro\guard_pro.ps1')) {
    if (Test-Path -LiteralPath $proF) { . $proF; break }
}

function Send-Alert($msg) {
    if (-not $alerts.topic) { return }
    try { $wc = New-Object Net.WebClient; $wc.Headers.Add('Title', 'AI Code Lockout'); $wc.UploadStringAsync([Uri]"https://ntfy.sh/$($alerts.topic)", $msg) } catch {}
}
function Note-Event($m, $alertText) { Write-Log $m; if ($alertText) { Send-Alert $alertText } }

function Invoke-FileAcl([string[]]$arguments) {
    & (Join-Path ([Environment]::SystemDirectory) 'icacls.exe') @arguments | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "Windows could not apply the file permissions (exit $LASTEXITCODE)." }
}
function Set-Deny($path) {
    if (-not $Test) { Invoke-FileAcl @($path, '/setowner', '*S-1-5-18', '/q') }
    foreach ($sid in $users) { Invoke-FileAcl @($path, '/deny', "*${sid}:$DenyRights", '/q') }
}
function Clear-Deny($path, $owner) {
    foreach ($sid in $users) { Invoke-FileAcl @($path, '/remove:d', "*$sid", '/q') }
    if (-not $Test -and $owner) { Invoke-FileAcl @($path, '/setowner', "*$owner", '/q') }
}
function Has-Deny($path) {
    try {
        $acl = [IO.File]::GetAccessControl($path)
        foreach ($sid in $users) {
            if (-not ($acl.Access | Where-Object { $_.AccessControlType -eq 'Deny' -and $_.IdentityReference.Translate([Security.Principal.SecurityIdentifier]).Value -eq $sid })) { return $false }
        }
        return $true
    } catch { return $false }
}
function Is-Link($p) { try { [bool]((Get-Item -LiteralPath $p -Force).Attributes -band [IO.FileAttributes]::ReparsePoint) } catch { $false } }

function Lock-One($file, $by, $note, $approved) {
    $k = Key-Of $file
    if ($locks.ContainsKey($k)) { return $false }
    if (-not $approved -and (Is-NoLock $k)) { Write-Log "REFUSED  $file is on the don't-lock list"; return $false }
    if (-not ($roots | Where-Object { $k.StartsWith($_) })) { Write-Log "REFUSED  $file is outside the allowed folders"; return $false }
    if ($k.StartsWith((Key-Of $Root))) { return $false }
    if (Is-Link $file) { Write-Log "REFUSED  $file is a link, not a real file"; return $false }
    $it = Get-Item -LiteralPath $file -Force
    $place = [pscustomobject]@{ path = $it.FullName; chain = (Get-LinkChain $it.FullName) }
    $hold = Hold-Locked $place
    try {
        $hk = Key-Of $hold.Path
        if ($hk.StartsWith((Key-Of $Root).TrimEnd('\') + '\')) { return $false }
        $bytes = $hold.Read()
        $h = Get-Sha $bytes
        $vf = Join-Path $Vault "$h.bin"
        if (-not (Test-Path -LiteralPath $vf)) { [IO.File]::WriteAllBytes($vf, $bytes) }
        $owner = ([IO.File]::GetAccessControl($hold.Path)).GetOwner([Security.Principal.SecurityIdentifier]).Value
        try { Set-Deny $hold.Path } catch {
            try { Clear-Deny $hold.Path $owner } catch { Write-Log "ERROR  permission rollback for $($it.FullName): $($_.Exception.Message)" }
            throw
        }
    } finally { $hold.Dispose() }
    if ($temp.ContainsKey($k)) { $temp.Remove($k) }
    $locks[$k] = [pscustomobject]@{ path = $it.FullName; sha256 = $h; locked_at = (Now); by = "$by"; note = "$note"; owner = $owner; chain = $place.chain; real = "$($place.real)" }
    Write-Log ("LOCKED  $($it.FullName)" + $(if ($by) { "  (by $by)" }) + $(if ($note) { "  note: $note" }))
    return $true
}

function Unlock-Key($k, $minutes, $why, $quietRelock = $false) {   # $quietRelock: lock again after 15 minutes without a change (only when an AI asked)
    $e = $locks[$k]
    $hold = Hold-Locked $e
    try { Clear-Deny $hold.Path $e.owner } finally { $hold.Dispose() }
    $locks.Remove($k); $stamp.Remove($k)
    if ($minutes -gt 0) {
        $nowS = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds()
        $wtk = try { (Get-Item -LiteralPath $e.path -Force).LastWriteTimeUtc.Ticks } catch { 0 }
        $temp[$k] = [pscustomobject]@{ path = $e.path; relock_at = $nowS + $MinSec * $minutes; last_active = $(if ($quietRelock) { $nowS } else { 0 }); last_write_ticks = $wtk; by = $e.by; note = $e.note; chat = $e.chat; human_only = [bool]$e.human_only }
        Write-Log "UNLOCKED for $minutes min  $($e.path)  ($why)"
    } else { Write-Log "UNLOCKED  $($e.path)  ($why)" }
}

function Expand-Paths($paths) {
    $out = New-Object 'Collections.Generic.List[string]'
    $skip = New-Object 'Collections.Generic.HashSet[string]' ([StringComparer]::OrdinalIgnoreCase)
    foreach ($s in $skipDirs) { [void]$skip.Add($s) }
    foreach ($p in @($paths)) {
        if (Test-Path -LiteralPath $p -PathType Container) {
            $st = New-Object 'Collections.Generic.Stack[string]'
            $st.Push((Get-Item -LiteralPath $p -Force).FullName)
            while ($st.Count -gt 0) {
                $cur = $st.Pop()
                try { foreach ($f in [IO.Directory]::GetFiles($cur)) { $out.Add($f) } } catch {}
                try {
                    foreach ($d in [IO.Directory]::GetDirectories($cur)) {
                        $nm = [IO.Path]::GetFileName($d)
                        if (-not $skip.Contains($nm) -and -not (Is-Link $d)) { $st.Push($d) }
                    }
                } catch {}
            }
        } elseif (Test-Path -LiteralPath $p -PathType Leaf) { $out.Add((Get-Item -LiteralPath $p -Force).FullName) }
        else { Write-Log "REFUSED  not found: $p" }
    }
    @($out)
}
function Match-Keys($table, $paths) {
    $r = @()
    foreach ($p in @($paths)) { $kp = Key-Of $p; $r += @($table.Keys | Where-Object { $_ -eq $kp -or $_.StartsWith($kp.TrimEnd('\') + '\') }) }
    @($r | Select-Object -Unique)
}

# Any program may drop a request here, thousands if it likes. So: a little work per round, then back to guarding.
$MaxWaiting = 200; $MaxWaitingBytes = 64MB; $MaxAsk = 512KB; $MaxEdit = 4MB
$TooMany = 'refused: too many requests are waiting for an answer. Wait until some are answered, then ask again'
$flood = @{ n = 0; at = 0 }
function Cut-Line($s, $n) { $s = ("$s" -replace '[\x00-\x1f\x7f\x85\u2028\u2029]+', ' ').Trim(); if ($s.Length -gt $n) { $s.Substring(0, $n - 3) + '...' } else { $s } }
function Cut-Text($s, $n) { $s = "$s" -replace '[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]', ' '; if ($s.Length -gt $n) { $s.Substring(0, $n - 3) + '...' } else { $s } }
function Clean-Request($req) {   # who and why are only what the program says about itself: short, one shape, no tricks
    foreach ($f in 'by', 'name', 'lease_feature', 'section') { if ($null -ne $req.$f) { $req.$f = Cut-Line $req.$f 200 } }
    foreach ($f in 'why', 'note') { if ($null -ne $req.$f) { $req.$f = Cut-Text $req.$f 6000 } }
    foreach ($f in 'app', 'chat') { if ($null -ne $req.$f -and ($req.$f | ConvertTo-Json -Depth 4 -Compress).Length -gt 8000) { $req.$f = $null } }
    if (@($req.paths).Count -gt 5000) { $req.paths = @($req.paths | Select-Object -First 5000) }
}
$tellAway = $false; $toldAway = 0
$crowd = @{ n = 0; bytes = [long]0 }
function Count-Waiting { $crowd.n = 0; $crowd.bytes = [long]0; foreach ($p in $pending.Values) { if (-not $p.snooze_until) { $crowd.n++; $crowd.bytes += [long]$p.ask_size } } }
function Trim-Answers {   # the "too many" answers go first, so a flood can't push out a real one
    $over = $answers.Count - 200
    if ($over -gt 0) { foreach ($k in @($answers.Keys)) { if ($over -le 0) { break }; if ($answers[$k] -eq $TooMany) { $answers.Remove($k); $over-- } } }
    while ($answers.Count -gt 200) { $answers.RemoveAt(0) }
}
function Process-Inbox {
    $clock = [Diagnostics.Stopwatch]::StartNew(); $done = New-Object 'Collections.Generic.List[string]'; $changed = $false; $script:turnedAway = $false
    $script:moreWaits = $false; Count-Waiting
    foreach ($path in [IO.Directory]::EnumerateFiles($Inbox, '*.json')) {
        if ($done.Count -and $clock.ElapsedMilliseconds -gt 150) { $script:moreWaits = $true; break }
        $done.Add($path)
        try {
            $f = New-Object IO.FileInfo $path
            if (-not $f.Exists -or ($f.Attributes -band [IO.FileAttributes]::ReparsePoint)) { continue }
            if ($f.Length -ge $MaxEdit) { Note-Pipe 'bigask' "REFUSED  request too big: $($f.Name)"; continue }
            $req = Read-Json $path $null
            if ($req -isnot [pscustomobject]) { continue }
            if ("$($req.kind)" -ne 'propose_edit' -and $f.Length -ge $MaxAsk) { Note-Pipe 'bigask' "REFUSED  request too big: $($f.Name)"; if ("$($req.id)" -cmatch '\A[A-Za-z0-9_-]{1,64}\z' -and -not $pending.Contains("$($req.id)") -and -not $answers.Contains("$($req.id)")) { $answers["$($req.id)"] = 'refused: that request is too big'; $changed = $true }; continue }
            Clean-Request $req
            if ($req.kind -in 'ask_unlock', 'propose_lock', 'propose_edit', 'propose_section', 'seal', 'rewind', 'blackbox_restore', 'publish', 'broken', 'alerts') { $script:turnedAway = $false; Add-Request $req $f.Length; if ($script:turnedAway) { $script:tellAway = $true } else { $changed = $true } }
            elseif ($req.kind -eq 'seal_prompt') { Seal-PromptHook $req }
            elseif ($req.kind -eq 'skip_list') { Change-NoLock @($req.add) @($req.remove) $(if ($req.by) { "$($req.by)" } else { 'asked for by a program' }) $true }
            elseif ($req.kind -eq 'license') { Write-Log 'REFUSED  Pro activation needs Windows Admin approval' }
            elseif ($req.kind -eq 'notice') { if (Add-Notice $req) { $changed = $true } }
            elseif ($req.kind -eq 'note_event') { Note-AI $req }
            elseif ($req.watch) {
                foreach ($wp in @($req.paths | Where-Object { Is-ProjectRequestPath $_ })) {
                    foreach ($p in Expand-Paths @($wp)) { if (Add-Watch $p) { $changed = $true } }
                }
            } else {
                # anyone can write to the inbox, so a plain "lock this" is only an offer: The user still presses Num +
                $req | Add-Member -Force kind 'propose_lock'
                if (-not $req.id) { $req | Add-Member -Force id ([guid]::NewGuid().ToString('N').Substring(0, 10)) }
                if (-not $req.why) { $req | Add-Member -Force why "$($req.note)" }
                $script:turnedAway = $false; Add-Request $req $f.Length; if ($script:turnedAway) { $script:tellAway = $true } else { $changed = $true }
            }
        } catch { Note-Pipe 'badask' "ERROR  request: $($_.Exception.Message)" }
    }
    if (Send-SkipNotice) { $changed = $true }
    $now = [Environment]::TickCount   # "too many" answers are written together, every second or two
    if ($script:tellAway -and [Math]::Abs($now - $script:toldAway) -gt 1500) { $script:toldAway = $now; $changed = $true }
    if ($changed) { $script:tellAway = $false; Trim-Answers; Save-State }
    foreach ($path in $done) { try { [IO.File]::Delete($path) } catch { Remove-Item -LiteralPath $path -Force -ErrorAction SilentlyContinue } }   # done: tells the AI its request is handled
}

# ---------- watched files (e.g. AI instruction files): changes allowed, every version kept ----------
$PromptDir = Join-Path $Secret 'prompts'
New-Item -ItemType Directory -Force $PromptDir | Out-Null
$PromptIdxF = Join-Path $PromptDir 'index.json'
$PromptSealF = Join-Path $PromptDir 'sealed.jsonl'
$promptIdx = Get-Map (Read-Json $PromptIdxF $null)

function Get-UserHomes {
    if ($Test) { return $(if ($env:AICL_USER_HOME) { @($env:AICL_USER_HOME) } else { @() }) }
    $homes = @()
    foreach ($sid in $users) {
        try {
            $p = (Get-ItemProperty -LiteralPath "HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion\ProfileList\$sid" -ErrorAction SilentlyContinue).ProfileImagePath
            if ($p -and (Test-Path -LiteralPath $p)) { $homes += $p }
        } catch {}
    }
    @($homes | Select-Object -Unique)
}
function Extract-UserText($line) {
    try { $m = $line | ConvertFrom-Json } catch { return '' }
    if (-not $m) { return '' }
    if ($m.type -eq 'user' -and $m.message) {
        $c = $m.message.content
        if ($c -is [string]) { if (-not $c.TrimStart().StartsWith('<')) { return $c.Trim() }; return '' }
        if ($c -is [System.Collections.IEnumerable]) {
            $parts = @(); foreach ($x in $c) { if ($x -and $x.type -eq 'text' -and $x.text) { $parts += "$($x.text)" } }
            $t = ($parts -join ' ').Trim()
            if ($t -and -not $t.StartsWith('<')) { return $t }
        }
    }
    if ($m.type -eq 'event_msg' -and $m.payload -and $m.payload.type -eq 'user_message' -and $m.payload.message) {
        return "$($m.payload.message)".Trim()
    }
    return ''
}
function Test-ReviewerOn {
    $f = Join-Path $Secret 'referee.json'
    $t = try { if (Test-Path -LiteralPath $f) { (Get-Item -LiteralPath $f -Force).LastWriteTimeUtc.Ticks } else { 0 } } catch { 0 }
    if ($t -ne $script:reviewerStamp) { $script:reviewerStamp = $t; $script:reviewerOn = [bool]($t -and (Read-Json $f $null).enabled) }
    [bool]$script:reviewerOn
}
function Clear-Prompts {   # reviewer off: keep nothing the user typed
    foreach ($f in $PromptSealF, $PromptIdxF) { if (Test-Path -LiteralPath $f) { Remove-Item -LiteralPath $f -Force -ErrorAction SilentlyContinue } }
    $promptIdx.Clear()
}
function Seal-PromptHook($req) {
    if (-not (Test-ReviewerOn)) { return }
    $txt = "$($req.text)".Trim()
    if (-not $txt) { return }
    $row = ([ordered]@{ sealed_at = [DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds() / 1000.0; family = "$($req.family)"; source = 'hook'; session = "$($req.session)"; text = $txt.Substring(0, [math]::Min(1500, $txt.Length)) } | ConvertTo-Json -Compress)
    [IO.File]::AppendAllText($PromptSealF, "$row`r`n", (New-Object Text.UTF8Encoding($false)))
}
function Check-Prompts {
    if (-not (Test-ReviewerOn)) { Clear-Prompts; return }
    $nowUtc = [DateTime]::UtcNow; $dirty = $false
    foreach ($h in Get-UserHomes) {
        $cRoot = Join-Path $h '.claude\projects'
        $xRoot = Join-Path $h (Join-Path '.codex\sessions' ($nowUtc.ToLocalTime().ToString('yyyy\MM\dd')))
        if (-not (Test-Path -LiteralPath $xRoot)) { $xRoot = Join-Path $h '.codex\sessions' }
        $scan = @()
        if (Test-Path -LiteralPath $cRoot) {
            foreach ($sub in @(Get-Item -LiteralPath $cRoot -ErrorAction SilentlyContinue) + @(Get-ChildItem -LiteralPath $cRoot -Directory -ErrorAction SilentlyContinue | Where-Object { ($nowUtc - $_.LastWriteTimeUtc).TotalMinutes -lt 20 })) {
                foreach ($f in Get-ChildItem -LiteralPath $sub.FullName -Filter *.jsonl -File -ErrorAction SilentlyContinue) {
                    if (($nowUtc - $f.LastWriteTimeUtc).TotalSeconds -le 600) { $scan += , @('claude', $f) }
                }
            }
        }
        if (Test-Path -LiteralPath $xRoot) {
            foreach ($f in Get-ChildItem -LiteralPath $xRoot -Recurse -Filter *.jsonl -File -ErrorAction SilentlyContinue) {
                if (($nowUtc - $f.LastWriteTimeUtc).TotalSeconds -le 600) { $scan += , @('codex', $f) }
            }
        }
        foreach ($item in $scan) {
            $fam = $item[0]; $f = $item[1]
            if ($true) {
                $k = Key-Of $f.FullName
                $prev = $promptIdx[$k]
                $fs = [IO.File]::Open($f.FullName, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]'ReadWrite,Delete')
                try {
                    $len = [int]$fs.Length
                    $oldOff = if ($prev -and $prev.offset) { [int]$prev.offset } else { 0 }
                    $tainted = if ($prev -and $prev.tainted) { $true } else { $false }
                    if ($oldOff -gt 0) {
                        if ($len -lt $oldOff) {
                            if (-not $tainted) { Note-Event "TAMPER  chat transcript truncated: $($f.FullName)" "Chat transcript tampered: $($f.Name)" }
                            $tainted = $true; $oldOff = 0; $dirty = $true
                        } else {
                            $chkLen = [math]::Min($oldOff, 65536)
                            $chkBuf = New-Object byte[] $chkLen
                            [void]$fs.Read($chkBuf, 0, $chkLen)
                            if ((Get-Sha $chkBuf) -ne $prev.head_sha) {
                                if (-not $tainted) { Note-Event "TAMPER  chat transcript rewritten: $($f.FullName)" "Chat transcript tampered: $($f.Name)" }
                                $tainted = $true; $dirty = $true
                            }
                        }
                    }
                    if ($len -gt $oldOff) {
                        # First time seeing an older huge log: only scan the last 64 KB so startup stays instant
                        $readFrom = if ($oldOff -eq 0 -and $len -gt 65536) { $len - 65536 } else { $oldOff }
                        $fs.Position = $readFrom
                        $newBuf = New-Object byte[] ($len - $readFrom)
                        [void]$fs.Read($newBuf, 0, $newBuf.Length)
                        $chunk = [Text.Encoding]::UTF8.GetString($newBuf)
                        $nlAt = $chunk.LastIndexOf("`n")
                        if ($nlAt -ge 0) {
                            $doneBytes = [Text.Encoding]::UTF8.GetByteCount($chunk.Substring(0, $nlAt + 1))
                            $newOff = $readFrom + $doneBytes
                            foreach ($ln in $chunk.Substring(0, $nlAt).Split("`n")) {
                                $ut = Extract-UserText $ln.Trim()
                                if ($ut) {
                                    $row = ([ordered]@{ sealed_at = [DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds() / 1000.0; family = $fam; source = 'transcript'; file = $f.FullName; text = $ut.Substring(0, [math]::Min(1500, $ut.Length)) } | ConvertTo-Json -Compress)
                                    [IO.File]::AppendAllText($PromptSealF, "$row`r`n", (New-Object Text.UTF8Encoding($false)))
                                }
                            }
                            $fs.Position = 0
                            $hLen = [math]::Min($newOff, 65536)
                            $hBuf = New-Object byte[] $hLen
                            [void]$fs.Read($hBuf, 0, $hLen)
                            $promptIdx[$k] = [pscustomobject]@{ offset = $newOff; head_sha = (Get-Sha $hBuf); family = $fam; tainted = $tainted }
                            $dirty = $true
                        }
                    } elseif ($prev -and $prev.tainted -ne $tainted) {
                        $promptIdx[$k] = [pscustomobject]@{ offset = $oldOff; head_sha = $prev.head_sha; family = $fam; tainted = $tainted }
                        $dirty = $true
                    }
                } finally { $fs.Dispose() }
            }
        }
    }
    if ($dirty) { Write-JsonFile $PromptIdxF ([pscustomobject]$promptIdx) }
}
function Add-Watch($p) {
    $k = Key-Of $p
    if ($watch.ContainsKey($k) -or $k.StartsWith((Key-Of $Root)) -or (Is-Link $p)) { return $false }
    $e = [pscustomobject]@{ path = (Get-Item -LiteralPath $p -Force).FullName; sha256 = ''; chain = (Get-LinkChain $p); real = '' }
    $hold = Hold-Locked $e
    try { $b = $hold.Read() } finally { $hold.Dispose() }
    $h = Get-Sha $b
    [IO.File]::WriteAllBytes((Join-Path $Secret "watch\$h.bin"), $b)
    $e.sha256 = $h; $watch[$k] = $e
    Write-Log "WATCHING  $p (changes allowed, every version kept)"
    return $true
}
function Check-Watch {
    $changed = $false
    foreach ($k in @($watch.Keys)) {
        $e = $watch[$k]
        try {
            if (-not (Test-Path -LiteralPath $e.path) -or (Is-Link $e.path)) { continue }
            $fi = Get-Item -LiteralPath $e.path -Force
            $sig = "$($fi.LastWriteTimeUtc.Ticks)|$($fi.Length)"
            if ($stamp["w$k"] -eq $sig) { continue }
            $stamp["w$k"] = $sig
            $hold = Hold-Locked $e   # the version before ends up where any program can read it, so it must be this very file
            try { $b = $hold.Read() } finally { $hold.Dispose() }
            $h = Get-Sha $b
            if ($h -eq $e.sha256) { continue }
            $prev = Join-Path $Secret "watch\$($e.sha256).bin"
            $name = "$((Get-Date).ToString('yyyyMMdd-HHmmss'))_before_$([IO.Path]::GetFileName($e.path))"
            if (Test-Path -LiteralPath $prev) { Copy-Item -LiteralPath $prev (Join-Path $History $name) -Force }
            [IO.File]::WriteAllBytes((Join-Path $Secret "watch\$h.bin"), $b)
            $e.sha256 = $h; $changed = $true
            Note-Event "CHANGED (watched)  $($e.path); the version before is saved as history\$name" "Watched file changed: $([IO.Path]::GetFileName($e.path))"
        } catch {}
    }
    if ($changed) { Save-State }
}

# ---------- putting locked files back ----------
function Restore-One($k) {
    $e = $locks[$k]; $p = $e.path
    if ((Get-LinkChain $p) -ne $e.chain) { Note-Event "TAMPER  the folders around $p were swapped for links; refusing to write there" "Tamper attempt around $([IO.Path]::GetFileName($p))"; return }
    $orig = [IO.File]::ReadAllBytes((Join-Path $Vault "$($e.sha256).bin"))
    $note = 'deleted'
    $hold = Hold-Locked $e -make -fresh
    try {
    $p = $hold.Path
    if (-not $hold.Created) {
        $cur = $hold.Read()
        if ((Get-Sha $cur) -eq $e.sha256) { return }
        $name = "$((Get-Date).ToString('yyyyMMdd-HHmmss'))_$([IO.Path]::GetFileName($p))"
        [IO.File]::WriteAllBytes((Join-Path $Caught $name), $cur)
        $note = "changed; their version saved as caught\$name"
    }
    if ($Test) { foreach ($sid in $users) { & (Join-Path ([Environment]::SystemDirectory) 'icacls.exe') "$p" /remove:d "*$sid" /q 2>$null | Out-Null } }
    [IO.File]::WriteAllBytes($p, $orig)
    Set-Deny $p
    } finally { $hold.Dispose() }
    Note-Event "CAUGHT  $p was $note; put back" "Blocked a change to $([IO.Path]::GetFileName($p))"
}
function Check-All($full) {
    foreach ($k in @($locks.Keys)) {
        $e = $locks[$k]
        try {
            if (-not (Test-Path -LiteralPath $e.path)) { Restore-One $k; continue }
            $fi = Get-Item -LiteralPath $e.path -Force
            $sig = "$($fi.LastWriteTimeUtc.Ticks)|$($fi.Length)"
            if ($full -or $stamp[$k] -ne $sig) {
                if ((Get-Sha ([IO.File]::ReadAllBytes($e.path))) -ne $e.sha256) { Restore-One $k }
                elseif ($full -and -not (Has-Deny $e.path)) { $hold = Hold-Locked $e; try { Set-Deny $hold.Path } finally { $hold.Dispose() }; Note-Event "TAMPER  lock removed from $($e.path); put back" "Lock removed from $([IO.Path]::GetFileName($e.path)); put back" }
                $fi = Get-Item -LiteralPath $e.path -Force
                $stamp[$k] = "$($fi.LastWriteTimeUtc.Ticks)|$($fi.Length)"
            }
        } catch { Write-Log "ERROR  $($e.path): $($_.Exception.Message)" }
    }
}
function Check-Temp {
    $now = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds(); $changed = $false
    $idleSec = if ($Test -and $env:AICL_IDLE_SEC) { [int]$env:AICL_IDLE_SEC } else { 900 }
    foreach ($k in @($temp.Keys)) {
        $e = $temp[$k]
        $curTicks = try { if (Test-Path -LiteralPath $e.path) { (Get-Item -LiteralPath $e.path -Force).LastWriteTimeUtc.Ticks } else { 0 } } catch { 0 }
        if ($curTicks -and $e.last_write_ticks -and $curTicks -ne $e.last_write_ticks) {
            $e | Add-Member -Force last_write_ticks $curTicks
            if ($e.last_active) { $e | Add-Member -Force last_active $now }
        }
        $idleHit = ($idleSec -gt 0 -and $e.last_active -and ($now - [long]$e.last_active) -ge $idleSec)
        if (($e.relock_at -le $now -or $idleHit) -and (-not $e.retry_at -or $e.retry_at -le $now)) {
            $relocked = $false
            if (Test-Path -LiteralPath $e.path) {
                try {
                    if (Lock-One $e.path $e.by $e.note $true) {
                        $temp.Remove($k)
                        $relocked = $true
                        if ($e.chat) { $locks[(Key-Of $e.path)] | Add-Member -Force chat $e.chat }
                        if ($e.human_only) { $locks[(Key-Of $e.path)] | Add-Member -Force human_only $true }
                        if ($idleHit -and $e.relock_at -gt $now) {
                            Write-Log "RELOCKED (idle)  $($e.path) (no edits for $idleSec sec)"
                        } else {
                            Write-Log "RELOCKED  $($e.path) (time was up; keeps the changes made while open)"
                        }
                    }
                } catch {}
            }
            if (-not $relocked) {
                if (-not $e.retry_at) { Write-Log "WAITING TO RELOCK  $($e.path); will retry" }
                $e | Add-Member -Force retry_at ($now + 30)
            }
            $changed = $true
        }
    }
    foreach ($id in @($pending.Keys)) {   # unanswered requests expire after 30 minutes
        $life = switch ($pending[$id].kind) { 'propose_lock' { 93600 } 'propose_section' { 93600 } 'broken' { 7200 } 'seal' { 3600 } 'rewind' { 3600 } 'blackbox_restore' { 3600 } default { 1800 } }   # lock offers wait up to 26 h ("Not now" -> tomorrow)
        if ($pending[$id].snooze_until -and $now -lt $pending[$id].snooze_until) { continue }
        if ($now - $pending[$id].created -gt $life) { Write-Trail $pending[$id] 'expired' 'Request timed out with no answer'; $pending.Remove($id); $answers[$id] = 'expired (no answer)'; $changed = $true }
    }
    if ($changed) { Save-State }
}

function Resume-BlackBoxRestore {
    $jp = Join-Path $BlackBoxDir 'restore_journal.json'
    if (-not (Test-Path -LiteralPath $jp)) { return 0 }
    $j = Read-Json $jp $null
    if (-not $j -or $j.done -or -not $j.project_root -or -not $j.items) { return 0 }
    $projRoot = [IO.Path]::GetFullPath("$($j.project_root)")
    $rk = (Key-Of $projRoot).TrimEnd('\') + '\'
    $doneSet = New-Object 'Collections.Generic.HashSet[string]' ([StringComparer]::OrdinalIgnoreCase)
    foreach ($c in @($j.completed)) { if ($c) { [void]$doneSet.Add("$c") } }
    $skipped = New-Object 'Collections.Generic.List[string]'
    foreach ($sk in @($j.skipped_bad_hash)) { if ($sk) { $skipped.Add("$sk") } }
    $restored = 0
    foreach ($pr in $j.items.PSObject.Properties) {
        $rel = "$($pr.Name)"; $sha = "$($pr.Value)"
        if ($doneSet.Contains($rel)) { continue }
        $dest = [IO.Path]::GetFullPath((Join-Path $projRoot $rel))
        if (-not (Test-Inside $projRoot $dest)) { $skipped.Add($rel); Note-Event "TAMPER  $rel in $projRoot now leads somewhere else; not put back" "A folder in $([IO.Path]::GetFileName($projRoot)) was swapped for a link"; continue }
        $vf = Join-Path $Vault "$sha.bin"
        if (-not (Test-Path -LiteralPath $vf)) { $skipped.Add($rel); continue }
        $bytes = [IO.File]::ReadAllBytes($vf)
        if ((Get-Sha $bytes) -ne $sha) { $skipped.Add($rel); continue }
        try {
            $hold = Hold-File $dest -make -fresh
            try { [IO.File]::WriteAllBytes($hold.Path, $bytes) } finally { $hold.Dispose() }
        } catch { $skipped.Add($rel); Write-Log "NOT PUT BACK  $dest ($($_.Exception.Message))"; continue }
        [void]$doneSet.Add($rel); $restored++
        if (($restored % 25) -eq 0) {
            $j | Add-Member -Force completed @($doneSet)
            $j | Add-Member -Force skipped_bad_hash @($skipped)
            Write-JsonFile $jp $j
        }
    }
    $j | Add-Member -Force completed @($doneSet)
    $j | Add-Member -Force skipped_bad_hash @($skipped)
    $j | Add-Member -Force done $true
    $j | Add-Member -Force finished_at (Now)
    Write-JsonFile $jp $j
    if ($restored -gt 0) { Note-Event "RESTORED  $restored file(s) in $projRoot from Saved Copies (Black Box)" $null }
    return $restored
}

function Do-BlackBoxRestore($p) {
    $projRoot = @($p.paths)[0]
    if (-not $projRoot) { return 'refused: missing project path' }
    $projRoot = [IO.Path]::GetFullPath("$projRoot")
    $sha1 = [Security.Cryptography.SHA1]::Create()
    $pidHex = (-join ($sha1.ComputeHash([Text.Encoding]::UTF8.GetBytes((Key-Of $projRoot).TrimEnd('\'))) | ForEach-Object { $_.ToString('x2') })).Substring(0, 12)
    $mf = Join-Path $BlackBoxDir "$pidHex.json"
    $man = Read-Json $mf $null
    if (-not $man -or -not $man.deleted) { return 'no deleted files to bring back' }
    $items = [ordered]@{}
    $bad = @()
    foreach ($pr in $man.deleted.PSObject.Properties) {
        $sha = "$($pr.Value.sha)"
        $vf = Join-Path $Vault "$sha.bin"
        if ($sha -and (Test-Path -LiteralPath $vf) -and ((Get-Sha ([IO.File]::ReadAllBytes($vf))) -eq $sha)) {
            $items[$pr.Name] = $sha
        } else { $bad += $pr.Name }
    }
    if ($items.Count -eq 0) { return 'no verified saved copies found' }
    $jp = Join-Path $BlackBoxDir 'restore_journal.json'
    Write-JsonFile $jp ([pscustomobject]@{
        id = (Get-Date).ToString('yyyyMMdd-HHmmss')
        project_root = $projRoot
        started_at = (Now)
        items = [pscustomobject]$items
        completed = @()
        skipped_bad_hash = $bad
        done = $false
    })
    $n = Resume-BlackBoxRestore
    return "restored $n file(s)"
}

# ---------- Private Windows pipe (privileged actions require an elevated Admin caller; zero PIN needed) ----------
function Handle($req) {
    switch ($req.action) {
        'ping' { return @{ ok = $true; msg = 'Guard ON'; approver = $script:clientElevated; who = $script:clientWho } }
        'approve' {
            if (-not $script:clientElevated) { return @{ ok = $false; msg = 'Only the Windows Admin approval popup can approve requests.' } }
            $p = $pending["$($req.id)"]
            # Older simulated tests omit the token. This exception is limited to explicitly trusted test guards.
            $testShortcut = $Test -and $env:AICL_TRUST_ALL -eq '1' -and -not $req.approval_token
            if (-not $p -or (-not $testShortcut -and (-not $p.approval_token -or $req.approval_token -cne $p.approval_token))) {
                return @{ ok = $false; msg = "That request changed or was already answered. Open the current request." }
            }
            $res = Answer-Pending "$($req.id)" "$($req.choice)" $req.minutes "$($req.reason)" $req.checked_paths $req.per_file_modes "$($req.lease_feature)"
            return @{ ok = $true; msg = $res }
        }
        'set_approver_cfg' {
            if (-not $script:clientElevated) { return @{ ok = $false; msg = 'Needs Windows Admin approval.' } }
            $af = Join-Path $Secret 'approver.json'
            $cur = Get-Map (Read-Json $af $null)
            foreach ($k in 'quiet_autopilot', 'high_stakes_only', 'wait_short_reset') {
                if ($null -ne $req.$k) { $cur[$k] = [bool]$req.$k }
            }
            Write-JsonFile $af ([pscustomobject]$cur)
            return @{ ok = $true; msg = 'Saved.' }
        }
        'set_license' {
            if (-not $script:clientElevated) { return @{ ok = $false; msg = 'Needs Windows Admin approval.' } }
            $ok = Save-License $req.license $true
            return @{ ok = $ok; msg = $(if ($ok) { 'Saved.' } else { 'That code could not be saved.' }) }
        }
        'set_human_only' {
            if (-not $script:clientElevated) { return @{ ok = $false; msg = 'Needs Windows Admin approval.' } }
            $ks = Match-Keys $locks $req.paths
            $flag = [bool]$req.human_only
            foreach ($k in $ks) { $locks[$k] | Add-Member -Force human_only $flag }
            Save-State
            return @{ ok = $true; msg = $(if ($flag) { "Marked $(@($ks).Count) file(s) Human Approval Only." } else { "Removed Human-Only flag on $(@($ks).Count) file(s)." }) }
        }
        'relock' {
            $ks = if ($req.all) { @($temp.Keys) } else { Match-Keys $temp $req.paths }
            foreach ($k in $ks) {
                $e = $temp[$k]; $temp.Remove($k)
                if (Test-Path -LiteralPath $e.path) {
                    if (Lock-One $e.path $e.by $e.note $true) {
                        $temp.Remove($k)
                        $relocked = $true
                        if ($e.chat) { $locks[(Key-Of $e.path)] | Add-Member -Force chat $e.chat }
                        if ($e.human_only) { $locks[(Key-Of $e.path)] | Add-Member -Force human_only $true }
                    }
                }
            }
            Save-State; return @{ ok = $true; msg = "Relocked $(@($ks).Count) file(s)." }
        }
        'unlock' {
            if (-not $script:clientElevated) { return @{ ok = $false; msg = 'Only an elevated Windows Admin process can unlock files.' } }
            $ks = if ($req.all) { @($locks.Keys) } else { Match-Keys $locks $req.paths }
            $m = [int]$req.minutes
            foreach ($k in $ks) { Unlock-Key $k $m 'The user (Admin)' }
            $want = @($req.paths | ForEach-Object { Key-Of $_ })
            foreach ($sk in @($sections.Keys)) {
                if ($req.all -or $want -contains (Key-Of $sections[$sk].path) -or ($req.section -and $sk -like "*|$("$($req.section)".ToLower())")) { Write-Log "UNLOCKED SECTION  '$($sections[$sk].name)' in $($sections[$sk].path)"; $sections.Remove($sk) }
            }
            Save-State
            $when = if ($m -gt 0) { "for $m min" } else { 'until you lock them again' }
            return @{ ok = $true; msg = "Unlocked $(@($ks).Count) file(s) $when." }
        }
        'set_alerts' {
            if (-not $script:clientElevated) { return @{ ok = $false; msg = 'Needs Windows Admin approval.' } }
            $script:alerts = [pscustomobject]@{ topic = "$($req.topic)" }
            Save-State; Write-Log ("ALERTS  " + $(if ($req.topic) { 'phone alerts ON' } else { 'phone alerts OFF' }))
            if ($req.topic) { Send-Alert 'Phone alerts are on.' }
            return @{ ok = $true; msg = 'Saved.' }
        }
        'unwatch' {
            if (-not $script:clientElevated) { return @{ ok = $false; msg = 'Needs Windows Admin approval.' } }
            $ks = Match-Keys $watch $req.paths; foreach ($k in $ks) { $watch.Remove($k); Write-Log "UNWATCHED  $k" }
            Save-State; return @{ ok = $true; msg = "Stopped watching $(@($ks).Count) file(s)." }
        }
        'undo_edit' {
            if (-not $script:clientElevated) { return @{ ok = $false; msg = 'Only the approval popup can undo.' } }
            return @{ ok = $true; msg = (Undo-Edit "$($req.path)") }
        }
        'court' {
            if (-not $script:clientElevated) { return @{ ok = $false; msg = 'Only the approval popup writes the referee log.' } }
            Add-Content -LiteralPath (Join-Path $Public 'court.log') -Value "$(Now) · $($req.line)" -Encoding UTF8
            return @{ ok = $true; msg = 'noted' }
        }
        'trail' {
            if (-not $script:clientElevated) { return @{ ok = $false; msg = 'Only the approval popup writes the request trail.' } }
            if ($req.entry) {
                $line = ($req.entry | ConvertTo-Json -Compress)
                [IO.File]::AppendAllText($TrailF, "$line`r`n", (New-Object Text.UTF8Encoding($false)))
            }
            return @{ ok = $true; msg = 'noted' }
        }
        default { return @{ ok = $false; msg = 'Unknown request.' } }
    }
}
# ---------- the private line ----------
# Several programs can be on the line at once and none of them can hold up the guard: each one is looked at for a moment per
# round, gets a few seconds to say what it wants, and is cut off when it stays silent, never stops talking or never hangs up.
$PipeLines = 6; $PipeSec = 3000; $PipeMax = 4MB; $PipeMaxPlain = 256KB   # plain: a program without admin rights
function New-PipeServer([bool]$first) {
    $sec = New-Object IO.Pipes.PipeSecurity
    $sec.AddAccessRule((New-Object IO.Pipes.PipeAccessRule((New-Object Security.Principal.SecurityIdentifier('S-1-5-2')), 'FullControl', 'Deny')))
    $sec.AddAccessRule((New-Object IO.Pipes.PipeAccessRule((New-Object Security.Principal.SecurityIdentifier('S-1-5-18')), 'FullControl', 'Allow')))
    $sec.AddAccessRule((New-Object IO.Pipes.PipeAccessRule((New-Object Security.Principal.SecurityIdentifier('S-1-5-32-545')), 'ReadWrite', 'Allow')))
    foreach ($sid in $users) { $sec.AddAccessRule((New-Object IO.Pipes.PipeAccessRule((New-Object Security.Principal.SecurityIdentifier($sid)), 'ReadWrite', 'Allow'))) }
    if ($Test) { $sec.AddAccessRule((New-Object IO.Pipes.PipeAccessRule([Security.Principal.WindowsIdentity]::GetCurrent().User, 'FullControl', 'Allow'))) }   # the test guard runs as the user, not as Windows
    [AiclPipe]::Create($PipeName, $sec.GetSecurityDescriptorBinaryForm(), $first, $PipeLines)
}
$lines = @(1..$PipeLines | ForEach-Object { @{ pipe = $null; step = 'off'; io = $null; clock = $null; buf = $null; got = $null } })
$pipeNote = @{}
function Note-Pipe($what, $m) {   # at most one line a minute of each sort, so a misbehaving program can't fill the log
    $now = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds()
    if ($pipeNote[$what] -and $now - $pipeNote[$what] -lt 60) { return }
    $pipeNote[$what] = $now; Write-Log $m
}
function Open-Line($l) {
    if (-not $l.pipe) {
        try { $l.pipe = New-PipeServer (-not @($lines | Where-Object { $_.pipe }).Count) }
        catch { $l.step = 'off'; Note-Pipe 'taken' "ERROR  the guard's private line could not be opened (another program may be using its name): $($_.Exception.GetBaseException().Message)"; return }
    }
    $l.io = $l.pipe.BeginWaitForConnection($null, $null); $l.step = 'wait'; $l.buf = $null; $l.got = $null
}
function Reset-Line($l, [bool]$cut) {
    try { if ($cut) { throw 'cut' }; $l.pipe.Disconnect(); Open-Line $l }
    catch {
        $old = $l.pipe; $l.pipe = $null; $l.step = 'off'
        try { if ($old) { $old.Dispose() } } catch {}
        Open-Line $l
    }
}
function Step-Line($l, [bool]$full) {
    $patience = if ($full) { 500 } else { $PipeSec }   # all lines taken: the slow ones go sooner
    $look = 0
    if ($l.step -eq 'off') { Open-Line $l; return }
    if ($l.step -eq 'wait') {
        if (-not $l.io.IsCompleted) { return }
        $l.pipe.EndWaitForConnection($l.io)
        $l.clock = [Diagnostics.Stopwatch]::StartNew(); $l.buf = New-Object IO.MemoryStream; $l.got = New-Object byte[] 65536
        $l.io = $l.pipe.ReadAsync($l.got, 0, $l.got.Length); $l.step = 'read'; $look = 40
    }
    if ($l.step -eq 'read') {
        while ($true) {
            if (-not $l.io.IsCompleted -and $look) { [void]$l.io.Wait($look) }
            if (-not $l.io.IsCompleted) { if ($l.clock.ElapsedMilliseconds -gt $patience) { Note-Pipe 'silent' 'REFUSED  a program called the guard and never finished asking'; Reset-Line $l $true }; return }
            $n = $l.io.Result
            if ($n -le 0) { Reset-Line $l $false; return }
            $end = [Array]::IndexOf($l.got, [byte]10, 0, $n)
            $l.buf.Write($l.got, 0, $(if ($end -ge 0) { $end } else { $n }))
            if ($l.buf.Length -gt $PipeMax) { Note-Pipe 'big' 'REFUSED  a program sent the guard far too much'; Reset-Line $l $true; return }
            if ($end -ge 0) { break }
            $look = 40; $l.io = $l.pipe.ReadAsync($l.got, 0, $l.got.Length)
        }
        # Is the program on the other end running with admin rights (the approval popup)? (Windows only answers this AFTER we've read from the pipe)
        $script:clientElevated = $false; $script:clientWho = ''
        try {
            $l.pipe.RunAsClient([IO.Pipes.PipeStreamImpersonationWorker]{
                $id = [Security.Principal.WindowsIdentity]::GetCurrent()
                $script:clientWho = $id.Name
                $script:clientElevated = ([Security.Principal.WindowsPrincipal]$id).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
            })
        } catch { Note-Pipe 'who' "ERROR  pipe caller check: $($_.Exception.Message)" }
        if ($Test -and $env:AICL_TRUST_ALL -eq '1') { $script:clientElevated = $true }
        $reply = if (-not $script:clientElevated -and $l.buf.Length -gt $PipeMaxPlain) { @{ ok = $false; msg = 'That request is too big.' } }
                 else { try { Handle ([Text.Encoding]::UTF8.GetString($l.buf.ToArray()) | ConvertFrom-Json) } catch { @{ ok = $false; msg = "Bad request: $($_.Exception.Message)" } } }
        $out = [Text.Encoding]::UTF8.GetBytes((($reply | ConvertTo-Json -Compress) + "`n"))
        $l.buf = $null; $l.clock.Restart(); $l.io = $l.pipe.WriteAsync($out, 0, $out.Length); $l.step = 'answer'; $look = 40
    }
    if ($l.step -eq 'answer') {
        if (-not $l.io.IsCompleted -and $look) { [void]$l.io.Wait($look) }
        if ($l.io.IsCompleted) { $l.io = $l.pipe.ReadAsync($l.got, 0, 1); $l.step = 'bye' }
        elseif ($l.clock.ElapsedMilliseconds -gt $patience) { Reset-Line $l $true; return } else { return }
    }
    if ($l.step -eq 'bye') {   # it hangs up once it has read the answer
        if (-not $l.io.IsCompleted -and $look) { try { [void]$l.io.Wait($look) } catch {} }
        if ($l.io.IsCompleted) { Reset-Line $l ([bool]$l.io.IsFaulted) } elseif ($l.clock.ElapsedMilliseconds -gt $patience) { Reset-Line $l $true }
    }
}
function Serve-Pipe {
    $full = -not @($lines | Where-Object { $_.step -in 'wait', 'off' }).Count
    foreach ($l in $lines) {
        try { Step-Line $l $full }
        catch { Note-Pipe 'error' "ERROR  pipe: $($_.Exception.GetBaseException().Message)"; try { Reset-Line $l $true } catch {} }
    }
}
foreach ($l in $lines) { try { Open-Line $l } catch { Note-Pipe 'error' "ERROR  pipe: $($_.Exception.GetBaseException().Message)" } }

foreach ($id in @($pending.Keys)) {
    if ($id -cnotmatch '\A[A-Za-z0-9_-]{1,64}\z') { $pending.Remove($id); continue }
    if (-not $pending[$id].approval_token) {
        Stamp-ApprovalToken $pending[$id]
    }
}
try { Move-OldSettings } catch { Write-Log "ERROR  moving old settings: $($_.Exception.Message)" }
if (-not $seriesBackfilled) { Add-OldRequests; $seriesBackfilled = $true; Save-State }
Write-Log "GUARD ON  watching $($locks.Count) locked file(s)"
try { Resume-BlackBoxRestore | Out-Null } catch { Write-Log "ERROR  blackbox resume: $($_.Exception.Message)" }
Write-JsonFile (Join-Path $Public 'status.json') ([pscustomobject]@{ t = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds(); files = $locks.Count; test = $Test; reviewer = (Test-ReviewerOn); version = $AppVersion; changed = @($programBad) })
Save-State
foreach ($k in @($locks.Keys)) { try { if (Test-Path -LiteralPath $locks[$k].path) { $hold = Hold-Locked $locks[$k]; try { Set-Deny $hold.Path } finally { $hold.Dispose() } } } catch {} }
. (Join-Path $PSScriptRoot 'live_watch.ps1')
# Are Lockout's own program files still the ones that were installed? Looked at every minute; a change is logged and shown to the user.
$programKnown = $null; $programAt = 0; $programBad = @(); $programStamp = 0
function Check-Program {
    $now = [Environment]::TickCount
    if ($programAt -and [Math]::Abs($now - $programAt) -lt $(if ($Test) { 1500 } else { 60000 })) { return }
    $script:programAt = $now
    if (-not (Test-Path -LiteralPath $ProgramList)) { return }
    $st = [IO.File]::GetLastWriteTimeUtc($ProgramList).Ticks
    if (-not $programKnown -or $st -ne $programStamp) {
        $h = @{}; foreach ($e in @((Read-Json $ProgramList $null).files)) { if ($e.n) { $h["$($e.n)".ToLowerInvariant()] = $e } }
        $script:programKnown = $h; $script:programStamp = $st
    }
    if (-not $programKnown.Count) { return }
    $bad = @(Test-ProgramFiles $programKnown | Select-Object -First 20)
    if (($bad -join '|') -cne (@($programBad) -join '|')) {
        if ($bad) { Write-Log "ALARM  Lockout's own program files changed: $($bad -join ', ')" } else { Write-Log "Lockout's program files are back to how they were installed" }
        $script:programBad = $bad
    }
}
$tick = 0
$lastHeartbeat = [DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds()
while ($true) {
    $tick++
    # Existing protection comes before optional inbox/pipe work. No approval
    # or live activity bookkeeping can postpone the initial recovery check.
    try { Check-All (($tick % 20) -eq 1) } catch { Write-Log "ERROR  check: $($_.Exception.Message)" }
    try { Check-Temp } catch {}
    try { Check-Sections } catch {}
    try { Check-Watch } catch {}
    try { Serve-Pipe } catch {}
    try { Process-Inbox } catch { Write-Log "ERROR  inbox: $($_.Exception.Message)" }
    if ($tick -eq 1 -or ($tick % 6) -eq 3) { try { Check-Prompts } catch {} }
    $nowHeartbeat = [DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds()
    if ($nowHeartbeat - $lastHeartbeat -ge 1000) {
        try {
            Write-JsonFile (Join-Path $Public 'status.json') ([pscustomobject]@{ t = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds(); files = $locks.Count; test = $Test; reviewer = (Test-ReviewerOn); version = $AppVersion; changed = @($programBad) })
            $lastHeartbeat = $nowHeartbeat
        } catch {}
    }
    try { Check-Program } catch { Note-Pipe 'program' "ERROR  checking the program files: $($_.Exception.Message)" }
    try { Update-LiveDisk } catch {}
    if ($env:AICL_STOPFILE -and (Test-Path $env:AICL_STOPFILE)) { break }
    Start-Sleep -Milliseconds $(if ($moreWaits) { 40 } else { 250 })   # a pile of requests: shorter naps, same checks every round
}
try { if ('AiclLiveWatch' -as [type]) { [AiclLiveWatch]::Stop() } } catch {}
Write-Log 'GUARD OFF'
