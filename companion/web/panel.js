import { call, chat, h, icon, on, statusText } from './ui.js';
const $ = (id) => document.getElementById(id), main = $('panel');
let state = {}, line = 0;

window.appear = (up) => { main.classList.toggle('up', up); if (up && $('hello').hidden) talk.focus(); };
for (const [id, name, run] of [['sleep', 'moon', () => call('ui', { name: state.asleep ? 'wake' : 'sleep' })], ['expand', 'expand', () => call('ui', { name: 'centre' })],
  ['settings', 'settings', () => call('ui', { name: 'centre', value: 'settings' })], ['close', 'close', () => call('ui', { name: 'close_panel' })]]) {
  $(id).append(icon(name)); $(id).onclick = run;
}
addEventListener('keydown', (e) => { if (e.key === 'Escape') call('ui', { name: 'close_panel' }); });

const talk = chat($('chat'), { limit: 40 });
const QUICK = [['screen', "What's on my screen?"], ['tools', 'Run my agents'], ['file', 'Read a file', () => call('ui', { name: 'pick_file' })], ['day', "What's my day?", 'show my calendar'],
  ['mail', 'Check my email'], ['news', 'Tell me the news'], ['pc', 'System check', 'show system stats']];
const quick = h('div', { class: 'quick', role: 'group', 'aria-label': 'Quick actions' }, QUICK.map(([pic, label, what]) =>
  h('button', { class: 'btn', onclick: () => (typeof what === 'function' ? what() : call('send', { text: what || label })) }, icon(pic), label)));
quick.addEventListener('wheel', (e) => { quick.scrollLeft += e.deltaY; }, { passive: true });
$('chat').querySelector('.compose').before(quick);

function show() {
  $('face').dataset.mood = state.mood;
  if (Date.now() > line) $('status').textContent = state.broken || statusText(state);
  const label = state.asleep ? 'Wake JARVIS' : 'Put JARVIS to sleep';
  if ($('sleep').ariaLabel !== label) { $('sleep').ariaLabel = label; $('sleep').title = state.asleep ? 'Wake' : 'Sleep'; $('sleep').replaceChildren(icon(state.asleep ? 'sun' : 'moon')); }
}
on('status', (s) => { state = s; show(); });
on('mood', (m) => { state.mood = m; show(); });
on('line', (words) => { line = Date.now() + 4200; $('status').textContent = words; setTimeout(show, 4300); });

function welcome() {
  const keys = state.keys, talkKey = keys.key_talk.works;
  const choice = (value, title, about) => h('label', { class: 'pick' }, h('input', { type: 'radio', name: 'listen', value, checked: value === state.listen }), h('span', {}, title, h('span', {}, about)));
  const form = h('form', { onsubmit: async (e) => {
    e.preventDefault();
    await call('set', { key: 'listen', value: new FormData(form).get('listen') });
    await call('set', { key: 'welcomed', value: true });
    $('hello').hidden = true; $('chat').hidden = false; talk.focus();
    call('ui', { name: 'trick', value: 'jump' });
  } }, h('fieldset', {}, h('legend', {}, 'When should I listen?'),
    choice('always', 'Always, until I sleep', 'Like before. Just start talking.'),
    choice('push', 'Only when I ask', talkKey ? `Hold ${talkKey}, or press the mic button.` : 'Press the mic button.')),
  h('button', { class: 'btn main', style: 'width:100%' }, 'Start'));
  const row = (pic, text) => h('li', {}, icon(pic), text);
  $('hello').replaceChildren(h('h2', {}, 'Hi, I’m JARVIS.'), h('p', {}, 'I live on your desktop now.'),
    h('ul', {}, row('chat', 'Click me to talk. Drag me anywhere.'), row('file', 'Drop a file on me and I’ll read it.'),
      row('screen', 'Ask “what’s on my screen?” I look only when you ask.'), row('moon', `${keys.key_toggle.works || 'The moon button'} puts me to sleep and turns my microphone off.`)), form);
  $('hello').hidden = false; $('chat').hidden = true;
}
talk.load().then((s) => { state = s; show(); if (!s.welcomed) welcome(); requestAnimationFrame(() => window.appear(true)); });
