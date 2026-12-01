// SPDX-License-Identifier: GPL-3.0-or-later
function schedulePicker(time,date,save){
    const now=new Date();
    let [hour,minute]=time.split(':').map(Number);
    let [year,month,day]=date?date.split('-').map(Number):[now.getFullYear(),now.getMonth()+1,now.getDate()];
    let once=Boolean(date);
    openPrompt('schedule','Update schedule');
    const pad=n=>String(n).padStart(2,'0');
    const mode=button(prompt,'',()=>{once=!once;paint()});
    const grid=el('div',undefined,prompt,'schedule-wheels');
    const values=[year,month,day,hour,minute];
    const labels=['Year','Month','Day','Hour','Minute'];
    const fields=[];
    function limits(i){
        return [[1970,9999],[1,12],[1,new Date(values[0],values[1],0).getDate()],[0,23],[0,59]][i];
    }
    function step(i,delta){
        const [lo,hi]=limits(i);
        values[i]=lo+(values[i]-lo+delta+hi-lo+1)%(hi-lo+1);
        values[2]=Math.min(values[2],limits(2)[1]);
        paint();
    }
    labels.forEach((name,i)=>{
        const column=el('div',undefined,grid,'schedule-field');
        el('span',name,column);
        const up=button(column,'▴',()=>step(i,1));
        up.setAttribute('aria-label','Increase '+name);
        const value=button(column,'',()=>step(i,1));
        value.setAttribute('role','spinbutton');value.setAttribute('aria-label',name);
        value.onkeydown=e=>{
            if(e.key==='ArrowUp'||e.key==='ArrowDown'){
                e.preventDefault();e.stopPropagation();step(i,e.key==='ArrowUp'?1:-1);
            }else if(e.key==='Enter'){e.preventDefault();focus(fields[i+1]?.value||apply)}
        };
        const down=button(column,'▾',()=>step(i,-1));
        down.setAttribute('aria-label','Decrease '+name);
        fields.push({column,value});
    });
    const actions=dialogActions();
    button(actions,'Cancel',()=>closePrompt());
    const apply=button(actions,'Save',()=>{
        const when=once?[values[0],pad(values[1]),pad(values[2])].join('-'):null;
        const clock=pad(values[3])+':'+pad(values[4]);
        if(once&&new Date(when+'T'+clock)<=new Date()){message('Choose a future date and time');return}
        closePrompt();save(clock,when);
    });
    function paint(){
        mode.textContent=once?'Repeat · Once':'Repeat · Daily';
        fields.forEach(({column,value},i)=>{
            column.hidden=i<3&&!once;
            value.textContent=pad(values[i]);
            value.setAttribute('aria-valuenow',values[i]);
            const [min,max]=limits(i);
            value.setAttribute('aria-valuemin',min);value.setAttribute('aria-valuemax',max);
        });
    }
    paint();focus(fields[3].value);
}
