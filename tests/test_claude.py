"""Claude account stores, identity and the post-restart rules. Hermetic: temp homes, fake CLI, fake Anthropic."""
import json
import sys
import time
from pathlib import Path
from types import SimpleNamespace
import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / 'dashboard'))
import windows_ops as ops
from switch_core import SwitchError


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(ops, 'ROOT', tmp_path)
    monkeypatch.setattr(ops, 'CLAUDE_AUTH', tmp_path / 'claude-auth')
    monkeypatch.setattr(ops, 'runtime_python', lambda: tmp_path / 'fixture-python.exe')
    (tmp_path / 'config.yaml').write_text('{}', encoding='utf-8')
    (tmp_path / '.env').write_text('OTHER_KEY=keep-me\n', encoding='utf-8')
    for name in ('beta', 'alpha'):
        (tmp_path / 'profiles' / name).mkdir(parents=True)
        (tmp_path / 'profiles' / name / 'config.yaml').write_text('{}', encoding='utf-8')
    (tmp_path / 'profiles' / 'beta' / '.env').write_text('export QUOTED="x"\n', encoding='utf-8')
    # env_set.py is a Hermes-venv subprocess in production; emulate its .env edit here.
    def fake_command(args, timeout=60, home=None):
        if args[1:5] == ['-m', 'hermes_cli.main', 'config', 'set']:
            # The provider's per-profile setting: written to the same folder as the variable (test_live_switch).
            assert args[5] == ops.CLAUDE_SETTING
            return
        assert args[1] == str(ops.ENV_SET) and args[2] == ops.CLAUDE_VAR
        path = Path(home) / '.env'
        lines = [l for l in (path.read_text(encoding='utf-8').splitlines() if path.exists() else [])
                 if not l.startswith(ops.CLAUDE_VAR + '=')]
        if args[3] != '--remove':
            lines.append(f'{ops.CLAUDE_VAR}={args[3]}')
        path.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    monkeypatch.setattr(ops, 'command', fake_command)
    with ops.bound_settings():
        yield tmp_path


def login(key, email, expires_in=3600, cached=None):
    folder = ops.claude_dir(key)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / '.credentials.json').write_text(json.dumps({'claudeAiOauth': {
        'accessToken': f'fixture-access-{key}', 'refreshToken': 'fixture-refresh',
        'expiresAt': int((time.time() + expires_in) * 1000)}}), encoding='utf-8')
    (folder / '.claude.json').write_text(json.dumps({'oauthAccount': {'emailAddress': cached or email}}), encoding='utf-8')


def test_selection_is_unset_until_every_store_names_one_folder(home):
    assert ops.claude_selection()['state'] == 'unset'
    ops.apply_claude('gmail')
    state = ops.claude_selection()
    assert state == {'selected': 'gmail', 'state': 'set', 'stores': {home.name: 'gmail', 'alpha': 'gmail', 'beta': 'gmail'}}
    assert 'OTHER_KEY=keep-me' in (home / '.env').read_text() and 'QUOTED' in (home / 'profiles/beta/.env').read_text()
    # The value the plugin reads must resolve to the Hermes-owned folder.
    assert Path(ops.env_values(home)[ops.CLAUDE_VAR]).resolve() == ops.claude_dir('gmail').resolve()


def test_disagreeing_or_foreign_stores_are_mixed_not_guessed(home):
    ops.apply_claude('gmail')
    (home / 'profiles/alpha/.env').write_text(f'{ops.CLAUDE_VAR}=C:/somewhere/else\n', encoding='utf-8')
    assert ops.claude_selection()['state'] == 'mixed'
    (home / 'profiles/alpha/.env').write_text('', encoding='utf-8')
    assert ops.claude_selection()['state'] == 'mixed'


def test_unset_removes_the_variable_everywhere(home):
    ops.apply_claude('work')
    ops.apply_claude('unset')
    assert ops.claude_selection()['state'] == 'unset'
    assert 'OTHER_KEY=keep-me' in (home / '.env').read_text()


def test_apply_refuses_when_readback_disagrees(home, monkeypatch):
    monkeypatch.setattr(ops, 'claude_selection', lambda: {'selected': 'gmail', 'state': 'set', 'stores': {}})
    with pytest.raises(SwitchError, match='readback'):
        ops.apply_claude('work')


def test_accounts_summary_never_carries_tokens(home):
    login('anthropic', 'first@example.invalid')
    rows = ops.claude_accounts()
    assert [r['key'] for r in rows] == ['anthropic', 'gmail', 'work']
    assert rows[0]['logged_in'] is True and rows[1]['logged_in'] is False
    assert 'fixture-access' not in json.dumps(rows)


def test_a_locked_or_half_written_login_reads_as_unreadable_not_signed_out(home, monkeypatch):
    # Claude Code rewrites .credentials.json when it refreshes a token; on Windows a reader can catch it locked.
    login('anthropic', 'first@example.invalid')
    (ops.claude_dir('gmail')).mkdir(parents=True, exist_ok=True)
    (ops.claude_dir('gmail') / '.credentials.json').write_text('{"claudeAiOauth": {"accessTo', encoding='utf-8')
    monkeypatch.setattr(ops.time, 'sleep', lambda seconds: None)
    rows = {r['key']: r for r in ops.claude_accounts()}
    assert rows['anthropic']['logged_in'] is True and rows['anthropic']['unreadable'] is False
    assert rows['gmail']['logged_in'] is False and rows['gmail']['unreadable'] is True
    # No file at all is a missing login, not an unreadable one.
    assert rows['work']['logged_in'] is False and rows['work']['unreadable'] is False


