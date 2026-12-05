# AI Code Lockout: install (one click -> Windows admin Yes -> done; zero PIN needed).
# - copies the guard and UI to C:\ProgramData\AI-Code-Lockout (only Windows/admins can change them)
# - starts the guard as SYSTEM at every boot, restarting it within a minute if it ever stops
# - starts the 1-key approval popups with admin rights at login (no AI can click or type into them)
# - wires the MCP plug-in, Claude Code hooks, Desktop Commander guard, and right-click menu
param([string]$UserSid, [string]$Roots, [switch]$Silent)   # Roots: the project folder(s) AIs work in, separated by ;
$Here = Split-Path -Parent $MyInvocation.MyCommand.Path
. (Join-Path $Here 'app\common.ps1')
$Host.UI.RawUI.WindowTitle = 'AI Code Lockout - Install'
$Frozen = Test-Path (Join-Path $Here 'lockout.exe')   # the packaged programs (no Python needed)
$Version = if ($Frozen) { (Get-Content -LiteralPath (Join-Path $Here 'version.txt') -Encoding UTF8 -Raw).Trim() } else { [regex]::Match((Get-Content -LiteralPath (Join-Path $Here 'lockout.py') -Encoding UTF8 -Raw), '(?m)^APP_VERSION = "([^"]+)"').Groups[1].Value }
if (-not $Version) { throw 'Could not read the app version.' }
$Gui = Join-Path $App 'AICodeLockout.exe'; $Cli = Join-Path $App 'lockout.exe'
$HookMark = 'claude_hook\.py|lockout\.exe" hook'
function Fail($m) { Write-Host "`n$m" -ForegroundColor Red; Write-Host "Details: $InstallLog"; try { Stop-Transcript | Out-Null } catch {}; if (-not $Silent) { Read-Host 'Press Enter to close' | Out-Null }; exit 1 }
# every step is written to a log, and a hiccup in an optional step (an AI app's settings) never stops the install
$InstallLog = Join-Path $env:TEMP 'AI-Code-Lockout-install.log'
try { Start-Transcript -LiteralPath $InstallLog -Force | Out-Null } catch {}
$ErrorActionPreference = 'Continue'
trap { Write-Host "  (warning: $($_.Exception.Message))" -ForegroundColor Yellow; continue }

$me = [Security.Principal.WindowsIdentity]::GetCurrent()
if (-not ([Security.Principal.WindowsPrincipal]$me).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    Fail 'Please install from the AI Code Lockout window so Windows can ask for approval.'
}
if (-not $UserSid) { $UserSid = $me.User.Value }
Write-Host "AI CODE LOCKOUT - INSTALL`n" -ForegroundColor Cyan
$Settings = Join-Path $Root 'settings'
foreach ($d in $Root, $App, $Secret, $Vault, $Public, $Caught, $History, $Inbox, $Settings) { New-Item -ItemType Directory -Force $d | Out-Null }

# who may do what (SYSTEM = S-1-5-18, Administrators = S-1-5-32-544, Users = S-1-5-32-545)
& (Join-Path ([Environment]::SystemDirectory) 'icacls.exe') $Root     /inheritance:r /grant:r '*S-1-5-18:(OI)(CI)F' '*S-1-5-32-544:(OI)(CI)F' '*S-1-5-32-545:(OI)(CI)RX' /q | Out-Null
& (Join-Path ([Environment]::SystemDirectory) 'icacls.exe') $Secret   /inheritance:r /grant:r '*S-1-5-18:(OI)(CI)F' '*S-1-5-32-544:(OI)(CI)F' /q | Out-Null
& (Join-Path ([Environment]::SystemDirectory) 'icacls.exe') $Inbox    /grant '*S-1-5-32-545:(OI)(CI)M' /q | Out-Null
& (Join-Path ([Environment]::SystemDirectory) 'icacls.exe') $Settings /grant '*S-1-5-32-545:(OI)(CI)M' /q | Out-Null

