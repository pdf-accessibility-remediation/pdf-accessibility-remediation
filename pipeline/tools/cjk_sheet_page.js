'use strict';
// The script of the reader's sheet (export_cjk_sheet.py puts it into the page). The page holds no AI answer: they are in the manifest, which is loaded from a file.
const read = id => JSON.parse(document.getElementById(id).textContent);
const sheet = read('sheet-data');
const forms = sheet.forms, byId = new Map(forms.map(f => [f.id, f]));
const cards = [...document.querySelectorAll('.card')];
const storeKey = 'cjk-reader:' + sheet.sheet_id, openedKey = 'cjk-reader-opened:' + sheet.export_id;
const byName = id => document.getElementById(id);
let state = {reader: {name: '', languages: ''}, answers: {}, opened_at: null};
let current = 0;
let suggestions = null;               // {form id: {language, explanation}} once the file is loaded; never kept in the browser

const now = () => new Date().toISOString();
const say = text => { byName('message').textContent = text; };
const answerOf = id => state.answers[id] || (state.answers[id] = {
  places: {}, comment: '', first: null, revealed_at: null, evidence: null, history: []});
const at = (answer, place) => (answer && answer.places[place]) || {choice: null, detail: ''};
const needsDetail = choice => sheet.detail_choices.includes(choice);
const same = (a, b) => a.choice === b.choice && a.detail === b.detail;

function missing(form, answer) {
  const left = form.places.filter(p => !at(answer, p.id).choice).length;
  if (left === form.places.length) return 'choice';
  if (left) return 'Choose a language at each place. ' + left + (left === 1 ? ' place is' : ' places are') + ' left.';
  const unnamed = form.places.some(p => needsDetail(at(answer, p.id).choice) && !at(answer, p.id).detail.trim());
  return unnamed ? 'Write which language or languages.' : '';
}
function overall(form, answer) {
  if (missing(form, answer)) return null;
  const first = at(answer, form.places[0].id);
  return form.places.every(p => same(at(answer, p.id), first)) ? first.choice : 'varies';
}

// Whether an AI answer was opened before: on this sheet, or on the other one in the same browser.
function openedAt() {
  let other = null;
  try { other = localStorage.getItem(openedKey); } catch (e) { /* this browser keeps nothing */ }
  return [state.opened_at, other].filter(Boolean).sort()[0] || null;
}
function noteOpened(time) {
  state.opened_at = openedAt() || time;
  try { localStorage.setItem(openedKey, state.opened_at); } catch (e) { /* the saved file has it */ }
}
// Every change is in the history with its time and the reader's name, also a text typed without leaving its field.
function settle(form, answer) {
  if (!state.reader.name.trim()) return;               // written with the name, as soon as there is one again
  for (const p of form.places) {
    const have = at(answer, p.id), last = answer.history.filter(h => h.place === p.id).pop();
    if (have.choice && !(last && same(last, have))) {
      answer.history.push({place: p.id, choice: have.choice, detail: have.detail, at: now(), reader: state.reader.name.trim()});
    }
  }
}
// The first complete answer to a word, for all its places at once. It is never changed again: later changes are in the history.
function submit(form, answer) {
  settle(form, answer);
  if (answer.first || missing(form, answer)) return;
  const opened = openedAt(), last = answer.history.map(h => h.at).sort().pop();
  answer.first = {places: Object.fromEntries(form.places.map(p => [p.id, {...at(answer, p.id)}])), comment: answer.comment,
    at: now(), reader: state.reader.name.trim(), blind: !opened || last < opened};
}
function submitAll() {
  for (const f of forms) if (state.answers[f.id]) submit(f, state.answers[f.id]);
}
function named() {
  if (state.reader.name.trim()) return true;
  say('Enter your name first.'); byName('reader-name').focus();
  return false;
}
function save() {
  try { localStorage.setItem(storeKey, JSON.stringify(state)); }
  catch (e) { say('This browser can\u2019t keep your answers. Save them to a file before you close the page.'); }
}

