# Release notes — Hermes Account Switcher

## 1.4.13

Steadier Claude sign-in prompts, after the first real run of 1.4.12.

- **Seen.** 1.4.12 worked on a real PC (the browser return finished rounds with no code), but a leftover Enter
  in the keyboard buffer switched one round to the code fallback in its first second, and in another round
  the sign-in link was pasted at the code prompt, which failed the account.
- **Changed.** Keys pressed before the link is shown are dropped, and the fallback needs C instead of Enter.
  A pasted link is refused with "That is the sign-in link, not the code" and the code is asked for again
  (three tries). The text says an emailed sign-in code goes into the browser page. A normal sign-in counts as
  soon as its login file is written.

## 1.4.12

The Claude sign-in step no longer needs pasted codes, and it never reports OK for an account it did not finish.

- **The failures (seen on a real PC).** In the normal sign-in round, `claude auth login` shared the user's
  terminal, changed its keyboard mode, and the code pasted at the script's prompt was lost; Claude Code had
  already blanked the expired login, so the account was left with none. In the year-long round a code went
  in but no token was stored, and the run said so only in passing.
- **No pasting.** Claude Code's own browser link returns to it on `localhost`. `LinkCatcher` catches that link
  (it opens nothing) and puts it on the clipboard; approving in a private window finishes the round. Enter
  falls back to a pasted code.
- **Both rounds in the hidden terminal**, the code and its Enter typed separately, and the output read once
  more after Claude Code exits.
- **OK means verified.** Each account ends OK only when its year-long sign-in is stored and accepted by the
  same check a switch runs; otherwise FAILED with the reason. The summary names accounts as "Claude as
  <email>". Steps are logged to `logs\account-switcher-sign-in.log` without secrets.

## 1.4.11

A switch that restarts the gateway now waits for a session's background job instead of failing on it.

- **The defect.** `gateway_states` read `active_agents` from `gateway_state.json`. That count leaves out a
  session's background jobs (`process run`); the file names them, in `active_work`, only while draining.
  Hermes's stop guard (`hermes_cli/gateway_lifecycle_guards.py`) counts them and refuses `gateway stop`
  without `--yes`. So preflight and the drain check both passed, the stop was refused, and the switch ended
  with "The Hermes gateway did not stop." No account was changed.
- **Seen.** A gateway with `active_agents` 0 and one background build job: `gateway_idle()` said idle and
  `hermes gateway stop` refused, naming the job.
- **The change.** `compat.gateway_live_work(home)` asks Hermes the question its stop guard asks
  (`live_work`, answered by the running gateway over its control pipe). `gateway_states` reports the largest
  of that answer, the file's count and the units the file names, as `active_agents`, so every idle test
  (preflight, the drain check, the plugin reload, the guard after a live switch) sees the same work a stop
  would interrupt. On a Hermes without the stop guard the file's count stands, as before.
- **Not changed.** The plugin still never passes `--yes`: it waits, it does not interrupt.

## 1.4.10

A Codex login that Hermes is using again is no longer reported as at its usage limit.

- **The defect.** `switch_core._usable` treated an `exhausted` row as out of service unless it carried a
  numeric `last_error_reset_at` in the past. Hermes writes that field only when the provider gave a reset
  time. Without one, Hermes (`_exhausted_until` / `_exhausted_ttl` in `agent/credential_pool.py`) waits from
  `last_status_at`: 5 minutes after a 401, otherwise an hour, or one minute when no other login is left or
  the billing verdict is unverified; with no `last_status_at` it does not wait at all. The word `exhausted`
  stays in the store until that profile next selects a Codex login, so the old rule warned indefinitely.
- **Seen.** A row marked at 03:15 with no error code and no reset time (what `_mark_exhausted(entry, None)`
  leaves when a token renewal fails non-terminally). Hermes used the login again from 04:15; the window
  still said "has reached its usage limit, so Codex is billing ..." at 09:30.
- **The change.** `_benched_until(row, sole)` applies Hermes's rule, including a reset time written as
  milliseconds or ISO-8601 text. `effective()` passes whether the store has one non-dead login left.
- **The wording.** `health_warning` keeps "has reached its usage limit" for a row with a reset time or a
  429. Any other exhausted row reads "Hermes set <account> aside after an error" and gives the minutes left.
- **Not covered.** Hermes's per-model cooldowns (`model_cooldowns`) are still not read.

## 1.4.9

Claude accounts get a year-long sign-in, so Hermes stops needing a new Claude sign-in every four weeks.

- **The gap.** The folder's own Claude login stops renewing about 28 days after sign-in
  (`refreshTokenExpiresAt`), so every account needed `setup.cmd claude <key>` each month.
- **The change.** `claude_login.py` now follows a verified login with `claude setup-token` (one browser
  approval) and stores the year-long token as `oauth-token.txt` in the account's folder, where the Claude
  provider already reads it. It is kept only when its Anthropic organization matches the verified login's.
