window.workspace = function({S, api, ui, $, esc, md, sel, sw, rng, render, loadTab, patch, clearView}) {
  $('#tabContent').addEventListener('keydown',e=>{
    const action={query:'search',newFact:'save'}[e.target.id];
    if (action && e.key==='Enter' && !e.isComposing){e.preventDefault();$('[data-work='+action+']').click();}
  });
  const btn = (action,label) => '<button class="btn ghost sm" data-work="'+action+'">'+label+'</button>';
  const field = (name,control) => '<div class="field"><label>'+name+'</label>'+control+'</div>';
  const section = (name,content) => '<div class="sec"><h4>'+name+'</h4>'+content+'</div>';
  const status = {success:'Выполнено',failed:'Ошибка',partial:'Частично',cancelled:'Отменено'};
  const localTime = date => new Date(date.replace(' ','T')+'Z').toLocaleString(english()?'en-US':'ru-RU');
  const yes = v => v ? 'Да' : 'Нет';
  const pick = (key,opts) => sel(key,S.cfg[key],opts);
  async function load() {
    if (S.tab==='archive') S.archive=await api.archive(S.query||'');
    if (S.tab==='health') S.health=await api.diagnostics();
    if (S.tab==='setup') {
      [S.health,S.mics,S.pers]=await Promise.all([api.diagnostics(),api.mics(),api.personas_state()]);
    }
  }
  function setup(c) {
    const models=new Set([...S.health.models,c.model].filter(Boolean));
    return section('Первый запуск', '<p class="hint">Эти параметры можно изменить в любое время. Если список моделей пуст, откройте раздел «Модель» и скачайте модель.</p>'+
      menuLanguageField()+
      field('Язык ответов и распознавания','<div class="language-actions">'+btn('ru','Оба на русском')+btn('en','Оба на английском')+'</div>')+
      field('Модель Ollama',pick('model',[['','Не выбрана'],...[...models].map(m=>[m,m])]))+
      field('Микрофон',sel('mic_device',c.mic_device??'',[['','Системный'],...S.mics.map(m=>[m.id,m.name])],'micid'))+
      field('Распознавание',pick('stt_engine',[['whisper','Whisper · локально'],['google','Google · аудио в облаке']]))+
      field('Активация',pick('wake_mode',[['name','По имени · локально'],['off','На любую речь']]))+
      field('Персонаж','<select id="personaChoice">'+S.pers.list.map(p=>'<option value="'+esc(p.id)+'" '+(p.id===c.persona?'selected':'')+'>'+esc(p.name)+'</option>').join('')+'</select>')+
      field('Приватный режим',sw('private',c.private))+
      '<p class="hint">В приватном режиме история и новые факты не сохраняются, речь обрабатывает Whisper. Облачная языковая модель и интернет-функции могут передавать текст.</p><br>'+btn('done','Завершить настройку'))+
      section('Рабочий стол',field('Значок в трее',sw('tray',c.tray))+
      field('Вызов окна · например &lt;ctrl&gt;+&lt;alt&gt;+a','<input class="in" data-cfg="hotkey" value="'+esc(c.hotkey)+'">'));
  }
  function health(c) {
    const d=S.health;
    const rows=[['Ollama',d.ollama?'Доступна':'Нет подключения'],['Установленные модели',d.models.join(', ')||'Нет'],['Piper',yes(d.piper)],
      ['Whisper '+d.whisper+' · ≈ '+d.size+' МБ',d.loading?'Загружается':d.loaded?'В памяти':d.cached?'На диске':'Нужно скачать'],
      ['Микрофон',d.microphone?'Активен':'Выключен'],['Распознавание',d.engine],['Уровень / шум / порог речи',d.level+' / '+d.noise+' / '+d.threshold],['Последняя фраза',d.latency+' с'],
      ['Свободно памяти',d.ram+' ГБ'],['Процессы ассистента',d.processes.assistant+' МБ'],['WebView2',d.processes.webview+' МБ'],['Ollama (вся система)',d.processes.ollama+' МБ'],['Данные',d.path],...Object.entries(d.timings).map(([k,v])=>[k,Math.round(v*1000)+' мс'])];
    return section('Состояние системы','<div class="data-actions">'+btn('reload','Обновить')+'<button class="btn ghost sm" data-pref="free">Освободить память</button>'+btn('install','Загрузить Whisper')+btn('tune','Замерить отклик и настроить контекст')+'</div>'+
      rows.map(([k,v])=>'<div class="data-row"><span>'+esc(k)+'</span><small>'+esc(v)+'</small></div>').join('')+esc(d.issues.join('\n')))+
      section('Речь',field('Пауза между фразами, мс',rng('pause_ms',c.pause_ms,240,1800,30))+field('Краткая озвучка',sw('short_speech',c.short_speech))+
      '<label>Произношение · одно правило на строку</label><textarea class="in" id="lexicon" placeholder="VS Code = ви эс код">'+esc(Object.entries(c.pronunciation).map(p=>p.join(' = ')).join('\n'))+'</textarea>'+btn('lexicon','Сохранить словарь'));
  }
  function archive(c) {
    const a=S.archive;
    return section('Память',field('Приватный режим',sw('private',c.private))+
      a.facts.map((f,i)=>'<div class="data-row"><input class="in" data-fact="'+i+'" value="'+esc(f.text)+'"><small>'+(f.kind==='preference'?'Предпочтение':'Факт')+'</small>'+btn('pin'+i,f.pinned?'Открепить':'Закрепить')+btn('remove'+i,'Удалить')+'</div>').join('')+
      '<div class="data-row"><input id="newFact" class="in" placeholder="Новый факт">'+btn('save','Сохранить')+'</div>')+
      section('История','<div class="data-row"><input id="query" type="search" class="in" placeholder="Поиск по словам" value="'+esc(S.query||'')+'">'+btn('search','Найти')+'</div>'+
      '<div class="data-actions">'+btn('history','Удалить историю')+btn('memory','Очистить память')+btn('logs','Очистить журналы')+'</div><p class="hint">Очистка относится к активному профилю. Исходные файлы до переноса и резервные копии остаются на диске.</p>'+
      '<div id="archiveList">'+(!a.history.length?'<p class="hint">'+(S.query?'Совпадений нет':'Здесь появятся сохранённые сообщения')+'</p>':'')+a.history.slice().reverse().map(m=>'<div class="archive-msg"><small data-role="'+(m.role==='user'?'user':'assistant')+'">'+tr(m.role==='user'?'Вы':'Ассистент')+'</small><div class="md">'+(m.role==='user'?esc(m.content).replaceAll('\\n','<br>'):md(m.content))+'</div></div>').join('')+'</div>')+
      section('Последние задачи',a.tasks.map(([date,state,time,msg])=>'<div class="data-row"><small>'+esc(localTime(date))+' · '+esc(tr(status[state]||state))+' · '+time.toFixed(2)+' '+tr('с')+'</small><span>'+esc(msg)+'</span></div>').join(''));
  }
  $('#tabContent').addEventListener('click',async e=>{
    const k=e.target.dataset.work;
    if(!k)return;
    if(k==='ru'||k==='en'){
      await patch({language:k,stt_language:k});
      ui.toast('Языки обновлены','ok');
      markLanguages();
      return;
    }
    if(k==='done') {
      if($('#personaChoice').value!==S.cfg.persona)await api.select_persona($('#personaChoice').value);
      await patch({setup_done:true});$('#overlay').hidden=true;return;
    }
    if(k==='install'){await api.install_whisper();setTimeout(()=>{if(S.tab==='health')loadTab();},1200);}
    if(k==='tune'){
      ui.toast('Проверяю выбранную локальную модель. Это может занять несколько минут.','info');
      e.target.disabled=true;
      try {
        const r=await api.benchmark_model();
        ui.toast(r.message,r.ok?'ok':'error');
        S.cfg=await api.get_config();
      } finally {e.target.disabled=false;}
    }
    if(k==='lexicon'){
      const entries=$('#lexicon').value.split('\n').filter(v=>v.includes('=')).map(s=>s.split('=').map(v=>v.trim())).filter(([a,b])=>a&&b);
      await patch({pronunciation:Object.fromEntries(entries)});
    }
    if(k==='search')S.query=$('#query').value.trim();
    if(['memory','history','logs'].includes(k)){
      if(!confirm(e.target.textContent+'?'))return;
      await api.clear_data(k);if(k==='history')clearView();
    }
    if(k==='save'||/^(pin|remove)/.test(k)){
      if(S.cfg.private)return ui.toast('В приватном режиме изменения памяти отключены','info');
      const facts=S.archive.facts;
      document.querySelectorAll('[data-fact]').forEach(el=>facts[+el.dataset.fact].text=el.value);
      if(k.startsWith('pin')){const f=facts[+k.slice(3)];f.pinned=!f.pinned;}
      if(k.startsWith('remove'))facts.splice(+k.slice(6),1);
      if($('#newFact').value.trim())facts.push({text:$('#newFact').value});
      await api.set_memory(facts.reverse());
    }
    await loadTab();
  });
  $('#mini').onclick=async()=>{
    const on=document.body.classList.toggle('mini');
    $('#mini').textContent=tr(on?'Развернуть':'Мини');
    await api.compact(on);
  };
  $('#tray').onclick=()=>api.to_tray();
  document.body.insertAdjacentHTML('beforeend','<div class="mini-controls">'+btn('mic','Микрофон')+btn('stop','Стоп')+'</div>');
  const mic=$('[data-work=mic]');
  mic.onclick=()=>$('#btnMic').click();
  mic.onpointerdown=()=>$('#btnMic').dispatchEvent(new Event('pointerdown'));
  mic.onpointerup=mic.onpointerleave=()=>$('#btnMic').dispatchEvent(new Event('pointerup'));
  $('[data-work=stop]').onclick=()=>$('#btnStop').click();
  function markLanguages(){
    for(const key of ['ru','en'])document.querySelector('[data-work='+key+']')?.setAttribute('aria-pressed',String(S.cfg.language===key && S.cfg.stt_language===key));
  }
  return {load,setup,archive,health,markLanguages};
};
