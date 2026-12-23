/* Логика окна: чат, микрофон, настройки. Вызывает Python через pywebview.api */
(() => {
const $ = (s, r = document) => r.querySelector(s);
const esc = s => String(s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const S = { cfg: {}, models: null, voices: null, mics: [], pull: {}, vprog: {}, tab: 'me', profiles: {}, mic: false, micPending: false, busy: false, memory: [], files: [], prov: null, cloudModels: {}, open: {}, srcs: null };
const THEMES = {
  arc: ['Реактор', '#4de1ff', '#1b8bff'], mk3: ['Mark III', '#ffb347', '#ff6a1a'], ultron: ['Альтрон', '#ff3b52', '#a80f26'],
  friday: ['Пятница', '#c58bff', '#ff6fb5'], jade: ['Нефрит', '#4dffb0', '#17b87a']
};
const STATE_LABEL = { recognizing:'распознаю', executing:'выполняю', idle: 'ожидаю', listening: 'слушаю', thinking: 'думаю', speaking: 'говорю' };
const TOOL_LABEL = {
  remember: 'память', recall: 'память', forget_all: 'память',
  set_volume: 'громкость', change_volume: 'громкость', set_mute: 'звук', open_target: 'открыть', open_url: 'ссылка',
  web_search: 'поиск', get_weather: 'погода', get_time: 'время', run_command: 'консоль', media_control: 'медиа',
  hotkey: 'клавиши', system_info: 'система', lock_screen: 'блокировка',
  list_dir: 'папка', read_file: 'чтение', write_file: 'запись', append_file: 'запись', edit_file: 'правка', make_dir: 'папка',
  move_path: 'перенос', copy_path: 'копия', delete_path: 'удаление', find_files: 'поиск файлов', search_in_files: 'поиск в файлах',
  open_path: 'открыть', undo_last_change: 'отмена', search_internet: 'интернет', read_webpage: 'страница',
  command: 'команда', play_youtube: 'ютуб', play_music: 'музыка', power: 'питание', window_control: 'окно', focus_window: 'окно',
  list_windows: 'окна', screen_look: 'экран', mouse_click: 'клик', type_text: 'ввод', scroll_screen: 'прокрутка', wait: 'пауза',
  set_timer: 'таймер', set_reminder: 'напоминание', list_timers: 'таймеры', cancel_timer: 'таймер', schedule_task: 'расписание',
  set_power_mode: 'питание', set_brightness: 'яркость', change_brightness: 'яркость', search_source: 'источник'
};
const real = () => window.pywebview && window.pywebview.api && window.pywebview.api.init;
const api = new Proxy({}, { get: (_, k) => (...a) => (real() ? window.pywebview.api[k](...a) : Promise.resolve(k === 'init' ? { config: {}, history: [], profiles: {} } : k === 'models_state' ? { alive: false, gpu: [], catalog: [], extra: [], installed: [] } : k === 'voices_state' ? { engine: false, windows: true, catalog: [], custom: [], profiles: {} } : k === 'set_config' || k === 'get_config' ? S.cfg : [])) });
const avatar = new Avatar($('#avatar'));
new MutationObserver(syncMotion).observe($('#overlay'), { attributes: true, attributeFilter: ['hidden'] });
const log = $('#log');

/* ---------- форматирование (Markdown) и копирование ---------- */
function codeBlock(b) {
  return `<div class="code"><div class="code-h"><span>${esc(b.lang || 'код')}</span><span class="grow"></span><button type="button" class="cp">${tr('Копировать')}</button></div><pre><code>${esc(b.code)}</code></pre></div>`;
}
function md(src) {
  const blocks = [], inl = [];
  let t = src.replace(/```([\w+#.-]*)[ \t]*\n?([\s\S]*?)(?:```|$)/g, (m, lang, code) => { blocks.push({ lang, code: code.replace(/\n$/, '') }); return `\u0000B${blocks.length - 1}\u0000`; });
  t = esc(t);
  t = t.replace(/`([^`\n]+)`/g, (m, c) => { inl.push(c); return `\u0000I${inl.length - 1}\u0000`; });
  const out = []; let list = null, para = [];
  const flushP = () => { if (para.length) { out.push('<p>' + para.join('<br>') + '</p>'); para = []; } };
  const flushL = () => { if (list) { out.push(`<${list.t}>` + list.items.map(i => `<li>${i}</li>`).join('') + `</${list.t}>`); list = null; } };
  for (const ln of t.split('\n')) {
    let m;
    if (/^\u0000B\d+\u0000$/.test(ln.trim())) { flushP(); flushL(); out.push(ln.trim()); }
    else if ((m = ln.match(/^\s{0,3}#{1,4}\s+(.+)$/))) { flushP(); flushL(); out.push(`<h4>${m[1]}</h4>`); }
    else if ((m = ln.match(/^\s*[-*•]\s+(.+)$/))) { flushP(); if (!list || list.t !== 'ul') { flushL(); list = { t: 'ul', items: [] }; } list.items.push(m[1]); }
    else if ((m = ln.match(/^\s*\d+[.)]\s+(.+)$/))) { flushP(); if (!list || list.t !== 'ol') { flushL(); list = { t: 'ol', items: [] }; } list.items.push(m[1]); }
    else if ((m = ln.match(/^&gt;\s?(.*)$/))) { flushP(); flushL(); out.push(`<blockquote>${m[1]}</blockquote>`); }
    else if (/^\s*$/.test(ln)) { flushP(); flushL(); }
    else { flushL(); para.push(ln); }
  }
  flushP(); flushL();
  let h = out.join('');
  h = h.replace(/\*\*([^*]+)\*\*/g, '<b>$1</b>').replace(/(^|[\s(>])\*([^*\s][^*]*?)\*(?=[\s).,!?:;<]|$)/g, '$1<i>$2</i>');
  h = h.replace(/\[([^\]]+)\]\((https?:[^)\s]+)\)/g, '<span class="lnk" title="$2">$1</span>');
  h = h.replace(/\u0000I(\d+)\u0000/g, (m, i) => `<code>${inl[i]}</code>`);
  h = h.replace(/\u0000B(\d+)\u0000/g, (m, i) => codeBlock(blocks[i]));
  return h;
}
async function copyText(t) {
  try { await navigator.clipboard.writeText(t); return true; } catch (e) { }
  try { const a = document.createElement('textarea'); a.value = t; a.style.position = 'fixed'; a.style.opacity = '0'; document.body.appendChild(a); a.select(); const ok = document.execCommand('copy'); a.remove(); if (ok) return true; } catch (e) { }
  try { return await api.copy_text(t); } catch (e) { return false; }
}
document.addEventListener('click', async e => {
  if(!e.target.closest('#log,#archiveList')) return;
  const mk = e.target.closest('.mk');
  if (mk) { const id = Number(mk.closest('.msg').dataset.id); mk.classList.toggle('on'); if (mk.classList.contains('on')) { try { await api.mark_reply(id, mk.dataset.k); } catch (err) { } } return; }
  const b = e.target.closest('.cp, .copy-msg'); if (!b) return;
  let txt;
  if (b.classList.contains('copy-msg')) txt = b.closest('.msg')._raw || '';
  else if (b.dataset.text !== undefined) txt = b.dataset.text;
  else txt = b.closest('.code').querySelector('pre code').textContent;
  const old = b.textContent, ok = await copyText(txt);
  b.textContent = ok ? tr('Скопировано ✓') : tr('Не удалось'); setTimeout(() => b.textContent = old, 1400);
});

/* ---------- чат ---------- */
function atBottom() { return log.scrollHeight - log.scrollTop - log.clientHeight < 90; }
function scroll(force) { if (force || atBottom()) log.scrollTop = log.scrollHeight; }
function clearEmpty() { const e = $('.empty', log); if (e) e.remove(); }
function showEmpty(){ if(!log.children.length)home.welcome(); }
function add(cls, html, force) { clearEmpty(); const d = document.createElement('div'); d.className = cls; d.innerHTML = html; log.appendChild(d); scroll(force); return d; }
function setBusy(b) { S.busy = b; $('#btnStop').hidden = !b; }
const byId = id => $(`.msg[data-id="${id}"]`, log);
function renderMsg(m) {
  if (m._r) return;
  m._r = requestAnimationFrame(() => { m._r = 0; m.querySelector('.txt').innerHTML = md(m._raw || ''); scroll(); });
}
function mkAssistant(id, raw) {
  const d = add('msg assistant', '<div class="txt md"></div>'); d.dataset.speaker=$('#brandName').textContent; d.dataset.id = id; d._raw = raw || ''; d._think = '';
  if (raw) d.querySelector('.txt').innerHTML = md(raw);
  return d;
}
function finishAssistant(m) {
  if(m._raw)addRetry(m);
  if (m._r) { cancelAnimationFrame(m._r); m._r = 0; m.querySelector('.txt').innerHTML = md(m._raw || ''); }
  if (m.dataset.model && m._raw && !m.querySelector('.mbadge')) { const b = document.createElement('div'); b.className = 'mbadge'; b.textContent = m.dataset.model; m.appendChild(b); }
  if (m._raw && !m.querySelector('.marks')) {
    const r = document.createElement('div'); r.className = 'marks'; r.title = 'Пометить ответ — попадёт в журнал (Настройки → Общее → Журнал диалога)';
    r.innerHTML = '<button type="button" class="mk" data-k="bred">бред</button><button type="button" class="mk" data-k="lie">врёт</button><button type="button" class="mk" data-k="wrong">не так</button>'; m.appendChild(r); translatePanel(m);
  }
  if (m._raw && !m.querySelector('.copy-msg')) {
    const b = document.createElement('button'); b.type = 'button'; b.className = 'cp copy-msg'; b.textContent = tr('Копировать'); m.appendChild(b);
  }
}
/* ---------- эмоции: какое лицо показать по смыслу текста ---------- */
const CY = (w) => `(?<![а-яёa-z])${w}(?![а-яёa-z])`;
const EMO_RULES = [
  ['cat', new RegExp(`(котик|котёнок|котенок|кошк|мурл|мяу|${CY('кот[аеиуы]?')}|${CY('cat')}|meow|purr)`, 'i')],
  ['tech', /(```|^\$ |powershell|(?<![a-z])cmd(?![a-z]))/im],
  ['surprise', new RegExp(`(${CY('ого')}|${CY('вау')}|ничего себе|неожиданно|удивительно|невероятно|${CY('wow')}|whoa|amazing|incredible|\\?!|!\\?)`, 'i')],
  ['sad', /(извин|прости|сожалени|не получилось|не удалось|не могу|не смог|ошибк|sorry|unfortunately|can't|cannot|failed)/i],
  ['joke', /(шутк|ирони|сарказм|конечно,? сэр|как скажете|ха-?ха|ахах|хех|😏|😎|(?<![a-z])joke(?![a-z])|of course,? sir|ну-ну)/i],
  ['cute', /(спасибо|пожалуйста|милый|мило|люблю|обожаю|(?<![a-z])please(?![a-z])|thank|(?<![a-z])love(?![a-z])|(?<![a-z])cute(?![a-z])|❤|💕|🥰|uwu)/i],
  ['joy', new RegExp(`(отлично|супер|здорово|${CY('рад[аы]?')}|с радостью|${CY('ура')}|класс|прекрасно|поздравля|great|awesome|glad|happy|congrat|привет|здравствуй|доброе утро|добрый (день|вечер)|${CY('hello')}|:\\)|😊|😄|🙂|!{2,})`, 'i')]
];
function feel(t) { const e = detectEmotion(t); S.emo = e; avatar.setEmotion(e); }   // эмоция по тексту; запоминаем, чтобы после «команды» вернуться к ней
function detectEmotion(t) { t = String(t || '').slice(-500); for (const [e, re] of EMO_RULES) if (re.test(t)) return e; return 'neutral'; }

const ui = window.ui = {
  windowHidden(value){S.hidden=value;syncMotion()},
  addMessage(role, text, source, files) {
    if (role === 'user') { const g = $('.ghost', log); if (g) g.remove(); userMessage(add('msg user' + (source === 'voice' ? ' voice' : ''), esc(text) + ((files && files.length) ? `<div class="atts">${files.map(f => `<span class="achip"><b>${esc(fext(f))}</b>${esc(f)}</span>`).join('')}</div>` : ''), true),text,files); setBusy(true); feel(text); }
    else if (role === 'error') { add('msg error', esc(text)); setBusy(false); scroll(true); }
  },
  startAssistant(id) { mkAssistant(id).classList.add('live'); },
  modelBadge(id, label) { const m = byId(id); if (m) m.dataset.model = label; },
  sources(list) { S.srcs = list; },
  appendToken(id, t) { const m = byId(id); if (m) { m._raw += t; renderMsg(m); feel(m._raw); } },
  appendThink(id, t) {
    const m = byId(id); if (!m) return;
    let d = m.querySelector('details.think');
    if (!d) {
      d = document.createElement('details'); d.className = 'think';
      d.innerHTML = '<summary>Размышляю…</summary><div class="think-body"></div>'; m.insertBefore(d, m.firstChild);translatePanel(d);
    }
    m._think += t; d.querySelector('.think-body').textContent = m._think; scroll();
  },
  endAssistant(id) {
    const m = byId(id); if (!m) return;
    m.classList.remove('live'); finishAssistant(m); if (m._raw) feel(m._raw);
    if (m._raw && S.srcs && S.srcs.length && !m.querySelector('.srcs')) {
      const r = document.createElement('div'); r.className = 'srcs';
      r.innerHTML = S.srcs.slice(0, 4).map(x => `<a href="#" data-url="${esc(x.url)}" title="${esc(x.url)}">${esc((x.title || x.url).slice(0, 48))}</a>`).join('');
      m.appendChild(r); translatePanel(m); S.srcs = null;
    }
    const d = m.querySelector('details.think');
    if (d) d.querySelector('summary').textContent = 'Размышления · ' + (m._think.trim().split(/\s+/).length) + ' сл.';
    if (!m._raw.trim() && !d) m.remove();
    setBusy(false);
  },
  dropAssistant(id) { const m = byId(id); if (m) m.remove(); },
  cleared() { log.innerHTML = ''; showEmpty(); },
  confirmDone() { $('#confirmBox').hidden = true; },
  focusInput(){ $('#input').focus(); },
  taskDone(task){setBusy(document.body.dataset.state==="speaking");if(task.status==='partial'||task.status==='cancelled')ui.toast(task.message,'info');},
  step(n,name){ui.setState('executing');setBusy(true);$('#stateText').textContent=tr('Шаг')+' '+n+' · '+tr(TOOL_LABEL[name]||name);},
  card(name,text){add('result-card','<b>'+esc(TOOL_LABEL[name]||name)+'</b><br>'+esc(text));},
  addTool(name, args) {
    const a = Object.entries(args || {}).filter(([k, v]) => v !== '' && v !== false && !['content', 'old', 'new'].includes(k)).map(([, v]) => String(v).slice(0, 80)).join(', ');
    add('chip', `▸ <b>${esc(TOOL_LABEL[name] || name)}</b>${a ? ' · ' + esc(a) : ''}`); avatar.setEmotion('tech');
  },
  console(cmd, out, code, label) {
    const d = add('console code', `<div class="code-h"><span>${esc(label || 'PowerShell')}</span><span class="grow"></span><button type="button" class="cp" data-k="cmd">${label ? 'Копировать' : 'Копировать команду'}</button><button type="button" class="cp" data-k="out">${label ? 'Копировать изменения' : 'Копировать вывод'}</button></div><pre class="cmd"></pre><pre class="out"></pre>`);
    d.querySelector('.cmd').textContent = (label ? '' : '$ ') + cmd; d.querySelector('.out').textContent = out || tr('(пусто)');
    d.querySelector('[data-k=cmd]').dataset.text = cmd; d.querySelector('[data-k=out]').dataset.text = out || '';
  },
  setState(s) {
    document.body.dataset.state = s; avatar.setState(s); home.refresh();
    if (s !== 'thinking' && avatar.emotion === 'tech') avatar.setEmotion(S.emo || 'neutral');   // «робот» только пока выполняется команда
    $('#stateText').textContent = tr(STATE_LABEL[s] || s);
    if (s === 'idle' || s === 'listening') setBusy(false);
    if (s === 'speaking') setBusy(true);
  },
  setLevel(v) { avatar.setLevel(v); if (S.mic) $('#meter i').style.width = Math.min(100, v * 100) + '%'; },
  voiceEnabled(on){S.cfg.voice_enabled=on;home.refresh();},
  setMic(on) {
    if($("[data-work=mic]"))$("[data-work=mic]").textContent=on?"Микрофон включён":"Микрофон выключен";
    S.mic = on; S.micPending = false; if(!on)pttUp();
    const b = $('#btnMic'); b.classList.remove('loading'); b.setAttribute('aria-pressed', on);
    $('#meter').hidden = !on; if (!on) $('#meter i').style.width = '0';
    micTitle(); home.refresh();
  },
  caption(t) { $('#caption').textContent = t || ''; if (t) feel(t); },
  heard(t, ok) {
    const h = $('#heard'); h.textContent = ok? t : '';
    clearTimeout(ui._h); ui._h = setTimeout(() => h.textContent = '', 6000);
    if(!ok)h.textContent=english()?'Say my name first':'Начните фразу с моего имени';
  },
  toast(msg, kind = 'info') {
    if(kind==='error'){
      const now=Date.now();
      for(const [key,time] of recentErrors)if(now-time>30000)recentErrors.delete(key);
      if(recentErrors.has(msg))return;
      recentErrors.set(msg,now);
    }
    const d = document.createElement('div'); d.className = 'toast ' + kind; d.textContent = tr(msg); $('#toasts').appendChild(d);
    setTimeout(() => d.remove(), kind === 'error' ? 10000 : 5200);
  },
  ready(hasModels, model, alive) {
    if (S.tab==='model' && !$('#overlay').hidden) loadModels();
    else if (S.cfg.setup_done && (!alive || !hasModels || !model) && $('#overlay').hidden) openSettings('model');
    refreshChips();
  },
  modelsChanged() { loadModels(); },
  voicesChanged() { loadVoices(); },
  pullProgress(name, status, d, t) {
    if (status === 'success') delete S.pull[name]; else S.pull[name] = { status, d, t };
    const row = $(`[data-pull="${CSS.escape(name)}"]`);
    if (row) { const p = t ? Math.round(d / t * 100) : 0; row.querySelector('i').style.width = p + '%'; const sp = row.parentElement.querySelector('[data-pull-t]'); if (sp) sp.textContent = t ? p + '%' : status; }
  },
  voiceProgress(id, d, t) {
    const p = t ? Math.round(d / t * 100) : 0; S.vprog[id] = p;
    const pill = $('#dlPill');
    if (t && d < t) { pill.hidden = false; pill.textContent = tr('загрузка голоса')+' ' + p + '%'; } else { pill.hidden = true; }
    const el = $(`[data-vprog="${id}"]`); if (el) el.querySelector('i').style.width = p + '%';
  },
  confirm(cid, cmd, danger, kind) {
    const f = kind === 'file', ac = kind === 'action'; $('#confirmTitle').textContent = f ? 'Разрешить действие с файлами?' : ac ? 'Подтвердите действие' : 'Выполнить команду?'; $('#confirmYes').textContent = f ? 'Разрешить' : 'Выполнить';
    $('#confirmWarn').textContent = f ? 'Действие может удалить или перезаписать данные.' : ac ? 'Это повлияет на компьютер. Можно ответить голосом: «да» или «нет».' : 'Команда выглядит опасной: она может удалить данные или выключить систему.';
    translatePanel($('#confirmBox')); $('#confirmCmd').textContent = cmd; $('#confirmWarn').hidden = !danger; $('#confirmBox').hidden = false;
    const done = ok => { $('#confirmBox').hidden = true; api.confirm_result(cid, ok); };
    $('#confirmYes').onclick = () => done(true); $('#confirmNo').onclick = () => done(false); $('#confirmYes').focus();
  }
};

const fext = n => { const m = /\.([A-Za-z0-9]{1,5})$/.exec(n || ''); return m ? m[1].toUpperCase() : 'FILE'; };
function renderAttach() {
  const row = $('#attachRow'); row.hidden = !S.files.length;
  row.innerHTML = S.files.map((f, i) => `<span class="achip" title="${esc(f.path)}"><b>${esc(fext(f.name))}</b>${esc(f.name)}<i data-rm="${i}" title="Убрать">×</i></span>`).join('');
}
function addFiles(list) {
  for (const f of list || []) if (f && f.path && !S.files.some(x => x.path === f.path)) S.files.push(f);
  S.files = S.files.slice(0, 8); renderAttach();
}
$('#attachRow').addEventListener('click', e => { const r = e.target.closest('[data-rm]'); if (r) { S.files.splice(+r.dataset.rm, 1); renderAttach(); } });
$('#btnAttach').onclick = async () => addFiles(await api.pick_files());
const chatEl = $('.chat');
addEventListener('dragover', e => e.preventDefault()); addEventListener('drop', e => e.preventDefault());
chatEl.addEventListener('dragover', () => chatEl.classList.add('drop'));
chatEl.addEventListener('dragleave', e => { if (!chatEl.contains(e.relatedTarget)) chatEl.classList.remove('drop'); });
chatEl.addEventListener('drop', async e => {
  chatEl.classList.remove('drop');
  for (const f of [...((e.dataTransfer && e.dataTransfer.files) || [])]) {
    if (f.pywebviewFullPath) { addFiles([await api.attach_path(f.pywebviewFullPath)]); continue; }
    if (f.size > 30 * 1024 * 1024) { ui.toast('Файл ' + f.name + ' больше 30 МБ', 'error'); continue; }
    const b64 = await new Promise(res => { const r = new FileReader(); r.onload = () => res(String(r.result).split(',')[1] || ''); r.readAsDataURL(f); });
    const info = await api.save_upload(f.name, b64);
    if (info && info.error) ui.toast(info.error, 'error'); else addFiles([info]);
  }
});
function send() {
  const i = $('#input'), t = i.value.trim(); if (!t && !S.files.length) return;
  const files = S.files; S.files = []; renderAttach();
  i.value = ''; autosize(); api.send(t, files);
}
function autosize() { const i = $('#input'); i.style.height = 'auto'; i.style.height = Math.min(140, i.scrollHeight) + 'px'; }
log.addEventListener('click', e => { const a = e.target.closest('.srcs a'); if (a) { e.preventDefault(); api.open_link(a.dataset.url); } });
$('#composer').addEventListener('submit', e => { e.preventDefault(); send(); });
$('#input').addEventListener('input', autosize);
$('#input').addEventListener('keydown', e => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); send(); } });
$('#btnStop').onclick = () => { api.stop(); setBusy(false); };
const mic = $('#btnMic');
let pttHeld = false;
function micTitle() {
  const ptt = S.cfg.mic_mode === 'ptt';
  mic.title = tr(ptt ? 'Удерживайте и говорите (или клавиша F2)' : (S.mic ? 'Выключить микрофон' : 'Включить микрофон'));
}
function pttDown() { if (pttHeld) return; pttHeld = true; mic.classList.add('hold'); home.refresh(); api.ptt(true); }
function pttUp() { if (!pttHeld) return; pttHeld = false; mic.classList.remove('hold'); home.refresh(); api.ptt(false); }
mic.addEventListener('click', () => {
  if (S.cfg.mic_mode === 'ptt') return;
  if (S.mic || S.micPending) { S.micPending = false; home.refresh(); mic.classList.remove('loading'); api.toggle_mic(false); }
  else { S.micPending = true; home.refresh(); mic.classList.add('loading'); ui.toast('Включаю микрофон… при первом запуске скачивается модель распознавания речи'); api.toggle_mic(true); }
});
mic.addEventListener('pointerdown', e => { if (S.cfg.mic_mode === 'ptt') { e.preventDefault(); pttDown(); } });
['pointerup', 'pointerleave', 'pointercancel'].forEach(ev => mic.addEventListener(ev, () => { if (S.cfg.mic_mode === 'ptt') pttUp(); }));
addEventListener('keydown', e => { if ($('#overlay').hidden && e.key === 'F2' && !e.repeat && S.cfg.mic_mode === 'ptt') { e.preventDefault(); pttDown(); } });
addEventListener('keyup', e => { if (e.key === 'F2') pttUp(); });
$('#btnClear').onclick = () => { api.clear_chat(); log.innerHTML = ''; showEmpty(); };
$('#btnSettings').onclick = () => openSettings();
$('#modelChip').onclick = () => openSettings('model');
$('#weatherChip').onclick = loadWeather;
addEventListener('keydown', e => {
  if($('#overlay').hidden||!$('#confirmBox').hidden||e.defaultPrevented)return;
  const search=$('#setSearch');
  if(e.ctrlKey && e.code==='KeyF'){e.preventDefault();search.focus();search.select();}
  if(e.key==='Enter' && e.target===search && search.value.trim()){
    e.preventDefault();$('#searchResults button')?.click();
  }
  if(e.key==='Escape'&&!document.querySelector('.time-picker:popover-open')){
    if(search.value){e.preventDefault();search.value='';filterSettings();return;}
    $('#overlay').hidden=true;$('#btnSettings').focus();
  }
});

