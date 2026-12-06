# Screenshots and animations

One screenshot (PNG) and one animation (GIF) per tab of the PyMOL Shortcuts
Manager plugin, used by `README.md` at the repository root and by
`index.rst`. `Operation.gif` shows the plugin beside the PyMOL viewer.

## License

These images are licensed under
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), which is a
different license from the MIT License that covers the software. See
[LICENSE](LICENSE) in this directory for the notice, the suggested
attribution wording, and the scope.

You may reuse any of these images in a paper, a talk, a course, or a book,
including a commercial one, provided that you credit the source and link
the license.

## Contents

| File | Tab | Shows |
|:-----|:----|:------|
| `Installation.png` | Installation | Downloading `pymolshortcuts.py`, detecting the operating system, and installing `psico` and `pyqtdarktheme` |
| `Shortcuts.png` | Shortcuts | The searchable, sortable table of every parsed shortcut with its detail pane |
| `AddShortcut.png` | Add Shortcut | The structured docstring form used to author a shortcut and open a pull request |
| `AIAssistant.png` | AI Assistant | Asking a natural-language question answered by retrieval over the shortcuts file |
| `AgenticAI.png` | Agentic AI | Wiring a coding harness to generate, validate, and document a new shortcut |
| `History.png` | History | The timestamped log of executed shortcuts |
| `Favorites.png` | Favorites | Starred shortcuts organized by category |
| `Tutorial.png` | Tutorial | One of the guided walkthroughs that run commands in PyMOL |
| `Citation.png` | Citation | Ready-to-copy BibTeX and EndNote entries |
| `Settings.png` | Settings | Cross-session preferences backed by QSettings |
| `Links.png` | Links | Curated hyperlinks to documentation and related resources |

## Animations

Each tab has a GIF with the same base name as its screenshot, for example
`Shortcuts.gif`. `Operation.gif` shows a search, two shortcuts run in PyMOL,
and the resulting History entries.

The GIFs are recorded by `tools/make_readme_gifs.py` (`make gifs`). The
script drives the real plugin dialog with synthetic mouse and keyboard
events under the Qt offscreen platform and a headless PyMOL, so the frames
come from the plugin and not from a mock-up. The mouse pointer, the title
bars, and the caption strip are drawn by the script. The molecule images in
`Operation.gif` and `Tutorial.gif` are ray-traced by PyMOL with `cmd.png`.
The recording runs in a scratch home directory, so your own history,
favorites, tags, and settings are not touched.

The GIFs were recorded on Linux, so the Installation animation reports a
Linux system and the widgets have the Qt Fusion look.

## Adding a screenshot

Capture at the plugin's default window size of 900 by 700 pixels or larger,
save as PNG, and name the file after the tab in PascalCase. Then add a row
to the table above and a line to the list at the end of `LICENSE`.

By contributing an image here you agree to license it under CC BY 4.0.
