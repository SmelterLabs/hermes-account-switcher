# Technical guide — Hermes Account Switcher

Briefing for anyone picking this project up cold: what exists, why it is shaped this way, and the
traps already found. How to use the plugin is in [USER-GUIDE.md](USER-GUIDE.md); what has and has
not been proven is in [docs/acceptance.md](docs/acceptance.md).

## What this is

A Windows-only Hermes Desktop plugin (ID `account-switcher`, version 1.4.13)
that switches which Codex login and which Claude subscription account every local Hermes profile
on the PC uses, through one idle-only, verified restart. It began as a private tool tailored to
one machine and is packaged here for anyone. **The working behavior was preserved, not
rewritten.**

Three things are deliberately not part of this project: the third-party
`claude-subscription-directsdk` provider (a dependency, installed and maintained separately); any
change to Hermes itself; and any credential management beyond selection.

## Layout

The sanitized public release checkout is a separate Git repository under `publishing/public/`, excluded from the private working tree through `.git/info/exclude`. The private and public histories remain separate; never push private development history as a release. This nested checkout replaces the former sibling folder, without changing release commits or the installed plugin.

| Path | Role |
|---|---|
| `dashboard/switch_core.py` | Account identity and the order of the switch transaction. No IO. |
| `dashboard/windows_ops.py` | Store discovery, identity checks, idle gates, stop, apply, start, verify, recovery |
| `dashboard/settings.py` | Validated settings loader; settings live outside the plugin and hold no credentials |
| `dashboard/compat.py` | The one place Hermes is called: public names only, nothing rebound; refuses before any change |
| `dashboard/env_set.py` | One `.env` key per Hermes home, through Hermes's own config writer |
| `dashboard/plugin_api.py` | Loopback routes behind Hermes's sign-in: `/status`, `/preflight`, `/switch`, `/setup` (what a first run found, and saving it), `/local-state` |
| `dashboard/first_run.py` | The one implementation of setup, used by `setup.cmd`, by an agent and by the dialog: finds the installation, the Codex accounts signed in, the Claude logins under `claude-auth` and a Windows service that runs the gateway; writes the settings |
| `dashboard/switch_worker.py`, `worker_launch.py` | Hidden one-shot worker that outlives Hermes Desktop |
| `desktop/plugin.js` | Status-bar button and dialog; imports only the plugin kit and React |
| `claude_login.py` | Guided Claude sign-in; restarts itself under Hermes's Python; a login as the wrong account is refused and its `.credentials.json` deleted |
| `setup.cmd` | What a user runs: install plus settings setup, with the Python Hermes brings; `claude <key> <email>` and `profile <name>` modes |
| `setup_settings.py` | The command line of `first_run.py`: asks for names and writes after a yes; `--show` writes nothing, `--yes --name "email=Name"` asks nothing |
| `install.py` | Offline installer: install, roll back, uninstall. `--home` mandatory; never changes enablement; refuses over files it did not install |
| `build_release.py` | Release ZIP from an allowlist, with a privacy scan, a hash and a manifest |
| `tests/` | Backend suites (fixture logins, temporary homes); `probe_*.py` are manual Windows probes |
| `desktop/*.test.mjs`, `sdk-stub.mjs` | Interface suite under jsdom, against a stand-in for the plugin kit |
| `test-vm/` | Scripts that drive the Windows test machine (not part of the release) |
| `docs/receipts/` | Evidence from live runs |

The release is a "unified package": backend code under
`<home>/plugins/account-switcher/` with the Desktop half at `desktop/plugin.js` inside it.

## The switch transaction (safety-critical; do not weaken)

1. **Check** (nothing changed): stores found; the target Codex login confirmed with OpenAI; the
   target Claude login confirmed with Anthropic.
2. **Freeze**: a drain marker per gateway home, then Hermes's own idle proof asked again of every
   Hermes Desktop backend. There is no hold on Desktop requests: work that starts between this
   answer and the window closing is the accepted gap (see the first gotcha).
