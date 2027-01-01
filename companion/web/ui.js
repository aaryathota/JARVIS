// Shared by the panel and the control centre: the connection to Python, small DOM helpers, and the chat.
// every page hears every reply, so each numbers its questions from its own random start
let bridge, number = Math.floor(Math.random() * 1e9);
const waiting = new Map(), listeners = {};

const ready = new Promise((resolve) => new QWebChannel(qt.webChannelTransport, (channel) => {
  bridge = channel.objects.bridge;
  bridge.reply.connect((id, json) => {
    const answer = JSON.parse(json), [good, bad] = waiting.get(id) || [];
    waiting.delete(id);
    if (good) answer.ok ? good(answer.value) : bad(new Error(answer.error));
  });
  bridge.event.connect((json) => { const { kind, data } = JSON.parse(json); (listeners[kind] || []).forEach((fn) => fn(data)); });
  resolve();
}));

/** Ask Python for something: await call('memories'), await call('add_task', { text }) */
export async function call(name, args = {}) {
  await ready;
  return new Promise((good, bad) => { waiting.set(++number, [good, bad]); bridge.call(number, name, JSON.stringify(args)); });
}
export const on = (kind, fn) => { (listeners[kind] ||= []).push(fn); };

const PATHS = {
  mic: '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5.500 11.500a6.500 6.500 0 0 0 13 0M12 18v3"/>',
  send: '<path d="M12 19V5M6 11l6-6 6 6"/>', close: '<path d="M6 6l12 12M18 6 6 18"/>', stop: '<rect x="7" y="7" width="10" height="10" rx="2"/>',
  moon: '<path d="M20 14.500A8 8 0 0 1 9.500 4a8 8 0 1 0 10.500 10.500Z"/>', sun: '<circle cx="12" cy="12" r="4"/><path d="M12 3v2M12 19v2M3 12h2M19 12h2M5.600 5.600 7 7M17 17l1.400 1.400M5.600 18.400 7 17M17 7l1.400-1.400"/>',
  expand: '<path d="M14 4h6v6M20 4l-7 7M10 20H4v-6M4 20l7-7"/>', settings: '<path d="M4 7h9M18 7h2M4 17h3M12 17h8"/><circle cx="15.500" cy="7" r="2.300"/><circle cx="9.500" cy="17" r="2.300"/>',
  chat: '<path d="M20 11.500a7.500 7.500 0 0 1-11 6.600L4 19.500l1.500-4.700A7.500 7.500 0 1 1 20 11.500Z"/><path d="M9 10.500h6M9 13.500h3.500"/>',
  memory: '<path d="M6 4h12v16l-6-4-6 4Z"/>', research: '<circle cx="11" cy="11" r="6.500"/><path d="m16 16 4.500 4.500"/>',
  day: '<rect x="4" y="5" width="16" height="15" rx="3"/><path d="M4 10h16M8.500 3v4M15.500 3v4"/>', studio: '<rect x="3.500" y="5" width="17" height="14" rx="3.500"/><path d="m10.500 9.500 4 2.500-4 2.500Z"/>',
  tools: '<rect x="4" y="4" width="6.500" height="6.500" rx="1.800"/><rect x="13.500" y="4" width="6.500" height="6.500" rx="1.800"/><rect x="4" y="13.500" width="6.500" height="6.500" rx="1.800"/><rect x="13.500" y="13.500" width="6.500" height="6.500" rx="1.800"/>',
  pc: '<rect x="3.500" y="5" width="17" height="11" rx="2"/><path d="M9 20h6M12 16v4"/>', screen: '<path d="M4 9V6a2 2 0 0 1 2-2h3M15 4h3a2 2 0 0 1 2 2v3M20 15v3a2 2 0 0 1-2 2h-3M9 20H6a2 2 0 0 1-2-2v-3"/><circle cx="12" cy="12" r="2.500"/>',
  file: '<path d="M7 3h7l5 5v13H7a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2Z"/><path d="M14 3v5h5M9 13h6M9 17h4"/>', mail: '<rect x="3.500" y="5.500" width="17" height="13" rx="2.500"/><path d="m4.500 7.500 7.500 6 7.500-6"/>',
  news: '<path d="M4 5h13v14H6a2 2 0 0 1-2-2ZM17 9h3v8a2 2 0 0 1-2 2"/><path d="M7.500 9h6M7.500 12.500h6M7.500 16h3"/>', trash: '<path d="M5 7h14M10 7V4h4v3M7 7l1 13h8l1-13"/>',
  check: '<path d="m5 12.500 4.500 4.500L19 7.500"/>', play: '<path d="M8 5.500v13l10.500-6.500Z"/>', plus: '<path d="M12 5v14M5 12h14"/>', back: '<path d="M19 12H5M11 6l-6 6 6 6"/>',
};
/** A static icon, safe to insert */
export function icon(name) {
  const span = document.createElement('span');
  span.innerHTML = `<svg class="i" viewBox="0 0 24 24" aria-hidden="true">${PATHS[name]}</svg>`;
  return span.firstChild;
}
/** h('button', { class: 'btn', onclick }, 'Label') - text is always inserted as text, never as HTML */
export function h(tag, props = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(props || {})) {
    if (value == null || value === false) continue;
    if (key.startsWith('on')) el.addEventListener(key.slice(2), value);
    else if (key in el && !['list', 'form', 'type'].includes(key)) el[key === 'class' ? 'className' : key] = value;
    else el.setAttribute(key === 'className' ? 'class' : key, value === true ? '' : value);
  }
  if (props?.class) el.className = props.class;
  el.append(...kids.flat().filter((k) => k != null && k !== false));
  return el;
}
/** Runs a button's work once, shows that it is busy, and reports a problem through `fail` */
export const busy = (work, fail = say) => async (event) => {
  const button = event.currentTarget;
  if (button.getAttribute('aria-busy') === 'true') return;
  button.setAttribute('aria-busy', 'true');
  try { await work(event); } catch (e) { fail(e.message); } finally { button.removeAttribute('aria-busy'); }
};
/** A short notice at the bottom */
let toast;
export function say(text) {
  toast ||= document.body.appendChild(h('div', { class: 'toast', role: 'status' }));
  toast.textContent = text; toast.classList.add('up');
  clearTimeout(toast.timer); toast.timer = setTimeout(() => toast.classList.remove('up'), 4500);
}