function draw(card) {
  const id = card.id, form = byId.get(id), answer = state.answers[id];
  for (const box of card.querySelectorAll('.place')) {
    const have = at(answer, box.dataset.place), detail = box.querySelector('[data-detail]');
    for (const r of box.querySelectorAll('input[type=radio]')) r.checked = r.value === have.choice;
    if (detail.value !== have.detail) detail.value = have.detail;
    box.querySelector('.detail').hidden = !needsDetail(have.choice);
  }
  for (const r of card.querySelectorAll('.evidence input')) r.checked = !!answer && r.value === answer.evidence;
  const comment = card.querySelector('[data-comment]'), said = (answer && answer.comment) || '';
  if (comment.value !== said) comment.value = said;
  const lack = missing(form, answer), needs = card.querySelector('.needs');
  needs.hidden = !lack || lack === 'choice';
  needs.textContent = needs.hidden ? '' : lack;
  card.classList.toggle('done', !lack);
  const open = !!(answer && answer.revealed_at), shown = open && !!suggestions;
  const button = card.querySelector('.reveal'), locked = card.querySelector('.locked');
  button.disabled = !!lack || !suggestions || open;
  button.setAttribute('aria-expanded', String(shown));
  locked.hidden = shown || !button.disabled;
  locked.textContent = !open && lack ? 'Available after you answer for every place' : 'Available when the file with the AI answers is loaded';
  card.querySelector('.answer').hidden = !shown;
  card.querySelector('.said').textContent = shown ? languageName(suggestions[id].language) + '. ' + suggestions[id].explanation : '';
}
function languageName(code) {
  return (sheet.language_names[code.split('-')[0]] || code) + ' (' + code + ')';
}
function progress() {
  const done = forms.filter(f => !missing(f, state.answers[f.id])).length;
  byName('bar').value = done;
  const judged = forms.filter(f => state.answers[f.id] && state.answers[f.id].evidence).length;
  byName('done').textContent = done + ' of ' + forms.length + ' answered' +
    (sheet.kind === 'rest' ? ', ' + judged + (judged === 1 ? ' explanation' : ' explanations') + ' checked' : '');
}
function changed(card) { draw(card); progress(); save(); }
function drawAll() {
  byName('reader-name').value = state.reader.name;
  byName('reader-languages').value = state.reader.languages;
  cards.forEach(draw); progress();
}

function choose(card, place, value) {
  if (!named()) { draw(card); return; }
  const answer = answerOf(card.id), have = at(answer, place);
  if (have.choice === value) return;
  answer.places[place] = {choice: value, detail: needsDetail(value) ? have.detail : ''};
  if (!needsDetail(value)) settle(byId.get(card.id), answer);
  changed(card);
}
// With the number keys: the place that has the focus, or the first without an answer. Then the next one gets the focus.
function chooseByKey(value) {
  const card = cards[current], form = byId.get(card.id);
  if (!named()) return;
  const focused = document.activeElement && document.activeElement.closest('.place');
  const open = form.places.find(p => !at(state.answers[card.id], p.id).choice);
  const place = focused && card.contains(focused) ? focused.dataset.place : (open || form.places[0]).id;
  choose(card, place, value);
  const boxes = [...card.querySelectorAll('.place')], index = boxes.findIndex(box => box.dataset.place === place);
  if (needsDetail(value)) boxes[index].querySelector('[data-detail]').focus();
  else if (index + 1 < boxes.length) { boxes[index + 1].focus(); boxes[index + 1].scrollIntoView({block: 'nearest'}); }
}
function reveal(card) {
  const form = byId.get(card.id), answer = answerOf(card.id);
  if (!suggestions || answer.revealed_at || missing(form, answer) || !named()) return;
  submitAll();
  answer.revealed_at = now();
  noteOpened(answer.revealed_at);
  save(); drawAll();
  card.querySelector('.answer').focus({preventScroll: true});
}

function mark(index) {
  cards[current].classList.remove('current');
  current = Math.max(0, Math.min(cards.length - 1, index));
  cards[current].classList.add('current');
}
function go(index) {
  if (index < 0 || index >= cards.length) { say(index < 0 ? 'This is the first word.' : 'This is the last word.'); return; }
  mark(index); say(''); cards[current].focus(); cards[current].scrollIntoView({block: 'start'});
}
function nextOpen() {
  for (let step = 1; step <= cards.length; step++) {
    const index = (current + step) % cards.length;
    if (missing(forms[index], state.answers[forms[index].id])) { go(index); return; }
  }
  say('Every word is answered.');
}