3. **Stop**: a polite close of the exact Desktop window, wait for its process tree, stop the
   gateway.
4. **Apply**: `hermes auth priority` per Codex store, plus `hermes auth reset` only where the target
   login carries a status (`needs_reset`, the fields Hermes's own reset checks; the receipt's
   `codex_applied.reset_profiles` names them); the `.env` variable and then the provider setting per
   home for Claude; every store read back. Each command starts a fresh Hermes Python, so all profiles
   are written side by side in one round (`side_by_side`, up to `PROFILE_PARALLEL` = 16); every profile
   writes only its own `auth.json`, `.env` and `config.yaml`, and within one profile the commands stay
   in order. The receipt times each step (`worker_started`, `checked`, `codex_applied`,
   `claude_applied`, `verified`). A switch without a restart skips the worker's 3 s render pause.

   **In-process writer (1.4.3, the fast path).** Preflight starts `dashboard/hermes_writer.py` with
   Hermes's own Python before the network checks, so its Hermes import overlaps them (the OpenAI quota
   check and the Anthropic identity check also run side by side). It imports and checks
   `set_hermes_home_override` / `reset_hermes_home_override`, `load_pool`, `CredentialPool.move_entry` /
   `reset_status`, `save_env_value` / `remove_env_value` and `set_config_value`, then answers one JSON
   job per line, running exactly what the commands run for every home under Hermes's own home override
   (auth.lock, atomic saves). It never writes a file itself and reports only error type names. If it is
   not ready, does not answer, or a job fails, that switch uses the per-profile commands above; the
   receipt says `writer: hermes` or `writer: commands` plus `writer_fallback`, and the dialog's
   completion line names the reason. A live verify reads the stores back but does not ask OpenAI or
   Anthropic again: preflight already confirmed both logins and a live switch changes no login.

   **Standby worker (1.4.3).** On the unified runtime `/status` (polled while Hermes Desktop shows the
   plugin) and `/preflight` keep one worker started with the argument `standby` (`arm_standby` →
   `start_standby`, at most one, `STANDBY_START_GAP` between starts, recorded in
   `logs/account-switcher-standby.json` with a `code_fingerprint()`). It registers at once, starts the
   writer and loads the switch's Hermes interfaces on a thread, and from its first moment polls for a switch
   whose receipt says `standby: true`, so a click during the load waits only for the rest of it. It retires
   after `STANDBY_SECONDS` (30 min) or when the plugin's code changes, and the next poll starts another.
   Cost: one idle worker and one idle Hermes helper while Desktop is open. `/switch` writes that receipt and waits up to
   `STANDBY_CLAIM_WAIT` for the standby to create the operation's claim file (`claim()`, exclusive create);
   if none appears the route creates it itself and launches an ordinary worker, so exactly one worker runs
   each switch. A standby holds no lock and changes nothing while it waits. Abandoned-lock recovery ignores a standby. The receipt notes `worker: standby`; the `checked`
   checkpoint's `parts` split its seconds into `interfaces`, `local`, `openai` and `anthropic`, and
   `codex_applied.hermes_ready_after` and `writer_seconds` show the helper's import and job times. A live
   verify scans processes once and skips the service-owner re-check (nothing was stopped or started).
5. **Start**: the gateway, its health, then Hermes Desktop through the Windows shell so it gets
   the user's environment and not the worker's.
6. **Verify**: new process ids, every reopened backend's own state, every stored order, Claude
   identity again. Only then does the receipt say `state: complete`.

