"""Build the real Windows programs and the one-click installer (no Python needed on the buyer's PC).

  python packaging\\build_exe.py            -> dist\\AI-Code-Lockout-Setup.exe
  (launcher 74s does this)

Signing (removes Windows' "unknown publisher" warning) happens automatically when a certificate is set up:
  AICL_SIGN_THUMB = the certificate's thumbprint (installed in Windows' certificate store), or
  AICL_SIGN_PFX + AICL_SIGN_PASS = a .pfx file and its password.
"""
import os, re, shutil, subprocess, sys, zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
PK = HERE / "packaging"; WORK = HERE / "build"; DIST = HERE / "dist"
VERSION = re.search(r'^APP_VERSION = "([^"]+)"', (HERE / "lockout.py").read_text(encoding="utf-8-sig"), re.M).group(1)
COMPANY, PRODUCT = "VJK Productions", "AI Code Lockout"
MODULES = ["lockout.py", "lockout_shell.py", "lockout_ui.py", "lockout_tray.py", "lockout_trail.py", "lockout_stats.py", "lockout_blackbox.py", "lockout_receipt.py", "lockout_diff.py", "lockout_mcp.py", "lockout_mcp_setup.py", "lockout_dc.py", "claude_hook.py", "lockout_license.py", "lockout_keys.py", "lockout_git.py", "lockout_notes.py", "lockout_cursor.py", "lockout_faces.py", "lockout_incoming.py", "lockout_admin.py", "lockout_j226.py", "lockout_tests.py"]
PRO = ["pro/lockout_referee.py"]   # private add-on (left out of the public open-source copy)
FREE = "--free" in sys.argv or not (HERE / "pro" / "guard_pro.ps1").exists()   # the free app: none of the Pro files, and the open-source license
if FREE:
    PRO = []
NAME = "AI-Code-Lockout-Free-Setup" if FREE else "AI-Code-Lockout-Setup"
LICENSE = HERE / "release" / ("LICENSE-MIT.txt" if FREE else "LICENSE-BETA.txt")
_WORDS = PK / "private-words.txt"   # the owner's private list; not in the public copy
PERSONAL = re.compile("|".join([r"-----BEGIN [A-Z ]*PRIVATE KEY-----\s+[A-Za-z0-9+/=]{24}", *(w for w in (_WORDS.read_text(encoding="utf-8").splitlines() if _WORDS.exists() else []) if w and w[0] != "#")]), re.I)


def version_file(name, desc):
    v = tuple(int(x) for x in VERSION.split(".")) + (0,)
    f = WORK / f"ver_{name}.txt"
    f.write_text(f"""VSVersionInfo(ffi=FixedFileInfo(filevers={v}, prodvers={v}, mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),
kids=[StringFileInfo([StringTable('040904B0', [StringStruct('CompanyName', '{COMPANY}'), StringStruct('FileDescription', '{desc}'),
StringStruct('FileVersion', '{VERSION}'), StringStruct('InternalName', '{name}'), StringStruct('LegalCopyright', '(c) 2026 {COMPANY}'),
StringStruct('OriginalFilename', '{name}.exe'), StringStruct('ProductName', '{PRODUCT}'), StringStruct('ProductVersion', '{VERSION}')])]),
VarFileInfo([VarStruct('Translation', [1033, 1200])])])""", encoding="utf-8")
    return f


def pyinstaller(args):
    r = subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--log-level", "WARN", *args], cwd=WORK)
    if r.returncode:
        sys.exit("PyInstaller failed")


def signtool():
    kits = Path(r"C:\Program Files (x86)\Windows Kits\10\bin")
    found = sorted(kits.glob("*/x64/signtool.exe")) if kits.exists() else []
    return str(found[-1]) if found else shutil.which("signtool")


def sign(files):
    thumb, pfx = os.environ.get("AICL_SIGN_THUMB"), os.environ.get("AICL_SIGN_PFX")
    if not (thumb or pfx):
        print("  (not signed: no certificate set up yet; see packaging\\SIGNING.md)"); return False
    st = signtool()
    if not st:
        print("  (not signed: signtool.exe not found)"); return False
    how = ["/sha1", thumb] if thumb else ["/f", pfx, "/p", os.environ.get("AICL_SIGN_PASS", "")]
    for f in files:
        subprocess.run([st, "sign", *how, "/fd", "SHA256", "/tr", "http://timestamp.digicert.com", "/td", "SHA256", "/d", PRODUCT, str(f)], check=True)
    print(f"  signed {len(files)} file(s)"); return True


