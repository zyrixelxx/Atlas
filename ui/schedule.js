/* Local wall clock. Calendar days never pass through a UTC conversion. */
window.schedulePanel = ({$, S, api, ui, esc, timersHtml, jobsHtml, DAYN}) => {
  const pad = n => String(n).padStart(2,'0');
  const iso = d => [d.getFullYear(),pad(d.getMonth()+1),pad(d.getDate())].join('-');
  const clock = d => pad(d.getHours())+':'+pad(d.getMinutes());
  const time = value => {
    const m = /^(\d{1,2})[:. ]?(\d{2})$/.exec(value.trim());
    return m && +m[1]<24 && +m[2]<60 ? pad(m[1])+':'+m[2] : '';
  };
  const presets = {all:[0,1,2,3,4,5,6],work:[0,1,2,3,4],weekend:[5,6]};
  const box = $('#tabContent');
  const buttons = (key,pairs) => pairs.map(([v,label])=>`<button type="button" class="sched-choice" data-${key}="${v}">${label}</button>`).join('');
  const timeField = (id,value,label) => `<div class="time-box">
    <input type="text" inputmode="numeric" id="${id}" value="${value}" maxlength="5" aria-label="${label}" placeholder="ЧЧ:ММ" autocomplete="off">
    <button type="button" data-clock="${id}" aria-label="Выбрать время" aria-haspopup="dialog" title="Выбрать время"><svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 6v6l4 2"/></svg></button>
    </div>`;

  function render() {
    const next = new Date(Date.now()+3600000);
    const cmds = S.sched.cmds.map(c=>`<option value="${esc(c.id)}">${esc(c.name)}</option>`).join('');
    return `<div class="schedule">
      <section class="sec">
        <h4>Таймеры и напоминания</h4>
        <div id="timerBox">${timersHtml()}</div>
        <form class="sched-line" data-form="timer">
          <label class="minutes"><input type="number" id="tmMin" min="1" max="10080" value="10" required aria-label="Длительность в минутах"> мин</label>
          <input type="text" id="tmLbl" placeholder="Название таймера" aria-label="Название таймера">
          <button class="btn sm" data-act="tadd">Запустить</button>
        </form>
        <form data-form="reminder">
          <div class="sched-line"><input id="rmDate" type="date" min="${iso(new Date())}" value="${iso(next)}" aria-label="Дата напоминания" required>
          ${timeField('rmTime',clock(next),'Время напоминания')}
          <input type="text" id="rmTxt" placeholder="О чём напомнить?" aria-label="Текст напоминания">
          <button class="btn sm" data-act="radd">Напомнить</button></div>
          <div class="sched-line quick">${buttons('quick',[['today','Сегодня'],['tomorrow','Завтра'],[15,'Через 15 мин'],[30,'Через 30 мин'],[60,'Через час']])}</div>
        </form>
      </section>
      <section class="sec"><h4>Расписание</h4><div id="jobBox">${jobsHtml()}</div></section>
      <section class="sec"><h4 id="jobHeading">Новая задача</h4>
        <form id="jobForm" data-form="job">
          <div class="sched-line"><input type="text" id="jName" maxlength="60" placeholder="Название задачи" aria-label="Название задачи">
          ${timeField('jTime','09:00','Время задачи')}</div>
          <div class="sched-line repeats"><div class="days">${DAYN.map((n,i)=>`<label><input type="checkbox" class="jday" value="${i}" ${i<5?'checked':''}><span>${n}</span></label>`).join('')}</div>
          ${buttons('preset',[['all','Каждый день'],['work','Будни'],['weekend','Выходные']])}</div>
          <div class="sched-line"><select id="jCmd" aria-label="Действие задачи"><option value="">Выполнить фразу</option><option value=":say">Произнести вслух</option>${cmds}</select>
          <input type="text" id="jPhrase" placeholder="Например, какая сегодня погода" aria-label="Фраза для задачи"></div>
          <div class="sched-line"><span id="schedulePreview" class="hint" aria-live="polite"></span>
          <button type="button" id="jReset" class="btn sm ghost" hidden>Отмена</button>
          <button class="btn sm" data-act="jadd">Добавить задачу</button></div>
        </form>
      </section>
    </div>`;
  }
  const days = () => Array.from(box.querySelectorAll('.jday:checked'),el=>+el.value);
  const setDays = list => box.querySelectorAll('.jday').forEach(c=>c.checked=list.includes(+c.value));
  function update() {
    if (!$('#jobForm')) return;
    const selected=days(), key=Object.keys(presets).find(k=>presets[k].join()===selected.join());
    box.querySelectorAll('[data-preset]').forEach(el=>el.setAttribute('aria-pressed',el.dataset.preset===key));
    const cmd=$('#jCmd').value;
    $('#jPhrase').hidden=!!cmd && cmd!==':say';
    $('#jPhrase').placeholder=tr(cmd===':say'?'Текст для озвучивания':'Например, какая сегодня погода');
    const repeat={all:'Каждый день',work:'По будням',weekend:'По выходным'}[key] || selected.map(i=>DAYN[i]).join(', ');
    const at=time($('#jTime').value);
    $('#schedulePreview').textContent= !repeat?tr('Выберите дни недели'):!at?tr('Введите время в формате ЧЧ:ММ'):repeat.split(', ').map(tr).join(', ')+(english()?' at ':' в ')+at;
    const day=new Date();
    $('#rmDate').min=iso(day);
    const today=iso(day);
    day.setDate(day.getDate()+1);
    box.querySelectorAll('[data-quick]').forEach(el=>el.setAttribute('aria-pressed',({today,tomorrow:iso(day)})[el.dataset.quick]===$('#rmDate').value));
  }
  const picker=document.createElement('div');
  picker.className='time-picker'; picker.setAttribute('popover','auto');
  picker.setAttribute('role','dialog'); picker.setAttribute('aria-label','Выбор времени');
  document.body.append(picker);
  let active, hour, minute;
  const paint = () => {
    picker.querySelectorAll('[data-hour],[data-minute]').forEach(el=>{
      const h=el.dataset.hour;
      el.setAttribute('aria-pressed',h!==undefined?+h===hour:+el.dataset.minute===minute);
    });
    picker.querySelector('output').textContent=pad(hour)+':'+pad(minute);
  };
  function open(id){
    active=$('#'+id);
    [hour,minute]=(time(active.value)||'09:00').split(':').map(Number);
    const values=(n,k)=>Array.from({length:n},(_,i)=>[i*k,pad(i*k)]);
    picker.innerHTML=`<div class="time-head"><output></output><button class="btn sm" type="button" data-apply>Готово</button></div>
      <div class="time-caption">Часы</div><div class="clock-grid">${buttons('hour',values(24,1))}</div>
      <div class="time-caption">Минуты</div><div class="clock-grid">${buttons('minute',values(12,5))}</div>
      <div class="fine-time"><button data-shift="-1" type="button" aria-label="Минус минута">−1 мин</button><button data-shift="1" type="button" aria-label="Плюс минута">+1 мин</button></div>`;
    paint();
    translatePanel(picker); picker.showPopover();
    const r=active.parentNode.getBoundingClientRect();
    picker.style.left=Math.max(8,Math.min(r.left>innerWidth/2?r.right-picker.offsetWidth:r.left,innerWidth-picker.offsetWidth-8))+'px';
    const top = r.bottom+6+picker.offsetHeight<=innerHeight-8 ? r.bottom+6 : r.top-picker.offsetHeight-6;
    picker.style.top=Math.max(8,top)+'px';
    picker.querySelector('[aria-pressed=true]').focus({preventScroll:true});
  }
  picker.onclick=e=>{
    const b=e.target.closest('button');
    if (!b) return;
    if ('hour' in b.dataset) hour=+b.dataset.hour;
    if ('minute' in b.dataset) minute=+b.dataset.minute;
    if ('shift' in b.dataset) {
      const n=(hour*60+minute+Number(b.dataset.shift)+1440)%1440;
      hour=Math.floor(n/60);minute=n%60;
    }
    paint();
    if ('apply' in b.dataset){
      active.value=pad(hour)+':'+pad(minute);
      picker.hidePopover();active.focus();update();
    }
  };
  picker.addEventListener('keydown',e=>{
    if(e.key==='Enter' && e.target===picker) picker.querySelector('[data-apply]').click();
  });
  window.addEventListener('resize',()=>picker.hidePopover());
  $('.tab-body').addEventListener('scroll',()=>picker.hidePopover());
  box.addEventListener('input',e=>{
    if(e.target.closest('.schedule'))update();
  });
  box.addEventListener('focusout',e=>{
    if(e.target.closest('.time-box') && e.target.matches('input') && time(e.target.value)) e.target.value=time(e.target.value);
  });
  box.addEventListener('keydown',e=>{
    const t=e.target;
    if(!t.matches('.time-box input'))return;
    if (e.key==='ArrowDown'&&e.altKey){e.preventDefault();open(t.id);return;}
    if(!['ArrowUp','ArrowDown'].includes(e.key))return;
    e.preventDefault();
    const pos=t.selectionStart, hours=pos<3;
    const [h,m]=(time(t.value)||'00:00').split(':').map(Number);
    const n=(h*60+m+(hours?60:e.shiftKey?5:1)*(e.key==='ArrowUp'?1:-1)+1440)%1440;
    t.value=pad(Math.floor(n/60))+':'+pad(n%60);
    t.setSelectionRange(hours?0:3,hours?2:5);update();
  });
  function edit(job){
    const f=$('#jobForm');
    f.reset();
    f.dataset.jobId=job?.id||'';
    $('#jName').value=job?.name||'';
    $('#jTime').value=job?.time||'09:00';
    $('#jCmd').value=job?.cmd||(job?.say?':say':'');
    $('#jPhrase').value=job?.say||job?.phrase||'';
    setDays(job?.days||presets.work);
    $('#jobHeading').textContent=tr(job?'Изменить задачу':'Новая задача');
    $('#jReset').hidden=!job;
    $('[data-act=jadd]').textContent=tr(job?'Сохранить':'Добавить задачу');
    update();
    if (job) $('#jName').focus();
  }
  function refresh(r){
    if (r?.error) {ui.toast(r.error,'error');return false;}
    if (!r?.timers)return false;
    S.sched=r;
    if ($('#timerBox')) $('#timerBox').innerHTML=timersHtml();
    if ($('#jobBox')) $('#jobBox').innerHTML=jobsHtml();
    translatePanel(box);
    return true;
  }
  box.addEventListener('click',e=>{
    const b=e.target.closest('button');
    if(!b || !b.closest('.schedule'))return;
    const {quick,preset,clock:target,edit:id}=b.dataset;
    if(target)return open(target);
    if(id)return edit(S.sched.jobs.find(j=>j.id===id));
    if(b.id==='jReset')return edit(null);
    if(preset)setDays(presets[preset]);
    if(quick){
      let d=new Date();
      if(quick==='tomorrow')d.setDate(d.getDate()+1);
      if(Number(quick)){
        d=new Date(Math.floor(Date.now()/60000)*60000+Number(quick)*60000);
        $('#rmTime').value=clock(d);
      }
      $('#rmDate').value=iso(d);
    }
    update();
  });
  box.addEventListener('submit',async e=>{
    const f=e.target,kind=f.dataset.form;
    if(!kind)return;
    e.preventDefault();
    const b=f.querySelector('button[data-act]');
    if(b.disabled)return;
    const input=f.querySelector('.time-box input');
    if(input && !time(input.value)){input.focus();return ui.toast('Укажите время от 00:00 до 23:59','error');}
    b.disabled=true;
    try{
      if(kind==='timer'){
        if(refresh(await api.add_timer_ui(+$('#tmMin').value*60,$('#tmLbl').value.trim()))){
          $('#tmLbl').value='';ui.toast('Таймер запущен','ok');
        }
      }else if(kind==='reminder'){
        const at=$('#rmDate').value+'T'+time(input.value);
        if(refresh(await api.add_reminder_ui(at,$('#rmTxt').value.trim()))){
          $('#rmTxt').value='';ui.toast('Напоминание добавлено','ok');
        }
      }else{
        const old=S.sched.jobs.find(j=>j.id===f.dataset.jobId);
        if(f.dataset.jobId && !old)return ui.toast('Эта задача уже удалена','error');
        const action=$('#jCmd').value, phrase=$('#jPhrase').value.trim();
        const job={id:old?.id,name:$('#jName').value.trim()||tr('Задача'),time:time(input.value),days:days(),enabled:old?.enabled??true,
          cmd:action===':say'?'':action,say:action===':say'?phrase:'',phrase:action?'':phrase};
        if(refresh(await api.save_job(job))){
          if($('#jobForm')===f)edit(null);
          ui.toast(old?'Изменения сохранены':'Задача добавлена','ok');
        }
      }
    } catch(err){ui.toast('Ошибка сохранения. '+err,'error');}
    finally{b.disabled=false;}
  });
  return {render,update,refresh,edit};
};
