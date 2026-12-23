// Translate interface labels only. Messages, saved facts and custom commands stay verbatim.
const labels = new Map(`Производительность|Performance
О программе|About
Редактировать|Edit
Повторить ответ|Regenerate
Размышляю…|Thinking…
Освободить память|Free memory
Процессы ассистента|Assistant processes
Ollama (вся система)|Ollama (system-wide)
Включаю микрофон… при первом запуске скачивается модель распознавания речи|Starting the microphone… Speech recognition downloads a model on first use.
Значок в трее недоступен|Tray icon unavailable
Голос готов|Voice ready
Whisper готов к работе.|Whisper is ready.
Модель вернула пустой ответ. Попробуйте переформулировать или выберите другую модель.|The model returned an empty reply. Try rephrasing or selecting another model.
Язык интерфейса|Interface language
Основные|Basics
Быстрый старт|Quick start
Общие|General
Оформление|Appearance
Персонаж|Persona
Возможности|Features
Модель|Model
Команды|Commands
Расписание|Schedule
Источники|Sources
Звук|Audio
Голос|Voice
Распознавание|Recognition
Данные|Data
Память|Memory
Диагностика|Diagnostics
Поиск по настройкам…|Search settings…
Настройки|Settings
Нет результатов|No results
Диалог|Chat
Компактное окно|Compact window
Мини|Mini
В трей|Tray
Скрыть в трей|Hide in tray
Погода|Weather
Очистить диалог|Clear chat
Сообщение|Message
Напишите команду или вопрос…|Type a command or question…
Включить микрофон|Turn microphone on
Выключить микрофон|Turn microphone off
Прикрепить файл|Attach file
Прикрепить файл (можно перетащить в окно)|Attach a file or drop it here
Остановить|Stop
Отправить|Send
Закрыть|Close
ожидаю|idle
слушаю|listening
распознаю|transcribing
думаю|thinking
говорю|speaking
выполняю|working
Первый запуск|Get started
Эти параметры можно изменить в любое время. Если список моделей пуст, откройте раздел «Модель» и скачайте модель.|You can change these settings anytime. If the list is empty, download a model in Model.
Модель Ollama|Ollama model
Не выбрана|Not selected
Микрофон|Microphone
Системный|System default
Whisper · локально|Whisper · local
Google · аудио в облаке|Google · cloud audio
Активация|Activation
По имени · локально|Wake word · local
На любую речь|Any speech
Приватный режим|Private mode
В приватном режиме история и новые факты не сохраняются, речь обрабатывает Whisper. Облачная языковая модель и интернет-функции могут передавать текст.|Private mode skips history and memory saves and uses Whisper. Cloud models and online tools may still send text.
Завершить настройку|Finish setup
Рабочий стол|Desktop
Значок в трее|Tray icon
Вызов окна · например <ctrl>+<alt>+a|Show window · e.g. <ctrl>+<alt>+a
Таймеры и напоминания|Timers and reminders
Активных таймеров нет. Скажите «поставь таймер на 10 минут» или «напомни через час позвонить маме».|No active timers. Start one below.
Расписание пустое. Добавьте задачу ниже или скажите «каждый день в 9 утра открывай почту».|No scheduled tasks. Add one below.
Название таймера|Timer name
мин|min
Напомнить|Remind me
О чём напомнить?|Reminder text
Сегодня|Today
Завтра|Tomorrow
Через 15 мин|In 15 min
Через 30 мин|In 30 min
Через час|In an hour
Новая задача|New task
Название задачи|Task name
Каждый день|Every day
Будни|Weekdays
Выходные|Weekends
По будням|Weekdays
По выходным|Weekends
Пн|Mon
Вт|Tue
Ср|Wed
Чт|Thu
Пт|Fri
Сб|Sat
Вс|Sun
Выполнить фразу|Run command
Произнести вслух|Speak text
Например, какая сегодня погода|e.g. What is the weather today?
Текст для озвучивания|Text to speak
Добавить задачу|Add task
ЧЧ:ММ|HH:MM
Готово|Done
Часы|Hours
Минуты|Minutes
−1 мин|−1 min
+1 мин|+1 min
Выбрать время|Pick time
Новый факт|New fact
Закрепить|Pin
Открепить|Unpin
Предпочтение|Preference
Факт|Fact
История|History
Поиск по словам|Search history
Найти|Search
Удалить историю|Delete history
Очистить память|Clear memory
Очистить журналы|Clear logs
Очистка относится к активному профилю. Исходные файлы до переноса и резервные копии остаются на диске.|Only the active profile is cleared. Original files and backups remain on disk.
Совпадений нет|No matches
Здесь появятся сохранённые сообщения|Saved messages appear here
Последние задачи|Recent tasks
Состояние системы|System status
Обновить|Refresh
Загрузить Whisper|Download Whisper
Замерить отклик и настроить контекст|Benchmark and tune context
Речь|Speech
Пауза между фразами, мс|Speech pause, ms
Краткая озвучка|Short spoken replies
Произношение · одно правило на строку|Pronunciation · one rule per line
Сохранить словарь|Save dictionary
Русский|Russian
Автоопределение|Auto detect
Опасные команды (удаление, форматирование, выключение) спрашиваются всегда|Deletion, formatting and shutdown always require confirmation.
Файл apps.json: название → путь к программе. Тогда «открой название» запустит её.|Map names to application paths in apps.json.
Копировать|Copy
Вы|You
Ассистент|Assistant
бред|Nonsense
врёт|Inaccurate
не так|Incorrect
Размышляю…|Thinking…
Отмена|Cancel
Выбрать|Select
✕|✕
Скачать|Download
Подобрать и поставить|Choose and install
↻|↻
Запустить|Start
Память|Memory
Только видеопамять|VRAM only
Где считать|Compute device
Оперативной памяти выделить, ГБ|RAM allocation, GB
Видеопамять вручную|Set VRAM manually
Объём видеопамяти, ГБ|VRAM, GB
Модели|Models
Дополнительно|Advanced
Контекст|Context
Креативность|Creativity
Длина ответа|Response length
Показывать размышления|Show reasoning
Проверить|Test
Сохранить|Save
Мозг ассистента|Model routing
Режим|Mode
Быстрая|Fast model
Передавать умной при ошибках быстрой|Escalate fast model errors to main model
API-ключи|API keys
Адрес «другого» провайдера|Custom provider URL
Интернет и файлы|Internet and files
Поисковик|Search engine
Адрес SearXNG|SearXNG URL
Подтверждения для файлов|File confirmations
Шагов на одну задачу|Steps per task
Локальные модели|Local models
Показать|Show
Озвучивать ответы|Read replies aloud
Голос|Voice
Движок|Engine
Установить Piper (~20 МБ)|Install Piper (about 20 MB)
Звучание|Sound
Скорость|Speed
Тембр, полутоны|Pitch, semitones
Эффект голоса|Voice effect
Громкость голоса|Voice volume
Читать вслух не больше предложений|Max sentences to read aloud
Проверить голос|Test voice
Свой голос Piper|Custom Piper voice
Микрофон|Microphone
Как говорить|Input mode
Когда реагировать|Activation
Звуковые сигналы|Sound effects
Язык распознавания|Recognition language
Движок распознавания|Recognition engine
Модель Whisper|Whisper model
Проверка микрофона|Microphone check
Проверить микрофон|Test microphone
Открыть журнал|Open log
Аватар|Avatar
Форма реактора|Reactor shape
Лицо|Face
Цвет|Color
Свой цвет акцента|Custom accent color
Сбросить|Reset
Основное|General
Язык ответов|Response language
Город для погоды|Weather city
Спрашивать перед командами в консоли|Ask before running console commands
Журнал диалога|Chat log
Записывать диалог|Log conversations
Открыть диалог|Open chat log
Только проблемы|Issues only
Папка logs|Logs folder
Свои приложения|Custom apps
Открыть apps.json|Open apps.json
Кто со мной говорит|Choose a persona
Редактор персонажа|Persona editor
Имя — на него я откликаюсь голосом|Name and wake word
Как обращаться к вам (можно пусто)|How to address you (optional)
Голос при выборе этого персонажа|Voice for this persona
Системный промт — характер и манера речи|System prompt and speaking style
Сбросить к заготовке|Restore default
Удалить персонажа|Delete persona
Дополнительные указания|Additional instructions
↑|↑
↓|↓
Название|Name
Фразы — по одной в строке|Phrases, one per line
Ответ вслух (необязательно)|Spoken reply (optional)
Действия по порядку|Action sequence
＋ Добавить действие|＋ Add action
Условия|Conditions
Спрашивать подтверждение|Ask for confirmation
Только в программе|Only in this app
Или если в заголовке окна есть|Or if the window title contains
Определить окно (через 3 секунды)|Detect window (in 3 seconds)
Проверить действия|Test actions
Стоп|Stop
Изменить|Edit
Быстрые команды|Quick commands
Спрашивать перед опасным|Confirm risky actions
Что значит «включи музыку»|Default music service
Ссылка|URL
Агент: смотреть на экран и управлять мышью|Agent screen access and mouse control
Проверить фразу|Test phrase
Мои команды|My commands
＋ Новая команда|＋ New command
● Записать действия|● Record actions
Добавить примеры сценариев|Add sample workflows
Паки команд|Command packs
▶|▶
Поиск по источникам|Search sources
Новости|News
Редакция Google News|Google News edition
Свои RSS-ленты — по одной в строке: «Название | адрес»|RSS feeds, one per line (name / URL)
Telegram-каналы|Telegram channels
Каналы — по одному в строке: «Как называть | имя_канала»|Channels, one per line (name / handle)
Википедия|Wikipedia
Язык статей|Article language
X (Twitter)|X (Twitter)
Токен сохранён|Token saved
Удалить|Delete
Проверить источник|Test source`.split('\n').map(line=>{const i=line.lastIndexOf('|');return [line.slice(0,i),line.slice(i+1)]}));
for(const [ru,en] of Object.entries(extraLabels))labels.set(ru,en);
const english=()=>document.documentElement.lang==='en';
function translated(s){
  if(labels.has(s))return labels.get(s);
  if(typeof s==='string'&&s.startsWith('Нужен API-ключ:'))return 'Add an API key below for '+s.split(': ')[1].split(' — ')[0]+'.';
  if(typeof s!=='string')return s;
  if(s.endsWith(' — не скачан'))return translated(s.split(" — ")[0].trim())+' — not downloaded';
  return s.replace(/^Скачиваю голос: /,'Downloading voice: ')
    .replace(/^Скачиваю голосовой движок Piper .*$/,'Downloading Piper voice engine (~20 MB)…')
    .replace(/^Модель (.+) скачана$/,'Downloaded $1')
    .replace(/^Микрофон не запустился: /,'Microphone startup failed: ')
    .replace(/^Whisper недоступен\. /,'Whisper is unavailable. ')
    .replace(/^Открыть папку данных$/,'Open data folder')
    .replace(/ГБ/g,'GB').replace(/МБ/g,'MB').replace(/свободно/g,'free')
    .replace(/доступно модели/g,'available to model').replace(/Определено/g,'Detected')
    .replace(/(\d) мс$/,'$1 ms').replace(/(\d) с$/,'$1 s');
}
const tr=s=>english()?translated(s):s;
const originals=new WeakMap();
function translatePanel(root){
  for(const el of root.querySelectorAll('a,.hint b,.test-res,.test-res i,.rec-banner b,.rec-banner>div,.kl,.banner b,.avopt span,.theme span,.card b,.card span,.hw b,.hw span,.hw-rec,.mrow .meta,.sec .field>div>span,select[data-vm] option,.sec>p,.sec>div>label,small,.pt b,.pt span,.sec option,.badge,.banner,.meta,.sz,.pack-head b,.data-row>span,.time-caption,.time-picker button,#confirmTitle,#confirmWarn,.theme-name,.tile,.av-card span,button,.group,label,h4,summary,.hint,.time-caption,.days span,.chat-head>span,#stateText,.data-row>small,select[data-cfg] option,#jCmd option:nth-child(-n+2),[placeholder],[aria-label],[title]')){
    if(el.hasAttribute('data-menu-lang'))continue;
    if((el.closest('.md,#log,#attachRow,.archive-msg,#jCmd option:nth-child(n+3),[data-fact]')&&!el.matches('.cp,.mk,.marks,summary,.again,.edit'))||el.matches('.data-row>span:last-child'))continue;
    if(!el.matches('textarea,input,select'))for(const node of el.childNodes){
      if(node.nodeType!==3)continue;
      const text=node.data.trim();
      if(translated(text)!==text) originals.set(node,text);
      const key=originals.get(node);
      if(key && (text===key||text===translated(key)) && text!==tr(key))node.data=node.data.replace(text,()=>tr(key));
    }
    for(const name of ['placeholder','aria-label','title']){
      const attr=el.getAttributeNode(name);
      if(!attr)continue;
      if(labels.has(attr.value))originals.set(attr,attr.value);
      const key=originals.get(attr);
      if(key && (attr.value===key||attr.value===labels.get(key)))attr.value=tr(key);
    }
  }
}
function menuLanguageField(){
  return '<div class="field"><label id="menuLanguageLabel">Язык интерфейса<small>Меню и кнопки. Язык ответов и микрофона выбирается отдельно.</small></label>'+
    '<div class="language-actions" role="group" aria-labelledby="menuLanguageLabel">'+
    ['ru','en'].map(code=>'<button type="button" class="btn ghost sm" data-menu-lang="'+code+'" aria-pressed="'+(document.documentElement.lang===code)+'">'+(code==='ru'?'Русский':'English')+'</button>').join('')+'</div></div>';
}
function setLocale(lang){
  document.documentElement.lang=lang==='en'?'en':'ru';
  document.querySelector('#uiLanguage').value=document.documentElement.lang;
  document.querySelectorAll('[data-menu-lang]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.menuLang===document.documentElement.lang)));
  translatePanel(document.body);
  document.querySelectorAll('.archive-msg [data-role]').forEach(el=>{
    el.textContent=tr(el.dataset.role==='user'?'Вы':'Ассистент');
  });
  document.querySelectorAll('#log .cp').forEach(el=>{
    if(['Copy','Копировать'].includes(el.textContent))el.textContent=tr('Копировать');
  });
}
const topics={
  performance:'fps memory preload eco whisper piper ollama память экономия предзагрузка выгрузка кадры',
  about:'version export import folder версия экспорт импорт папка данные',
  setup:'tray hotkey shortcut startup трей клавиши запуск',
  me:'language interface menu english русский английский интерфейса меню response city weather log apps язык ответ город погода журнал приложения',
  look:'text size chat размер текста чат color accent avatar цвет аватар акцент',persona:'name prompt имя характер промт',
  model:'ollama api key cloud context ram gpu ключ нейросеть облако контекст память',
  cmd:'record actions music запись действия музыка',sched:'time timer reminder время таймер напоминание',
  src:'rss news telegram wikipedia новости каналы',voice:'piper speed pitch volume скорость громкость тембр озвучка',
  listen:'whisper google microphone wake language микрофон слух активация язык',
  archive:'facts privacy private history факты приватный история',health:'whisper pronunciation pause произношение пауза ресурсы'
};
function filterSettings(){
  const q=document.querySelector('#setSearch').value.trim().toLowerCase(), results=document.querySelector('#searchResults');
  results.replaceChildren();
  results.hidden=!q;
  document.querySelector('#tabContent').hidden=!!q;
  if(!q)return;
  for(const b of document.querySelectorAll('[data-tab]')){
    const title=b.textContent, key=originals.get(b.lastChild)||title;
    const words=[key,labels.get(key),topics[b.dataset.tab]].join(' ').toLowerCase();
    if(!q.split(/\s+/).every(w=>words.includes(w)))continue;
    const row=document.createElement('button');
    row.className='btn ghost';
    row.textContent=title+' →';
    const hint=document.createElement('small');
    const wordsForLanguage=topics[b.dataset.tab].split(' ').filter(w=>english()?/^[a-z]/i.test(w):/^[а-я]/i.test(w));
    hint.textContent=wordsForLanguage.slice(0,5).join(' · ');
    row.append(hint);
    row.onclick=()=>{b.click();filterSettings()};
    results.append(row);
  }
  if(!results.children.length)results.textContent=tr('Нет результатов');
}
document.querySelector('#setSearch').addEventListener('input',filterSettings);

const navIcons={
 setup:'M12 2l2.8 7.2L22 12l-7.2 2.8L12 22l-2.8-7.2L2 12l7.2-2.8Z',
 me:'M3 6h4m4 0h10M3 12h10m4 0h4M3 18h4m4 0h10M7 4h4v4H7ZM13 10h4v4h-4ZM7 16h4v4H7Z',
 look:'M12 3a9 9 0 1 0 0 18c4 0-1-5 3-5h2a4 4 0 0 0 4-4 9 9 0 0 0-9-9ZM8 9h.3M12 7h.3M16 10h.3M7 14h.3',
 persona:'M16 8a4 4 0 1 1-8 0 4 4 0 1 1 8 0ZM4 21a8 6 0 0 1 16 0',
 model:'M12 2 3 7v10l9 5 9-5V7ZM3 7l9 5 9-5M12 12v10',
 cmd:'m4 6 6 6-6 6m9 0h7',
 sched:'M4 5h16v16H4ZM8 3v4m8-4v4M4 10h16M8 14h1m3 0h1m3 0h1m-9 3h1m3 0h1',
 src:'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0ZM3 12h18M12 3q-8 9 0 18 8-9 0-18',
 voice:'M3 10v4m4-8v12m5-15v18m5-14v10m4-7v4',
 listen:'M9 6a3 3 0 0 1 6 0v6a3 3 0 0 1-6 0ZM5 11a7 7 0 0 0 14 0m-7 7v3',
 archive:'M4 6a8 3 0 1 0 16 0 8 3 0 1 0-16 0Zm0 0v12a8 3 0 0 0 16 0V6M4 12a8 3 0 0 0 16 0',
 health:'M2 12h5l3-9 4 18 3-9h5'
};
for(const button of document.querySelectorAll('[data-tab]')){
  button.insertAdjacentHTML('afterbegin','<svg aria-hidden="true" viewBox="0 0 24 24"><path d="'+navIcons[button.dataset.tab]+'"/></svg>');
}