/* ---------- внешний вид ---------- */
function hexToRgb(h) { const n = parseInt(h.slice(1), 16); return [n >> 16 & 255, n >> 8 & 255, n & 255]; }
function autoShape(c){return !c.voice_profile||c.voice_profile==='jarvis'?'aurora':c.voice_profile;}
function applyLook() {
  const c = S.cfg, root = document.body.style;
  document.body.dataset.theme = c.theme || 'arc';
  const t = THEMES[c.theme] || THEMES.arc;
  let a = c.accent || t[1], b = c.accent ? c.accent : t[2];
  const A = hexToRgb(a), B = hexToRgb(b);
  if (c.accent) { root.setProperty('--accent', a); root.setProperty('--accent-rgb', A.join(',')); root.setProperty('--accent2', b); root.setProperty('--accent2-rgb', B.join(',')); }
  else ['--accent', '--accent-rgb', '--accent2', '--accent2-rgb'].forEach(k => root.removeProperty(k));
  avatar.fps=c.eco?15:c.avatar_fps;
  document.body.classList.toggle('wide',!!c.wide_chat);
  document.body.classList.toggle('no-avatar',c.avatar_visible===false);
  document.body.classList.toggle('eco',!!c.eco);
  root.setProperty('--chat-size',(c.text_size||16)+'px');
  quickCommands();syncMotion();
  avatar.setColors(A, B);
  avatar.setAnimated(c.avatar_animated!==false);
  const type = c.avatar_type || 'reactor';
  avatar.setStyle(type === 'reactor' ? (c.reactor_shape && c.reactor_shape !== 'auto' ? c.reactor_shape : autoShape(c)) : type);
  avatar.setFace(c.face_kind || 'auto');
  $('#brandName').textContent = tr(c.assistant_name || 'Джарвис');
  document.title = c.assistant_name || 'Ассистент';
  home.refresh();
}
function refreshChips() {
  const m = $('#modelChip'), c = S.cfg, pl = (S.prov && S.prov.providers) || [];
  const pv = id => pl.find(x => x.id === id) || {};
  const short = id => (pv(id).label || id).split(' (')[0];
  const sm = c.main_provider && c.main_provider !== 'ollama' ? ((c.cloud_models || {})[c.main_provider] || pv(c.main_provider).smart || '') : c.model;
  const smart = sm ? (c.main_provider && c.main_provider !== 'ollama' ? `${short(c.main_provider)} · ${sm}` : sm) : '';
  const dual = c.dual_mode && (c.fast_model || (c.fast_provider && c.fast_provider !== 'ollama'));
  m.textContent = smart ? (dual ? '⚡+ ' + smart : smart) : tr('выберите модель');
  m.title = dual ? `Быстрая: ${c.fast_model || pv(c.fast_provider).fast || '?'} · Умная: ${smart}` : '';
  m.classList.toggle('warn', !smart);
}
async function loadWeather() {
  const w = await api.weather(), b = $('#weatherChip');
  if (w && !w.error && w.city) { b.hidden = false; b.textContent = `${w.city} ${w.temp > 0 ? '+' : ''}${w.temp}°`; }
}
async function patch(p) { S.cfg = await api.set_config(p); applyLook(); refreshChips(); micTitle(); }

