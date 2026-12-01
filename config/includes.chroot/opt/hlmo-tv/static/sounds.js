// SPDX-License-Identifier: GPL-3.0-or-later
const uiSounds = {};
for (const name of ["move","select","back"]) {
    uiSounds[name] = new Audio("/static/sounds/" + name + ".wav");
    uiSounds[name].preload = "auto";
}
function playUISound(name) {
    const sound = uiSounds[name];
    sound.currentTime = 0;
    sound.play().catch(() => {});
}
document.addEventListener("keydown", e => {
    if (["ArrowLeft","ArrowRight","ArrowUp","ArrowDown"].includes(e.key)) playUISound("move");
    else if (e.key === "Escape") playUISound("back");
});
document.addEventListener("click", e => {
    if (e.target.closest("button")) playUISound("select");
}, true);