function result() {
  if (openedAt()) submitAll();
  const given = forms.filter(f => state.answers[f.id] && (state.answers[f.id].comment || Object.keys(state.answers[f.id].places).length));
  const verdicts = given.map(f => {
    const a = state.answers[f.id];
    settle(f, a);
    const complete = !missing(f, a);
    return {form_id: f.id, final_choice: overall(f, a), complete, resolved: complete && !f.not_shown.length,
      places: f.places.map(p => ({occurrence_id: p.id, context_sha256: p.context_sha256, ...at(a, p.id)})),
      places_not_shown: f.not_shown, comment: a.comment, first_submission: a.first, revealed_at: a.revealed_at,
      evidence_supported: a.evidence, history: a.history};
  });
  return {schema: sheet.verdicts_schema, sheet_id: sheet.sheet_id, export_id: sheet.export_id, sheet: sheet.kind, reader: state.reader,
    saved_at: now(), ai_opened_at: openedAt(), forms: forms.length, answered: verdicts.filter(v => v.complete).length, verdicts};
}
function saveFile() {
  if (!named()) return;
  const data = result(), link = document.createElement('a');
  save();
  link.href = URL.createObjectURL(new Blob([JSON.stringify(data, null, 1)], {type: 'application/json'}));
  link.download = sheet.file + '_answers_' + new Date().toLocaleDateString('en-CA') + '.json';
  document.body.append(link); link.click(); link.remove();
  setTimeout(() => URL.revokeObjectURL(link.href), 10000);
  say('Saved ' + data.answered + ' of ' + data.forms + ' answers to a file.');
}

const isText = value => typeof value === 'string';
const isTime = value => isText(value) && !Number.isNaN(Date.parse(value));
const isChoice = value => !!value && sheet.choices.includes(value.choice) && isText(value.detail);
function goodHistory(form, places, history) {
  if (!Array.isArray(history)) return false;
  const ids = new Set(form.places.map(p => p.id));
  const each = history.every(h => isChoice(h) && ids.has(h.place) && isTime(h.at) && isText(h.reader) && !!h.reader.trim());
  return each && form.places.every(p => {
    const last = history.filter(h => h.place === p.id).pop();
    return places[p.id] ? !!last && same(last, places[p.id]) : !last;
  });
}
function goodFirst(form, first, history) {
  if (!first || !isTime(first.at) || !isText(first.reader) || !first.reader.trim() || typeof first.blind !== 'boolean' || !isText(first.comment) || !first.places) return false;
  return !missing(form, first) && form.places.every(p => isChoice(first.places[p.id]) &&
    history.some(h => h.place === p.id && h.at <= first.at && same(h, first.places[p.id])));
}
function loadedAnswer(form, v) {
  const places = {};
  if (!Array.isArray(v.places) || v.places.length !== form.places.length) return null;
  for (const [i, p] of form.places.entries()) {
    const have = v.places[i];
    if (!have || have.occurrence_id !== p.id || have.context_sha256 !== p.context_sha256) return null;
    if (have.choice !== null && !isChoice(have)) return null;
    if (have.choice !== null) places[p.id] = {choice: have.choice, detail: have.detail};
  }
  const first = v.first_submission || null, opened = v.revealed_at || null, evidence = v.evidence_supported || null;
  if (!isText(v.comment) || !goodHistory(form, places, v.history) || (first && !goodFirst(form, first, v.history))) return null;
  if ((opened && (!first || !isTime(opened))) || (evidence && (!opened || !['yes', 'no', 'unsure'].includes(evidence)))) return null;
  return {places, comment: v.comment, first, revealed_at: opened, evidence, history: v.history};
}
function loaded(data) {
  if (!data || data.schema !== sheet.verdicts_schema || !Array.isArray(data.verdicts)) throw new Error('This file does not hold saved answers.');
  if (data.sheet_id !== sheet.sheet_id) throw new Error('These answers belong to another sheet.');
  const answers = {}, damaged = 'This file has been changed or is damaged.';
  for (const v of data.verdicts) {
    const form = v && byId.get(v.form_id), answer = form && !answers[v.form_id] ? loadedAnswer(form, v) : null;
    if (!answer) throw new Error(damaged);
    answers[v.form_id] = answer;
  }
  const opened = data.ai_opened_at || null, reader = data.reader || {};
  if ((opened && !isTime(opened)) || (!opened && Object.values(answers).some(a => a.revealed_at))) throw new Error(damaged);
  return {reader: {name: isText(reader.name) ? reader.name : '', languages: isText(reader.languages) ? reader.languages : ''}, answers, opened_at: opened};
}
// The AI's answers, from the manifest that was made together with this sheet.
function suggestionsOf(data) {
  const mine = data && data.schema === sheet.schema && data.sheets && data.sheets[sheet.kind];
  if (!mine || !data.ai_answers) throw new Error('This file does not hold the AI answers.');
  if (mine.sheet_id !== sheet.sheet_id) throw new Error('These AI answers belong to another sheet.');
  const out = {};
  for (const f of forms) {
    const answer = data.ai_answers[f.id];
    if (!answer || !isText(answer.language) || !isText(answer.explanation)) throw new Error('This file has been changed or is damaged.');
    out[f.id] = {language: answer.language, explanation: answer.explanation};
  }
  return out;
}
async function fromFile(input, wrong, take) {
  const file = input.files[0];
  input.value = '';
  if (!file) return;
  try { take(JSON.parse(await file.text())); }
  catch (e) { say(e instanceof SyntaxError ? wrong : e.message); }
}
function takeAnswers(data) {
  const next = loaded(data), have = forms.filter(f => state.answers[f.id] && Object.keys(state.answers[f.id].places).length).length;
  if (have && !confirm('Replace the answers to ' + have + (have === 1 ? ' word' : ' words') + ' on this page with the ones in the file?')) return;
  state = next; drawAll(); save();
  say('Loaded the answers to ' + Object.keys(state.answers).length + ' words.');
}
function takeSuggestions(data) {
  suggestions = suggestionsOf(data); drawAll();
  say('The AI answers are loaded. Each one opens after you answer for every place of its word.');
}