- **The check.** `claude_identity()` verifies a folder's year-long token by organization, through a token
  count that is refused before any model runs (nothing billed), against `oauth-token-account.json`.
  `claude_accounts()` reports such an account as logged in until a year after the token was made, and the
  window warns 14 days ahead.
- **Limits.** The token may only make model requests: Remote Control and claude.ai connectors do not work
  with it, which Hermes does not use. On a Team or Enterprise plan the check proves the organization, not the
  seat.

## 1.4.8

The plugin says so when Hermes cannot use Claude at all.

- **The gap.** The Claude subscription provider refuses every turn from a process whose environment
  holds `ANTHROPIC_BASE_URL` (at any value) or switches on Bedrock, Vertex or Foundry. Hermes then
  answers on its fallback model. A switch on such a gateway wrote the choice, read it back and reported
  success; nothing looked at whether the gateway could use the account.
- **The check.** `claude_refusals(env)` applies the provider's rule to an environment.
  `claude_refused_warnings()` reads the running gateway's environment and returns the reason as text.
  A gateway that cannot be read (run by another account) is never reported as broken. No Claude turn is
  sent.
- **Where it shows.** `preflight` returns it as `claude_refused`, in `blockers_claude` (a Codex-only
  switch is not stopped) and among the Claude warnings; the worker refuses a Claude change with the
  reason; `verify_stores` fails a switch whose restarted gateway is in that state; `/status` on the
  unified runtime, which the gateway itself serves, adds the warning from its own environment.
- Tests: the rule, the unreadable gateway, the preflight shape, the worker's refusal for Claude only, and
  the failed verification after a restart.

## 1.4.7

A gateway the plugin starts no longer inherits a Claude Code session.

- **The cause.** `gateway_command` and the worker launch passed on the whole environment of the process
  that asked, minus `PYTHONPATH` and `PYTHONHOME`. When that process descended from a Claude Code session
  (a switch or a gateway start asked for by an agent working in one), the new gateway got the session's
  variables, `ANTHROPIC_BASE_URL` among them, and kept them for as long as it ran. The Claude subscription
  provider refuses a turn when that variable is set at all (`OAuth provider refuses conflicting native
  auth/backend overrides: ANTHROPIC_BASE_URL`), so every Claude turn failed before sending anything and
  Hermes answered on its fallback model. The switch itself succeeded and said so. Seen on a real PC on
  2026-11-22: the running gateway's environment held `CLAUDECODE`, `CLAUDE_CODE_ENTRYPOINT` and
  `ANTHROPIC_BASE_URL`.
- **The fix.** `worker_launch.clean_env`, which every child already goes through, drops `ANTHROPIC_*`
  and `CLAUDE*` when `CLAUDECODE` is present. `CLAUDE_SUBSCRIPTION_DIRECTSDK_*` (the provider's own
  settings) is kept. Outside a Claude Code session nothing changes, so a user's own `ANTHROPIC_API_KEY`
  still reaches Hermes.
- **A gateway already started that way** keeps the variables until it is restarted from outside a Claude
  Code session, or by 1.4.7.
- Tests: a gateway start and a worker launch from inside a session carry none of its variables and keep
  the provider's; outside a session the user's Anthropic settings pass through.

## 1.4.6

Switching keeps working after a Hermes update. Also ships 1.4.5, which was never published on its own.

- **The cause.** When Hermes finds its dependencies out of date at start (after an update), it re-runs
  itself as a child process (`hermes_cli/venv_sync.py`, `relaunch_command`). The gateway that writes
  `gateway_state.json` is then that child, and its own arguments carry `gateway run` only inside `-c`
  code; only its launcher parent says it in its arguments. The gateway search matched arguments, found
  only the parent, and so read the child's record as a gateway it could not inspect. Every switch was
  refused with "A Hermes gateway is running that the Account Switcher cannot inspect". Seen on the
  owner's PC on 2026-11-22, right after a Hermes update.
- **The fix.** `relaunched_argv()` reads the relaunch's `sys.argv = [...]` as a literal (parsed, never
  run), only when Hermes's relaunch mark is present; the gateway search matches on that list.
- **The window's wording.** A refused check now also reports what a switch would restart, so the window
  no longer falls back to "the gateway will restart and Hermes Desktop will close and reopen" where
  nothing restarts.
- Tests: the relaunched child is the running gateway, its record does not block, look-alikes are not
  counted, and a refused check carries the restart shape. Checked read-only against the owner's PC
  while it was blocked: the new search finds the gateway and reports no blocker.

## 1.4.5

The switch window stays open on the first click. This time the cause is found and removed.

- **The cause.** Hermes Desktop watches its own copy of the window's file (`plugin.js`) so that an edit
  reloads the plugin at once. On Windows that watch also fires when the file is merely read, because
  reading it updates the file's last-access time, which Windows does at most once an hour. Opening the
  window ran a check that read Desktop's copy (to tell whether Desktop was still showing an older
  window), Desktop took the read for an edit, reloaded the plugin, and the window it was showing was
  gone. Within the hour the read changed nothing, so the second click stayed open. Proven on the
  owner's PC on 2026-11-19: a plain read of the file sets off Desktop's watch; the reads 1.4.5 uses do
  not.
