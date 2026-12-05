# J226: metadata-only notifications. No filesystem read interception, no contents read here.
# Bounded queue, filtered on native callback thread; overflow is intentionally dropped.
try {
    Add-Type -TypeDefinition @'
using System;
using System.IO;
using System.Collections.Generic;
public static class AiclLiveWatch {
    static readonly Queue<string[]> Q = new Queue<string[]>();
    static readonly List<FileSystemWatcher> W = new List<FileSystemWatcher>();
    static readonly HashSet<string> Skip = new HashSet<string>(StringComparer.OrdinalIgnoreCase) { ".git", "node_modules", "__pycache__", "build", "dist", ".venv", "venv", ".next", "_internal", "target", ".cache" };
    static void Push(string p, string a) {
        if (p.EndsWith(".tmp",StringComparison.OrdinalIgnoreCase) || p.EndsWith(".log",StringComparison.OrdinalIgnoreCase)) return;
        foreach(string x in p.Split(Path.DirectorySeparatorChar)) if(Skip.Contains(x)) return;
        if (Directory.Exists(p)) return;
        lock(Q) { if (Q.Count>=500) Q.Dequeue(); Q.Enqueue(new string[]{p,a,DateTimeOffset.UtcNow.ToUnixTimeMilliseconds().ToString()}); }
    }
    public static void Start(string root) {
        var w = new FileSystemWatcher(root); w.IncludeSubdirectories=true;
        w.NotifyFilter=NotifyFilters.FileName|NotifyFilters.LastWrite|NotifyFilters.Size;
        w.Changed+=(s,e)=>Push(e.FullPath,"Changed"); w.Created+=(s,e)=>Push(e.FullPath,"Created");
        w.Deleted+=(s,e)=>Push(e.FullPath,"Deleted"); w.Renamed+=(s,e)=>{Push(e.OldFullPath,"Deleted");Push(e.FullPath,"Renamed");};
        w.EnableRaisingEvents=true; W.Add(w);
    }
    public static string[][] Drain() { lock(Q) { var a=Q.ToArray();Q.Clear();return a; } }
    public static void Stop() { foreach(var w in W) w.Dispose(); W.Clear(); }
}
'@ -ErrorAction Stop
    foreach ($liveRoot in $rootsRaw) { try { [AiclLiveWatch]::Start($liveRoot) } catch {} }
} catch { Write-Log 'Live Work: file watcher not available' }
$LiveDisk = Join-Path $Public 'live_disk.jsonl'
$liveRows = @()
function Update-LiveDisk {
    if (-not ('AiclLiveWatch' -as [type])) { return }
    $events = [AiclLiveWatch]::Drain(); if (-not $events.Count) { return }
    # Collapse duplicate notifications per path before writing the bounded ring.
    $latest = @{}
    foreach ($ev in $events) { $latest[$ev[0]] = $ev }
    foreach ($ev in $latest.Values) {
        $liveRows += ([ordered]@{ path=$ev[0]; action=$ev[1]; ai='Unknown'; t=([long]$ev[2]/1000.0) } | ConvertTo-Json -Compress)
    }
    $script:liveRows = @($liveRows | Select-Object -Last 500)
    while ([Text.Encoding]::UTF8.GetByteCount(($script:liveRows -join "`n")) -gt 261000 -and $script:liveRows.Count -gt 1) { $script:liveRows = @($script:liveRows | Select-Object -Skip 1) }
    # No writes on an idle tick. The reader tolerates partial final records.
    [IO.File]::WriteAllText($LiveDisk, (($script:liveRows -join "`n") + "`n"), (New-Object Text.UTF8Encoding($false)))
}
