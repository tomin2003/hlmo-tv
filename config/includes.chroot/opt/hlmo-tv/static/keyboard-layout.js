// SPDX-License-Identifier: GPL-3.0-or-later
const lower=['1234567890','qwertyuiop','asdfghjkl;','zxcvbnm,./','-=[]\\\`\''];
const upper=['!@#$%^&*()','QWERTYUIOP','ASDFGHJKL:','ZXCVBNM<>?','_+{}|~"'];

function drawKeyboardKeys(grid, shifted, create){
    grid.replaceChildren();
    return (shifted?upper:lower).map(line=>Array.from(line,ch=>create(grid,ch)));
}
