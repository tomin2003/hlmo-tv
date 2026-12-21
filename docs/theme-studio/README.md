# HLMO TV Theme Studio

[Have a feel for yourself](https://tomin2003.github.io/hlmo-tv/theme-studio/). The interactive studio shows the actual launcher theme styles, icons, dialogs, control hints and synthesized menu sounds inside a widescreen TV preview.

## Run locally

Open `index.html` directly in your browser, or download the file using GitHub’s raw file download button. No server, network connection or ISO is required. Click the preview to use directional keys, Enter and Escape. The sound buttons also audition each cue directly; the browser may require a click to enable audio.

The preview simulates system settings and app launches. It never makes appliance API requests or changes system settings. Changes last only until reloading the page.

## Develop and publish

The checked-in `index.html` is the published standalone Theme Studio. To refresh it from the production launcher after a theme change, run from the repository root:

```sh
python3 docs/theme-studio/build.py docs/theme-studio/index.html --check
```

The generator embeds the launcher CSS, artwork and JavaScript into a single HTML file with a simulated API. Commit the regenerated HTML when ready to publish.

Run the generator with `--check` to validate both embedded scripts using Node.js. The Theme Studio workflow checks the generator on pull requests and publishes the committed `index.html` from main when GitHub Pages uses GitHub Actions. Alternatively, if Pages already deploys from `main` and `/docs`, the same interactive HTML is served directly at `/theme-studio/` without changing the existing Pages setup.

The studio lives outside the appliance image and does not change the ISO build or runtime.