**Live switch (no restart; `live_switch_possible()`):** on the unified runtime, when the request has no
Claude part or the Claude provider is 0.3.1 or later, nothing restarts and nothing is held: no drain marker,
no idle gate, and running work blocks neither part. `stop()` and `start()` only move the stage; `apply()`
writes the stores beside running turns; `verify()` reads them back and re-checks the Claude identity. It
works because the gateway re-resolves credentials every turn (`gateway/run_turn_prepare.py`,
`_resolve_session_agent_runtime` → `load_pool`, which reads `auth.json` fresh) and its agent cache key
hashes the full credential (`gateway/run_agent_cache.py`, `_agent_config_signature`), while the provider
reads `plugins.entries.claude-subscription-directsdk-experimental.settings.claude_config_dir` on every
spawn. A turn already running finishes on the account it started with.

**The watch after a live Codex switch (`guard_codex_order`):** Hermes's pool writer keeps the in-memory
order (`hermes_cli/auth.py` `write_credential_pool`), so a turn that was running at the switch writes the
old order back if it persists its pool: on a token renewal, a rate limit, a dead login or a restored quota
(`agent/credential_pool.py` `_persist`; ordinary fill-first selection never writes). So `verify()` adds a
`guard` to the receipt, and the worker, after it has written `state: complete` and freed the lock, polls the
stores every 0.25 s. A store whose first choice is exactly the previous account again is put back with one
`hermes auth priority` (no reset), read back and logged in `guard.repairs` (time, profiles, seconds, ok). No
other change is touched. The watch ends (`guard.ended`) when the gateway ledger shows no running work
(`work_finished`; read before the stores, since a turn writes its pool before it stops counting), when the
gateway restarts, when another switch takes the receipt or lock (`another_switch`), after
`GUARD_MAX_REPAIRS` (5) repairs (`too_many_reverts`), or after `GUARD_SECONDS` (2 h). A repair takes the few
seconds Hermes's command needs; a turn that starts in that window reads the old order. `/status` adds a
Codex warning whenever the last completed switch's previous account is first again (`revert_warning`), so a
revert the watch missed (worker stopped, PC asleep) is visible. Recovery writes the previous choice back
the same way the switch wrote the new one. Receipts carry `restarts: false`.

**Unified gateway runtime (Hermes v0.22 on, `compat.gateway_hosts_desktop()`):** Hermes Desktop
starts no backend; it attaches to the gateway, which serves this plugin and runs every turn. Steps 2,
3, 5 and 6 then touch only the gateway: the idle proof is the gateway's own (in-process), a restart
drains every turn first, Desktop is never closed or reopened (it reattaches by itself), and
verification is a new gateway identity plus the stored selections. Preflight and receipt carry
`desktop_restarts: false`. Proven on the owner PC 2026-10-17 (operation `64bc43ff…`, Claude →
gmail, gateway 20552 → 45320 under `HermesGateway`, Desktop PID unchanged).

Invariants:

- A lock file prevents two switches at once.
- A failure before anything restarts restores the previous selection; a failure after a restart
  never rewrites logins under running processes.
- Recovery always reopens Hermes, even when the restore itself fails.
- A switch whose worker is **proved gone** (lock older than 30 seconds, owner process gone, no
  worker process, lock and receipt naming the same switch) is cleared on the next status read, at
  any stage. The clearing removes the lock and this plugin's own drain markers, and rewrites the
  receipt to say where the switch stopped. It reorders nothing. Anything short of proof stays
  blocked.

## Configuration model

Settings live at `<hermes-root>/plugin-data/account-switcher/settings.json`, shared by every
profile, overridable with `HERMES_SWITCH_SETTINGS`. Keys: `hermes_root`, `hermes_source`,
`desktop_exe`, `gateway_service`, `codex: {key: {label, email}}`,
`claude: {key: {label, email, directory}}`, and optionally `gateway_health_url`. The Claude selection
is written to each profile's `.env` (`CLAUDE_SUBSCRIPTION_DIRECTSDK_CONFIG_DIR`) and to the provider's
`claude_config_dir` setting in its `config.yaml`; the setting wins when both are present, as in the provider. No Python path
is stored: Hermes's current Python is resolved each time. Labels are display only; **identity is
checked against the login, never inferred from a label**.

