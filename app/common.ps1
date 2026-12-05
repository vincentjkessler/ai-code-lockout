# AI Code Lockout: shared pieces for guard, install and uninstall.
$ErrorActionPreference = 'Stop'
$Root     = if ($env:AICL_ROOT) { $env:AICL_ROOT } else { 'C:\ProgramData\AI-Code-Lockout' }
$Test     = $env:AICL_TEST -eq '1' -and $env:AICL_ROOT -and $env:AICL_PIPE -and [IO.Path]::GetFullPath($Root).TrimEnd('\') -ne 'C:\ProgramData\AI-Code-Lockout'
$App      = Join-Path $Root 'app'
$Secret   = Join-Path $Root 'secret'    # SYSTEM + elevated admins only
$Vault    = Join-Path $Secret 'vault'
$Public   = Join-Path $Root 'public'    # everyone can read, only SYSTEM/admins write
$Caught   = Join-Path $Public 'caught'
$History  = Join-Path $Public 'history' # earlier versions of watched files
$PipeName = if ($env:AICL_PIPE) { $env:AICL_PIPE } else { 'AICodeLockout' }
$Inbox    = Join-Path $Root 'inbox'     # anyone (any AI) may drop requests here; nothing locks/unlocks without approval
$StateF   = Join-Path $Secret 'state.json'
$LogF     = Join-Path $Public 'log.txt'
$TaskName = 'AI Code Lockout Guard'
$MinSec   = if ($Test -and $env:AICL_MIN_SEC) { [int]$env:AICL_MIN_SEC } else { 60 }   # seconds per minute (tests only shorten it)
# The user's account (and so every AI) may not write, delete, or change permissions/owner.
$DenyRights = if ($Test) { '(WD,AD,WEA,WA)' } else { '(WD,AD,WEA,WA,DE,WDAC,WO)' }

# Files people and tools write to all day. A folder lock or "save and lock" leaves them open; naming one directly still locks it.
# (same list as is_living in lockout_shell.py)
$LivingNames = '^((changelog|changes|history|release[-_ ]?notes|todo|to-do|notes|journal|worklog|devlog|status|progress|handoff|scratch|open-jobs.*|last-work|where-am-i)(\.(md|txt|rst|markdown))?|package-lock\.json|npm-shrinkwrap\.json|yarn\.lock|pnpm-lock\.yaml|bun\.lockb?|poetry\.lock|uv\.lock|cargo\.lock|composer\.lock|gemfile\.lock|go\.sum|next-env\.d\.ts|\.lockout-tests\.json|launch\.json|settings\.local\.json|\.ds_store|thumbs\.db|desktop\.ini)$'
$LivingExt   = '\.(log|tmp|temp|bak|swp|pid|lock|tsbuildinfo|sqlite3?|db|db-wal|db-shm|db-journal|sqlite-wal|sqlite-shm|pyc)$'
$LivingDirs  = '.claude','.cursor','.codex','.gemini','.vscode','.idea','_chats','logs','.lane','tmp','temp','coverage'
function Is-Living($path, $folder) {
    $name = [IO.Path]::GetFileName("$path")
    if ($name -match $LivingNames -or $name -match $LivingExt) { return $true }
    $r = "$folder".TrimEnd('\') + '\'
    if ($folder -and "$path".StartsWith($r, [StringComparison]::OrdinalIgnoreCase)) {
        foreach ($d in @([IO.Path]::GetDirectoryName("$path".Substring($r.Length)) -split '\\')) { if ($d -and $LivingDirs -contains $d) { return $true } }
    }
    return $false
}
function Now { (Get-Date).ToString('yyyy-MM-dd HH:mm:ss') }
function Write-Log($m) {   # always one line: text from an AI can't start a line of its own and look like the guard's
    $m = "$m" -replace '[\x00-\x1f\x7f\x85\u2028\u2029]+', ' '
    if ($m.Length -gt 20000) { $m = $m.Substring(0, 20000) + ' ...' }
    Add-Content -LiteralPath $LogF -Value "$(Now)  $m" -Encoding UTF8
}
function Key-Of($p) { [IO.Path]::GetFullPath($p).ToLowerInvariant() }
function Read-Json($f, $default) {
    try { if (Test-Path -LiteralPath $f) { return ([IO.File]::ReadAllText($f, [Text.Encoding]::UTF8) | ConvertFrom-Json) } } catch {}
    return $default
}
function Write-JsonFile($f, $obj) {
    $tmp = "$f.tmp"
    $json = ($obj | ConvertTo-Json -Depth 8)
    $enc = [Text.UTF8Encoding]::new($false)
    [IO.File]::WriteAllText($tmp, $json, $enc)
    $ok = $false
    for ($i = 0; $i -lt 8; $i++) {
        try {
            if ($script:CanSwap) {
                if (-not [AiclHold]::Swap($tmp, $f)) { throw 'busy' }
            } elseif (Test-Path -LiteralPath $f) {
                [IO.File]::Replace($tmp, $f, [NullString]::Value, $true)
            } else {
                [IO.File]::Move($tmp, $f)
            }
            $ok = $true
            break
        } catch {
            Start-Sleep -Milliseconds 40
        }
    }
    if (-not $ok) {
        try {
            [IO.File]::WriteAllText($f, $json, $enc)
            Remove-Item -LiteralPath $tmp -Force -ErrorAction SilentlyContinue
        } catch {}
    }
}
# The installer writes down what every program file looks like, where no AI can reach it. The guard compares them now and then.
$ProgramList = Join-Path $Secret 'program.json'
function Get-FileSha($path) {
    $s = [IO.File]::Open($path, 'Open', 'Read', 'ReadWrite, Delete')
    try { $h = [Security.Cryptography.SHA256]::Create(); [BitConverter]::ToString($h.ComputeHash($s)).Replace('-', '').ToLowerInvariant() } finally { $s.Dispose() }
}
function Get-ProgramFiles {
    $top = $App.TrimEnd('\').Length + 1
    foreach ($f in [IO.Directory]::EnumerateFiles($App, '*', 'AllDirectories')) {
        if ($f -notmatch '\.(pyc|aicl-old|log|tmp)$') { [pscustomobject]@{ name = $f.Substring($top); path = $f } }
    }
}
function Write-ProgramList {
    $list = @(Get-ProgramFiles | ForEach-Object { $i = New-Object IO.FileInfo $_.path; [pscustomobject]@{ n = $_.name; l = $i.Length; t = $i.LastWriteTimeUtc.Ticks; h = (Get-FileSha $_.path) } })
    Write-JsonFile $ProgramList ([pscustomobject]@{ files = $list })
}
function Test-ProgramFiles($known) {   # the names of program files that aren't what was installed
    $left = @{}; foreach ($k in $known.Keys) { $left[$k] = $true }; $bad = @()
    foreach ($f in Get-ProgramFiles) {
        $k = $f.name.ToLowerInvariant(); $left.Remove($k); $e = $known[$k]
        if (-not $e) { if ($k -match '\.(exe|dll|pyd|ps1|py|pyw|zip)$') { $bad += $f.name }; continue }
        try {
            $i = New-Object IO.FileInfo $f.path
            if ($i.Length -eq $e.l -and $i.LastWriteTimeUtc.Ticks -eq $e.t) { continue }
            if ((Get-FileSha $f.path) -ceq $e.h) { $e.t = $i.LastWriteTimeUtc.Ticks; continue }   # only the date moved
            $bad += $f.name
        } catch {}
    }
    @($bad) + @($left.Keys | ForEach-Object { "$_ (missing)" })
}
function Get-ProjectRoot($p, $rootsRaw) {
    if (-not $p) { return '_global' }
    try { $full = [IO.Path]::GetFullPath("$p") } catch { return '_global' }
    $dir = if (Test-Path -LiteralPath $full -PathType Container) { $full } else { [IO.Path]::GetDirectoryName($full) }
    if (-not $dir) { return '_global' }
    $markers = '.git','CHANGELOG.md','package.json','pyproject.toml','Cargo.toml','go.mod','.lockout-project'
    $cur = $dir
    while ($cur) {
        foreach ($m in $markers) {
            if (Test-Path -LiteralPath (Join-Path $cur $m)) { return $cur }
        }
        $up = [IO.Path]::GetDirectoryName($cur)
        if (-not $up -or $up -eq $cur) { break }
        $cur = $up
    }
    foreach ($r in @($rootsRaw)) {
        if (-not $r) { continue }
        $rk = (Key-Of $r).TrimEnd('\') + '\'
        $dk = (Key-Of $dir).TrimEnd('\') + '\'
        if ($dk.StartsWith($rk)) {
            $rest = $dir.Substring($r.TrimEnd('\').Length).TrimStart('\')
            if ($rest) {
                $top = ($rest -split '\\')[0]
                if ($top) { return (Join-Path $r $top) }
            }
        }
    }
    return $dir
}
function Get-Sha([byte[]]$b) {
    $h = [Security.Cryptography.SHA256]::Create()
    -join ($h.ComputeHash($b) | ForEach-Object { $_.ToString('x2') })
}
# The chain of links (junctions/symlinks) from the file up to the drive.
# Recorded at lock time; if it ever changes, the guard refuses to write there.
# True when no folder between the project and the file is a link. Without this, a folder swapped for a link could make the guard write outside the project.
function Test-Inside($root, $path) {
    $top = [IO.Path]::GetFullPath("$root").TrimEnd('\'); $cur = [IO.Path]::GetFullPath("$path")
    if (-not $cur.StartsWith($top + '\', [StringComparison]::OrdinalIgnoreCase)) { return $false }
    while ($cur.Length -gt $top.Length) {
        try { if ([IO.File]::GetAttributes($cur) -band [IO.FileAttributes]::ReparsePoint) { return $false } }
        catch [IO.FileNotFoundException] {} catch [IO.DirectoryNotFoundException] {} catch { return $false }
        $cur = [IO.Path]::GetDirectoryName($cur)
    }
    return $true
}
function Get-LinkChain($p) {
    $parts = @()
    $cur = [IO.Path]::GetFullPath($p)
    while ($cur) {
        try {
            $it = Get-Item -LiteralPath $cur -Force
            if ($it.Attributes -band [IO.FileAttributes]::ReparsePoint) { $parts += "$cur=>$($it.Target -join ';')" }
        } catch { $parts += "$cur=>?" }
        $parent = [IO.Path]::GetDirectoryName($cur)
        if ($parent -eq $cur) { break }
        $cur = $parent
    }
    ($parts -join '|')
}
