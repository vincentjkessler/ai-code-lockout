# Holds every folder on the way to a file still while the guard works on it.
# The guard has the highest rights on this PC. If a program could swap a folder for a link between "is this safe?" and
# "write it", the guard would write somewhere else for it. While a hold is open, Windows refuses to rename, delete or
# replace any of those folders (or the file), and none of them can be a link.
if (-not ('AiclHold' -as [type])) {
Add-Type -TypeDefinition @'
using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.IO;
using System.IO.Pipes;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using Microsoft.Win32.SafeHandles;

public sealed class AiclHold : IDisposable {
    [DllImport("kernel32.dll", SetLastError = true, CharSet = CharSet.Unicode)]
    static extern SafeFileHandle CreateFileW(string name, uint access, uint share, IntPtr sec, uint disposition, uint flags, IntPtr template);
    [DllImport("kernel32.dll", SetLastError = true, CharSet = CharSet.Unicode)]
    static extern bool CreateDirectoryW(string name, IntPtr sec);
    [DllImport("kernel32.dll", SetLastError = true, CharSet = CharSet.Unicode)]
    static extern uint GetFinalPathNameByHandleW(SafeFileHandle h, StringBuilder path, uint size, uint flags);
    [DllImport("kernel32.dll", SetLastError = true)]
    static extern bool GetFileInformationByHandleEx(SafeFileHandle h, int cls, byte[] info, int size);
    [DllImport("kernel32.dll", SetLastError = true)]
    static extern bool SetFileInformationByHandle(SafeFileHandle h, int cls, byte[] info, int size);

    const uint READ = 0x80000000, DELETE = 0x00010000, LIST = 0x1, TRAVERSE = 0x20, ATTRS = 0x80, SYNC = 0x00100000;
    const uint BACKUP = 0x02000000, OPEN_LINK = 0x00200000;
    readonly List<SafeFileHandle> held = new List<SafeFileHandle>();
    SafeFileHandle file;
    public string Path { get; private set; }
    public bool Created { get; private set; }

    // path: no link may be anywhere in it. createDirs: make missing folders. withFile: hold the file too. create: make it when missing.
    // breakLinks: if the file has a second name somewhere (a hard link), replace this name with a fresh file instead of writing through it.
    // exclusive: nobody may change the file meanwhile, and Remove() can delete exactly the file that was held.
    public AiclHold(string path, bool createDirs, bool withFile, bool create, bool breakLinks, bool exclusive) {
        Path = System.IO.Path.GetFullPath(path);
        try {
            string root = System.IO.Path.GetPathRoot(Path);
            string cur = root;
            Dir(cur, false);
            string[] parts = Path.Substring(root.Length).Split(new char[] { '\\' }, StringSplitOptions.RemoveEmptyEntries);
            for (int i = 0; i < parts.Length - 1; i++) {
                cur = System.IO.Path.Combine(cur, parts[i]);
                Dir(cur, createDirs);
            }
            if (withFile) HoldFile(create, breakLinks, exclusive);
        } catch { Dispose(); throw; }
    }

    static string Raw(string p) { return p.StartsWith(@"\\") ? (p.StartsWith(@"\\?\") ? p : @"\\?\UNC\" + p.Substring(2)) : @"\\?\" + p; }

    static SafeFileHandle Open(string p, uint access, uint share, uint disposition, uint flags, out int error) {
        SafeFileHandle h = null; error = 0;
        for (int i = 0; i < 12; i++) {                                   // a scanner may have it for a moment
            h = CreateFileW(Raw(p), access, share, IntPtr.Zero, disposition, flags, IntPtr.Zero);
            error = Marshal.GetLastWin32Error();
            if (!h.IsInvalid || error != 32) break;
            h.Dispose(); Thread.Sleep(15);
        }
        return h;
    }

    static Exception Fail(int error, string p) {
        if (error == 2) return new FileNotFoundException("Not found: " + p);
        if (error == 3) return new DirectoryNotFoundException("Not found: " + p);
        return new IOException(new Win32Exception(error).Message + " " + p);
    }

    static void NoLink(SafeFileHandle h, string p, bool wantDir) {
        byte[] b = new byte[8];
        if (!GetFileInformationByHandleEx(h, 9, b, 8)) throw Fail(Marshal.GetLastWin32Error(), p);   // FileAttributeTagInfo
        uint attrs = BitConverter.ToUInt32(b, 0), tag = BitConverter.ToUInt32(b, 4);
        if ((attrs & 0x400) != 0 && (tag & 0x20000000) != 0) throw new UnauthorizedAccessException("a link was found where a real " + (wantDir ? "folder" : "file") + " belongs: " + p);
        if (((attrs & 0x10) != 0) != wantDir) throw new IOException("Not a " + (wantDir ? "folder: " : "file: ") + p);
    }

    void Dir(string p, bool make) {
        for (int round = 0; ; round++) {
            int e;
            SafeFileHandle h = Open(p, LIST | ATTRS | SYNC, 3, 3, BACKUP | OPEN_LINK, out e);
            if (h.IsInvalid && e == 5) { h.Dispose(); h = Open(p, TRAVERSE | ATTRS | SYNC, 3, 3, BACKUP | OPEN_LINK, out e); }
            if (!h.IsInvalid) { held.Add(h); NoLink(h, p, true); return; }
            h.Dispose();
            if (!make || round > 0 || (e != 2 && e != 3)) throw Fail(e, p);
            if (!CreateDirectoryW(Raw(p), IntPtr.Zero)) { int e2 = Marshal.GetLastWin32Error(); if (e2 != 183) throw Fail(e2, p); }
        }
    }

    static uint Links(SafeFileHandle h) {
        byte[] b = new byte[24];
        if (!GetFileInformationByHandleEx(h, 1, b, 24)) return 1;        // FileStandardInfo
        return BitConverter.ToUInt32(b, 16);
    }

    void HoldFile(bool create, bool breakLinks, bool exclusive) {
        for (int round = 0; ; round++) {
            int e;
            uint access = READ | (exclusive ? DELETE : 0), share = exclusive ? 1u : 3u;
            SafeFileHandle h = Open(Path, access, share, 3, OPEN_LINK, out e);
            bool made = false;
            if (h.IsInvalid && e == 2 && create) { h.Dispose(); h = Open(Path, access, share, 1, OPEN_LINK, out e); made = !h.IsInvalid; }
            if (h.IsInvalid) {
                h.Dispose();
                if (create && e == 80 && round < 3) continue;            // it appeared in between: look again
                throw Fail(e, Path);
            }
            held.Add(h); file = h;
            NoLink(h, Path, false);
            if (!breakLinks || Links(h) < 2) { Created = Created || made; return; }
            held.Remove(h); h.Dispose(); file = null;
            if (round > 2) throw new UnauthorizedAccessException("the file keeps being tied to another file: " + Path);
            File.Delete(Path); create = true;
        }
    }

    // The bytes of the very file that is held.
    public byte[] Read() {
        using (FileStream s = new FileStream(Path, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete)) {
            byte[] b = new byte[s.Length]; int at = 0;
            while (at < b.Length) { int n = s.Read(b, at, b.Length - at); if (n == 0) break; at += n; }
            if (at != b.Length) Array.Resize(ref b, at);
            return b;
        }
    }

    // Deletes exactly the file that is held (only with exclusive).
    public void Remove() {
        if (!SetFileInformationByHandle(file, 4, new byte[] { 1 }, 1)) throw Fail(Marshal.GetLastWin32Error(), Path);   // FileDispositionInfo
    }

    [DllImport("kernel32.dll", SetLastError = true, CharSet = CharSet.Unicode)]
    static extern bool MoveFileExW(string from, string to, uint flags);
    // One step: whoever reads the file gets the old one or the new one, never nothing.
    public static bool Swap(string from, string to) { return MoveFileExW(from, to, 1); }

    // Where a path really ends up, following links.
    public static string Final(string p) {
        int e;
        using (SafeFileHandle h = Open(System.IO.Path.GetFullPath(p), ATTRS, 7, 3, BACKUP, out e)) {
            if (h.IsInvalid) throw Fail(e, p);
            StringBuilder b = new StringBuilder(33000);
            uint n = GetFinalPathNameByHandleW(h, b, (uint)b.Capacity, 0);
            if (n == 0) throw Fail(Marshal.GetLastWin32Error(), p);
            string s = b.ToString();
            return s.StartsWith(@"\\?\UNC\") ? @"\\" + s.Substring(8) : s.StartsWith(@"\\?\") ? s.Substring(4) : s;
        }
    }

    public void Dispose() {
        for (int i = held.Count - 1; i >= 0; i--) held[i].Dispose();
        held.Clear(); file = null;
    }
}

// The guard's private line. "first": fails when some other program already took the name, so nobody can pose as the guard.
// Programs on other PCs are always refused.
public static class AiclPipe {
    [StructLayout(LayoutKind.Sequential)]
    struct SecAttrs { public int Size; public IntPtr Descriptor; public int Inherit; }
    [DllImport("kernel32.dll", SetLastError = true, CharSet = CharSet.Unicode)]
    static extern SafePipeHandle CreateNamedPipeW(string name, uint open, uint mode, uint max, uint outSize, uint inSize, uint timeout, ref SecAttrs sa);
    public static NamedPipeServerStream Create(string name, byte[] security, bool first, int max) {
        GCHandle pin = GCHandle.Alloc(security, GCHandleType.Pinned);
        try {
            SecAttrs sa = new SecAttrs();
            sa.Size = Marshal.SizeOf(typeof(SecAttrs)); sa.Descriptor = pin.AddrOfPinnedObject();
            SafePipeHandle h = CreateNamedPipeW(@"\\.\pipe\" + name, 3u | 0x40000000u | (first ? 0x80000u : 0u), 8u, (uint)max, 65536, 65536, 0, ref sa);
            if (h.IsInvalid) { int e = Marshal.GetLastWin32Error(); h.Dispose(); throw new Win32Exception(e); }
            return new NamedPipeServerStream(PipeDirection.InOut, true, false, h);
        } finally { pin.Free(); }
    }
}
'@ -ReferencedAssemblies System.Core
}

$CanSwap = $true   # Write-JsonFile (common.ps1) uses this

# Hold a path in a project. No link may be anywhere in it.
function Hold-File($path, [switch]$make, [switch]$fresh) { New-Object AiclHold -ArgumentList "$path", ([bool]$make), $true, ([bool]$make), ([bool]$fresh), $false }
function Hold-Exclusive($path) { New-Object AiclHold -ArgumentList "$path", $false, $true, $false, $false, $true }
function Hold-Folders($path, [switch]$make) { New-Object AiclHold -ArgumentList "$path", ([bool]$make), $false, $false, $false, $false }

# Hold a locked (or watched) file. Projects may sit behind a link the owner made (a moved folder). Where that led when the file
# was locked is remembered, so a link that changes afterwards can't send the guard somewhere else.
function Real-Path($e) {
    if ($null -eq $e.chain) { $e | Add-Member -Force chain (Get-LinkChain $e.path) }
    if (-not $e.chain) { return $e.path }
    if (-not $e.real) {
        if ((Get-LinkChain $e.path) -cne $e.chain) { throw "the folders around $($e.path) were swapped for links" }
        $e | Add-Member -Force real (Join-Path ([AiclHold]::Final([IO.Path]::GetDirectoryName($e.path))) ([IO.Path]::GetFileName($e.path)))
    }
    return $e.real
}
function Hold-Locked($e, [switch]$make, [switch]$fresh) {
    $real = Real-Path $e
    if ((Get-LinkChain $e.path) -cne $e.chain -and (Test-Path -LiteralPath $e.path)) { throw "the folders around $($e.path) were swapped for links" }
    Hold-File $real -make:$make -fresh:$fresh
}