- **The fix.** The check now compares the two files' size and modified time first, so an up-to-date
  copy is not opened at all, and when it must read the copy it reads it without touching the
  last-access time. It still says when Hermes Desktop must be restarted after an update.
- **And a safety net.** The window remembers it is open even across a reload of the whole plugin, so
  anything else that reads the file (a file search, a virus scan) cannot close it either. 1.4.4 kept it
  open only when Desktop rebuilt the button, which is not what happened here.
- Tests: a reload of the plugin with the window open (fails on 1.4.4), the check never reading Desktop's
  copy plainly (fails on 1.4.4), and, on Windows, the last-access time left alone.

## 1.4.4

The switch window no longer closes by itself right after it opens.

- **The window survives a rebuilt status-bar button.** Hermes Desktop gives a plugin's status-bar item
  a new component whenever the list of items on that side of the status bar changes, and the new one
  starts with fresh state. The window's "open" flag lived in that state, so the first click could open
  the window and lose it at once; the second click worked. The flag is now kept outside the component,
  once per registration, and the rebuilt button comes back with its window open. Cancel and the close
  button still close it.
- Nothing else changed: the backend, the switch and the settings are those of 1.4.3.
- Found on a real PC and traced in Hermes Desktop's source (`useStatusbarContributions`). An
  interface test rebuilds the item with the window open; it fails on 1.4.3. What changes the status
  bar's item list at the first click was not identified, so not every PC shows the fault.
- Confirmed after release: 1.4.4 was installed on a PC where the first click failed every time, and
  the window now stays open on the first click.

## 1.4.3

Switching takes about two seconds (measured on the owner's PC: 1.9 s, down from about 16 s).

- **Every profile is written at once.** A switch runs Hermes's own commands for each profile, and each
  one starts Hermes afresh, which takes seconds on Windows. The Claude writes ran one profile after
  another and the Codex writes eight at a time; now all profiles are written side by side, each still
  touching only its own files.
- **The Codex cooldown reset runs only where it is needed.** It used to run for every profile; now only
  where the chosen login actually carries a cooldown or error, which the receipt names.
- **One Hermes does all the writing.** Instead of starting Hermes once per profile, the switch starts
  one Hermes helper while it checks the logins and runs Hermes's own write functions for every profile
  through it, with Hermes's own file locking. If the helper is unavailable (for example a Hermes update
  renamed a function), the switch uses the per-profile commands and says so.
- **The check after the switch no longer asks OpenAI and Anthropic again** for a switch without a
  restart; both logins were confirmed seconds earlier and nothing about them changed.
- **Hermes is loaded before you click.** While Hermes Desktop is open, one small waiting worker keeps Hermes
  loaded for the next switch, so a click no longer waits for Hermes to start. It changes nothing until you
  switch, and it is replaced every half hour and after an update.
- **No start-up pause** for a switch that restarts nothing.
- The window says how many seconds the switch took, and the receipt records each step.
- **A Claude login that cannot be checked now says why**: its sign-in had expired and Claude Code could
  not renew it (or was not found), Anthropic refused it (with the HTTP status), or Anthropic could not be
  reached. If Anthropic has stopped accepting the saved sign-in, Claude Code signs that account out while
  renewing it; the message now says so and asks for a new sign-in instead of "recheck".
- **A Claude account whose sign-in has run out shows as not logged in.** Anthropic asks for a new sign-in
  about four weeks after the last one; the window now marks such an account and the switch names the date,
  instead of trying a renewal that cannot work. The window warns three days before an account's sign-in runs out.

## 1.4.2

A Codex switch no longer waits for Hermes to finish what it is doing. Installed on the owner's PC and
used for a switch during a working agent session before release.

- **Codex switches at once, even mid-session.** A switch without a restart no longer holds Hermes or waits
  for running work, so it no longer gives up after a minute during a long agent session, and no message is
  turned away. A reply already running finishes on the account it started with; every chat uses the new
  account from its next message. A prompt waiting on you no longer blocks it either.
- **The switch puts your choice back if a running session undoes it.** A session that was running when you
  switched can save the old Codex order back when it renews a login or hits a rate limit. The switch keeps
  watching after it reports done, and puts the account you chose back first within seconds, each time
  noted in the receipt. It stops once the work that was running has finished, the gateway restarts,
  another switch starts, or after two hours.
- **The window warns if Codex is on the old account again.** If the account the last switch moved away
  from is first again, the Codex warning says so and asks you to switch again.
- A switch that restarts the gateway (Claude provider older than 0.3.1) still refuses while anything runs.
- Known limit: the switch itself takes about a minute on a PC with many profiles, because Hermes's own
  commands run once per profile. Chats keep working meanwhile; a faster apply is planned.