def build():
    shutil.rmtree(WORK, ignore_errors=True); WORK.mkdir()
    src = WORK / "src"; src.mkdir()
    for m in MODULES + [x for x in PRO if (HERE / x).exists()]:
        shutil.copy2(HERE / m, src / Path(m).name)
    edition = "Free" if FREE or not (HERE / "pro" / "guard_pro.ps1").exists() else "Pro"
    print(f"Edition: {edition}")
    shutil.copy2(HERE / "lockout_app.pyw", src / "lockout_app_main.py")
    shutil.copy2(HERE / "lockout_approver.pyw", src / "lockout_approver_main.py")
    for e in ("entry_gui.py", "entry_cli.py", "setup_main.py"):
        shutil.copy2(PK / e, src / e)
    ico = str(HERE / "lockout_icon.ico")
    datas = ["--add-data", f"{ico};.", "--add-data", f"{HERE / 'store.json'};."]
    hidden = sum((["--hidden-import", Path(m).stem] for m in MODULES + [x for x in PRO if (HERE / x).exists()]), []) + ["--hidden-import", "lockout_app_main", "--hidden-import", "lockout_approver_main"]
    common = ["--paths", str(src), "--icon", ico, "--distpath", str(WORK / "out"), "--workpath", str(WORK / "tmp"), "--specpath", str(WORK)]
    print("Building AICodeLockout.exe (window + popups)...")
    pyinstaller([*common, *datas, *hidden, "--windowed", "--name", "AICodeLockout", "--version-file", str(version_file("AICodeLockout", PRODUCT)), str(src / "entry_gui.py")])
    print("Building lockout.exe (AI command, Claude hook, MCP plug-in)...")
    pyinstaller([*common, *datas, *hidden, "--console", "--name", "lockout", "--version-file", str(version_file("lockout", PRODUCT + " command")), str(src / "entry_cli.py")])
    # one folder: both programs share the same _internal files
    app = WORK / "AICodeLockout"; shutil.rmtree(app, ignore_errors=True)
    shutil.copytree(WORK / "out" / "AICodeLockout", app)
    for p in (WORK / "out" / "lockout").rglob("*"):
        d = app / p.relative_to(WORK / "out" / "lockout")
        if p.is_dir():
            d.mkdir(exist_ok=True)
        elif not d.exists():
            shutil.copy2(p, d)
    for f in ("install.ps1", "uninstall.ps1", "lockout_icon.ico"):
        shutil.copy2(HERE / f, app / f)
    (app / "version.txt").write_text(VERSION, encoding="ascii")
    (app / "app").mkdir(exist_ok=True)
    for f in [*(HERE / "app").glob("*.ps1"), *([] if FREE else (HERE / "pro").glob("*.ps1"))]:
        shutil.copy2(f, app / "app" / f.name)
    shutil.copy2(HERE / "release" / "READ ME FIRST.txt", app / "READ ME FIRST.txt")
    shutil.copy2(LICENSE, app / "LICENSE.txt"); shutil.copy2(LICENSE, WORK / "LICENSE.txt")
    sign([app / "AICodeLockout.exe", app / "lockout.exe"])
    # nothing personal may ship
    for p in [*app.rglob("*"), *src.glob("*.py")]:
        if p.is_file() and p.suffix.lower() in (".ps1", ".txt", ".json", ".py"):
            t = p.read_text(encoding="utf-8", errors="ignore")
            bad = PERSONAL.search(t)
            if bad:
                sys.exit(f"STOP: '{bad[0]}' is in {p}")
    payload = WORK / "payload.zip"
    with zipfile.ZipFile(payload, "w", zipfile.ZIP_DEFLATED) as z:
        for p in app.rglob("*"):
            if p.is_file():
                z.write(p, p.relative_to(app).as_posix())
    from hashlib import sha256
    setup_source = src / "setup_main.py"
    installer = setup_source.read_text(encoding="utf-8")
    marker = 'PAYLOAD_SHA256 = ""'
    assert installer.count(marker) == 1
    setup_source.write_text(installer.replace(marker, f'PAYLOAD_SHA256 = "{sha256(payload.read_bytes()).hexdigest()}"'),
                            encoding="utf-8")
    print(f"Building {NAME}.exe (one-click installer)...")
    pyinstaller(["--paths", str(src), "--icon", ico, "--distpath", str(WORK / "out"), "--workpath", str(WORK / "tmp"), "--specpath", str(WORK),
                 "--onefile", "--windowed", "--name", NAME, "--version-file", str(version_file(NAME, PRODUCT + " Setup")),
                 "--add-data", f"{payload};.", "--add-data", f"{ico};.", "--add-data", f"{WORK / 'LICENSE.txt'};.",
                 str(src / "setup_main.py")])
    DIST.mkdir(exist_ok=True)
    out = DIST / f"{NAME}.exe"
    try:
        shutil.copy2(WORK / "out" / f"{NAME}.exe", out)
    except PermissionError:   # the old Setup is still open: save the new one next to it
        out = DIST / f"{NAME} (new).exe"; shutil.copy2(WORK / "out" / f"{NAME}.exe", out)
        print(f"  (the old Setup is still open, so this one is saved as '{NAME} (new).exe')")
    sign([out])
    return out, app


if __name__ == "__main__":
    out, app = build()
    print(f"\nDone: {out}  ({out.stat().st_size // (1024 * 1024)} MB)")