def test_a_login_file_caught_mid_write_is_read_again_before_giving_up(home, monkeypatch):
    login('gmail', 'second@example.invalid')
    good = (ops.claude_dir('gmail') / '.credentials.json').read_text(encoding='utf-8')
    real_read = Path.read_text
    reads = []

    def locked_once(self, *args, **kwargs):
        if self.name == '.credentials.json':
            reads.append(1)
            if len(reads) == 1:
                raise PermissionError('fixture: file is locked by another process')
            return good
        return real_read(self, *args, **kwargs)
    monkeypatch.setattr(Path, 'read_text', locked_once)
    monkeypatch.setattr(ops.time, 'sleep', lambda seconds: None)
    assert ops._credentials('gmail')['accessToken'] == 'fixture-access-gmail'
    assert len(reads) == 2


def test_identity_says_recheck_not_sign_in_when_the_login_is_unreadable(home, monkeypatch):
    login('gmail', 'second@example.invalid')
    monkeypatch.setattr(ops, '_credentials', lambda key, **kw: (_ for _ in ()).throw(ops.CredentialsUnreadable(key)))
    with pytest.raises(SwitchError) as e:
        ops.claude_identity('gmail')
    assert 'could not be read just now' in str(e.value) and 'recheck' in str(e.value)
    assert 'is missing' not in str(e.value)


def test_identity_unreadable_after_the_refresh_handshake_says_recheck(home, monkeypatch):
    login('anthropic', 'first@example.invalid', expires_in=-10)
    monkeypatch.setattr(ops.time, 'sleep', lambda seconds: None)

    def refresh_leaves_half_a_file(key):
        (ops.claude_dir(key) / '.credentials.json').write_text('{"claudeAi', encoding='utf-8')
    monkeypatch.setattr(ops, '_handshake', refresh_leaves_half_a_file)
    with pytest.raises(SwitchError, match='could not be read just now'):
        ops.claude_identity('anthropic')


def test_identity_uses_token_owner_not_cached_label(home, monkeypatch):
    login('gmail', 'second@example.invalid', cached='wrong-label@example.invalid')
    monkeypatch.setattr(ops, '_oauth_profile', lambda token: 'second@example.invalid')
    assert ops.claude_identity('gmail') == {'email': 'second@example.invalid', 'method': 'token'}


def test_one_network_blip_does_not_read_as_an_unverifiable_login(home, monkeypatch):
    # Seen on the test machine: about one identity check in seven failed to reach Anthropic and passed on
    # the next try, which would have refused a switch for nothing.
    login('gmail', 'second@example.invalid')
    monkeypatch.setattr(ops.time, 'sleep', lambda seconds: None)
    calls = []

    def flaky(token):
        calls.append(1)
        if len(calls) == 1:
            raise OSError('fixture network blip')
        return 'second@example.invalid'
    monkeypatch.setattr(ops, '_oauth_profile', flaky)
    assert ops.claude_identity('gmail') == {'email': 'second@example.invalid', 'method': 'token'}
    assert len(calls) == 2

    def down(token):
        calls.append(1)
        raise OSError('fixture outage')
    calls.clear()
    monkeypatch.setattr(ops, '_oauth_profile', down)
    with pytest.raises(SwitchError, match=r'could not be verified with Anthropic \(Anthropic could not be reached \(OSError\)\)'):
        ops.claude_identity('gmail')
    assert len(calls) == 2


def test_identity_names_an_http_refusal_without_its_text(home, monkeypatch):
    import urllib.error
    login('gmail', 'second@example.invalid')

    def refused(token):
        raise urllib.error.HTTPError('https://api.anthropic.com', 401, 'private-reason-text', {}, None)
    monkeypatch.setattr(ops, '_oauth_profile', refused)
    monkeypatch.setattr(ops.time, 'sleep', lambda s: None)
    with pytest.raises(SwitchError) as e:
        ops.claude_identity('gmail')
    assert '(Anthropic answered HTTP 401)' in str(e.value) and 'private-reason-text' not in str(e.value)


def test_identity_rejects_wrong_owner_without_leaking(home, monkeypatch):
    login('gmail', 'second@example.invalid')
    monkeypatch.setattr(ops, '_oauth_profile', lambda token: 'someone@example.invalid')
    with pytest.raises(SwitchError) as e:
        ops.claude_identity('gmail')
    assert 'fixture-access' not in str(e.value)
    assert 'someone@example.invalid, not second@example.invalid' in str(e.value)


def test_identity_missing_login_names_the_helper(home):
    with pytest.raises(SwitchError, match='setup.cmd claude work'):
        ops.claude_identity('work')


def test_expired_token_gets_one_handshake_then_refuses_cached_label(home, monkeypatch):
    login('anthropic', 'first@example.invalid', expires_in=-10)
    calls = []
    monkeypatch.setattr(ops, '_handshake', lambda key: calls.append(key))
    monkeypatch.setattr(ops, '_oauth_profile', lambda token: pytest.fail('expired token must not be sent'))
    with pytest.raises(SwitchError, match=r'\(its sign-in had expired and Claude Code did not renew it\)'):
        ops.claude_identity('anthropic')
    assert calls == ['anthropic']
    monkeypatch.setattr(ops, '_handshake', lambda key: 'Claude Code was not found on this PC')
    with pytest.raises(SwitchError, match=r'\(its sign-in had expired and Claude Code was not found on this PC\)'):
        ops.claude_identity('anthropic')


def test_a_login_claude_code_signed_out_while_renewing_says_sign_in_again(home, monkeypatch):
    login('anthropic', 'first@example.invalid', expires_in=-10)
    path = ops.claude_dir('anthropic') / '.credentials.json'

    def refused(key):
        # What Claude Code writes after Anthropic answers its refresh with invalid_grant.
        data = json.loads(path.read_text(encoding='utf-8'))
        data['claudeAiOauth'].update(accessToken='', refreshToken='', expiresAt=0)
        path.write_text(json.dumps(data), encoding='utf-8')
    monkeypatch.setattr(ops, '_handshake', refused)
    monkeypatch.setattr(ops, '_oauth_profile', lambda token: pytest.fail('nothing to send'))
    with pytest.raises(SwitchError, match=r'no longer accepts the saved .* signed it out while renewing it\. Sign it in again with "setup.cmd claude anthropic"'):
        ops.claude_identity('anthropic')