export const MOODS = { idle: 'Ready', curious: 'Ready', listening: 'Listening', thinking: 'Thinking', researching: 'Looking into it', working: 'Working', speaking: 'Speaking',
  happy: 'Done', confused: 'Not sure I got that', sleepy: 'Resting', sleeping: 'Asleep, microphone off', error: 'Something went wrong', notification: 'Something for you', dragged: 'Whee!' };

/** Status words for the header. `state` is what Python's snapshot() returns. */
export function statusText(s) {
  if (s.broken) return 'Not running';
  if (!s.ready) return 'Waking up';
  if (['idle', 'curious', 'sleepy'].includes(s.mood)) return { on: 'Listening for you', muted: 'Microphone off', push: s.keys?.key_talk.works ? `${s.keys.key_talk.works} to talk` : 'Press the mic to talk', asleep: MOODS.sleeping }[s.mic];
  return MOODS[s.mood];
}

/** A question JARVIS is asking, with what he wants to do. Returns [] when there is none. */
export function askCard(q) {
  if (!q) return [];
  const answer = (value) => call('send', { text: value }), yesNo = /yes\s*\/\s*no/i.test(q.text);
  const field = h('input', { type: 'text', 'aria-label': q.text, autocomplete: 'off' });
  if (!yesNo) requestAnimationFrame(() => field.focus());
  return [h('section', { class: 'ask' }, h('h3', {}, q.text.replace(/\s*\(yes\/no\)/i, '')), q.details && h('pre', { tabIndex: 0 }, q.details),
    yesNo ? h('div', { class: 'row' }, h('button', { class: 'btn main', onclick: () => answer('yes') }, 'Yes'), h('button', { class: 'btn', onclick: () => answer('no') }, 'No'))
      : h('form', { onsubmit: (e) => { e.preventDefault(); if (field.value.trim()) answer(field.value.trim()); } }, field, h('button', { class: 'btn main' }, 'Answer'), h('button', { class: 'btn', type: 'button', onclick: () => call('cancel') }, 'Cancel')))];
}

const AGENTS = { scout: 'Scout', dj: 'DJ', tube: 'Tube', sage: 'Sage', clipper: 'Clipper', penny: 'Penny', dash: 'Dash', vera: 'Vera' };