## 1.4.1

Running work no longer blocks a switch that restarts nothing. Installed on the owner's PC and both
paths used live before release.

- **A Claude-only switch is instant.** With the Claude provider 0.3.1 or later it no longer waits for
  Hermes to be idle and no longer turns messages away: a running reply cannot write the Claude choice
  back, so the switch applies at once and every chat uses the new account from its next message.
- **A Codex switch waits for the reply instead of refusing.** It turns new messages away, waits for the
  replies already running to finish (checking twice a second, so it goes on at once when Hermes is
  idle), and gives up only after a minute. A prompt waiting on you still blocks it: that can hold a reply
  open for hours. The window says "Waiting for the current reply to finish" meanwhile.
- A switch that restarts the gateway (an older Claude provider) still refuses while anything runs.
- Known limit: a long agent session (one running commands for minutes) keeps a Codex switch waiting
  until the minute runs out, and the switch then changes nothing. A later release will switch Codex
  at once and repair the order if a running session writes the old one back.

## 1.4.0

Switching no longer restarts anything on Hermes 0.22 and later. Installed on the owner's PC and used
for a real switch before release.

- **No restart on the unified gateway runtime.** The gateway reloads the Codex logins at the start of
  every turn and rebuilds a chat's agent when the login changes, and the Claude subscription provider
  (0.3.1 and later) reads its `claude_config_dir` setting on every request. So the switch now uses the
  gateway's drain marker to stop new turns for the moment it takes, changes the stores while nothing
  runs, reads them back, and lifts the marker. Hermes turns away a message sent during that moment
  (send it again); every chat uses the new accounts from its next message. With an older Claude
  provider, a switch that includes Claude still restarts the gateway, as before.
- **Claude is now selected through the provider's own setting as well as `.env`.** The provider reads
  `claude_config_dir` ahead of the `.env` variable, so a value someone had put there by hand used to make
  a Claude switch silently do nothing while the dialog said it worked. The switch now writes both to
  the same folder, and the selection shown is the one the provider actually uses.
- **The button reads "Switch completed" only for a switch the window watched finish.** A finished
  result read from disk when the window opens stays in the result note, but the button reads "Switch
  account".
- Trade-off: the first message after a switch cannot reuse the old account's prompt cache.

## 1.3.3

Makes switching quicker and the switch window calmer. Tested on the owner's PC before release.

- **The switch window no longer shows stale state.** The last switch result can be dismissed, and an
  old failure becomes a neutral "earlier attempt" note after a clean Recheck. When the chosen accounts
  are already in use, the window says so instead of "pick a different account".
- **The button reads "Switch completed" after a finished switch** and goes back to "Switch account"
  when a choice changes. A switch that finishes with the window open takes a fresh check.
- **A Claude login file that is briefly locked** (Claude Code renewing its token) is retried, then
  reported as unreadable, not as signed out.
- **A Codex switch keeps the gateway down for seconds, not a minute.** Each profile's Codex login order
  was changed one profile after another, two Hermes commands each, while the gateway was stopped. With
  ten profiles on the owner's PC that took about a minute, long enough for Hermes Desktop to start a
  gateway of its own, which the restarted gateway then replaced: the open chat dropped twice. The
  profiles are now changed side by side (each profile still in the same order), and the receipt records
  how long the step took.
- **A switch says when Hermes Desktop must be restarted to load an update.** Hermes Desktop runs its own
  copy of the switch window, made when Desktop starts; a gateway restart does not refresh it. After an
  update installed while Desktop was open, the owner kept seeing the old window and its red connection
  errors. The switch now refuses with "Hermes Desktop is still showing the previous version of this window"
  until Desktop is restarted, which every version of the window shows, and the installer's result says so.
- **The planned gateway restart stays calm for 3 minutes.** After that the note turns red and names
  `hermes gateway status` and the switch receipt. A failure the switch itself reports is red at once.
- **All gateway checks read the gateway's status record the same way.** Three checks parsed
  `gateway_state.json` with their own rules, and the 1.3.2 dead-record fix reached only one.
- **A live gateway is never mistaken for a dead one because of its timestamp's unit.** A record whose
  `start_time` is not in Hermes's centisecond scale used to be compared as if it were, so a live
  gateway could be ignored and left on the previous account. Such a record now stays in the check.
- **A recycled process number is recognised in every check**, including the hidden-gateway warning
  and the check that the declared Windows service owns the gateway.

## 1.3.2

Fixes a switch refused with "Gateway activity is unknown; restart refused." while nothing was
wrong. 1.3.1 was not published on its own; this release carries it (below).

