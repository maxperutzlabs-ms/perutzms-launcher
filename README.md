# perutzms-launcher

[![CI](https://github.com/maxperutzlabs-ms/perutzms-launcher/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/maxperutzlabs-ms/perutzms-launcher/actions/workflows/ci.yml)
[![PyPI version](https://img.shields.io/pypi/v/perutzms-launcher)](https://pypi.org/project/perutzms-launcher/)
[![Python versions](https://img.shields.io/pypi/pyversions/perutzms-launcher)](https://pypi.org/project/perutzms-launcher/)

perutzms-launcher puts the Python tools of the [mass spectrometry facility of the Max Perutz Labs](https://github.com/maxperutzlabs-ms) on your Windows desktop. A small strip of icons at the edge of the screen lets you install, start and update them, without using the command line for each tool.

- **Install and start with a click:** click an icon to install its tool, and click it again to start it.
- **Stay up to date:** the launcher marks tools that have a newer version, updates them one by one or all at once, and updates itself.
- **Keep tools apart:** every tool gets its own Python environment through [uv](https://docs.astral.sh/uv/), so tools do not interfere with each other or with other Python installations on your computer.
- **Wait before installing new releases:** new releases can be faulty or malicious, so the launcher installs them only after a [waiting time](#release-cooldown) that you can change.
- **Repair damaged tools:** the launcher recognises a damaged installation, and a click installs the tool again.
- **Add your own tools:** a short text file adds [any Python tool](#add-your-own-tools) from PyPI or a git repository, also from a private one.

## Available tools

The launcher comes with the facility's public tools:

| Tool | What it does |
| --- | --- |
| [RawTrace QC](https://github.com/maxperutzlabs-ms/rawtrace-qc) | Creates interactive quality control reports from Thermo and Bruker mass spectrometry raw files. |
| [XlsxPress](https://github.com/maxperutzlabs-ms/xlsxpress) | Opens text and Parquet tables in Excel without changing their values. It has no window of its own; its documentation describes how to use it from File Explorer. |

## Install

The launcher runs on Windows. You do not need to install Python yourself.

1. Install uv; the launcher needs version 0.11.33 or newer. Open PowerShell (search for "PowerShell" in the Start menu) and run:

   ```powershell
   powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
   ```

   Close PowerShell and open it again afterwards. If uv is already installed, `uv --version` shows its version, and `uv self update` updates it.

2. Install the launcher:

   ```powershell
   uv tool install --managed-python perutzms-launcher
   ```

   uv downloads a suitable Python version for the launcher by itself.

3. Make sure that Windows finds the programs that uv installs:

   ```powershell
   uv tool update-shell
   ```

   If uv says that the folder is already on the PATH, nothing more is needed.

4. Start the launcher (see [Use the launcher](#use-the-launcher)), choose "Settings…" in the strip's menu and tick "Start when I sign in to Windows". The launcher then starts by itself every time you sign in.

> **Tip: release cooldown.** If your uv settings (`uv.toml`) have a cooldown, that is, uv's `exclude-newer` setting, step 2 may install an older release of the launcher, or find none. To install the newest one, add `--exclude-newer-package perutzms-launcher=false` to the command. Once installed, the launcher uses its own cooldown (see [Release cooldown](#release-cooldown)).

## Use the launcher

Press `Win+R`, type `perutzms-launcher` and press Enter. The strip appears at the left edge of the screen. The first time, a message explains how to get it back when other windows cover it, and opens the [settings](#settings) if you like.

| What you want to do | How |
| --- | --- |
| Install, start or repair a tool | Click its icon. For an installed tool without a window of its own, such as XlsxPress, a click shows its details instead. |
| Update, reinstall or uninstall a tool | Right-click its icon |
| See a tool's details or documentation | Right-click its icon |
| Update the launcher | Click "See what is new" on the card that appears beside the strip when there is a newer version, or choose "Update launcher…" in the strip's menu |
| Open the strip's menu | Click the ☰ button, or right-click the strip |

A line that runs around an icon says that something happens: green while the tool starts, grey while it is installed, updated, reinstalled or uninstalled. Until it stops, a click on the icon does nothing, but its menu still shows the tool's details and documentation.

The strip's menu has these entries:

| Entry | What it does |
| --- | --- |
| Update launcher… | Shows what is new in a newer version of the launcher and installs it; the entry appears only when there is one |
| Update all tools… | Updates every tool that has a newer version; the number says how many there are |
| Refresh | Checks again which tools are installed, reads your definition files and looks for updates |
| Settings… | Opens the [settings](#settings) |
| Help & documentation | Opens this page in your web browser |
| Show log | Opens the log file, for example to find the reason of a problem |
| Quit | Closes the launcher |

Only one launcher runs at a time. If you start it again while its strip is open, it brings the running strip to the front instead. While it is finishing an installation or update after you quit it, or while it is updating itself, starting it again says that it is already running until that has finished.

### Settings

"Settings…" in the strip's menu opens a window with these pages:

| Page | What it is for |
| --- | --- |
| General | The position and behaviour of the strip, the size of its icons, and the start at sign-in; see below |
| Tools | Opens the folder for [your own tools](#add-your-own-tools), and uninstalls tools that uv has installed but that are neither in the list of tools nor in your definition files |
| Tool list | Uses [another list of tools](#the-list-of-tools) |
| Release cooldown | Sets [how old a release must be](#release-cooldown) before it is installed |
| About | Shows the version of the launcher, and opens its documentation, its log file and the folder of the log |

The page "General" has these settings. A change applies at once.

| Setting | What it does |
| --- | --- |
| Position | Shows the strip at the left, right or bottom edge of the screen, or in a normal window |
| Screen | Shows the strip on another screen; the setting appears only when several screens are connected |
| When other windows are open | At a screen edge, "Normal" lets other windows cover the strip, and "On top" keeps it above them. "Auto-hide" also collapses it to a thin line until the mouse touches it or you activate it from the taskbar. |
| Icon size | "Small" for icons as large as those in the Windows taskbar, "Medium", or "Large" for icons that are easier to see and click. The signs, words and lines in the strip change with them, but stay readable with small icons. |
| Start when I sign in to Windows | Starts the launcher every time you sign in |

## Update

The launcher looks for newer versions of itself and of the tools when it starts, once a day while it runs, and when you choose "Refresh" in the strip's menu.

- **A tool:** its icon gets a round grey badge with an upward arrow in the lower right corner. Right-click the icon and choose "Update to" the new version, or choose "Update all tools…" in the strip's menu.
- **The launcher:** a card beside the strip says that a newer version is ready. Click "See what is new", and confirm with "Update now". If you choose "Later", the card does not come back for this version; a dot on the ☰ button reminds you of the update, and "Update launcher…" in the strip's menu installs it. The launcher closes, updates itself and starts again. This can take a few minutes, during which you see nothing of the launcher; don't start it yourself in that time. If the launcher does not offer the newer version or the update fails, you can [update it by hand](#the-launcher-cannot-update-itself).

[Updates](https://github.com/maxperutzlabs-ms/perutzms-launcher/blob/main/docs/updates.md) describes the details, for example how tools from a git repository are updated.

## Release cooldown

A new release of a package can be faulty or even malicious. Such a release is often noticed and removed within a few days. Therefore the launcher installs a release from PyPI only when it is at least 7 days old. This also applies to the packages that a tool needs. For the launcher itself, RawTrace QC and XlsxPress, the cooldown is 1 day.

To change this, choose "Settings…" in the strip's menu and open the page "Release cooldown". See [Release cooldown](https://github.com/maxperutzlabs-ms/perutzms-launcher/blob/main/docs/updates.md#release-cooldown) for the settings and how they work together with your uv settings.

## The list of tools

The facility keeps its list of tools in a file on GitHub, so that it can add and change tools without a new version of the launcher. When the list changes what is installed or started, "New list" appears at the end of the strip. Click it to see the changes; the launcher uses the new list only after you accept it.

You can also use a list of your own instead, for example one that your group maintains. See [The list of tools](https://github.com/maxperutzlabs-ms/perutzms-launcher/blob/main/docs/configuration.md#the-list-of-tools).

## Add your own tools

To add a tool, or to change how a tool is shown, choose "Settings…" in the strip's menu and click "Open folder" on the page "Tools". Put a definition file, a text file whose name ends in `.toml`, in the folder that opens, and choose "Refresh" in the strip's menu. In Notepad, choose "All files" as the file type when you save the file; otherwise Notepad adds `.txt` and the launcher ignores the file.

For example, a file `my-tools.toml` with this content adds the small tool `pycowsay`:

```toml
[packages.pycowsay]
distribution = "pycowsay"
source = "pypi"

[packages.pycowsay.applications.cli]
name = "pycowsay"
description = "A cow that says what you tell it"
```

pycowsay is a command line tool without a window, so the launcher only installs, updates and uninstalls it. For a tool with a window, add `entry_point` with the name of its program.

[Configuration](https://github.com/maxperutzlabs-ms/perutzms-launcher/blob/main/docs/configuration.md) describes all settings, and how to add tools from a [private repository](https://github.com/maxperutzlabs-ms/perutzms-launcher/blob/main/docs/configuration.md#private-repositories).

## Troubleshooting

If something goes wrong, the launcher shows a message that says what to do.

### Windows cannot find `perutzms-launcher`

Run `uv tool update-shell` in PowerShell, sign out of Windows and sign in again, then try once more.

### The launcher asks for a newer uv

The launcher needs uv 0.11.33 or newer and checks this every time it starts. If uv is too old, missing or does not answer, a message appears instead of the strip. Follow the message: usually, you open PowerShell, run the command that it shows, and click "Check again". To update uv, the command is:

- `uv self update` if you installed uv as described in "Install",
- `winget upgrade --id astral-sh.uv` if you installed it with WinGet.

If you installed uv in another way, update it in that way; see [uv's installation page](https://docs.astral.sh/uv/getting-started/installation/).

### The launcher does not start any more

If the installation of the launcher is damaged, for example because an update was interrupted, a message says so and shows the command below. If the launcher does not start after an update and shows no such message, wait a few minutes first: while it is still updating, starting it only says that it is already running. If it still does not start, close every message of the launcher, quit the launcher if its strip is shown (strip menu, "Quit"), and install it again in PowerShell:

```powershell
uv tool install --managed-python --force perutzms-launcher
```

### The launcher cannot update itself

Quit it (strip menu, "Quit"), then update it by hand in PowerShell:

```powershell
uv tool install --managed-python --upgrade perutzms-launcher
```

### A red "Problem" appears and the icons have a question mark

The launcher cannot check which tools are installed. Click "Problem" with the red sign at the end of the strip to see the reason, and choose "Refresh" in the strip's menu to check again. Until the check works, you cannot install, update or uninstall tools. Tools can still be started with a click if an earlier check has worked since the launcher was started, or if uv answered but the launcher cannot read its list; their tooltip says so.

### "Start when I sign in to Windows" is greyed out

The text below the setting says why: the launcher cannot check which tools are installed, or the running launcher is not the one installed with uv, for example a developer's copy.

### Report a problem

Open an [issue](https://github.com/maxperutzlabs-ms/perutzms-launcher/issues) on GitHub, for which you need a GitHub account. Describe what you did and what happened, and attach the log file `perutzms-launcher.log`. To find the file, choose "Settings…" in the strip's menu and click "Open log folder" on the page "About", or open the folder `%LOCALAPPDATA%\perutzms\perutzms-launcher\Logs` if the strip does not appear.

Issues are public and the log file contains your Windows user name, the names and addresses of your tools, and the last output of tools that failed to start (which can include file names), so check it before you attach it.

## Uninstall

1. If "Start when I sign in to Windows" is ticked in the [settings](#settings), untick it first. Otherwise Windows keeps trying to start the removed launcher every time you sign in.
2. Uninstall the applications that you no longer need: right-click their icons and choose "Uninstall". They stay installed otherwise, also after the launcher is removed.
3. Quit the launcher (strip menu, "Quit") and run in PowerShell:

   ```powershell
   uv tool uninstall perutzms-launcher
   ```

Your definition files, settings, log files and the downloaded icons stay in the folder `%LOCALAPPDATA%\perutzms\perutzms-launcher`; delete it if you don't need them anymore.