/* ---------- настройки ---------- */
function openSettings(tab) { $('#setSearch').value=''; filterSettings();
  $('#overlay').hidden = false; if (tab) S.tab = tab; renderTabs(); showPanel();
}
$('#btnCloseSettings').onclick = () => $('#overlay').hidden = true;
$('#overlay').addEventListener('mousedown', e => { if (e.target.id === 'overlay') $('#overlay').hidden = true; });
$('#tabs').addEventListener('click', e => { const b = e.target.closest('button'); if (b) { S.tab = b.dataset.tab; $('.tab-body').scrollTop=0; S.cmdEdit = null; $('#setSearch').value = ''; filterSettings(); renderTabs(); showPanel(); } });
function renderTabs() { $('#pageTitle').textContent=document.querySelector('[data-tab="'+S.tab+'"]').textContent; document.querySelectorAll('#tabs button').forEach(b => {const on=b.dataset.tab===S.tab;b.classList.toggle('on',on);b.setAttribute('aria-current',on?'page':'false');if(on)b.scrollIntoView({block:'nearest',inline:'nearest'});}); }
async function showPanel(){
  const key=S.tab, box=$('#tabContent');
  pvAvatars.forEach(a=>a.destroy());pvAvatars=[];
  box.textContent=english()?'Loading…':'Загрузка…';
  try {await loadTab();}
  catch(error){
    if(S.tab===key)box.textContent=(english()?'Could not load settings. ':'Не удалось открыть настройки. ')+error.message;
  }
}
async function loadTab() {
  const requested=S.tab;
  if (['setup','health','archive'].includes(S.tab)) {
    const tab=S.tab;
    await workspace.load();
    if(S.tab===tab)render();
    return;
  }
  if (S.tab === 'model') {
    if(S.models && S.prov)render();
    const [prov,models]=await Promise.all([api.provider_state(),api.models_state()]);
    S.prov=prov; S.models=models;
    if(S.tab===requested)render();
    return;
  }
  if (S.tab === 'voice') return loadVoices();
  if (S.tab === 'listen') { S.mics = await api.mics(); }
  if (S.tab === 'persona') { S.pers = await api.personas_state(); S.pedit = null; }
  if (S.tab === 'cmd') { S.cmd = await api.commands_state(); }
  if (S.tab === 'sched') { S.sched = await api.sched_state(); }
  if (S.tab === 'src') { S.srcx = await api.sources_state(); S.cfg = await api.get_config(); }
  if (requested===S.tab) render();
}
async function loadModels() { S.models = await api.models_state(); S.cfg = await api.get_config(); refreshChips(); if (S.tab === 'model' && !$('#overlay').hidden) render(); }
async function loadVoices() { S.voices = await api.voices_state(); if (S.tab === 'voice' && !$('#overlay').hidden) render(); }

const sw = (key, val) => `<label class="sw"><input type="checkbox" data-cfg="${key}" data-t="bool" ${val ? 'checked' : ''}><i></i></label>`;
const sel = (key, val, opts, t = 'str') => `<select data-cfg="${key}" data-t="${t}">${opts.map(([v, l]) => `<option value="${esc(v)}" ${String(v) === String(val) ? 'selected' : ''}>${esc(l)}</option>`).join('')}</select>`;
const rng = (key, val, min, max, step) => `<input type="range" data-cfg="${key}" data-t="num" min="${min}" max="${max}" step="${step}" value="${val}"><span class="hint" style="margin-left:8px;display:inline-block;width:38px" data-out="${key}">${val}</span>`;

/* ---------- живые превью в настройках ---------- */
const FACE_NAMES = { auto: 'Авто', smile: 'Улыбка', cat: 'Кот', calm: 'Спокойное', happy: 'Радость', robot: 'Робот', cool: 'Хитрое', wow: 'Удивлённое', kawaii: 'Милое', sad: 'Грусть' };
let pvAvatars = [];
function mountPreviews() {
  const c = S.cfg, type = c.avatar_type || 'reactor', cols = avatar.col;
  pvAvatars.forEach(a => a.destroy()); pvAvatars = [];
  document.querySelectorAll('#tabContent canvas[data-pv]').forEach(cv => {
    const [kind, val] = cv.dataset.pv.split(':');
    const a = new Avatar(cv, { mini: true }); pvAvatars.push(a); a.setColors(cols.a, cols.b); a.setAnimated(c.avatar_animated!==false); a.setState('idle');
    if (kind === 'type') { a.setStyle(val === 'reactor' ? (c.reactor_shape && c.reactor_shape !== 'auto' ? c.reactor_shape : autoShape(c)) : val); a.setFace(c.face_kind && c.face_kind !== 'auto' ? c.face_kind : 'smile'); }
    else if (kind === 'shape') a.setStyle(val === 'auto' ? autoShape(c) : val);
    else if (kind === 'face') {
      a.setStyle(type === 'facesphere' ? 'facesphere' : 'face'); a.setFace(val);
      if (val === 'auto') { const list = ['neutral', 'joy', 'surprise', 'joke', 'cute', 'sad', 'tech', 'cat']; let i = 0; a.emotionTimer = setInterval(() => { if(a.paused||!a.inView||document.hidden)return; a.setEmotion(list[++i % list.length]); }, 1500); }
    }
  });
}

function render() {
  const box = $('#tabContent'), c = S.cfg;
  const y = { ...workspace, about:()=>"", performance:()=>"", model: tabModel, persona: tabPersona, cmd: tabCmd, sched: tabSched, src: tabSrc, voice: tabVoice, listen: tabListen, look: tabLook, me: tabMe }[S.tab];
  const top = $('.tab-body').scrollTop; box.innerHTML = moreSettings(c)+y(c);
  if(['me','look','performance','model','voice','listen'].includes(S.tab))
    box.insertAdjacentHTML('beforeend',prefButton('reset',sayUI('Сбросить параметры раздела','Reset section preferences'))); workspace.markLanguages(); translatePanel(box); $('.tab-body').scrollTop = top; filterSettings();
  if (S.tab==='sched') schedule.update();
  if (S.tab === 'look' && !$('#overlay').hidden) {mountPreviews();syncMotion();} else if (pvAvatars.length) { pvAvatars.forEach(a => a.destroy()); pvAvatars = []; }
}
function fitBadge(f) { return { ok: '<span class="badge ok">влезет</span>', tight: '<span class="badge tight">впритык</span>', no: '<span class="badge no">не влезет</span>' }[f] || ''; }
function modelRow(m, extra) {
  const id = m.id || m.name, pulling = S.pull[id] || m.pulling, isSel = S.cfg.model === id || (S.cfg.model && S.cfg.model === id + ':latest');
  const pr = S.pull[id], p = pr && pr.t ? Math.round(pr.d / pr.t * 100) : 0;
  let acts;
  if (pulling) acts = `<div class="bar" data-pull="${esc(id)}"><i style="width:${p}%"></i></div><span class="hint" data-pull-t>${pr ? (pr.t ? p + '%' : esc(pr.status)) : '…'}</span><button class="btn ghost sm" data-act="cancel" data-id="${esc(id)}">Отмена</button>`;
  else if (m.installed || extra) acts = `${isSel ? '<span class="badge ok">используется</span>' : `<button class="btn sm" data-act="select" data-id="${esc(id)}">Выбрать</button>`}<button class="btn ghost sm danger" data-act="del" data-id="${esc(id)}" title="Удалить с диска">✕</button>`;
  else acts = `<button class="btn sm" data-act="pull" data-id="${esc(id)}">Скачать</button>`;
  const meta = extra ? 'скачана вами' : `${m.note}${m.tools ? '' : ' · без функций'}`;
  const size = extra ? m.size_gb : m.size;
  return `<div class="mrow ${isSel ? 'sel' : ''}"><div class="nm">${esc(id)}<span class="sz">${size} ГБ</span>${extra ? '' : fitBadge(m.fit)}${m.recommended ? '<span class="badge rec">рекомендуем</span>' : ''}</div><div class="meta" title="${esc(meta)}">${esc(meta)}</div><div class="acts">${acts}</div></div>`;
}
const seg = (key, val, opts) => `<div class="seg">${opts.map(([v, l]) => `<button type="button" class="${String(v) === String(val) ? 'on' : ''}" data-act="seg" data-key="${key}" data-id="${esc(v)}">${esc(l)}</button>`).join('')}</div>`;
function hwBlock(M) {
  const hw = M.hw;
  if (!hw) return '';
  const gpus = hw.gpu.length ? hw.gpu.map(x => `${esc(x.name)} · ${x.total_gb ? x.total_gb + ' ГБ' + (x.exact ? ` (свободно ${x.free_gb})` : ' ≈') : '? ГБ'}`).join('<br>') : 'не найдена';
  const rec = M.recommended ? M.catalog.find(m => m.id === M.recommended) : null;
  return `<div class="hw">
    <div class="hw-g"><b>Процессор</b><span>${esc(hw.cpu)}${hw.cores ? ` · ${hw.cores}/${hw.threads}` : ''}</span><b>Оперативка</b><span>${hw.ram.total_gb} ГБ · свободно ${hw.ram.free_gb}</span><b>Видеокарта</b><span>${gpus}</span></div>
    <div class="hw-f"><span class="hw-rec">${rec ? `Подойдёт: <b>${esc(rec.id)}</b> · ${rec.size} ГБ` : 'Модель подобрать не удалось — проверьте память ниже'}</span><span class="grow"></span><button class="btn sm" data-act="autopick"${rec ? '' : ' disabled'}>Подобрать и поставить</button><button class="btn ghost sm" data-act="rescan" title="Определить железо заново">↻</button></div>
  </div>`;
}
function localBlock(c) {
  const M = S.models; if (!M) return '<p class="hint">Загрузка…</p>';
  let h = '';
  if (M.profile_store) h += '<p class="hint">'+(english()?'Using the model library in your Windows profile. Downloads and deletions apply to this library.':'Используется библиотека моделей профиля Windows. Загрузка и удаление действуют в этой библиотеке.')+'</p>';
  if (!M.alive) h += `<div class="banner"><b>Ollama не запущена.</b> Установите её (ollama.com/download) или нажмите «Запустить».<br><br><button class="btn sm" data-act="startollama">Запустить</button></div>`;
  h += hwBlock(M);
  const gpuOn = c.vram_only || c.mem_mode !== 'ram';
  h += `<div class="sec tight"><h4>Память <span class="hint inl">доступно модели: ${M.budget_gb} ГБ</span></h4>
  <div class="field c"><label>Только видеопамять<small>Модель целиком в видеокарте — самый быстрый режим</small></label>${sw('vram_only', c.vram_only)}</div>`;
  if (!c.vram_only) {
    h += `<div class="field c"><label>Где считать</label>${seg('mem_mode', c.mem_mode, [['gpu_ram', 'Видео + оперативная'], ['ram', 'Только оперативная']])}</div>
    <div class="field c"><label>Оперативной памяти выделить, ГБ<small>всего ${M.hw ? M.hw.ram.total_gb : '?'} ГБ</small></label><div class="rg">${rng('ram_use_gb', c.ram_use_gb, 1, M.ram_max, 1)}</div></div>`;
  }
  if (gpuOn) {
    h += `<div class="field c"><label>Видеопамять вручную<small>Определено: ${M.detected_vram ? M.detected_vram + ' ГБ' : 'не определено'}</small></label>${sw('vram_manual', c.vram_manual)}</div>`;
    if (c.vram_manual) h += `<div class="field c"><label>Объём видеопамяти, ГБ</label><input type="number" min="1" max="96" step="1" data-cfg="vram_override_gb" data-t="num" value="${c.vram_override_gb || ''}" placeholder="напр. 6" style="min-width:110px;width:110px"></div>`;
  }
  h += `</div><div class="sec tight"><h4>Модели</h4>${M.catalog.map(m => modelRow(m)).join('')}`;
  if (M.extra.length) h += M.extra.map(m => modelRow(m, true)).join('');
  h += `<div class="field c" style="margin-top:6px"><input type="text" id="customModel" placeholder="другая модель, например mistral:7b" style="flex:1"><button class="btn sm" data-act="pullcustom">Скачать</button></div></div>`;
  return h;
}
function advBlock(c) {
  let h = '';
  h += `<details class="more" data-k="more" ${S.open.more ? 'open' : ''}><summary>Дополнительно</summary>
  <div class="field c"><label>Контекст<small>Больше — лучше память разговора, но больше памяти</small></label>${sel('num_ctx', c.num_ctx, [[2048, '2048'], [4096, '4096'], [8192, '8192']], 'num')}</div>
  <div class="field c"><label>Креативность</label><div class="rg">${rng('temperature', c.temperature, 0, 1.2, 0.1)}</div></div>
  <div class="field c"><label>Длина ответа</label>${sel('max_tokens', c.max_tokens, [[300, 'короткая'], [500, 'обычная'], [1000, 'длинная'], [2000, 'очень длинная']], 'num')}</div>
  <div class="field c"><label>Показывать размышления<small>Для qwen3 и deepseek-r1. Вслух не читаются. Выключено — отвечает быстрее</small></label>${sw('show_thinking', c.show_thinking)}</div></details>`;
  return h;
}