# protected copy of the program (an AI can edit the LATEST copy, but not this one)
if ($Frozen) {
    # updating: stop our programs; files still in use (an AI app's plug-in) are renamed aside, then replaced
    Stop-ScheduledTask -TaskName 'AI Code Lockout Live Work' -ErrorAction SilentlyContinue
    Stop-ScheduledTask -TaskName 'AI Code Lockout Approver' -ErrorAction SilentlyContinue
    Get-Process AICodeLockout, lockout -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
    Start-Sleep 1
    Get-ChildItem -LiteralPath $App -Recurse -Filter '*.aicl-old' -ErrorAction SilentlyContinue | Remove-Item -Force -ErrorAction SilentlyContinue
    foreach ($f in Get-ChildItem -LiteralPath $Here -Recurse -File) {
        $dest = Join-Path $App $f.FullName.Substring($Here.Length).TrimStart('\')
        New-Item -ItemType Directory -Force (Split-Path $dest) | Out-Null
        try { Copy-Item -LiteralPath $f.FullName $dest -Force -ErrorAction Stop }
        catch { Move-Item -LiteralPath $dest "$dest.$([guid]::NewGuid().ToString('N').Substring(0,6)).aicl-old" -Force; Copy-Item -LiteralPath $f.FullName $dest -Force }
    }
}
Copy-Item -Force (Join-Path $Here 'app\*') $App
if (-not $Frozen) {
    Copy-Item -Force (Join-Path $Here 'claude_hook.py') $App
    Copy-Item -Force (Join-Path $Here 'uninstall.ps1') $App
    foreach ($f in 'lockout.py', 'lockout_shell.py', 'lockout_ui.py', 'lockout_tray.py', 'lockout_approver.pyw', 'lockout_diff.py', 'lockout_mcp.py', 'lockout_mcp_setup.py', 'lockout_dc.py', 'lockout_license.py', 'lockout_keys.py', 'lockout_git.py', 'lockout_notes.py', 'lockout_cursor.py', 'lockout_faces.py', 'lockout_incoming.py', 'lockout_admin.py', 'lockout_j226.py', 'lockout_tests.py', 'store.json', 'lockout_icon.ico') {
        Copy-Item -Force (Join-Path $Here $f) $App
    }
    foreach ($f in 'lockout_referee.py', 'guard_pro.ps1') { $pf = Join-Path $Here "pro\$f"; if (Test-Path $pf) { Copy-Item -Force $pf $App } }   # Pro add-on
}

[IO.File]::WriteAllText((Join-Path $App 'version.txt'), $Version)

# state: which Windows user the locks apply to, and where locking is allowed
$state = Read-Json $StateF $null
if (-not $state) { $state = [pscustomobject]@{ locks = [pscustomobject]@{}; users = @(); roots = @() } }
# where locking is allowed: the folder(s) chosen at install (default: this user's home folder)
$want = @("$Roots" -split ';' | ForEach-Object { $_.Trim().TrimEnd('\') } | Where-Object { $_ -and (Test-Path -LiteralPath $_ -PathType Container) })
if (-not $want -and -not @($state.roots).Count) { $want = @($env:USERPROFILE) }
$state | Add-Member -Force roots @(@($state.roots) + $want | Where-Object { $_ } | Select-Object -Unique)
Write-Host "Protected folders: $(@($state.roots) -join ', ')\"
$state | Add-Member -Force users @(@($state.users) + $UserSid | Where-Object { $_ } | Select-Object -Unique)
Write-JsonFile $StateF $state
if (-not (Test-Path $LogF)) { Set-Content -LiteralPath $LogF -Value "$(Now)  INSTALLED" -Encoding UTF8 }

# guard as SYSTEM: at boot, plus a check every minute that restarts it if it stopped
$action = New-ScheduledTaskAction -Execute (Join-Path ([Environment]::SystemDirectory) 'WindowsPowerShell\v1.0\powershell.exe') `
    -Argument "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$App\guard.ps1`""
$t1 = New-ScheduledTaskTrigger -AtStartup
$t2 = New-ScheduledTaskTrigger -Once -At (Get-Date).AddSeconds(5) -RepetitionInterval (New-TimeSpan -Minutes 1)
$set = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -ExecutionTimeLimit ([TimeSpan]::Zero) `
    -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable
$pri = New-ScheduledTaskPrincipal -UserId 'S-1-5-18' -LogonType ServiceAccount -RunLevel Highest
Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $t1, $t2 -Settings $set -Principal $pri -Force | Out-Null
# an update: stop the guard and popup program that are still running the OLD version (locks stay on: they live in Windows' permissions)
Get-CimInstance Win32_Process -ErrorAction SilentlyContinue | Where-Object {
    ($_.Name -eq 'powershell.exe' -and $_.CommandLine -like '*AI-Code-Lockout*guard.ps1*') -or
    ($_.Name -match '^pythonw?\.exe$' -and $_.CommandLine -like '*lockout_approver*') -or
    ($_.Name -eq 'AICodeLockout.exe' -and $_.CommandLine -like '*approver*') } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
Start-Sleep 1
try { Write-ProgramList } catch { Write-Host "  (warning: could not note down the program files: $($_.Exception.Message))" -ForegroundColor Yellow }
Start-ScheduledTask -TaskName $TaskName

# watch the AI instruction files: they may change, but every version is kept and reported
$watchList = @("$env:USERPROFILE\.claude\CLAUDE.md", "$env:USERPROFILE\.codex\AGENTS.md") |
    Where-Object { Test-Path -LiteralPath $_ }
if ($watchList) { Write-JsonFile (Join-Path $Inbox "watch-$([guid]::NewGuid()).json") ([pscustomobject]@{ watch = $true; paths = @($watchList) }) }

# Claude Code hooks -> protected copy (lets things through if the file is ever missing)
$cs = Join-Path $env:USERPROFILE '.claude\settings.json'
# Nov 28 hardening: a new Claude user may have no settings.json yet -> create one, or Claude would silently go unprotected.
if (-not (Test-Path -LiteralPath $cs)) {
    New-Item -ItemType Directory -Force -Path (Split-Path $cs) | Out-Null
    [IO.File]::WriteAllText($cs, '{}', [Text.UTF8Encoding]::new($false))
}
# Never overwrite a settings file we can't read: a broken or empty file used to be wiped to nothing.
$csOk = $false
try {
    $csText = [IO.File]::ReadAllText($cs, [Text.Encoding]::UTF8)
    if ($csText.Trim() -eq '') { $csText = '{}' }
    $csTest = $csText | ConvertFrom-Json -ErrorAction Stop
    $csOk = ($csTest -is [System.Management.Automation.PSCustomObject])
} catch { $csOk = $false }
if (-not $csOk) { Write-Host "  Claude settings file ($cs) isn't valid JSON, so it was left untouched. Fix it, then run Update to protect Claude." -ForegroundColor Yellow }
if ($csOk) {
    if (-not (Test-Path -LiteralPath "$cs.before-aicl-install")) { Copy-Item -LiteralPath $cs "$cs.before-aicl-install" }   # keep the ORIGINAL; updates don't overwrite it
    Copy-Item -LiteralPath $cs "$cs.before-aicl-update" -Force
    $hook = ($App + '\claude_hook.py').Replace('\', '/')
    $cmd = "python -c `"import os,runpy,sys; p=r'$hook'; sys.exit(0) if not os.path.exists(p) else runpy.run_path(p, run_name='__main__')`""
    if ($Frozen) { $cmd = "`"$Cli`" hook" }   # if the program is ever missing, Claude just carries on (never blocked by accident)
    $j = $csText | ConvertFrom-Json   # read as UTF-8 above (PowerShell 5.1 guesses wrong and garbles dashes/emoji)
    if (-not $j.hooks) { $j | Add-Member -Force hooks ([pscustomobject]@{}) }
    $pre = @($j.hooks.PreToolUse | Where-Object { $_ -and ($_.hooks.command -join ' ') -notmatch $HookMark })
    $pre += [pscustomobject]@{ matcher = 'Edit|Write|MultiEdit|NotebookEdit|Bash|PowerShell|Read|Grep|Glob|mcp__.*'; hooks = @([pscustomobject]@{ type = 'command'; command = $cmd; timeout = 200 }) }
    $j.hooks | Add-Member -Force PreToolUse $pre
    $post = @($j.hooks.PostToolUse | Where-Object { $_ -and ($_.hooks.command -join ' ') -notmatch $HookMark })
    $post += [pscustomobject]@{ matcher = 'Edit|Write|MultiEdit'; hooks = @([pscustomobject]@{ type = 'command'; command = $cmd; timeout = 120 }) }
    $j.hooks | Add-Member -Force PostToolUse $post
    $ups = @($j.hooks.UserPromptSubmit | Where-Object { $_ -and ($_.hooks.command -join ' ') -notmatch $HookMark })
    $ups += [pscustomobject]@{ hooks = @([pscustomobject]@{ type = 'command'; command = $cmd; timeout = 10 }) }
    $j.hooks | Add-Member -Force UserPromptSubmit $ups
    $ses = @($j.hooks.SessionStart | Where-Object { $_ -and ($_.hooks.command -join ' ') -notmatch $HookMark })   # a short note about this project's locks
    $ses += [pscustomobject]@{ hooks = @([pscustomobject]@{ type = 'command'; command = $cmd; timeout = 10 }) }
    $j.hooks | Add-Member -Force SessionStart $ses
    [IO.File]::WriteAllText($cs, ($j | ConvertTo-Json -Depth 30), [Text.UTF8Encoding]::new($false))
}

# MCP plug-in: Claude Code, Codex, Claude Desktop, Gemini CLI, Antigravity, Cursor, Windsurf + Desktop Commander guard
$py = (Get-Command python.exe -ErrorAction SilentlyContinue).Source
if ($Frozen) {
    if (Get-Command claude -ErrorAction SilentlyContinue) {
        & claude mcp remove -s user ai-code-lockout 2>$null | Out-Null
        & claude mcp add -s user ai-code-lockout -- $Cli mcp 2>$null | Out-Null
    }
    $cx = Join-Path $env:USERPROFILE '.codex\config.toml'
    if ((Test-Path (Split-Path $cx)) -and -not ((Test-Path $cx) -and (Select-String -LiteralPath $cx -Pattern 'mcp_servers.ai-code-lockout' -Quiet))) {
        Copy-Item $cx "$cx.before-aicl-install" -Force -ErrorAction SilentlyContinue
        [IO.File]::AppendAllText($cx, "`n[mcp_servers.ai-code-lockout]`ncommand = '$Cli'`nargs = ['mcp']`nenv = { AICL_AI = 'Codex' }`n", [Text.UTF8Encoding]::new($false))
    }
    & $Cli mcp-setup add $Cli | ForEach-Object { Write-Host "  MCP plug-in  $_" }
} elseif ($py) {
    if (Get-Command claude -ErrorAction SilentlyContinue) {
        & claude mcp remove -s user ai-code-lockout 2>$null | Out-Null
        & claude mcp add -s user ai-code-lockout -- $py -I "$App\lockout_mcp.py" 2>$null | Out-Null
    }
    $cx = Join-Path $env:USERPROFILE '.codex\config.toml'
    if ((Test-Path (Split-Path $cx)) -and -not ((Test-Path $cx) -and (Select-String -LiteralPath $cx -Pattern 'mcp_servers.ai-code-lockout' -Quiet))) {
        Copy-Item $cx "$cx.before-aicl-install" -Force -ErrorAction SilentlyContinue
        [IO.File]::AppendAllText($cx, "`n[mcp_servers.ai-code-lockout]`ncommand = '$py'`nargs = ['-I', '$App\lockout_mcp.py']`nenv = { AICL_AI = 'Codex' }`n", [Text.UTF8Encoding]::new($false))
    }
    & $py -I "$App\lockout_mcp_setup.py" add "$App\lockout_mcp.py" | ForEach-Object { Write-Host "  MCP plug-in  $_" }
}

# right-click "Lock with AI Code Lockout" + 1-key Admin approval popups at login
$pyw = (Get-Command pythonw.exe -ErrorAction SilentlyContinue).Source
if ($Frozen -or $pyw) {
    $lockCmd = if ($Frozen) { "`"$Gui`" cli lock `"%1`" --by `"Windows Explorer`" --force --popup" } else { $null }
    if (-not $Frozen) { $lockCmd = "`"$pyw`" -I `"$App\lockout.py`" lock `"%1`" --by `"Windows Explorer`" --force --popup" }
    foreach ($base in 'HKCU:\Software\Classes\*\shell\AICodeLockout', 'HKCU:\Software\Classes\Directory\shell\AICodeLockout') {
        New-Item -Force -Path $base | Out-Null
        Set-ItemProperty -LiteralPath $base -Name '(default)' -Value 'Lock with AI Code Lockout'
        Set-ItemProperty -LiteralPath $base -Name 'Icon' -Value $(if ($Frozen) { $Gui } else { 'imageres.dll,-1304' })
        New-Item -Force -Path "$base\command" | Out-Null
        Set-ItemProperty -LiteralPath "$base\command" -Name '(default)' -Value $lockCmd
    }
    if (-not $Frozen -and $pyw -notlike "$env:ProgramFiles*" -and $pyw -notlike "${env:ProgramFiles(x86)}*") {
        Write-Host "Note: Python is installed in a folder normal programs can change ($pyw)." -ForegroundColor Yellow
        Write-Host 'For full safety, install Python "for all users" (into Program Files).' -ForegroundColor Yellow
    }
    $userName = (New-Object Security.Principal.SecurityIdentifier($UserSid)).Translate([Security.Principal.NTAccount]).Value
    $aAct = if ($Frozen) { New-ScheduledTaskAction -Execute $Gui -Argument 'approver' } else { New-ScheduledTaskAction -Execute $pyw -Argument "-I `"$App\lockout_approver.pyw`"" }
    $aTrg = New-ScheduledTaskTrigger -AtLogOn -User $userName
    $aPri = New-ScheduledTaskPrincipal -UserId $userName -LogonType Interactive -RunLevel Highest
    $aSet = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -ExecutionTimeLimit ([TimeSpan]::Zero) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
        -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1)
    Register-ScheduledTask -TaskName 'AI Code Lockout Approver' -Action $aAct -Trigger $aTrg -Principal $aPri -Settings $aSet -Force | Out-Null
    Start-ScheduledTask -TaskName 'AI Code Lockout Approver'
}

if ($Frozen) {
    # Ordinary signed-in user, no admin rights needed. Live Work can open even with the dashboard hidden.
    $mAct = New-ScheduledTaskAction -Execute $Gui -Argument '--live-monitor' -WorkingDirectory $App
    $mTrg = New-ScheduledTaskTrigger -AtLogOn -User $UserSid
    $mPri = New-ScheduledTaskPrincipal -UserId $UserSid -LogonType Interactive -RunLevel Limited
    $mSet = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -ExecutionTimeLimit ([TimeSpan]::Zero) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
    Register-ScheduledTask -TaskName 'AI Code Lockout Live Work' -Action $mAct -Trigger $mTrg -Principal $mPri -Settings $mSet -Force | Out-Null
    Start-ScheduledTask -TaskName 'AI Code Lockout Live Work'
    # Start menu + desktop shortcuts, and an entry in Settings > Apps (uninstall from there too)
    $ws = New-Object -ComObject WScript.Shell
    foreach ($lnk in "$env:ProgramData\Microsoft\Windows\Start Menu\Programs\AI Code Lockout.lnk", "$env:PUBLIC\Desktop\AI Code Lockout.lnk") {
        $sc = $ws.CreateShortcut($lnk); $sc.TargetPath = $Gui; $sc.WorkingDirectory = $App; $sc.IconLocation = "$Gui,0"
        $sc.Description = 'AI Code Lockout: stop AIs from breaking code that already works'; $sc.Save()
    }
    $u = 'HKLM:\Software\Microsoft\Windows\CurrentVersion\Uninstall\AICodeLockout'
    New-Item -Force -Path $u | Out-Null
    $size = [int]((Get-ChildItem -LiteralPath $App -Recurse -File | Measure-Object Length -Sum).Sum / 1KB)
    $vals = @{ DisplayName = 'AI Code Lockout'; DisplayVersion = $Version; Publisher = 'VJK Productions'; DisplayIcon = "$Gui,0"; InstallLocation = $App
        UninstallString = "`"$(Join-Path ([Environment]::SystemDirectory) 'WindowsPowerShell\v1.0\powershell.exe')`" -NoProfile -ExecutionPolicy Bypass -File `"$App\uninstall.ps1`""; URLInfoAbout = 'https://vincentjkessler.github.io/ai-code-lockout/' }
    foreach ($k in $vals.Keys) { Set-ItemProperty -LiteralPath $u -Name $k -Value $vals[$k] }
    Set-ItemProperty -LiteralPath $u -Name EstimatedSize -Value $size -Type DWord
    Set-ItemProperty -LiteralPath $u -Name NoModify -Value 1 -Type DWord; Set-ItemProperty -LiteralPath $u -Name NoRepair -Value 1 -Type DWord
}

Start-Sleep 3
$st = Read-Json (Join-Path $Public 'status.json') $null
if ($st) { Write-Host "`nInstalled. Protection is ON (zero PIN needed)." -ForegroundColor Green } else { Write-Host "`nInstalled. The guard starts within a minute." -ForegroundColor Green }
Write-Host 'Popups appear centered on the AI window that asked: Num + = yes, Num - = no. Numpad / jumps to waiting popups.'
try { Stop-Transcript | Out-Null; Copy-Item $InstallLog (Join-Path $Public 'install.log') -Force } catch {}
if (-not $Silent) { Start-Sleep 2 }

exit 0
