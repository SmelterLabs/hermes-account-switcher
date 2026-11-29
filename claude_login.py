"""Enrol a Claude account into its Hermes-owned login folder, then prove who owns the login.

Usage (a visible console, because the CLI opens a browser and waits for you):
    python claude_login.py <configured-key> | all

Each account uses the absolute directory in local settings, independent of Claude Code's
own ~/.claude. After the browser login completes, the token owner is checked at
Anthropic; a login as the wrong account is discarded so the folder can never hold a mismatched identity.
A verified login is then followed by the account's year-long sign-in (`claude setup-token`), kept only when
Anthropic places it in the same account; an account that already holds a good one is left alone.
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / 'dashboard'))
sys.stdout.reconfigure(encoding='utf-8', errors='replace')


def hermes_python():
    """Hermes's own Python environment, which brings what the plugin's backend needs."""
    from settings import load_settings
    source = load_settings().hermes_source
    sys.path.insert(0, str(source))
    from pm.environments import committed_venv
    return Path(committed_venv(source)) / 'Scripts' / 'python.exe'


try:
    import psutil  # noqa: F401
except ImportError:
    # Started with a Python that is not Hermes's (setup.cmd uses the one Hermes ships with): run again under
    # Hermes's environment, once.
    if os.environ.get('ACCOUNT_SWITCH_RESTARTED'):
        raise SystemExit("Hermes's Python environment was not found; open Hermes once, then run this again.")
    try:
        python = hermes_python()
    except Exception:
        raise SystemExit("Hermes's Python environment was not found; open Hermes once, then run this again.") from None
    raise SystemExit(subprocess.call([str(python), str(Path(__file__).resolve()), *sys.argv[1:]],
                                     env={**os.environ, 'ACCOUNT_SWITCH_RESTARTED': '1'}))

import windows_ops as ops
from switch_core import CLAUDE, SwitchError, WrongAccount


def discard_login(folder):
    """Remove the login the CLI just wrote, and nothing else in the folder."""
    (Path(folder) / '.credentials.json').unlink(missing_ok=True)


def discard_year_token(folder):
    """Remove a year-long sign-in that ran out, is refused or belongs to someone else, and its record."""
    for name in (ops.YEAR_TOKEN_FILE, ops.YEAR_TOKEN_RECORD):
        (Path(folder) / name).unlink(missing_ok=True)


def cli_env(folder):
    env = {k: v for k, v in os.environ.items() if not k.startswith('ANTHROPIC_') and not k.startswith('CLAUDE_')}
    env['CLAUDE_CONFIG_DIR'] = str(folder)
    # Never let the CLI open the default browser: an existing claude.com session there completes the login
    # instantly as WHATEVER account is signed in. BROWSER points at an inert program, so the CLI prints the link.
    env['BROWSER'] = str(Path(os.environ.get('WINDIR', 'C:/Windows')) / 'System32/where.exe')
    return env


class HiddenTerminal:
    """A Windows pseudo console (ConPTY) the user never sees. `claude setup-token` prints nothing unless it
    runs in a terminal, and it prints the token there; inside this one the token is read off its output
    and goes straight into the login folder, never onto the screen."""

    def __init__(self, argv, env, cols=2000, rows=50):
        import ctypes
        import threading
        from ctypes import wintypes as w
        self._c, self._w = ctypes, w
        k32 = self._k32 = ctypes.WinDLL('kernel32', use_last_error=True)

        class COORD(ctypes.Structure):
            _fields_ = [('X', w.SHORT), ('Y', w.SHORT)]

        class STARTUPINFOW(ctypes.Structure):
            _fields_ = [('cb', w.DWORD), ('lpReserved', w.LPWSTR), ('lpDesktop', w.LPWSTR), ('lpTitle', w.LPWSTR),
                        ('dwX', w.DWORD), ('dwY', w.DWORD), ('dwXSize', w.DWORD), ('dwYSize', w.DWORD),
                        ('dwXCountChars', w.DWORD), ('dwYCountChars', w.DWORD), ('dwFillAttribute', w.DWORD),
                        ('dwFlags', w.DWORD), ('wShowWindow', w.WORD), ('cbReserved2', w.WORD),
                        ('lpReserved2', ctypes.c_void_p), ('hStdInput', w.HANDLE), ('hStdOutput', w.HANDLE),
                        ('hStdError', w.HANDLE)]

        class STARTUPINFOEXW(ctypes.Structure):
            _fields_ = [('StartupInfo', STARTUPINFOW), ('lpAttributeList', ctypes.c_void_p)]

        class PROCESS_INFORMATION(ctypes.Structure):
            _fields_ = [('hProcess', w.HANDLE), ('hThread', w.HANDLE), ('dwProcessId', w.DWORD),
                        ('dwThreadId', w.DWORD)]

        k32.CreatePseudoConsole.argtypes = [COORD, w.HANDLE, w.HANDLE, w.DWORD, ctypes.POINTER(ctypes.c_void_p)]
        k32.CreatePseudoConsole.restype = ctypes.c_long
        k32.ClosePseudoConsole.argtypes = [ctypes.c_void_p]
        k32.CreatePipe.argtypes = [ctypes.POINTER(w.HANDLE), ctypes.POINTER(w.HANDLE), ctypes.c_void_p, w.DWORD]
        k32.InitializeProcThreadAttributeList.argtypes = [ctypes.c_void_p, w.DWORD, w.DWORD,
                                                          ctypes.POINTER(ctypes.c_size_t)]
        k32.UpdateProcThreadAttribute.argtypes = [ctypes.c_void_p, w.DWORD, ctypes.c_size_t, ctypes.c_void_p,
                                                  ctypes.c_size_t, ctypes.c_void_p, ctypes.c_void_p]
        k32.CreateProcessW.argtypes = [w.LPCWSTR, w.LPWSTR, ctypes.c_void_p, ctypes.c_void_p, w.BOOL, w.DWORD,
                                       ctypes.c_void_p, w.LPCWSTR, ctypes.c_void_p,
                                       ctypes.POINTER(PROCESS_INFORMATION)]
        k32.ReadFile.argtypes = [w.HANDLE, ctypes.c_void_p, w.DWORD, ctypes.POINTER(w.DWORD), ctypes.c_void_p]
        k32.WriteFile.argtypes = [w.HANDLE, ctypes.c_void_p, w.DWORD, ctypes.POINTER(w.DWORD), ctypes.c_void_p]
        k32.CloseHandle.argtypes = [w.HANDLE]
        k32.WaitForSingleObject.argtypes = [w.HANDLE, w.DWORD]
        k32.TerminateProcess.argtypes = [w.HANDLE, w.UINT]

        in_r, in_w, out_r, out_w = w.HANDLE(), w.HANDLE(), w.HANDLE(), w.HANDLE()
        if not (k32.CreatePipe(ctypes.byref(in_r), ctypes.byref(in_w), None, 0)
                and k32.CreatePipe(ctypes.byref(out_r), ctypes.byref(out_w), None, 0)):
            raise ctypes.WinError(ctypes.get_last_error())
        self._hpc = ctypes.c_void_p()
        if k32.CreatePseudoConsole(COORD(cols, rows), in_r, out_w, 0, ctypes.byref(self._hpc)):
            raise OSError('Windows could not create a pseudo console')
        size = ctypes.c_size_t()
        k32.InitializeProcThreadAttributeList(None, 1, 0, ctypes.byref(size))
        self._attrs = ctypes.create_string_buffer(size.value)
        if not (k32.InitializeProcThreadAttributeList(self._attrs, 1, 0, ctypes.byref(size))
                and k32.UpdateProcThreadAttribute(self._attrs, 0, 0x00020016, self._hpc,  # ..._PSEUDOCONSOLE
                                                  ctypes.sizeof(ctypes.c_void_p), None, None)):
            raise ctypes.WinError(ctypes.get_last_error())
        info = STARTUPINFOEXW()
        info.StartupInfo.cb = ctypes.sizeof(STARTUPINFOEXW)
        # STARTF_USESTDHANDLES with no handles: otherwise the child takes this script's own redirected
        # handles instead of the pseudo console's.
        info.StartupInfo.dwFlags = 0x100
        info.lpAttributeList = ctypes.cast(self._attrs, ctypes.c_void_p)
        block = ctypes.create_unicode_buffer(''.join(f'{k}={v}\0' for k, v in sorted(env.items())) + '\0')
        self._pi = PROCESS_INFORMATION()
        line = ctypes.create_unicode_buffer(subprocess.list2cmdline(argv))
        # EXTENDED_STARTUPINFO_PRESENT | CREATE_UNICODE_ENVIRONMENT
        if not k32.CreateProcessW(None, line, None, None, False, 0x00080000 | 0x00000400, block, None,
                                  ctypes.byref(info), ctypes.byref(self._pi)):
            raise ctypes.WinError(ctypes.get_last_error())
        k32.CloseHandle(in_r)
        k32.CloseHandle(out_w)
        self._in, self._out, self._data = in_w, out_r, b''
        threading.Thread(target=self._pump, daemon=True).start()

    def _pump(self):
        buf, got = self._c.create_string_buffer(8192), self._w.DWORD()
        while self._k32.ReadFile(self._out, buf, 8192, self._c.byref(got), None) and got.value:
            self._data += buf.raw[:got.value]

    def text(self):
        """What the terminal showed, without its control sequences."""
        raw = self._data.decode('utf-8', 'replace')
        return re.sub(r'\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b[()=>][0-9A-Za-z]?', ' ', raw)

    def type(self, text):
        data = text.encode('utf-8')
        self._k32.WriteFile(self._in, data, len(data), self._c.byref(self._w.DWORD()), None)

    def running(self):
        return self._k32.WaitForSingleObject(self._pi.hProcess, 0) == 0x102  # WAIT_TIMEOUT

    def close(self):
        if self.running():
            self._k32.TerminateProcess(self._pi.hProcess, 1)
        self._k32.ClosePseudoConsole(self._hpc)
        for handle in (self._in, self._pi.hProcess, self._pi.hThread):
            self._k32.CloseHandle(handle)


AUTHORIZE = re.compile(r'https://claude\.ai/\S*oauth/authorize\S*|https://claude\.com/\S*oauth/authorize\S*')
YEAR_TOKEN = re.compile(r'sk-ant-oat01-[A-Za-z0-9_-]{40,}')
# How long one browser approval may take before the step gives up and says so.
APPROVAL_SECONDS = 600


def note(key, text):
    """One line in the sign-in log, for finding out afterwards what happened. Never a token, code or link."""
    try:
        path = ops.ROOT / 'logs' / 'account-switcher-sign-in.log'
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, 'a', encoding='utf-8') as handle:
            handle.write(f'{time.strftime("%Y-%m-%d %H:%M:%S")} {key}: {text}\n')
    except OSError:
        pass


def wait_for(terminal, pattern, seconds):
    """The first match in the hidden terminal's output. Claude Code can exit before the last of its output
    has been read, so after it exits the output is read once more."""
    end = time.time() + seconds
    while time.time() < end:
        found = pattern.search(terminal.text())
        if found:
            return found.group(0)
        if not terminal.running():
            time.sleep(1)
            found = pattern.search(terminal.text())
            return found and found.group(0)
        time.sleep(0.3)
    return None


class LinkCatcher:
    """What Claude Code is given as its browser. It opens nothing (an open browser that is already signed in
    would approve as whoever that is); it keeps the link Claude Code wanted to open. That link sends the
    browser back to Claude Code on this PC, so the approval finishes by itself, with no code to paste."""

    def __init__(self):
        self.folder = Path(tempfile.mkdtemp(prefix='claude-sign-in-'))
        self.file = self.folder / 'link.txt'
        recorder = self.folder / 'keep_link.py'
        recorder.write_text('import sys\nopen(sys.argv[1], "w", encoding="utf-8").write(" ".join(sys.argv[2:]))\n',
                            encoding='utf-8')
        self.command = self.folder / 'browser.cmd'
        self.command.write_text(f'@"{sys.executable}" "{recorder}" "{self.file}" %*\r\n', encoding='utf-8')

    def link(self, seconds):
        end = time.time() + seconds
        while time.time() < end:
            try:
                found = AUTHORIZE.search(self.file.read_text(encoding='utf-8'))
            except OSError:
                found = None
            if found:
                return found.group(0)
            time.sleep(0.3)
        return None

    def close(self):
        shutil.rmtree(self.folder, ignore_errors=True)


def key_pressed(wanted):
    """True when one of ``wanted`` was pressed in this window since the last look; other keys are dropped."""
    try:
        import msvcrt
    except ImportError:
        return False
    pressed = False
    while msvcrt.kbhit():
        pressed = msvcrt.getwch().lower() in wanted or pressed
    return pressed


def looks_like_link(text):
    return text.lower().startswith(('http', 'claude.ai', 'claude.com')) or 'oauth/authorize' in text


def approve(key, terminal, catcher, finished):
    """Walk the person through one browser approval for the Claude Code command in ``terminal``.
    True once ``finished()`` says the command got what it needed."""
    email = CLAUDE[key][1]
    auto = catcher.link(20)
    manual = wait_for(terminal, AUTHORIZE, 5 if auto else 60)
    if not (auto or manual):
        print('FAILED: Claude Code did not give a sign-in link.')
        note(key, 'no sign-in link')
        return False
    if auto:
        subprocess.run(['clip.exe'], input=auto, text=True)
        print(f'\nA sign-in link is on your CLIPBOARD. Open a PRIVATE browser window (Ctrl+Shift+N), press Ctrl+V in '
              f'the address bar and Enter, sign in as {email}, and click Authorize.\n'
              'If the sign-in page emails you a code, type that code into the browser page, not here.\n'
              'This window carries on by itself once you click Authorize: nothing to type here.\n'
              '(Only if, after Authorize, the page shows a code to copy, press C here.)')
        note(key, 'waiting for approval through the browser return link')
        key_pressed(('c',))  # keys pressed before the link was shown do not count
        end = time.time() + APPROVAL_SECONDS
        while time.time() < end:
            if finished():
                return True
            if not terminal.running():
                time.sleep(1)
                return finished()
            if key_pressed(('c',)):
                break
            time.sleep(0.3)
        else:
            print('FAILED: no approval arrived within ten minutes.')
            note(key, 'approval timed out')
            return False
    if not manual:
        print('FAILED: Claude Code gave no link for signing in with a code.')
        note(key, 'no code link')
        return False
    subprocess.run(['clip.exe'], input=manual, text=True)
    print(f'\nA {"different " if auto else ""}sign-in link is on your CLIPBOARD. Open it in the PRIVATE browser window '
          f'(Ctrl+V in the address bar, Enter), sign in as {email}, click Authorize, and COPY the code the page shows.')
    note(key, 'waiting for a pasted code')
    for attempt in range(3):
        try:
            code = input('Then paste that code here (Ctrl+V or right-click) and press Enter: ').strip()
        except (KeyboardInterrupt, EOFError):
            print('\nCancelled.')
            note(key, 'cancelled at the code prompt')
            return False
        if looks_like_link(code):
            print('That is the sign-in link, not the code. Paste the link into the private browser window\'s address '
                  'bar first; the page then shows the code to copy.')
            subprocess.run(['clip.exe'], input=manual, text=True)
            note(key, 'a link was pasted instead of the code')
            continue
        if code:
            break
        print('Nothing was pasted.')
    else:
        print('FAILED: no code was pasted.')
        note(key, 'no code after three tries')
        return False
    # The code and the Enter go separately, so Claude Code's input box cannot take the Enter as part of a paste.
    terminal.type(code)
    time.sleep(0.5)
    terminal.type('\r')
    end = time.time() + 120
    while time.time() < end:
        if finished():
            return True
        if not terminal.running():
            time.sleep(1)
            return finished()
        time.sleep(0.3)
    return finished()


def run_claude(key, args):
    """Claude Code in a hidden terminal with its browser caught, or None (and the reason printed)."""
    exe = ops.claude_cli()
    if not exe:
        print('FAILED: the claude command was not found; install Claude Code first.')
        note(key, 'no claude command')
        return None, None
    catcher = LinkCatcher()
    env = cli_env(ops.claude_dir(key))
    env['BROWSER'] = str(catcher.command)
    try:
        return HiddenTerminal([exe, *args], env), catcher
    except OSError as exc:
        catcher.close()
        print(f'FAILED: Claude Code could not be started ({type(exc).__name__}).')
        note(key, f'start failed {type(exc).__name__}')
        return None, None


def make_year_token(key):
    """Mint the account's year-long sign-in with `claude setup-token`, keep it only if it belongs to the same
    Anthropic account as the folder's own verified login, and confirm it with Anthropic as a switch would.
    Returns None when it is stored and verified, else the reason it is not."""
    email = CLAUDE[key][1]
    folder = ops.claude_dir(key)
    print(f'\nNow the year-long sign-in for Claude as {email}, so it does not need signing in again for a year.')
    note(key, 'year-long sign-in started')
    terminal, catcher = run_claude(key, ['setup-token'])
    if terminal is None:
        return 'Claude Code could not be started'
    found = []

    def finished():
        if not found:
            match = YEAR_TOKEN.search(terminal.text())
            if match:
                found.append(match.group(0))
        return bool(found)
    try:
        approved = approve(key, terminal, catcher, finished)
    finally:
        terminal.close()
        catcher.close()
    if not approved:
        note(key, 'year-long sign-in not handed over')
        return 'Claude Code did not hand over a year-long sign-in'
    token = found[0]
    try:
        minted = ops._token_organization(token)
        known = ops._token_organization(ops._credentials(key)['accessToken'])
    except Exception as exc:
        code = getattr(exc, 'code', None)
        note(key, f'organization check failed {code or type(exc).__name__}')
        return f'Anthropic could not check it ({f"HTTP {code}" if isinstance(code, int) else type(exc).__name__})'
    if not minted or minted != known:
        note(key, 'year-long sign-in belongs to another account')
        return f'it was made for another account than {email} (sign in as {email} in a private window)'
    (folder / ops.YEAR_TOKEN_FILE).write_text(token, encoding='utf-8')
    ops.record_year_token(key, minted)
    try:
        method = ops.claude_identity(key)['method']
    except SwitchError as exc:
        method, reason = None, str(exc)
    if method != 'year token':
        discard_year_token(folder)
        note(key, 'stored year-long sign-in did not verify; removed')
        return f'it was stored but did not verify ({reason if method is None else method}); it was removed'
    note(key, 'year-long sign-in stored and verified')
    return None


def year_token_state(key):
    """``ok`` (good and recorded), ``none``, ``unchecked`` (only a verified login can vouch for it) or
    ``unknown`` (Anthropic could not be asked). A token made outside this plugin is recorded once the
    folder's own login proves it is the same account; a dead or foreign one is removed."""
    if not ops.year_token(key):
        return 'none'
    try:
        ops.claude_identity(key)
    except (ops.YearTokenDead, WrongAccount) as exc:
        print(f'{exc}\nThat year-long sign-in was removed; a new one is made below.')
        discard_year_token(ops.claude_dir(key))
        return 'none'
    except ops.YearTokenUnchecked:
        return 'unchecked'
    except SwitchError as exc:
        print(f'The year-long sign-in could not be checked: {exc}')
        return 'unknown'
    if not ops.year_token_record(key):
        try:
            ops.record_year_token(key, ops._token_organization(ops.year_token(key)),
                                  created=(ops.claude_dir(key) / ops.YEAR_TOKEN_FILE).stat().st_mtime)
        except Exception as exc:
            print(f'The year-long sign-in could not be recorded just now ({type(exc).__name__}); run this again.')
            return 'unknown'
    return 'ok'