def test_a_sign_in_past_its_own_expiry_is_refused_without_renewing(home, monkeypatch):
    login('anthropic', 'first@example.invalid', expires_in=-10)
    path = ops.claude_dir('anthropic') / '.credentials.json'
    data = json.loads(path.read_text(encoding='utf-8'))
    data['claudeAiOauth']['refreshTokenExpiresAt'] = int((time.time() - 3600) * 1000)
    path.write_text(json.dumps(data), encoding='utf-8')
    monkeypatch.setattr(ops, '_handshake', lambda key: pytest.fail('a dead sign-in must not be renewed'))
    with pytest.raises(SwitchError, match=r'sign-in expired on .*Sign it in again with "setup.cmd claude anthropic"'):
        ops.claude_identity('anthropic')
    row = next(r for r in ops.claude_accounts() if r['key'] == 'anthropic')
    assert row['logged_in'] is False
    data['claudeAiOauth']['refreshTokenExpiresAt'] = int((time.time() + 86400) * 1000)
    path.write_text(json.dumps(data), encoding='utf-8')
    assert next(r for r in ops.claude_accounts() if r['key'] == 'anthropic')['logged_in'] is True


def test_handshake_names_why_it_could_not_renew(home, monkeypatch):
    monkeypatch.setattr(ops, 'claude_cli', lambda path=None: None)
    assert ops._handshake('anthropic') == 'Claude Code was not found on this PC'
    monkeypatch.setattr(ops, 'claude_cli', lambda path=None: 'claude.exe')
    monkeypatch.setattr(ops, 'hidden_console', lambda: {})

    def slow(*a, **k):
        raise ops.subprocess.TimeoutExpired('claude', 60)
    monkeypatch.setattr(ops.subprocess, 'run', slow)
    assert ops._handshake('anthropic') == 'Claude Code did not finish renewing it in time'
    monkeypatch.setattr(ops.subprocess, 'run', lambda *a, **k: None)
    assert ops._handshake('anthropic') is None


def test_expired_token_refreshed_by_handshake_is_verified_strongly(home, monkeypatch):
    login('anthropic', 'first@example.invalid', expires_in=-10)
    monkeypatch.setattr(ops, '_handshake', lambda key: login('anthropic', 'first@example.invalid'))
    monkeypatch.setattr(ops, '_oauth_profile', lambda token: 'first@example.invalid')
    assert ops.claude_identity('anthropic')['method'] == 'token'


@pytest.mark.windows
def test_desktop_relaunches_through_the_shell(monkeypatch):
    launched = []
    monkeypatch.setattr(ops.subprocess, 'Popen', lambda args, **kw: launched.append(args))
    ops.launch_desktop()
    assert launched == [['explorer.exe', str(ops.EXE)]]


@pytest.fixture
def verifying(home, monkeypatch):
    """A WindowsOps whose restart already happened; only the verification rules are real."""
    worker = ops.WindowsOps({'started_at': 100.0, 'old_desktop_pid': 1, 'old_gateway_pid': 2})
    monkeypatch.setattr(ops, 'service_owns_gateway', lambda name: True)
    worker.old_main = SimpleNamespace(pid=1)
    worker.old_gateway = 2
    monkeypatch.setattr(worker, 'stage', lambda name: None)
    monkeypatch.setattr(ops, 'desktop', lambda: SimpleNamespace(pid=11))
    monkeypatch.setattr(ops, 'service', lambda: {'pid': 22, 'status': 'running'})
    monkeypatch.setattr(ops, 'backends', lambda main: [{'profile': 'beta', 'pid': 33, 'born': 200.0, 'port': 1, 'token': 't'}])
    monkeypatch.setattr(ops, 'wait_for', lambda fn, timeout, message: fn() or (_ for _ in ()).throw(SwitchError(message)))
    monkeypatch.setattr(ops, 'codex_stores', lambda: [(home, {})])
    monkeypatch.setattr(ops, 'common_selection', lambda stores: 'work')
    monkeypatch.setattr(ops, 'accounts', lambda: {'work': {}})
    monkeypatch.setattr(ops, 'RECEIPT', home / 'receipt.json')
    return worker


def test_codex_quota_failure_after_restart_is_a_warning_not_a_failure(verifying, monkeypatch):
    monkeypatch.setattr(ops, 'call', lambda b, route, body=None: {'selected': 'work', 'uses_codex': True, 'live_pools': [{'selected': 'work'}]})
    monkeypatch.setattr(ops, 'usage', lambda item: (_ for _ in ()).throw(SwitchError('OpenAI unreachable')))
    result = verifying.verify({'codex': 'work', 'claude': None})
    assert result['codex'] == 'work' and result['new_desktop_pid'] == 11
    assert verifying.record['warnings'] == ['Switch verified; OpenAI quota re-check failed afterwards: OpenAI unreachable']


def test_claude_verification_requires_backend_env_and_every_store(verifying, monkeypatch):
    ops.apply_claude('work')
    login('work', 'third@example.invalid')
    monkeypatch.setattr(ops, '_oauth_profile', lambda token: 'third@example.invalid')
    good = {'selected': None, 'uses_codex': False, 'live_pools': [], 'claude_config_dir': ops.claude_value('work')}
    monkeypatch.setattr(ops, 'call', lambda b, route, body=None: good)
    result = verifying.verify({'codex': None, 'claude': 'work'})
    assert result['claude'] == 'work' and result['claude_identity'] == 'token'
    # A backend still holding the old folder in its environment is not verified.
    monkeypatch.setattr(ops, 'call', lambda b, route, body=None: {**good, 'claude_config_dir': None})
    with pytest.raises(SwitchError, match='Not every reopened Desktop backend'):
        verifying.verify({'codex': None, 'claude': 'work'})