const provOptions = () => [['ollama', 'Локальная (Ollama)'], ...((S.prov && S.prov.providers) || []).map(p => [p.id, p.label])];
const provOf = id => ((S.prov && S.prov.providers) || []).find(p => p.id === id) || {};
function modelInput(role, c) {
  const smart = role === 'smart', prov = (smart ? c.main_provider : c.fast_provider) || 'ollama';
  if (prov === 'ollama') {
    const inst = ((S.models && S.models.installed) || []).map(m => m.name), cur = smart ? c.model : c.fast_model;
    const opts = [...new Set([...(cur ? [cur] : []), ...inst])];
    if (!opts.length) return '<span class="hint">нет скачанных моделей — скачайте ниже</span>';
    return sel(smart ? 'model' : 'fast_model', cur, (smart ? [] : [['', '— выберите —']]).concat(opts.map(x => [x, x])));
  }
  const p = provOf(prov), cur = smart ? ((c.cloud_models || {})[prov] || p.smart || '') : (c.fast_model || p.fast || '');
  const list = [...new Set([...(p.models || []), ...((S.cloudModels || {})[prov] || []), cur].filter(Boolean))];
  return `<input type="text" class="mi" list="dl-${role}" data-model-role="${role}" data-prov="${prov}" value="${esc(cur)}" placeholder="имя модели"><datalist id="dl-${role}">${list.map(m => `<option value="${esc(m)}">`).join('')}</datalist>`
    + `<button type="button" class="btn ghost sm" data-act="cmodels" data-id="${prov}" title="Загрузить список моделей у провайдера">↻</button>`
    + `<button type="button" class="btn ghost sm" data-act="ptest" data-id="${role}">Проверить</button>`;
}
function keyRow(id, label, has, mask, url, optional) {
  return `<div class="krow"><span class="kl">${esc(label)}</span><input type="password" class="ki" data-key="${id}" placeholder="${has ? esc(mask) : (optional ? 'ключ (необязательно)' : 'вставьте API-ключ')}" autocomplete="off">`
    + `<button type="button" class="btn sm" data-act="savekey" data-id="${id}">Сохранить</button>${has ? `<button type="button" class="btn ghost sm danger" data-act="delkey" data-id="${id}" title="Удалить ключ">✕</button>` : ''}`
    + `${url ? `<a href="#" class="lnk" data-url="${esc(url)}">получить</a>` : ''}</div>`;
}
function brainBlock(c) {
  const dual = !!c.dual_mode, P = (S.prov && S.prov.providers) || [];
  const needKey = id => id !== 'ollama' && !provOf(id).has_key && !provOf(id).optional_key;
  let h = `<div class="sec tight"><h4>Мозг ассистента</h4>
  <div class="field c"><label>Режим<small>Быстрая берёт простое (поиск, папки, ответы), сложное — код, правки многих файлов, длинные задачи — передаёт умной</small></label>${seg2('dual', dual ? '1' : '0', [['0', 'Одна модель'], ['1', 'Быстрая + умная']])}</div>`;
  if (dual) h += `<div class="role"><label>Быстрая</label>${sel('fast_provider', c.fast_provider || 'ollama', provOptions())}<div class="mc">${modelInput('fast', c)}</div></div>`;
  h += `<div class="role"><label>${dual ? 'Умная' : 'Модель'}</label>${sel('main_provider', c.main_provider || 'ollama', provOptions())}<div class="mc">${modelInput('smart', c)}</div></div>`;
  const warn = [];
  if (needKey(c.main_provider || 'ollama')) warn.push(provOf(c.main_provider).label);
  if (dual && needKey(c.fast_provider || 'ollama')) warn.push(provOf(c.fast_provider).label);
  if (warn.length) h += `<p class="hint warn">Нужен API-ключ: ${esc([...new Set(warn)].join(', '))} — добавьте ниже в «API-ключи».</p>`;
  if (dual) h += `<div class="field c"><label>Передавать умной при ошибках быстрой</label>${sw('auto_escalate', c.auto_escalate)}</div>`;
  h += `<details class="more" data-k="keys" ${S.open.keys ? 'open' : ''}><summary>API-ключи</summary><p class="hint">Ключи хранятся на этом компьютере в зашифрованном виде (Windows DPAPI) и уходят только провайдеру.</p>`
    + P.map(p => keyRow(p.id, p.label, p.has_key, p.mask, p.key_url, p.optional_key)).join('')
    + `<div class="field c"><label>Адрес «другого» провайдера<small>OpenAI-совместимый: OpenRouter, Groq, LM Studio…</small></label><input type="text" data-cfg="custom_base_url" data-t="str" value="${esc(c.custom_base_url || '')}" placeholder="https://openrouter.ai/api/v1" style="min-width:230px"></div></details></div>`;
  return h;
}
function netBlock(c) {
  const br = S.prov || {};
  return `<details class="more" data-k="net" ${S.open.net ? 'open' : ''}><summary>Интернет и файлы</summary>
  <div class="field c"><label>Поисковик<small>Авто: DuckDuckGo, затем Bing, затем Википедия</small></label>${sel('search_backend', c.search_backend || 'auto', [['auto', 'Авто'], ['duckduckgo', 'DuckDuckGo'], ['bing', 'Bing'], ['brave', 'Brave (нужен ключ)'], ['searxng', 'SearXNG (свой адрес)']])}</div>
  ${keyRow('brave', 'Brave Search', br.brave, br.brave_mask, 'https://brave.com/search/api/', true)}
  <div class="field c"><label>Адрес SearXNG<small>необязательно</small></label><input type="text" data-cfg="searxng_url" data-t="str" value="${esc(c.searxng_url || '')}" placeholder="http://localhost:8080" style="min-width:230px"></div>
  <div class="field c"><label>Подтверждения для файлов<small>Удаление и запись вне Рабочего стола, Документов и Загрузок спрашивают всегда</small></label>${sel('file_confirm', c.file_confirm || 'risky', [['risky', 'Только про опасное'], ['all', 'Про любую запись']])}</div>
  <div class="field c"><label>Шагов на одну задачу</label><div class="rg">${rng('max_steps', c.max_steps || 8, 2, 20, 1)}</div></div></details>`;
}
const seg2 = (act, val, opts) => `<div class="seg">${opts.map(([v, l]) => `<button type="button" class="${String(v) === String(val) ? 'on' : ''}" data-act="${act}" data-id="${esc(v)}">${esc(l)}</button>`).join('')}</div>`;
function tabModel(c) {
  const M = S.models; if (!M) return '<p class="hint">Загрузка…</p>';
  const local = c.main_provider === 'ollama' || (c.dual_mode && c.fast_provider === 'ollama');
  let h = brainBlock(c);
  if (local || S.showLocal) h += '<h4 class="sub">Локальные модели</h4>' + localBlock(c);
  else h += '<p class="hint">Локальные модели сейчас не используются. <button class="btn ghost sm" data-act="showlocal">Показать</button></p>';
  return h + advBlock(c) + netBlock(c);
}
function tabVoice(c) {
  const V = S.voices; if (!V) return '<p class="hint">Загрузка…</p>';
  const prof = c.voice_profile || 'jarvis', chosen = (c.voice_models || {})[prof] || {}, P = V.profiles[prof];
  let h = `<div class="sec"><div class="field"><label>Озвучивать ответы</label>${sw('voice_enabled', c.voice_enabled)}</div></div>`;
  h += `<div class="sec"><h4>Голос</h4><div class="cards">${Object.entries(V.profiles).map(([k, v]) => `<button class="card ${k === prof ? 'on' : ''}" data-act="profile" data-id="${k}"><b>${esc(v.label)}</b><span>${{ jarvis: 'сдержанный британский тон, лёгкий цифровой отзвук', friday: 'мягкий женский голос с ирландским акцентом', ultron: 'низкий голос с металлом и эхом' }[k]}</span></button>`).join('')}</div></div>`;
  h += `<div class="sec"><h4>Движок</h4>`;
  if (!V.engine) h += `<div class="banner">Движок Piper не установлен — говорит стандартный голос Windows.${V.windows ? '<br><br><button class="btn sm" data-act="engine">Установить Piper (~20 МБ)</button>' : ''}<div class="bar" data-vprog="engine" style="margin-top:10px"><i></i></div></div>`;
  else h += `<p class="hint">Piper установлен — голоса работают офлайн.</p>`;
  h += `</div>`;
  for (const lang of ['ru', 'en']) {
    const list = V.catalog.filter(v => v.lang === lang), cur = chosen[lang] || P[lang];
    const opts = list.map(v => [v.id, v.label + (v.installed ? '' : ' — не скачан')]).concat(V.custom.map(n => [n, n + ' (свой)']));
    const info = list.find(v => v.id === cur), notInst = info && !info.installed;
    h += `<div class="field"><label>${lang === 'ru' ? 'Русская речь' : 'Английская речь'}</label><div style="display:flex;gap:8px;align-items:center"><select data-vm="${lang}">${opts.map(([v, l]) => `<option value="${esc(v)}" ${v === cur ? 'selected' : ''}>${esc(l)}</option>`).join('')}</select>${notInst ? `<button class="btn sm" data-act="getvoice" data-id="${esc(cur)}">Скачать</button>` : ''}</div></div>`;
    if (notInst) h += `<div class="bar" data-vprog="${esc(cur)}" style="margin:0 0 8px"><i></i></div>`;
  }
  h += `<div class="sec" style="margin-top:20px"><h4>Звучание</h4>
   <div class="field"><label>Скорость</label><div>${rng('voice_speed', c.voice_speed, .7, 1.4, .05)}</div></div>
   <div class="field"><label>Тембр, полутоны<small>Ниже — глубже</small></label><div>${rng('voice_pitch', c.voice_pitch, -6, 6, .5)}</div></div>
   <div class="field"><label>Эффект голоса<small>Цифровой отзвук Джарвиса, металл Альтрона. 0 — чистый голос</small></label><div>${rng('voice_fx', c.voice_fx, 0, 1.5, .05)}</div></div>
   <div class="field"><label>Громкость голоса</label><div>${rng('voice_volume', c.voice_volume, .2, 1, .05)}</div></div>
   <div class="field"><label>Читать вслух не больше предложений<small>Остальное остаётся в чате. Код и команды вслух не читаются никогда</small></label><div>${rng('voice_max_sentences', c.voice_max_sentences, 1, 12, 1)}</div></div>
   <button class="btn" data-act="testvoice">Проверить голос</button></div>`;
  h += `<div class="sec"><h4>Свой голос Piper</h4><div class="field"><input type="text" id="customVoice" placeholder="https://…/голос.onnx" style="flex:1"><button class="btn sm" data-act="customvoice">Скачать</button></div><div class="bar" data-vprog="custom"><i></i></div><p class="hint">Рядом должен лежать файл с тем же именем и окончанием .onnx.json. Любую модель можно взять на huggingface.co (Piper voices) — например, фанатский голос Джарвиса, если найдёте проверенный.</p></div>`;
  return h;
}
function tabListen(c) {
  return `<div class="sec"><div class="field"><label>Микрофон</label>${sel('mic_device', c.mic_device ?? '', [['', 'По умолчанию']].concat(S.mics.map(m => [m.id, m.name])), 'micid')}</div>
  <div class="field"><label>Как говорить<small>«По голосу» — микрофон слушает сам. «Кнопкой» — удерживайте кнопку микрофона (или F2) и говорите: самый надёжный вариант, если автоматика не срабатывает</small></label>${sel('mic_mode', c.mic_mode, [['auto', 'По голосу'], ['ptt', 'Удерживая кнопку']])}</div>
  <div class="field"><label>Когда реагировать<small>«На любую речь» — проще всего проверить. «По имени» — фраза должна начинаться с имени, потом 25 секунд можно без него</small></label>${sel('wake_mode', c.wake_mode, [['off', 'На любую речь'], ['name', 'По имени']])}</div>
  <div class="field"><label>Звуковые сигналы<small>Короткий сигнал, когда ассистент вас услышал</small></label>${sw('sounds', c.sounds)}</div>
  <div class="field"><label>Язык распознавания</label>${sel('stt_language', c.stt_language, [['ru', 'Русский'], ['uk', 'Українська'], ['en', 'English'], ['auto', 'Автоопределение']])}</div>
  <div class="field"><label>Движок распознавания<small>«Google» точнее всего понимает русскую речь, но звук фраз уходит в облако Google и нужен интернет. «Whisper» работает полностью локально. Если Google недоступен, включается Whisper.</small></label>${sel('stt_engine', c.stt_engine, [['google', 'Google (облако, точнее)'], ['whisper', 'Whisper (локально)']])}</div>
  <div class="field"><label>Модель Whisper<small>Скачивается при первом включении микрофона. Работает на процессоре и не занимает видеопамять</small></label>${sel('stt_model', c.stt_model, [['tiny', 'tiny — быстро, неточно'], ['base', 'base'], ['small', 'small — рекомендуем'], ['medium', 'medium — точно, медленно'], ['large-v3-turbo', 'large-v3-turbo — очень точно, нужна видеокарта']])}</div>
  <div class="field"><label>Где считать<small>На видеокарте быстрее, но съедает ~1 ГБ видеопамяти</small></label>${sel('stt_device', c.stt_device, [['cpu', 'Процессор'], ['cuda', 'Видеокарта (CUDA)']])}</div></div>
  <div class="sec"><h4>Проверка микрофона</h4>
  <p class="hint">Нажмите и скажите любую фразу в течение 4 секунд. Покажет, какое устройство работает, слышен ли звук и что распознано.</p><br>
  <button class="btn" data-act="mictest">Проверить микрофон</button> <button class="btn ghost" data-act="openlog">Открыть журнал</button>
  <div id="micResult" class="banner ok mic-res" style="margin-top:14px" hidden></div></div>`;
}
function tile(act, id, label, pv, on, cls = '') { return `<button type="button" class="avopt ${cls} ${on ? 'on' : ''}" data-act="${act}" data-id="${id}"><canvas class="pv" data-pv="${pv}"></canvas><span>${esc(label)}</span></button>`; }
function tabLook(c) {
  const type = c.avatar_type || 'reactor', shape = c.reactor_shape || 'auto', fk = c.face_kind || 'auto';
  let h = `<div class="sec tight"><h4>Аватар</h4><div class="avgrid">${[['reactor', 'Реактор'], ['sphere', 'Сфера из точек'], ['face', 'Лицо'], ['facesphere', 'Лицо + сфера']].map(([k, n]) => tile('atype', k, n, 'type:' + k, type === k)).join('')}</div></div>`;
  h += `<div class="field"><label>Анимация аватара</label>${sw('avatar_animated',c.avatar_animated!==false)}</div>`;
  if (type === 'reactor') {
    h += `<div class="sec tight"><h4>Форма реактора</h4><div class="avgrid sm">${[['auto', 'Авто по голосу'], ['aurora','Аврора'], ['jarvis', 'Реактор'], ['friday', 'Мягкие кольца'], ['ultron', 'Шестигранник']].map(([k, n]) => tile('rshape', k, n, 'shape:' + k, shape === k, 'sm')).join('')}</div></div>`;
  } else if (type === 'sphere') {
    h += `<p class="hint">Шар из точек: в покое дышит, при прослушивании по нему бежит волна, при размышлении сканирует меридианом, при речи вздымается волнами.</p>`;
  } else {
    h += `<div class="sec tight"><h4>Лицо</h4><div class="avgrid sm">${['auto', 'smile', 'cat', 'calm', 'happy', 'robot', 'cool', 'wow', 'kawaii', 'sad'].map(k => tile('face', k, FACE_NAMES[k], 'face:' + k, fk === k, 'sm')).join('')}</div>
    <p class="hint">${fk === 'auto' ? 'Авто: лицо меняется по смыслу сказанного — радость, удивление, шутка, грусть, команда.' : 'Лицо не меняется, что бы ассистент ни говорил.'}</p></div>`;
  }
  h += `<div class="sec tight"><h4>Цвет</h4><div class="themes sm">${Object.entries(THEMES).map(([k, [n, a, b]]) => `<button class="theme ${c.theme === k ? 'on' : ''}" data-act="theme" data-id="${k}"><i style="background:linear-gradient(120deg,${a},${b})"></i><span>${n}</span></button>`).join('')}</div>
  <div class="field c"><label>Свой цвет акцента</label><div style="display:flex;gap:8px"><input type="color" id="accentPick" value="${c.accent || THEMES[c.theme || 'arc'][1]}"><button class="btn ghost sm" data-act="resetaccent">Сбросить</button></div></div></div>`;
  return h;
}
function tabMe(c) {
  return `<div class="sec"><h4>Основное</h4>
  ${menuLanguageField()}
  <div class="field"><label>Язык ответов</label>${sel('language', c.language, [['ru', 'Русский'], ['en', 'English']])}</div>
  <div class="field"><label>Город для погоды</label><input type="text" data-cfg="city" data-t="str" value="${esc(c.city)}"></div>
  <div class="field"><label>Спрашивать перед командами в консоли<small>Опасные команды (удаление, форматирование, выключение) спрашиваются всегда</small></label>${sw('confirm_commands', c.confirm_commands)}</div></div>
  <div class="sec"><h4>Журнал диалога</h4>
  <div class="field"><label>Записывать диалог<small>Запросы, ответы, мысли модели, вызовы функций и автоматические пометки «врёт / бредит / сделал не так». Папка logs/, хранится 14 дней</small></label>${sw('chat_log', c.chat_log)}</div>
  <p class="hint">Под каждым ответом при наведении есть кнопки «бред / врёт / не так» — нажмите, и этот ответ попадёт в файл проблем.</p><br>
  <div class="row-btns"><button class="btn sm" data-act="openchat">Открыть диалог</button> <button class="btn ghost sm" data-act="openproblems">Только проблемы</button> <button class="btn ghost sm" data-act="openlogdir">Папка logs</button></div></div>
  <div class="sec"><h4>Свои приложения</h4><p class="hint">Файл apps.json: название → путь к программе. Тогда «открой название» запустит её.</p><br><button class="btn ghost sm" data-act="appsfile">Открыть apps.json</button></div>`;
}

