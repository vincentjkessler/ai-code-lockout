# AI Code Lockout: uninstall (Windows admin approval only).
# The guard (running as Windows itself) releases every lock first; then it is removed.
param([switch]$Silent)
if (Test-Path (Join-Path $PSScriptRoot 'common.ps1')) { . (Join-Path $PSScriptRoot 'common.ps1') } else { . (Join-Path $PSScriptRoot 'app\common.ps1') }
$Host.UI.RawUI.WindowTitle = 'AI Code Lockout - Uninstall'
# started from Settings > Apps without admin rights: ask Windows for them (the Yes prompt), then carry on
$me = [Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
if (-not $me.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    $sArg = if ($Silent) { " -Silent" } else { "" }
    Start-Process (Join-Path ([Environment]::SystemDirectory) 'WindowsPowerShell\v1.0\powershell.exe') -Verb RunAs -WindowStyle $(if ($Silent) { "Hidden" } else { "Normal" }) -ArgumentList "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`"$sArg"
    exit
}
$HookMark = 'claude_hook\.py|lockout\.exe" hook'
$Cli = Join-Path $App 'lockout.exe'
function Fail($m) { Write-Host "`n$m" -ForegroundColor Red; if (-not $Silent) { Read-Host 'Press Enter to close' | Out-Null }; exit 1 }

# No PIN here: you clicked Yes on Windows' own admin prompt, which no AI can click for you.
# (A forgotten PIN must never trap your files.)
Write-Host 'Unlocking everything...'
Start-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
Start-Sleep 2
try {
    $c = New-Object IO.Pipes.NamedPipeClientStream('.', $PipeName, [IO.Pipes.PipeDirection]::InOut)
    $c.Connect(5000)
    $w = New-Object IO.StreamWriter($c); $w.AutoFlush = $true
    $w.WriteLine((@{ action = 'unlock'; all = $true; minutes = 0 } | ConvertTo-Json -Compress))
    Write-Host (New-Object IO.StreamReader($c)).ReadLine()
    $c.Dispose()
} catch { Write-Host "Could not reach the guard: $($_.Exception.Message)" }
$left = 1
for ($i = 0; $i -lt 60; $i++) {
    Start-Sleep 1
    $s = Read-Json $StateF $null
    $left = if ($s) { @($s.locks.PSObject.Properties).Count } else { 0 }
    if ($left -eq 0) { break }
}
if ($left -gt 0) {
    # Emergency: the guard is stuck or gone. Stop it and take the locks off directly (we have admin rights).
    Write-Host "The guard didn't answer. Removing the locks directly..."
    Stop-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
    Get-CimInstance Win32_Process -Filter "Name='powershell.exe'" -ErrorAction SilentlyContinue | Where-Object { $_.CommandLine -like '*guard.ps1*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    $s = Read-Json $StateF $null
    foreach ($pr in @($s.locks.PSObject.Properties)) {
        $e = $pr.Value
        foreach ($sid in @($s.users)) { & (Join-Path ([Environment]::SystemDirectory) 'icacls.exe') "$($e.path)" /remove:d "*$sid" /q 2>$null | Out-Null }
        if ($e.owner) { & (Join-Path ([Environment]::SystemDirectory) 'icacls.exe') "$($e.path)" /setowner "*$($e.owner)" /q 2>$null | Out-Null }
    }
    Write-Host "Released $(@($s.locks.PSObject.Properties).Count) file(s)."
}
Stop-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
Stop-ScheduledTask -TaskName 'AI Code Lockout Live Work' -ErrorAction SilentlyContinue
Unregister-ScheduledTask -TaskName 'AI Code Lockout Live Work' -Confirm:$false -ErrorAction SilentlyContinue
Stop-ScheduledTask -TaskName 'AI Code Lockout Approver' -ErrorAction SilentlyContinue
Unregister-ScheduledTask -TaskName 'AI Code Lockout Approver' -Confirm:$false -ErrorAction SilentlyContinue
Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false -ErrorAction SilentlyContinue
Start-Sleep 1
# take Claude's block out of the settings
$cs = Join-Path $env:USERPROFILE '.claude\settings.json'
if (Test-Path $cs) {
    $j = [IO.File]::ReadAllText($cs, [Text.Encoding]::UTF8) | ConvertFrom-Json   # read as UTF-8
    if ($j.hooks.PreToolUse) {
        $j.hooks.PreToolUse = @($j.hooks.PreToolUse | Where-Object { ($_.hooks.command -join ' ') -notmatch $HookMark })
        if ($j.hooks.PostToolUse) { $j.hooks.PostToolUse = @($j.hooks.PostToolUse | Where-Object { ($_.hooks.command -join ' ') -notmatch $HookMark }) }
        if ($j.hooks.UserPromptSubmit) { $j.hooks.UserPromptSubmit = @($j.hooks.UserPromptSubmit | Where-Object { ($_.hooks.command -join ' ') -notmatch $HookMark }) }
        if ($j.hooks.SessionStart) { $j.hooks.SessionStart = @($j.hooks.SessionStart | Where-Object { ($_.hooks.command -join ' ') -notmatch $HookMark }) }
        [IO.File]::WriteAllText($cs, ($j | ConvertTo-Json -Depth 30), [Text.UTF8Encoding]::new($false))
    }
}
$py = (Get-Command python.exe -ErrorAction SilentlyContinue).Source
if (Test-Path $Cli) { & $Cli mcp-setup remove | ForEach-Object { Write-Host "  MCP plug-in  $_" } }
elseif ($py -and (Test-Path "$App\lockout_mcp_setup.py")) { & $py -I "$App\lockout_mcp_setup.py" remove | ForEach-Object { Write-Host "  MCP plug-in  $_" } }
if (Get-Command claude -ErrorAction SilentlyContinue) { & claude mcp remove -s user ai-code-lockout 2>$null | Out-Null }
$cx = Join-Path $env:USERPROFILE '.codex\config.toml'
if (Test-Path $cx) {
    $t = [IO.File]::ReadAllText($cx, [Text.Encoding]::UTF8)
    $t = [regex]::Replace($t, '(?s)\r?\n\[mcp_servers\.ai-code-lockout\].*?(?=\r?\n\[|\z)', '')
    [IO.File]::WriteAllText($cx, $t, [Text.UTF8Encoding]::new($false))
}
Remove-Item -Force -Recurse -LiteralPath 'HKCU:\Software\Classes\*\shell\AICodeLockout', 'HKCU:\Software\Classes\Directory\shell\AICodeLockout' -ErrorAction SilentlyContinue
Remove-Item -LiteralPath "$env:ProgramData\Microsoft\Windows\Start Menu\Programs\AI Code Lockout.lnk", "$env:PUBLIC\Desktop\AI Code Lockout.lnk" -Force -ErrorAction SilentlyContinue
Remove-Item -LiteralPath 'HKLM:\Software\Microsoft\Windows\CurrentVersion\Uninstall\AICodeLockout' -Recurse -Force -ErrorAction SilentlyContinue
Get-Process AICodeLockout, lockout -ErrorAction SilentlyContinue | Where-Object { $_.Path -like "$App*" } | Stop-Process -Force -ErrorAction SilentlyContinue
Start-Sleep 1
Set-Location $env:TEMP   # (don't hold the folder open while deleting it)
Remove-Item -LiteralPath $Root -Recurse -Force -ErrorAction SilentlyContinue
if (Test-Path $Root) {   # a file still in use: Windows removes the rest at the next restart
    cmd /c "rd /s /q `"$Root`"" 2>$null
    if (Test-Path $Root) { Write-Host "A few files were in use; they'll be gone after a restart." -ForegroundColor Yellow
        New-ItemProperty 'HKLM:\Software\Microsoft\Windows\CurrentVersion\RunOnce' -Name 'AICodeLockoutCleanup' -Value "cmd /c rd /s /q `"$Root`"" -Force | Out-Null }
}
Write-Host "`nAI Code Lockout removed. All files unlocked." -ForegroundColor Green
if (-not $Silent) { Start-Sleep 3 }
