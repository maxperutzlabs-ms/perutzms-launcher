# Agent instructions for perutzms-launcher

These instructions add to the global agent instructions and take precedence where they conflict. The launcher is a small desktop strip from which users install, launch, update and remove the facility's Python tools through `uv tool`. Which tools exist is defined in configuration files, never in launcher code.

The rules below describe the target layout. Some of the modules, files and tests they name are added step by step; create them where a rule needs them and they do not exist yet.

## Design

- Keep the layout: flat modules in `src/perutzms_launcher/`. The core (every module except `system` and `ui/`) has no Qt. The `system` module is the platform layer: the only place with `sys.platform` checks or Windows process flags; other modules get such flags, for example the ones that hide console windows, from `system`. `perutzms_launcher/ui/` is the only package that imports Qt. A test checks in a subprocess that every other module imports without PySide6; keep it passing when you add modules.
- Put behaviour in the core. The UI only presents results and starts actions; validation, merging, error classification and every decision about what to install belong in the core.
- Definitions name packages, entry points and validated metadata (source URL and tag, extras, version constraints, release cooldowns, display text, documentation links, `https` links to icons), never commands, file paths or arguments. Commands are built by the launcher, always as an argument list, never as a shell string.
- Installed state is always read from the text output of `uv tool list`, never from uv's receipt files or from a record of the launcher's own.
- In `src/`, every call of `uv` goes through the runner (`uv.run_uv()`), and every call of git through the `git` module. Both use the shared process handling of `process.run()`. Do not start `uv` or git anywhere else.
- Every install and reinstall passes `--managed-python`.
- Configuration and state files are TOML: read with `tomllib`, written with `tomli-w`.
- `default_configuration.toml` is live on `main`: launchers download it, and a change reaches users without a release. Follow the rules in its header. Tests use the fixed copy `tests/data/default_configuration.toml`; only `test_configuration.py` checks the shipped file itself.
- Keep the launcher small. Leave installation, environments and package updates to `uv`.
- Do not write code comments, except for something that the code and docstring alone do not explain.

## Errors

- Raise a subclass of the launcher's base error class from the `errors` module for an expected failure that the UI catches and shows to the user, such as an invalid definition file or a failed `uv` call. Use the most specific existing class that fits. Add a new class only where callers handle the failure differently.
- Write messages for users without a technical background: say what went wrong and what to do. Keep tool output (such as `uv`'s stderr) out of the message; put it in the log and keep it on the error as attributes.
- Built-in exceptions such as `ValueError` or `TypeError` are fine for an invalid argument.

## Tools that are not public

- The repo and its releases are public. Never name a tool that is not public anywhere in the repo: code, tests, test data, docs, changelog, commit messages. Such tools are added by their users through a user configuration file.
- Tests and examples use the public facility tools (rawtrace-qc, xlsxpress), a small public package such as `pycowsay`, or made-up names.
- Recorded `uv` output in test data must not contain real user names: replace the user profile in paths (for example `C:\Users\user\...`).

## Tests

- Tests must never touch the developer's own uv tools. Before the first test that runs the real `uv`, `tests/conftest.py` must set `UV_TOOL_DIR` and `UV_TOOL_BIN_DIR` to temporary folders once for the whole test session, so that a forgotten fixture cannot change the developer's tools. Never bypass it.
- Tests that read or write the launcher's user directories point them at a temporary folder, never at the real ones.
- Unit tests go in `tests/unit/`, tests that run real tools such as `uv` in `tests/integration/`. Mark tests that need the network with `network`. Check that `uv run pytest -m "not network"` passes.
- Network tests install small public packages, not the facility tools (PySide6 and polars are large downloads).

## Documentation site

- The pages in `docs/` are built with Zensical and published on GitHub Pages by `.github/workflows/docs.yml`, one version per release. Every push to `main` replaces the version `dev`; a release adds its version and moves `latest`.
- Preview the site locally with these commands. The first one copies the videos that the pages name from the branch `media` and fails if one is missing there or a page names it with a wrong path, which the build would not notice.

  ```
  uv run --only-group docs scripts/get_docs_videos.py
  uv run --only-group docs zensical serve
  ```

- `docs/changelog.md` only includes `CHANGELOG.md`, which the launcher shows, too. Links in the changelog therefore need complete addresses, and the build does not check them.
- The pictures in `docs/assets/pictures/` are drawn by a script, never edited by hand. Draw them again on Windows when the UI that they show changes, and look at every changed picture:

  ```
  uv run scripts/draw_docs_pictures.py
  ```

- The video is drawn by a script, too, from the real windows of the launcher and of RawTrace QC. It is not a recording, so do not call it one. Draw it again when what it shows changes, and watch it:

  ```
  uv run --with imageio-ffmpeg --with "rawtrace-qc[gui]==0.3.0" scripts/draw_docs_video.py <folder outside the repo>
  ```

  Add the files to the branch `media` under the next version number, as its README describes, and push that branch before the pages that name them. To preview them before that, copy them to `docs/assets/videos/`.

- Only the documentation of the newest release can be corrected; older versions stay as they are and are never removed. To correct version X.Y.Z:
  1. Create the branch `docs/X.Y.Z` from the tag `vX.Y.Z`, or continue it if it exists, commit only the corrections, and push it.
  2. Start the workflow on it: `gh workflow run docs.yml --ref docs/X.Y.Z`.
  3. Make the same corrections on `main`.
- Never rebuild a released version from `main`: its pages already describe the next release.

## Workflow

- Python conventions and checks: `python-dev` skill. Docstrings: `python-docstrings` skill. Tests: `python-unit-tests` skill. The skills are in `.agents/skills/`.
- The format of definition files is a user-facing contract. Update `docs/configuration.md` in the same change when it changes, and `README.md` when user-facing behaviour changes.
- Every user-facing change needs an entry in `CHANGELOG.md` under `[Unreleased]`. Until the first release, add entries only for behaviour users can reach (once the launcher has a UI).
- When preparing a release, write 1 to 2 sentences directly under the new version's heading in `CHANGELOG.md`, before the first `###` heading, that say what the release is mainly about. Users read them in the launcher before they update.
- Use Conventional Commits with a scope where it helps, such as `fix(ui): ...`. Mark a breaking change with `!` after the tag (for example `feat!:`) and start its changelog entry with `**Breaking:**`. Say what users or callers must change.
