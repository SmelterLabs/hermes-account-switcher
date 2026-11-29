# Hermes Account Switcher — Codex & Claude switching for Hermes Desktop (Windows)

A Desktop plugin for Hermes on Windows that switches which **Codex** login and which **Claude**
subscription account every local Hermes profile on this PC uses.

**Switching takes about 2 seconds and nothing restarts** (1.9 s measured on the owner's PC). Hermes
Desktop, the gateway and your chats keep running; every chat uses the new accounts from its next
message. The window reports a switch as done only after reading every profile's saved choice back.

What that needs, and what to expect:

- **Hermes 0.22 or later.** Older Hermes restarts the gateway for each switch, only while nothing is
  running.
- **Claude provider 0.3.1 or later** for a Claude switch without a restart. With an older provider a
  Claude switch restarts the gateway.
- **A reply that is already being written finishes on the old account.** The next message uses the
  new one.
- **Claude sign-ins last a year.** `setup.cmd claude <key>` adds Claude Code's year-long sign-in
  (`claude setup-token`) to each account, so Hermes stops needing a new sign-in every four weeks. The
  window warns two weeks before it runs out (three days ahead for an account still on the four-week one).

- Plugin ID: `account-switcher`
- Version: **1.4.13** ([latest release](https://github.com/SmelterLabs/hermes-account-switcher/releases/latest))
- Platform: **Windows only**
- Scope: local Hermes profiles on this machine. Remote machines, the standalone Codex app, and
  Claude Code's own sessions are not touched.

## Status

Version **1.4.13** keeps a stray key press from turning a Claude sign-in round into a code round,
and refuses a pasted sign-in link with a plain explanation instead of failing the account. Version 1.4.12 makes the Claude sign-in step work without pasting codes: the browser hands the
approval straight back, both sign-in rounds run in a hidden terminal so a pasted code can no longer be
lost, and each account ends with OK only once its year-long sign-in is stored and verified with Anthropic.
Version 1.4.11 makes a switch that has to restart the gateway wait for a session's background job instead
of failing with "The Hermes gateway did not stop." Version 1.4.10 stops a false warning: a Codex login that Hermes had set aside after an error and was
already using again was still shown as at its usage limit, with another account paying. Version 1.4.9 gives
each Claude account a year-long sign-in, so the four-weekly sign-in is no longer
needed. Run `setup.cmd claude <key>` once per account: while its four-week sign-in still works, that is one
browser approval. The switch checks the year-long sign-in with Anthropic before using it, without sending a
message. Version 1.4.8 says so when Hermes cannot use Claude at all: the window shows why, a Claude switch is
refused with the reason, and a switch that restarted the gateway fails if the new gateway cannot answer on
Claude. Before, the switch reported success while every turn went to the fallback model. Version 1.4.7 stops a gateway restart from handing the gateway a Claude Code session's settings: a
switch asked for from inside a Claude Code session did that, and every Claude turn then fell back to another
model until the gateway was restarted. Version 1.4.6 keeps switching working after a Hermes update: Hermes now sometimes restarts its gateway
in a new way after updating, and 1.4.5 took that gateway for one it could not inspect and refused every
switch. It also stops a refused switch from wrongly saying the gateway would restart. Version 1.4.5 finds and removes the real reason the switch window closed by itself after the first
click: opening the window read a file that Hermes Desktop watches, and Desktop took the read for an edit
and reloaded the plugin. 1.4.4 kept the window open when Hermes Desktop rebuilds the status-bar button. 1.4.3 makes a switch take about 2 seconds with nothing restarted: Hermes stays loaded in
the background while Hermes Desktop is open, so the click no longer waits for it to start (1.9 s
measured, down from about 16 s). It also shows a Claude account whose sign-in has run out as not logged in, warns three
days before that happens, and says plainly why a login could not be checked. 1.4.2 switches Codex and Claude at once even while Hermes is working: nothing is held and
nothing waits, and if a session that was running puts the old Codex order back, the switch puts your
choice back first and the window warns if it is ever on the old account again. 1.4.0 switches accounts without restarting anything on Hermes
0.22 and later: every chat uses the new accounts from its next message (a Claude switch needs the
Claude provider 0.3.1 or later).
1.3.3 made Codex switches take seconds instead of about a minute, and made the
switch window calmer: old errors can be dismissed, the button reads "Switch completed" when a switch
is done, the planned gateway restart shows a neutral note, and the window says when Hermes Desktop
must be restarted to load an update. 1.3.2 stopped a dead gateway's leftover record from blocking
switches. 1.3.0 renamed the plugin to `account-switcher`. See [docs/release-notes.md](docs/release-notes.md).

1.2.3 added support for Hermes 0.22, where Hermes Desktop runs no backend of its own and the
gateway serves every chat: a switch now restarts only the gateway there. 1.2.2 answered the Hermes catalog review: the plugin now touches Hermes only through
public surfaces, and three documentation claims were made true (see
[docs/release-notes.md](docs/release-notes.md)). 1.2.1 fixed the button when the chat you have
open runs on another machine. 1.2.0 was the first public release.

| Area | State |
|---|---|
| Codex switching | **Proven live** on Windows 11 with two real accounts: real switches, which account pays measured on the wire, refusals, failures in the middle of a switch, a second profile, and a Hermes update. |
| Claude switching | **Proven live** with two real accounts: real switches in both directions and together with Codex, and which account a real request uses. |
| First-time install | **Proven** on a blank Windows 11: Hermes's official installer, then this plugin's `setup.cmd`, then a switch through the dialog. |
| License | MIT. See [LICENSE](LICENSE). |
| Official plugin catalog | Listed as `account-switcher`. |

Receipts are in [docs/receipts/](docs/receipts/). The full ledger of what has and has not been
run is [docs/acceptance.md](docs/acceptance.md).

## What it does

- **Codex.** Hermes keeps its Codex logins in its own login store. A switch changes which login
  Hermes tries first, in the first profile's store and in every profile that holds logins of its
  own; the other login stays as Hermes's fallback. A profile with no Codex logins of its own uses
  the first profile's, so it follows the same switch. Identity comes from the account inside the
  login, never from a display label.
- **Claude.** The separately installed Claude subscription provider plugin points the `claude`
  command at a login folder through the `CLAUDE_SUBSCRIPTION_DIRECTSDK_CONFIG_DIR` variable. A
  switch writes that variable in every profile's `.env`, naming the login folder of the account
  you picked. Identity is verified with Anthropic, never inferred from the folder.
- **Both at once.** The dialog has one selector per provider; change either or both in one switch.
- **A warning when the wrong account pays.** If the selected Codex login is dead or exhausted,
  Hermes silently falls through to the next one. The button then shows a warning and names the
  account that is really paying.

The switcher never creates, copies or stores credentials. It only changes **which existing,
verified login is selected**.

## Requirements

- Windows 11 with Hermes and Hermes Desktop, installed by Hermes's official installer or install
  script. No separate Python is needed; the plugin uses the one Hermes brings.
- For Codex switching: two or more Codex accounts signed in to Hermes
  (`hermes auth add openai-codex`, once per account).
- For Claude switching:
  - Claude Code (the `claude` command), from Anthropic's installer.
  - The Claude subscription provider plugin: `hermes plugins install claude-subscription-directsdk`.

  This plugin does not bundle, fork or maintain that provider, and makes no claim about any
  provider's terms of service.

## Install

Unpack the release ZIP, open a terminal in that folder, and run:

```
setup.cmd
hermes plugins enable account-switcher
```

Run them one at a time: `setup.cmd` asks questions and waits for your answers.

Then restart Hermes Desktop, open **Capabilities → Plugins**, choose **Installed**, and turn on
the switch on the **Account switch** card. On newer Hermes builds, click the card to open it and
turn on **Desktop** as well. Hermes keeps a new plugin's button hidden until you do.

What each step does:

- `setup.cmd` copies the plugin's code into Hermes, finds your Hermes folders and the Codex
  accounts already signed in, asks for a short name for each, shows what it would write, and
  writes the settings file after you answer yes. It enables nothing, changes no account and restarts nothing. Run it again after
  signing in another account.
- `hermes plugins enable` is Hermes's own command.

### Three ways to set it up

Setup records which accounts you have and what to call them. It signs nobody in and switches
nothing. All three ways write the same settings file.

- **In the dialog.** The first time you click the account button (it reads **Account switch:
  set up**), the dialog lists the Codex and Claude accounts already signed in on this PC, asks
  for a short name for each, and saves. This is all a catalog install needs.
- **In a terminal.** `setup.cmd`, as above.
- **By your agent.** In the setup dialog, **Copy instructions for my agent** puts a short brief
  on the clipboard. It has the agent run `setup.cmd show` (changes nothing), ask you for the
  names, and run `setup.cmd auto "me@example.com=Personal" "claude:me@example.com=Family"`. Signing
  in and switching stay with you.

### Claude accounts

A Claude account that is already signed in under `<Hermes home>\claude-auth` is found by setup.
To add and sign in another, once per account, with a short name of your choosing and the
account's email:

```
setup.cmd claude personal me@example.com
```

It adds the account to the settings and starts Claude's own sign-in. No browser opens by itself:
the sign-in link is put on your clipboard. Open it in a **private** browser window, sign in as
that account, approve, and paste the code the page shows back into the terminal. The plugin then
asks Anthropic who signed in; a login made as the wrong account is refused and its login file is
deleted from that folder, so the folder never holds a login for another account. To sign an
account in again later: `setup.cmd claude personal`.

Right after that sign-in, the same command makes the account's **year-long sign-in** (Claude Code's
`claude setup-token`): one more link on the clipboard, one more approval in the private window. It is
kept only if Anthropic places it in the same account as the sign-in just checked, and it is stored next to
that login as `oauth-token.txt`, which the Claude provider hands to Claude Code. It lasts a year; running
`setup.cmd claude personal` for an account that already has one changes nothing. A year-long sign-in may
only make model requests, which is all Hermes asks of it.

### More than one profile

The switch covers every profile on the PC, so the plugin must be installed and enabled in each
one. For a profile named `work`:

```
setup.cmd profile work
hermes -p work plugins enable account-switcher
```

Until that is done the dialog blocks the switch and names the profile and the command. Enable the
plugin only in profiles you have reviewed.

### Without setup.cmd

`setup.cmd` runs two scripts with Hermes's own Python; they can be run directly with any Python 3:
`python install.py install --home <Hermes home>` and `python setup_settings.py --home <Hermes home>`.
The Hermes home is normally `%LOCALAPPDATA%\hermes`.

## Settings

The settings file lives outside the plugin's code, so updating or removing the plugin never
touches it:

```
<Hermes home>\plugin-data\account-switcher\settings.json
```

`setup.cmd` writes it. [settings.example.json](settings.example.json) shows the shape.

| Key | Meaning |
|---|---|
| `hermes_root` | The Hermes home folder. |
| `hermes_source` | The `hermes-agent` folder inside it. |
| `desktop_exe` | The Hermes Desktop program. |
| `gateway_service` | `null` when Hermes starts its own gateway (every ordinary install). A Windows service name only if you run the gateway as a service yourself; `setup.cmd` finds it while that gateway is running, and `setup.cmd service <name>` sets it by hand. |
| `gateway_health_url` | Optional, and only with a Windows service: a loopback `/health` address. |
| `codex` | Account key → `{label, email}`. |
| `claude` | Account key → `{label, email, directory}`; `directory` is that account's login folder. May be empty. |

Labels are decoration. The email is the identity the plugin expects, and it is checked against the
login itself. Missing or invalid settings produce a plain message and no change.

## Using it

Click the account button in the Hermes status bar (for example **Codex: Personal · Claude:
Work**). The dialog checks that Hermes is idle and shows the selectors. Confirming performs one
transaction:

1. **Check** — nothing changed yet; the target login is confirmed with its provider.
2. **Freeze** — new work is held back at the gateway and at Hermes Desktop.
3. **Stop** — Hermes Desktop closes and the gateway stops. On Hermes 0.22 and later only the
   gateway stops; Hermes Desktop stays open.
4. **Apply** — the selection is written to every store and read back.
5. **Start** — the gateway and Hermes Desktop start again (on 0.22 and later, the gateway alone).
6. **Verify** — new processes, every reopened backend, every stored order.

A switch takes about 40 to 70 seconds. Only a receipt that says `"state": "complete"`
(`<Hermes home>\logs\account-switcher-last.json`) means the switch took effect.

If something fails while Hermes is closed, the previous selection is restored and Hermes is
reopened. If the switch itself is cut off (a crash, a power cut), reopen Hermes Desktop: the
plugin clears what the interrupted switch left behind and the dialog says where it stopped.

## Update, roll back, uninstall

| Action | Command | Effect |
|---|---|---|
| Update | `setup.cmd` again, from the new release | Replaces the plugin's code only. Refuses over files it did not install or that were changed. Restart Hermes Desktop afterwards. |
| Roll back | `python install.py rollback --home <path>` | Restores the previous plugin code. |
| Uninstall | `python install.py uninstall --home <path>` | Removes only the code it installed. Settings, logins and login folders stay. |

None of these change which account is selected. Once the plugin is listed in the official
catalog, prefer `hermes plugins install account-switcher`, which installs from an exact
reviewed commit; `setup.cmd` run from the installed folder then only writes the settings. The
plugin contains no self-updater.

## Security

- The backend answers on the loopback interface only, behind Hermes's own web authentication.
  The interface holds no credentials.
- No token, refresh token or account id enters the dialog, a log or a receipt.
- The plugin's own network calls are the provider checks: OpenAI's usage answer for the target
  Codex login, Anthropic's account answer for the target Claude login.
- If the target Claude login has expired, the plugin first runs the `claude` CLI once against a
  closed local port so the CLI renews its own token. That renewal goes to Anthropic and replaces
  the token, including the refresh token, in that account's Hermes `claude-auth` folder.
- Restart scope is exactly Hermes Desktop and the Hermes gateway (on Hermes 0.22 and later, the
  gateway alone). Nothing else is stopped,
  started, installed or configured.
- The plugin changes nothing inside Hermes: no function of Hermes is replaced, wrapped or
  rebound, and no private name is read. Whether Hermes is idle is Hermes's own answer.
- No telemetry, no credential synchronization, no automatic account rotation.

## Documentation

| File | What it covers |
|---|---|
| [USER-GUIDE.md](USER-GUIDE.md) | Plain-language walkthrough and troubleshooting |
| [TECHNICAL-GUIDE.md](TECHNICAL-GUIDE.md) | How it is built, and the traps already found |
| [docs/compatibility.md](docs/compatibility.md) | Verified Hermes builds and the Hermes interfaces used |
| [docs/acceptance.md](docs/acceptance.md) | What has been run, with receipts, and what has not |
| [docs/release-notes.md](docs/release-notes.md) | Changes per version |

## Tests

```
python -m pytest tests -q
npm ci
npm test
```

The backend suites use fixture logins and temporary folders; the interface suite runs against a
stand-in for Hermes's plugin kit, not the real app. Current counts are in
[docs/acceptance.md](docs/acceptance.md).

## License

MIT. See [LICENSE](LICENSE).
