function initHome({$,S,patch,openSettings,pttDown,pttUp,autosize}){
  const mic=$('#voiceMain'), voice=$('#voiceToggle'), log=$('#log'), latest=$('#latest');
  const say=(ru,en)=>english()?en:ru;
  const title=(el,v)=>{el.title=v;el.setAttribute('aria-label',v)};
  const ptt=()=>S.cfg.mic_mode==='ptt';
  function refresh(){
    const held=$('#btnMic').classList.contains('hold'), name=$('#brandName').textContent;
    const on=ptt()?held&&S.mic:S.mic;
    const label=ptt()?(held&&!S.mic?say('Подключение…','Connecting…'):held?say('Говорите…','Speak now…'):say('Удерживайте F2','Hold F2 to talk')):
      S.micPending?say('Подключение…','Connecting…'):on?say('Выключить микрофон','Mute microphone'):say('Включить микрофон','Turn on microphone');
    mic.querySelector('span').textContent=label;title(mic,label);
    mic.setAttribute('aria-pressed',on);
    voice.setAttribute('aria-pressed',!!S.cfg.voice_enabled);
    title(voice,S.cfg.voice_enabled?say('Выключить озвучку','Mute replies'):say('Включить озвучку','Speak replies'));
    title($('#history'),say('История и память','History and memory'));
    title($('#voicePrefs'),say('Настройки микрофона','Microphone settings'));
    title(latest,say('К последнему сообщению','Jump to latest'));
    const hint=ptt()?say('Можно удерживать и кнопку на экране','You can also hold the button above'):
      S.cfg.wake_mode==='name'?say('Активация по имени «'+name+'»','Wake word · '+name):say('Реагирую на любую речь','Listening mode · any speech');
    $('#voiceHint').textContent=(S.cfg.private||S.cfg.stt_engine==='whisper'?'Whisper':'Google')+'  ·  '+hint;
  }
  function welcome(){
    const root=document.createElement('div');
    root.className='empty welcome';
    const heading=document.createElement('h2');
    heading.textContent=say('Чем помочь?','How can I help?');
    root.append(heading);
    const items=[
      ['M3 12h4l3-8 4 16 3-8h4',say('Проверить компьютер','Check my computer'),say('Сколько свободно памяти','System information')],
      ['M4 5h16v16H4ZM8 3v4m8-4v4M4 10h16M8 14h3',say('Узнать дату','Check the date'),say('Какой день недели завтра?','What day is tomorrow?')],
      ['M12 5a8 8 0 1 1-.01 0M9 2h6m-3 7v5l3 2',say('Поставить таймер','Set a timer'),say('Поставь таймер на 10 минут','Set a timer for 10 minutes')]
    ];
    for(const [path,label,example] of items){
      const btn=document.createElement('button');
      btn.type='button';
      btn.innerHTML='<svg viewBox="0 0 24 24"><path d="'+path+'"/></svg><span></span><svg viewBox="0 0 24 24"><path d="M5 19 18 6M6 6h12v12"/></svg>';
      btn.querySelector('span').textContent=label;btn.title=example;
      btn.onclick=()=>{const input=$('#input');input.setRangeText(example,input.selectionStart,input.selectionEnd,'end');autosize();input.focus();};
      root.append(btn);
    }
    log.append(root);
  }
  $('#history').onclick=()=>openSettings('archive');
  $('#voicePrefs').onclick=()=>openSettings('listen');
  voice.onclick=async()=>{voice.disabled=true;try{await patch({voice_enabled:!S.cfg.voice_enabled})}finally{voice.disabled=false}};
  mic.onclick=()=>{if(!ptt())$('#btnMic').click()};
  mic.onpointerdown=e=>{if(ptt()&&e.button===0){mic.setPointerCapture(e.pointerId);pttDown()}};
  mic.onpointerup=mic.onpointercancel=mic.onlostpointercapture=()=>pttUp();
  mic.onkeydown=e=>{if(ptt()&&[' ','Enter'].includes(e.key)){e.preventDefault();pttDown()}};
  mic.onkeyup=e=>{if([' ','Enter'].includes(e.key))pttUp()};
  mic.onblur=()=>pttUp();
  window.addEventListener('blur',pttUp);
  document.addEventListener('visibilitychange',()=>{if(document.hidden)pttUp()});
  window.addEventListener('keydown',e=>{
    if(!$('#overlay').hidden||!$('#confirmBox').hidden||e.repeat)return;
    if(e.key==='Escape'&&S.busy){e.preventDefault();$('#btnStop').click()}
    if(e.ctrlKey&&e.code==='KeyM'&&!ptt()){e.preventDefault();mic.click()}
  });
  latest.onclick=()=>{log.scrollTop=log.scrollHeight};
  const check=()=>{latest.hidden=log.scrollHeight-log.clientHeight-log.scrollTop<110};
  log.addEventListener('scroll',check,{passive:true});
  new MutationObserver(check).observe(log,{childList:true,subtree:true});
  return {welcome,refresh};
}