## Decisions already made

1. The plugin ID is `account-switcher` (1.3.0 on). Up to 1.2.3 it was `codex-account-switch`, a
   name that said only Codex although the plugin also switches Claude. The repository stays
   `hermes-account-switcher`: "hermes" is redundant inside Hermes but needed on GitHub.
   `install.py` migrates an install made under the old name (`LEGACY`, `migrate_legacy`).
   On the unified runtime a declared service must be the gateway that serves after a switch
   (`service_owns_gateway`, checked in preflight and `verify_service_owner`): Hermes Desktop's
   `gateway ensure` does not recognize a WinSW service and starts an unmanaged gateway while the
   service is stopped, so the service needs `gateway run --replace`. Known gap: that unmanaged
   gateway runs during the apply window; the drain marker holds new turns and the service's
   `--replace` start retires it.
2. First release: Windows only, Codex and Claude selection. No macOS or Linux, no remote
   machines, no automatic rotation, no usage dashboards, no credential manager.
3. Preserve the working implementation; package, do not rewrite.
4. Anything specific to one user lives in the settings file, never in the release.
5. No self-updater.
6. Compatibility is proven by checking at run time and by live receipts, not by files surviving.
7. The release is built from an allowlist with a privacy scan; development history is never
   published.
8. The plugin extends Hermes only through public surfaces (Hermes catalog policy, upstream pull
   request 130795): no Hermes function is replaced, wrapped or rebound, and no underscore-private
   name is read. Where that costs safety, the cost is documented rather than patched around.

## Gotchas

- **"Is Desktop idle" is Hermes's own answer, and there is no admission hold.** `/local-state`
  calls `hermes_cli.web_server_idle_proof.idle_proof()`, the probe Hermes Desktop itself uses
  before retiring a backend: sessions running, starting or queued, live run or build threads,
  background delegations, scheduled jobs mid-run, and prompts waiting on a person. `None`
  (unreadable) is a blocker, never idle; a Hermes without the function refuses switching. Up to
  1.2.1 the plugin also rebound the Desktop RPC dispatcher to hold new requests back for three
  minutes; the catalog policy forbids rebinding core functions, so the hold is gone and
  `WindowsOps.freeze` asks the idle proof a second time just before the close instead. The window
  between that answer and the close is open; the user guide says so.
- **Hermes already authenticates plugin routes.** Its web server requires the session token on
  every `/api/` path outside its public list; `authorize()` only adds the loopback check.
- **The dashboard siblings are imported as submodules of `account_switcher_dashboard`** when
  Hermes loads `plugin_api.py` by file path, never by putting `dashboard/` on the shared web
  server's `sys.path`, where `settings` and `compat` would shadow other modules. The helper
  scripts and the test suite still import the plain names. Thanks to teknium1 for the fix.
- **Hermes's venv Python re-executes a script under another interpreter** when run with site
  processing on; the real-host import check runs it with `-I -S` and adds the venv's
  `site-packages` by hand (see Testing).
- **Never import Hermes from a live checkout with a different `HERMES_HOME`:** it republishes that
  checkout's launchers pointing into the other home. Probes run against an exported copy.
- **Two gateway lifecycles, chosen by `gateway_service`:** `null` stops and starts the gateway
  with Hermes's own commands, one call per owning home, and finds a running gateway by scanning
  processes; a name uses the Windows service. Never `gateway stop --all` on Windows (it kills
  without draining); never trust `gateway start`'s exit code; set
  `HERMES_GATEWAY_INSTALL_START_ON_LOGIN=0` so a bare start cannot install a login task; identity
  is (pid, birth time), never pid alone.