def test_backend_verification_preserves_safe_discovery_failure(verifying, monkeypatch):
    def denied(main):
        error = PermissionError(13, 'fixture-private-secret')
        error.winerror = 5
        raise error
    monkeypatch.setattr(ops, 'backends', denied)
    with pytest.raises(PermissionError):
        verifying.verify({'codex': 'work', 'claude': None})
    detail = verifying.record['verification_last_check']
    assert detail['phase'] == 'discovering_backends'
    assert detail['type'] == 'PermissionError' and detail['winerror'] == 5
    assert detail['frames'][-1]['function'] == 'denied'
    assert 'fixture-private-secret' not in json.dumps(verifying.record)


def test_backend_verification_records_wrong_account_without_accepting_it(verifying, monkeypatch):
    monkeypatch.setattr(ops, 'call', lambda *args: {'selected': 'personal', 'uses_codex': True})
    with pytest.raises(SwitchError, match='Not every reopened Desktop backend'):
        verifying.verify({'codex': 'work', 'claude': None})
    detail = verifying.record['verification_last_check']
    assert detail['phase'] == 'checking_account'
    assert detail['selected'] == 'personal' and detail['codex_target'] == 'work'


def test_recovery_restores_an_unset_claude_selection(home, monkeypatch):
    ops.apply_claude('gmail')
    worker = ops.WindowsOps({})
    worker.old_tree = []
    monkeypatch.setattr(worker, 'stage', lambda name: None)
    monkeypatch.setattr(worker, 'start', lambda: None)
    monkeypatch.setattr(ops, 'service', lambda: {'status': 'stopped'})
    worker.recover({'claude': 'unset'}, changed=True)
    assert ops.claude_selection()['state'] == 'unset'
    assert worker.record['recovery'] == 'previous_preference_restored'


def test_profile_hermes_marked_deleted_is_not_a_store(home):
    # A half-deleted profile keeps its folder while Hermes refuses every write to it.
    ghost = home / 'profiles' / 'ghost'
    ghost.mkdir()
    (ghost / 'config.yaml').write_text('{}', encoding='utf-8')
    (home / 'profiles' / '.deleted').mkdir()
    (home / 'profiles' / '.deleted' / 'ghost').write_text('deleted\n', encoding='utf-8')
    assert [p.name for p in ops.profile_homes()] == [home.name, 'alpha', 'beta']
    ops.apply_claude('gmail')
    assert ops.claude_selection()['state'] == 'set' and not (ghost / '.env').exists()


def test_recovery_reopens_hermes_even_when_the_restore_fails(home, monkeypatch):
    worker = ops.WindowsOps({})
    started = []
    calls = []

    def refuse(request, allow_changed=False):
        calls.append(allow_changed)
        raise SwitchError('store refused the write')
    monkeypatch.setattr(worker, 'apply', refuse)
    monkeypatch.setattr(worker, 'start', lambda: started.append(True))
    monkeypatch.setattr(ops, 'service', lambda: {'status': 'stopped'})
    worker.recover({'claude': 'work'}, changed=True)
    assert calls == [True]
    assert started == [True]
    assert worker.record['recovery'] == 'restore_failed; profile stores may disagree'


PROVIDER = ops.CLAUDE_PROVIDER


@pytest.fixture
def provider_home(tmp_path, monkeypatch):
    monkeypatch.setattr(ops, 'ROOT', tmp_path)
    monkeypatch.setattr(ops, 'runtime_python', lambda: tmp_path / 'fixture-python.exe')
    package = tmp_path / 'plugins/account-switcher/dashboard'
    package.mkdir(parents=True)
    (package / 'manifest.json').write_text('{}', encoding='utf-8')
    for home in (tmp_path, tmp_path / 'profiles/beta', tmp_path / 'profiles/alpha'):
        home.mkdir(parents=True, exist_ok=True)
        (home / 'config.yaml').write_text(
            json.dumps({'plugins': {'enabled': ['account-switcher', PROVIDER]}}), encoding='utf-8')
    (tmp_path / '.env').write_text('OTHER_KEY=keep-me\n', encoding='utf-8')
    return tmp_path


def enable_provider(home, enabled=True, disabled=False):
    (home / 'config.yaml').write_text(json.dumps({'plugins': {
        'enabled': ['account-switcher', PROVIDER] if enabled else ['account-switcher'],
        'disabled': [PROVIDER] if disabled else []}}), encoding='utf-8')


def test_absent_provider_blocks_preflight_without_scans_or_mutation(provider_home, monkeypatch):
    monkeypatch.setattr(ops, 'selection_summary', lambda: {'codex': {}, 'claude': {}})
    monkeypatch.setattr(ops, 'desktop', lambda: pytest.fail('No Desktop scan while the provider is missing'))
    monkeypatch.setattr(ops, 'command', lambda *a, **kw: pytest.fail('No mutation while the provider is missing'))
    result = ops.preflight()
    assert result['ok'] is False
    assert result['blockers'] == [
        'The Claude subscription provider plugin is not installed; Claude switching would have no effect. '
        'Install it with "hermes plugins install claude-subscription-directsdk".']
    assert (provider_home / '.env').read_text() == 'OTHER_KEY=keep-me\n'


def test_disabled_provider_blocks_even_when_also_enabled(provider_home):
    (provider_home / 'plugins' / PROVIDER).mkdir()
    enable_provider(provider_home, enabled=True, disabled=True)
    enable_provider(provider_home / 'profiles/beta', enabled=True, disabled=True)
    blockers = ops.claude_provider_blockers()
    # Hermes's first profile is named "default" to the person reading this, never after its folder.
    assert blockers == [
        'default: the Claude subscription provider plugin is disabled.',
        'beta: the Claude subscription provider plugin is disabled.']