def good_until(key):
    return time.strftime('%b %d, %Y', time.localtime(ops.year_token_ends(key)))


def enrol(key):
    """Give one account a verified year-long sign-in. Returns the line for the summary."""
    email = CLAUDE[key][1]
    folder = ops.claude_dir(key)
    folder.mkdir(parents=True, exist_ok=True)
    print(f'\n=== Claude as {email} ===')
    state = year_token_state(key)
    if state == 'ok':
        line = f'OK: already has a year-long sign-in, good until {good_until(key)}'
        print(line)
        return line
    if state == 'unknown':
        line = 'FAILED: its year-long sign-in could not be checked with Anthropic just now; run this again'
        print(line)
        return line
    try:
        ops._login_identity(key)
    except SwitchError:
        problem = sign_in(key)
        if problem:
            line = f'FAILED: {problem}'
            print(line)
            return line
    if state == 'unchecked' and year_token_state(key) == 'ok':
        line = f'OK: year-long sign-in checked, good until {good_until(key)}'
        print(line)
        return line
    problem = make_year_token(key)
    line = f'FAILED: no year-long sign-in, because {problem}' if problem else \
        f'OK: year-long sign-in stored and verified with Anthropic, good until {good_until(key)}'
    print(line)
    return line


def sign_in(key):
    """The folder's own (four-week) login, which must prove the account before a year-long sign-in is made.
    Returns None when it is in place and verified, else the reason it is not."""
    email = CLAUDE[key][1]
    folder = ops.claude_dir(key)
    print(f'First a normal sign-in for Claude as {email}.')
    note(key, 'normal sign-in started')
    path = folder / '.credentials.json'
    before = path.stat().st_mtime if path.exists() else None
    # Claude Code's login runs in a hidden terminal too: run in this window, it changes the window's keyboard
    # mode and a code pasted at this script's prompt is lost.
    terminal, catcher = run_claude(key, ['auth', 'login', '--claudeai', '--email', email])
    if terminal is None:
        return 'Claude Code could not be started'

    def finished():
        # Claude Code may stay open after a successful login, so the new login file is what counts.
        try:
            cred = ops._credentials(key, attempts=2, pause=0.1)
        except ops.CredentialsUnreadable:
            return False
        changed = path.exists() and path.stat().st_mtime != before
        return changed and bool(cred.get('accessToken') and cred.get('refreshToken'))
    try:
        approved = approve(key, terminal, catcher, finished)
    finally:
        terminal.close()
        catcher.close()
    if not approved:
        note(key, 'normal sign-in not completed')
        return 'the normal sign-in did not complete'
    try:
        ops._login_identity(key)
    except WrongAccount as exc:
        # The folder may never hold a login for another account: a switch would hand it to Hermes as this one.
        discard_login(folder)
        note(key, 'normal sign-in was another account; discarded')
        return f'{exc} That login was discarded'
    except SwitchError as exc:
        note(key, 'normal sign-in did not verify')
        return str(exc)
    print(f'OK: normal sign-in verified for {email}.')
    note(key, 'normal sign-in verified')
    return None


if __name__ == '__main__':
    choice = sys.argv[1] if len(sys.argv) > 1 else 'all'
    keys = list(CLAUDE) if choice == 'all' else [choice]
    if any(k not in CLAUDE for k in keys):
        raise SystemExit('Choose one configured Claude account key or all.')
    results = {k: enrol(k) for k in keys}
    print('\nSummary:')
    for key, line in results.items():
        print(f'  Claude as {CLAUDE[key][1]}: {line}')
    if any(line.startswith('FAILED') for line in results.values()):
        print('\nRun the same command again for the accounts that FAILED; the ones marked OK are skipped.')
