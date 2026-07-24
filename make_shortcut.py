"""
Creates a Windows Desktop shortcut for YTDownloader Pro pointing at run.bat,
using static/img/favicon.ico as the icon. Windows only (requires pywin32 + winshell).
"""
import os
import sys
from pathlib import Path

def main():
    if sys.platform != "win32":
        print("Shortcut creation hanya didukung di Windows.")
        return

    try:
        import winshell
        from win32com.client import Dispatch
    except ImportError:
        print("Install dependensi dulu: pip install pywin32 winshell")
        return

    base_dir = Path(__file__).resolve().parent
    target = base_dir / "run.bat"
    icon = base_dir / "static" / "img" / "favicon.ico"
    desktop = Path(winshell.desktop())
    shortcut_path = desktop / "YTDownloader Pro.lnk"

    shell = Dispatch("WScript.Shell")
    shortcut = shell.CreateShortCut(str(shortcut_path))
    shortcut.Targetpath = str(target)
    shortcut.WorkingDirectory = str(base_dir)
    if icon.exists():
        shortcut.IconLocation = str(icon)
    shortcut.save()

    print(f"Shortcut dibuat di: {shortcut_path}")


if __name__ == "__main__":
    main()
