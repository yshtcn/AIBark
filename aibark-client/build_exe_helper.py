"""
AIBark Client - PyInstaller EXE build helper.

Uses pywebview + pystray for a lightweight WebView shell.
Called by build-exe.bat.
"""

import os
import sys
import shutil
import subprocess

if sys.platform == 'win32':
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')


def _check_exe_locked(exe_path):
    """Check if the target exe is locked (running or held by another process)."""
    if not os.path.exists(exe_path):
        return False
    try:
        with open(exe_path, 'a'):
            pass
        return False
    except (PermissionError, OSError):
        return True


def build():
    print("=" * 60)
    print("  AIBark Client - PyInstaller EXE Build")
    print("=" * 60)
    print()

    exe_name = 'aibark.exe' if sys.platform == 'win32' else 'aibark'
    exe_path = os.path.join('dist', exe_name)
    if _check_exe_locked(exe_path):
        print(f"[ERROR] {exe_path} is locked (probably still running).")
        print("        Please close the running AIBark client first, then retry.")
        return 1

    for d in ('build', 'dist'):
        if os.path.isdir(d):
            print(f"[clean] removing {d}/")
            shutil.rmtree(d, ignore_errors=True)

    print()
    print("[build] Constructing PyInstaller command...")

    version_json = os.path.join(os.path.dirname(__file__) or '.', 'version.json')
    if not os.path.exists(version_json):
        print(f"[WARN] version.json not found at {version_json}, version will show 'unknown'")

    pyinstaller_args = [
        '--onefile',
        '--noconsole',
        '--name', 'aibark',
        '--add-data', f'{version_json}{os.pathsep}.',
        '--hidden-import', 'webview',
        '--hidden-import', 'webview.platforms.edgechromium',
        '--hidden-import', 'pystray',
        '--hidden-import', 'pystray._win32',
        '--hidden-import', 'PIL',
        '--hidden-import', 'PIL.Image',
        '--hidden-import', 'PIL.ImageDraw',
        '--hidden-import', 'PIL.ImageFont',
        '--hidden-import', 'httpx',
        '--hidden-import', 'httpx._transports',
        '--hidden-import', 'httpx._transports.default',
        '--hidden-import', 'httpcore',
        '--hidden-import', 'h11',
        '--hidden-import', 'anyio',
        '--hidden-import', 'anyio._backends',
        '--hidden-import', 'anyio._backends._asyncio',
        '--hidden-import', 'clr_loader',
        '--hidden-import', 'pythonnet',
        '--hidden-import', 'winotify',
    ]

    pyinstaller_args.append('main.py')

    print("[build] Running PyInstaller, please wait...")
    print()

    cmd = [sys.executable, '-m', 'PyInstaller'] + pyinstaller_args
    result = subprocess.run(cmd)

    if result.returncode != 0:
        print()
        print("[ERROR] Build failed! Check error messages above.")
        return result.returncode

    print()
    exe_name = 'aibark.exe' if sys.platform == 'win32' else 'aibark'
    exe_path = os.path.join('dist', exe_name)
    if os.path.exists(exe_path):
        size_mb = os.path.getsize(exe_path) / (1024 * 1024)
        print()
        print("=" * 60)
        print("  Build complete!")
        print("=" * 60)
        print()
        print(f"  Output: {exe_path}")
        print(f"  Size:   {size_mb:.1f} MB")
        print()
        print("  Usage:")
        print("    1. Run aibark.exe")
        print("    2. On first launch, the setup dialog will guide you to")
        print("       configure server_url and user_key")
        print("    3. App starts in system tray after setup")
        print()
        print("  Prerequisites: Microsoft Edge WebView2 Runtime")
        print("  (pre-installed on Windows 10/11)")
        print("=" * 60)
    else:
        print("[ERROR] Output file not found, build may have failed")
        return 1

    return 0


if __name__ == '__main__':
    sys.exit(build())