def test_the_provider_needs_no_enabled_entry_and_is_found_under_its_real_name(provider_home):
    # Seen while preparing the first live Claude run: the provider installs as
    # "claude-subscription-directsdk-experimental" and, being a model provider, is loaded by Hermes without
    # an "enabled" entry. The check looked for another folder name and demanded the entry, so every real
    # install would have been refused.
    assert ops.CLAUDE_PROVIDER == 'claude-subscription-directsdk-experimental'
    (provider_home / 'plugins' / ops.CLAUDE_PROVIDER).mkdir()
    for home in (provider_home, provider_home / 'profiles/beta', provider_home / 'profiles/alpha'):
        enable_provider(home, enabled=False)
    assert ops.claude_provider_blockers() == []


def test_installed_and_enabled_provider_clears_provider_blockers(provider_home):
    (provider_home / 'plugins' / PROVIDER).mkdir()
    assert ops.claude_provider_blockers() == []
    assert ops.plugin_profile_blockers() == []


def test_codex_only_configuration_is_never_blocked_by_the_missing_provider(provider_home, monkeypatch):
    data = {'hermes_root': str(provider_home), 'hermes_source': str(provider_home / 'source'),
            'desktop_exe': str(provider_home / 'Desktop.exe'), 'gateway_service': 'FixtureGateway',
            'codex': {'one': {'label': 'One', 'email': 'one@example.invalid'}}, 'claude': {}}
    path = provider_home / 'codex-only-settings.json'
    path.write_text(json.dumps(data), encoding='utf-8')
    monkeypatch.setenv('HERMES_SWITCH_SETTINGS', str(path))
    assert ops.claude_provider_blockers() == []


def test_switch_request_refuses_before_identity_when_provider_is_absent(provider_home, monkeypatch):
    monkeypatch.setattr(ops, 'require_switch_interfaces', lambda: None)
    monkeypatch.setattr(ops, 'runtime_python', lambda: provider_home / 'fixture-python.exe')
    monkeypatch.setattr(ops, 'selection_summary', lambda: {'codex': {}, 'claude': {}})
    monkeypatch.setattr(ops, 'desktop', lambda: pytest.fail('No Desktop scan while the provider is missing'))
    monkeypatch.setattr(ops, 'command', lambda *a, **kw: pytest.fail('No mutation while the provider is missing'))
    worker = ops.WindowsOps({'state': 'accepted'})
    with ops.bound_settings():
        with pytest.raises(SwitchError, match='provider plugin is not installed'):
            worker.preflight({'codex': None, 'claude': 'gmail'})
    assert (provider_home / '.env').read_text() == 'OTHER_KEY=keep-me\n'


# Seen on the author's own PC: the other Codex account is the idle one by definition, so its access token had
# lapsed, and a switch to it was refused as "expired" although Hermes renews it at first use.

def test_a_switch_to_a_login_whose_token_lapsed_goes_ahead_with_a_note(home, monkeypatch):
    from types import SimpleNamespace
    from test_switch import entries, token_with
    from switch_core import identify
    rows = entries()
    rows[1]['access_token'] = token_with('work@example.invalid', 'account-two', exp=1000)
    lapsed = identify(rows)
    monkeypatch.setattr(ops, 'ensure_settings_unchanged', lambda: None)
    monkeypatch.setattr(ops, 'require_switch_interfaces', lambda: None)
    monkeypatch.setattr(ops, 'runtime_python', lambda: home / 'fixture-python.exe')
    monkeypatch.setattr(ops, 'preflight', lambda: {'ok': True, 'blockers': [], 'codex': {'selected': 'personal'},
                                                   'claude': {'selected': None, 'state': 'unset'}})
    monkeypatch.setattr(ops, 'accounts', lambda: lapsed)
    monkeypatch.setattr(ops, 'usage', lambda item: pytest.fail('a lapsed token is not sent to OpenAI'))
    monkeypatch.setattr(ops, 'desktop', lambda: SimpleNamespace(pid=11))
    monkeypatch.setattr(ops, 'backends', lambda main: [])
    monkeypatch.setattr(ops, 'gateway_in_use', lambda: False)
    monkeypatch.setattr(ops, 'RECEIPT', home / 'receipt.json')
    worker = ops.WindowsOps({'state': 'accepted'})
    monkeypatch.setattr(worker, 'stage', lambda name: None)
    with ops.bound_settings():
        worker.preflight({'codex': 'work', 'claude': None})
    [note] = worker.record['warnings']
    assert note.startswith("The Work login's access token had lapsed") and 'renews' in note
    assert worker.record['previous'] == {'codex': 'personal'}
    # A login whose token is good is still asked about.
    asked = []
    monkeypatch.setattr(ops, 'accounts', lambda: identify(entries()))
    monkeypatch.setattr(ops, 'usage', lambda item: asked.append(item['key']))
    worker = ops.WindowsOps({'state': 'accepted'})
    monkeypatch.setattr(worker, 'stage', lambda name: None)
    with ops.bound_settings():
        worker.preflight({'codex': 'work', 'claude': None})
    assert asked == ['work'] and 'warnings' not in worker.record


def test_sign_in_warnings_name_accounts_that_run_out_soon_or_have(home):
    now = 1_800_000_000
    rows = [{'key': 'a', 'label': 'A', 'sign_in_ends': now + 2 * 86400},
            {'key': 'b', 'label': 'B', 'sign_in_ends': now - 60},
            {'key': 'c', 'label': 'C', 'sign_in_ends': now + 10 * 86400},
            {'key': 'd', 'label': 'D', 'sign_in_ends': None}]
    lines = ops.sign_in_warnings(rows, now)
    assert len(lines) == 2
    assert lines[0].startswith('The Claude A sign-in runs out on ') and '"setup.cmd claude a"' in lines[0]
    assert lines[1] == 'The Claude B sign-in has run out; sign it in again with "setup.cmd claude b".'


