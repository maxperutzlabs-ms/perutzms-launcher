# Use the launcher

To start the launcher, press `Win+R`, type `perutzms-launcher` and press Enter. It can also [start when you sign in](install.md#start-it-when-you-sign-in).

## The strip

The strip shows one icon for each tool. A thin line separates the tools from the end of the strip, where you find the ☰ button and, if there is something to tell you, a notice above or beside it.

| What you want to do | How |
| --- | --- |
| Install, start or repair a tool | Click its icon. An installed tool without a window of its own, such as XlsxPress, shows its details instead. |
| Update, reinstall or uninstall a tool | Right-click its icon |
| See a tool's details or documentation | Right-click its icon |
| See which version is installed, and what a click does | Point at the icon with the mouse |
| Open the strip's menu | Click the ☰ button, or right-click the strip |

Only one launcher runs at a time. If you start it again while its strip is open, it brings the strip to the front.

## What the icons tell you

The icon of an installed tool that is up to date has its full colours and no badge. Otherwise, a round badge in the lower right corner says what is different:

| Badge | Icon | What it means | What you can do |
| --- | --- | --- | --- |
| Grey, arrow pointing up | Full colours | A newer version is available. The tool still works. | Right-click the icon and choose "Update to" the new version. |
| Grey, download arrow | Grey | The tool is not installed. | Click the icon to install it. |
| Amber, "≠" | Full colours | The tool is installed differently from its definition, for example because the list of tools or your own definition file now asks for another version. It still works. | Right-click the icon and choose "Reinstall…" to install it as defined. |
| Red, "!" | Grey | The installation is damaged, for example because an update was interrupted. | Click the icon to repair the tool. |
| Grey, "?" | Pale, or full colours if the tool can be started | The launcher cannot check which tools are installed. | Click "Problem" at the end of the strip to see the reason. See [Troubleshooting](troubleshooting.md#a-red-problem-appears-and-the-icons-have-a-question-mark). |

A line around an icon says that something is happening:

| Line | What it means |
| --- | --- |
| Green | The tool is starting. The line ends when its window appears, or after about 3 seconds. A large tool can need longer to open. |
| Grey | The tool is being installed, updated, reinstalled, repaired or uninstalled. |

While a line runs, a click on the icon does nothing, but its menu still opens the tool's details and documentation. The launcher changes one tool at a time; you can start other tools meanwhile.

A tool without a picture of its own shows its initials.

## Notices at the end of the strip

| Notice | What it means |
| --- | --- |
| "New list" | The [list of tools](configuration.md#the-list-of-tools) has changed. Click it to see the changes. The launcher uses the new list only after you accept it. |
| "Problem" with a red sign | The launcher cannot check which tools are installed. [What to do](troubleshooting.md#a-red-problem-appears-and-the-icons-have-a-question-mark) |
| "Problem" with an amber sign | There is a problem with a definition file. [What to do](troubleshooting.md#an-amber-problem-appears) |
| A dot on the ☰ button | A [newer version of the launcher](updates.md#update-the-launcher) is ready. |

## The menu of a tool

Right-click an icon to open it. It shows only the entries that fit the state of the tool. Entries that change the tool are grey while the launcher looks for updates or changes another tool.

| Entry | What it does |
| --- | --- |
| Start | Starts the tool |
| Install… | Installs the tool |
| Repair… | Installs a damaged tool again |
| Update… | Installs the newest version; if the launcher knows a newer one, the entry names it |
| Documentation | Opens the documentation of the tool in your web browser |
| Details | Shows the installed version and where the tool comes from, and has a button for what the tool needs now, for example an update |
| Reinstall… | Installs the tool again as its definition says |
| Uninstall… | Removes the tool from your computer; you can install it again at any time |

## The strip's menu

The top of the menu shows the version of the launcher, and when it last looked for updates.

| Entry | What it does |
| --- | --- |
| Update launcher… | Shows what is new in a newer version of the launcher and installs it; the entry appears only when there is one |
| Update all tools… | Updates every tool that has a newer version; the number says how many there are |
| Refresh | Checks again which tools are installed, reads your definition files and looks for updates |
| Settings… | Opens the [settings](#settings) |
| Help & documentation | Opens the documentation in your web browser |
| Show log | Opens the log file, for example to find the reason of a problem |
| Quit | Closes the launcher; your open tools keep running |

## Settings

"Settings…" in the strip's menu opens a window with these pages:

| Page | What it is for |
| --- | --- |
| General | The strip and the start at sign-in; see [below](#the-page-general) |
| Tools | Opens the folder for [your own tools](configuration.md#where-the-files-are), and uninstalls tools that uv has installed but that are neither in the list of tools nor in your definition files |
| Tool list | Uses [another list of tools](configuration.md#the-list-of-tools) |
| Release cooldown | Sets [how old a release must be](updates.md#release-cooldown) before it is installed |
| About | Shows the version of the launcher, and opens its documentation, its log file, the folder of the log and the instructions to report a problem |

### The page General

A change applies at once.

| Setting | What it does |
| --- | --- |
| Position | Shows the strip at the left, right or bottom edge of the screen, or in a normal window |
| Screen | Shows the strip on another screen; the setting appears only when several screens are connected |
| When other windows are open | At a screen edge, "Normal" lets other windows cover the strip, and "On top" keeps it above them. "Auto-hide" also collapses it to a thin line until the mouse touches it or you activate it from the taskbar. |
| Icon size | "Small" for icons as large as those in the Windows taskbar, "Medium", or "Large" for icons that are easier to see and click |
| Start when I sign in to Windows | Starts the launcher every time you sign in |