- **A gateway Hermes relaunched hides `gateway run` inside `-c` code.** When Hermes finds its
  dependencies out of date at start (after an update), `hermes_cli/venv_sync.py` re-runs itself as
  `python -I -c "...; sys.argv = [..., 'gateway', 'run']; sys._hermes_relaunched = True; ..."`. The
  child is the gateway that writes `gateway_state.json`; only its launcher parent has `gateway run` in
  its arguments. Read by arguments alone, the record's PID looked hidden and every switch was refused
  with "a Hermes gateway is running that the Account Switcher cannot inspect" (the owner's PC,
  2026-11-22). `relaunched_argv()` reads that list as a literal (never runs it), only when the relaunch
  mark is present.
- **A killed gateway leaves its `gateway_state.json` saying `running`**, and Windows soon gives
  its PID to an unrelated program. `gateway_states()` used to see "live PID, months-old heartbeat"
  and refuse every switch with "Gateway activity is unknown" (the owner's PC, 2026-10-20: one
  profile's record from a standalone gateway killed two months earlier). `recycled_pid()` compares the
  record's `start_time` (Hermes's own centisecond creation-time stamp) with the live process and
  skips a record whose PID now belongs to someone else; a record without the stamp still blocks.
- **One reader for `gateway_state.json`.** `compat.read_gateway_record()` parses it (absent, unreadable,
  or a record with `fresh` = heartbeat within 120 s); `windows_ops.gateway_record()` adds `alive` (PID
  exists and is not recycled). `gateway_states()`, `gateway_setting_blockers()`,
  `service_owns_gateway()` and setup's `gateway_service_found()` all read through it and differ only in
  policy. `recycled_pid()` fails closed: only a centisecond stamp that differs by more than Hermes's own
  2 s allowance proves a recycled PID. A stamp in another unit, no stamp, or a process that cannot be
  inspected is never proof, because ignoring a live gateway would leave it on the previous account.
- **Gateway commands go through Hermes's launcher (`bin/hermes.exe`)**, never
  `python -m hermes_cli.main`: that form starts a gateway that exits at once.
- **Stock Hermes serves no health address.** With `gateway_service: null`, health is the
  gateway's own fresh status record naming a live process.
- **A fresh install has no gateway at all** until the user sets up messaging. The switch then
  restarts Hermes Desktop alone; a gateway that appears mid-switch aborts it before any change.
- **Stock Hermes ships no PyYAML.** Use `compat.safe_yaml_load`.
- **Never install or update Hermes from an administrator session:** its package manager writes
  tool folders only the owner can read, and an elevated installer makes the owner the
  Administrators group. An SSH session into Windows is an administrator session.
- **Nothing the plugin starts may inherit the Desktop backend's `PYTHONPATH`:** with it, importing
  any Hermes module relaunches the process under another interpreter and exits. Every child goes
  through `worker_launch.clean_env`. The same function drops a Claude Code session's variables
  (`CLAUDECODE`, `CLAUDE*`, `ANTHROPIC_*`; never `CLAUDE_SUBSCRIPTION_DIRECTSDK_*`) when this process
  descends from one: a gateway started with them keeps them until its next restart, and the Claude
  provider refuses every turn while `ANTHROPIC_BASE_URL` is set, at any value. The switch itself still
  reports success, and Hermes answers on its fallback model. Since 1.4.8 that state is reported:
  `claude_refusals` mirrors the provider's own refusal rule, `claude_refused_warnings` reads the
  running gateway's environment (`gateway_environment`, psutil; unreadable is never called broken),
  `preflight` returns it as `claude_refused`, in `blockers_claude` and as a Claude warning, the worker
  refuses a Claude change on it, `verify_stores` fails a switch whose restarted gateway has it, and
  `/status` on the unified runtime adds the warning from its own environment. No Claude turn is ever
  sent to test this. The worker catches `BaseException`, so a process exit becomes
  a failed receipt.
- **A backend never calls itself over HTTP:** `/preflight` answers for its own process directly.
- **A single-profile Desktop backend has no `--profile` argument**; discovery names it `default`.
- **The installer keeps everything except the live plugin out of `plugins/`:** Hermes loads every
  folder there. Rollback and staging copies live in `plugin-data/account-switcher/installer/`.