def test_status_rows_carry_when_the_sign_in_ends(home):
    login('anthropic', 'first@example.invalid')
    path = ops.claude_dir('anthropic') / '.credentials.json'
    data = json.loads(path.read_text(encoding='utf-8'))
    data['claudeAiOauth']['refreshTokenExpiresAt'] = 1_900_000_000_000
    path.write_text(json.dumps(data), encoding='utf-8')
    rows = {r['key']: r for r in ops.claude_accounts()}
    assert rows['anthropic']['sign_in_ends'] == 1_900_000_000 and rows['gmail']['sign_in_ends'] is None


def year_token(key, organization='org-one', created=None, recorded=True, email=None):
    folder = ops.claude_dir(key)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / ops.YEAR_TOKEN_FILE).write_text(f'sk-ant-oat01-fixture-{key}\n', encoding='utf-8')
    if recorded:
        (folder / ops.YEAR_TOKEN_RECORD).write_text(json.dumps({
            'email': email or ops.CLAUDE[key][1], 'organization': organization,
            'created': time.time() if created is None else created}), encoding='utf-8')


def test_a_year_long_sign_in_counts_as_logged_in_and_never_shows_its_token(home):
    year_token('gmail', created=time.time() - 86400)
    rows = {r['key']: r for r in ops.claude_accounts()}
    assert rows['gmail']['logged_in'] is True and rows['gmail']['year_token'] is True
    assert abs(rows['gmail']['sign_in_ends'] - (time.time() - 86400 + 365 * 86400)) < 5
    assert rows['anthropic']['year_token'] is False
    assert 'sk-ant-oat01' not in json.dumps(rows)
    year_token('gmail', created=time.time() - 366 * 86400)
    assert next(r for r in ops.claude_accounts() if r['key'] == 'gmail')['logged_in'] is False


def test_a_year_long_sign_in_is_verified_by_its_organization_not_the_profile(home, monkeypatch):
    year_token('gmail', organization='org-one')
    sent = []
    monkeypatch.setattr(ops, '_token_organization', lambda token: sent.append(token) or 'org-one')
    monkeypatch.setattr(ops, '_oauth_profile', lambda token: pytest.fail('a year-long token cannot read the profile'))
    assert ops.claude_identity('gmail') == {'email': ops.CLAUDE['gmail'][1], 'method': 'year token'}
    assert sent == ['sk-ant-oat01-fixture-gmail']


def test_a_year_long_sign_in_of_another_account_is_refused(home, monkeypatch):
    year_token('gmail', organization='org-one')
    monkeypatch.setattr(ops, '_token_organization', lambda token: 'org-two')
    with pytest.raises(ops.WrongAccount, match='belongs to another account'):
        ops.claude_identity('gmail')
    # A record written for another address is no record: the folder's own login must vouch.
    year_token('gmail', organization='org-two', email='someone@example.invalid')
    with pytest.raises(ops.YearTokenUnchecked, match='setup.cmd claude gmail'):
        ops.claude_identity('gmail')


def test_a_refused_or_run_out_year_long_sign_in_asks_for_a_new_one(home, monkeypatch):
    import urllib.error
    year_token('gmail')

    def refused(token):
        raise urllib.error.HTTPError('https://api.anthropic.com', 401, 'private-reason-text', {}, None)
    monkeypatch.setattr(ops, '_token_organization', refused)
    with pytest.raises(ops.YearTokenDead) as e:
        ops.claude_identity('gmail')
    assert 'no longer accepts' in str(e.value) and 'private-reason-text' not in str(e.value)
    year_token('gmail', created=time.time() - 400 * 86400)
    monkeypatch.setattr(ops, '_token_organization', lambda token: pytest.fail('a run-out token is not sent'))
    with pytest.raises(ops.YearTokenDead, match=r'ran out on .*"setup.cmd claude gmail"'):
        ops.claude_identity('gmail')


def test_a_network_blip_does_not_condemn_a_year_long_sign_in(home, monkeypatch):
    year_token('gmail')
    monkeypatch.setattr(ops.time, 'sleep', lambda seconds: None)
    calls = []

    def flaky(token):
        calls.append(1)
        if len(calls) == 1:
            raise OSError('fixture network blip')
        return 'org-one'
    monkeypatch.setattr(ops, '_token_organization', flaky)
    assert ops.claude_identity('gmail')['method'] == 'year token' and len(calls) == 2
    monkeypatch.setattr(ops, '_token_organization', lambda token: (_ for _ in ()).throw(OSError('down')))
    with pytest.raises(SwitchError) as e:
        ops.claude_identity('gmail')
    assert not isinstance(e.value, (ops.YearTokenDead, ops.WrongAccount)) and 'could not be reached (OSError)' in str(e.value)


def test_an_unrecorded_year_long_sign_in_is_vouched_for_by_the_folders_own_login(home, monkeypatch):
    login('gmail', ops.CLAUDE['gmail'][1])
    year_token('gmail', recorded=False)
    monkeypatch.setattr(ops, '_oauth_profile', lambda token: ops.CLAUDE['gmail'][1])
    orgs = {'sk-ant-oat01-fixture-gmail': 'org-one', 'fixture-access-gmail': 'org-one'}
    monkeypatch.setattr(ops, '_token_organization', lambda token: orgs[token])
    assert ops.claude_identity('gmail')['method'] == 'year token'
    orgs['fixture-access-gmail'] = 'org-two'
    with pytest.raises(ops.WrongAccount):
        ops.claude_identity('gmail')
    (ops.claude_dir('gmail') / '.credentials.json').unlink()
    with pytest.raises(ops.YearTokenUnchecked):
        ops.claude_identity('gmail')


