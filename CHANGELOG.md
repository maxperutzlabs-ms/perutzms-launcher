# Changelog

## [Unreleased]

### Added

- The launcher, started with `perutzms-launcher`, shows a strip of application icons at the left edge of the screen: one icon for each application of the built-in definitions and your own definition files, except hidden ones. The tooltip of an icon shows the application's name, description and whether it is installed. A not installed application is grey with a triangle in the corner, an installation that differs from its definition has a round badge, and a square badge means that the launcher could not check whether it is installed.
- A notice in the strip when the launcher cannot check which tools are installed, for example because `uv` is missing, and a warning when definition files have problems. Click them for details.
- The strip's menu, from the menu button or a right-click on the strip, has "Refresh" to read the definition files and the installed tools again, and "Quit".