/* ---------- персонаж ---------- */
const VOICE_OPTS = [['', 'Не менять голос'], ['jarvis', 'Джарвис'], ['friday', 'Пятница'], ['ultron', 'Альтрон']];
function tabPersona(c) {
  const P = S.pers; if (!P) return '<p class="hint">Загрузка…</p>';
  const e = S.pedit || (S.pedit = { ...(P.list.find(p => p.id === P.current) || P.list[0]) });
  const tiles = P.list.map(p => `<button type="button" class="pt ${p.id === P.current ? 'on' : ''}" data-act="pselect" data-id="${esc(p.id)}"><b>${esc(p.name)}</b><span>${p.preset ? (p.edited ? 'заготовка · изменена' : 'заготовка') : 'свой'}</span></button>`).join('')
    + `<button type="button" class="pt add" data-act="pnew"><b>＋</b><span>Копия как новый</span></button>`;
  return `<div class="sec"><h4>Кто со мной говорит</h4><div class="pgrid">${tiles}</div>
  <p class="hint">Персонаж — это имя и характер (системный промт). Выбор очищает текущий диалог, чтобы прежний тон не мешал.</p></div>
  <div class="sec"><h4>Редактор персонажа</h4><div class="stack">
    <label>Имя — на него я откликаюсь голосом</label><input type="text" id="pName" value="${esc(e.name)}">
    <label>Как обращаться к вам (можно пусто)</label><input type="text" id="pTitle" value="${esc(e.title || '')}">
    <label>Голос при выборе этого персонажа</label><select id="pVoice">${VOICE_OPTS.map(([v, l]) => `<option value="${v}" ${v === (e.voice || '') ? 'selected' : ''}>${l}</option>`).join('')}</select>
    <label>Системный промт — характер и манера речи</label><textarea class="in big" id="pPrompt">${esc(e.prompt)}</textarea>
    <p class="hint">Описывайте только характер. Правила (короткие ответы для озвучки, вызов функций, язык) добавляются автоматически. Можно писать по-русски или по-английски.</p>
    <div class="row-btns"><button class="btn sm" data-act="psave">Сохранить</button>
    ${e.preset && e.edited ? '<button class="btn ghost sm" data-act="preset">Сбросить к заготовке</button>' : ''}
    ${!e.preset ? '<button class="btn ghost sm danger" data-act="pdel">Удалить персонажа</button>' : ''}</div>
  </div></div>
  <div class="sec"><h4>Дополнительные указания</h4><textarea class="in" data-cfg="extra_prompt" data-t="str" placeholder="Для любого персонажа. Например: шути чаще, отвечай ещё короче">${esc(c.extra_prompt)}</textarea></div>`;
}

