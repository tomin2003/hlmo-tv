// SPDX-License-Identifier: GPL-3.0-or-later
async function powerMenu(){
    try{await api(endpoint('power','menu'),{})}
    catch(e){message(e.message)}
}
