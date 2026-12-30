# perutzms-launcher

[![uv compatibility](https://github.com/maxperutzlabs-ms/perutzms-launcher/actions/workflows/uv-compat.yml/badge.svg)](https://github.com/maxperutzlabs-ms/perutzms-launcher/actions/workflows/uv-compat.yml)

A small desktop launcher for the Python tools of the [mass spectrometry facility of the Max Perutz Labs](https://github.com/maxperutzlabs-ms). You use it to find, install, launch and update the facility's applications from one place.

The launcher shows a strip of application icons at the edge of the screen. Click an icon to start its application, to install it if it is not installed yet, or to repair it if its installation is damaged. For a tool without a window of its own, such as XlsxPress, a click shows its information instead. Right-click an icon to update, reinstall or uninstall it, or to see its information and documentation. The strip's menu (the ☰ button, or a right-click on the strip) lets you refresh the strip, update every tool with a newer version in one go, choose where the launcher is shown, set how old a release must be before it is installed, start it when you sign in, open its log file, uninstall other tools that uv has installed, and quit.

The launcher uses [uv](https://docs.astral.sh/uv/) to install the applications. Each application gets its own Python environment, so the applications do not interfere with each other or with other Python installations on your computer.

The launcher runs on Windows.

## Install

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

4. Start the launcher (see "Start" below) and choose "Start at sign-in" in the strip's menu. The launcher then starts by itself every time you sign in to Windows.

> **Tip: release cooldown.** If your uv settings (`uv.toml`) have a cooldown, that is, uv's `exclude-newer` setting, step 2 may install an older release of the launcher, or find none. To install the newest one, add `--exclude-newer-package perutzms-launcher=false` to the command. Once installed, the launcher uses its own cooldown (see "Release cooldown").

## Start

Press `Win+R`, type `perutzms-launcher` and press Enter. The strip appears at the left edge of the screen; "Show at" in the strip's menu moves it to the right or bottom edge or into a normal window. With more than one screen, "Show at" > "Screen" chooses which screen the launcher appears on. At a screen edge, "Window behaviour" offers "Always on top", to keep the strip above other windows, and "Auto-hide", to keep it on top but collapse it to a thin line at the edge until the mouse touches it or you activate it from the taskbar.

If Windows says that it cannot find `perutzms-launcher`, sign out of Windows and sign in again, then try once more.

With "Start at sign-in" turned on in the strip's menu, the launcher starts by itself when you sign in to Windows; to turn it off, choose the entry once more. The entry is greyed out when the launcher cannot check which tools are installed, or when the running launcher is not the one installed with uv, for example a developer's copy.

Only one launcher runs at a time. If you start it again while its strip is open, it brings the running strip to the front instead of starting a second one. While it is finishing an installation or update after you quit it, or while it is updating itself, starting it again says that it is already running until that has finished.

## Update

When a newer version of the launcher is available, an arrow appears at the end of the strip. Click it to see what is new since your version, and confirm: the launcher closes, updates itself and starts again, and then says whether the update worked. This can take a few minutes, during which you see nothing of the launcher; don't start it yourself in that time. The launcher loads the list of changes from GitHub; if it cannot, it links to the [releases page](https://github.com/maxperutzlabs-ms/perutzms-launcher/releases) instead, and you can still update. The launcher looks for a newer version when it starts, once a day while it runs, and when you choose "Refresh" in the strip's menu.

To update the launcher by hand, quit it (strip menu, "Quit"), then run in PowerShell:

```powershell
uv tool install --managed-python --upgrade perutzms-launcher
```

If the installation of the launcher is damaged, for example because an update was interrupted, a message says so and shows the command below. If the launcher does not start any more after an update and shows no such message, wait a few minutes first: while it is still updating, starting it only says that it is already running. If it still does not start, close every message of the launcher, quit the launcher if its strip is shown (strip menu, "Quit"), and install it again in PowerShell:

```powershell
uv tool install --managed-python --force perutzms-launcher
```

### Update uv

The launcher needs uv 0.11.33 or newer and checks this every time it starts. If uv is too old, a message says so instead of the strip opening, also when all your tools are already installed. Open PowerShell, run the command that the message shows, and click "Check again". Depending on how uv was installed, the command is:

- `uv self update` if you installed uv as described in "Install",
- `winget upgrade --id astral-sh.uv` if you installed it with WinGet.

If you installed uv in another way, update it in that way; see [uv's installation page](https://docs.astral.sh/uv/getting-started/installation/). The launcher shows the same kind of message if uv is not installed, or if it does not answer.

## Update the tools

The launcher looks for newer versions of the tools together with its own (see "Update"). When a newer version of a tool is available, its icon gets a small arrow in the upper left corner, and its tooltip and information name the new version. To install it, right-click the icon and choose "Update to" that version. A new version that the launcher's release cooldown still holds back, or that needs a package that is held back, is not shown until it can be installed. For a tool from a git repository, the launcher does not check this: the new version is shown, but installing it can fail while a package that it needs is held back. "Update" is also offered when no newer version is known; it then installs one if there is one. "Update all" in the strip's menu updates every tool with a newer version, one after another, after one confirmation. If one of them cannot be updated, the others are still updated, and one message at the end names the ones that failed.

If the launcher cannot check which tools are installed, a red sign appears at the end of the strip; click it to see the reason. The icons turn grey, and you cannot install, update or uninstall tools until the check works again ("Refresh" in the strip's menu checks again). Tools can still be started with a click if an earlier check has worked since the launcher was started, or if uv answered but the launcher cannot read its list; their tooltip says so. If the first check after the start fails for another reason, no tool can be started until a check works.

The top of the strip's menu shows the launcher's version and says when it last looked for updates, or that it could not, for example without network. The arrows it found before stay while it runs, and it looks again the next day, or when you choose "Refresh". If it says every time that it could not look, the log names the tool, or the list of tools, and the reason, for example a private repository without a sign-in.

A tool from a git repository follows the newest release tag of the repository that its definition allows, if its definition has no `tag`. A tool with a fixed `tag` in its definition has no "Update"; change its `tag` instead (see [Configuration](https://github.com/maxperutzlabs-ms/perutzms-launcher/blob/main/docs/configuration.md)).

## Release cooldown

A new release of a package can be faulty or even malicious. Such a release is often noticed and removed within a few days. Therefore the launcher installs a release from PyPI only when it is at least 7 days old. This applies to every installation, reinstallation and update, to the packages that a tool needs, and to the check for updates. The launcher itself has a cooldown of 1 day. The list of tools can set the cooldown of single packages; the facility's list sets 1 day for RawTrace QC and XlsxPress.

To change this, choose "Release cooldown…" in the strip's menu:

- The general cooldown applies to every package without a cooldown of its own. Every cooldown can be at most 99 days. 0 days switches the protection off. With "Set no general cooldown and use uv's own settings", the launcher leaves the general cooldown to your uv settings (`uv.toml`).
- The table shows the packages with a cooldown of their own, their defaults, and which of them you have changed. You can change the days, or add a package by its name on PyPI, for example to get the releases of a library sooner. The cooldown applies wherever the package is installed, also when another tool needs it. "Use default" brings the default back, and "Remove" removes a package that you added.

When you save a change, the launcher checks for updates again.

What you set in the launcher goes before your uv settings. However, an entry for a package under `exclude-newer-package` in your `uv.toml` still applies to a package that is not in the launcher's table. A tool from a git repository has no cooldown itself, but the packages that it needs do.

uv remembers the cooldowns with which a tool was installed. After you remove a package from the table or choose uv's own settings, the check for updates can therefore still use the earlier cooldown for an installed tool. "Update" in the menu of the tool uses the new settings at once, and so does the check from then on.

## The list of tools

The facility keeps its list of tools, the default configuration, in a file on GitHub, so that it can add, change and remove tools without a new version of the launcher. The launcher comes with a copy of the list, which it shows at the first start, and downloads the current list together with its check for updates (see "Update"). Without network, it keeps the list that it has: the one it used last, or else its own copy.

A change of names, descriptions, icons, documentation links, visibility or order applies by itself. When the list adds or removes tools, or changes what is installed or started, a notice with an "i" appears at the end of the strip. Click it to see the changes, and choose "Accept" to use the new list. Until you accept it, the launcher keeps the list in use, also its names and descriptions. An accepted change does not install, update or remove anything by itself: a new tool is shown as not installed, a tool that is installed differently from its new definition says so in its tooltip; choose "Reinstall" to apply the new definition, and an installed tool that is no longer in the list appears under "Other installed tools".

To change a single tool, for example to hide it or to install a certain version, use a definition file of your own (see "Add your own tools"). Don't change the downloaded list, which the launcher keeps as `default_configuration.toml` in the folder `%LOCALAPPDATA%\perutzms\perutzms-launcher`: the next download replaces it, and your own files apply on top of whichever list is in use.

To use a list of tools of your own instead of the facility's, for example one that your group maintains, choose "Tool list source…" in the strip's menu and enter the address of the file. The launcher downloads the file and shows how it differs from the list in use. Only when you accept does it use the file, and from then on it checks that address for changes. Your file replaces the facility's list completely: a tool that is not in it disappears from the strip, unless one of your definition files defines it completely. Remove your settings for tools that are not in the new list: a file that only changes such a tool, for example to hide it, makes the launcher show a message.

- The file has the format of a definition file (see [Configuration](https://github.com/maxperutzlabs-ms/perutzms-launcher/blob/main/docs/configuration.md)), and it must define each of its tools completely, without help from other files.
- The address must start with `https://`, and anyone must be able to download the file without signing in. The launcher cannot download a file from a private repository.
- For a file on GitHub, use the address of the file itself, not of its page: open the page of the file and click "Raw", then copy the address from the address bar.

To go back to the facility's list, choose "Tool list source…" again, click "Facility address", then "Download", and accept.

If a new version of the launcher downloads the facility's list from a new address, it switches to that address by itself. If you use an address of your own, it asks once whether to switch; cancelling keeps your address. Switching changes only the address: the launcher keeps the list in use until a download from the new address brings changes.

## Add your own tools

The launcher comes with the facility's public tools. To add another tool, or to change how a tool is shown, put a definition file in the folder `%LOCALAPPDATA%\perutzms\perutzms-launcher\definitions` and choose "Refresh" in the strip's menu. Create the folder if it does not exist; to open it, paste its path into the address bar of File Explorer.

The file can have any name that ends in `.toml`, for example `%LOCALAPPDATA%\perutzms\perutzms-launcher\definitions\my-tools.toml`. In Notepad, choose "All files" as the file type when you save it, so that Notepad does not add `.txt`. File Explorer hides the ending of some file names; to see full file names, turn on "View" > "Show" > "File name extensions". The launcher reads every file in the folder whose name ends in `.toml` and ignores all other files and subfolders, so you can keep your tools in one file or in several.

For example, this file `my-tools.toml` adds the small tool `pycowsay`:

```toml
[packages.pycowsay]
distribution = "pycowsay"
source = "pypi"

[packages.pycowsay.applications.cli]
name = "pycowsay"
description = "A cow that says what you tell it"
```

pycowsay is a command line tool without a window, so the file has no `entry_point` and the launcher only installs, updates and uninstalls it. For a tool with a window, add `entry_point` with the name of its program.

[Configuration](https://github.com/maxperutzlabs-ms/perutzms-launcher/blob/main/docs/configuration.md) describes the format of definition files and where they are.

## Tools from a private repository

A tool can come from a git repository instead of PyPI. Installing it needs the program [Git](https://git-scm.com/downloads). For a private repository, Git must already have a sign-in for it on your computer, because the launcher never asks you to sign in. Without one, the installation fails with a message that the repository could not be reached.

Git for Windows comes with Git Credential Manager, which stores the sign-in for an address that starts with `https://`. To store it, open a new PowerShell after installing Git and clone the repository once, with the address from the definition file:

```powershell
git clone https://github.com/my-group/my-tool
```

Sign in in the window that opens. Git Credential Manager then remembers the sign-in, and you can delete the folder `my-tool` that the command created. Install the tool from the launcher afterwards.

## Uninstall

1. If "Start at sign-in" is turned on, turn it off in the strip's menu first. Otherwise Windows keeps trying to start the removed launcher every time you sign in.
2. Uninstall the applications that you no longer need: right-click their icons and choose "Uninstall". They stay installed otherwise, also after the launcher is removed.
3. Quit the launcher (strip menu, "Quit") and run in PowerShell:

   ```powershell
   uv tool uninstall perutzms-launcher
   ```

Your definition files, settings and log files stay in the folder `%LOCALAPPDATA%\perutzms\perutzms-launcher`; delete it if you don't need them anymore.

## Problems

If something goes wrong, the launcher shows a message that says what to do; when an operation fails, the message also has a "Show log" button. If that does not help, choose "Open log folder" in the strip's menu, or open the folder `%LOCALAPPDATA%\perutzms\perutzms-launcher\Logs` if the strip does not appear, and send the file `perutzms-launcher.log` to the facility. You can also attach it to an [issue](https://github.com/maxperutzlabs-ms/perutzms-launcher/issues), but issues are public and the log file contains your Windows user name, the names and addresses of your tools, and the last output of tools that failed to start (which can include file names), so check it first.