/* ---------- быстрые команды ---------- */
const ACT = {
  open_url: { l: 'Открыть ссылку', f: [['url', 'Ссылка', 'text', '']] },
  launch: { l: 'Запустить программу', f: [['target', 'Название или путь', 'text', '']] },
  play_youtube: { l: 'Включить на ютубе', f: [['query', 'Что ({query} — из фразы)', 'text', '{query}']] },
  play_music: { l: 'Включить музыку', f: [['query', 'Что (пусто — просто музыку)', 'text', '']] },
  search: { l: 'Поиск в интернете', f: [['query', 'Запрос', 'text', '{query}']] },
  hotkey: { l: 'Нажать клавиши', f: [['keys', 'Например ctrl+shift+t', 'text', '']] },
  type: { l: 'Напечатать текст', f: [['text', 'Текст', 'text', '']] },
  click: { l: 'Клик мышью', f: [['x', 'X', 'number', 0], ['y', 'Y', 'number', 0], ['button', 'Кнопка', 'select:left,right,middle', 'left'], ['double', 'Двойной', 'check', false]] },
  scroll: { l: 'Прокрутка', f: [['amount', 'Щелчков (минус — вниз)', 'number', -5]] },
  wait: { l: 'Пауза', f: [['seconds', 'Секунд', 'number', 1]] },
  volume: { l: 'Громкость', f: [['level', '0–100', 'number', 50]] },
  mute: { l: 'Звук', f: [['muted', 'Выключить звук', 'check', true]] },
  media: { l: 'Медиа', f: [['action', 'Действие', 'select:play_pause,next,prev', 'play_pause']] },
  window: { l: 'Окно', f: [['op', 'Что сделать', 'select:minimize,maximize,restore,close', 'minimize']] },
  focus: { l: 'Перейти в окно', f: [['name', 'Часть заголовка или программа', 'text', '']] },
  power: { l: 'Питание', f: [['op', 'Операция', 'select:lock,sleep,shutdown,restart,logoff', 'lock']] },
  cmd: { l: 'Команда PowerShell', f: [['command', 'Команда', 'text', '']] },
  speak: { l: 'Сказать вслух', f: [['text', 'Фраза', 'text', '']] },
};
const defAct = t => { const a = { type: t }; (ACT[t] ? ACT[t].f : []).forEach(([k, , , d]) => a[k] = d); return a; };
const blankCmd = () => ({ id: '', name: 'Новая команда', phrases: [''], actions: [], confirm: false, enabled: true, when: { proc: '', title: '' }, say: '' });
function actRow(a, i) {
  const d = ACT[a.type] || { f: [] };
  const fields = d.f.map(([k, lab, t]) => {
    const v = a[k] ?? '';
    if (t === 'check') return `<label><span>${lab}</span><input type="checkbox" data-ai="${i}" data-af="${k}" ${a[k] ? 'checked' : ''}></label>`;
    if (t.startsWith('select:')) return `<label><span>${lab}</span><select data-ai="${i}" data-af="${k}">${t.slice(7).split(',').map(o => `<option ${o === v ? 'selected' : ''}>${o}</option>`).join('')}</select></label>`;
    return `<label><span>${lab}</span><input type="${t === 'number' ? 'number' : 'text'}" data-ai="${i}" data-af="${k}" value="${esc(v)}"></label>`;
  }).join('');
  return `<div class="act-row"><select data-atype="${i}">${Object.entries(ACT).map(([k, x]) => `<option value="${k}" ${k === a.type ? 'selected' : ''}>${x.l}</option>`).join('')}</select><div class="ps">${fields}</div>
  <div style="display:flex;gap:4px"><button type="button" class="btn ghost sm" data-act="aup" data-id="${i}" title="Выше">↑</button><button type="button" class="btn ghost sm" data-act="adown" data-id="${i}" title="Ниже">↓</button><button type="button" class="btn ghost sm danger" data-act="adel" data-id="${i}" title="Убрать">✕</button></div></div>`;
}
function cmdEditor() {
  const e = S.cmdEdit, w = e.when || {};
  return `<div class="sec"><h4>${e.id ? 'Редактирование команды' : 'Новая команда'}</h4><div class="stack">
    <label>Название</label><input type="text" data-ce="name" value="${esc(e.name)}">
    <label>Фразы — по одной в строке</label><textarea class="in" data-ce="phrases" placeholder="игровой режим&#10;включи [песню] {query} на ютубе">${esc(e.phrases.join('\n'))}</textarea>
    <p class="hint">Шаблоны: <b>(а|б)</b> — один из вариантов, <b>[слово]</b> — необязательно, <b>{query}</b> — любой текст (его можно вставить в действия). Команды можно соединять словами «и», «потом».</p>
    <label>Ответ вслух (необязательно)</label><input type="text" data-ce="say" value="${esc(e.say || '')}" placeholder="Например: Игровой режим включён">
  </div></div>
  <div class="sec"><h4>Действия по порядку</h4>${e.actions.map(actRow).join('') || '<p class="hint">Пока пусто. Добавьте действие ниже или нажмите «Записать действия» в списке команд.</p>'}
    <div class="row-btns"><select id="addActType">${Object.entries(ACT).map(([k, x]) => `<option value="${k}">${x.l}</option>`).join('')}</select><button class="btn ghost sm" data-act="aadd">＋ Добавить действие</button></div></div>
  <div class="sec"><h4>Условия</h4>
    <div class="field c"><label>Спрашивать подтверждение<small>Перед выполнением покажет окно (можно ответить голосом «да»/«нет»)</small></label><label class="sw"><input type="checkbox" data-ce="confirm" ${e.confirm ? 'checked' : ''}><i></i></label></div>
    <div class="field c"><label>Только в программе<small>Имя процесса, например chrome. Пусто — везде</small></label><input type="text" data-ce="proc" value="${esc(w.proc || '')}"></div>
    <div class="field c"><label>Или если в заголовке окна есть<small>Например youtube</small></label><input type="text" data-ce="title" value="${esc(w.title || '')}"></div>
    <div class="row-btns"><button class="btn ghost sm" data-act="detect">Определить окно (через 3 секунды)</button><span class="hint" id="detectOut"></span></div></div>
  <div class="row-btns"><button class="btn" data-act="csave">Сохранить</button><button class="btn ghost" data-act="crun">Проверить действия</button><button class="btn ghost" data-act="ccancel">Отмена</button></div>`;
}
function tabCmd(c) {
  const C = S.cmd; if (!C) return '<p class="hint">Загрузка…</p>';
  if (S.cmdEdit) return cmdEditor();
  const recBanner = S.rec ? `<div class="rec-banner"><i></i><div style="flex:1"><b>Идёт запись</b> · действий: <span id="recCount">${S.rec.n || 0}</span><div class="hint">Переключитесь в нужную программу и выполните действия. Остановить: F8 или кнопка.</div></div><button class="btn sm" data-act="recstop">Стоп</button></div>` : '';
  const user = C.user.map(u => `<div class="cmd-row ${u.enabled ? '' : 'off'}"><div class="nm">${esc(u.name)}${u.confirm ? '<span class="badge tight">спрашивает</span>' : ''}</div><div class="meta">${esc(u.phrases.join(' · '))} — действий: ${u.actions.length}</div>
    <div class="acts"><label class="sw"><input type="checkbox" data-act="ctog" data-id="${esc(u.id)}" ${u.enabled ? 'checked' : ''}><i></i></label><button class="btn ghost sm" data-act="cedit" data-id="${esc(u.id)}">Изменить</button><button class="btn ghost sm danger" data-act="cdel" data-id="${esc(u.id)}">✕</button></div></div>`).join('');
  const packs = C.packs.map(p => `<div class="pack ${p.on ? '' : 'off'}"><div class="pack-head"><div class="t"><b>${esc(p.name)}</b><small>${esc(p.desc)}</small></div><span class="hint">${p.commands.length}</span>
    <button type="button" class="btn ghost sm" data-act="pshow" data-id="${esc(p.id)}">${S.open['pk-' + p.id] ? 'Скрыть' : 'Команды'}</button><label class="sw"><input type="checkbox" data-act="ptog" data-id="${esc(p.id)}" ${p.on ? 'checked' : ''}><i></i></label></div>
    <div ${S.open['pk-' + p.id] ? '' : 'hidden'}>${p.commands.map(k => `<div class="pk-cmd"><b>${esc(k.name)}</b>${k.danger ? '<span class="badge tight">спрашивает</span>' : ''}${k.when ? '<span class="badge rec">по окну</span>' : ''}<span class="ph" title="${esc(k.phrases.join(' · '))}">${esc(k.phrases[0])}</span><label class="sw"><input type="checkbox" data-act="kcmdtog" data-id="${esc(k.id)}" ${k.on ? 'checked' : ''}><i></i></label></div>`).join('')}</div></div>`).join('');
  return `${recBanner}<div class="sec"><h4>Основное</h4>
  <div class="field"><label>Быстрые команды<small>Фразы из паков и «Моих команд» выполняются мгновенно, без нейросети. Не узнана — отвечает модель.</small></label>${sw('cmd_enabled', c.cmd_enabled)}</div>
  <div class="field"><label>Спрашивать перед опасным<small>Выключение, перезагрузка, спящий режим, выход. Отвечать можно кнопкой или голосом: «да» / «нет»</small></label>${sw('cmd_confirm_danger', c.cmd_confirm_danger)}</div>
  <div class="field"><label>Что значит «включи музыку»</label>${sel('music_source', c.music_source, [['youtube', 'YouTube / YouTube Music'], ['spotify', 'Spotify'], ['yandex', 'Яндекс Музыка'], ['media', 'Продолжить текущее воспроизведение'], ['custom', 'Своя ссылка']])}</div>
  ${c.music_source === 'custom' ? `<div class="field"><label>Ссылка<small>{query} заменится названием песни</small></label><input type="text" data-cfg="music_url" data-t="str" value="${esc(c.music_url || '')}"></div>` : ''}
  <div class="field"><label>Агент: смотреть на экран и управлять мышью<small>Только для больших моделей (облако или 7B+ с функциями); для кликов по картинке нужна модель со зрением. Каждую задачу спросит разрешение.</small></label>${sw('agent_desktop', c.agent_desktop)}</div></div>
  <div class="sec"><h4>Проверить фразу</h4><div style="display:flex;gap:8px"><input type="text" id="testPhrase" style="flex:1" placeholder="включи песню So Perfect на ютубе и поставь громкость 50"><button class="btn sm" data-act="ctest">Проверить</button></div><div id="testOut"></div><p class="hint">Показывает, что произойдёт, но ничего не выполняет.</p></div>
  <div class="sec"><h4>Мои команды</h4>${user || '<p class="hint">Пока нет своих команд.</p>'}
    <div class="row-btns"><button class="btn sm" data-act="cnew">＋ Новая команда</button><button class="btn ghost sm" data-act="recstart">● Записать действия</button><button class="btn ghost sm" data-act="cexamples">Добавить примеры сценариев</button></div></div>
  <div class="sec"><h4>Паки команд</h4>${packs}</div>`;
}

/* ===== sched+src: расписание, таймеры, источники ===== */
const DAYN = ['Пн', 'Вт', 'Ср', 'Чт', 'Пт', 'Сб', 'Вс'];
const EDITIONS = [['UA:ru', 'Украина (русский)'], ['UA:uk', 'Украина (украинский)'], ['RU:ru', 'Россия'], ['PL:pl', 'Польша'], ['DE:de', 'Германия'], ['GB:en', 'Великобритания'], ['US:en', 'США']];
function leftTxt(sec) {
  sec = Math.max(0, Math.ceil(sec)); const h = Math.floor(sec / 3600), m = Math.floor(sec % 3600 / 60), r = sec % 60;
  if(english())return h?h+' h '+m+' min':m?m+' min '+r+' s':r+' s';
  return h ? `${h} ч ${String(m).padStart(2, '0')} мин` : m ? `${m} мин ${String(r).padStart(2, '0')} с` : `${r} с`;
}
function timersHtml() {
  const D = S.sched; if (!D) return '';
  if (!D.timers.length) return '<p class="hint">Активных таймеров нет. Скажите «поставь таймер на 10 минут» или «напомни через час позвонить маме».</p>';
  return D.timers.map(t => `<div class="cmd-row"><div class="nm">${esc(t.label || tr('Таймер'))}<span class="badge rec">${t.kind === 'reminder' ? 'напоминание' : 'таймер'}</span></div><div class="meta">${esc(english()?new Date(t.due*1000).toLocaleString('en-GB',{dateStyle:'short',timeStyle:'short'}):t.when)} · ${english()?'remaining':'осталось'} <b data-due="${t.due}">${leftTxt(t.due - Date.now() / 1000)}</b></div>
    <div class="acts"><button type="button" class="btn ghost sm danger" data-act="tdel" data-id="${esc(t.id)}" title="Отменить">✕</button></div></div>`).join('');
}
function jobsHtml() {
  const D = S.sched; if (!D) return '';
  if (!D.jobs.length) return '<p class="hint">Расписание пустое. Добавьте задачу ниже или скажите «каждый день в 9 утра открывай почту».</p>';
  return D.jobs.map(j => `<div class="cmd-row ${j.enabled ? '' : 'off'}"><div class="nm">${esc(j.time)} · ${esc(english()&&!j.date?j.days.map(i=>tr(DAYN[i])).join(', '):j.when)}</div><div class="meta">${esc(j.name)} — ${esc(j.target)}</div>
    <div class="acts">${j.date?'':'<button type="button" class="btn ghost sm" data-edit="'+esc(j.id)+'">Изменить</button>'}<label class="sw"><input type="checkbox" aria-label="Включить задачу" data-act="jtog" data-id="${esc(j.id)}" ${j.enabled ? 'checked' : ''}><i></i></label><button type="button" class="btn ghost sm" data-act="jrun" data-id="${esc(j.id)}" title="Выполнить сейчас">▶</button><button type="button" class="btn ghost sm danger" data-act="jdel" data-id="${esc(j.id)}" title="Удалить">✕</button></div></div>`).join('');
}
const schedule=window.schedulePanel({$,S,api,ui,esc,timersHtml,jobsHtml,DAYN});
function tabSched(){return schedule.render();}

function tabSrc(c) {
  const X = S.srcx; if (!X) return '<p class="hint">Загрузка…</p>';
  const feeds = (c.news_feeds || []).map(f => `${f.name} | ${f.url}`).join('\n');
  const tg = (c.tg_channels || []).map(f => `${f.name} | ${f.channel}`).join('\n');
  return `<div class="sec"><h4>Поиск по источникам</h4><p class="hint">Спросите: «что говорит Википедия про квантовую физику», «последние новости про космос», «что пишут в канале …», «что нового на Hacker News». Ассистент возьмёт данные из источника и перескажет их, назвав источник.</p></div>
  <div class="sec"><h4>Новости</h4>
    <div class="field"><label>Редакция Google News<small>Страна и язык главных новостей и поиска по новостям</small></label>${sel('news_edition', c.news_edition, EDITIONS)}</div>
    <label>Свои RSS-ленты — по одной в строке: «Название | адрес»</label>
    <textarea class="in" id="srcFeeds" placeholder="BBC News | https://feeds.bbci.co.uk/news/rss.xml">${esc(feeds)}</textarea>
    <p class="hint">Название можно произносить частично: «новости из ленты BBC».</p></div>
  <div class="sec"><h4>Telegram-каналы</h4>
    <label>Каналы — по одному в строке: «Как называть | имя_канала»</label>
    <textarea class="in" id="srcTg" placeholder="News | durov">${esc(tg)}</textarea>
    <p class="hint">Работает для публичных каналов с веб-страницей t.me/s/имя. Имя можно писать как @имя или ссылкой. Закрытые каналы недоступны.</p></div>
  <div class="sec"><h4>Википедия</h4>
    <div class="field"><label>Язык статей<small>Если статьи нет, ищет в английской</small></label>${sel('wiki_lang', c.wiki_lang, [['auto', 'Как язык ассистента'], ['ru', 'Русский'], ['uk', 'Украинский'], ['en', 'Английский']])}</div></div>
  <div class="sec"><h4>X (Twitter)</h4>
    <p class="hint">У X нет открытого доступа без входа, поэтому поиск возможен только через официальный API с токеном (Bearer token на developer.x.com; доступ платный, зависит от тарифа). Без токена источник отключён. Токен хранится в зашифрованном виде.</p>
    ${X.x_has ? `<div class="field c"><label>Токен сохранён<small>${esc(X.x_mask)}</small></label><button class="btn ghost sm danger" data-act="xdel">Удалить</button></div>`
      : `<div style="display:flex;gap:8px"><input type="password" id="xKey" style="flex:1" placeholder="Bearer token"><button class="btn sm" data-act="xsave">Сохранить</button></div>`}</div>
  <div class="sec"><h4>Проверить источник</h4>
    <div class="row-btns"><select id="tsSrc"><option value="wikipedia">Википедия</option><option value="news">Новости</option><option value="telegram">Telegram-канал</option><option value="hackernews">Hacker News</option><option value="x">X</option></select><input type="text" id="tsQ" placeholder="запрос" style="flex:1"><input type="text" id="tsCh" placeholder="канал / лента / @имя" style="width:180px"><button class="btn sm" data-act="srctest">Проверить</button></div>
    <pre class="out" id="tsOut" style="white-space:pre-wrap;margin-top:8px"></pre></div>`;
}
function parseLines(txt, key) {
  return txt.split('\n').map(l => l.trim()).filter(Boolean).map(l => {
    if (!l.includes('|')) l = (key === 'url' ? ((l.match(/https?:\/\/([^\/]+)/) || [, 'лента'])[1]) : l.replace(/^@/, '')) + ' | ' + l;
    const [a, ...r] = l.split('|'); return { name: a.trim(), [key]: r.join('|').trim() };
  }).filter(x => x.name && x[key]);
}
$('#tabContent').addEventListener('change', async e => {
  const t = e.target;
  if (t.id === 'srcFeeds') { await patch({ news_feeds: parseLines(t.value, 'url') }); ui.toast('Ленты сохранены', 'ok'); }
  if (t.id === 'srcTg') { await patch({ tg_channels: parseLines(t.value, 'channel') }); ui.toast('Каналы сохранены', 'ok'); }
});
$('#tabContent').addEventListener('click', async e => {
  const b = e.target.closest('[data-act]'); if (!b) return; const id = b.dataset.id;
  const refresh = schedule.refresh;
  switch (b.dataset.act) {
    case 'tdel': refresh(await api.cancel_timer(id)); break;
    case 'jtog': refresh(await api.toggle_job(id, b.checked)); break;
    case 'jrun': await api.run_job_now(id); ui.toast(tr('Запускаю…'), 'info'); break;
    case 'jdel': if (confirm(tr('Удалить задачу из расписания?'))) {
      refresh(await api.delete_job(id)); if($('#jobForm')?.dataset.jobId===id) schedule.edit(null);
    } break;
    case 'xsave': { const v = $('#xKey').value.trim(); if (!v) break; await api.set_api_key('x_bearer', v); S.srcx = await api.sources_state(); ui.toast('Токен сохранён', 'ok'); render(); break; }
    case 'xdel': await api.set_api_key('x_bearer', ''); S.srcx = await api.sources_state(); render(); break;
    case 'srctest': { const out = $('#tsOut'); out.textContent = tr('Запрашиваю…');
      out.textContent = await api.test_source($('#tsSrc').value, $('#tsQ').value.trim(), $('#tsCh').value.trim()); break; }
  }
});
setInterval(async () => {                       // отсчёт таймеров на открытой вкладке
  if (S.tab !== 'sched' || $('#overlay').hidden || !S.sched) return;
  document.querySelectorAll('#timerBox [data-due]').forEach(x => x.textContent = leftTxt(+x.dataset.due - Date.now() / 1000));
  if (Date.now() - (S.schedPoll || 0) < 3000) return; S.schedPoll = Date.now();
  const r = await api.sched_state(); if (!r || !r.timers) return;
  if (S.tab!=='sched') return;
  const changed = r.timers.map(t => t.id).join() !== S.sched.timers.map(t => t.id).join();
  const jobsChanged = JSON.stringify(r.jobs)!==JSON.stringify(S.sched.jobs);
  S.sched = r;
  if(jobsChanged && $('#jobBox')) $('#jobBox').innerHTML=jobsHtml();
  if (changed && $('#timerBox')) $('#timerBox').innerHTML = timersHtml();
  if(changed||jobsChanged)translatePanel($('#tabContent'));
}, 1000);
/* ===== /sched+src ===== */