- **The plugin's button ships hidden.** The user turns on the switch on the plugin's card under
  Capabilities → Plugins → Installed. `hermes plugins enable` alone does not show the button.
- **A new Windows has no working `python`:** the command is a stub that opens the Microsoft Store.
  Everything a user runs goes through `setup.cmd`, which uses `tools\python-*` inside the Hermes
  home. That Python has no psutil; anything importing `windows_ops` needs Hermes's runtime
  environment, which `claude_login.py` finds by itself.
- **Hermes's official Windows installer (`Hermes-Setup.exe`) builds the same install as the
  install script.** There is no separate packaged layout to support today.
- **The Claude provider installs as `claude-subscription-directsdk-experimental`**, its catalog
  name is `claude-subscription-directsdk`, and as a model provider it needs no `enabled` entry.
  Only an explicit `disabled` entry counts against it.
- **A switch can find a Claude login already dead, and Claude Code then empties it.** The idle account's
  access token has usually expired, so the identity check lets Claude Code renew it (`_handshake`). If
  Anthropic answers that renewal with `invalid_grant` (the saved refresh token was revoked, expired or
  already used), Claude Code 2.1.x itself blanks `accessToken`, `refreshToken` and `expiresAt` in that
  folder's `.credentials.json` (its `tengu_oauth_refresh_token_cleared_on_disk` path), and only if the file
  still holds that same refresh token. The switcher never writes the file. Putting the old file back would
  not help: Anthropic refuses that token for every caller. The check names this case and asks for a new
  sign-in. The usual cause is the sign-in's own limit: `refreshTokenExpiresAt` is set at sign-in, about 28
  days later, and renewals do not move it (seen on the owner's PC, 2026-10-23). `sign_in_expired()` reads it:
  such an account shows as not logged in, and the check refuses it without renewing.
  `sign_in_warnings()` adds a Claude notice to the dialog from `SIGN_IN_NOTICE_DAYS` (3) before that date.
- **`active_agents` in `gateway_state.json` is not everything a stop interrupts (1.4.11).** It leaves out a
  session's background jobs, and Hermes refuses `gateway stop` over them. `gateway_states` therefore returns
  the larger of the file's count and `compat.gateway_live_work` (Hermes's own `live_work`, the question its
  stop guard asks) under the same key. Read gateway work through `gateway_states`, never from the file.
- **An `exhausted` mark in a Codex store outlives the wait it stands for (1.4.10).** Hermes clears it only
  when that profile next selects a Codex login. Whether the login is really out of service is worked out by
  `switch_core._benched_until`, a copy of Hermes's `_exhausted_until` / `_exhausted_ttl`
  (`agent/credential_pool.py`): the provider's reset time, else `last_status_at` plus 5 minutes (401), one
  minute (last non-dead login, or unverified billing) or an hour, else no wait. If Hermes changes those
  waits, change them here. A mark with no error code and no reset time is a failed token renewal, not a
  limit, and `health_warning` words it so. `model_cooldowns` are not read.