def test_the_organization_is_read_from_a_refused_empty_count(monkeypatch):
    import io
    import urllib.error

    def answer(req, timeout):
        assert req.full_url.endswith('/v1/messages/count_tokens') and req.data == b'{}'
        raise urllib.error.HTTPError(req.full_url, 400, 'bad request', {'anthropic-organization-id': 'org-one'}, io.BytesIO(b''))
    monkeypatch.setattr(ops.urllib.request, 'urlopen', answer)
    assert ops._token_organization('sk-ant-oat01-fixture') == 'org-one'

    def refused(req, timeout):
        raise urllib.error.HTTPError(req.full_url, 401, 'no', {}, io.BytesIO(b''))
    monkeypatch.setattr(ops.urllib.request, 'urlopen', refused)
    with pytest.raises(urllib.error.HTTPError):
        ops._token_organization('sk-ant-oat01-fixture')


def test_a_year_long_sign_in_is_announced_two_weeks_ahead(home):
    now = 1_800_000_000
    rows = [{'key': 'a', 'label': 'A', 'sign_in_ends': now + 10 * 86400, 'year_token': True},
            {'key': 'b', 'label': 'B', 'sign_in_ends': now + 20 * 86400, 'year_token': True},
            {'key': 'c', 'label': 'C', 'sign_in_ends': now + 10 * 86400, 'year_token': False}]
    [line] = ops.sign_in_warnings(rows, now)
    assert line.startswith('The Claude A year-long sign-in runs out on ') and '"setup.cmd claude a"' in line

@pytest.fixture
def guided(home, monkeypatch):
    sys.path.insert(0, str(Path(__file__).parents[1]))
    import claude_login
    typed, auto = [], []

    class FakeTerminal:
        def __init__(self, argv, env):
            assert argv[1:] == ['setup-token'] and env['CLAUDE_CONFIG_DIR'] == str(ops.claude_dir('gmail'))
            assert not any(k.startswith('ANTHROPIC_') for k in env)
            assert env['BROWSER'] == 'fixture-browser.cmd'

        def text(self):
            shown = '\x1b[2J Use the URL below https://claude.ai/oauth/authorize?fixture \x1b[3;1H'
            # The token appears once the code was typed and entered, or straight away when the browser came back.
            done = typed[-1:] == ['\r'] or bool(auto)
            return shown + (' Your OAuth token: sk-ant-oat01-' + 'f' * 60 + ' ' if done else '')

        def type(self, text):
            typed.append(text)

        def running(self):
            return True

        def close(self):
            pass

    class FakeCatcher:
        command = 'fixture-browser.cmd'

        def link(self, seconds):
            return auto[0] if auto else None

        def close(self):
            pass
    monkeypatch.setattr(claude_login, 'HiddenTerminal', FakeTerminal)
    monkeypatch.setattr(claude_login, 'LinkCatcher', FakeCatcher)
    monkeypatch.setattr(claude_login.ops, 'claude_cli', lambda path=None: 'claude.exe')
    monkeypatch.setattr(claude_login.subprocess, 'run', lambda *a, **k: None)
    monkeypatch.setattr(claude_login.time, 'sleep', lambda s: None)
    monkeypatch.setattr('builtins.input', lambda prompt='': 'fixture-code')
    login('gmail', ops.CLAUDE['gmail'][1])
    return claude_login, typed, auto


def test_the_guided_year_long_sign_in_is_kept_only_for_the_same_account(guided, monkeypatch, capsys):
    claude_login, typed, auto = guided
    orgs = {'fixture-access-gmail': 'org-one'}
    monkeypatch.setattr(ops, '_token_organization', lambda token: orgs.get(token, 'org-two'))
    assert 'another account' in claude_login.make_year_token('gmail')
    # The code and its Enter are typed separately.
    assert typed == ['fixture-code', '\r'] and ops.year_token('gmail') is None
    typed.clear()
    orgs['sk-ant-oat01-' + 'f' * 60] = 'org-one'
    assert claude_login.make_year_token('gmail') is None
    assert ops.year_token('gmail') == 'sk-ant-oat01-' + 'f' * 60
    assert ops.year_token_record('gmail')['organization'] == 'org-one'
    assert 'sk-ant-oat01' not in capsys.readouterr().out


def test_an_approval_that_comes_back_through_the_browser_needs_no_code(guided, monkeypatch, capsys):
    claude_login, typed, auto = guided
    auto.append('https://claude.com/cai/oauth/authorize?redirect_uri=http%3A%2F%2Flocalhost%3A1%2Fcallback')
    monkeypatch.setattr('builtins.input', lambda prompt='': pytest.fail('no code is asked for'))
    monkeypatch.setattr(ops, '_token_organization', lambda token: 'org-one')
    assert claude_login.make_year_token('gmail') is None
    assert typed == [] and ops.year_token('gmail')
    assert 'nothing to type here' in capsys.readouterr().out


def test_a_stored_year_long_sign_in_that_does_not_verify_is_removed_and_reported(guided, monkeypatch):
    claude_login, typed, auto = guided
    monkeypatch.setattr(ops, '_token_organization', lambda token: 'org-one')
    monkeypatch.setattr(ops, 'claude_identity', lambda key: (_ for _ in ()).throw(SwitchError('fixture refusal')))
    problem = claude_login.make_year_token('gmail')
    assert 'did not verify (fixture refusal)' in problem and ops.year_token('gmail') is None
    assert ops.year_token_record('gmail') == {}