async function recStart() {
  const r = await api.record_start(); if (r && r.error) return ui.toast(r.error, 'error');
  S.rec = { n: 0 }; render(); clearInterval(S.recTimer); S.recTimer = setInterval(recPoll, 600);
}
async function recPoll() {
  const r = await api.record_status(); const el = $('#recCount'); if (el) el.textContent = r.count || 0;
  if (!r.active) { clearInterval(S.recTimer); recDone(r.result || []); }
}
function recDone(acts) {
  S.rec = null;
  if (!acts.length) { ui.toast('Ничего не записано', 'info'); return render(); }
  S.cmdEdit = { ...blankCmd(), name: 'Записанная команда', actions: acts }; S.tab = 'cmd';
  if ($('#overlay').hidden) openSettings('cmd'); else render();
  ui.toast(`Записано действий: ${acts.length}. Задайте фразу и сохраните`, 'ok');
}

/* ---------- обработчики настроек ---------- */
$('#tabContent').addEventListener('change', async e => {
  const t = e.target;
  if (t.dataset.vm) { const prof = S.cfg.voice_profile || 'jarvis'; await patch({ voice_models: { [prof]: { [t.dataset.vm]: t.value } } }); return loadVoices(); }
  if (t.id === 'accentPick') return patch({ accent: t.value });
  if (t.dataset.modelRole) { const prov = t.dataset.prov, v = t.value.trim(); await patch(t.dataset.modelRole === 'smart' ? { cloud_models: { [prov]: v } } : { fast_model: v }); return; }
  const key = t.dataset.cfg; if (!key) return;
  let v = t.value;
  if (t.dataset.t === 'bool') v = t.checked; else if (t.dataset.t === 'num') v = parseFloat(v); else if (t.dataset.t === 'micid') v = v === '' ? null : parseInt(v);
  if (key === 'fast_provider') { await patch({ fast_provider: v, fast_model: v === 'ollama' ? '' : (provOf(v).fast || '') }); }
  else await patch({ [key]: v });
  if (key==="private"){log.innerHTML="";showEmpty();}
  if (key === 'music_source' || key === 'avatar_animated') return render();
  if (key === 'main_provider' || key === 'fast_provider') { S.prov = await api.provider_state(); if (v !== 'ollama' && !provOf(v).has_key && !provOf(v).optional_key) { S.open.keys = true; ui.toast('Добавьте API-ключ в разделе «API-ключи»', 'info'); } return loadModels(); }
  if (['auto_escalate', 'file_confirm', 'search_backend'].includes(key)) return;
  if (['vram_only', 'num_ctx', 'vram_override_gb', 'vram_manual', 'mem_mode', 'ram_use_gb'].includes(key)) loadModels();
});
$('#tabContent').addEventListener('input', e => {
  const t = e.target, E = S.cmdEdit; if (!E) return;
  if (t.dataset.ce) { const k = t.dataset.ce, v = t.type === 'checkbox' ? t.checked : t.value;
    if (k === 'phrases') E.phrases = v.split('\n'); else if (k === 'proc' || k === 'title') (E.when = E.when || {})[k] = v; else E[k] = v; }
  if (t.dataset.ai !== undefined) { const a = E.actions[+t.dataset.ai], k = t.dataset.af; a[k] = t.type === 'checkbox' ? t.checked : t.type === 'number' ? (t.value === '' ? 0 : parseFloat(t.value)) : t.value; }
});
$('#tabContent').addEventListener('change', e => { const t = e.target; if (t.dataset.atype !== undefined && S.cmdEdit) { S.cmdEdit.actions[+t.dataset.atype] = defAct(t.value); render(); } });
$('#tabContent').addEventListener('keydown', e => { if (e.key === 'Enter' && e.target.id === 'testPhrase') { e.preventDefault(); document.querySelector('[data-act="ctest"]').click(); } });
$('#tabContent').addEventListener('toggle', e => { if (e.target.dataset && e.target.dataset.k) S.open[e.target.dataset.k] = e.target.open; }, true);
$('#tabContent').addEventListener('input', e => {
  const t = e.target; if (t.type === 'range') { const o = $(`[data-out="${t.dataset.cfg}"]`); if (o) o.textContent = t.value; }
});
$('#tabContent').addEventListener('click', async e => {
  const lk = e.target.closest('[data-url]'); if (lk) { e.preventDefault(); return api.open_link(lk.dataset.url); }
  const b = e.target.closest('[data-act]'); if (!b) return;
  const id = b.dataset.id;
  switch (b.dataset.act) {
    case 'pselect': S.pers = await api.select_persona(id); S.pedit = null; S.cfg = await api.get_config(); applyLook(); refreshChips(); render(); break;
    case 'pnew': { const e = S.pedit || {}; const known = new Set(S.pers.list.map(p => p.id));
      S.pers = await api.save_persona({ name: (e.name || 'Персонаж') + ' (копия)', title: e.title || '', prompt: e.prompt || '', voice: e.voice || '' });
      const nid = (S.pers.list.find(p => !known.has(p.id)) || {}).id; if (nid) { S.pers = await api.select_persona(nid); S.cfg = await api.get_config(); applyLook(); refreshChips(); }
      S.pedit = null; render(); break; }
    case 'psave': { const e = S.pedit; const r = await api.save_persona({ id: e.id, name: $('#pName').value, title: $('#pTitle').value, voice: $('#pVoice').value, prompt: $('#pPrompt').value });
      S.pers = r; S.pedit = null; S.cfg = await api.get_config(); applyLook(); refreshChips(); ui.toast('Персонаж сохранён', 'ok'); render(); break; }
    case 'preset': S.pers = await api.reset_persona(S.pedit.id); S.pedit = null; S.cfg = await api.get_config(); applyLook(); render(); break;
    case 'pdel': if (confirm(english()?'Delete persona “'+S.pedit.name+'”?':'Удалить персонажа «' + S.pedit.name + '»?')) { S.pers = await api.delete_persona(S.pedit.id); S.pedit = null; S.cfg = await api.get_config(); applyLook(); refreshChips(); render(); } break;
    case 'ptog': S.cmd = await api.toggle_pack(id, b.checked); render(); break;
    case 'kcmdtog': S.cmd = await api.toggle_command(id, b.checked); break;
    case 'ctog': S.cmd = await api.toggle_command(id, b.checked); render(); break;
    case 'pshow': S.open['pk-' + id] = !S.open['pk-' + id]; render(); break;
    case 'cnew': S.cmdEdit = blankCmd(); render(); break;
    case 'cedit': S.cmdEdit = JSON.parse(JSON.stringify(S.cmd.user.find(u => u.id === id))); S.cmdEdit.when = S.cmdEdit.when || { proc: '', title: '' }; render(); break;
    case 'cdel': if (confirm(tr('Удалить команду?'))) { S.cmd = await api.delete_command(id); render(); } break;
    case 'cexamples': S.cmd = await api.add_examples(); render(); break;
    case 'ccancel': S.cmdEdit = null; render(); break;
    case 'csave': { const E = S.cmdEdit; E.phrases = E.phrases.map(x => x.trim()).filter(Boolean);
      if (!E.phrases.length) return ui.toast('Добавьте хотя бы одну фразу', 'error'); if (!E.actions.length) return ui.toast('Добавьте хотя бы одно действие', 'error');
      const r = await api.save_command(E); S.cmd = r.state; S.cmdEdit = null; ui.toast('Команда сохранена', 'ok'); render(); break; }
    case 'crun': api.run_command(S.cmdEdit); break;
    case 'aadd': S.cmdEdit.actions.push(defAct($('#addActType').value)); render(); break;
    case 'adel': S.cmdEdit.actions.splice(+id, 1); render(); break;
    case 'aup': { const A = S.cmdEdit.actions, i = +id; if (i > 0) { [A[i - 1], A[i]] = [A[i], A[i - 1]]; render(); } break; }
    case 'adown': { const A = S.cmdEdit.actions, i = +id; if (i < A.length - 1) { [A[i + 1], A[i]] = [A[i], A[i + 1]]; render(); } break; }
    case 'detect': { b.disabled = true; $('#detectOut').textContent = tr('Переключитесь на нужное окно… 3 секунды'); const w = await api.detect_window(); b.disabled = false;
      S.cmdEdit.when = { proc: w.proc || '', title: S.cmdEdit.when && S.cmdEdit.when.title || '' }; $('#detectOut').textContent = `Окно: ${w.proc} — ${w.title.slice(0, 50)}`; render(); break; }
    case 'ctest': { const t = $('#testPhrase').value.trim(); if (!t) break; const r = await api.test_phrase(t);
      $('#testOut').innerHTML = r.length ? r.map(x => `<div class="test-res"><span class="k">«${esc(x.part)}»</span> → ${x.kind === 'command' ? `команда <b>${esc(x.name)}</b>${x.danger ? ' <span class="badge tight">спросит подтверждение</span>' : ''}${Object.keys(x.slots).length ? ' · ' + esc(JSON.stringify(x.slots)) : ''}<br>${x.actions.map(esc).join('<br>')}` : x.kind === 'builtin' ? `встроенная функция <b>${esc(x.name)}</b>` : '<i>не распознано — ответит нейросеть</i>'}</div>`).join('') : '';
      translatePanel($('#testOut'));
      break; }
    case 'recstart': recStart(); break;
    case 'recstop': { clearInterval(S.recTimer); recDone(await api.record_stop()); break; }
    case 'pull': S.pull[id] = { status: tr('начинаю…'), d: 0, t: 0 }; api.pull_model(id); render(); break;
    case 'pullcustom': { const n = $('#customModel').value.trim(); if (n) { S.pull[n] = { status: tr('начинаю…'), d: 0, t: 0 }; api.pull_model(n); render(); } break; }
    case 'cancel': api.cancel_pull(id); break;
    case 'select': await api.select_model(id); break;
    case 'del': if (confirm(english()?'Delete '+id+' from disk?':'Удалить модель ' + id + ' с диска?')) await api.delete_model(id); break;
    case 'autopick': { b.disabled = true; const r = await api.auto_pick_model(); if (r && !r.ok) ui.toast(r.error, 'error'); else if (r) ui.toast(r.installed ? tr('Выбрана модель')+' ' + r.model : tr('Скачиваю')+' ' + r.model + '…', 'info'); loadModels(); break; }
    case 'rescan': { b.disabled = true; b.textContent = tr('Проверяю…'); S.models = await api.rescan_hardware(); render(); break; }
    case 'seg': await patch({ [b.dataset.key]: id }); if (['mem_mode'].includes(b.dataset.key)) loadModels(); else render(); break;
    case 'atype': await patch({ avatar_type: id }); render(); break;
    case 'rshape': await patch({ reactor_shape: id }); render(); break;
    case 'face': await patch({ face_kind: id }); render(); break;
    case 'dual': await patch({ dual_mode: id === '1' }); S.prov = await api.provider_state(); loadModels(); break;
    case 'showlocal': S.showLocal = true; render(); break;
    case 'savekey': { const inp = document.querySelector(`input[data-key="${id}"]`); if (inp && inp.value.trim()) { S.prov = await api.set_api_key(id, inp.value.trim()); ui.toast('Ключ сохранён', 'ok'); refreshChips(); render(); } break; }
    case 'delkey': S.prov = await api.set_api_key(id, ''); render(); break;
    case 'cmodels': { b.disabled = true; const r = await api.cloud_models(id); if (r.ok) { S.cloudModels[id] = r.models; ui.toast(`Моделей у провайдера: ${r.models.length}`, 'ok'); } else ui.toast(r.error, 'error'); render(); break; }
    case 'ptest': { const smart = id === 'smart', pid = smart ? S.cfg.main_provider : S.cfg.fast_provider; if (pid === 'ollama') { ui.toast('Это локальная модель — проверка не нужна', 'info'); break; }
      const model = smart ? ((S.cfg.cloud_models || {})[pid] || provOf(pid).smart) : (S.cfg.fast_model || provOf(pid).fast); b.disabled = true; b.textContent = '…';
      const r = await api.test_provider(pid, model); ui.toast(r.ok ? tr('Работает:')+' ' + r.msg : r.msg, r.ok ? 'ok' : 'error'); render(); break; }
    case 'startollama': b.textContent = tr('Запускаю…'); await api.start_ollama(); loadModels(); break;
    case 'profile': { await patch({ voice_profile: id }); loadVoices(); break; }
    case 'engine': api.install_engine(); b.disabled = true; b.textContent = tr('Скачиваю…'); break;
    case 'getvoice': api.install_voice(id); b.disabled = true; b.textContent = tr('Скачиваю…'); break;
    case 'customvoice': { const u = $('#customVoice').value.trim(); if (u) api.install_custom_voice(u); break; }
    case 'testvoice': api.test_voice(); break;
    case 'theme': await patch({ theme: id, accent: '' }); render(); break;
    case 'resetaccent': await patch({ accent: '' }); render(); break;
    case 'appsfile': api.open_apps_file(); break;
    case 'openlog': api.open_log(); break;
    case 'openchat': api.open_chatlog('dialog'); break;
    case 'openproblems': api.open_chatlog('problems'); break;
    case 'openlogdir': api.open_logdir(); break;
    case 'mictest': {
      const r = $('#micResult'); r.hidden = false; r.textContent = english()?'Speak now for four seconds. First use may require a model download.':'Говорите сейчас… (4 секунды; при первой проверке сначала загрузится модель речи)'; b.disabled = true;
      let res; try { res = await api.mic_test(); } catch (e) { res = { error: String(e) }; }
      b.disabled = false;
      const lines = [];
      if (res.error) lines.push(tr('Ошибка:')+' ' + res.error);
      else {
        if(english())lines.push('Device: '+res.device+' ('+res.sr+' Hz)', 'Peak: '+res.peak+' · RMS: '+res.rms+(res.peak<.01?' — silent':res.peak>.98?' — clipping':' — signal detected'));
        else {
        lines.push(`Устройство: ${res.device} (${res.sr} Гц)`);
        lines.push(`Уровень: пик ${res.peak}, средний ${res.rms}` + (res.peak < 0.01 ? ' — тишина' : res.peak > 0.98 ? ' — перегрузка, уменьшите усиление микрофона' : ' — сигнал есть'));
        }
        if (res.text !== undefined) lines.push(tr('Распознано:')+' ' + (res.text ? '«' + res.text + '»' : tr('(ничего)')));
        if (res.hint) lines.push(res.hint);
      }
      r.textContent = lines.join('\n'); r.className = 'banner mic-res ' + (res.error || res.hint ? '' : 'ok'); break;
    }
  }
});