cards.forEach((card, index) => {
  card.addEventListener('focusin', () => mark(index));
  card.addEventListener('change', event => {
    const el = event.target, box = el.closest('.place');
    if (el.matches('.evidence input')) { answerOf(card.id).evidence = el.value; changed(card); }
    else if (box && el.type === 'radio') choose(card, box.dataset.place, el.value);
    else if (box) { settle(byId.get(card.id), answerOf(card.id)); save(); }
  });
  card.addEventListener('input', event => {
    const el = event.target, box = el.closest('.place');
    if (el.matches('[data-comment]')) answerOf(card.id).comment = el.value;
    else if (el.matches('[data-detail]')) answerOf(card.id).places[box.dataset.place].detail = el.value;
    else return;
    changed(card);
  });
  card.querySelector('.reveal').addEventListener('click', () => reveal(card));
});
byName('reader-name').addEventListener('input', e => { state.reader.name = e.target.value; save(); });
byName('reader-languages').addEventListener('input', e => { state.reader.languages = e.target.value; save(); });
byName('previous').addEventListener('click', () => go(current - 1));
byName('next').addEventListener('click', () => go(current + 1));
byName('open').addEventListener('click', nextOpen);
byName('save').addEventListener('click', saveFile);
byName('load').addEventListener('change', e => fromFile(e.target, 'This file does not hold saved answers.', takeAnswers));
byName('load-ai').addEventListener('change', e => fromFile(e.target, 'This file does not hold the AI answers.', takeSuggestions));
document.addEventListener('keydown', event => {
  const el = event.target;
  if (!byName('keys').checked || event.ctrlKey || event.metaKey || event.altKey) return;
  if (el.matches('select, textarea, input[type=text]')) return;
  const key = event.key.toLowerCase(), n = Number(key);
  if (n >= 1 && n <= sheet.choices.length) chooseByKey(sheet.choices[n - 1]);
  else if (key === 'n') go(current + 1);
  else if (key === 'p') go(current - 1);
  else if (key === 'u') nextOpen();
  else return;
  event.preventDefault();
});
try {
  const kept = JSON.parse(localStorage.getItem(storeKey) || 'null');
  if (kept && kept.answers && kept.reader) state = kept;
} catch (e) { say('This browser can\u2019t keep your answers. Save them to a file before you close the page.'); }
mark(0); drawAll();
