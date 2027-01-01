# Changelog

## [Unreleased]

### Added

- "Open folder" on the page "Tools" of the settings opens the folder for your own definition files, and creates it if it does not exist.
- "Help & documentation" in the strip's menu opens the launcher's documentation on GitHub, which also has the troubleshooting section.
- "Icon size" on the page "General" of the settings makes the icons in the strip larger or smaller, together with their badges and the notices. "Small" icons are as large as those in the Windows taskbar.
- At the first start, a message explains where the strip is, how to get it back when other windows cover it, and what the settings offer, and a button opens them. If you have used the launcher before but never changed a setting, you see the message once, too.
- Tools can have their own icons, which you see in the strip, in the menus and in the questions about a tool, optionally with another one for the dark mode of Windows. A tool without an icon still shows its initials. Definition files link to the pictures: `icon` accepts the `https` address of a PNG picture, and the new field `icon_dark` one for the dark mode. Launchers up to 0.4.0 reject a file with such a link. See [Icons](https://github.com/maxperutzlabs-ms/perutzms-launcher/blob/main/docs/configuration.md#icons).
- The launcher has its own icon. You see it in the taskbar, in the title bars of its windows, in the strip's menu, and in its messages. The launcher also has a button of its own in the taskbar. It used to share one with open tools, because all of them run in Python. If you pin the launcher to the taskbar, the pinned button may still show another icon.

### Changed

- "Settings…" in the strip's menu opens a new window for the position of the strip, its screen, its behaviour when other windows are open, and the start at sign-in. It explains the choices and says why one is not available. These settings were the menu entries "Show at", "Window behaviour" and "Start at sign-in", which are gone. Your settings stay as they are.
- The settings window also has the pages "Tools", "Tool list", "Release cooldown" and "About". They replace the entries "Other installed tools", "Tool list source…", "Release cooldown…" and "Open log folder" of the strip's menu, which now holds only actions.
- To use another list of tools, choose "Another list" on the page "Tool list" and click "Check list…"; "Facility list" goes back to the facility's list. A problem with the address is shown below it. As before, nothing changes until you accept.
- The page "Release cooldown" replaces the table with a list, marks what you have changed, and warns you if a cooldown of 0 days switches the protection off. There is no "Save" any more: changes count when you open another page or close the window.
- The icons show the state of a tool more clearly. Each has at most one round badge, in the lower right corner: grey with an upward arrow for an update, grey with a download arrow for a tool that is not installed, amber with "≠" for a tool that is installed differently from its definition, red with "!" for a damaged one, and grey with "?" if the state is unknown. The icon of a tool that is not installed or damaged is grey. The colours fit the light and the dark mode of Windows.
- A line runs around the icon of a tool while something happens to it: green until its window appears or, without a window, for about 3 seconds, grey while it is installed, updated, reinstalled or uninstalled. Its menu stays usable meanwhile, for example to open the documentation. If you have switched off animations in Windows, the line stands still.
- A thin line separates the tools in the strip from the notices at its end, and every notice has a word under its sign: "New list" for a changed list of tools, and "Problem", with a red sign if the launcher cannot check which tools are installed and an amber one for problems with your definition files.
- A card beside the strip now says in words when a newer version of the launcher is ready, instead of an arrow at the end of the strip. "See what is new" shows the changes and updates the launcher. After "Later", only a dot on the ☰ button and "Update launcher…" in the menu remain, until the next version is ready.
- The menus start with what you need most. The menu of a tool names the tool and its installed version and begins with the new entry "Start" (or "Install…" or "Repair…"), followed by the update; "Information" is now called "Details". The strip's menu begins with "Update launcher…", which is new and appears only when there is a newer version, and "Update all tools…". The entries for these actions have a small sign, and "…" marks those that open a question or a window first.
- The tooltip of a tool now also says which version is installed and what a click does.
- All questions and messages have the same clear layout: the icon of the tool or a warning sign, a title that says what it is about, a short text, and buttons that name the action. A damaged tool is now repaired with "Repair" instead of "Reinstall". "Not now" replaces "Cancel" where the launcher keeps offering something, such as its own update or a changed list of tools, whose button is now "Accept changes".
- "Details" of a tool shows less text and has a button for what the tool needs now: "Install", "Repair", "Reinstall" or "Update to" the newer version. Another button opens the documentation.
- When the list of tools has changed, the question shows one row per tool, marked as new, changed or removed, with one line per change. The address of the list appears only if it is not the facility's list.
- Messages about a failed installation, update, repair or uninstallation are shorter: the title names the tool and what did not work, and the text says only why and what to do.

### Fixed

- An `entry_point` that ends in `.exe` in a definition file is now reported when the file is loaded, with the name to write instead. The ending was never allowed, but the launcher accepted it, and the tool then failed when it was started. The launcher does not use the file until you correct it.
- An `ssh://` address with a `:` before the path in a definition file, such as `ssh://git@github.com:my-group/my-tool`, is now reported when the file is loaded, with the right form `ssh://git@github.com/my-group/my-tool`. Such an address was never valid, and installing the tool failed.
- If a definition file of yours has a misspelled package ID, for example `rawtrace_qc` instead of `rawtrace-qc`, the message now names the similar ID. It used to advise adding `distribution`, which then removed the tool from the strip.
- "Reinstall" now repairs a tool that an earlier reinstallation or update left damaged because another program had one of its files open. The launcher showed such a tool as installed, but every further reinstallation or update to a newer version failed. If an update fails for this reason, the message now says so and points to "Reinstall".
- If a tool stops with an error within a minute after its start, the launcher now says so and offers "Show output". It used to notice only errors in the first 3 seconds, so a large tool that failed later disappeared without a message.
- Messages now say where to report a problem: they name the section [Report a problem](https://github.com/maxperutzlabs-ms/perutzms-launcher#report-a-problem) of the documentation or the launcher's issues on GitHub. They used to ask you to send the log file to the facility, without saying how. If a private git repository cannot be reached, the message now names the instructions for setting up the sign-in. The buttons "Report a problem" and "Open instructions" of these messages open the pages in your web browser, and "Get Git" and "Get uv" do so in messages that ask you to install Git or uv.
- The launcher now starts even if a failed update of the launcher damaged the information about its own version. After such an update, a message says that the installation is damaged and gives the command to repair it.
- The launcher no longer crashes when it finishes a check while the right-click menu of a tool is open. The menu closes instead.
- Screen readers can now name the buttons of the strip: the tools, the notices at its end and the menu button. They had only icons or a symbol.

## [0.4.0] - 2026-12-30

The launcher now waits before it installs new releases, as a protection against faulty or malicious ones: updates arrive up to 7 days after their release. It also needs uv 0.11.33 or newer, and says more clearly what went wrong and how to repair it.

### Added

- The launcher has a release cooldown: it installs a release only when it is at least 7 days old, because new releases can be faulty or malicious. The cooldown applies to every installation, reinstallation and update, to the packages that a tool needs, and to the check for updates. So updates now arrive up to 7 days after their release. RawTrace QC, XlsxPress and the launcher itself have a cooldown of only 1 day. An update of the launcher or of a tool from PyPI that needs a release of another package that is still held back is offered only when it can be installed. The launcher's cooldown replaces the general `exclude-newer` setting in your uv settings. If your package index does not say when releases were published, which can happen with a mirror of PyPI, installations fail with a message that says what to do, and the strip's menu says that the update check failed if there is a newer version.
- "Release cooldown…" in the strip's menu changes the release cooldown: the general one, or that of single packages, for example to get the releases of a library sooner. You can set up to 99 days, switch it off with 0 days, or leave the general cooldown to your uv settings. See [Release cooldown](https://github.com/maxperutzlabs-ms/perutzms-launcher#release-cooldown).
- A list of tools can set the cooldown of single packages in the new table `cooldowns`. Launchers up to 0.3.0 cannot use a list with this table. See [Release cooldowns](https://github.com/maxperutzlabs-ms/perutzms-launcher/blob/main/docs/configuration.md#release-cooldowns).
- Before the launcher updates itself, it now shows what is new since your version, also for versions that you skipped. If it cannot load the changes, it links to the releases page on GitHub instead. You see this for the first time when you update from this version to a later one.

### Changed

- **Breaking:** The launcher needs uv 0.11.33 or newer and checks this when it starts. If uv is too old, missing or does not answer, a message with the command to update or install uv appears instead of the strip, and you cannot start your tools from the launcher until uv works. To avoid this, run `uv self update` in PowerShell before you update the launcher (`winget upgrade --id astral-sh.uv` if you installed uv with WinGet).
- "Reinstall" is now offered in the menu of every installed tool, not only after an installation change, so that you can reinstall a tool to repair it. This also installs the newest version that its definition and the release cooldown allow, which can be older than the installed one.
- Updating a tool from PyPI now installs it again with its definition, but never goes back to an older version. If you installed the tool by hand with your own package index or with additional packages (`--index`, `--with`), an update removes these options. The same now holds when the launcher updates itself; a version constraint of the launcher is kept.
- Uninstalling is harder to trigger by accident: "Cancel" is now the default button when confirming an uninstall, and entries under "Other installed tools" now start with "Uninstall".
- Log entries are easier to read: commands are written as one command line, empty output sections are left out, and multi-line output is indented. The README and the error for an unreadable `uv tool list` now warn that the log contains your Windows user name and the names and addresses of your tools.

### Fixed

- Updating, reinstalling or uninstalling a tool while it is running no longer breaks it: the launcher changes nothing and asks you to close the tool first. "Update all" still updates the other tools. Uninstalling also notices a tool that was not started from its own program, for example an XlsxPress window opened from the Explorer menu.
- A tool whose installation is damaged, for example because its files were partly deleted, can be repaired from the strip. The launcher showed it as not installed, and "Install" failed every time. It now says that the installation is damaged: click the icon to install the tool again, or uninstall it with a right-click.
- When an installation or update fails, the message now names the cause when it is a package index that cannot be reached, a release that is too new for the release cooldown, no matching release (for example a wrong package name or version), or program files that already exist (naming the installed tool that owns them, or their paths if they are left over or belong to other software). Failed operation messages also have a "Show log" button.
- Tools can still be started when the launcher cannot check which tools are installed, for example because another uv is working at the same time. This needs one check that worked since the launcher was started; only when a new uv version writes its list differently can tools be started without one. The tooltip then says that the tool can be started, but that its state is unknown; installing, updating and uninstalling stay unavailable until the check works again. If uv did not answer in time, the launcher checks once more after a minute. If it cannot read uv's list, the message now also says how to update the launcher by hand.
- A crash while the launcher saves its settings no longer loses them. If the settings cannot be saved, for example because the file is write-protected, the launcher now says so, once until it closes: your changes then apply only until the launcher closes. A new list of tools from another address is used only if its address can be saved.
- If the launcher cannot start, for example because an interrupted update damaged its installation, it now shows a message with the repair command instead of ending silently. The command, which is also in the README, now has `--force`, so that it also repairs a damaged installation.
- If a self-update stops, for example because the launcher did not close or another copy kept running, or if the launcher cannot be started again after it, a message now says so instead of the launcher just disappearing. If you confirm an update of the launcher while it is checking for updates or is busy with another task, it now says that it is busy instead of doing nothing.
- If the log file cannot be opened, the launcher now starts anyway and shows a warning. Tools can still be started, but their output is not saved.
- A setting that you change while the launcher checks for updates is no longer lost when the check finds a new list of tools at the same moment.
- When settings for a package are not applied because of an empty application table, the message now names the file. When a downloaded list of tools cannot be used, the message now says why.

## [0.3.0] - 2026-12-14

### Added

- The list of tools can change without a new version of the launcher. The launcher downloads the list of tools together with its check for updates. A change of names, descriptions, icons, documentation links, visibility or order applies by itself. A change of what is installed or started shows a notice at the end of the strip; click it to see the changes and accept them. Until you accept, the launcher keeps the list of tools in use, also its names and descriptions. If the download fails, the top of the strip's menu says that the launcher could not check for updates.
- "Tool list source…" in the strip's menu downloads the list of tools from another address, for example one that your group maintains, and shows its changes. The launcher uses it only when you accept them. "Facility address" fills in the address of the facility's list. When a later version of the launcher comes with a new address for the facility's list, it switches to it by itself; if you use an address of your own, it asks once whether to switch.
- "Show at" > "Right screen edge" in the strip's menu places the strip at the right edge of the screen.
- With more than one screen, "Show at" > "Screen" in the strip's menu chooses which screen the launcher appears on. If that screen is disconnected, the launcher falls back to the primary screen and returns when the screen is connected again.
- "Window behaviour" in the strip's menu offers "Always on top", which keeps the strip above other windows when it is at a screen edge, and "Auto-hide", which keeps it on top but collapses it to a thin line at the edge until the mouse touches it or you activate it from the taskbar.

### Changed

- One of your own definition files can set `tag` for a tool that the default configuration defines with `version`, or `version` for one with `tag`: your setting replaces the other field instead of making the tool invalid. See [How files are combined](https://github.com/maxperutzlabs-ms/perutzms-launcher/blob/main/docs/configuration.md#how-files-are-combined).
- A tool no longer disappears from the strip when your own definition files change it in a way that does not work, for example two of your files that set its `version` to different values, or a `tag` for a tool from PyPI. The launcher ignores your settings for that tool, uses it as the default configuration defines it, and shows a message that names the files and settings it did not apply. See [Conflicts](https://github.com/maxperutzlabs-ms/perutzms-launcher/blob/main/docs/configuration.md#conflicts).
- Starting the launcher a second time while its strip is open now brings the running strip to the front instead of showing a message. While it is finishing an installation or update after you quit it, or while it is updating itself, it still shows the message.

### Fixed

- Moving the strip to another screen now keeps it on that screen and fits it to that screen's size and scaling, instead of snapping back to the primary screen. Moving the normal window to a screen with different scaling now adjusts its height.
- Application icons no longer show a small menu arrow in the lower right corner.
- Messages and confirmation dialogs now open centred on the screen the strip is on.
- Git tools now show their release tag as their installed version, update confirmations name the version when known, and the notice after an update names the version that was installed.
- Messages and log entries for network errors now say when the package index or a git repository's server could not be reached, and the failed update-check status in the strip's menu is shorter.

## [0.2.0] - 2026-12-14

To get this version from 0.1.0, update the launcher by hand once (see [Update](https://github.com/maxperutzlabs-ms/perutzms-launcher#update)); later versions are offered by the launcher itself.

### Added

- The launcher updates itself. When a newer version is available, an arrow at the end of the strip offers to install it; the launcher then closes, updates and starts again. It looks for a newer version when it starts, once a day while it runs, and on "Refresh".
- The strip shows when a newer version of a tool is available: its icon gets an arrow in the upper left corner, its tooltip and information name the new version, and its menu offers "Update to" that version. The launcher looks for tool updates together with its own, and the top of the strip's menu says when it last looked, or that it could not, for example without network.
- "Update all" in the strip's menu updates every tool with a newer version, one after another, after one confirmation. A failed update does not stop the others; one message at the end names the tools that could not be updated.
- The top of the strip's menu shows the launcher's version.
- "Start at sign-in" in the strip's menu starts the launcher every time you sign in to Windows.
- Only one launcher runs at a time. Starting it again while it runs, or while it finishes an install or update after you quit it, shows a message instead of a second strip.
- A tool from a git repository can follow the newest release tag of the repository instead of a fixed `tag`: leave out `tag`, and optionally limit the versions with `version`. "Update" then installs the newest release tag. A git tool with a fixed `tag` no longer offers "Update", which did not change it. See [Configuration](https://github.com/maxperutzlabs-ms/perutzms-launcher/blob/main/docs/configuration.md).

### Changed

- Installing or updating a tool from a git repository without an internet connection now says to check the connection, instead of a general error.

## [0.1.0] - 2026-12-10

First release.

### Added

- A strip of application icons at the left or bottom edge of the screen, or in a normal window, for the facility's public tools and the tools of your own definition files. The tooltip of an icon shows the application's name, description and whether it is installed; not installed applications are greyed out.
- Click an icon to start an installed application, or to install a not installed one; for a tool without a window, such as XlsxPress, a click shows its information. Right-click it to install, update, reinstall or uninstall it, or to see its information and documentation. The launcher asks before it changes anything, and installs, updates and uninstalls through `uv`, one at a time. If you quit while one runs, it goes on in the background until it has finished.
- Clear messages that say what went wrong and what to do, for example when `uv` is missing, a definition file has a problem or an application cannot be started.
- "Other installed tools" in the strip's menu lists the tools that `uv` has installed but that no definition uses, and uninstalls them on request.
- The strip's menu also has "Refresh", "Show at" to choose where the launcher is shown, "Show log" and "Open log folder" for problem reports, and "Quit".
- Your own definition files add tools from PyPI or a git repository, or change how a tool is shown. See [Configuration](https://github.com/maxperutzlabs-ms/perutzms-launcher/blob/main/docs/configuration.md).