/* ---------- запуск ---------- */
const workspace=window.workspace({S,api,ui,$,esc,md,sel,sw,rng,render,loadTab,patch,clearView:()=>{log.innerHTML='';showEmpty();}});
async function boot() {
  const d = await api.init();
  S.version=d.version;
  if(real())api.models_state().then(models=>{if(!S.models)S.models=models}).catch(()=>{});
  S.cfg = d.config || {}; setLocale(S.cfg.ui_language); renderTabs(); S.profiles = d.profiles || {};
  try { S.prov = await api.provider_state(); } catch (e) {}
  applyLook(); refreshChips(); micTitle();
  for (const m of (d.history || [])) { if (m.role === 'user') userMessage(add('msg user', esc(m.content), true),m.content); else { const el = mkAssistant(-1, m.content); finishAssistant(el); } }
  showEmpty(); scroll(true); if(!S.cfg.private)loadWeather();
  if(real() && !S.cfg.setup_done) openSettings("setup");
}
$('#uiLanguage').onchange=e=>changeMenuLanguage(e.target.value);
$('#tabContent').addEventListener('click',e=>{
  const b=e.target.closest('[data-menu-lang]');
  if(b)changeMenuLanguage(b.dataset.menuLang);
});
async function changeMenuLanguage(lang){
  if(lang===S.cfg.ui_language)return;
  const controls=document.querySelectorAll('#uiLanguage,[data-menu-lang]');
  controls.forEach(b=>b.disabled=true);
  try{
    await patch({ui_language:lang});
  }catch(error){
    setLocale(S.cfg.ui_language);
    ui.toast(String(error),'error');
    return;
  }finally{
    controls.forEach(b=>b.disabled=false);
  }
  setLocale(S.cfg.ui_language); applyLook(); refreshChips(); micTitle();
  clearEmpty();showEmpty();renderTabs();filterSettings();
  if(S.tab==='sched'){schedule.update();schedule.refresh(await api.sched_state());}
  if(S.tab==='cmd'&&!S.cmdEdit)await loadTab();
  if(['about','performance','look','me','model','voice','listen'].includes(S.tab))await loadTab();
};

const sayUI = (ru,en)=>english()?en:ru;
const recentErrors = new Map();
function syncMotion(){
  const hidden=S.hidden || document.hidden;
  const settings=!$('#overlay').hidden;
  if(document.body.classList.contains('inactive')!==!!hidden)document.body.classList.toggle('inactive',!!hidden);
  avatar.setPaused(hidden || settings || S.cfg.avatar_visible===false || (S.cfg.wide_chat && !document.body.classList.contains('mini')));
  for(const a of pvAvatars) a.setPaused(hidden || !settings || $('#tabContent').hidden);
}
document.addEventListener('visibilitychange',syncMotion);
new MutationObserver(syncMotion).observe(document.body,{attributes:true,attributeFilter:['class']});
new MutationObserver(syncMotion).observe($('#tabContent'),{attributes:true,attributeFilter:['hidden']});
function quickCommands(){
  const quick=$('#quick');
  quick.replaceChildren();
  for(const [label,request] of [
    [sayUI('Что ты умеешь?','What can you do?')],
    [sayUI('Дата','Date'),sayUI('Какое сегодня число?','What is the date today?')],
    [sayUI('Память','Memory'),sayUI('Сколько свободно памяти','System information')],
    [sayUI('Таймер','Timer'),sayUI('Поставь таймер на 10 минут','Set a timer for 10 minutes')]
  ]){
    const b=document.createElement('button');
    b.textContent=label;b.title=request||label;
    b.onclick=()=>{const i=$('#input');i.setRangeText(b.title,i.selectionStart,i.selectionEnd,'end');autosize();i.focus()};
    quick.append(b);
  }
}
function userMessage(el,text,files){
  el._raw=text;el._attachments=!!files?.length;
  const b=document.createElement('button');
  b.className='edit';b.textContent='Редактировать';el.append(b);translatePanel(el);
  b.onclick=()=>{
    const input=$('#input');
    if(input.value && !confirm(sayUI('Заменить черновик?','Replace your draft?')))return;
    input.value=text;autosize();input.focus();
    if(el._attachments)ui.toast(sayUI('Прикрепите файлы заново.','Attach the files again.'));
  };
}
function addRetry(m){
  let u=m.previousElementSibling;
  while(u && !u.matches('.msg.user'))u=u.previousElementSibling;
  if(!u?._raw || u._attachments || m.querySelector('.again'))return;
  const b=document.createElement('button');
  b.className='again';b.textContent='Повторить ответ';m.append(b);translatePanel(m);
  b.onclick=()=>{if(!S.busy)api.regenerate(u._raw)};
}
function prefButton(id,label){
  return '<button class="btn ghost sm" data-pref="'+id+'">'+label+'</button>';
}
function prefField(label,input,hint=''){
  return '<div class="field"><label>'+label+'<small>'+hint+'</small></label>'+input+'</div>';
}
function moreSettings(c){
  const t=sayUI;
  if(S.tab==='look')return '<div class="sec"><h4>'+t('Чат','Chat')+'</h4>'+
    prefField(t('Размер текста чата','Chat text size'),sel('text_size',c.text_size,[14,16,18,20,22].map(n=>[n,n+' px']),'num'))+
    prefField(t('Показывать аватар','Show avatar'),sw('avatar_visible',c.avatar_visible))+
    prefField(t('Чат на всю ширину','Full-width chat'),sw('wide_chat',c.wide_chat),t('Скрывает правую панель.','Hides the right panel.'))+'</div>';
  if(S.tab==='performance')return '<div class="sec"><h4>'+t('Нагрузка','Resource usage')+'</h4>'+
    prefField(t('Экономичный режим','Power saver'),sw('eco',c.eco),t('До 15 FPS, без фонового прогрева при запуске.','Caps rendering at 15 FPS and skips startup warm-up.'))+
    prefField(t('Частота кадров','Frame rate'),sel('avatar_fps',c.avatar_fps,[[0,t('Автоматически','Automatic')],[15,'15 FPS'],[30,'30 FPS'],[60,'60 FPS']],'num'),t('Авто — 30 в покое, до 60 при активности.','Auto uses 30 FPS at rest and up to 60 when active.'))+
    prefField(t('Выгружать Ollama через','Unload Ollama after'),sel('keep_alive',c.keep_alive,[1,5,15,30].map(n=>[n+'m',n+t(' мин',' min')])),t('После следующего запроса. Повторная загрузка займёт время.','Applies after the next request. Reloading takes time.'))+
    '</div><div class="sec"><h4>'+t('Предзагрузка при запуске','Preload at startup')+'</h4>'+
    prefField('Whisper',sw('preload_whisper',c.preload_whisper),t('Для скачанной модели на CPU при наличии свободной памяти.','For cached CPU models when memory is available.'))+
    prefField('Piper',sw('preload_piper',c.preload_piper),t('Ускоряет первую фразу при включённой озвучке.','Speeds up the first spoken reply when voice is enabled.'))+
    prefButton('free',t('Освободить память','Free memory'))+'</div>';
  if(S.tab==='about')return '<div class="sec"><h4>Assistant · '+esc(S.version)+'</h4><ul>'+
    [t('Управление FPS, предзагрузкой и памятью.','Frame rate, preloading and memory controls.'),
     t('Настраиваемый чат, быстрые команды и повтор ответа.','Adjustable chat, shortcuts and regeneration.'),
     t('Экспорт диалога и перенос настроек.','Chat export and portable preferences.')].map(v=>'<li>'+v+'</li>').join('')+
    '</ul>'+prefButton('folder',t('Открыть папку данных','Open data folder'))+'</div><div class="sec"><h4>'+t('Перенос настроек','Portable preferences')+'</h4><p class="hint">'+
    t('Оформление, язык, производительность и параметры моделей и речи. Без ключей, адресов, истории и команд.','Appearance, language, performance, model and speech preferences. Excludes keys, URLs, history and commands.')+'</p><div class="data-actions">'+
    prefButton('save',t('Экспорт JSON','Export JSON'))+prefButton('load',t('Импорт JSON','Import JSON'))+'</div></div>';
  return '';
}
document.addEventListener('click',async e=>{
  const b=e.target.closest('[data-pref],[data-export]');
  if(!b)return;
  const t=sayUI, action=b.dataset.pref, fmt=b.dataset.export;
  b.disabled=true;
  try{
    if(fmt){
      const content=Array.from(log.querySelectorAll('.msg.user,.msg.assistant')).filter(m=>m._raw).map(m=>{
        const role=m.matches('.user')?t('Вы','You'):t('Ассистент','Assistant');
        const files=Array.from(m.querySelectorAll('.achip'),a=>a.textContent).join(', ');
        return (fmt==='md'?'## ':'')+role+'\n\n'+m._raw+(files?'\n'+files:'');
      }).join('\n\n');
      if(!content)return ui.toast(t('В чате нет сообщений.','No messages to export.'));
      if(!await api.export_data(fmt,content))return;
    }else if(action==='folder')return await api.open_data();
    else if(action==='free'){
      const status=await api.release_memory();
      if(S.tab==='health')await loadTab();
      if(status==='busy')return ui.toast(t('Выключите микрофон и дождитесь окончания работы.','Turn off the microphone and wait for active work to finish.'));
      if(status==='partial')return ui.toast(t('Речевые модели выгружены. Проверьте соединение с Ollama.','Speech models released. Check the Ollama connection.'),'error');
    }else if(action==='save'){
      if(!await api.export_data('json'))return;
    }else{
      if(!confirm(action==='load'?t('Применить настройки из файла?','Apply preferences from a file?'):t('Сбросить параметры этого раздела?','Reset preferences in this section?')))return;
      const cfg=action==='load'?await api.import_settings():await api.reset_section(S.tab);
      if(!cfg)return;
      S.cfg=cfg;setLocale(cfg.ui_language);applyLook();refreshChips();micTitle();renderTabs();await loadTab();
    }
    ui.toast(t('Готово','Done'),'ok');
  }catch(err){
    ui.toast(action==='load'?t('Проверьте формат и значения в файле настроек.','Check the settings file format and values.'):t('Не удалось выполнить действие. ','Action failed. ')+err.message,'error');
  }finally{b.disabled=false}
});

const home=initHome({$,S,patch,openSettings,pttDown,pttUp,autosize});
let booted = false;
const go = () => { if (!booted) { booted = true; boot(); } };
addEventListener('pywebviewready', go);
if (real()) go();
else setTimeout(go, 2500);   // запасной вариант — открыто просто в браузере
})();