def test_the_summary_never_says_ok_for_an_account_without_a_year_long_sign_in(guided, monkeypatch):
    claude_login, typed, auto = guided
    monkeypatch.setattr(ops, '_oauth_profile', lambda token: ops.CLAUDE['gmail'][1])
    monkeypatch.setattr(claude_login, 'make_year_token', lambda key: 'Claude Code did not hand over a year-long sign-in')
    assert claude_login.enrol('gmail').startswith('FAILED: no year-long sign-in, because Claude Code did not hand over')


def test_signing_in_again_removes_a_dead_year_long_sign_in_and_makes_a_new_one(guided, monkeypatch):
    claude_login, typed, auto = guided
    year_token('gmail', created=time.time() - 400 * 86400)
    monkeypatch.setattr(ops, '_oauth_profile', lambda token: ops.CLAUDE['gmail'][1])
    monkeypatch.setattr(ops, '_token_organization', lambda token: 'org-one')
    assert claude_login.enrol('gmail').startswith('OK: year-long sign-in stored and verified')
    assert ops.year_token('gmail') == 'sk-ant-oat01-' + 'f' * 60
    assert ops.year_token_ends('gmail') > time.time() + 360 * 86400


FAKE_CLAUDE = r'''
import os, subprocess, sys, time
mode = os.environ['FAKE_MODE']
print("Browser didn't open? Use the URL below https://claude.ai/oauth/authorize?fixture-manual", flush=True)
subprocess.run([os.environ['BROWSER'], 'https://claude.com/cai/oauth/authorize?code=true&redirect_uri=http%3A%2F%2Flocalhost%3A1%2Fcallback'])
if mode == 'code':
    line = input('Paste code here if prompted > ')
    if line.strip() != 'the-code':
        print('OAuth error: That code was not accepted.', flush=True)
        time.sleep(30)
        sys.exit(1)
else:
    time.sleep(1)
print('Your OAuth token: sk-ant-oat01-' + 'e' * 60, flush=True)
'''


@pytest.mark.windows
@pytest.mark.parametrize('mode', ['browser', 'code'])
def test_the_hidden_terminal_runs_a_real_sign_in_round_end_to_end(home, tmp_path, monkeypatch, mode):
    """Real pseudo console, real browser catcher, a stand-in for Claude Code that exits right after printing."""
    sys.path.insert(0, str(Path(__file__).parents[1]))
    import claude_login
    script = tmp_path / 'fake_claude.py'
    script.write_text(FAKE_CLAUDE, encoding='utf-8')
    launcher = tmp_path / 'claude.cmd'
    launcher.write_text(f'@"{sys.executable}" "{script}" %*\r\n', encoding='utf-8')
    monkeypatch.setattr(claude_login.ops, 'claude_cli', lambda path=None: str(launcher))
    monkeypatch.setenv('FAKE_MODE', mode)
    monkeypatch.setattr(claude_login.subprocess, 'run', lambda *a, **k: None)
    # The first look only drops keys pressed before the link was shown; C on the second asks for a code.
    presses = iter([False, mode == 'code'] + [False] * 10_000)
    monkeypatch.setattr(claude_login, 'key_pressed', lambda wanted: next(presses))
    monkeypatch.setattr('builtins.input', lambda prompt='': 'the-code')
    monkeypatch.setattr(ops, '_token_organization', lambda token: 'org-one')
    login('gmail', ops.CLAUDE['gmail'][1])
    assert claude_login.make_year_token('gmail') is None
    assert ops.year_token('gmail') == 'sk-ant-oat01-' + 'e' * 60


def test_a_pasted_link_is_refused_and_the_code_is_asked_for_again(guided, monkeypatch, capsys):
    claude_login, typed, auto = guided
    answers = iter(['https://claude.ai/oauth/authorize?code=true&login_hint=x', '', 'fixture-code'])
    monkeypatch.setattr('builtins.input', lambda prompt='': next(answers))
    monkeypatch.setattr(ops, '_token_organization', lambda token: 'org-one')
    assert claude_login.make_year_token('gmail') is None
    assert typed == ['fixture-code', '\r']
    out = capsys.readouterr().out
    assert 'That is the sign-in link, not the code' in out and 'Nothing was pasted' in out


def test_a_normal_sign_in_counts_once_the_new_login_is_written_even_if_claude_code_stays_open(home, monkeypatch):
    sys.path.insert(0, str(Path(__file__).parents[1]))
    import claude_login
    path = ops.claude_dir('gmail') / '.credentials.json'
    login('gmail', ops.CLAUDE['gmail'][1])
    data = json.loads(path.read_text(encoding='utf-8'))
    data['claudeAiOauth'].update(accessToken='', refreshToken='')
    path.write_text(json.dumps(data), encoding='utf-8')

    class Stays:
        def __init__(self, argv, env):
            pass

        def text(self):
            return ''

        def running(self):
            return True

        def close(self):
            pass

    class Back:
        command = 'fixture-browser.cmd'

        def link(self, seconds):
            # The browser came back: Claude Code writes the login and stays open.
            login('gmail', ops.CLAUDE['gmail'][1])
            import os
            os.utime(path, (time.time() + 5, time.time() + 5))
            return 'https://claude.com/cai/oauth/authorize?redirect_uri=http%3A%2F%2Flocalhost%3A1%2Fcallback'

        def close(self):
            pass
    monkeypatch.setattr(claude_login, 'HiddenTerminal', Stays)
    monkeypatch.setattr(claude_login, 'LinkCatcher', Back)
    monkeypatch.setattr(claude_login.ops, 'claude_cli', lambda path=None: 'claude.exe')
    monkeypatch.setattr(claude_login.subprocess, 'run', lambda *a, **k: None)
    monkeypatch.setattr(claude_login.time, 'sleep', lambda s: None)
    monkeypatch.setattr(ops, '_oauth_profile', lambda token: ops.CLAUDE['gmail'][1])
    assert claude_login.sign_in('gmail') is None
