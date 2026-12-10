# Changelog

## [Unreleased]

### Added

- The launcher, started with `perutzms-launcher`, shows a strip of application icons at the left edge of the screen: one icon for each application of the built-in definitions and your own definition files, except hidden ones. The tooltip of an icon shows the application's name, description and whether it is installed. A not installed application is grey with a triangle in the corner, an installation that differs from its definition has a round badge, and a square badge means that the launcher could not check whether it is installed.
- A notice in the strip when the launcher cannot check which tools are installed, for example because `uv` is missing, and a warning when definition files have problems. Click them for details.
- The strip's menu, from the menu button or a right-click on the strip, has "Refresh" to read the definition files and the installed tools again, and "Quit".
- A click on the icon of an installed application starts it. While it starts, the icon is greyed out. If it cannot be started or stops with an error right away, a message says so; if it stopped, "Show output" shows what it wrote.
- A click on the icon of an installed application without a program to start, such as XlsxPress, or while the launcher cannot check which tools are installed, shows its information: description, state, installed version, package, source, allowed versions, extras, program and documentation link. A right-click on an icon offers "Information" and "Documentation", which opens the documentation in the web browser.
- A click on the icon of a not installed application installs it. A right-click on an icon offers "Install", or "Update" and "Uninstall" once it is installed, and "Reinstall" when the installation differs from its definition. The launcher asks first; before an uninstall it lists every application that is removed with it. Only one install, update, reinstall or uninstall runs at a time: meanwhile the icons it changes are greyed out, and the others and "Refresh" wait until it has finished, while applications can still be started. A short notice next to the strip says when it has finished, and a message says what went wrong if it failed. Quitting while it runs asks first; it then goes on in the background until it has finished.
- "Show log" in the strip's menu opens the launcher's log file, and "Open log folder" opens its folder, for example to attach the log to a problem report.
- "Show at" in the strip's menu places the launcher at the left or the bottom edge of the screen, or in a normal window with a title bar. The launcher remembers the choice, and the strip moves back into place when the screen changes, for example after a change of resolution.
