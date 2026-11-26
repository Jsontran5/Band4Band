"""Opt-in per-user Windows bookmark handler; only an exact open URI is accepted."""
from pathlib import Path
import os
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
KEY = r'Software\Classes\personalfinance'


def command():
    pythonw = ROOT / '.venv' / 'Scripts' / 'pythonw.exe'
    handler = Path(__file__).resolve()
    if not pythonw.is_file() or not (ROOT / 'dist' / 'index.html').is_file():
        raise RuntimeError('Run Setup Finance.cmd first.')
    # No shell interpretation of untrusted URI input.
    return f'"{pythonw}" "{handler}" "%1"'


def owned_registry():
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY) as key:
            owner = winreg.QueryValueEx(key, 'FinanceLauncherRoot')[0]
            if owner != str(ROOT):
                raise RuntimeError('This URL handler belongs to another installation.')
    except FileNotFoundError:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY):
                raise RuntimeError('The personalfinance protocol belongs to another application.')
        except FileNotFoundError:
            return False
    return True


def install():
    import winreg
    value = command()
    owned_registry()
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, KEY) as key:
        winreg.SetValueEx(key, '', 0, winreg.REG_SZ, 'URL:Personal Finance')
        winreg.SetValueEx(key, 'URL Protocol', 0, winreg.REG_SZ, '')
        winreg.SetValueEx(key, 'FinanceLauncherRoot', 0, winreg.REG_SZ, str(ROOT))
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, KEY + r'\DefaultIcon') as key:
        winreg.SetValueEx(key, '', 0, winreg.REG_SZ, f'"{ROOT / ".venv/Scripts/python.exe"}",0')
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, KEY + r'\shell\open\command') as key:
        winreg.SetValueEx(key, '', 0, winreg.REG_SZ, value)
    print('Installed personalfinance://open for this Windows user.')


def uninstall():
    import winreg
    if owned_registry():
        for suffix in (r'\shell\open\command', r'\shell\open', r'\shell', r'\DefaultIcon', ''):
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, KEY + suffix)
    print('Removed the Personal Finance URL handler.')


def activate(uri):
    if uri.lower() not in {'personalfinance://open', 'personalfinance://open/'}:
        raise ValueError('Only personalfinance://open is supported.')
    python = ROOT / '.venv' / 'Scripts' / 'python.exe'
    if not python.is_file() or not (ROOT / 'dist' / 'index.html').is_file():
        raise RuntimeError('Run Setup Finance.cmd first.')
    # Direct script activation may start with System32 as its working directory.
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from finance.instance import running_url
    url = running_url()
    if url:
        import webbrowser
        webbrowser.open(url)
        return
    subprocess.Popen([str(python), '-m', 'finance'], cwd=ROOT,
                     creationflags=subprocess.CREATE_NEW_CONSOLE, shell=False)


def main():
    try:
        if os.name != 'nt':
            raise RuntimeError('This bookmark handler is for Windows.')
        if len(sys.argv) != 2:
            raise ValueError('Use install, uninstall, or personalfinance://open.')
        action = sys.argv[1]
        if action == 'install':
            install()
        elif action == 'uninstall':
            uninstall()
        else:
            activate(action)
    except (OSError, RuntimeError, ValueError):
        message = 'Personal Finance could not open. Run Setup Finance.cmd, reinstall the bookmark handler, and use only personalfinance://open.'
        if Path(sys.executable).stem.lower() == 'pythonw':
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, message, 'Personal Finance', 0x10)
        else:
            print(message, file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