- **A dead gateway's leftover record no longer blocks switching.** A gateway that was killed
  without cleanup leaves its profile's `gateway_state.json` saying `running`. Once Windows gave that
  process number to an unrelated program, the switcher saw a live process with an old heartbeat
  and refused every switch. Found on the owner's PC: a record left by a profile's standalone
  gateway two months earlier. The switcher now compares the record's `start_time` (Hermes's own
  process-creation stamp) with the live process and ignores a record whose number now belongs to
  something else. A record without that stamp still blocks, as before.

## 1.3.1

Fixes a switch that reported "complete" while the declared gateway service was left stopped.
Found on the owner's PC on 1.3.0; 1.2.3 has the same gap.

- **The switch now proves the declared Windows service serves afterwards.** On Hermes 0.22, Hermes
  Desktop starts a gateway of its own within seconds of the service stopping. A service that does
  not start with `--replace` then exits beside it, and 1.3.0 accepted "a new gateway answers" as
  proof. Verification now waits up to a minute for the root gateway ledger to name a process owned
  by that service, and fails with a message naming the service otherwise.
- **Preflight refuses while a gateway other than the declared service is serving**, so a switch is
  never started from that state.
- The user guide's new "Gateway service" section says what the service needs:
  `hermes gateway run --replace`.

## 1.3.0

The plugin is renamed from `codex-account-switch` to `account-switcher`. It switches Claude
accounts as well as Codex logins, and the old name said only Codex. The repository keeps
its name. Nothing about how a switch works changed.

- **New name everywhere it appears:** the plugin and catalog name, the install folder
  (`plugins\account-switcher`), the settings folder (`plugin-data\account-switcher`), the receipt and
  lock files (`logs\account-switcher-last.json`, `logs\account-switcher.lock`) and the plugin's routes.
- **The offline installer moves a 1.2.3 install over.** It copies the settings from the old
  folder when the new one has none (it never overwrites), and removes the old plugin folder only
  when the installer wrote it and nothing in it changed; otherwise it keeps the folder and says so.
  It refuses while a switch lock from the old name exists. It still never enables a plugin.
