# Troubleshooting

If something goes wrong, the launcher shows a message that says what to do. This page helps when there is no message, or when it is not enough.

## Start the launcher

### Windows cannot find `perutzms-launcher`

Run `uv tool update-shell` in PowerShell, sign out of Windows and sign in again, then try once more.

### The strip is not on the screen

- Other windows may cover it. Click the launcher in the taskbar, or start it again: that brings the strip to the front. To keep it above other windows, choose "On top" in the [settings](use.md#the-page-general).
- With "Auto-hide", the strip is only a thin line at the edge of the screen. Touch the line with the mouse.

### The launcher asks for a newer uv

The launcher needs uv 0.11.33 or newer and checks this every time it starts. If uv is too old, missing or does not answer, a message appears instead of the strip. Open PowerShell, run the command that the message shows, and click "Check again". To update uv, the command is:

- `uv self update` if you installed uv as described in [Install the launcher](install.md),
- `winget upgrade --id astral-sh.uv` if you installed it with WinGet.

If you installed uv in another way, update it in that way; see [uv's installation page](https://docs.astral.sh/uv/getting-started/installation/).

### The launcher says that it is already running

If you see no strip, the launcher is probably finishing an installation or an update after you quit it, or it is updating itself. Try again in a few minutes.

### The launcher does not start any more

After an update of the launcher, wait a few minutes first: it may still be updating itself.

If it still does not start, or a message says that its installation is damaged, install it again. Close every message of the launcher, quit the launcher if its strip is shown (strip menu, "Quit"), and run in PowerShell:

```powershell
uv tool install --managed-python --force perutzms-launcher
```

### "Start when I sign in to Windows" is greyed out

The text below the setting says why: the launcher cannot check which tools are installed, or the running launcher is not the one installed with uv, for example a developer's copy.

## Problems in the strip

### A red "Problem" appears and the icons have a question mark

![Red circle with an exclamation mark](assets/pictures/notice-uv-light.png#only-light){ .off-glb width="68" }
![Red circle with an exclamation mark](assets/pictures/notice-uv-dark.png#only-dark){ .off-glb width="68" }
![Pale icon with a grey badge: a question mark](assets/pictures/icon-unknown-light.png#only-light){ .off-glb width="68" }
![Pale icon with a grey badge: a question mark](assets/pictures/icon-unknown-dark.png#only-dark){ .off-glb width="68" }

The launcher cannot check which tools are installed. Click "Problem" to see the reason, and choose "Refresh" in the strip's menu to check again.

Until the check works, you cannot install, update or uninstall tools. You can still start a tool whose icon has its full colours. A pale icon means that the launcher cannot start the tool now, or that the tool has no window of its own.

### An amber "Problem" appears

![Amber triangle with an exclamation mark](assets/pictures/notice-definitions-light.png#only-light){ .off-glb width="68" }
![Amber triangle with an exclamation mark](assets/pictures/notice-definitions-dark.png#only-dark){ .off-glb width="68" }

One of your definition files has a mistake, or two of them contradict each other. Click "Problem" to see which file and what is wrong. Correct the file, and choose "Refresh" in the strip's menu. Your other files and the facility's tools still work meanwhile. [Configuration](configuration.md) describes what a file may contain.

The message can also say that the list of tools downloaded earlier cannot be used. The launcher then uses the list that it comes with until it has downloaded a valid one. If an update of the launcher is offered, install it.

### A tool cannot be installed or updated

The message says why and what to do. Common reasons are:

- **The tool is running.** Close it, then try again.
- **There is no network connection,** or the server cannot be reached.
- **A release that the tool needs is too new.** The [release cooldown](updates.md#release-cooldown) holds it back. Try again in a few days, or change the cooldown.
- **Git is missing, or has no sign-in.** This concerns only tools from a git repository; see [Private repositories](configuration.md#private-repositories).

"Show log" in the message opens the log file, which has the details.

### A tool stops with an error

If a tool fails within a minute after its start, the launcher says so. "Show output" in the message shows what the tool has written, which often names the reason. Try "Reinstall…" in the menu of the tool. If that does not help, report the problem to the developers of the tool; its "Documentation" usually says how.

## Problems with updates

### A new version is not shown

- The launcher looks for updates once a day. Choose "Refresh" in the strip's menu to look now.
- The version may be too new: the [release cooldown](updates.md#release-cooldown) holds it back for some days.
- The definition of the tool may not allow the version. "Details" in the menu of the tool shows the allowed versions.

### The menu says that the update check failed

This is normal without a network connection. The launcher looks again the next day, or when you choose "Refresh". The updates that it found before stay marked while it runs.

If the check fails every time, choose "Show log" in the strip's menu. The log names the tool, or the list of tools, and the reason, for example a private repository without a sign-in.

### The launcher cannot update itself

Quit it (strip menu, "Quit"), then update it by hand in PowerShell:

```powershell
uv tool install --managed-python --upgrade perutzms-launcher
```

## Report a problem

Open an [issue](https://github.com/maxperutzlabs-ms/perutzms-launcher/issues) on GitHub, for which you need a GitHub account. Describe what you did and what happened, and attach the log file `perutzms-launcher.log`. To find the file, choose "Settings…" in the strip's menu and click "Open log folder" on the page "About". If the strip does not appear, open the folder `%LOCALAPPDATA%\perutzms\perutzms-launcher\Logs`.

Issues are public. The log file contains your Windows user name, the names and addresses of your tools, and the last output of tools that failed to start, which can include file names. Check it before you attach it.
