# Install the launcher

The launcher runs on Windows. You do not need to install Python, because uv, a program that installs both the launcher and its tools, takes care of it.

## Install

1. Install uv. Open PowerShell (search for "PowerShell" in the Start menu), paste this command and press Enter:

    ```powershell
    powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
    ```

    Close PowerShell and open it again afterwards.

    If uv is already installed, check its version with `uv --version`. The launcher needs version 0.11.33 or newer; [The launcher asks for a newer uv](troubleshooting.md#the-launcher-asks-for-a-newer-uv) says how to update it.

2. Install the launcher:

    ```powershell
    uv tool install --managed-python perutzms-launcher
    ```

3. Make sure that Windows finds the launcher:

    ```powershell
    uv tool update-shell
    ```

    If uv says that the folder is already on the PATH, nothing more is needed.

If you have set a cooldown in your uv settings (`exclude-newer` in `uv.toml`), step 2 may install an older release of the launcher, or find none. To install the newest one, add `--exclude-newer-package perutzms-launcher=false` to the command. Once installed, the launcher uses [its own cooldown](updates.md#release-cooldown).

## Start it for the first time

Press `Win+R`, type `perutzms-launcher` and press Enter. The strip appears at the left edge of the screen. A message explains how to get it back when other windows cover it: click the launcher in the taskbar, or start it again. It also offers to open the settings.

![A desktop with the strip in the middle of the left edge of the screen, and the launcher in the taskbar.](assets/pictures/desktop-light.png#only-light){ width="720" }
![A desktop with the strip in the middle of the left edge of the screen, and the launcher in the taskbar.](assets/pictures/desktop-dark.png#only-dark){ width="720" }

If Windows does not find the launcher, see [Windows cannot find `perutzms-launcher`](troubleshooting.md#windows-cannot-find-perutzms-launcher).

## Install your first tool

![The icon of RawTrace QC in three states. Not installed: grey, with a download arrow in a badge. Installing: pale, with a grey line around it. Installed: in full colours, without a badge.](assets/pictures/installation-light.png#only-light){ .off-glb width="340" }
![The icon of RawTrace QC in three states. Not installed: grey, with a download arrow in a badge. Installing: pale, with a grey line around it. Installed: in full colours, without a badge.](assets/pictures/installation-dark.png#only-dark){ .off-glb width="340" }

1. Click the icon of the tool, for example RawTrace QC. A tool that is not installed has a grey icon with a download arrow. If the launcher says that it is busy, it is still looking for updates: wait a moment and click again.
2. Confirm with "Install". A grey line runs around the icon while the launcher downloads the tool and everything it needs. This can take a few minutes.
3. When the line is gone and the icon has its colours, click it again to start the tool.

[Use the launcher](use.md) explains the other signs in the strip, the menus and the settings.

### Set up XlsxPress

You use XlsxPress from File Explorer, so a click on its icon in the strip only shows its details. After you have installed it, add it once to the right-click menu of File Explorer. Open a new PowerShell and run:

```powershell
xlsxpress context-menu register
```

If PowerShell does not find the command, run `uv tool update-shell` and open PowerShell again.

Then right-click a table, for example a `.csv` or `.tsv` file, and choose "Open in Excel (XlsxPress)". On Windows 11, choose "Show more options" first. The [documentation of XlsxPress](https://github.com/maxperutzlabs-ms/xlsxpress#open-files-from-file-explorer) describes the other entry and the options.

Before you uninstall XlsxPress, run `xlsxpress context-menu unregister`. Otherwise its entries stay in the right-click menu.

## Start the launcher when you sign in

The launcher can start by itself when you sign in to Windows (autostart). Click the ☰ button at the end of the strip, choose "Settings…", and tick "Start when I sign in to Windows" on the page "General".

## Uninstall

1. If "Start when I sign in to Windows" is ticked in the settings, untick it first. Otherwise Windows keeps trying to start the removed launcher every time you sign in.
2. If you have [set up XlsxPress](#set-up-xlsxpress) and want to uninstall it, run `xlsxpress context-menu unregister` in PowerShell first.
3. Uninstall the tools that you no longer need: right-click their icons and choose "Uninstall…". Otherwise they stay installed, also after the launcher is removed.
4. Choose "Quit" in the strip's menu, and run in PowerShell:

    ```powershell
    uv tool uninstall perutzms-launcher
    ```

Your definition files, settings, log files and the downloaded icons stay in the folder `%LOCALAPPDATA%\perutzms\perutzms-launcher`. Delete it if you don't need them anymore.