- **One step is yours after updating:** run `hermes plugins enable account-switcher` in every
  profile, then `hermes plugins disable codex-account-switch` (or remove it from the list) and
  restart Hermes. Installed from the catalog instead? Run `hermes plugins install account-switcher`,
  then `hermes plugins remove codex-account-switch`; copy
  `plugin-data\codex-account-switch\settings.json` to `plugin-data\account-switcher\` first.

## 1.2.3

Supports Hermes 0.22, whose unified gateway runtime runs every chat in the gateway: Hermes Desktop
no longer starts a backend of its own. On that runtime 1.2.2 refused every switch with "No live
Desktop backends were found."

- **On Hermes 0.22 and later a switch restarts only the gateway.** The plugin detects the runtime
  (`hermes_cli.gateway_runtime` present), takes Hermes's own idle proof inside the gateway that
  serves the dialog, holds every turn with the gateway's drain acknowledgement, stops and starts the
  gateway, and verifies a new gateway process and every stored selection. Hermes Desktop stays open
  and reconnects by itself. Preflight answers and receipts carry `desktop_restarts: false`; the
  dialog says Desktop reconnects instead of reopening. Earlier Hermes keeps the 1.2.2 behaviour.
- **A request merely in flight no longer reads as "already closing".** Hermes reports its admission
  ledger while one admitted request is still being answered (seen in the first seconds after
  Desktop opens). The plugin asks again for about two seconds and only then refuses, with "Hermes
  is handling a request; retry in a moment."
- **Windows receipt contention.** A status poll that briefly holds the receipt file no longer fails
  a switch at its last write: the replacement is retried for up to a second. Failed switches keep
  safe diagnostics (stage, file and line, OS codes; never text or secrets).

## 1.2.2

Answers the Hermes plugin catalog review of 2026-10-01 (NousResearch/hermes-agent pull request
129693, reviewer teknium1). Nothing about how a switch is applied changed.

- **The plugin touches Hermes only through public surfaces.** The Hermes catalog lists no plugin
  that replaces, wraps or rebinds Hermes code. The plugin used to swap in its own dispatcher for
  Hermes Desktop's requests so that, once a switch was cleared, new requests were held back for up
  to three minutes while Desktop closed; it also read private names of the Desktop server. All of
  that is gone, with the `/freeze` and `/release` routes and the `guard_installed` field. The
  refusal stays: "is this Desktop backend idle" is now Hermes's own answer
  (`hermes_cli.web_server_idle_proof.idle_proof`, the probe Hermes Desktop uses before it retires
  a backend), asked once for the dialog and once more right before the window closes. It covers
  conversations running, starting or waiting for input, background work a conversation owns, and
  scheduled jobs mid-run; an answer Hermes cannot give is a refusal. **What is lost:** the hold. A
  conversation started in the seconds between the last idle answer and the window closing is
  closed with the window. The user guide says so.
- **Dashboard modules no longer land on the shared web server's `sys.path`.** Hermes loads the
  backend by file path into its long-lived web-server process; the siblings are now imported as
  submodules of a package named after this plugin instead of as top-level `settings`, `compat`,
  … modules that could shadow Hermes or another plugin. The helper scripts and the test suite are
  unchanged. Contributed by teknium1 (SmelterLabs/hermes-account-switcher pull request 1).
- **The one automatic token action is documented.** Before using a Claude login whose token has
  expired, the plugin runs the `claude` CLI once against a closed local port so the CLI renews its
  own token; that renewal goes to Anthropic and rotates the refresh token in that account's
  `claude-auth` folder. The README said "no automatic rotation of any kind"; it, the catalog
  description and this file now say what happens. The renewal itself is kept: without it every
  switch to a Claude login that had gone unused long enough to expire would be refused.
- **A Claude sign-in made as the wrong account is deleted, as the documents said.** The code kept
  the mismatched `.credentials.json` in the folder and only refused to use it. It is now removed
  from that folder (nothing else in the folder is touched) and the message says to sign in again
  in a private browser window. A login that merely could not be verified, for example during a
  network blip, stays.
- **The plugin no longer reads which login a running conversation holds** (`live_pools` in
  `/local-state`): that read went through private Desktop server state, and after a restart there
  are no running conversations to read. The saved stores and each reopened backend's own selection
  are still verified.
- Hermes authenticates every plugin route itself; the plugin's own check is now only "the caller
  is on this PC".

## 1.2.1

- **The button works out which machine it is talking to.** Hermes Desktop sends a plugin's
  requests to the machine the chat you have open runs on. With a chat on a remote or SSH
  connection active, the button asked that machine, which answered "not available (404)",
  and the dialog blamed the plugin's enablement. A machine with the plugin installed would
  have been switched instead of this PC. The button now sends nothing while a remote chat is
  active: it reads "Account switch: this PC only" and the dialog says to open a chat on This
  device. Desktop builds that do not report the active connection behave as before, and their
  404 message now names this cause first.
- **Recheck reads the account status again** as well as re-running the safety check, so the
  dialog recovers at once after you move to a local chat.

## 1.2.0

The first public release: 1.2.0-rc.4, which was proven live on real machines with real
accounts, with the version number, the wording of the documents and the one fix below. The
catalog submission drafts are no longer part of the release archive.

Changes found by installing the plugin the way a user would on a PC whose gateway runs as
a Windows service:

- **A gateway run by a Windows service is found by setup and never skipped by a switch.** Such a
  gateway hides its command line from an ordinary program, so settings written by `setup.cmd`
  said "no service", the plugin then saw no gateway at all, and a switch would have restarted
  Hermes Desktop alone and left the gateway on the previous account. `setup.cmd` now finds the
  service from the gateway's own status record and the process tree above it, and the plugin
  refuses to switch while a gateway is running that its settings do not account for, naming
  the service and the command. `setup.cmd service <name>` sets the service by hand.
- **Setup asks for a short name for each Codex account.** It used to take the name Hermes
  keeps for the login, which for a login added without a name is "device_code": the button
  read "Codex: Device_Code". Enter takes the name offered, which for such a login is now the
  first part of the email address. Only a short plain name is taken: a command typed ahead
  while setup was waiting used to become the account's name.
- **The dialog sets the plugin up.** Before there are settings the button reads "Account
  switch: set up"; the dialog lists the Codex and Claude accounts already signed in, takes a
  name for each and saves. It used to show an error that told the reader to find a folder and
  run a command, which is the first thing a catalog install would have shown.
- **An agent can do the setup.** `setup.cmd show` prints what setup found and changes nothing;
  `setup.cmd auto "email=Name" ...` writes without asking. The dialog copies a brief for an
  agent that uses them and leaves signing in and switching to the person.
- Setup finds the Claude accounts already signed in under `claude-auth`, and asks Anthropic
  whose each login is. `setup.cmd` and `setup_settings.py` are installed with the plugin's
  code, so they are in the same place however the plugin was installed.
- **A profile that stood idle no longer stops everything.** A Codex access token lapses after
  some days and Hermes renews it the next time its profile runs. The plugin read a lapsed one
  in any profile as a reason to refuse, so after two idle days in one profile it showed only
  an error. A lapsed login is now read like any other, and a switch to it goes ahead without the
  availability check, which a lapsed token cannot make; the receipt says so, and the button warns
  afterwards if Hermes could not renew it.
- **No console windows flash during a switch.** The worker that performs a switch ran with no
  console, so every console program started under it, including the git calls Hermes's own code
  makes to learn its version, opened a new console, and Windows 11 showed each one in Windows
  Terminal: six or seven flashes per switch on the author's PC, traced process by process. The
  worker and its helper commands now run in consoles created hidden, which Windows does not show.
- **A read-only request never blocks a switch.** Hermes Desktop re-reads the project tree, session
  lists and usage meters all the time; with a large project folder on OneDrive one of those was in
  flight at every try, and every switch was refused. Only a request that can start work blocks now,
  and the refusal names it and how long it has been running.
- A Codex login that has reached its usage limit is said to come back by itself; the warning
  used to say to sign in again, which would have changed nothing.
- A failed request is shown as the backend's sentence, without the error class, status code
  and braces Hermes Desktop wraps around it.
- The instructions name both switches a newer Hermes gives a plugin: the one on its card, and
  "Desktop" inside the opened card, which shows the button.

## 1.2.0-rc.4 (release candidate — NOT RELEASED)

Found by running refusals, failures and a Hermes update on a real stock Windows install.

- **A switch cut off while Hermes was closed no longer locks the plugin for good.** After a crash
  or a power cut the plugin said "An account switch is already in progress" forever, and the
  installer refused as well. Reopening Hermes Desktop now clears a switch whose worker is proved
  gone, at any stage, removes the plugin's own gateway drain markers, and the dialog says where
  the switch stopped and whether the gateway needs starting. Nothing is reordered by the
  recovery.
- **Claude switching was refused on every real install.** The check for the Claude provider
  plugin looked for the wrong folder name and demanded an `enabled` entry the provider does not
  need. Found while preparing the first live Claude run; Claude switching is now proven live.
- **New: `setup.cmd`.** One command installs the plugin and sets up the accounts, using the
  Python Hermes brings: a new Windows has no working `python`. It finds the Hermes folders and
  the Codex accounts already signed in and writes the settings file after a yes.
  `setup.cmd claude <key> <email>` adds a Claude account and signs it in;
  `setup.cmd profile <name>` installs into one more profile.
- The Claude identity check retries once, so a network blip does not read as a bad login.
- `claude` is also found where Anthropic's installer puts it, which is not on PATH.
- Hermes installed with its official Windows installer is supported: it builds the same install
  as the install script.
- Failure messages name the step that failed, give the plain reason, and say when the previous
  account order could not be written back.
- Identity refusals name the login: "The Codex login for … has expired" and "Hermes holds a Codex
  login for …, which is not an account in the account-switch settings".
- The "not enabled" refusal names the profile and gives the command.
- The first profile is called "default" in messages, not by its folder's name.
- The dialog shows times in the reader's own language and time zone.
- The status-bar button is quiet text instead of a solid button, and no longer mentions a
  provider that has no accounts set up.
- The example settings file is valid for an ordinary install (it paired "no Windows service" with
  a health address such an install does not serve).
- The installer's "lock exists" message says what to do.

Proven on the test machines with this build: which account pays follows the switch, for Codex
(measured on the wire) and for Claude; a second profile follows the switch; the plugin survives a
Hermes update; a first-time install on a blank Windows works end to end. See
[acceptance.md](acceptance.md).

## 1.2.0-rc.3 (release candidate — NOT RELEASED)

- Stock Hermes support: `gateway_service: null` stops and starts the gateway with Hermes's own
  `gateway stop` / `gateway start`. A Windows service name keeps the service route. Proven on a
  stock Windows install.
- The freeze now covers long-running Desktop requests (`shell.exec`, `slash.exec`, `llm.oneshot`, ...),
  which previously could start after the switch had frozen new work. A Hermes build whose
  dispatcher has a route the freeze does not cover is refused.
- Profiles Hermes has marked deleted are skipped instead of failing the switch.
- Recovery always restarts Hermes, even when restoring the previous selection fails.
- The status badge warns when the preferred Codex login is dead or exhausted and names the
  account that is really paying.
- User-facing messages no longer name a specific Windows service.
- Desktop-only installs (no gateway ever set up) can switch; only Hermes Desktop restarts.
- Gateway commands go through Hermes's own launcher, and stock health is read from the gateway's
  own status record instead of a web address stock Hermes does not serve.
- Installer: the rollback copy moved out of the folder Hermes scans for plugins (it was loaded as
  a duplicate plugin), and updates no longer refuse after the plugin's first run.
- The switch worker no longer inherits the Desktop backend's interpreter settings, which ended
  every switch on stock Hermes before its first check; a worker that is ended by a process exit
  now records a failure instead of staying pending.
- Preflight no longer waits on its own backend, and a stock single-profile backend is discovered.

## 1.2.0-rc.2 (release candidate — NOT RELEASED)

- Fix backend loading on stock-style Hermes environments without PyYAML by using
  the host's `hermes_yaml` parser through the compatibility boundary.
- Refuse Claude switching when the external provider is absent or disabled in a
  discovered profile. Codex-only configuration remains supported without it.
- Add and package regression coverage for import safety, YAML parsing and provider
  prerequisites. Mainline gates: 151 Python tests and 21 frontend tests pass.
- A real Hermes-host import/parser probe passed with PyYAML absent. This is not a
  real account-switch test or Windows VM acceptance.

Guided first-run setup, generic Windows gateway lifecycle support, live switching,
upgrade survival, licensing and public catalog submission remain incomplete.

## 1.2.0-rc.1 (release candidate — NOT RELEASED)

Candidate packaging of the formerly internal "codex-account-switch" Desktop tool as an
independent, stranger-usable Windows plugin. Same plugin ID (`codex-account-switch`) as the
internal tool, so an existing installation migrates in place.

### Changes from the internal 1.1.x line

- **Independent packaging.** Installs from a release ZIP via
  `python install.py install --home <path>` — code only, never changing plugin enablement in
  either direction, preserving all settings, auth stores, and unrelated files. Upgrades refuse
  unknown/modified plugin files; legacy installs without an ownership receipt require explicit
  manual migration rather than an overwrite. Explicit rollback and uninstall commands with the
  same preservation guarantees. Official enabling is `hermes plugins enable
  codex-account-switch` in the profile you choose. The package ships `.gitattributes`
  (`* -text` — no newline normalization, release bytes preserved exactly; an earlier `eol=lf`
  attempt still normalized mixed Windows source bytes on commit) and the builder uses a file
  allowlist so the archive's bytes are exact and reproducible across Windows checkouts.
- **External account configuration.** Personal account tables move out of the source into
  `<hermes-root>\plugin-data\codex-account-switch\settings.json` (see `settings.example.json`),
  shared by the root home and named profiles, overridable via `HERMES_SWITCH_SETTINGS`. Labels are
  display-only; verified identity is checked against the configured expected email.
- **No bundled credentials or personal data.** Example data uses reserved `example.invalid`
  addresses and generic paths. No runtime Python path is configured; the active Hermes-managed
  interpreter is resolved dynamically.
- **Generalized account keys.** Arbitrary lowercase account keys per provider instead of the
  previous fixed personal set; Codex-only or Claude-only configurations are supported.
- **Compatibility groundwork.** A runtime compatibility gate (in development at this candidate)
  is intended to refuse switching on unsupported Hermes builds before any mutation.
  The audited private-interface map and verified source baselines are in
  [compatibility.md](compatibility.md).
- **Unchanged safety contract.** User-selected account changes only; preflight, idle gating,
  concurrency lock, authenticated loopback backend, hidden one-shot worker, bounded recovery, and
  post-restart verification with receipts. Restart scope is still exactly Hermes Desktop plus the
  configured gateway service.

### Known limitations at this candidate (rc.1; see acceptance.md for the current state)

- When work is active, the switch blocker reports it generically and does not list individual
  running job names (the private lookup that provided them was removed to stay inside the
  Desktop SDK surface).
- Live account switching and Hermes upgrade survival have **not been run** against this candidate
  (they require separately approved test identities). See [acceptance.md](acceptance.md).
- Not catalog-listed; no public repository exists yet. Catalog materials under
  [../catalog/](../catalog/) are drafts and are not submittable as-is.
- No license granted; all rights reserved by the author pending the decision recorded in
  [license-decision.md](license-decision.md).
- Windows only. On unmodified stock Hermes builds, the idle preflight may read a stale busy count
  and refuse switches (fail-safe); see compatibility.md for details.

### Test and acceptance status

On the release archive: 140 Python tests passing (114 core + 26 packaging), 21 frontend tests,
official validation `ok: true` by both routes — the upstream `validate_plugin_dir` function
against the isolated extracted tree, and the official CLI
(`python -m hermes_cli.main plugins validate --json`, isolated `HERMES_HOME` + stock
`PYTHONPATH`, exit 0) on the exact native fixture from the final archive; security scan safe,
desktop surface pass, one documented skipped probe (no `__init__.py` — the Python capability
probe is skipped, not passed). A real-archive install/reinstall/rollback/uninstall cycle passed
in an isolated home with synthetic auth/settings preserved. The native official installer route
(`cmd_install`, `enable=False`, `no_deps=True`) is byte-exact — frontend and backend hashes
match the original archive, preserved by `.gitattributes` `* -text` plus a builder allowlist
(an earlier `eol=lf` attempt normalized mixed Windows source bytes and was rejected). Core is
at `d0129c1` with the dev-only Vitest dependency patched to 4.1.11; `npm audit` reports zero.
Receipts dated 2026-09-26. **Real account switching, UI enablement, and Hermes upgrade survival
have NOT been run**; no license granted; not published.

## 1.1.2 (internal, unreleased)

- Accepts multiple grants for the same verified Codex account ID (for example after CLI login
  recovery), selecting the lowest-priority row without deleting any grant; conflicting selections
  still fail closed.

## 1.1.1 (internal, unreleased)

- Launcher compatibility: backend discovery accepts both `python -m hermes_cli.main` and the
  canonical managed launcher, including isolated mode. Preflight exceptions return safe HTTP 409
  details; failed receipts labelled "Last switch attempt" do not block new switches.

## 1.1.0 and earlier (internal, unreleased)

- Internal tool evolution: per-profile writes, warm-session verification, shared-backend support,
  recovery rules, one-shot worker with Job Object breakaway. Historical detail lives in the
  private development history, which is not part of any public release.