/** The conversation: messages, what he's working on, his questions, and the text box. */
export function chat(root, { limit = 60 } = {}) {
  const log = h('div', { class: 'log', role: 'log', 'aria-label': 'Conversation', tabIndex: 0 });
  const task = h('ul', { class: 'tasks', hidden: true, 'aria-label': 'Running now' }), slot = h('div', { 'aria-live': 'polite' });
  const text = h('textarea', { rows: 1, placeholder: 'Ask or tell JARVIS anything', 'aria-label': 'Message JARVIS' });
  const sendButton = h('button', { class: 'btn main round send', type: 'submit', 'aria-label': 'Send' }, icon('send'));
  const mic = h('button', { class: 'btn round mic', type: 'button', 'aria-label': 'Talk to JARVIS', 'aria-pressed': 'false', onclick: () => call('ui', { name: mic.ariaPressed === 'true' ? 'talk_end' : 'talk' }) }, icon('mic'));
  const compose = h('form', { class: 'compose', onsubmit: (e) => { e.preventDefault(); submit(); } }, mic, h('div', { class: 'box' }, text, sendButton));
  root.append(log, task, slot, compose);
  const dots = h('div', { class: 'dots', role: 'img', 'aria-label': 'JARVIS is thinking' }, h('i'), h('i'), h('i'));
  let working = false, job = null, running = [];

  const grow = () => { text.style.height = 'auto'; text.style.height = `${Math.min(120, text.scrollHeight + 2)}px`; };
  text.addEventListener('input', grow);
  text.addEventListener('keydown', (e) => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); submit(); } });
  function submit() {
    const words = text.value.trim();
    if (!words) return text.focus();
    text.value = ''; grow();
    call('send', { text: words }).catch((e) => add('note', e.message));
  }
  function add(role, words, fresh = true) {
    log.querySelector('.empty')?.remove();
    log.append(h('div', { class: `msg ${role}${fresh ? ' new' : ''}` }, words));
    if (dots.isConnected) log.append(dots);
    while (log.childElementCount > 300) log.firstElementChild.remove();
    log.scrollTop = log.scrollHeight;
  }
  function tasks() {
    const made = job?.clips.filter((c) => c === 'done' || c === 'uploaded').length;
    const rows = job?.running && !running.some((t) => t.agent === 'clipper') ? [...running, { id: 0, text: 'Making your video', agent: 'clipper' }] : running;
    task.hidden = !rows.length;
    task.replaceChildren(...rows.map((t) => h('li', { class: 'task' }, h('div', {}, h('b', {}, t.text),
      h('span', {}, t.stopping ? 'Stopping after this step' : t.agent === 'clipper' && job?.running ? `${job.step}, about ${job.percent || 0}%${job.total > 1 ? ` (${made} of ${job.total})` : ''}` : t.agent ? (t.note ? `${AGENTS[t.agent]}: ${t.note}` : `${AGENTS[t.agent]} is on it`) : 'Thinking'),
        t.agent === 'clipper' && job?.running ? h('progress', { max: 100, value: job.percent || 0, 'aria-label': 'Progress of your video' }) : null),
    h('button', { class: 'btn', type: 'button', 'aria-label': `Stop: ${t.text}`, onclick: () => call('cancel', { which: t.id || 'clipper' }) }, icon('stop'), 'Stop'))));
    if (working) { log.append(dots); log.scrollTop = log.scrollHeight; } else dots.remove();
  }
  const question = (q) => { slot.replaceChildren(...askCard(q)); };
  on('user', (d) => add('user', d.text)); on('say', (d) => add('jarvis', d.text));
  on('learned', (d) => add('note', `Saved to memory: ${d.text}`));
  on('busy', (b) => { working = b; tasks(); }); on('tasks', (t) => { running = t.filter((x) => x.intent || x.answered); tasks(); }); on('job', (j) => { job = j; tasks(); });
  on('question', question); on('answered', () => question(null));
  on('talk', (t) => { mic.ariaPressed = String(t); mic.setAttribute('aria-pressed', t); if (!t) mic.style.setProperty('--level', 0); });
  on('level', (v) => mic.style.setProperty('--level', v));
  const load = async () => {
    const [old, state] = await Promise.all([call('chat', { limit }), call('state')]);
    log.replaceChildren();
    if (!old.length) log.append(h('p', { class: 'empty' }, 'Nothing here yet. Say or type something, like “what’s on my screen?”'));
    for (const m of old) add(m.role === 'user' ? 'user' : 'jarvis', m.text, false);
    working = state.busy; job = state.job; running = state.tasks; tasks(); question(state.question);
    return state;
  };
  return { load, add, focus: () => text.focus() };
}

/** Reports are Markdown from the AI. Built with DOM nodes, so nothing in them can run. */
export function markdown(source) {
  const root = h('div', { class: 'md' });
  let list = null;
  const inline = (line) => line.split(/(\[[^\]]+\]\(https?:[^)\s]+\)|\*\*[^*]+\*\*)/).map((part) => {
    const link = part.match(/^\[([^\]]+)\]\((https?:[^)]+)\)$/);
    if (link) return h('a', { href: link[2], onclick: (e) => { e.preventDefault(); call('open_link', { url: link[2] }); } }, link[1]);
    return part.startsWith('**') && part.endsWith('**') && part.length > 4 ? h('strong', {}, part.slice(2, -2)) : part;
  });
  for (const line of source.split('\n')) {
    const item = line.match(/^\s*(?:[-*]|(\d+)[.)])\s+(.*)/), head = line.match(/^(#{1,4})\s+(.*)/);
    if (item) {
      const kind = item[1] ? 'ol' : 'ul';
      if (list?.localName !== kind) root.append(list = h(kind));
      list.append(h('li', {}, inline(item[2])));
    } else if (line.trim()) {
      list = null;
      root.append(head ? h(head[1].length === 1 ? 'h2' : 'h3', {}, inline(head[2])) : h('p', {}, inline(line)));
    }
  }
  return root;
}
