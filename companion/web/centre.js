import { askCard, busy, call, chat, h, icon, markdown, on, say, statusText } from './ui.js';
const $ = (id) => document.getElementById(id), main = $('main');
let state = {}, timer = 0, current = '';

const PAGES = { talk: ['chat', 'Conversation', talk], memory: ['memory', 'Memory', memory], research: ['research', 'Research and files', research], day: ['day', 'My day', day],
  studio: ['studio', 'Studio', studio], tools: ['tools', 'Tools', tools], pc: ['pc', 'This PC', pc], settings: ['settings', 'Settings', settings] };

const page = (title, about, ...rest) => h('div', { class: 'page' }, h('div', { class: 'top' }, h('div', {}, h('h1', {}, title), about && h('p', {}, about))), ...rest);
const part = (title, ...rest) => h('section', { class: 'part' }, h('h2', {}, title), ...rest);
const list = (items, row, none) => (items.length ? h('ul', { class: 'list' }, items.map(row)) : h('p', { class: 'none' }, none));
const time = (iso) => { const d = new Date(iso); return isNaN(d) ? '' : d.toLocaleString([], { weekday: 'short', day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' }); };
const remove = (label, work) => h('button', { class: 'btn ghost round bad', 'aria-label': label, title: label, onclick: busy(async () => { await work(); await open(); }) }, icon('trash'));
const ask = (text) => async () => { await call('send', { text }); say('On it. Watch me for the answer.'); };
const adder = (placeholder, button, work, extra) => {
  const field = h('input', { type: 'text', placeholder, 'aria-label': placeholder });
  return h('form', { class: 'add', onsubmit: async (e) => {
    e.preventDefault();
    if (!field.value.trim()) return field.focus();
    try { await work(field.value.trim(), extra?.value); await open(); main.querySelector('form.add input')?.focus(); } catch (err) { say(err.message); field.focus(); }
  } }, field, extra, h('button', { class: 'btn main' }, button));
};

// ------------------------------------------------------------------ sections
async function talk() {
  const find = h('input', { type: 'search', placeholder: 'Search what we said', 'aria-label': 'Search the conversation' }), box = h('div', { class: 'chat' }), found = h('div', { class: 'log', hidden: true });
  const root = h('div', { class: 'page talk' }, h('div', { class: 'top' }, h('h1', {}, 'Conversation'), find), found, box);
  conversation = chat(box, { limit: 200 });
  let wait;
  find.addEventListener('input', () => { clearTimeout(wait); wait = setTimeout(async () => {
    const words = find.value.trim();
    found.hidden = !words; box.hidden = !!words;
    if (!words) return;
    const hits = await call('chat', { search: words, limit: 100 });
    found.replaceChildren(...(hits.length ? hits.map((m) => h('div', { class: `msg ${m.role === 'user' ? 'user' : 'jarvis'}`, title: time(m.created_at) }, m.text)) : [h('p', { class: 'empty' }, 'No message matches that.')]));
  }, 160); });
  await conversation.load();
  return root;
}
let conversation;

async function memory() {
  const facts = await call('memories');
  return page('Memory', 'Lasting things I know about you. They stay on this PC, and the ones that fit a question go to the AI with it. I never keep passwords, card numbers or codes.',
    adder('Something I should remember', 'Remember', (text) => call('add_memory', { text })),
    list(facts, (m) => h('li', {}, h('div', {}, h('b', {}, m.text), h('small', {}, `${m.source === 'learned' ? 'Picked up from our conversation' : 'You told me'}, ${time(m.created_at)}`)),
      remove(`Forget: ${m.text}`, () => call('forget', { id: m.id }))), 'Nothing yet. Try saying “remember that my exam is on the 14th”.'));
}

async function research() {
  const reports = await call('reports');
  return page('Research and files', 'Sage finds and reads good sites, Scout looks at the best one on your screen, and I explain it in Notepad or Paint.',
    adder('A topic, for example electric scooters in India', 'Research it', async (text) => { await call('send', { text: `deep research ${text}` }); say('Looking into it. The report will appear here.'); }),
    part('Your files', h('div', { class: 'list' }, h('li', { style: 'list-style:none' }, icon('file'), h('div', {}, h('b', {}, 'Read a file and answer questions about it'), h('small', {}, 'PDF, Word, CSV, text, code or a picture. You can also drop a file on me.')),
      h('button', { class: 'btn', onclick: () => call('ui', { name: 'pick_file' }) }, 'Choose file')))),
    part('Reports', list(reports, (r) => h('li', {}, h('button', { class: 'link', onclick: () => read(r) }, icon('research'), h('div', {}, h('b', {}, r.title), h('small', {}, time(r.at * 1000))))), 'Finished reports are kept here.')));
}
async function read(r) {
  const text = await call('report', { name: r.name });
  show(h('div', { class: 'page' }, h('button', { class: 'btn', style: 'margin-bottom:16px', onclick: () => open() }, icon('back'), 'All reports'), markdown(text)));
}

async function day() {
  const a = await call('agenda');
  const kind = h('select', { 'aria-label': 'Kind' }, h('option', { value: 'reminder' }, 'Reminder'), h('option', { value: 'event' }, 'Event'));
  return page('My day', 'Reminders ring while I’m open.', h('div', { class: 'cols' },
    h('section', {}, h('h2', { style: 'margin-bottom:10px' }, 'Coming up'), adder('Call mum tomorrow at 6 pm', 'Add', (text, k) => call('add_reminder', { text, kind: k }), kind),
      list([...a.events, ...a.alerts.map((x) => ({ ...x, kind: 'alert' }))], (e) => h('li', {}, icon('day'), h('div', {}, h('b', {}, e.title), h('small', {}, `${{ alert: 'Alert', reminder: 'Reminder' }[e.kind] || 'Event'}, ${time(e.at.replace(' ', 'T'))}`)),
        remove(`Delete: ${e.title}`, () => (e.kind === 'alert' ? call('delete_alert', { id: e.id }) : call('cancel_event', { title: e.title, at: e.at })))), 'Nothing planned.')),
    h('section', {}, h('h2', { style: 'margin-bottom:10px' }, 'To do'), adder('A task', 'Add', (text) => call('add_task', { text })),
      list(a.tasks, (t) => h('li', {}, h('button', { class: 'btn round', 'aria-label': `Done: ${t.text}`, title: 'Done', onclick: busy(async () => { await call('finish_task', { n: t.n }); call('ui', { name: 'trick', value: 'jump' }); await open(); }) }, icon('check')),
        h('div', {}, h('b', {}, t.text), t.priority && t.priority !== 'normal' && h('small', {}, `${t.priority} priority`)), remove(`Delete: ${t.text}`, () => call('delete_task', { n: t.n }))), 'No open tasks.'))));
}

async function studio() {
  const s = await call('studio'), p = s.plan, running = p.day >= 1 && p.day <= p.total, done = p.days.filter((d) => d.posted).length;
  const today = p.days.find((d) => d.date === p.today);
  return page('Studio', 'YouTube Shorts, Instagram Reels and the 30-day plan.',
    part(running ? `Day ${p.day} of ${p.total}` : 'The 30-day plan', h('ol', { class: 'days', 'aria-label': 'Plan days' }, p.days.map((d) => {
      const kind = d.posted ? 'posted' : d.date < p.today ? 'missed' : d.date === p.today ? 'today' : '';
      return h('li', { class: kind, title: `${d.date}: ${d.posted ? 'made' : d.date < p.today ? 'missed' : 'not yet'}` }, String(d.day), h('span', { class: 'sr' }, { posted: ' made', missed: ' missed', today: ' today' }[kind] || ''));
    })), h('p', { class: 'key' }, h('span', {}, h('i', { class: 'p' }), `Made (${done})`), h('span', {}, h('i', { class: 'm' }), 'Missed'), h('span', {}, h('i'), 'To come')),
    running && !today?.posted && h('button', { class: 'btn main', onclick: busy(ask("run today's plan")) }, `Make today’s Short, ${p.publish}`),
    running && today?.posted && h('p', { class: 'none' }, 'Today’s Short is made.')),
    part('Make clips from a video', adder('Paste a YouTube link', 'Make Shorts', async (url) => {
      if (!/youtu\.?be/.test(url)) throw new Error('That doesn’t look like a YouTube link.');
      await call('send', { text: `make youtube shorts from ${url}` }); say('I’ll ask how many you want, then start.');
    })),
    part('Latest uploads', list(s.uploads, (u) => h('li', {}, icon('studio'), h('div', {}, h('b', {}, u.title || u.hook || 'Untitled'), h('small', {}, `${u.status === 'scheduled' ? 'Scheduled for' : 'Published'} ${u.publish_time ? time(u.publish_time) : ''}`)),
      u.video_id && h('button', { class: 'btn', onclick: () => call('open_link', { url: `https://youtube.com/shorts/${u.video_id}` }) }, 'Open')), 'Uploads will be listed here.')),
    part('Instagram', h('ul', { class: 'list' }, h('li', {}, h('div', {}, h('b', {}, `Reels: ${s.instagram}`), h('small', {}, 'Made from your Shorts and posted through your Instagram login.'))))));
}

const CAN = { Email: ['Check my email', 'Write an email'], 'Your screen': ["What's on my screen?", 'Explain this error on my screen', 'Take a screenshot'], 'Apps and windows': ['Open Spotify', 'Open downloads folder', 'Minimize all windows'],
  'Web and places': ['Directions to Gateway of India', 'Find restaurants near me', "What's the weather?"], 'Writing and building': ['Write an Instagram caption', 'Build a website', 'Start a new coding project'],
  'Pictures and clipboard': ['What is in this picture?', 'Summarize my clipboard'], Money: ['Show my expenses'], 'Music and breaks': ['Play some lofi music', 'Tell me a joke'], Focus: ['Study mode', 'Work mode', 'Focus for 25 minutes'], 'While you were away': ['What did I miss?'] };
async function tools() {
  const flows = await call('workflows');
  const name = h('input', { type: 'text', placeholder: 'Name', 'aria-label': 'Workflow name' }), steps = h('textarea', { rows: 3, placeholder: 'One command per line', 'aria-label': 'Commands, one per line' });
  return page('Tools', 'Press one, or say it in your own words.',
    h('div', { class: 'can' }, Object.entries(CAN).map(([title, commands]) => h('section', {}, h('h3', {}, title), h('div', { class: 'row' }, commands.map((c) => h('button', { class: 'btn', onclick: busy(ask(c)) }, c)))))),
    part('Workflows', list(flows, (w) => h('li', {}, h('div', {}, h('b', {}, w.name.replaceAll('_', ' ')), h('small', {}, w.commands.join(', '))),
      h('button', { class: 'btn', onclick: busy(async () => { await call('run_workflow', { name: w.name }); say('On it. If it needs a subject, JARVIS asks you.'); }) }, icon('play'), 'Run'), remove(`Delete workflow ${w.name}`, () => call('delete_workflow', { name: w.name }))), 'No workflows yet.'),
    h('form', { class: 'add', style: 'margin-top:12px;align-items:flex-start', onsubmit: async (e) => { e.preventDefault(); try { await call('save_workflow', { name: name.value, commands: steps.value.split('\n') }); await open(); } catch (err) { say(err.message); } } },
      name, steps, h('button', { class: 'btn main' }, 'Save workflow'))));
}

async function pc() {
  const body = h('div', {}), top = h('div', {}, h('p', { class: 'empty' }, 'Adding up the apps')), root = page('This PC', '', body, top);
  const meter = (label, value, about) => h('div', {}, label, h('strong', {}, `${Math.round(value)}%`), h('div', { class: `bar${value > 88 && label !== 'Battery' ? ' high' : ''}` }, h('i', { style: `transform:scaleX(${value / 100})` })), h('small', {}, about));
  const draw = async () => {
    const s = await call('system');
    body.replaceChildren(h('div', { class: 'meters' }, meter('Processor', s.cpu, 'in use'), meter('Memory', s.memory, `${s.memory_used.toFixed(1)} of ${s.memory_total.toFixed(0)} GB`),
      meter('Storage', s.disk, `${s.disk_free.toFixed(0)} GB free`), s.battery ? meter('Battery', s.battery.percent, s.battery.plugged ? 'plugged in' : 'on battery') : null));
  };
  const drawApps = async () => {
    const apps = await call('apps'), most = apps[0]?.gb || 1;
    top.replaceChildren(part('Using the most memory', h('ul', { class: 'list apps' }, apps.map((a) => h('li', {}, h('span', {}, a.name), h('div', { class: 'bar' }, h('i', { style: `transform:scaleX(${a.gb / most})` })), h('span', {}, a.gb >= 1 ? `${a.gb.toFixed(1)} GB` : `${Math.round(a.gb * 1024)} MB`))))));
  };
  await draw(); drawApps().catch(() => {});
  let turn = 0;
  timer = setInterval(() => { if (document.hidden) return; draw().catch(() => {}); if (++turn % 4 === 0) drawApps().catch(() => {}); }, 4000);
  return root;
}

async function settings() {
  const { values: v, voices, keys, starts_with_windows: starts } = await call('settings');
  const put = (key) => async (value) => { try { await call('set', { key, value }); } catch (e) { say(e.message); open(); } };
  const row = (title, about, control) => h('div', { class: 'set' }, h('div', {}, title, about && h('small', {}, about)), control);
  const toggle = (key, label, save = put(key), now = v[key]) => h('input', { type: 'checkbox', class: 'switch', role: 'switch', 'aria-label': label, checked: now, onchange: (e) => save(e.target.checked) });
  const slide = (key, label, min, max, step) => h('input', { type: 'range', 'aria-label': label, min, max, step, value: v[key], onchange: (e) => put(key)(+e.target.value) });
  const choose = (key, label, options) => h('div', { class: 'seg', role: 'radiogroup', 'aria-label': label }, options.map(([value, text]) => h('label', {}, h('input', { type: 'radio', name: key, value, checked: v[key] === value, onchange: () => put(key)(value) }), text)));
  const shortcut = (key, title, about) => {
    const k = keys[key], button = h('button', { class: 'btn', onclick: () => {
      button.textContent = 'Press the keys';
      const listen = (e) => {
        e.preventDefault(); e.stopPropagation();
        if (['Control', 'Alt', 'Shift', 'Meta'].includes(e.key)) return;
        removeEventListener('keydown', listen, true);
        if (e.key === 'Escape') return open();
        const combo = [e.ctrlKey && 'ctrl', e.altKey && 'alt', e.shiftKey && 'shift', e.metaKey && 'win', e.code.replace(/^(Key|Digit)/, '').toLowerCase()].filter(Boolean).join('+');
        put(key)(combo).then(open);
      };
      addEventListener('keydown', listen, true);
    } }, k.works || 'Not set');
    return row(title, [about, k.note && `${k.note}.`].filter(Boolean).join(' '), button);
  };
  const hidden = h('textarea', { rows: 3, 'aria-label': 'Private windows', onchange: () => put('private_windows')(hidden.value.split(',')) }, v.private_windows.join(', '));
  return page('Settings', '',
    part('Thinking', h('div', { class: 'box' }, row('AI', 'Auto gives quick things to Groq (free) and coding and hard questions to Claude, which counts towards your own Claude plan. You can also say “use auto”, “use Claude” or “use Groq”.', choose('ai', 'AI', [['auto', 'Auto'], ['groq', 'Groq'], ['claude', 'Claude']])))),
    part('Listening and voice', h('div', { class: 'box' },
      row('When I listen', 'Asleep means the microphone is closed.', choose('listen', 'When JARVIS listens', [['always', 'Always'], ['push', 'When asked']])),
      row('Speak out loud', '', toggle('voice_on', 'Speak out loud')),
      row('Voice', '', h('select', { 'aria-label': 'Voice', onchange: (e) => put('voice_id')(e.target.value).then(() => call('test_voice')) }, voices.map((o, i) => h('option', { value: o.id, selected: v.voice_id ? o.id === v.voice_id : !i }, o.name)))),
      row('Speed', '', slide('voice_rate', 'Speaking speed', 120, 320, 10)), row('Volume', '', slide('voice_volume', 'Speaking volume', 0.1, 1, 0.05)))),
    part('The robot', h('div', { class: 'box' }, row('Size', '', slide('size', 'Robot size', 0.7, 1.5, 0.05)),
      row('Movement', 'Playful lets me roam the screen and see what you’re doing.', choose('movement', 'Movement', [['still', 'Still'], ['gentle', 'Gentle'], ['playful', 'Playful']])),
      row('Animation strength', '', slide('energy', 'Animation strength', 0, 1, 0.1)), row('Small comments', 'Short lines in my bubble.', toggle('talkative', 'Small comments')),
      row('Place', 'Back to the bottom right corner.', h('button', { class: 'btn', onclick: () => call('ui', { name: 'home' }) }, 'Move back')))),
    part('Staying out of the way', h('div', { class: 'box' },
      row('Notice what I’m doing', 'Comments after a long stretch of videos, studying or coding. Made on this PC from window titles, without AI.', toggle('notice', 'Notice what I’m doing')),
      row('Get silly when bored', 'After five minutes without you: games, faces and nonsense in bubbles, even when muted. Never aloud.', toggle('silly', 'Get silly when bored')),
      row('Do not disturb', 'No voice or bubbles unless you ask me something.', toggle('quiet', 'Do not disturb')),
      row('Hide for full-screen apps', 'Games, videos and presentations.', toggle('hide_fullscreen', 'Hide for full-screen apps')),
      row('Open with Windows', 'On a plan day, opening me also makes that day’s Short.', toggle('', 'Open with Windows', (on) => call('start_with_windows', { on }).catch((e) => { say(e.message); open(); }), starts)))),
    part('Shortcuts', h('div', { class: 'box' }, shortcut('key_toggle', 'Wake or sleep', ''), shortcut('key_talk', 'Talk', 'Hold while you speak, or tap once.'), shortcut('key_panel', 'Open or close the panel', ''))),
    part('Memory and privacy', h('div', { class: 'box' }, row('Learn about me', 'Keep lasting facts you mention, such as what you study.', toggle('learn', 'Learn about me')),
      row('Never look at', 'I won’t read the screen while a window with one of these words in its title is showing.', hidden),
      row('Conversation history', 'Kept on this PC only.', h('button', { class: 'btn bad', onclick: (e) => {
        if (e.target.dataset.sure) return call('clear_chat').then(() => { say('Conversation deleted.'); open(); });
        e.target.dataset.sure = 1; e.target.textContent = 'Press again to delete all';
      } }, 'Delete history')))));
}

// ------------------------------------------------------------------ frame
function show(node) { main.replaceChildren(node, asking); main.scrollTop = 0; }
async function open() {
  clearInterval(timer);
  const name = PAGES[location.hash.slice(1)] ? location.hash.slice(1) : 'talk', same = name === current, at = main.scrollTop;
  current = name;
  for (const a of $('links').querySelectorAll('a')) a.hash === `#${name}` ? a.setAttribute('aria-current', 'page') : a.removeAttribute('aria-current');
  const slow = same ? 0 : setTimeout(() => show(h('div', { class: 'page' }, h('h1', {}, PAGES[name][1]), h('p', { class: 'empty' }, 'One moment'))), 250);
  try {
    const node = await PAGES[name][2]().finally(() => clearTimeout(slow));
    if (name !== current) return;
    if (same) node.style.animation = 'none';
    show(node); if (same) main.scrollTop = at;
    asking.hidden = name === 'talk';
    if (name === 'talk') { const log = node.querySelector('.chat .log'); log.scrollTop = log.scrollHeight; conversation.focus(); }
  } catch (e) { show(h('div', { class: 'page' }, h('p', { class: 'none' }, e.message))); }
}
// A question from JARVIS can appear on any page
const asking = h('div', { id: 'asking', 'aria-live': 'polite' });
const question = (q) => asking.replaceChildren(...askCard(q));
on('question', question); on('answered', () => question(null));
on('report', () => current === 'research' && open()); on('learned', () => current === 'memory' && open());
on('busy', (b) => !b && ['day', 'memory', 'studio'].includes(current) && !main.contains(document.activeElement?.closest('form')) && open());

function status() {
  $('face').dataset.mood = state.mood; $('status').textContent = state.broken || statusText(state);
  if ($('sleep').dataset.is !== String(state.asleep)) { $('sleep').dataset.is = state.asleep; $('sleep').replaceChildren(icon(state.asleep ? 'sun' : 'moon'), h('span', {}, state.asleep ? 'Wake' : 'Sleep')); $('sleep').ariaLabel = state.asleep ? 'Wake JARVIS' : 'Put JARVIS to sleep'; }
}
on('status', (s) => { state = s; status(); }); on('mood', (m) => { state.mood = m; status(); });
$('sleep').onclick = () => call('ui', { name: state.asleep ? 'wake' : 'sleep' });
$('links').append(...Object.entries(PAGES).map(([id, [pic, label]]) => h('li', {}, h('a', { href: `#${id}` }, icon(pic), label))));
addEventListener('hashchange', open);
call('state').then((s) => { state = s; status(); question(s.question); });
open();
