"""
AIBark Client - PyInstaller EXE build helper.

Auto-detects PySide6 binaries and constructs correct PyInstaller args.
Called by build-exe.bat.
"""

import os
import sys
import glob
import shutil
import subprocess

if sys.platform == 'win32':
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')


def build():
    print("=" * 60)
    print("  AIBark Client - PyInstaller EXE Build")
    print("=" * 60)
    print()

    for d in ('build', 'dist'):
        if os.path.isdir(d):
            print(f"[clean] removing {d}/")
            shutil.rmtree(d, ignore_errors=True)

    print()
    print("[build] Constructing PyInstaller command...")

    pyinstaller_args = [
        '--onefile',
        '--name', 'aibark',
        '--add-data', 'config/client.json;config',
        '--hidden-import', 'PySide6.QtWidgets',
        '--hidden-import', 'PySide6.QtCore',
        '--hidden-import', 'PySide6.QtGui',
        '--hidden-import', 'PySide6.QtNetwork',
        '--hidden-import', 'httpx',
        '--hidden-import', 'httpx._transports',
        '--hidden-import', 'httpx._transports.default',
        '--hidden-import', 'httpcore',
        '--hidden-import', 'h11',
        '--hidden-import', 'anyio',
        '--hidden-import', 'anyio._backends',
        '--hidden-import', 'anyio._backends._asyncio',
        '--collect-all', 'PySide6',
        '--console',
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
    print("[info] Copying config files to dist/...")
    os.makedirs('dist/config', exist_ok=True)
    if os.path.exists('config/client.json'):
        shutil.copy2('config/client.json', 'dist/config/')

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
        print("    GUI mode:")
        print("      1. Copy dist/ folder to target directory")
        print("      2. Edit config/client.json (set server_url and user_key)")
        print("      3. Run aibark.exe (starts in system tray)")
        print()
        print("    CLI mode:")
        print("      aibark.exe sync              # Incremental sync")
        print("      aibark.exe sync --full       # Full sync")
        print("      aibark.exe list              # List recent messages")
        print("      aibark.exe list -g alerts    # List by group")
        print("      aibark.exe groups            # List all groups")
        print()
        print("=" * 60)
    else:
        print("[ERROR] Output file not found, build may have failed")
        return 1

    return 0


if __name__ == '__main__':
    sys.exit(build())