- **The year-long sign-in replaces the four-week one (1.4.9).** `claude setup-token` makes a one-year token
  that may only make model requests. The Claude provider (0.3.5 seen) reads `<folder>\oauth-token.txt` on
  every spawn and passes it as `CLAUDE_CODE_OAUTH_TOKEN`, which wins over the folder's `.credentials.json`
  (`claude auth status` then reports `authMethod: oauth_token`), so a live switch carries it with no restart.
  The token cannot read `/api/oauth/profile` (HTTP 403), so `claude_identity()` checks it by organization:
  an empty `POST /v1/messages/count_tokens` is refused with 400 before any model runs, and every answer to
  an accepted token carries `anthropic-organization-id` (401 for a refused token). That id must equal the
  one in `oauth-token-account.json`, recorded when the token was checked against the folder's own verified
  login (same call on the login's access token). A token without a record is checked against the folder's
  login on each switch until `setup.cmd claude <key>` records it. For a personal plan the organization is the
  account; on a Team or Enterprise plan it proves the organization only. Expiry is the record's `created` (or
  the file's time) plus 365 days; `YEAR_TOKEN_NOTICE_DAYS` (14). A dead or foreign token is removed by the
  guided step, never by a switch.
- **`claude setup-token` prints nothing unless it runs in a terminal.** With piped output it prints no link
  and waits. `claude_login.py` runs it in a hidden Windows pseudo console (`HiddenTerminal`, ConPTY through
  ctypes, 2000 columns so nothing wraps), takes the link and the token off its output, and writes the token to
  the folder without showing it. The child needs `STARTF_USESTDHANDLES` with empty handles, or it inherits the
  script's redirected handles and the pseudo console stays blank. The normal sign-in (`claude auth login`)
  runs there too (1.4.12): run in the user's own window it changed that window's keyboard mode, and a code
  pasted at the script's prompt was lost. After Claude Code exits, `wait_for` reads the output once more,
  because the last of it can arrive after the exit.
- **No code to paste: the browser link Claude Code wanted to open returns to it (1.4.12).** Both commands
  listen on `127.0.0.1` and try to open a link whose `redirect_uri` is `http://localhost:<port>/callback`;
  the link they print instead is the one whose page shows a code. `LinkCatcher` sets `BROWSER` to a small
  `.cmd` that writes its argument to a temporary file and opens nothing, and that link goes on the clipboard.
  A private window on the same PC approves and Claude Code finishes by itself. C (not Enter: a stray Enter
  left in the keyboard buffer from an earlier round triggered it on the owner's PC) falls back to the printed
  link and a pasted code, typed into Claude Code, then Enter separately; keys pressed before the link is shown
  are dropped. A pasted link is refused and the code asked for again, up to three times. A normal sign-in
  counts as soon as the new login file is written, whether or not Claude Code exits.
- **A round says OK only after a switch would accept it.** `make_year_token` stores the token, then calls
  `claude_identity()`; anything but `year token` removes it and reports FAILED with the reason. Each step
  is written, without tokens, codes or links, to `logs\account-switcher-sign-in.log`.
- **Claude's sign-in lands as whoever the browser is signed in as.** The identity check catches
  it. A private browser window avoids it.
- **The identity check reaches Anthropic over the network and can fail for a moment;** it retries
  once.
- **`hermes -p <profile> plugins enable` only knows a plugin installed in that profile's own
  `plugins` folder.** Every profile needs its own install.
- **A profile without Codex logins of its own uses the first profile's.** The plugin skips such a
  profile's store when writing; the profile follows the first profile's order anyway.
- **Hermes renews an expired Codex login by itself within seconds.** A refusal for an expired
  login is normally gone at the next check, and a test that fakes expiry must expect the login to
  be renewed for real.
- **Hermes keeps its per-login request counter in memory only.** It cannot show which account
  paid; `test-vm/vm-billing-proof.py` reads the login off the wire instead.
- **Tombstoned profiles are not stores:** `profile_homes()` skips any profile with a
  `profiles/.deleted/<name>` marker.
- **Configured order is not the paying account:** `/status` carries `codex.effective` and
  `codex.warnings`.
- **The stage in a failure message is the stage that failed.** Recovery moves the receipt's stage
  on when it reopens Hermes; `failed_during` keeps the original.
- **The local diagnostic worker preserves safe failure details.** `failure_details` records the
  exception type, the last eight basename/function/line frames, and integer `errno`/`winerror`
  values. It excludes exception text, full paths, source lines, locals and credential values.
  Added after 1.2.2 and published in 1.2.3; the dialog's existing message is unchanged.
- **Receipt replacement tolerates brief Windows reader locks.** A status reader can prevent
  `Path.replace` with WinError 5, 32 or 33. The writer retries only replacement for at most one
  second, preserves the previous receipt meanwhile, and propagates persistent or other errors.
- **Backend verification retains its last check.** Failure receipts include the discovery/HTTP/
  account-check phase and safe details, so the 75-second deadline does not erase the underlying
  reason. The idle, process-identity and account checks are unchanged.
- **Hermes Desktop rebuilds a status-bar item whenever that side's item list changes.** Its
  `useStatusbarContributions` wraps each `render` in a new function when the area's snapshot changes, so
  the item's component remounts with fresh state; the switch dialog opened and vanished on the first
  click (owner's PC; what changes the list there was not identified). `register()` therefore keeps the
  dialog's open flag in a per-registration holder (`kept`) that the rebuilt button reads on mount (1.4.4).
- **Hermes Desktop reloads the whole plugin when its copy of `plugin.js` is merely read** (the real
  cause of the first-click close, found 2026-11-19 on the owner's PC). Desktop watches
  `desktop-plugins/account-switcher/plugin.js` with `fs.watch` on its folder to hot-reload edits. On
  Windows `fs.watch` also reports a last-access update, which NTFS makes on a read at most once an hour;
  the reload runs `register()` again and the open dialog vanished. Opening the dialog runs `/preflight`,
  whose stale-Desktop check read that copy, so the first click of the hour closed the dialog and the
  second did not. Measured on the owner's PC: a plain read gives a `change` event, `os.stat` and the read
  below do not. Since 1.4.5 the check compares size and modified time first (Desktop keeps the installed
  file's time on its copy, so an up-to-date copy is not opened) and otherwise reads through
  `_read_leaving_access_time` (SetFileTime 0xFFFFFFFF on the handle). The dialog's `kept` holder also
  lives on `globalThis`, so anything else that touches the file (a search, a virus scan) can no longer
  close the dialog.- **The active-work blocker has no job names**, on purpose: the lookup that provided them was
  outside the plugin kit.
- **After any Hermes update:** acceptance is the real dialog showing selectors, and a real switch.
- **The interface tests run against a stand-in.** They cannot see how the real app draws a
  control; the solid-blue status button was found only on a real machine.
- **Receipts:** failed receipts are labeled "Last switch attempt" and never block a new switch.
- **Honesty rule for the docs:** a line stays "not run" until it ran, with a receipt.

## Testing

```
python -m pytest tests -q          # backend suites
npm ci                             # interface test dependencies
npm test                           # interface suite
```

GitHub Actions (`.github/workflows/tests.yml`) runs the backend suites on Windows and Linux and
the interface suite on Linux, on every push to `main` and every pull request. Tests that need
Windows APIs or drive-letter paths carry `@pytest.mark.windows` and are skipped on other systems,
so only the Windows job proves them.

Current counts: 428 backend, 52 interface. The 1.2.3 runtime support was proven on the owner's
PC with one real switch: `docs/receipts/2026-10-17-unified-runtime-owner-pc.json`. Live evidence and what is still not run:
[docs/acceptance.md](docs/acceptance.md).

The real-host import check loads `dashboard/plugin_api.py` the way Hermes's web server does
(`spec_from_file_location`, in Hermes's own Python environment with the live checkout
importable), lists the mounted routes, asserts no generic sibling name and no `dashboard/` entry
landed in that interpreter, runs `compat.require_switch_interfaces()` and reads the idle proof.
It reads only. Run it with Hermes's venv `python.exe -I -S`, passing the venv's `site-packages`
(and its `win32`, `win32\lib`) as extra path entries.

## Further reading

[README.md](README.md) · [USER-GUIDE.md](USER-GUIDE.md) ·
[docs/compatibility.md](docs/compatibility.md) · [docs/acceptance.md](docs/acceptance.md) ·
[docs/release-notes.md](docs/release-notes.md) · [docs/license-decision.md](docs/license-decision.md)
