# Repository Media and Assets Branch

This branch is used exclusively to host the videos of the project's documentation, with their still pictures and GIF copies. Keeping these binary files on an isolated branch prevents the `main` branch from becoming bloated.

## Layout and naming

Media files are stored in `docs/videos/` and named `<subject>-v<N>.<ext>`, for example `install-tool-v1.mp4`.

- `<subject>` is a short, lowercase, hyphen-separated description of what is shown.
- `<N>` starts at 1 and counts the versions of that subject.
- A published file is never changed. To update it, add a new file with the next version number and update the links that should show it.

| File | Used for |
| --- | --- |
| `.mp4` | The documentation site |
| `.png` | The still picture that the site shows until the video is started |
| `.gif` | The README, because GitHub and PyPI do not play a linked MP4 there |

`scripts/draw_docs_video.py` on `main` draws all three.

## Linking to media

A page of the documentation site names a video and its still picture relative to the page, such as `assets/videos/install-tool-v1.mp4` in a page directly in `docs/`. `scripts/get_docs_videos.py` on `main` copies them from this branch before the site is built, so push this branch first.

In the README, link to a file with its full URL, so that it also displays outside GitHub, for example on PyPI:

```markdown
![Install a tool with the launcher](https://raw.githubusercontent.com/maxperutzlabs-ms/perutzms-launcher/media/docs/videos/install-tool-v1.gif)
```
