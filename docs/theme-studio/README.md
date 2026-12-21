# HLMO TV Theme Studio

[Have a feel for yourself](https://tomin2003.github.io/hlmo-tv/theme-studio/). The interactive studio shows the actual launcher theme styles, icons, dialogs, control hints and synthesized menu sounds inside a widescreen TV preview.

## Run locally

From the repository root, with Python 3 installed:

```sh
python3 docs/theme-studio/build.py /tmp/hlmo-theme-studio.html
```

Open the generated HTML file in a browser. No server, network connection or ISO is required. Click the preview to use directional keys, Enter and Escape. The sound buttons also audition each cue directly; the browser may require a click to enable audio.

The preview simulates system settings and app launches. It never makes appliance API requests or changes system settings. Changes last only until reloading the page.

## Develop and publish

Edit the production launcher files in `config/includes.chroot/opt/hlmo-tv/static/`, then regenerate the preview. The build embeds their CSS, artwork and JavaScript into a single HTML file with a simulated API. There are no separate copies of the sound banks or theme styles to maintain.

Run the generator with `--check` to validate both embedded scripts using Node.js. The Theme Studio workflow checks builds on pull requests and deploys a static site from main when GitHub Pages is configured to use GitHub Actions. In repository Settings → Pages, select GitHub Actions as the build and deployment source if it is not already enabled. This preview is public when Pages is enabled.

The studio lives outside the appliance image and does not change the ISO build or runtime.
