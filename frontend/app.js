/* Xưởng video — v0.6: nhiều series, nhiều template. Gọi thẳng API của backend/app.py. */
const $ = s => document.querySelector(s);
const $$ = s => [...document.querySelectorAll(s)];
const esc = v => String(v ?? '').replace(/[&<>"']/g, c =>
  ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const api = (p, o) => fetch(p, {headers: {'Content-Type': 'application/json', 'X-Xuong-Agent': '1'}, ...o})
  .then(r => {
    if (!r.ok) return r.json().catch(() => ({})).then(j => {
      const err = new Error(j.detail || r.statusText); err.status = r.status; throw err;
    });
    return r.json();
  });
const post = (p, body, method = 'POST') => api(p, {method, body: JSON.stringify(body || {})});

const ICON_REFRESH = '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M13 3.5v3h-3M3 12.5v-3h3M12.6 6.5A5 5 0 0 0 3.6 5M3.4 9.5a5 5 0 0 0 9 1.5" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></svg>';
const ICON_SPARK = '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M8 1.5l1.4 4.1 4.1 1.4-4.1 1.4L8 12.5 6.6 8.4 2.5 7l4.1-1.4zM13 11.5l.6 1.4 1.4.6-1.4.6-.6 1.4-.6-1.4-1.4-.6 1.4-.6z" fill="none" stroke="currentColor" stroke-width="1.3" stroke-linejoin="round"/></svg>';
const ICON_COPY = '<svg viewBox="0 0 16 16" aria-hidden="true"><rect x="5.5" y="5.5" width="8" height="8" rx="1.5" fill="none" stroke="currentColor" stroke-width="1.4"/><path d="M10.5 3.5v-.5A1.5 1.5 0 0 0 9 1.5H4A1.5 1.5 0 0 0 2.5 3v5A1.5 1.5 0 0 0 4 9.5h.5" fill="none" stroke="currentColor" stroke-width="1.4"/></svg>';
const ICON_CHECK = '<svg viewBox="0 0 16 16" width="12" height="12" aria-hidden="true"><path d="M3.5 8.5l3 3 6-7" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>';
const ICON_UP = '<svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true"><path d="M4 10l4-4 4 4" fill="none" stroke="currentColor" stroke-width="1.6"/></svg>';
const ICON_DOWN = '<svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true"><path d="M4 6l4 4 4-4" fill="none" stroke="currentColor" stroke-width="1.6"/></svg>';

const STATUS_LABEL = {done: 'đã xong', draft: 'nháp', rendering: 'đang dựng',
  scheduled: 'đã hẹn đăng', failed: 'lỗi', qc_fail: 'QC chưa đạt', todo: 'chưa làm'};
const statusLabel = s => STATUS_LABEL[s] || s;
const VOICE_LABEL = {ronan: 'giọng Ronan', edge_tts: 'Edge-TTS nháp', cit_voice: 'giọng CIT Voice Studio', edge_tts_draft: 'Edge-TTS nháp',
  silent_sample: 'chưa có giọng thật', silent_chosen: 'không giọng (chọn)', museai: 'giọng MuseAI'};
const voiceLabel = v => VOICE_LABEL[v] || v;
const STEPS = [['script', 'Viết kịch bản'], ['draw', 'Vẽ hình'], ['voice', 'Đọc giọng'],
  ['render', 'Dựng video'], ['qc', 'Kiểm tra chất lượng']];
// MuseAI làm gộp vẽ + giọng + dựng trong một bước → không hiện 2 bước "đã xong" giả.
const STEPS_MUSE = [['script', 'Viết kịch bản'], ['render', 'MuseAI vẽ, đọc giọng và dựng'],
  ['qc', 'Kiểm tra chất lượng']];
const ICON_X = '<svg viewBox="0 0 16 16" width="11" height="11" aria-hidden="true"><path d="M4.5 4.5l7 7m0-7l-7 7" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>';
const STEP_LABEL = {script: 'Viết kịch bản', draw: 'Vẽ hình', voice: 'Đọc giọng', render: 'Dựng video',
  qc: 'Kiểm tra chất lượng'};
const stepLabel = (k, museai) => (museai && k === 'render' ? STEPS_MUSE[1][1] : STEP_LABEL[k]) || k;
const RENDERER_LABEL = {local: 'Dựng tại máy', stickman: 'Hoạt hình', museai: 'MuseAI'};
const fmtDur = ms => { const s = Math.max(0, Math.round(ms / 1000));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`; };
const STATUS_RANK = {scheduled: 6, done: 5, rendering: 4, qc_fail: 3, failed: 2, draft: 1};
const TIMES = ['18:00', '18:30', '19:00', '19:30', '20:00', '20:30', '21:00', '21:30', '22:00'];
const SERIES_KEY = 'xuong-video-series';

const state = {
  series: [], sid: null, detail: null, projects: [], templates: [], tplId: 't1',
  mode: 'suggest', sug: null, epId: null, todayEp: null, hook: null, altIndex: -1,
  manualPid: null, manualEpId: null,
  currentProject: null, runningPid: null, runningEp: null, pollTimer: null, job: null, clockTimer: null, histOpen: new Set(), histReq: 0,
  chat: [], chatBusy: false, chatError: null,
  mineFilter: 'all', sdId: undefined, drafts: [], te: null,
};

/* ---------- Tiện ích ---------- */
const curSeries = () => state.series.find(s => s.id === state.sid);

/* Định dạng video: số cảnh + thời lượng. 150 từ/phút → số từ mục tiêu. */
const DEFAULT_FMT = {scenes: 6, dur_min: 45, dur_max: 60};
const DUR_PRESETS = [[30, 45], [45, 60], [60, 90], [90, 120], [120, 180], [180, 300], [240, 360], [300, 420], [360, 600]];
const MAX_SCENES = 45;   // khớp render/auto.py MAX_SCENES
const durLabel = (a, b) => (a % 60 === 0 && b % 60 === 0 && b >= 120) ? `${a / 60}–${b / 60} phút` : `${a}–${b} giây`;
const fmtOf = f => ({...DEFAULT_FMT, ...(f || {})});
const fmtLabel = f => { f = fmtOf(f); return `${f.scenes} cảnh · ${durLabel(f.dur_min, f.dur_max)} · ~${Math.round(f.dur_min * 2.5)}–${Math.round(f.dur_max * 2.5)} từ`; };
const sameFmt = (a, b) => { a = fmtOf(a); b = fmtOf(b); return a.scenes === b.scenes && a.dur_min === b.dur_min && a.dur_max === b.dur_max; };
const templateFits = f => { f = fmtOf(f); return f.scenes === 6 && f.dur_max <= 60 && f.dur_min >= 40; };
function fillFmt(scSel, durSel, f) {
  f = fmtOf(f);
  scSel.innerHTML = Array.from({length: MAX_SCENES - 2}, (_, i) => i + 3)
    .map(n => `<option value="${n}" ${n === f.scenes ? 'selected' : ''}>${n} cảnh</option>`).join('');
  const presets = DUR_PRESETS.some(([a, b]) => a === f.dur_min && b === f.dur_max)
    ? DUR_PRESETS : [...DUR_PRESETS, [f.dur_min, f.dur_max]].sort((x, y) => x[0] - y[0] || x[1] - y[1]);
  durSel.innerHTML = presets.map(([a, b]) =>
    `<option value="${a}-${b}" ${a === f.dur_min && b === f.dur_max ? 'selected' : ''}>${durLabel(a, b)}</option>`).join('');
}
function readFmt(scSel, durSel) {
  const [a, b] = durSel.value.split('-').map(Number);
  return {scenes: +scSel.value, dur_min: a, dur_max: b};
}
const seriesById = id => state.series.find(s => s.id === id);

/* Cấu hình dựng: máy dựng, giọng, tốc độ, model AI. Mỗi mục: riêng video → series → Cài đặt chung.
   Ô chọn rỗng = theo cấp trên; chỉ gửi các mục chọn khác. */
async function loadBuildOpts() {
  try { state.buildOpts = await api('/api/build/options'); } catch { state.buildOpts = null; }
}
const buildLabel = (k, v) => (state.buildOpts?.options[k].choices.find(c => c.value === v)?.label || v || '').split(' — ')[0];
// Mặc định cấp series = Cài đặt chung + các mục series chọn riêng
const seriesBuild = s => ({...(state.buildOpts?.defaults || {}), ...(s?.build || {})});
const BC_MAIN = ['voice', 'voice_rate', 'music', 'music_volume', 'ai_provider', 'script_model', 'agy_model'];
function fillBuild(box, picked, inherit, inheritName, onChange) {
  const O = state.buildOpts;
  if (!O) { box.innerHTML = '<p class="hint">Chưa tải được danh sách lựa chọn.</p>'; return; }
  box.innerHTML = O.keys.map(k => {
    const o = O.options[k];
    return `<div class="bc-field" data-key="${k}">
      <label for="${box.id}-${k}">${esc(o.label)}</label>
      <select id="${box.id}-${k}" class="full" data-k="${k}">
        <option value="">${esc(inheritName)} — ${esc(buildLabel(k, inherit[k]))}</option>
        ${o.choices.map(c => `<option value="${esc(c.value)}" ${picked?.[k] === c.value ? 'selected' : ''}>${esc(c.label)}</option>`).join('')}
        ${picked?.[k] && !o.choices.some(c => c.value === picked[k]) ? `<option value="${esc(picked[k])}" selected>${esc(k === 'music_volume' ? picked[k] + ' % (chỉnh bằng thanh kéo)' : picked[k])}</option>` : ''}
      </select>${k === 'music' ? '<button class="btn sm bc-listen" type="button">Nghe</button>' : ''}${o.note ? `<p class="field-hint">${esc(o.note)}</p>` : ''}</div>`;
  }).join('');
  box._inherit = inherit;
  box.querySelectorAll('.bc-field[data-key="stick_mix"], .bc-field[data-key="scene_styles"]').forEach(f => f.classList.add('hidden'));
  if (box.dataset.split) {   // studio (v2.7): "Giọng & nhạc" luôn hiện, phần còn lại gập trong "Tuỳ chỉnh nâng cao"
    const main = document.createElement('div'), adv = document.createElement('details');
    main.className = 'bc-main'; adv.className = 'bc-adv';
    adv.innerHTML = '<summary>Tuỳ chỉnh nâng cao <span class="muted" data-adv-sum></span></summary><div class="bc-adv-body"></div>';
    if (state.advOpen) adv.open = true;
    adv.addEventListener('toggle', () => { state.advOpen = adv.open; });
    box.querySelectorAll('.bc-field').forEach(f => {
      const hint = f.querySelector('.field-hint');
      if (hint) { f.title = hint.textContent; f.classList.add('has-note'); }
      (BC_MAIN.includes(f.dataset.key) ? main : adv.querySelector('.bc-adv-body')).appendChild(f);
    });
    box.append(main, adv);
  }
  // Kiểu video (máy dựng) + phong cách người que đã chọn bằng thanh “Kiểu video” phía trên → không lặp ở đây
  if (box.dataset.chooser) box.querySelectorAll('.bc-field[data-key="renderer"], .bc-field[data-key="stick_style"], .bc-field[data-key="stick_mix"], .bc-field[data-key="scene_styles"]')
    .forEach(f => f.classList.add('hidden'));
  box.querySelector('.bc-listen')?.addEventListener('click', e => {
    const sel = box.querySelector('select[data-k="music"]');
    previewPickedMusic(e.currentTarget, sel.value || inherit.music, box.id === 'buildFields' ? state.studioProj?.id : null);
  });
  const sync = () => {
    const eff = {...inherit, ...readBuild(box)};
    // Mục chỉ dành cho một máy dựng → làm mờ khi không dùng tới
    box.querySelectorAll('.bc-field').forEach(f => {
      const k = f.dataset.key;
      const prov = eff.ai_provider || 'claude';
      f.classList.toggle('unused', (eff.renderer === 'museai' && ['voice', 'voice_rate', 'music', 'music_volume'].includes(k)) ||
        (eff.music === 'none' && k === 'music_volume') ||
        (eff.renderer !== 'museai' && k === 'museai_model') ||
        (prov === 'agy' && k === 'script_model') ||
        (prov !== 'agy' && k === 'agy_model') ||
        (eff.renderer !== 'stickman' && ['stick_style', 'art_review', 'sfx', 'captions', 'camera', 'anim_physics', 'actor', 'actor_variant', 'ambient', 'mood_light', 'transition', 'beat_sync', 'outro'].includes(k)) ||
        (eff.music === 'none' && k === 'beat_sync'));
    });
    const advSum = box.querySelector('[data-adv-sum]');
    if (advSum) {
      const own = readBuild(box), n = Object.keys(own).filter(k => !BC_MAIN.includes(k) && !['renderer', 'stick_style'].includes(k)).length;
      advSum.textContent = n ? `· ${n} mục chỉnh riêng` : '· phụ đề, camera, chuyển cảnh, hiệu ứng, model AI…';
    }
    onChange && onChange(eff);
  };
  box.querySelectorAll('select').forEach(sel => sel.addEventListener('change', sync));
  sync();
}
function readBuild(box) {
  const out = {};
  box.querySelectorAll('select[data-k]').forEach(sel => { if (sel.value) out[sel.dataset.k] = sel.value; });
  return out;
}
function buildSummary(eff) {
  if (eff.renderer === 'museai') return `MuseAI · AI ${eff.museai_model}`;
  const v = eff.voice === 'silent' ? 'không giọng' : buildLabel('voice', eff.voice);
  const m = !eff.music || eff.music === 'none' ? '' : ' · nhạc ' + (eff.music === 'auto' ? 'tự chọn' : buildLabel('music', eff.music));
  const head = eff.renderer === 'stickman' ? 'Hoạt hình · ' + buildLabel('stick_style', eff.stick_style).split(' — ')[0].replace(/\s*\([^)]*\)\s*$/, '') : 'Vẽ tay';
  return `${head} · ${v}${eff.voice_rate && eff.voice_rate !== '+0%' ? ' ' + eff.voice_rate : ''}${m}`;
}

/* Chọn giọng/tốc độ ngay ở khối Dàn ý — là bản sao của ô trong "Cách dựng & giọng đọc" (bước 2):
   đổi ở đâu cũng được, lưu cùng cấu hình dựng của video (riêng video này). */
function mirrorOutlineVoice(eff) {
  const bar = $('#outlineVoiceBar'); if (!bar) return;
  for (const [id, key] of [['#outlineVoice', 'voice'], ['#outlineRate', 'rate']]) {
    const src = $('#buildFields select[data-k="' + (key === 'rate' ? 'voice_rate' : 'voice') + '"]'), dst = $(id);
    if (!src || !dst) continue;
    if (dst.dataset.src !== src.innerHTML) { dst.innerHTML = src.innerHTML; dst.dataset.src = src.innerHTML; }
    dst.value = src.value;
  }
  const muse = eff && eff.renderer === 'museai', own = readBuild($('#buildFields'));
  const info = $('#outlineVoiceInfo');
  if (info && eff) {
    const v = eff.voice === 'silent' ? 'không giọng' : buildLabel('voice', eff.voice);
    info.innerHTML = muse ? 'Giọng đọc: MuseAI tự đọc. <button class="link" type="button" data-go-style>Đổi kiểu video</button>'
      : `Giọng đọc: <b>${esc(v)}</b>${eff.voice_rate && eff.voice_rate !== '+0%' ? ' · ' + esc(eff.voice_rate) : ''} — nút <b>Nghe</b> ở mỗi cảnh đọc bằng giọng này. <button class="link" type="button" data-go-style>Đổi giọng</button>`;
    info.querySelector('[data-go-style]').onclick = () => { setStage(muse ? 'visual' : 'audio'); $('#pipelineBoard')?.scrollIntoView({behavior: 'smooth', block: 'start'}); };
  }
  $('#outlineVoiceNote').textContent = muse
    ? 'Đang dựng bằng MuseAI (tự đọc giọng riêng): giọng này chỉ để nghe thử. Muốn dùng khi dựng, chọn kiểu video “Hoạt hình” hoặc “Vẽ tay bảng trắng” ở bước 2.'
    : (own.voice || own.voice_rate ? 'Riêng video này.' : 'Đang theo series.');
}
for (const [id, k] of [['#outlineVoice', 'voice'], ['#outlineRate', 'voice_rate']]) {
  $(id)?.addEventListener('change', e => {
    stopVoice();                                   // đổi giọng thì dừng bản đang nghe
    const src = $('#buildFields select[data-k="' + k + '"]');
    if (src) { src.value = e.target.value; src.dispatchEvent(new Event('change')); }
    // Giọng/tốc độ chỉ có tác dụng khi dựng tại máy → chọn giọng ở đây thì tự chuyển máy dựng sang "Tại máy"
    const rend = $('#buildFields select[data-k="renderer"]');
    if (e.target.value && rend && state.buildEff?.renderer === 'museai') {
      setBuildKey($('#buildFields'), 'renderer', 'stickman');
      toast('MuseAI tự đọc giọng riêng — đã chuyển kiểu video sang “Hoạt hình” để dùng giọng này (đổi ở bước 2 → Phong cách vẽ).');
    }
  });
}

/* AI đề xuất giọng đọc theo nội dung dàn ý */
const OUTLINE_VOICE_AI = {tok: 0};
function applyOutlineVoice(voice, rate) {
  const v = $('#outlineVoice'), r = $('#outlineRate');
  if (![...v.options].some(o => o.value === voice)) { toast('Giọng này không còn trong danh sách.'); return; }
  v.value = voice; v.dispatchEvent(new Event('change'));
  if (rate && [...r.options].some(o => o.value === rate)) { r.value = rate; r.dispatchEvent(new Event('change')); }
}
function outlineScenesForAI() {
  const r = state.aiOutline;
  if (r && r.status === 'done' && (r.scenes || []).length) return r.scenes.map(s => ({title: s.title, text: s.text}));
  return (state.sug?.outline || []).map(o => ({title: o.title, text: o.summary}));
}
$('#outlineVoiceAI')?.addEventListener('click', async e => {
  const btn = e.currentTarget, box = $('#outlineVoiceSuggest'), tok = ++OUTLINE_VOICE_AI.tok;
  busy(btn, true, 'AI đang chọn giọng…'); btn.classList.add('loading');
  box.classList.remove('hidden', 'err'); box.textContent = 'AI đang đọc nội dung video và chọn giọng — khoảng 10–30 giây…';
  try {
    const r = await post('/api/voice/suggest', {title: $('#sugTitle')?.textContent || '', hook: state.hook || '',
      scenes: outlineScenesForAI(), series_id: state.sug?.series_id || state.sid, format: typeof fmtBody === 'function' ? fmtBody() : undefined});
    if (tok !== OUTLINE_VOICE_AI.tok) return;
    const alt = (r.alternatives || []).map((a, i) => `<li>Hoặc <b>${esc(a.label.split(' — ')[0])}</b> — ${esc(a.reason)}
      <button class="btn sm" type="button" data-vs-use="${i}">Dùng</button></li>`).join('');
    box.innerHTML = `<p><b>AI đề xuất: ${esc(r.label.split(' — ')[0])}</b> · tốc độ ${esc(r.rate_label)}</p>
      <p>${esc(r.reason)}</p>
      <p class="vs-actions"><button class="btn sm primary" type="button" id="vsUse">Dùng giọng này</button>
      <button class="btn sm say-try" type="button" id="vsTry">Nghe thử</button></p>${alt ? `<ul>${alt}</ul>` : ''}`;
    $('#vsUse').addEventListener('click', () => { applyOutlineVoice(r.voice, r.rate); toast('Đã chọn giọng ' + r.label.split(' — ')[0]); });
    $('#vsTry').addEventListener('click', ev => {
      const li = $('#sugOutline li'); if (!li) return;
      playVoice([{li, text: li.dataset.say}], ev.currentTarget, {voice: r.voice, voice_rate: r.rate});
    });
    box.querySelectorAll('[data-vs-use]').forEach(b => b.addEventListener('click', () => {
      const a = r.alternatives[+b.dataset.vsUse]; applyOutlineVoice(a.voice, r.rate); toast('Đã chọn giọng ' + a.label.split(' — ')[0]);
    }));
  } catch (err) {
    if (tok === OUTLINE_VOICE_AI.tok) { box.classList.add('err'); box.textContent = err.message; }
  } finally { busy(btn, false); btn.classList.remove('loading'); }
});

/* AI đề xuất chung (bước 2): phong cách vẽ + giọng/tốc độ + nhạc nền/âm lượng.
   Kết quả hiện thành các ô chọn đã điền sẵn lựa chọn của AI — người làm sửa, bỏ tick mục không muốn, rồi “Áp dụng”.
   Áp dụng = chọn template + đặt các ô trong “Cách dựng & giọng đọc” (riêng video này), lưu khi bấm Tạo video. */
const AI_BUILD = {tok: 0};
const AI_BUILD_ROWS = [
  {k: 'template', label: 'Phong cách vẽ', why: 'template_reason'},
  {k: 'voice', label: 'Giọng đọc', why: 'voice_reason', listen: 'voice'},
  {k: 'voice_rate', from: 'rate', label: 'Tốc độ đọc'},
  {k: 'music', label: 'Nhạc nền', why: 'music_reason', listen: 'music'},
  {k: 'music_volume', label: 'Âm lượng nhạc'},
];
function aiBuildOptions(k) {
  if (k === 'template') return `<optgroup label="Hoạt hình / đồ hoạ động">${(state.stickStyles || []).map(s =>
      `<option value="stick:${esc(s.id)}">${esc(s.name)}</option>`).join('')}</optgroup><optgroup label="Vẽ tay bảng trắng">${
      state.templates.map(t => `<option value="${esc(t.id)}">${esc(t.name)}</option>`).join('')}</optgroup>`;
  const src = $('#buildFields select[data-k="' + k + '"]');
  return src ? [...src.options].filter(o => o.value).map(o => `<option value="${esc(o.value)}">${esc(o.textContent)}</option>`).join('') : '';
}
$('#aiBuildBtn')?.addEventListener('click', async e => {
  const btn = e.currentTarget, box = $('#aiBuildBox'), tok = ++AI_BUILD.tok;
  busy(btn, true, 'AI đang chọn…'); btn.classList.add('loading');
  box.classList.remove('hidden', 'err');
  box.textContent = 'AI đang đọc nội dung video và chọn phong cách, giọng, nhạc. Mất khoảng 20–60 giây…';
  try {
    const r = await post('/api/build/suggest', {title: $('#sugTitle')?.textContent || $('#mTitle')?.value || '',
      hook: state.hook || $('#mHook')?.value || '', scenes: outlineScenesForAI(),
      series_id: state.sug?.series_id || state.sid, format: typeof fmtBody === 'function' ? fmtBody() : undefined});
    if (tok !== AI_BUILD.tok) return;
    const rows = AI_BUILD_ROWS.map(row => {
      const val = r[row.from || row.k];
      const opts = aiBuildOptions(row.k);
      const ok = val && opts.includes(`value="${esc(val)}"`);
      return `<div class="ab-row" data-k="${row.k}">
        <label class="ab-check"><input type="checkbox" ${ok ? 'checked' : ''} aria-label="Áp dụng ${esc(row.label)}"> ${esc(row.label)}</label>
        <span class="ab-pick"><select class="inline-select" aria-label="${esc(row.label)}">${ok ? '' : '<option value="">— AI chưa chọn được, bạn chọn —</option>'}${opts}</select>
        ${row.listen ? `<button class="btn sm" type="button" data-listen="${row.listen}">Nghe</button>` : ''}</span>
        ${row.why && r[row.why] ? `<p class="ab-why">${esc(r[row.why])}</p>` : ''}</div>`;
    }).join('');
    box.innerHTML = `${r.summary ? `<p class="ab-sum"><b>${esc(r.summary)}</b></p>` : ''}
      ${r.invalid?.length ? `<p class="ab-warn">AI chọn ${esc(r.invalid.join(', '))} không có trong danh sách — bạn tự chọn mục đó.</p>` : ''}
      ${rows}
      <p class="vs-actions"><button class="btn sm primary" type="button" id="abApply">Áp dụng các mục đã tick</button>
      <button class="btn sm" type="button" id="abClose">Bỏ qua</button></p>`;
    AI_BUILD_ROWS.forEach(row => {
      const sel = box.querySelector(`.ab-row[data-k="${row.k}"] select`), val = r[row.from || row.k];
      if (sel && val && [...sel.options].some(o => o.value === val)) sel.value = val;
      sel?.addEventListener('change', () => { sel.closest('.ab-row').querySelector('input').checked = !!sel.value; });
    });
    box.querySelector('[data-listen="voice"]')?.addEventListener('click', ev => {
      const li = $('#sugOutline li');
      const voice = box.querySelector('.ab-row[data-k="voice"] select').value;
      const rate = box.querySelector('.ab-row[data-k="voice_rate"] select').value || '+0%';
      if (!voice) { toast('Chọn một giọng trước.'); return; }
      if (li) playVoice([{li, text: li.dataset.say}], ev.currentTarget, {voice, voice_rate: rate});
      else toast('Chưa có dàn ý để đọc thử.');
    });
    box.querySelector('[data-listen="music"]')?.addEventListener('click', ev =>
      previewPickedMusic(ev.currentTarget, box.querySelector('.ab-row[data-k="music"] select').value, state.studioProj?.id));
    $('#abClose').addEventListener('click', () => { stopMusic(); stopVoice(); box.classList.add('hidden'); });
    $('#abApply').addEventListener('click', () => {
      const done = [];
      let local = false;
      box.querySelectorAll('.ab-row').forEach(row => {
        const k = row.dataset.k, val = row.querySelector('select').value;
        if (!row.querySelector('input').checked || !val) return;
        const meta = AI_BUILD_ROWS.find(x => x.k === k);
        if (k === 'template') {   // "stick:<id>" = phong cách hoạt hình; còn lại = template vẽ tay
          if (val.startsWith('stick:')) {
            setBuildKey($('#buildFields'), 'stick_style', val.slice(6));
            setBuildKey($('#buildFields'), 'renderer', 'stickman');
          } else { selectTemplate(val); setBuildKey($('#buildFields'), 'renderer', 'local'); }
          done.push(meta.label); return;
        }
        const src = $('#buildFields select[data-k="' + k + '"]');
        if (!src || ![...src.options].some(o => o.value === val)) return;
        src.value = val; src.dispatchEvent(new Event('change'));
        done.push(meta.label);
        if (['voice', 'voice_rate', 'music', 'music_volume'].includes(k)) local = true;
      });
      const rend = $('#buildFields select[data-k="renderer"]');
      if (local && rend && state.buildEff?.renderer === 'museai') {
        setBuildKey($('#buildFields'), 'renderer', 'stickman');
        done.push('kiểu video Hoạt hình (MuseAI không dùng giọng/nhạc của tool)');
      }
      stopMusic(); stopVoice();
      toast(done.length ? 'Đã áp dụng: ' + done.join(', ') + '. Lưu khi bấm Tạo video.' : 'Chưa tick mục nào.');
    });
  } catch (err) {
    if (tok === AI_BUILD.tok) { box.classList.add('err'); box.textContent = err.message; }
  } finally { busy(btn, false); btn.classList.remove('loading'); }
});

/* Nhạc nền (v1.7): nghe trước, tải nhạc lên, xoá bài tự tải. Dùng ở studio (bước 2) và Cài đặt.
   Một trình phát chung: bấm Nghe bài khác thì bài cũ dừng. */
const musicAudio = {el: null, id: null, btn: null};
const musicUrl = id => '/api/music/' + encodeURIComponent(id) + '/file';
function stopMusic() {
  if (musicAudio.el) { musicAudio.el.pause(); musicAudio.el = null; }
  const b = musicAudio.btn;
  if (b) {
    b.classList.remove('on'); b.closest('.ml-row')?.classList.remove('playing');
    if (b.classList.contains('ml-play')) b.setAttribute('aria-label', 'Nghe ' + (b.dataset.t || ''));
    else b.textContent = b.dataset.l || 'Nghe';
  }
  musicAudio.id = musicAudio.btn = null;
}
function playMusic(id, btn) {
  const same = musicAudio.id === id && musicAudio.btn === btn;
  stopMusic();
  if (same || !id) return;
  stopVoice();
  const a = new Audio(musicUrl(id));
  a.volume = 0.8;
  musicAudio.el = a; musicAudio.id = id; musicAudio.btn = btn;
  if (btn) {
    btn.classList.add('on'); btn.closest('.ml-row')?.classList.add('playing');
    if (btn.classList.contains('ml-play')) btn.setAttribute('aria-label', 'Dừng ' + (btn.dataset.t || ''));
    else { btn.dataset.l = btn.dataset.l || btn.textContent; btn.textContent = 'Dừng'; }
  }
  a.addEventListener('ended', stopMusic);
  a.play().catch(e => { stopMusic(); toast('Không phát được: ' + e.message); });
}
async function refreshMusicOpts() {
  await loadBuildOpts();  // danh sách bài trong ô “Nhạc nền” lấy từ /api/build/options
  const ch = state.buildOpts?.options.music?.choices || [];
  $$('select[data-k="music"]').forEach(sel => {     // cập nhật tại chỗ, giữ lựa chọn đang có
    const v = sel.value, first = sel.options[0];
    sel.innerHTML = ''; if (first) sel.appendChild(first);
    ch.forEach(c => sel.add(new Option(c.label, c.value)));
    sel.value = ch.some(c => c.value === v) ? v : '';
    sel.dispatchEvent(new Event('change'));
  });
}
// Nút “Nghe” cạnh ô Nhạc nền: phát bài đang chọn (Tự chọn → bài mà video này sẽ dùng)
async function previewPickedMusic(btn, val, pid) {
  if (musicAudio.btn === btn) { stopMusic(); return; }
  if (!val || val === 'none') { toast('Đang chọn “Không nhạc nền”.'); return; }
  let id = val;
  if (val === 'auto') {
    try {
      const d = await api('/api/music' + (pid ? '?pid=' + encodeURIComponent(pid) : ''));
      id = d.auto_pick || (d.tracks.find(t => t.auto) || d.tracks[0] || {}).id;
      if (!id) { toast('Thư viện nhạc trống.'); return; }
      if (!d.auto_pick) toast('“Tự chọn” chọn bài riêng cho từng video — đang phát thử một bài trong nhóm.');
    } catch (e) { toast('Lỗi: ' + e.message); return; }
  }
  playMusic(id, btn);
}
async function renderMusicLib(box, {pid, onUse} = {}) {
  if (!box) return;
  let d;
  try { d = await api('/api/music' + (pid ? '?pid=' + encodeURIComponent(pid) : '')); }
  catch (e) { box.innerHTML = `<p class="hint">Chưa tải được thư viện nhạc: ${esc(e.message)}</p>`; return; }
  const ICON = '<svg class="i-play" viewBox="0 0 16 16" aria-hidden="true"><path d="M5 3.2v9.6L12.8 8z" fill="currentColor"/></svg>'
    + '<svg class="i-stop" viewBox="0 0 16 16" aria-hidden="true"><rect x="4" y="4" width="8" height="8" rx="1.2" fill="currentColor"/></svg>';
  const nAuto = d.tracks.filter(t => t.auto).length;
  const rows = d.tracks.map(t => {
    const meta = [t.uploaded ? 'Tự tải lên' : t.artist, t.license].filter(Boolean).join(' · ');
    const tags = (d.auto_pick === t.id ? '<span class="ml-tag">“Tự chọn” dùng bài này</span>' : '')
      + (t.auto ? '' : '<span class="ml-tag dim">Ngoài nhóm “Tự chọn”</span>');
    return `<li class="ml-row${musicAudio.id === t.id ? ' playing' : ''}" data-id="${esc(t.id)}">
      <button class="ml-play" type="button" data-t="${esc(t.title)}" aria-label="Nghe ${esc(t.title)}">${ICON}</button>
      <div class="ml-info">
        <div class="ml-title-line"><b>${esc(t.title)}</b>${t.mood ? `<span class="ml-mood">${esc(t.mood)}</span>` : ''}</div>
        <div class="ml-meta">${esc(meta)}${tags}</div>
      </div>
      <div class="ml-acts">${onUse ? '<button class="btn sm ml-use" type="button">Dùng cho video này</button>' : ''}
        ${t.uploaded ? '<button class="btn sm ml-del" type="button">Xoá</button>' : ''}</div></li>`;
  }).join('');
  box.innerHTML = `<div class="ml-card">
    <div class="ml-head"><span>${d.tracks.length} bài trong thư viện</span>${d.tracks.length ? `<span>${nAuto} bài trong nhóm “Tự chọn”</span>` : ''}</div>
    <ul class="ml-list">${rows || '<li class="ml-empty">Thư viện trống — tải một bài lên bên dưới.</li>'}</ul>
    <div class="ml-up">
      <input type="file" class="hidden ml-file" accept="${d.exts.map(e => '.' + e).join(',')},audio/*">
      <div class="ml-drop">
        <span>Kéo thả file nhạc vào đây hoặc</span>
        <button class="btn sm ml-pick" type="button">Chọn file…</button>
        <small>${esc(d.exts.join(', '))} · tối đa ${d.max_mb} MB</small>
      </div>
      <form class="ml-form hidden" autocomplete="off">
        <p class="ml-file-name muted ml-msg" role="status"></p>
        <div class="ml-form-grid">
          <div class="field"><label>Tên bài</label><input class="full ml-title" maxlength="80"></div>
          <div class="field"><label>Tâm trạng <span class="opt">tuỳ chọn</span></label><input class="full ml-mood" maxlength="60" placeholder="vd. vui tươi, nhẹ nhàng"></div>
        </div>
        <div class="field"><label>Dòng ghi nguồn khi đăng <span class="opt">nếu giấy phép yêu cầu</span></label><input class="full ml-credit" maxlength="300" placeholder="vd. Nhạc: “Tên bài” — Tác giả (nguồn), CC BY 4.0"></div>
        <div class="ml-actions">
          <label class="set-toggle"><input type="checkbox" class="ml-auto" checked> Cho vào nhóm “Tự chọn”</label>
          <span class="ml-actions-r"><button class="btn sm ml-cancel" type="button">Huỷ</button>
          <button class="btn sm primary ml-send" type="submit">Tải lên</button></span>
        </div>
      </form>
    </div></div>
    <p class="ml-note">Chỉ tải nhạc bạn có quyền dùng (tự sáng tác, đã mua giấy phép hoặc miễn phí bản quyền) — nhạc dính bản quyền có thể khiến video bị tắt tiếng hoặc gỡ.</p>`;
  box.querySelectorAll('.ml-row').forEach(li => {
    const id = li.dataset.id;
    li.querySelector('.ml-play').addEventListener('click', e => playMusic(id, e.currentTarget));
    li.querySelector('.ml-use')?.addEventListener('click', () => onUse(id));
    li.querySelector('.ml-del')?.addEventListener('click', async () => {
      if (!confirm('Xoá bài “' + li.querySelector('b').textContent + '” khỏi thư viện? Video đã dựng không bị ảnh hưởng.')) return;
      if (musicAudio.id === id) stopMusic();
      try { await api('/api/music/' + encodeURIComponent(id), {method: 'DELETE'}); toast('Đã xoá bài nhạc'); await refreshMusicOpts(); renderAllMusicLibs(); }
      catch (err) { toast('Lỗi: ' + err.message); }
    });
  });
  const file = box.querySelector('.ml-file'), form = box.querySelector('.ml-form');
  const drop = box.querySelector('.ml-drop');
  box.querySelector('.ml-pick').addEventListener('click', () => file.click());
  const takeFile = () => {
    const f = file.files[0]; if (!f) return;
    if (f.size > d.max_mb * 1048576) { toast(`File quá lớn (tối đa ${d.max_mb} MB)`); file.value = ''; return; }
    form.querySelector('.ml-title').value = f.name.replace(/\.[^.]+$/, '');
    form.querySelector('.ml-msg').textContent = f.name + ' · ' + (f.size / 1048576).toFixed(1) + ' MB';
    form.classList.remove('hidden'); drop.classList.add('hidden');
    form.querySelector('.ml-title').focus();
  };
  file.addEventListener('change', takeFile);
  drop.addEventListener('dragover', e => { e.preventDefault(); drop.classList.add('over'); });
  drop.addEventListener('dragleave', () => drop.classList.remove('over'));
  drop.addEventListener('drop', e => {
    e.preventDefault(); drop.classList.remove('over');
    const f = e.dataTransfer.files[0]; if (!f) return;
    const ext = (f.name.split('.').pop() || '').toLowerCase();
    if (!d.exts.includes(ext)) { toast('Chỉ nhận file ' + d.exts.join(', ')); return; }
    const dt = new DataTransfer(); dt.items.add(f); file.files = dt.files; takeFile();
  });
  box.querySelector('.ml-cancel').addEventListener('click', () => { form.classList.add('hidden'); drop.classList.remove('hidden'); file.value = ''; });
  form.addEventListener('submit', async e => {
    e.preventDefault();
    const f = file.files[0]; if (!f) return;
    const btn = form.querySelector('.ml-send'), q = new URLSearchParams({name: f.name,
      title: form.querySelector('.ml-title').value.trim(), mood: form.querySelector('.ml-mood').value.trim(),
      credit: form.querySelector('.ml-credit').value.trim(), auto: form.querySelector('.ml-auto').checked ? '1' : '0'});
    busy(btn, true, 'Đang tải lên…');
    try {
      const r = await fetch('/api/music?' + q, {method: 'POST', body: f,
        headers: {'Content-Type': 'application/octet-stream', 'X-Xuong-Agent': '1'}});
      const j = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(j.detail || r.statusText);
      toast('Đã thêm bài “' + j.track.title + '” vào thư viện');
      await refreshMusicOpts(); renderAllMusicLibs();
    } catch (err) { form.querySelector('.ml-msg').textContent = 'Lỗi: ' + err.message; }
    finally { busy(btn, false); }
  });
}
function renderAllMusicLibs() {
  if ($('#studioMusic')?.open) renderMusicLib($('#studioMusicBody'), {pid: state.studioProj?.id, onUse: useStudioMusic});
  if ($('#setMusicLib')?.dataset.loaded) renderMusicLib($('#setMusicLib'));
}
function useStudioMusic(id) {
  const sel = $('#buildFields select[data-k="music"]');
  if (!sel) return;
  sel.value = id; sel.dispatchEvent(new Event('change'));
  toast('Video này sẽ dùng nhạc nền đã chọn (áp dụng khi bấm Tạo video).');
}
$('#studioMusic')?.addEventListener('toggle', e => { if (e.currentTarget.open) renderAllMusicLibs(); else stopMusic(); });

// Studio: cấu hình của video đang mở (hoặc video sắp tạo) — mặc định theo series của nó
function initStudioBuild(proj, series) {
  const inherit = seriesBuild(series);
  state.studioProj = proj || null;
  loadUserPhotos(proj?.id);
  fillBuild($('#buildFields'), proj?.build_override || {}, inherit, 'Theo series', eff => {
    const own = Object.keys(readBuild($('#buildFields'))).length;
    state.buildEff = eff;
    $('#upKindNote').classList.toggle('hidden', eff.renderer === 'stickman');
    mirrorOutlineVoice(eff);
    renderStyleBlock();
    $('#buildSum').textContent = buildSummary(eff) + (own ? ' · riêng video này' : '');
    if (state.stage) updateStages();
  });
}
const buildBody = () => { const b = readBuild($('#buildFields')); return Object.keys(b).length ? b : 'series'; };
const templateOf = id => state.templates.find(t => t.id === id) || state.templates.find(t => t.id === 't1') || state.templates[0] || {};
const unitOf = sid => (seriesById(sid) || {}).unit || 'Tập';
const bestOf = list => list.sort((a, b) => (STATUS_RANK[b.status] || 0) - (STATUS_RANK[a.status] || 0))[0];
const projectForEp = eid => bestOf(state.projects.filter(p => p.episode_id === eid));
const epLabel = (sid, n) => `${unitOf(sid)} ${n}`;
const statusChip = st => st ? `<span class="st ${st}"><i></i>${statusLabel(st)}</span>` : '';
const timeOptions = sel => [...new Set([...TIMES, sel].filter(Boolean))].sort()
  .map(t => `<option value="${t}" ${t === sel ? 'selected' : ''}>${t}</option>`).join('');

function toast(msg) {
  const t = $('#toast');
  t.textContent = msg;
  t.classList.remove('hidden');
  t.classList.add('show');
  clearTimeout(toast._t);
  toast._t = setTimeout(() => t.classList.remove('show'), 3400);
}

// Bấm 2 lần mới thực hiện (thay hộp thoại xác nhận của trình duyệt)
function confirmClick(btn, label, fn) {
  if (btn.dataset.armed) { delete btn.dataset.armed; btn.textContent = btn.dataset.orig; fn(); return; }
  btn.dataset.orig = btn.textContent; btn.dataset.armed = '1'; btn.textContent = label;
  setTimeout(() => { if (btn.dataset.armed) { delete btn.dataset.armed; btn.textContent = btn.dataset.orig; } }, 3500);
}

function busy(btn, on, label) {
  if (on) { btn.dataset.orig = btn.textContent; btn.textContent = label; btn.disabled = true; }
  else { btn.textContent = btn.dataset.orig || btn.textContent; btn.disabled = false; }
}

/* ---------- Xem trước template: ảnh render thật nếu có, không thì SVG gần đúng ---------- */
function svgPreview(t) {
  const k = t.stroke || 1, sw = w => (w * k).toFixed(1);
  const ink = t.ink || '#222', font = '"Chalkboard SE","Marker Felt","Comic Sans MS",cursive';
  let seed = 7;
  const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  const op = Math.min(0.55, (t.texture || 0) * 0.045);
  let dots = '';
  if (op > 0) for (let i = 0; i < 260; i++) dots += `<circle cx="${(rnd() * 1080).toFixed(0)}" cy="${(rnd() * 1920).toFixed(0)}" r="2.4"/>`;
  const rays = [...Array(8)].map((_, i) => {
    const a = i * Math.PI / 4, c = Math.cos(a), s = Math.sin(a);
    return `<line x1="${250 + c * 100}" y1="${600 + s * 100}" x2="${250 + c * 135}" y2="${600 + s * 135}"/>`;
  }).join('');
  const hand = t.hand ? `<g transform="translate(905 1700) rotate(-35)">
      <rect x="-14" y="-150" width="28" height="150" rx="6" fill="#f2c14e" stroke="${ink}" stroke-width="${sw(4)}"/>
      <path d="M-14 0 L0 34 L14 0 Z" fill="#f3e2c0" stroke="${ink}" stroke-width="${sw(4)}"/>
      <ellipse cx="6" cy="-150" rx="62" ry="48" fill="#f1c9a5" stroke="${ink}" stroke-width="${sw(4)}"/></g>` : '';
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1080 1920">
    <rect width="1080" height="1920" fill="${t.paper}"/>
    <g fill="${t.speckle_color || ink}" opacity="${op}">${dots}</g>
    ${t.border ? `<rect x="28" y="28" width="1024" height="1864" rx="10" fill="none" stroke="${ink}" stroke-width="${sw(5)}"/>` : ''}
    <text x="540" y="235" text-anchor="middle" font-family='${font}' font-size="92" fill="${ink}">VÌ SAO CÓ 4 MÙA?</text>
    <path d="M90 262 Q 300 252 540 264 T 990 258" fill="none" stroke="${t.accent}" stroke-width="${sw(7)}" stroke-linecap="round"/>
    <g stroke="${t.accent}" stroke-width="${sw(5)}" stroke-linecap="round">${rays}</g>
    <circle cx="250" cy="600" r="80" fill="${t.sun_fill}" stroke="${ink}" stroke-width="${sw(6)}"/>
    <circle cx="540" cy="700" r="120" fill="${t.earth_fill}" stroke="${ink}" stroke-width="${sw(6)}"/>
    <path d="M500 670 q30 -25 60 -5 q25 20 0 40 q-35 15 -60 -10 z" fill="#5f8f5c" stroke="${ink}" stroke-width="${sw(3)}"/>
    <path d="M400 700 L650 700 M620 680 L652 700 L620 720" fill="none" stroke="${t.accent}" stroke-width="${sw(7)}" stroke-linecap="round" stroke-linejoin="round"/>
    <text x="90" y="1000" font-family='${font}' font-size="52" fill="${ink}">Nghiêng 23,5° — không phải gần xa</text>
    <rect x="150" y="1618" width="780" height="92" rx="18" fill="${t.highlight}"/>
    <text x="540" y="1684" text-anchor="middle" font-family='${font}' font-size="60" fill="${ink}">Trục Trái Đất nghiêng 23,5°</text>
    ${hand}</svg>`;
  return 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(svg);
}
const tplSrc = t => t.builtin ? t.preview : svgPreview(t);
function tplImg(t, alt = '') {
  return `<img src="${esc(tplSrc(t))}" data-tid="${esc(t.id)}" alt="${esc(alt)}" loading="lazy" onerror="tplFallback(this)">`;
}
window.tplFallback = img => { img.onerror = null; img.src = svgPreview(templateOf(img.dataset.tid)); };

/* ---------- Đường dẫn (URL) cho từng màn ----------
   /create · /create/new (nhập thủ công) · /create/<series>/<tập> · /mine · /schedule
   /series · /series/new · /series/<id> · /templates · /templates/new[?from=<id>] · /templates/<id> · /settings */
const TABS = ['create', 'mine', 'schedule', 'series', 'templates', 'settings'];
let routing = false, pathTimer = null, pathWant = null;
function setPath(path) {
  if (routing) return;               // đang mở theo URL (tải trang / Back) — URL đã đúng
  pathWant = path;
  if (pathTimer) return;
  // gộp các lần đổi trong cùng một nhịp (vd. showTab rồi mở tập) thành một mục lịch sử
  pathTimer = setTimeout(() => {
    pathTimer = null;
    if (pathWant !== location.pathname + location.search) history.pushState(null, '', pathWant);
  }, 0);
}
function applyRoute() {
  const parts = location.pathname.split('/').filter(Boolean).map(decodeURIComponent);
  const q = new URLSearchParams(location.search);
  const tab = TABS.includes(parts[0]) ? parts[0] : 'create';
  routing = true;
  try {
    if (tab === 'create') {
      if (parts[1] === 'new') { showTab('create'); setMode('manual'); }
      else if (parts[1] && parts[2]) openEpisode(parts[2], parts[1]);
      else {
        showTab('create');
        if (state.mode !== 'suggest') setMode('suggest');
        else if (state.sug && state.epId !== state.todayEp && !state.loadingSug) loadSuggest();
      }
    } else if (tab === 'series' && parts[1]) {
      openSeriesDetail(parts[1] === 'new' ? null : parts[1]);
    } else if (tab === 'templates' && parts[1]) {
      showTab('templates');
      if (parts[1] === 'new') openTplEditor(null, templateOf(q.get('from'))?.id || 't1');
      else if (state.templates.some(t => t.id === parts[1] && !t.builtin)) openTplEditor(parts[1]);
    } else showTab(tab);
  } finally { routing = false; }
}
window.addEventListener('popstate', () => { if (state.series) applyRoute(); });

/* ---------- Điều hướng ---------- */
function showTab(tab) {
  setPath('/' + tab);
  $$('.nav-item').forEach(x => x.classList.toggle('active', x.dataset.tab === tab));
  $$('.view').forEach(v => v.classList.toggle('hidden', v.id !== 'tab-' + tab));
  if (tab === 'create' && state.mode === 'suggest' && state.sugSid !== state.sid && !state.loadingSug) loadSuggest();
  if (tab === 'mine') renderMine();
  if (tab === 'schedule') renderSchedule();
  if (tab === 'series') showSeriesList();
  if (tab === 'templates') showTplList();
  if (tab === 'settings') loadSettings();
  closeSwitcher();
  window.scrollTo({top: 0});
}
$$('.nav-item').forEach(b => b.addEventListener('click', () => showTab(b.dataset.tab)));
document.addEventListener('click', e => {
  const g = e.target.closest('[data-goto]');
  if (g) showTab(g.dataset.goto);
});
const activeTab = () => $('.nav-item.active')?.dataset.tab;

/* ---------- Dữ liệu chung ---------- */
async function refreshAll() {
  const [series, projects, tpl, stick] = await Promise.all([api('/api/series'), api('/api/projects'), api('/api/templates'),
    api('/api/stickman/styles').catch(() => ({styles: []}))]);
  state.series = series; state.projects = projects; state.templates = tpl.templates; state.stickStyles = stick.styles;
  if (!state.buildOpts) await loadBuildOpts();
  let sid = state.sid;
  if (!sid) try { sid = localStorage.getItem(SERIES_KEY); } catch { /* bỏ qua */ }
  if (!seriesById(sid)) sid = (series.find(s => s.kind === 'plan') || series[0] || {}).id;
  state.sid = sid;
  await loadDetail();
  renderChrome();
}

async function loadDetail() {
  state.detail = state.sid ? await api(`/api/series/${state.sid}`) : null;
}

async function refreshProjects() {
  const [series, projects] = await Promise.all([api('/api/series'), api('/api/projects')]);
  state.series = series; state.projects = projects;
  await loadDetail();
  renderChrome();
}

function renderChrome() {
  const s = curSeries();
  $('#switchName').textContent = s ? s.name : '–';
  $('#navMineCount').textContent = state.projects.length || '';
  $('#navSeriesCount').textContent = state.series.length || '';
  $('#navTplCount').textContent = ((state.templates?.length || 0) + (state.stickStyles?.length || 0)) || '';
  $('#seriesDone').textContent = s ? s.done_count : '–';
  $('#seriesTotal').textContent = s ? s.episode_count : '–';
  $('#gridLabel').textContent = s ? `Các ${s.unit.toLowerCase()}` : 'Các tập';
  renderGrid();
  renderSwitcher();
  renderTopicSelect();
  renderSeriesSelect();
}

function renderGrid() {
  const eps = state.detail?.episodes || [];
  $('#grid30').innerHTML = eps.length ? eps.map(e => {
    const st = e.project ? e.project.status : 'todo';
    return `<button class="cell ${st} ${e.id === state.epId ? 'current' : ''}" data-ep="${e.id}"
      title="${esc(epLabel(state.sid, e.n))} — ${esc(e.title)} (${statusLabel(st)})">${e.n}</button>`;
  }).join('') : '<p class="grid-empty">Chưa có tập nào.</p>';
  $$('#grid30 .cell').forEach(c => c.addEventListener('click', () => openEpisode(c.dataset.ep)));
}

function renderTopicSelect() {
  const eps = state.detail?.episodes || [];
  $('#topicSel').innerHTML = `<option value="">Chọn ${esc(unitOf(state.sid).toLowerCase())} khác…</option>` + eps.map(e => {
    const st = e.project?.status;
    return `<option value="${e.id}">${esc(epLabel(state.sid, e.n))} — ${esc(e.title)}${st ? ' · ' + statusLabel(st) : ''}</option>`;
  }).join('');
}
$('#topicSel').addEventListener('change', e => {
  if (e.target.value) loadSuggest(e.target.value);
  e.target.value = '';
});

function renderSeriesSelect() {
  const sel = $('#mSeries'), keep = sel.value;
  sel.innerHTML = state.series.map(s => `<option value="${s.id}">${esc(s.name)}${s.kind === 'loose' ? ' (ngoài kế hoạch)' : ` · ${s.episode_count} ${s.unit.toLowerCase()}`}</option>`).join('');
  sel.value = seriesById(keep) ? keep : state.sid;
}

/* ---------- Đổi series ---------- */
function renderSwitcher() {
  $('#switchMenu').innerHTML = state.series.map(s => `
    <button class="switch-item ${s.id === state.sid ? 'on' : ''}" role="option" aria-selected="${s.id === state.sid}" data-sid="${s.id}">
      <span class="si-name">${esc(s.name)}</span>
      <span class="si-meta">${s.kind === 'loose' ? `${s.episode_count} video lẻ` : `${s.done_count}/${s.episode_count} đã xong`}</span>
      ${s.id === state.sid ? `<span class="si-check">${ICON_CHECK}</span>` : ''}
    </button>`).join('') +
    `<div class="switch-sep"></div>
     <button class="switch-item act" data-act="new">Tạo series mới</button>
     <button class="switch-item act" data-act="manage">Quản lý series</button>`;
  $$('#switchMenu [data-sid]').forEach(b => b.addEventListener('click', () => { closeSwitcher(); setCurrentSeries(b.dataset.sid); }));
  $('#switchMenu [data-act="new"]').addEventListener('click', () => { showTab('series'); openSeriesDetail(null); });
  $('#switchMenu [data-act="manage"]').addEventListener('click', () => showTab('series'));
}
function closeSwitcher() {
  $('#switchMenu').classList.add('hidden'); $('#switchBtn').setAttribute('aria-expanded', 'false');
}
$('#switchBtn').addEventListener('click', e => {
  e.stopPropagation();
  const open = $('#switchMenu').classList.toggle('hidden') === false;
  $('#switchBtn').setAttribute('aria-expanded', open);
});
document.addEventListener('click', e => { if (!e.target.closest('.switcher')) closeSwitcher(); });

async function setCurrentSeries(sid, {quiet} = {}) {
  if (!seriesById(sid)) return;
  state.sid = sid;
  try { localStorage.setItem(SERIES_KEY, sid); } catch { /* bỏ qua */ }
  state.todayEp = null; state.altIndex = -1;
  await loadDetail();
  renderChrome();
  if (quiet) return;
  const tab = activeTab();
  if (tab === 'create' && state.mode === 'suggest') loadSuggest();
  if (tab === 'create' && state.mode === 'manual') { $('#mSeries').value = sid; updateManualSpec(); }
  if (tab === 'schedule') renderSchedule();
  if (tab === 'series' && !$('#seriesList').classList.contains('hidden')) renderSeriesCards();
  toast('Đang làm series “' + curSeries().name + '”');
}

async function openEpisode(eid, sid) {
  if (sid && sid !== state.sid) {
    if (!seriesById(sid)) { showTab('create'); return; }
    await setCurrentSeries(sid, {quiet: true});
  }
  showTab('create');
  setMode('suggest', true);
  loadSuggest(eid);
}

/* ---------- Chế độ: theo đề xuất / nhập thủ công ---------- */
$$('.seg-btn').forEach(b => b.addEventListener('click', () => setMode(b.dataset.mode)));
const MANUAL_EYEBROW = '<span>Nhập thủ công · thêm 1 tập mới</span>';

function setMode(mode, quiet) {
  state.mode = mode;
  $('#tab-create').classList.toggle('manual', mode === 'manual');
  $$('.seg-btn').forEach(b => {
    const on = b.dataset.mode === mode;
    b.classList.toggle('active', on); b.setAttribute('aria-selected', on);
  });
  if (quiet) return;
  if (mode === 'manual') setPath('/create/new');
  if (mode === 'suggest') { loadSuggest(state.sug && state.sug.series_id === state.sid ? state.sug.episode_id : undefined); return; }
  $('#createEmpty').classList.add('hidden'); $('#studio').classList.remove('hidden');
  $('#pendingNotice').classList.add('hidden');
  state.epId = state.manualEpId;
  $('#sugEyebrow').innerHTML = MANUAL_EYEBROW + (state.manualPid ? statusChip(projectForEp(state.manualEpId)?.status) : '');
  updateManualTitle();
  $('#sugReasons').innerHTML = '';
  $('#mSeries').value = state.manualPid ? (projectForEp(state.manualEpId)?.series_id || state.sid) : state.sid;
  updateManualSpec();
  if (!state.runningPid) resetOutput();
  setStage(state.manualPid && projectForEp(state.manualEpId)?.video_path ? 'produce' : 'content');
  setCta(state.runningEp && state.runningEp === state.epId ? 'busy' : state.manualPid ? 'redo' : 'new');
  if (state.manualPid && projectForEp(state.manualEpId)?.video_path && !state.runningPid) showResult(state.manualPid, true);
  renderGrid();
  if (!state.manualPid && !drawerOpen()) setTimeout(() => $('#mTitle').focus(), 0);
}

/* ---------- Sơ đồ dây chuyền 5 trạm: Nội dung → Hình ảnh → Giọng & Nhạc → Dựng & QC → Bìa & Đăng ---------- */
const STAGES = ['content', 'visual', 'audio', 'produce', 'publish'];
function setStage(stage) {
  if (stage === 'style') stage = 'visual';
  if (!STAGES.includes(stage)) stage = 'content';
  state.stage = stage;
  $$('.stage').forEach(b => { const on = b.dataset.stage === stage; b.classList.toggle('active', on); b.setAttribute('aria-selected', on); });
  $$('.pane').forEach(p => p.classList.toggle('hidden', p.dataset.pane !== stage));
  updateStages();
}
$$('.stage').forEach(b => b.addEventListener('click', () => {
  setStage(b.dataset.stage);
  const board = $('#pipelineBoard');
  if (board && board.getBoundingClientRect().top < 0) board.scrollIntoView({behavior: 'smooth', block: 'start'});
}));
$$('[data-go-stage]').forEach(b => b.addEventListener('click', () => {
  setStage(b.dataset.goStage);
  $('#pipelineBoard')?.scrollIntoView({behavior: 'smooth', block: 'start'});
}));
$('#sideLiveJump')?.addEventListener('click', () => {
  setStage('produce');
  $('#pipelineBoard')?.scrollIntoView({behavior: 'smooth', block: 'start'});
});
$('#sideStopBtn')?.addEventListener('click', stopJob);

function setStationVisual(stage, st, timeText = '') {
  const btn = $(`.station[data-stage="${stage}"]`);
  const led = $(`[data-led="${stage}"]`);
  const tm = $(`[data-st-time="${stage}"]`);
  if (btn) {
    btn.classList.toggle('st-done', st === 'done');
    btn.classList.toggle('st-running', st === 'running');
    btn.classList.toggle('st-error', st === 'error');
  }
  if (led) led.className = 'led ' + (st || 'idle');
  if (tm) tm.textContent = timeText || '';
}
function setWireState(idx, mode) {
  const w = $(`.pipe-wire[data-wire="${idx}"]`);
  if (!w) return;
  w.classList.toggle('passed', mode === 'passed');
  w.classList.toggle('active', mode === 'active');
}

// Dòng tóm tắt từng trạm + thông số Console phải + đèn LED & dây tín hiệu sống
function updateStages() {
  const hasVideo = !$('#resultBlock').classList.contains('hidden');
  const f0 = studioFmt();
  const nScenes = state.mode === 'manual' ? f0.scenes : ($$('#sugOutline > li').length || f0.scenes);
  const contentOk = state.mode === 'manual' ? !!$('#mTitle').value.trim() : true;
  $('#stgContent').textContent = state.mode === 'manual'
    ? ($('#mTitle').value.trim() ? `${f0.scenes}c · ${durLabel(f0.dur_min, f0.dur_max)}` : 'Chưa nhập tiêu đề')
    : `${nScenes}c · ${durLabel(f0.dur_min, f0.dur_max)}`;

  const eff = state.buildEff || {};
  const kind = eff.renderer || 'local';
  const visualTxt = kind === 'stickman'
    ? 'Hoạt hình · ' + buildLabel('stick_style', eff.stick_style || 'b1').split(' — ')[0].replace(/\s*\([^)]*\)\s*$/, '')
    : kind === 'museai' ? 'MuseAI (Chrome)' : 'Vẽ tay · ' + templateOf(state.tplId).name;
  let audioTxt = 'MuseAI tự đọc';
  if (kind !== 'museai') {
    const musicVal = !eff.music || eff.music === 'none'
      ? 'không nhạc'
      : eff.music === 'auto'
        ? (state.music?.length ? 'nhạc tự chọn' : 'chưa có nhạc')
        : buildLabel('music', eff.music);
    audioTxt = [(eff.voice === 'silent' ? 'Không giọng' : buildLabel('voice', eff.voice).split(' — ')[0]), musicVal].filter(Boolean).join(' · ');
  }

  $('#stgVisual').textContent = visualTxt;
  $('#stgAudio').textContent = audioTxt;
  if ($('#stgStyle')) $('#stgStyle').textContent = [visualTxt, audioTxt].join(' · ');

  const busy = !!state.runningPid && state.runningEp === state.epId;
  const jobVisible = !$('#jobBox').classList.contains('hidden');
  const qcBadgeTxt = $('#qcBadge')?.textContent?.trim();
  const qcPass = $('#qcBadge')?.classList.contains('pass');
  const qcWarn = $('#qcBadge')?.classList.contains('warn');
  $('#stgProduce').textContent = busy ? 'Đang chạy…' : hasVideo ? (qcBadgeTxt || 'Đã dựng xong') : 'Chưa dựng';
  $('#stgPublish').textContent = hasVideo ? (state.pubSum || 'Sẵn sàng đăng') : 'Chưa có video';

  // Thông số nhanh cột phải Console
  if ($('#conFmt')) $('#conFmt').textContent = `${nScenes} cảnh · ${durLabel(f0.dur_min, f0.dur_max)}`;
  if ($('#conKind')) $('#conKind').textContent = visualTxt;
  const prov = eff.ai_provider || state.providers?.default_provider || 'claude';
  const aiLbl = prov === 'agy'
    ? ('Antigravity' + (eff.agy_model ? ' · ' + eff.agy_model : ''))
    : ('Claude · ' + (eff.script_model || 'sonnet'));
  if ($('#conAi')) $('#conAi').textContent = aiLbl;
  if ($('#qsSpec')) $('#qsSpec').textContent = `${visualTxt} · ${audioTxt} · ${nScenes} cảnh`;

  $('#produceEmpty')?.classList.toggle('hidden', hasVideo || busy || jobVisible);
  $('#publishEmpty').classList.toggle('hidden', hasVideo);
  $('#goPublish').classList.toggle('hidden', !hasVideo || busy || state.stage === 'publish');
  $('#useSuggestBtn').classList.toggle('primary', !hasVideo || busy);
  $('#sideStopBtn')?.classList.toggle('hidden', !busy);

  // Đèn & dây mặc định (khi không có job sống của tập này)
  const J = state.job;
  if (J && J.eid === state.epId && (J.job.status === 'running' || J.job.status === 'failed')) {
    updatePipelineLive();
  } else {
    setStationVisual('content', hasVideo ? 'done' : contentOk ? 'ready' : 'idle');
    setStationVisual('visual', hasVideo ? 'done' : 'ready');
    setStationVisual('audio', hasVideo ? 'done' : 'ready');
    setStationVisual('produce', hasVideo ? (qcWarn ? 'warn' : qcPass === false ? 'error' : 'done') : 'idle');
    const pubDone = /đã hẹn|đã đăng/i.test(state.pubSum || '');
    setStationVisual('publish', pubDone ? 'done' : hasVideo ? 'ready' : 'idle');
    setWireState(1, hasVideo ? 'passed' : 'idle');
    setWireState(2, hasVideo ? 'passed' : 'idle');
    setWireState(3, hasVideo ? 'passed' : 'idle');
    setWireState(4, hasVideo ? 'passed' : 'idle');
    if ($('#pipeStatusLed')) $('#pipeStatusLed').className = 'led ' + (hasVideo ? 'done' : 'ready');
    if ($('#pipeStatusText')) $('#pipeStatusText').textContent = hasVideo ? 'Đã hoàn tất' : 'Sẵn sàng';
    if ($('#consoleLed')) $('#consoleLed').className = 'led ' + (hasVideo ? 'done' : 'ready');
    $('#sideLive')?.classList.add('hidden');
  }
  renderWorkflowDiagram();
}

const WF_KEY = 'xuong-video-wf-open';
function triggerWfEnter() {
  const panel = $('#workflowDiagram');
  if (!panel) return;
  panel.classList.remove('wf-enter');
  void panel.offsetWidth;
  panel.classList.add('wf-enter');
  clearTimeout(triggerWfEnter._t);
  triggerWfEnter._t = setTimeout(() => panel.classList.remove('wf-enter'), 680);
}
function setWfOpen(open, animate = true) {
  const wrap = $('#wfWrap');
  const panel = $('#workflowDiagram');
  const btn = $('#wfToggleBtn');
  if (wrap) wrap.classList.toggle('is-collapsed', !open);
  else if (panel) panel.classList.toggle('hidden', !open);
  if (btn) btn.setAttribute('aria-expanded', open ? 'true' : 'false');
  if (open && animate) triggerWfEnter();
  try { localStorage.setItem(WF_KEY, open ? '1' : '0'); } catch {}
}
(() => {
  let open = true;
  try { open = localStorage.getItem(WF_KEY) !== '0'; } catch {}
  setWfOpen(open, true);
})();
$('#wfToggleBtn')?.addEventListener('click', () => {
  const isOpen = $('#wfToggleBtn')?.getAttribute('aria-expanded') === 'true';
  setWfOpen(!isOpen, true);
});

const wfNodeHtml = n => `<button type="button" class="wf-node is-${n.st}${n.current ? ' is-current' : ''}" data-wf-stage="${n.stage}"${n.scroll ? ` data-wf-scroll="${n.scroll}"` : ''} title="${esc(n.title || n.name)}">
  <span class="wf-node-top"><i class="wf-dot ${n.st}"></i><span class="wf-code">${esc(n.code)}</span>${n.time ? `<span class="wf-time">${esc(n.time)}</span>` : ''}</span>
  <span class="wf-node-name">${esc(n.name)}</span>
  <span class="wf-node-sub">${esc(n.sub)}</span>
</button>`;

const wfArrowHtml = (cls = '') => `<span class="wf-arrow ${cls}" aria-hidden="true"><svg viewBox="0 0 22 14"><line x1="0" y1="7" x2="17" y2="7"/><path d="M13.5 3.5L18.5 7l-5 3.5"/></svg></span>`;

function renderWorkflowDiagram() {
  const canvas = $('#wfCanvas');
  if (!canvas) return;
  const eff = state.buildEff || {};
  const kind = eff.renderer || 'local';
  const muse = kind === 'museai';
  const stick = kind === 'stickman';
  const f0 = studioFmt();
  const nScenes = state.mode === 'manual' ? f0.scenes : ($$('#sugOutline > li').length || f0.scenes);
  const titleTxt = state.mode === 'manual'
    ? ($('#mTitle')?.value.trim() || '')
    : ($('#sugTitle')?.textContent?.trim() || '');
  const contentOk = state.mode === 'manual' ? !!titleTxt : true;
  const hasVideo = !$('#resultBlock')?.classList.contains('hidden');
  const qcBadge = $('#qcBadge');
  const qcWarn = hasVideo && !!qcBadge?.classList.contains('warn');
  const qcFail = hasVideo && !!qcBadge?.classList.contains('fail');
  const pubDone = /đã hẹn|đã đăng/i.test(state.pubSum || '');

  const J = state.job && state.job.eid === state.epId ? state.job : null;
  const j = J?.job;
  const jRun = j?.status === 'running';
  const jDone = j?.status === 'done';
  const jFail = j?.status === 'failed';
  const stepDefs = (J?.museai ?? muse) ? STEPS_MUSE : STEPS;
  const stepTimes = Object.fromEntries((j?.steps || []).map(x => [x.step, x]));
  const stepDur = k => {
    const tm = stepTimes[k];
    if (!tm) return '';
    const end = tm.end ? tm.end * 1000 : (jRun && j.step === k ? serverNow(J) : 0);
    return end ? fmtDur(end - tm.start * 1000) : '';
  };
  const stepOrder = stepDefs.map(d => d[0]);
  const curStepIdx = jDone ? stepOrder.length : (j ? Math.max(0, stepOrder.indexOf(j.step)) : -1);
  const stepState = k => {
    if (!J || (!jRun && !jFail && !jDone)) return hasVideo ? 'done' : 'idle';
    const i = stepOrder.indexOf(k);
    if (i < 0) return 'idle';
    if (jDone || i < curStepIdx) return 'done';
    if (i === curStepIdx) return jFail ? 'fail' : 'running';
    return 'idle';
  };
  const L = J?.live || {};

  // Nhãn engine ở góc tiêu đề sơ đồ
  const enginePill = $('#wfEnginePill');
  if (enginePill) {
    enginePill.textContent = muse ? 'MuseAI Chrome' : stick ? 'Hoạt hình người que' : 'Vẽ tay tại máy';
  }

  // Hàng 1: Chuẩn bị đầu vào (Trạm 01 → 02 → 03)
  const prov = eff.ai_provider || state.providers?.default_provider || 'claude';
  const aiName = prov === 'agy' ? 'AGY' : ('Claude ' + (eff.script_model || 'sonnet'));
  const visualShort = muse ? 'MuseAI (Chrome)' : stick
    ? buildLabel('stick_style', eff.stick_style || 'b1').split(' — ')[0].replace(/\s*\([^)]*\)\s*$/, '')
    : (templateOf(state.tplId).name || 'Vẽ tay');
  const voiceOff = !muse && eff.voice === 'silent';
  const voiceShort = muse ? 'MuseAI tự đọc' : voiceOff ? 'Không giọng'
    : eff.voice?.startsWith('cit:') ? 'CIT Voice' : (buildLabel('voice', eff.voice).split(' — ')[0] || 'Edge-TTS');
  const musicOff = muse || !eff.music || eff.music === 'none';
  const musicShort = muse ? 'Theo MuseAI' : musicOff ? 'Tắt nhạc'
    : eff.music === 'auto' ? (state.music?.length ? 'Nhạc tự chọn' : 'Thiếu file nhạc')
    : buildLabel('music', eff.music);

  const inputNodes = [
    {code: '01', name: 'Chủ đề & Kịch bản', stage: 'content', current: state.stage === 'content',
      st: hasVideo || jDone ? 'done' : contentOk ? 'ready' : 'idle',
      sub: titleTxt && titleTxt !== 'Đang chuẩn bị đề xuất…' ? `${nScenes}c · ${titleTxt}` : `${nScenes} cảnh · ${durLabel(f0.dur_min, f0.dur_max)}`,
      title: 'Bấm để mở Trạm 01: Nội dung'},
    {code: '02', name: 'Hình ảnh', stage: 'visual', current: state.stage === 'visual',
      st: hasVideo || jDone ? 'done' : 'ready', sub: visualShort,
      title: 'Bấm để mở Trạm 02: Hình ảnh'},
    {code: '03', name: 'Giọng & Nhạc', stage: 'audio', current: state.stage === 'audio',
      st: hasVideo || jDone ? 'done' : 'ready', sub: `${voiceShort} · ${musicShort}`,
      title: 'Bấm để mở Trạm 03: Giọng & Nhạc'},
  ];

  // Hàng 2: Dây chuyền xử lý (theo engine) → Xuất bản (Trạm 05)
  const scState = stepState('script');
  const scSub = L.script?.length ? `${L.script.length} cảnh${L.words ? ' · ' + L.words + ' từ' : ''}` : `${aiName} · ${nScenes} cảnh`;
  let engineNodes = [];
  if (muse) {
    const rState = stepState('render');
    engineNodes = [
      {code: '4.1', name: 'Kịch bản', stage: 'produce', scroll: 'job', st: scState, time: stepDur('script'),
        sub: scSub, current: jRun && j.step === 'script'},
      {code: '4.2', name: 'MuseAI dựng', stage: 'produce', scroll: 'job', st: rState, time: stepDur('render'),
        sub: rState === 'running' ? 'Chrome đang chạy…' : 'Vẽ + giọng + dựng', current: jRun && j.step === 'render'},
    ];
  } else {
    const dState = stepState('draw');
    const vRaw = stepState('voice');
    const vSilent = Array.isArray(L.voice_status) && L.voice_status.includes('silent_sample');
    const vState = voiceOff ? 'skipped' : (vRaw === 'done' && (vSilent || qcWarn)) ? 'warn' : vRaw;
    const rState = stepState('render');
    const mState = musicOff ? 'skipped' : (rState === 'done' || hasVideo ? 'done' : 'idle');
    engineNodes = [
      {code: '4.1', name: 'Kịch bản', stage: 'produce', scroll: 'job', st: scState, time: stepDur('script'),
        sub: scSub, current: jRun && j.step === 'script'},
      {code: '4.2', name: 'Phác hình', stage: 'produce', scroll: 'job', st: dState, time: stepDur('draw'),
        sub: L.draw?.length ? `${L.draw.length}/${L.n || nScenes} cảnh` : (stick ? 'Người que' : 'Vẽ tay AI'),
        current: jRun && j.step === 'draw'},
      {code: '4.3', name: 'Giọng TTS', stage: 'produce', scroll: 'job', st: vState, time: stepDur('voice'),
        sub: voiceOff ? 'Bỏ qua (tắt)' : (qcWarn && !jRun) ? 'Thiếu giọng' : L.voice ? `${L.voice}/${L.n || nScenes} cảnh${vSilent ? ' (thiếu)' : ''}` : (eff.voice?.startsWith('cit:') ? 'CIT Voice' : 'Edge-TTS ×3'),
        current: jRun && j.step === 'voice'},
      {code: '4.4', name: 'Dựng MP4', stage: 'produce', scroll: 'job', st: rState, time: stepDur('render'),
        sub: L.render ? `${L.render}/${L.n || nScenes} cảnh` : '9:16 · 30fps',
        current: jRun && j.step === 'render'},
      {code: '4.5', name: 'Trộn nhạc', stage: 'produce', scroll: 'job', st: mState,
        sub: musicOff ? 'Tắt nhạc' : musicShort},
    ];
  }
  const qcRaw = stepState('qc');
  const qcSt = qcFail ? 'fail' : qcWarn ? 'warn' : (hasVideo ? 'done' : qcRaw);
  const qcCode = muse ? '4.3' : '4.6';
  engineNodes.push({
    code: qcCode, name: 'QC kiểm tra', stage: 'produce', scroll: 'result',
    st: qcSt, time: stepDur('qc'),
    sub: qcFail ? 'QC chưa đạt' : qcWarn ? 'Thiếu giọng' : hasVideo ? 'QC đạt' : 'ffprobe · frame',
    current: (state.stage === 'produce' && !jRun) || (jRun && j.step === 'qc'),
  });
  const pubNode = {
    code: '05', name: 'Bìa & Đăng', stage: 'publish', current: state.stage === 'publish',
    st: pubDone ? 'done' : hasVideo ? 'ready' : 'idle',
    sub: hasVideo ? (pubDone ? state.pubSum : qcWarn ? 'Chờ giọng' : 'Chưa đăng') : 'Chưa có video',
    title: 'Bấm để mở Trạm 05: Bìa & Đăng',
  };
  const allRow2 = [...engineNodes, pubNode];

  const connCls = jRun ? 'running' : (hasVideo || jDone) ? 'done' : '';
  const connText = jRun ? `Đang chạy: ${stepLabel(j.step, muse)}` : (hasVideo || jDone) ? 'Đã chạy dây chuyền dựng' : 'Bấm “Tạo video ngay” → tự động chạy';
  const showFastRevoice = !muse && qcWarn && !!state.currentProject && !jRun;

  const html = `<div class="wf-row-wrap">
    <div class="wf-band"><span class="wf-band-lbl">1 · Thiết lập đầu vào</span><span class="wf-band-line"></span></div>
    <div class="wf-row wf-row-input">
      ${inputNodes.map((n, i) => wfNodeHtml(n) + (i < inputNodes.length - 1 ? wfArrowHtml(hasVideo || jDone ? 'done' : '') : '')).join('')}
    </div>
    <div class="wf-connector">
      <span class="wf-connector-bar"></span>
      <span class="wf-connector-pill ${connCls}">${esc(connText)}</span>
      <span class="wf-connector-bar"></span>
    </div>
    <div class="wf-band"><span class="wf-band-lbl">2 · Dựng tự động &amp; Xuất bản</span><span class="wf-band-line"></span></div>
    <div class="wf-row wf-row-engine">
      ${allRow2.map((n, i) => {
        const next = allRow2[i + 1];
        const aCls = !next ? '' : n.st === 'skipped' ? 'skipped' : next.st === 'running' ? 'running' : n.st === 'done' ? 'done' : '';
        return wfNodeHtml(n) + (next ? wfArrowHtml(aCls) : '');
      }).join('')}
    </div>
    ${showFastRevoice ? `<div class="wf-fast">
      <span class="wf-fast-note">Nhánh sửa nhanh (không vẽ lại hình): <b>Giọng TTS → Dựng MP4 → QC</b></span>
      <button type="button" class="wf-fast-btn" id="wfRevoiceBtn">Tạo lại giọng (~25s)</button>
    </div>` : ''}
  </div>`;

  if (html !== state.wfHtml) {
    canvas.innerHTML = html;
    state.wfHtml = html;
  }
}

$('#wfCanvas')?.addEventListener('click', ev => {
  const revoice = ev.target.closest('#wfRevoiceBtn');
  if (revoice && state.currentProject) {
    rebuildVoice(state.currentProject, revoice);
    return;
  }
  const node = ev.target.closest('[data-wf-stage]');
  if (!node) return;
  setStage(node.dataset.wfStage);
  const sc = node.dataset.wfScroll;
  if (sc === 'result' && !$('#resultBlock')?.classList.contains('hidden')) {
    $('#resultBlock').scrollIntoView({behavior: 'smooth', block: 'start'});
  } else if (sc === 'job' && !$('#jobBox')?.classList.contains('hidden')) {
    $('#jobBox').scrollIntoView({behavior: 'smooth', block: 'start'});
  } else {
    $('#pipelineBoard')?.scrollIntoView({behavior: 'smooth', block: 'start'});
  }
});

function updatePipelineLive() {
  const J = state.job;
  if (!J || J.eid !== state.epId) return;
  const j = J.job, done = j.status === 'done', failed = j.status === 'failed', run = j.status === 'running';
  const stepToStage = {script: 0, draw: 1, voice: 2, render: 3, qc: 3};
  const activeIdx = done ? 4 : (stepToStage[j.step] ?? 0);
  const t0 = j.created_at * 1000;
  const elapsed = fmtDur((j.finished_at ? j.finished_at * 1000 : serverNow(J)) - t0);

  STAGES.slice(0, 4).forEach((st, i) => {
    if (done) setStationVisual(st, 'done');
    else if (i < activeIdx) setStationVisual(st, 'done');
    else if (i === activeIdx) setStationVisual(st, failed ? 'error' : 'running', run ? elapsed : '');
    else setStationVisual(st, 'idle');
  });
  setStationVisual('publish', done ? 'ready' : 'idle');
  for (let w = 1; w <= 4; w++) {
    if (done) setWireState(w, 'passed');
    else if (w <= activeIdx) setWireState(w, 'passed');
    else if (w === activeIdx + 1 && run) setWireState(w, 'active');
    else setWireState(w, 'idle');
  }
  const curLabel = stepLabel(j.step, J.museai);
  if (run) $('#stgProduce').textContent = `${curLabel} · ${elapsed}`;
  else if (failed) $('#stgProduce').textContent = 'Dừng / Lỗi';

  if ($('#pipeStatusLed')) $('#pipeStatusLed').className = 'led ' + (done ? 'done' : failed ? 'error' : 'running');
  if ($('#pipeStatusText')) $('#pipeStatusText').textContent = done ? `Hoàn tất · ${elapsed}`
    : failed ? 'Dừng có lỗi' : `${curLabel} · ${elapsed}`;
  if ($('#consoleLed')) $('#consoleLed').className = 'led ' + (done ? 'done' : failed ? 'error' : 'running');

  const sl = $('#sideLive');
  if (sl) {
    sl.classList.toggle('hidden', !run || state.stage === 'produce');
    if (run) {
      $('#sideLiveText').textContent = curLabel;
      $('#sideLiveClock').textContent = elapsed;
    }
  }
  renderWorkflowDiagram();
}
$('#jobStop').addEventListener('click', stopJob);
$('#goPublish').addEventListener('click', () => { setStage('publish'); $('#pipelineBoard')?.scrollIntoView({behavior: 'smooth', block: 'start'}); });
// Sửa dàn ý = mở Hỏi AI (trợ lý duy nhất của app), gợi sẵn đầu câu nếu ô đang trống
$('#ocJump').addEventListener('click', () => {
  openDrawer();
  const t = $('#chatText');
  if (!t.value.trim()) { t.value = 'Sửa dàn ý tập này: '; autoGrow(); }
  setTimeout(() => { t.focus(); t.setSelectionRange(t.value.length, t.value.length); }, 80);
});

function updateManualTitle() {
  $('#sugTitle').textContent = $('#mTitle').value.trim() || 'Chủ đề của bạn';
  if (state.stage) updateStages();
}
// Định dạng ở cột phải studio: mặc định theo series, chọn khác = riêng video này
function initStudioFmt(proj) {
  const sid = state.mode === 'manual' ? $('#mSeries').value : (state.sug?.series_id || state.sid);
  initStudioBuild(proj, seriesById(proj?.series_id || sid));
  fillFmt($('#fmtScenes'), $('#fmtDur'), proj?.format_override || state.seriesFmt);
  $('#rebuildScript').checked = false;
  updateFmtHint();
}
function studioFmt() { return readFmt($('#fmtScenes'), $('#fmtDur')); }
function fmtBody() { return sameFmt(studioFmt(), state.seriesFmt) ? 'series' : studioFmt(); }
function updateFmtHint() {
  const f = studioFmt();
  const proj = state.mode === 'manual' ? (state.manualPid && projectForEp(state.manualEpId)) : projectForEp(state.epId);
  const parts = [sameFmt(f, state.seriesFmt) ? 'Theo định dạng của series' : `Riêng video này (series: ${fmtLabel(state.seriesFmt)})`,
    `~${Math.round(f.dur_min * 2.5)}–${Math.round(f.dur_max * 2.5)} từ`];
  if (!templateFits(f)) parts.push('AI viết kịch bản ở bước 1 (thêm ~1 phút)');
  $('#fmtHint').textContent = parts.join(' · ') + '.';
  const locked = proj?.script_locked && (proj.script || []).length;
  $('#rebuildWrap').classList.toggle('hidden', !locked);
  if (locked) $('#rebuildText').textContent =
    `Viết lại kịch bản từ đầu (đang dùng bản đã sửa riêng: ${proj.script.length} cảnh — để trống ô này thì Tạo lại giữ nguyên bản đó)`;
  const note = $('#outlineNote');
  if (state.mode === 'suggest' && state.aiOutline?.source === 'user' && state.aiOutline.status === 'done') {
    note.classList.add('hidden');   // dàn ý của người dùng: dựng đúng như vậy, không phải "khung 6 ý"
    $('#fmtHint').textContent = `Theo kịch bản của bạn: ${fmtLabel(f)} (Tạo video luôn dùng đúng số cảnh của dàn ý đã khoá).`;
    if (state.stage) updateStages();
    return;
  }
  note.classList.toggle('hidden', templateFits(f));
  note.textContent = templateFits(f) ? '' : `Video này ${fmtLabel(f)}: dàn ý dưới đây chỉ là khung 6 ý chính (tool không tự chia nhỏ). Khi bấm Tạo video, AI sẽ viết đủ ${f.scenes} cảnh dựa trên khung này.`;
  $('#outlineTitle').textContent = templateFits(f) ? 'Dàn ý' : 'Dàn ý (khung 6 ý chính)';
  if (state.stage) updateStages();
}
$('#fmtScenes').addEventListener('change', updateFmtHint);
$('#fmtDur').addEventListener('change', updateFmtHint);

function updateManualSpec() {
  const s = seriesById($('#mSeries').value);
  state.seriesFmt = s?.format || DEFAULT_FMT;
  if (!state.manualPid) initStudioFmt(null);
  $('#specSeries').textContent = s ? s.name : '–';
  $('#specDay').textContent = state.manualPid ? epLabel(s?.id, projectForEp(state.manualEpId)?.day) : 'tập mới';
  $('#timeInput').innerHTML = timeOptions(s?.schedule_time || '19:30');
  if (!state.manualPid && s && state.templates.length) selectTemplate(s.template_id);
}
$('#mSeries').addEventListener('change', updateManualSpec);

$('#mTitle').addEventListener('input', () => {
  updateManualTitle();
  $('#mTitleErr').textContent = ''; $('#mTitle').closest('.field').classList.remove('invalid');
  // Sửa tiêu đề sau khi đã tạo = làm chủ đề mới
  if (state.manualPid && !state.runningPid) {
    state.manualPid = null; state.manualEpId = null; state.epId = null;
    $('#sugEyebrow').innerHTML = MANUAL_EYEBROW;
    resetOutput(); setCta('new'); updateManualSpec();
  }
});

/* ---------- Phong cách trong studio ---------- */
function renderTemplates() {
  const s = state.mode === 'manual' ? seriesById($('#mSeries').value) : curSeries();
  $('#tplGrid').innerHTML = state.templates.map(t => `
    <button class="tpl ${t.id === state.tplId ? 'active' : ''}" data-id="${t.id}" aria-pressed="${t.id === state.tplId}">
      <span class="thumb">${tplImg(t)}<span class="check">${ICON_CHECK}</span></span>
      <b>${esc(t.name)}${s && t.id === s.template_id ? ' <span class="def">của series</span>' : ''}</b>
    </button>`).join('');
  $$('#tplGrid .tpl').forEach(b => b.addEventListener('click', () => selectTemplate(b.dataset.id)));
}

function selectTemplate(id) {
  state.tplId = templateOf(id).id;
  renderStyleBlock();
}

/* ---------- Kiểu video: Vẽ tay (template) / Người que (phong cách riêng) / MuseAI ----------
   Kiểu video = ô “renderer” của Cấu hình dựng; phong cách người que = ô “stick_style”. Chọn đúng giá trị
   đang kế thừa (series / Cài đặt chung) thì để ô trống = “theo cấp trên”, không ghi đè riêng. */
const KINDS = [['local', 'Vẽ tay bảng trắng'], ['stickman', 'Hoạt hình'], ['museai', 'MuseAI']];
const stickOf = id => (state.stickStyles || []).find(s => s.id === id) || (state.stickStyles || [])[0] || {id: 'b1', name: 'Nét tối giản (B1)', desc: '', preview: ''};
const stickImg = s => `<img src="${esc(s.preview || '')}" alt="" loading="lazy">`;
const boxEff = box => ({...(box?._inherit || {}), ...readBuild(box)});
function setBuildKey(box, k, v) {
  const sel = box?.querySelector(`select[data-k="${k}"]`);
  if (!sel) return;
  if (v && ![...sel.options].some(o => o.value === v)) sel.add(new Option(v, v));
  sel.value = box._inherit?.[k] === v ? '' : v;
  sel.dispatchEvent(new Event('change'));
}
const KIND_DESC = {local: 'Tay cầm bút vẽ dần trên giấy — template có sẵn.',
  stickman: 'Claude vẽ người que, tranh màu, đồ hoạ số liệu — hoặc tra cứu ảnh thật trên mạng — cho từng cảnh.',
  museai: 'Nhờ MuseAI tự vẽ, đọc giọng và xuất video (chậm, cần đăng nhập).'};
function renderKindSeg(seg, kind, onPick) {
  if (seg.classList.contains('kind-cards')) {
    seg.innerHTML = [['stickman', 'Hoạt hình'], ['local', 'Vẽ tay bảng trắng'], ['museai', 'MuseAI']].map(([k, l]) =>
      `<button type="button" class="kind-card ${k === kind ? 'active' : ''}" data-kind="${k}" role="radio" aria-checked="${k === kind}">
        <b>${l}</b><span>${KIND_DESC[k]}</span></button>`).join('');
    seg.querySelectorAll('.kind-card').forEach(b => b.addEventListener('click', () => onPick(b.dataset.kind)));
    return;
  }
  seg.innerHTML = KINDS.map(([k, l]) =>
    `<button type="button" class="seg-btn ${k === kind ? 'active' : ''}" data-kind="${k}" role="radio" aria-checked="${k === kind}">${l}</button>`).join('');
  seg.querySelectorAll('.seg-btn').forEach(b => b.addEventListener('click', () => onPick(b.dataset.kind)));
}
/* Ô "Phong cách vẽ": luôn hiện CẢ HAI nhóm — Người que (phong cách stickman-video-director) và Vẽ tay bảng
   trắng (template). Bấm thẻ nào thì kiểu video (renderer) chuyển theo thẻ đó; MuseAI chọn ở thanh trên. */
function styleGroupsHtml({kind, stickId, tplId, defStick, defTpl, mini}) {
  const cls = mini ? 'tm' : 'tpl', on = mini ? 'on' : 'active';
  const card = (attr, id, active, img, name, def) => mini
    ? `<button type="button" class="tm ${active ? on : ''}" ${attr}="${esc(id)}" aria-pressed="${active}" title="${esc(name)}">${img}<span>${esc(name)}</span></button>`
    : `<button type="button" class="${cls} ${active ? on : ''}" ${attr}="${esc(id)}" aria-pressed="${active}">
        <span class="thumb">${img}<span class="check">${ICON_CHECK}</span></span>
        <b>${esc(name)}${def ? ' <span class="def">của series</span>' : ''}</b></button>`;
  const stickCard = s => card('data-stick', s.id, kind === 'stickman' && s.id === stickId, stickImg(s), s.name, s.id === defStick);
  const all = state.stickStyles || [];
  const sticks = all.filter(s => !['motion', 'photo'].includes(s.group || 'stick')).map(stickCard);
  const motions = all.filter(s => s.group === 'motion').map(stickCard);
  const photos = all.filter(s => s.group === 'photo').map(stickCard);
  const tpls = state.templates.map(t => card('data-tpl', t.id, kind === 'local' && t.id === tplId, tplImg(t), t.name, t.id === defTpl));
  const wrap = mini ? 'tpl-mini' : 'tpl-grid';
  return `<h3 class="group-sub">Hoạt hình — Claude vẽ người que và tranh màu · ${sticks.length} phong cách</h3>
    <div class="${wrap}">${sticks.join('') || '<p class="muted">Chưa tải được phong cách hoạt hình.</p>'}</div>
    ${motions.length ? `<h3 class="group-sub">Đồ hoạ động — Claude điền số liệu, máy tự vẽ chính xác · ${motions.length} kiểu</h3>
    <div class="${wrap}">${motions.join('')}</div>` : ''}
    ${photos.length ? `<h3 class="group-sub">Ảnh thật — AI tra cứu trên mạng, lấy ảnh có giấy phép tự do, ghi nguồn · ${photos.length} kiểu</h3>
    <div class="${wrap}">${photos.join('')}</div>` : ''}
    <h3 class="group-sub">Vẽ tay bảng trắng (tay cầm bút vẽ dần) · ${tpls.length} template</h3>
    <div class="${wrap}">${tpls.join('')}</div>`;
}
const shortName = n => (n || '').replace(/\s*\([^)]*\)\s*$/, '');
const PEOPLE = ['b1', 'classic_light', 'classic_dark', 'retro_tv', 'explainer', 'cream_ink', 'comic', 'line_ink'];
const STYLE_CATS = [['all', 'Tất cả'], ['people', 'Người que'], ['scene', 'Tranh minh hoạ'], ['data', 'Đồ hoạ số liệu'], ['photo', 'Ảnh thật']];
const catOf = s => s.group === 'motion' ? 'data' : s.group === 'photo' ? 'photo' : s.group === 'mix' ? 'mix' : PEOPLE.includes(s.id) ? 'people' : 'scene';
function studioStylesHtml(kind, stickId, tplId, defStick, defTpl) {
  const card = (attr, id, active, img, name, desc, def) =>
    `<button type="button" class="tpl ${active ? 'active' : ''}" ${attr}="${esc(id)}" aria-pressed="${active}" title="${esc(desc || '')}">
      <span class="thumb">${img}<span class="check">${ICON_CHECK}</span></span>
      <b>${esc(shortName(name))}${def ? ' <span class="def">series</span>' : ''}</b></button>`;
  if (kind === 'museai') return '<p class="muted">MuseAI tự chọn cách vẽ theo kịch bản. Muốn chọn phong cách, đổi kiểu video ở trên.</p>';
  if (kind === 'local') return `<div class="tpl-grid">${state.templates.map(t =>
    card('data-tpl', t.id, t.id === tplId, tplImg(t), t.name, t.desc, t.id === defTpl)).join('')}</div>`;
  const cat = state.styleCat || 'all';
  const combo = stickId === 'mix', pool = poolOf(state.buildEff);
  const list = (state.stickStyles || []).filter(s => catOf(s) !== 'mix' && (cat === 'all' || catOf(s) === cat));
  const grid = `<div class="tpl-grid ${combo ? 'combo' : ''}">${list.map(s => card('data-stick', s.id,
    combo ? pool.includes(s.id) : s.id === stickId, stickImg(s), s.name, s.desc, !combo && s.id === defStick)).join('')
    || '<p class="muted">Chưa tải được phong cách.</p>'}</div>`;
  if (!combo) return grid;
  const names = pool.map(id => shortName(stickOf(id).name));
  return `<p class="combo-sum">${pool.length ? `Đang trộn <b>${pool.length}</b>: ${names.map(esc).join(', ')}.` : 'Chưa chọn phong cách nào — máy sẽ trộn bộ mặc định.'}
    Máy chia theo nội dung: cảnh có số liệu dùng kiểu đồ hoạ, cảnh kể chuyện dùng kiểu tranh, 2 cảnh liền nhau không trùng.
    Muốn chỉ định riêng cảnh nào, chọn ở từng cảnh trong dàn ý (bước 1).</p>` + grid;
}
const poolOf = eff => (eff?.stick_mix || '').split(',').map(x => x.trim()).filter(Boolean);
function renderStyleChips(kind) {
  const box = $('#styleChips');
  box.classList.toggle('hidden', kind !== 'stickman');
  if (kind !== 'stickman') return;
  const all = state.stickStyles || [], cat = state.styleCat || 'all';
  const combo = state.buildEff?.stick_style === 'mix';
  const mode = `<span class="seg mode-seg" role="radiogroup" aria-label="Một hay nhiều phong cách">
      <button type="button" class="seg-btn ${combo ? '' : 'active'}" data-mode="one">Một phong cách</button>
      <button type="button" class="seg-btn ${combo ? 'active' : ''}" data-mode="combo">Kết hợp nhiều</button></span>`;
  box.innerHTML = mode + '<span class="chip-break"></span>' + STYLE_CATS.map(([k, l]) => {
    const n = k === 'all' ? all.length : all.filter(s => catOf(s) === k).length;
    return `<button type="button" class="chip ${k === cat ? 'on' : ''}" data-cat="${k}" role="tab" aria-selected="${k === cat}">${l} <span>${n}</span></button>`;
  }).join('');
  box.querySelectorAll('.chip').forEach(b => b.addEventListener('click', () => { state.styleCat = b.dataset.cat; renderStyleBlock(); }));
  box.querySelectorAll('[data-mode]').forEach(b => b.addEventListener('click', () => {
    const fb = $('#buildFields'), eff = state.buildEff || {};
    if (b.dataset.mode === 'combo' && eff.stick_style !== 'mix') {
      if (!poolOf(eff).length && eff.stick_style) setBuildKey(fb, 'stick_mix', eff.stick_style);
      setBuildKey(fb, 'stick_style', 'mix');
    } else if (b.dataset.mode === 'one' && eff.stick_style === 'mix') {
      setBuildKey(fb, 'stick_style', poolOf(eff)[0] || 'b1');
    }
  }));
}
// Bấm thẻ ở chế độ "Kết hợp nhiều": thêm/bớt phong cách khỏi bộ trộn
function toggleInPool(id) {
  const fb = $('#buildFields'), pool = poolOf(state.buildEff);
  const i = pool.indexOf(id);
  if (i >= 0) pool.splice(i, 1); else if (pool.length < 12) pool.push(id); else { toast('Tối đa 12 phong cách.'); return; }
  setBuildKey(fb, 'stick_mix', pool.join(','));
}
function bindStyleGroups(root, box, onTpl) {
  root.querySelectorAll('[data-stick]').forEach(b => b.addEventListener('click', () => {
    if (root.id === 'tplGrid' && state.buildEff?.stick_style === 'mix') { toggleInPool(b.dataset.stick); return; }
    setBuildKey(box, 'stick_style', b.dataset.stick);
    setBuildKey(box, 'renderer', 'stickman');
  }));
  root.querySelectorAll('[data-tpl]').forEach(b => b.addEventListener('click', () => {
    onTpl(b.dataset.tpl);
    setBuildKey(box, 'renderer', 'local');
  }));
}
/* Nhân vật của series (v3.2, C4): thẻ xem trước + "Đổi nhân vật khác" (build key actor_variant 0–5).
   Hiện khi kiểu video là Hoạt hình, bật "Nhân vật diễn theo lời đọc" và phong cách (hoặc bộ kết hợp) có nhân vật. */
const personaCache = {};
function personaStyle(eff) {
  const cur = stickOf(eff.stick_style);
  if (cur.rig) return cur.id;
  if (cur.id === 'mix') return poolOf(eff).find(id => stickOf(id).rig) || null;
  return null;
}
function renderPersona(anchor, cardId, box, eff, seriesId, projectId) {
  let card = document.getElementById(cardId);
  const style = (eff.renderer === 'stickman' && eff.actor !== 'off') ? personaStyle(eff) : null;
  if (!style) { card?.remove(); return; }
  if (!card) {
    card = document.createElement('div'); card.id = cardId; card.className = 'persona-card';
    card.innerHTML = `<img alt="" width="96" height="106"><div><b>Nhân vật của series</b><span class="persona-txt"></span>
      <button type="button" class="btn sm persona-next">Đổi nhân vật khác</button></div>`;
    anchor.after(card);
  }
  const v = +(eff.actor_variant || 0);
  card.querySelector('b').textContent = v ? `Nhân vật khác ${v}` : 'Nhân vật của series';
  card.querySelector('.persona-next').onclick = () => setBuildKey(box, 'actor_variant', String((v + 1) % 6));
  const q = new URLSearchParams({style, series_id: seriesId || '', project_id: projectId || '', variant: String(v)}).toString();
  const show = d => { if (!document.body.contains(card)) return;
    card.querySelector('img').src = d.image; card.querySelector('.persona-txt').textContent = d.text + ' · diễn theo lời đọc ở mọi tập'; };
  if (personaCache[q]) return show(personaCache[q]);
  fetch('/api/stickman/persona?' + q).then(r => r.ok ? r.json() : null).then(d => { if (d) { personaCache[q] = d; show(d); } })
    .catch(() => {});
}

function renderStyleBlock() {
  const box = $('#buildFields'), eff = state.buildEff || boxEff(box), kind = eff.renderer || 'local';
  renderKindSeg($('#kindSeg'), kind, k => setBuildKey(box, 'renderer', k));
  const s = state.mode === 'manual' ? seriesById($('#mSeries').value) : curSeries();
  const inh = box._inherit || {};
  const cur = stickOf(eff.stick_style), t = templateOf(state.tplId);
  if (kind === 'stickman' && !state.styleCat) {   // mở đúng nhóm của phong cách đang chọn
    const c = catOf(cur); state.styleCat = c === 'mix' ? 'all' : c;
  }
  renderStyleChips(kind);
  $('#tplGrid').innerHTML = studioStylesHtml(kind, cur.id, state.tplId,
    inh.renderer === 'stickman' ? (inh.stick_style || 'b1') : null, s?.template_id);
  bindStyleGroups($('#tplGrid'), box, id => { state.tplId = templateOf(id).id; });
  let name, desc, src;
  const epTitle = ($('#sugTitle').textContent || '').trim();
  if (kind === 'stickman' && cur.id === 'mix') {
    const pool = poolOf(eff), first = pool.length ? stickOf(pool[0]) : cur;
    name = 'Kết hợp ' + (pool.length || 'nhiều') + ' phong cách'; desc = '';
    src = first.preview + (epTitle && first.id !== 'mix' ? '&title=' + encodeURIComponent(epTitle.slice(0, 80)) : '');
  } else if (kind === 'stickman') { ({name, desc} = cur); name = shortName(name);
    src = cur.preview + (epTitle && cur.id !== 'mix' ? '&title=' + encodeURIComponent(epTitle.slice(0, 80)) : ''); }
  else if (kind === 'museai') { name = 'MuseAI'; desc = 'MuseAI tự vẽ, đọc giọng và xuất video theo kịch bản.'; src = tplSrc(t); }
  else { ({name, desc} = t); src = tplSrc(t); }
  $('#tplDesc').innerHTML = kind === 'museai' || !desc ? '' : `<b>${esc(name || '')}</b> — ${esc(desc || '')}`;
  renderPersona($('#tplDesc'), 'personaCard', box, eff, s?.id, state.studioProj?.id);
  decorateSceneStyles();
  $('#specTpl').textContent = name || '–';
  if (state.stage) updateStages();
  if ($('#resultVideo').classList.contains('hidden')) {
    const img = $('#phoneImg');
    img.dataset.tid = kind === 'stickman' ? '' : state.tplId;
    img.onerror = kind === 'stickman' ? null : () => window.tplFallback(img);
    let note = $('#phoneNote');
    if (!note) { note = document.createElement('div'); note.id = 'phoneNote'; note.className = 'phone-note'; $('#phone').prepend(note); }
    note.classList.toggle('hidden', kind !== 'museai');
    img.classList.toggle('hidden', kind === 'museai');
    if (kind === 'museai') note.innerHTML = `<b>${esc(epTitle)}</b><span>MuseAI tự vẽ, đọc giọng và xuất video khi bạn bấm Tạo video.</span>`;
    else img.src = src || '';
    $('#previewCap').textContent = kind === 'museai' ? 'Chưa có hình xem trước' : 'Xem trước · ' + (name || '');
  }
}

/* Phong cách riêng từng cảnh (v2.8, Hoang: "phong cách muốn kết hợp… đừng fixed 1 thứ"): ô chọn ở mỗi cảnh của
   dàn ý, lưu vào build key scene_styles "2=m_chart;4=comic" của video này. Chỉ hiện khi kiểu video là Hoạt hình. */
const sceneMapOf = eff => Object.fromEntries((eff?.scene_styles || '').split(';').map(x => x.split('='))
  .filter(p => p.length === 2 && /^\d+$/.test(p[0].trim())).map(([n, v]) => [+n, v.trim()]));
function decorateSceneStyles() {
  const eff = state.buildEff, on = eff?.renderer === 'stickman', map = sceneMapOf(eff);
  const groups = STYLE_CATS.slice(1).map(([k, l]) => `<optgroup label="${l}">${(state.stickStyles || [])
    .filter(s => catOf(s) === k).map(s => `<option value="${esc(s.id)}">${esc(shortName(s.name))}</option>`).join('')}</optgroup>`).join('');
  $$('#sugOutline > li').forEach((li, i) => {
    let row = li.querySelector('.sc-style');
    if (!on) { row?.remove(); return; }
    if (!row) {
      row = document.createElement('label'); row.className = 'sc-style';
      row.innerHTML = `<span>Phong cách</span><select class="inline-select" aria-label="Phong cách cảnh ${i + 1}"></select>`;
      (li.querySelector('h3') || li).after(row);
      row.querySelector('select').addEventListener('change', e => {
        const m = sceneMapOf(state.buildEff);
        if (e.target.value) m[i + 1] = e.target.value; else delete m[i + 1];
        setBuildKey($('#buildFields'), 'scene_styles', Object.entries(m).sort((a, b) => a[0] - b[0]).map(([n, v]) => `${n}=${v}`).join(';'));
      });
    }
    const sel = row.querySelector('select');
    const auto = eff.stick_style === 'mix' ? 'Tự động (trộn theo bước 2)' : 'Theo bước 2 · ' + shortName(stickOf(eff.stick_style).name);
    if (sel.dataset.v !== auto + groups.length) { sel.innerHTML = `<option value="">${esc(auto)}</option>` + groups; sel.dataset.v = auto + groups.length; }
    sel.value = map[i + 1] || '';
    row.classList.toggle('set', !!map[i + 1]);
  });
}

/* ---------- Đề xuất ---------- */
async function loadSuggest(eid) {
  if (!state.sid) return;
  if (activeTab() === 'create') setPath(eid ? `/create/${encodeURIComponent(state.sid)}/${encodeURIComponent(eid)}` : '/create');
  const req = state.sugReq = (state.sugReq || 0) + 1, sid = state.sid;
  let sug;
  state.loadingSug = true;
  try {
    sug = await api(`/api/series/${sid}/suggest` + (eid ? `?episode=${encodeURIComponent(eid)}` : ''));
  } catch (e) {
    state.loadingSug = false;
    if (req !== state.sugReq) return;
    $('#sugTitle').textContent = 'Chưa tải được đề xuất';
    $('#sugReasons').innerHTML = `<li>${esc(e.message)}</li>`;
    $('#whyBox').open = true;
    return;
  }
  state.loadingSug = false;
  if (req !== state.sugReq || sid !== state.sid) return; // có yêu cầu mới hơn / đã đổi series
  if (state.mode !== 'suggest') return; // đã chuyển sang nhập thủ công trong lúc tải
  state.sugSid = sid;
  const s = curSeries();
  const empty = sug.empty || sug.done_all;
  $('#createEmpty').classList.toggle('hidden', !empty);
  $('#studio').classList.toggle('hidden', !!empty);
  $('.page-actions.only-suggest').classList.toggle('hidden', !!sug.empty);
  $('#pendingNotice').classList.add('hidden');
  $('#whyBox').open = !!empty;
  if (empty) {
    $('#sugEyebrow').textContent = s ? s.name : 'Series';
    $('#sugTitle').textContent = sug.empty ? 'Series chưa có tập nào' : 'Đã xong cả series';
    $('#sugReasons').innerHTML = `<li>${esc(sug.message)}</li>`;
    $('#createEmptyText').textContent = sug.empty
      ? 'Thêm tập bằng AI, dán danh sách hoặc thêm tay ở trang Series.'
      : 'Mở lại một tập bất kỳ bằng ô "Chọn tập khác", hoặc thêm tập mới cho series.';
    state.epId = null; renderGrid();
    return;
  }
  if (!eid) state.todayEp = sug.episode_id;
  state.sug = sug; state.epId = sug.episode_id; state.hook = sug.hooks[0];
  const proj = projectForEp(sug.episode_id);
  state.seriesFmt = sug.series_format || s?.format || DEFAULT_FMT;
  initStudioFmt(proj);

  $('#sugEyebrow').innerHTML =
    `<span>${sug.episode_id === state.todayEp ? 'Đề xuất hôm nay · ' : ''}${esc(sug.unit)} ${sug.day}/${sug.total}</span>` +
    (sug.theme ? `<span class="tag">${esc(sug.theme)}</span>` : '') + statusChip(proj?.status);
  $('#sugTitle').textContent = sug.title;
  $('#sugReasons').innerHTML = sug.reasons.map(r => `<li>${esc(r)}</li>`).join('');
  $('#specSeries').textContent = sug.series_name;
  $('#specDay').textContent = `${sug.unit} ${sug.day}`;
  $('#timeInput').innerHTML = timeOptions(sug.schedule?.time || s?.schedule_time);

  const pend = sug.summary?.pending || [];
  const notice = $('#pendingNotice');
  const pb = $('#navMinePend');   // việc chờ (đã xong chưa hẹn đăng…) = số nhỏ ở mục Video của tôi, không chiếm chỗ studio
  pb.classList.toggle('hidden', !pend.length);
  pb.textContent = pend.length ? `${pend.length} chờ` : '';
  pb.title = pend.join('\n');
  notice.classList.add('hidden');

  $('#sugHooks').innerHTML = sug.hooks.map((h, i) =>
    `<button class="hook ${i === 0 ? 'active' : ''}" data-i="${i}" role="radio" aria-checked="${i === 0}">
      <span class="radio"></span><span>${esc(h)}</span></button>`).join('');
  $$('.hook').forEach(b => b.addEventListener('click', () => {
    $$('.hook').forEach(x => { x.classList.remove('active'); x.setAttribute('aria-checked', 'false'); });
    b.classList.add('active'); b.setAttribute('aria-checked', 'true');
    state.hook = state.sug.hooks[+b.dataset.i];
  }));

  $('#outlineAiHint').classList.add('hidden'); $('#aiOutlineStatus').classList.add('hidden');
  state.aiOutline = null; state.outTok = (state.outTok || 0) + 1;
  $('#sugOutline').innerHTML = sug.outline.map(o => `<li data-say="${esc(o.title + '. ' + o.summary)}">
    <span class="sn">Cảnh ${o.scene}</span><h3>${esc(o.title)}${LISTEN_BTN}</h3><p>${esc(o.summary)}</p>${o.visual ? `<p class="vis"><b>Hình vẽ:</b> ${esc(o.visual)}</p>` : ''}</li>`).join('');
  decorateSceneStyles();

  const caps = [['Facebook', sug.captions.facebook], ['YouTube Shorts', sug.captions.youtube]];
  $('#sugCaptions').innerHTML = caps.map(([k, v], i) => `<div class="cap">
    <div class="cap-head"><b>${k}</b><button class="btn sm" data-cap="${i}">${ICON_COPY}Chép</button></div>
    <p>${esc(v)}</p></div>`).join('');
  $$('[data-cap]').forEach(b => b.addEventListener('click', async () => {
    try { await navigator.clipboard.writeText(caps[+b.dataset.cap][1]); toast('Đã chép caption ' + caps[+b.dataset.cap][0]); }
    catch { toast('Trình duyệt chặn chép — hãy bôi đen và chép tay'); }
  }));

  const tips = (sug.tips || []).filter(t => !(pend.length && t.includes('chưa hẹn đăng')));
  $('#statsNote').innerHTML = [sug.schedule?.reason, ...tips, sug.summary?.stats_note]
    .filter(Boolean).map(esc).join('<br>');

  // Template: video đã có thì giữ template của video, chưa có thì theo series
  selectTemplate(proj?.template_id || sug.template_id || s?.template_id);

  const busyHere = state.runningEp === sug.episode_id;
  if (!state.runningPid) resetOutput();
  // Tập đã có video → mở Trạm 04 (Dựng & QC); chưa có → Trạm 01 (Nội dung)
  setStage(!busyHere && proj && proj.video_path ? 'produce' : 'content');
  setCta(busyHere ? 'busy' : proj ? 'redo' : 'new');
  if (!busyHere && proj && proj.video_path && !state.runningPid) showResult(proj.id, true);
  renderGrid();
  if (!(proj && (proj.script_locked || proj.status === 'done' || proj.video_path))) startAiOutline(false);
}

function setCta(mode) {
  const b = $('#useSuggestBtn');
  const otherBusy = !!state.runningPid && state.runningEp !== state.epId;
  const label = mode === 'busy' ? 'Đang tạo video…' : mode === 'redo' ? 'Tạo lại video' : 'Tạo video ngay';
  b.disabled = mode === 'busy' || otherBusy;
  b.textContent = label;
  ['#produceRunBtn', '#publishRunBtn'].forEach(sel => {
    const ib = $(sel);
    if (ib) { ib.disabled = b.disabled; ib.textContent = label; }
  });
  $('#ctaHint').textContent = otherBusy
    ? 'Đang dựng một video khác — chờ xong rồi chạy tiếp.'
    : mode === 'busy' ? ''
    : mode === 'redo' ? 'Tập này đã có bản dựng. Bản cũ sẽ được giữ trong mục Lưu trữ.'
    : 'Tự động: Kịch bản → Hình → Giọng → Dựng → QC.';
  if (state.stage) updateStages();
  // Khối tiến trình chỉ thuộc về tập đang dựng — mở tập khác thì ẩn, quay lại thì hiện tiếp.
  const J = state.job;
  if (J && J.job.status === 'running') {
    const mine = J.eid === state.epId;
    $('#jobBox').classList.toggle('hidden', !mine);
    if (mine) renderJob();
  }
  loadHistory();
  loadVersions();
}

function resetOutput() {
  $('#jobBox').classList.add('hidden');
  closePeek(); liveAudio.pause(); state.livePlay = null;
  $('#approveBox').classList.add('hidden');
  $('#resultBlock').classList.add('hidden');
  $('#coverBlock').classList.add('hidden');
  const v = $('#resultVideo');
  v.pause(); v.removeAttribute('src'); v.load(); v.classList.add('hidden');
  $('#phoneImg').classList.remove('hidden');
  state.pubSum = '';
  if (state.templates.length) selectTemplate(state.tplId);
  if (state.stage) updateStages();
}

$('#altSuggestBtn').addEventListener('click', () => {
  const alts = (state.sug?.alternates || []).filter(a => a.episode_id);
  if (!alts.length) return toast('Chưa có đề xuất khác');
  state.altIndex = (state.altIndex + 1) % alts.length;
  loadSuggest(alts[state.altIndex].episode_id);
});
$('#createEmptyGo').addEventListener('click', () => { showTab('series'); openSeriesDetail(state.sid); });
$('#produceRunBtn')?.addEventListener('click', () => $('#useSuggestBtn').click());
$('#publishRunBtn')?.addEventListener('click', () => $('#useSuggestBtn').click());

/* ---------- Tạo video ---------- */
$('#useSuggestBtn').addEventListener('click', async () => {
  if (state.runningPid) return;
  if (state.mode === 'manual') return createManual();
  const eid = state.epId;
  if (!eid) return;
  setCta('busy');
  $('#jobErr').textContent = '';
  try {
    const r = await post(`/api/episodes/${eid}/apply`, {hook: state.hook, template_id: state.tplId,
      format: fmtBody(), rebuild_script: $('#rebuildScript').checked, build: buildBody()});
    await startJob(r.id, eid);
  } catch (e) { showStartError(e, !!projectForEp(eid)); }
});

function renderAiOutline(r) {
  state.aiOutline = r;
  const st = $('#aiOutlineStatus'), hint = $('#outlineAiHint');
  st.classList.remove('hidden');
  if (r.status === 'done' && r.scenes.length) {
    const mine = r.source === 'user';
    $('#sugOutline').innerHTML = r.scenes.map((o, i) => `<li data-say="${esc(o.text)}">
      <span class="sn">Cảnh ${i + 1}</span><h3>${esc(o.title)}${LISTEN_BTN}</h3><p>${tagHtml(o.text)}</p>${o.caption ? `<p class="vis"><b>Chữ trên màn hình:</b> ${esc(o.caption)}</p>` : ''}${o.visual ? `<p class="vis"><b>Hình vẽ:</b> ${esc(o.visual)}</p>` : ''}</li>`).join('');
    decorateSceneStyles();
    $('#outlineTitle').textContent = mine ? `Dàn ý của bạn · ${r.scenes.length} cảnh` : 'Dàn ý do AI nghiên cứu';
    hint.classList.remove('hidden');
    hint.innerHTML = mine
      ? `Đã khoá: Tạo video dựng đúng ${r.scenes.length} cảnh này, lời đọc giữ nguyên — AI không tự lập lại. <button class="btn sm soft" id="aiOutlineBtn" type="button">${ICON_SPARK}Bỏ bản này, để AI lập dàn ý khác</button>`
      : 'Bấm Tạo video sẽ dựng đúng dàn ý này. <button class="btn sm soft" id="aiOutlineBtn" type="button">' + ICON_SPARK + 'Lập dàn ý khác</button>';
    $('#aiOutlineBtn').addEventListener('click', () => startAiOutline(true));
    st.textContent = r.note || 'Xong.';
    if (mine && r.format) {   // định dạng theo đúng dàn ý của người dùng (không theo series)
      fillFmt($('#fmtScenes'), $('#fmtDur'), r.format);
      updateFmtHint();
    }
  } else if (r.status === 'error') {
    hint.classList.remove('hidden');
    hint.innerHTML = 'Dưới đây là khung gợi ý. <button class="btn sm soft" id="aiOutlineBtn" type="button">' + ICON_REFRESH + 'Thử lại AI lập dàn ý</button>';
    $('#aiOutlineBtn').addEventListener('click', () => startAiOutline(true));
    st.textContent = 'AI chưa lập được dàn ý: ' + r.error + ' (Tạo video vẫn sẽ để AI thử lại ở bước 1.)';
  } else if (r.status !== 'running') {
    hint.classList.add('hidden'); st.classList.add('hidden');
  } else {
    hint.classList.add('hidden');
    st.textContent = 'AI đang tra cứu web và chọn góc kể cho chủ đề này — khoảng 1–5 phút. Dàn ý dưới đây là khung tạm.';
  }
}

$('#aiOutlineStatus').addEventListener('click', e => e.currentTarget.classList.toggle('open'));
$('#aiOutlineStatus').title = 'Bấm để xem đầy đủ / thu gọn';
async function startAiOutline(force) {
  const eid = state.epId;
  if (!eid || state.mode !== 'suggest') return;
  const prov = state.providers?.default_provider || 'claude';
  if (!force && state.providers && !state.providers[prov]?.installed) {
    const st = $('#aiOutlineStatus');
    if (st) {
      st.classList.remove('hidden');
      st.textContent = `Chưa tìm thấy AI CLI (${prov}). Mở Cài đặt để chọn CLI có sẵn trên máy — dàn ý dưới đây là khung gợi ý.`;
    }
    return;
  }
  const tok = state.outTok = (state.outTok || 0) + 1;
  try {
    pollOutline(eid, tok, await post(`/api/episodes/${eid}/outline`, {format: fmtBody(), force: !!force}));
  } catch (e) { /* mạng lỗi: giữ khung gợi ý */ }
}
// Hỏi lại server tới khi AI lập dàn ý xong và không còn tin trao đổi nào đang chờ
async function pollOutline(eid, tok, r) {
  try {
    while (tok === state.outTok && state.epId === eid && (r.status === 'running' || r.chat_status === 'pending')) {
      renderAiOutline(r);
      await new Promise(res => setTimeout(res, r.chat_status === 'pending' ? 2000 : 3000));
      if (tok !== state.outTok) return;
      r = await api(`/api/episodes/${eid}/outline`);
    }
    if (tok === state.outTok && state.epId === eid) renderAiOutline(r);
  } catch (e) { /* mạng lỗi: giữ nguyên */ }
}

/* ---------- Dán kịch bản có sẵn (render/script_import.py) ---------- */
const SCRIPT_IMPORT = {parsed: null};
$('#scriptParseBtn').addEventListener('click', async () => {
  const text = $('#scriptPaste').value, btn = $('#scriptParseBtn'), msg = $('#scriptParseMsg');
  if (text.trim().length < 40) { msg.textContent = 'Dán toàn bộ kịch bản vào ô trước.'; return; }
  busy(btn, true, 'Đang đọc…');
  msg.textContent = 'Đang đọc cấu trúc và chia lời đọc theo cảnh — khoảng 10–30 giây…';
  $('#scriptPreview').classList.add('hidden');
  try {
    const r = SCRIPT_IMPORT.parsed = await post('/api/script/parse', {text});
    const f = r.format;
    msg.textContent = '';
    $('#scriptPreview').innerHTML = `
      <p><b>${esc(r.title)}</b> · ${r.scenes.length} cảnh · ${durLabel(f.dur_min, f.dur_max)} · lời đọc nguyên văn
        (${r.split === 'ai' ? 'AI chia câu theo cảnh' : r.split === 'time' ? 'chia theo mốc thời gian' : 'lời đọc ghi riêng từng cảnh'})</p>
      ${(r.warnings || []).map(w => `<p class="field-err">${esc(w)}</p>`).join('')}
      <ol class="scenes">${r.scenes.map((o, i) => `<li><span class="sn">Cảnh ${i + 1}</span><h3>${esc(o.title)}</h3>
        <p>${esc(o.text)}</p>${o.caption ? `<p class="vis"><b>Chữ trên màn hình:</b> ${esc(o.caption)}</p>` : ''}
        ${o.visual ? `<p class="vis"><b>Hình vẽ:</b> ${esc(o.visual)}</p>` : ''}</li>`).join('')}</ol>
      ${r.extras ? `<details class="disclosure"><summary>Phần khác của kịch bản (không đọc trong video)</summary><pre class="script-extras">${esc(r.extras)}</pre></details>` : ''}
      <div class="script-actions"><button class="btn primary" id="scriptUseBtn" type="button">Dùng kịch bản này (${r.scenes.length} cảnh)</button>
        <span class="muted">Thêm thành 1 tập của series “${esc(seriesById($('#mSeries').value)?.name || 'Chủ đề lẻ')}” (đổi ở ô “Thêm vào series” bên dưới).</span></div>`;
    $('#scriptPreview').classList.remove('hidden');
    $('#scriptUseBtn').addEventListener('click', useImportedScript);
  } catch (e) {
    msg.textContent = e.message || 'Không đọc được kịch bản';
  } finally { busy(btn, false); }
});
async function useImportedScript() {
  const btn = $('#scriptUseBtn');
  if (!SCRIPT_IMPORT.parsed) return;
  busy(btn, true, 'Đang lưu…');
  try {
    const r = await post('/api/script/import', {parsed: SCRIPT_IMPORT.parsed, series_id: $('#mSeries').value || 'le'});
    await refreshAll();
    toast(`Đã thêm tập “${r.title}” với dàn ý ${r.outline.scenes.length} cảnh của bạn — kiểm tra rồi bấm Tạo video.`);
    $('#scriptPaste').value = ''; $('#scriptPreview').classList.add('hidden'); SCRIPT_IMPORT.parsed = null;
    await openEpisode(r.episode_id, r.series_id);
  } catch (e) { toast(e.message || 'Không lưu được kịch bản'); busy(btn, false); }
}

async function createManual() {
  const title = $('#mTitle').value.trim();
  if (!title) {
    $('#mTitleErr').textContent = 'Nhập tiêu đề video trước khi tạo.';
    $('#mTitle').closest('.field').classList.add('invalid');
    $('#mTitle').scrollIntoView({behavior: 'smooth', block: 'center'});
    $('#mTitle').focus();
    return;
  }
  setCta('busy');
  $('#jobErr').textContent = '';
  try {
    let pid = state.manualPid, eid = state.manualEpId;
    if (pid) {
      const r = await post(`/api/episodes/${eid}/apply`, {hook: $('#mHook').value.trim(), template_id: state.tplId,
        format: fmtBody(), rebuild_script: $('#rebuildScript').checked, build: buildBody()});
      pid = r.id;
    } else {
      const ideas = $('#mIdeas').value.split('\n').map(x => x.trim()).filter(Boolean).slice(0, 3);
      const p = await post('/api/projects', {title, hook: $('#mHook').value.trim(), ideas,
        template_id: state.tplId, series_id: $('#mSeries').value, format: fmtBody(), build: buildBody()});
      pid = p.id; eid = p.episode_id;
      state.manualPid = pid; state.manualEpId = eid;
    }
    state.epId = eid;
    await startJob(pid, eid);
    $('#sugEyebrow').innerHTML = MANUAL_EYEBROW + statusChip(projectForEp(eid)?.status);
    updateManualSpec();
  } catch (e) { showStartError(e, !!state.manualPid); }
}

async function startJob(pid, eid) {
  const {job_id} = await post(`/api/projects/${pid}/auto`, {});
  resetOutput();
  $('#jobErr').textContent = '';
  attachJob({id: job_id, project_id: pid, status: 'running', step: 'script', created_at: Date.now() / 1000,
    now: Date.now() / 1000, steps: [], events: []}, eid);
  setStage('produce');
  $('#pipelineBoard')?.scrollIntoView({behavior: 'smooth', block: 'start'});
  await refreshProjects();
  loadHistory();
  loadVersions();
}

// Gắn giao diện vào một job đang chạy (vừa bấm tạo, hoặc nối lại sau khi tải lại trang).
function attachJob(j, eid) {
  const pid = j.project_id;
  state.currentProject = pid; state.runningPid = pid; state.runningEp = eid;
  state.job = {id: j.id, pid, eid, museai: j.renderer === 'museai', job: j, events: [], lastEv: 0, offset: 0,
    live: null, outOpen: new Map(), stepsHtml: ''};
  closePeek(); liveAudio.pause(); state.livePlay = null;
  absorbJob(state.job, j);
  setCta(state.epId === eid ? 'busy' : projectForEp(state.epId) ? 'redo' : 'new');
  clearInterval(state.pollTimer); clearInterval(state.clockTimer);
  state.pollTimer = setInterval(() => pollJob(j.id, pid, eid), 1500);
  state.clockTimer = setInterval(tickJobClock, 1000);
  pollJob(j.id, pid, eid);
}

async function resumeRunningJob() {
  let rows;
  try { rows = await api('/api/jobs/running'); } catch { return; }
  if (rows.length && !state.runningPid) attachJob(rows[0], rows[0].episode_id);
}

function showStartError(e, exists) {
  state.job = null;
  $('#jobBox').className = 'job is-fail';
  $('#jobTitle').textContent = 'Chưa bắt đầu được';
  for (const id of ['#jobSub', '#jobClock', '#jobSeg', '#steps', '#jobFoot']) $(id).innerHTML = '';
  $('#jobStopRow').classList.add('hidden');
  $('#jobErr').textContent = 'Lỗi: ' + e.message;
  setCta(exists ? 'redo' : 'new');
}

function absorbJob(J, j) {
  if (j.renderer) J.museai = j.renderer === 'museai';
  J.job = j;
  if (j.now) J.offset = j.now * 1000 - Date.now(); // giờ server − giờ máy này
  for (const e of j.events || []) if (e.id > J.lastEv) { J.events.push(e); J.lastEv = e.id; }
}
const serverNow = J => Date.now() + (J?.offset || 0);

function renderJob() {
  const J = state.job;
  if (!J) return;
  const j = J.job, defs = J.museai ? STEPS_MUSE : STEPS, n = defs.length;
  const done = j.status === 'done', failed = j.status === 'failed';
  const times = Object.fromEntries((j.steps || []).map(x => [x.step, x]));
  const lastSeen = (j.steps || []).filter(x => defs.some(d => d[0] === x.step)).pop()?.step;
  const cur = defs.some(d => d[0] === j.step) ? j.step : (lastSeen || 'script');
  const idx = done ? n : Math.max(0, defs.findIndex(d => d[0] === cur));
  const t0 = j.created_at * 1000;
  $('#jobBox').className = 'job ' + (done ? 'is-done' : failed ? 'is-fail' : 'is-run');
  $('#jobTitle').textContent = done ? 'Đã dựng xong' : failed ? 'Dựng chưa xong' : 'Đang dựng video';
  $('#jobSub').textContent = done ? `Xong ${n}/${n} bước · video đã có trong khung xem trước`
    : `${failed ? 'Dừng ở bước' : 'Bước'} ${idx + 1}/${n} · ${defs[idx][1]}`;
  $('#jobClock').textContent = fmtDur((j.finished_at ? j.finished_at * 1000 : serverNow(J)) - t0);
  $('#jobSeg').innerHTML = defs.map((_, i) =>
    `<i class="${i < idx ? 'done' : i === idx ? (failed ? 'fail' : 'now') : ''}"></i>`).join('');
  const stepsHtml = defs.map(([key, label], i) => {
    const cls = i < idx ? 'done' : i === idx ? (failed ? 'fail' : 'now') : 'todo';
    const tm = times[key];
    let t = '', detail = '';
    if (cls === 'done' && tm?.end) t = fmtDur((tm.end - tm.start) * 1000);
    if (cls === 'now' && tm) t = `<span data-since="${tm.start * 1000}"></span>`; // tickJobClock() điền số
    if (cls === 'now') {
      const log = J.events.filter(e => e.step === key && e.message && e.message !== 'Bắt đầu…')
        .slice(-4).reverse().map(e => e.message);
      const [now, ...old] = log;
      const meta = key === 'render' && J.museai
        ? '<p class="live-meta">Claude đang điều khiển MuseAI trên Chrome riêng. Quá 30 phút sẽ tự dừng.</p>' : '';
      if (now || meta) detail = `<div class="live">${now ? `<p class="live-now">${esc(now)}</p>` : ''}${
        old.map(m => `<p class="live-old">${esc(m)}</p>`).join('')}${meta}</div>`;
    }
    if (cls === 'fail') detail = `<div class="live"><p class="live-err">${esc(j.error || j.message || 'không rõ nguyên nhân')}</p></div>`;
    const ic = cls === 'done' ? ICON_CHECK : cls === 'fail' ? ICON_X : '';
    return `<li class="${cls}"><span class="ic">${ic}</span><span class="lbl">${label}</span>` +
      `<span class="t">${t}</span>${detail}${stepOutput(J, key, cls)}</li>`;
  }).join('');
  // Chỉ vẽ lại khi nội dung đổi — không làm mất ảnh đang tải / nút đang bấm mỗi 1,5 giây
  if (stepsHtml !== J.stepsHtml) { $('#steps').innerHTML = stepsHtml; J.stepsHtml = stepsHtml; }
  tickJobClock();
  $('#jobStopRow').classList.toggle('hidden', done || failed);
  const stopped = failed && j.error === 'Đã dừng theo yêu cầu';
  if (stopped) $('#jobTitle').textContent = 'Đã dừng tạo video';
  $('#jobFoot').textContent = done ? ''
    : stopped ? 'Đã dừng theo yêu cầu. Bấm “Tạo video ngay” để dựng lại khi sẵn sàng.'
    : failed ? 'Bấm “Tạo lại video” để thử lại. Nhật ký lần này nằm trong Lịch sử dựng.'
    : 'Có thể chuyển trạm hoặc tải lại trang — video vẫn chạy nền và tự cập nhật.';
  updatePipelineLive();
}

/* ---------- Kết quả từng bước trong lúc dựng (v2.5): xong tới đâu xem tới đó ---------- */
const liveUrl = (J, kind, n, v) => `/api/jobs/${J.id}/live/${kind}/${n}${v ? `?v=${v}` : ''}`;
const liveAudio = new Audio();
liveAudio.addEventListener('ended', () => { state.livePlay = null; renderJob(); });

function stepOutput(J, key, cls) {
  const L = J.live;
  if (!L || cls === 'todo' || !L.n) return '';
  const n = L.n, nums = Array.from({length: n}, (_, i) => i + 1);
  let sum = '', body = '';
  if (key === 'script') {
    if (!L.script.length) return '';
    sum = `${L.script.length} cảnh${L.words ? ` · ${L.words} từ` : ''}`;
    body = `<button class="btn sm" type="button" data-peek="script">Đọc kịch bản</button>`;
  } else if (key === 'draw') {
    const got = Object.fromEntries(L.draw.map(d => [d.n, d]));
    if (!L.draw.length && cls !== 'now') return '';
    const fb = L.draw.filter(d => !d.ai).length;
    sum = `${L.draw.length}/${n} cảnh đã vẽ${fb ? ` · ${fb} cảnh hình dự phòng` : ''}`;
    body = `<div class="out-thumbs">${nums.map(k => got[k]
      ? `<button type="button" class="out-th${got[k].ai ? '' : ' fb'}" data-peek="draw" data-n="${k}" title="Cảnh ${k}${got[k].ai ? '' : ' · hình dự phòng'}">
           <img loading="lazy" alt="Cảnh ${k}" src="${liveUrl(J, 'draw', k, got[k].v)}"><span>${k}</span></button>`
      : `<span class="out-th empty" title="Cảnh ${k} chưa vẽ xong"><span>${k}</span></span>`).join('')}</div>`;
  } else if (key === 'voice') {
    if (!L.voice && cls !== 'now') return '';
    const silent = L.voice_status.filter(x => x === 'silent_sample').length;
    sum = `${L.voice}/${n} cảnh có giọng${silent ? ` · ${silent} cảnh chưa có giọng thật (im lặng)` : ''}`;
    body = `<div class="out-chips">${nums.map(k => k <= L.voice
      ? `<button type="button" class="out-chip${state.livePlay === `${J.id}:${k}` ? ' on' : ''}" data-play="${k}" title="Nghe cảnh ${k}">${k}</button>`
      : `<span class="out-chip empty">${k}</span>`).join('')}</div><p class="out-hint">Bấm số cảnh để nghe.</p>`;
  } else if (key === 'render' && L.renderer !== 'museai') {
    if (!L.render && cls !== 'now') return '';
    sum = `${L.render}/${n} cảnh đã dựng`;
    body = L.clips ? `<div class="out-chips">${nums.map(k => k <= L.render
      ? `<button type="button" class="out-chip" data-peek="clip" data-n="${k}" title="Xem đoạn cảnh ${k}">${k}</button>`
      : `<span class="out-chip empty">${k}</span>`).join('')}</div><p class="out-hint">Bấm số cảnh để xem đoạn video.</p>`
      : '<p class="out-hint">Hoạt hình dựng liền một mạch — xem cả video khi xong.</p>';
  } else return '';
  const open = J.outOpen.has(key) ? J.outOpen.get(key) : cls === 'now';
  return `<details class="out" data-key="${key}"${open ? ' open' : ''}><summary>${esc(sum)}</summary>${body}</details>`;
}

async function loadLive(J) {
  try {
    const L = await api(`/api/jobs/${J.id}/live`);
    if (state.job === J) J.live = L;
  } catch { /* thử lại ở nhịp sau */ }
}

function showPeek(kind, n) {
  const J = state.job, L = J?.live;
  if (!L) return;
  const sc = L.script[n - 1] || {};
  const box = $('#jobPeek');
  liveAudio.pause(); state.livePlay = null;
  let title = '', html = '';
  if (kind === 'script') {
    title = `Kịch bản · ${L.script.length} cảnh`;
    html = `<ol class="peek-script">${L.script.map((s, i) => `<li><b>${i + 1}. ${esc(s.title)}</b>
      <p>${esc(s.text)}</p>${s.caption ? `<p class="peek-cap">Chữ trên màn hình: ${esc(s.caption)}</p>` : ''}</li>`).join('')}</ol>`;
  } else if (kind === 'draw') {
    const d = L.draw.find(x => x.n === n);
    title = `Hình cảnh ${n}${d && !d.ai ? ' · hình dự phòng' : ''}`;
    html = `<img class="peek-media" alt="Hình cảnh ${n}" src="${liveUrl(J, 'draw', n, d?.v)}">
      <p class="peek-txt"><b>${esc(sc.title)}</b> — ${esc(sc.text)}</p>`;
  } else if (kind === 'clip') {
    title = `Đoạn video cảnh ${n}`;
    html = `<video class="peek-media" controls autoplay playsinline src="${liveUrl(J, 'clip', n)}"></video>
      <p class="peek-txt"><b>${esc(sc.title)}</b></p>`;
  }
  box.dataset.kind = kind; box.dataset.n = n || '';
  const nav = kind === 'script' ? '' : `<button class="btn sm" type="button" data-step="-1">Trước</button>
    <button class="btn sm" type="button" data-step="1">Sau</button>`;
  box.innerHTML = `<div class="peek-head"><b>${esc(title)}</b><span>${nav}
    <button class="btn sm icon" type="button" data-close title="Đóng">${ICON_X}</button></span></div>${html}`;
  box.classList.remove('hidden');
  box.scrollIntoView({behavior: 'smooth', block: 'nearest'});
}

function closePeek() {
  const box = $('#jobPeek');
  box.querySelector('video')?.pause();
  box.classList.add('hidden'); box.innerHTML = '';
}

function playLiveVoice(n) {
  const J = state.job;
  if (!J) return;
  const id = `${J.id}:${n}`;
  if (state.livePlay === id) { liveAudio.pause(); state.livePlay = null; renderJob(); return; }
  liveAudio.src = liveUrl(J, 'voice', n) + `?t=${Date.now()}`;
  liveAudio.play().catch(e => toast('Không phát được: ' + e.message));
  state.livePlay = id; renderJob();
}

$('#steps').addEventListener('click', e => {
  const pk = e.target.closest('[data-peek]');
  if (pk) return showPeek(pk.dataset.peek, Number(pk.dataset.n) || 0);
  const pl = e.target.closest('[data-play]');
  if (pl) playLiveVoice(Number(pl.dataset.play));
});
$('#steps').addEventListener('click', e => { // nhớ mục người dùng tự mở/đóng (không tính lúc vẽ lại)
  const d = e.target.closest('details.out');
  if (d && e.target.closest('summary') && state.job) state.job.outOpen.set(d.dataset.key, !d.open);
});
$('#jobPeek').addEventListener('click', e => {
  if (e.target.closest('[data-close]')) return closePeek();
  const st = e.target.closest('[data-step]');
  const box = $('#jobPeek'), L = state.job?.live;
  if (!st || !L) return;
  const kind = box.dataset.kind, cur = Number(box.dataset.n);
  const avail = kind === 'draw' ? L.draw.map(d => d.n) : Array.from({length: L.render}, (_, i) => i + 1);
  const i = avail.indexOf(cur) + Number(st.dataset.step);
  if (i >= 0 && i < avail.length) showPeek(kind, avail[i]);
});

function tickJobClock() {
  const J = state.job;
  if (!J || J.job.status !== 'running') return;
  $('#jobClock').textContent = fmtDur(serverNow(J) - J.job.created_at * 1000);
  for (const el of $$('#steps [data-since]')) el.textContent = fmtDur(serverNow(J) - Number(el.dataset.since));
  updatePipelineLive();
}

// Nút "Dừng tạo video": server kill lệnh con (AI/ffmpeg) và ghi job "Đã dừng theo yêu cầu"
async function stopJob() {
  const J = state.job;
  if (!J || J.job.status !== 'running') return;
  if (!confirm('Dừng lượt tạo video này? Phần đang làm dở sẽ bỏ, video cũ (nếu có) được giữ nguyên.')) return;
  const btn = $('#jobStop');
  btn.disabled = true; btn.textContent = 'Đang dừng…';
  try {
    await post(`/api/jobs/${J.id}/cancel`, {});
    await pollJob(J.id, J.pid, J.eid);
  } catch (e) {
    $('#jobErr').textContent = 'Không dừng được: ' + e.message;
  } finally { btn.disabled = false; btn.textContent = 'Dừng tạo video'; }
}

async function pollJob(jobId, pid, eid) {
  const J = state.job && state.job.id === jobId ? state.job : null;
  if (!J || J.polling) return;
  let j;
  J.polling = true;
  try {
    [j] = await Promise.all([api(`/api/jobs/${jobId}?events=1&after=${J.lastEv}`), loadLive(J)]);
  } catch { return; } // thử lại ở nhịp sau
  finally { J.polling = false; }
  if (J.job.status !== 'running') return; // nhịp trước đã xử lý xong
  absorbJob(J, j);
  const here = state.epId === eid && activeTab() === 'create';
  if (here) { $('#jobBox').classList.remove('hidden'); renderJob(); }
  if (j.status !== 'done' && j.status !== 'failed') return;
  clearInterval(state.pollTimer);
  clearInterval(state.clockTimer);
  state.runningPid = null; state.runningEp = null;
  await refreshProjects();
  const title = (state.projects.find(p => p.id === pid) || {}).title || 'Video';
  if (j.status === 'done') {
    if (here) { showResult(pid); setCta('redo'); loadVersions(); }
    else toast(`“${title}” đã dựng xong — xem trong Video của tôi`);
  } else if (here) {
    setCta('redo');
  } else toast(j.error === 'Đã dừng theo yêu cầu' ? `Đã dừng tạo “${title}”`
    : `“${title}” dựng lỗi — mở lại để xem chi tiết`);
  if (!here && activeTab() === 'create') setCta(projectForEp(state.epId) ? 'redo' : 'new');
}

/* ---------- Lịch sử dựng (mỗi lần bấm Tạo video = 1 dòng, lưu ở server) ---------- */
function fmtWhen(sec) {
  const d = new Date(sec * 1000), now = new Date();
  const hm = `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`;
  if (d.toDateString() === now.toDateString()) return 'Hôm nay ' + hm;
  const y = new Date(now); y.setDate(now.getDate() - 1);
  if (d.toDateString() === y.toDateString()) return 'Hôm qua ' + hm;
  return `${String(d.getDate()).padStart(2, '0')}/${String(d.getMonth() + 1).padStart(2, '0')}/${d.getFullYear()} ${hm}`;
}

async function loadHistory() {
  const pid = state.epId ? projectForEp(state.epId)?.id : null;
  const req = ++state.histReq;
  if (!pid) { $('#historyBlock').classList.add('hidden'); return; }
  let rows;
  try { rows = await api(`/api/projects/${pid}/jobs`); } catch { rows = []; }
  if (req !== state.histReq) return;
  $('#historyBlock').classList.toggle('hidden', !rows.length);
  if (!rows.length) return;
  const ok = rows.filter(r => r.status === 'done').length;
  $('#histCount').textContent = `${rows.length} lần · ${ok} thành công`;
  $('#histList').innerHTML = rows.map((r, i) => {
    const st = r.status === 'done' ? 'ok' : r.status === 'failed' ? 'fail' : 'run';
    const res = st === 'ok' ? 'Xong' : st === 'fail' ? (r.error === 'Đã dừng theo yêu cầu' ? 'Đã dừng' : 'Lỗi') : 'Đang chạy';
    const rend = r.renderer || (/MuseAI/i.test(r.message || '') ? 'museai' : '');
    const meta = [r.build_summary || RENDERER_LABEL[rend] || rend,
      r.template_id && !['stickman', 'museai'].includes(r.renderer) ? templateOf(r.template_id).name : ''].filter(Boolean).join(' · ');
    return `<li><details data-jid="${r.id}"${state.histOpen.has(r.id) ? ' open' : ''}>
      <summary><span class="hist-dot ${st}"></span>
        <span class="hist-main"><b>${fmtWhen(r.created_at)}${i === 0 ? ' <span class="hist-new">mới nhất</span>' : ''}</b>
          <span>${esc(meta)}</span></span>
        <span class="hist-res ${st}">${res}${st !== 'run' ? ` · ${fmtDur(r.duration_s * 1000)}` : ''}</span></summary>
      <div class="hist-body" data-body="${r.id}">${histBody(r)}</div></details></li>`;
  }).join('');
  $$('#histList details').forEach(d => d.addEventListener('toggle', () => {
    if (d.open) { state.histOpen.add(d.dataset.jid); loadHistLog(d.dataset.jid); }
    else state.histOpen.delete(d.dataset.jid);
  }));
  for (const id of state.histOpen) if ($(`#histList [data-body="${id}"]`)) loadHistLog(id);
}

function histBody(r, events) {
  const museai = (r.renderer || (/MuseAI/i.test(r.message || '') ? 'museai' : '')) === 'museai';
  const steps = (r.steps || []).map(x =>
    `<li><span>${esc(stepLabel(x.step, museai))}</span><b>${x.end ? fmtDur((x.end - x.start) * 1000) : '…'}</b></li>`).join('');
  const err = r.status === 'failed' ? `<p class="hist-err">${esc(r.error || r.message || 'không rõ nguyên nhân')}</p>` : '';
  let log = '';
  if (events) {
    log = events.length
      ? `<p class="hist-sub">Nhật ký (${events.length} dòng)</p><ol class="hist-log">${events.map(e =>
        `<li><time>+${fmtDur((e.t - r.created_at) * 1000)}</time><span>${esc(e.message || stepLabel(e.step, museai))}</span></li>`).join('')}</ol>`
      : '<p class="hist-sub">Lần dựng này chưa có nhật ký chi tiết (chạy trước khi có tính năng lưu lịch sử).</p>';
  } else if (r.event_count) log = '<p class="hist-sub">Đang tải nhật ký…</p>';
  return (steps ? `<ol class="hist-steps">${steps}</ol>` : '') + err + log ||
    '<p class="hist-sub">Không có chi tiết cho lần dựng này.</p>';
}

/* ---------- Các bản video cũ (mỗi lần Tạo lại video giữ bản trước, lưu ở server) ---------- */
async function loadVersions() {
  const pid = state.epId ? projectForEp(state.epId)?.id : null;
  const req = state.verReq = (state.verReq || 0) + 1;
  if (!pid) { $('#versionsBlock').classList.add('hidden'); return; }
  let d;
  try { d = await api(`/api/projects/${pid}/versions`); } catch { d = {items: []}; }
  if (req !== state.verReq) return;
  const rows = d.items || [];
  const hasVideo = !!projectForEp(state.epId)?.video_path;
  $('#versionsBlock').classList.toggle('hidden', !rows.length && !hasVideo);
  if (!rows.length) {
    $('#verCount').textContent = '';
    $('#verList').innerHTML = '<li class="ver-empty">Chưa có bản cũ. Khi bấm “Tạo lại video”, bản hiện tại sẽ được giữ lại ở đây.</li>';
    return;
  }
  $('#verCount').textContent = `${rows.length} bản · ${d.total_mb} MB`;
  $('#verList').innerHTML = rows.map(v => {
    const look = v.renderer === 'stickman' ? `Hoạt hình · ${v.template_name || v.stick_style || ''}`
      : v.renderer === 'museai' ? 'MuseAI' : (v.template_name || 'Vẽ tay');
    const meta = [v.duration_s ? `${v.duration_s}s` : '', v.scene_count ? `${v.scene_count} cảnh` : '', look,
      v.music ? `nhạc “${v.music}”` : '', v.qc_ok === false ? 'QC chưa đạt' : ''].filter(Boolean).join(' · ');
    return `<li data-vid="${esc(v.id)}">
      ${v.poster ? `<img src="/files/${esc(v.poster)}" alt="" loading="lazy">` : '<span class="ver-noimg"></span>'}
      <div class="ver-main"><b>Dựng ${fmtWhen(v.made_at)}</b><span>${esc(meta)}</span>
        ${v.build_summary ? `<span>${esc(v.build_summary)}</span>` : ''}
        <div class="ver-act">
          <button class="btn sm" data-ver-play>Xem</button>
          <a class="btn sm" href="/files/${esc(v.video)}" download="${esc((v.title || pid) + ' ' + v.id)}.mp4">Tải về</a>
          <button class="btn sm" data-ver-use>Dùng lại bản này</button>
          <button class="btn sm ghost" data-ver-del>Xoá</button>
        </div>
        <video class="hidden" controls playsinline preload="none" src="/files/${esc(v.video)}"></video>
      </div></li>`;
  }).join('');
  $$('#verList li').forEach(li => {
    const vid = li.dataset.vid;
    li.querySelector('[data-ver-play]').onclick = () => {
      const v = li.querySelector('video'); v.classList.toggle('hidden');
      if (v.classList.contains('hidden')) v.pause(); else v.play().catch(() => {});
    };
    li.querySelector('[data-ver-use]').onclick = async e => {
      e.target.disabled = true; e.target.textContent = 'Đang đổi…';
      try {
        await api(`/api/projects/${pid}/versions/${encodeURIComponent(vid)}/restore`, {method: 'POST'});
        state.videoBust = Date.now();
        await refreshProjects();
        await showResult(pid);
        toast('Đã dùng lại bản cũ — bản vừa thay được giữ trong “Các bản video cũ”');
        loadVersions();
      } catch (err) { toast(err.message); e.target.disabled = false; e.target.textContent = 'Dùng lại bản này'; }
    };
    li.querySelector('[data-ver-del]').onclick = async e => {
      if (e.target.dataset.sure !== '1') {  // bấm 2 lần để xoá (không dùng confirm())
        e.target.dataset.sure = '1'; e.target.textContent = 'Bấm lần nữa để xoá';
        setTimeout(() => { e.target.dataset.sure = ''; e.target.textContent = 'Xoá'; }, 4000);
        return;
      }
      try { await api(`/api/projects/${pid}/versions/${encodeURIComponent(vid)}`, {method: 'DELETE'}); loadVersions(); }
      catch (err) { toast(err.message); }
    };
  });
}

async function loadHistLog(jid) {
  let j;
  try { j = await api(`/api/jobs/${jid}?events=1`); } catch { return; }
  const el = $(`#histList [data-body="${jid}"]`);
  if (el) el.innerHTML = histBody(j, j.events);
}

async function showResult(pid, quiet) {
  let p, qc;
  try { p = await api('/api/projects/' + pid); } catch { return; }
  qc = await api(`/api/projects/${pid}/qc`).catch(() => null);
  if (!p.video_path || state.epId !== p.episode_id) return;
  state.currentProject = pid;

  const v = $('#resultVideo');
  v.src = '/files/' + p.video_path + (state.videoBust ? `?t=${state.videoBust}` : '');
  if (qc?.frames?.length) v.poster = '/files/' + qc.frames[0];
  v.classList.remove('hidden'); $('#phoneImg').classList.add('hidden'); $('#phoneNote')?.classList.add('hidden');
  $('#previewCap').textContent = `Video ${epLabel(p.series_id, p.day)}` + (qc ? ` · ${qc.info.duration_s}s` : '');

  const badge = $('#qcBadge');
  const revoiceBtn = $('#qcRevoiceBtn');
  if (qc) {
    const voiceWarn = qc.ok && qc.voice_status === 'silent_sample';
    badge.textContent = !qc.ok ? 'QC chưa đạt' : voiceWarn ? 'QC cảnh báo · thiếu giọng' : 'QC đạt';
    badge.className = 'qc-badge ' + (!qc.ok ? 'fail' : voiceWarn ? 'warn' : 'pass');
    revoiceBtn?.classList.toggle('hidden', qc.voice_status !== 'silent_sample');
    $('#qcInfo').textContent = [`${qc.info.width}×${qc.info.height}`, `${qc.info.duration_s}s`,
      voiceWarn ? 'một số cảnh im lặng' : (qc.info.has_audio ? 'có tiếng' : 'không có tiếng'),
      `${(p.script || []).length || qc.frames?.length || 6} cảnh`,
      `${qc.word_count} từ`, voiceLabel(qc.voice_status),
      qc.duration_ok === false && qc.format ? `ngoài khoảng ${durLabel(qc.format.dur_min, qc.format.dur_max)}` : ''].filter(Boolean).join(' · ');
  } else {
    badge.textContent = '';
    revoiceBtn?.classList.add('hidden');
    $('#qcInfo').textContent = 'Chưa có kết quả QC cho video này.';
  }
  // Cập nhật lại badge trạng thái trên tiêu đề (tránh kẹt "ĐANG DỰNG" sau khi xong)
  if (state.mode === 'manual' && state.manualPid === pid) {
    $('#sugEyebrow').innerHTML = MANUAL_EYEBROW + statusChip(p.status);
  }
  $('#frames').innerHTML = (qc?.frames || []).map((f, i) =>
    `<figure><img src="/files/${esc(f)}" alt="Cảnh ${i + 1}" loading="lazy"><figcaption>Cảnh ${i + 1}</figcaption></figure>`).join('');
  $('#scriptView').innerHTML = (p.script || []).map((s, i) =>
    `<div><b>Cảnh ${i + 1} — ${esc(s.title)}</b>${esc(s.text)}${s.visual ? `<span class="sv-visual">Hình: ${esc(s.visual)}</span>` : ''}</div>`).join('') || '<p class="muted">Không có kịch bản lưu.</p>';
  $('#dslView').textContent = JSON.stringify(p.dsl, null, 2);
  $('#resultBlock').classList.remove('hidden');

  $('#approveBox').classList.remove('hidden');
  const scheduled = p.status === 'scheduled';
  state.pubSum = [qc ? (qc.ok ? (qc.voice_status === 'silent_sample' ? 'Thiếu giọng' : 'QC đạt') : 'QC chưa đạt') : 'Đã có video',
    scheduled ? 'đã hẹn ' + p.scheduled_at : p.status === 'posted' ? 'đã đăng' : 'chưa đăng'].join(' · ');
  if (!quiet) setStage('produce'); else updateStages();
  $('#approveBtn').textContent = scheduled ? 'Đổi giờ hẹn đăng' : 'Duyệt và hẹn đăng';
  $('#publishNote').textContent = scheduled
    ? `Đã hẹn đăng ${p.scheduled_at}.`
    : 'Chưa đăng ở đâu. Duyệt để hẹn giờ, hoặc bấm Đăng ngay.';
  loadPosts(pid);
  loadCover(pid);
  loadMusicMix(pid);
}

/* ---------- Ghép nhạc nền sau khi dựng (v2.2): chọn bài + thanh kéo âm lượng ---------- */
let mixPid = null;
async function loadMusicMix(pid) {
  mixPid = pid;
  let m, lib;
  try { [m, lib] = await Promise.all([api(`/api/projects/${pid}/music`), api('/api/music?pid=' + encodeURIComponent(pid))]); }
  catch { $('#musicBlock').classList.add('hidden'); return; }
  if (mixPid !== pid) return;
  $('#musicBlock').classList.remove('hidden');
  const sel = $('#mxTrack');
  sel.innerHTML = `<option value="none">Không nhạc nền</option>` + lib.tracks.map(t =>
    `<option value="${esc(t.id)}">${esc(t.title)}${t.mood ? ' — ' + esc(t.mood) : ''}${t.uploaded ? ' (bạn tải lên)' : ''}</option>`).join('');
  sel.value = lib.tracks.some(t => t.id === m.track) ? m.track : (m.track === 'none' ? 'none' : (lib.auto_pick || 'none'));
  $('#mxVol').value = m.volume ?? 40;
  mixSync();
  $('#musicNow').textContent = m.music ? `Đang có: ${m.music.title} · ${m.music.volume ?? '?'} %` : 'Video chưa có nhạc nền';
  $('#mxNote').textContent = m.renderer === 'museai' ? 'Video MuseAI: nhạc được ghép thêm lên âm thanh MuseAI đã làm.' : '';
}
function mixSync() {
  const none = $('#mxTrack').value === 'none';
  $('#mxVolVal').textContent = $('#mxVol').value + ' %';
  $('#mxVol').disabled = none;
  $('#musicBlock .mx-vol').classList.toggle('unused', none);
  $('#mxApply').textContent = none ? 'Bỏ nhạc khỏi video' : 'Ghép nhạc vào video';
  $('#mxVol').style.setProperty('--p', $('#mxVol').value + '%');
}
$('#mxTrack').addEventListener('change', () => { if (musicAudio.btn === $('#mxListen')) stopMusic(); mixSync(); });
$('#mxVol').addEventListener('input', () => {
  mixSync();
  // Đang nghe thử → âm lượng nghe theo thanh kéo (chỉ để ước lượng; trong video nhạc còn nhỏ đi khi có giọng)
  if (musicAudio.el && musicAudio.btn === $('#mxListen')) musicAudio.el.volume = Math.min(1, $('#mxVol').value / 100);
});
$('#mxListen').addEventListener('click', e => {
  const id = $('#mxTrack').value;
  if (id === 'none') { toast('Đang chọn “Không nhạc nền”.'); return; }
  playMusic(id, e.currentTarget);
  if (musicAudio.el) musicAudio.el.volume = Math.min(1, $('#mxVol').value / 100);
});
$('#mxApply').addEventListener('click', async e => {
  const btn = e.currentTarget, pid = mixPid;
  if (!pid) return;
  stopMusic();
  busy(btn, true, 'Đang ghép nhạc…');
  $('#mxNote').textContent = 'Mất khoảng 5–20 giây, hình và giọng giữ nguyên.';
  try {
    const r = await api(`/api/projects/${pid}/music`, {method: 'POST',
      body: JSON.stringify({track: $('#mxTrack').value, volume: +$('#mxVol').value})});
    const v = $('#resultVideo');
    v.pause(); v.src = '/files/' + r.video + '?t=' + Date.now(); v.load();
    toast(r.music ? `Đã ghép “${r.music.title}” · ${r.volume} %` : 'Đã bỏ nhạc nền khỏi video');
    busy(btn, false);
    await loadMusicMix(pid);
    $('#mxNote').textContent = 'Xong — bấm phát video bên phải để nghe. Lần “Tạo lại video” sau cũng dùng nhạc này.';
    // Đồng bộ ô “Cách dựng & giọng” (bước 2) — nút Tạo video gửi các ô này, phải khớp nhạc vừa ghép
    if (state.studioProj?.id === pid) {
      const box = $('#buildFields');
      const set = (k, v) => {
        const sel = box.querySelector(`select[data-k="${k}"]`);
        if (!sel) return;
        if (![...sel.options].some(o => o.value === v))
          sel.add(new Option(k === 'music_volume' ? v + ' % (chỉnh bằng thanh kéo)' : v, v));
        sel.value = v;
      };
      set('music', r.track); set('music_volume', String(r.volume));
      box.querySelector('select[data-k="music"]')?.dispatchEvent(new Event('change'));
    }
  } catch (err) {
    busy(btn, false);
    $('#mxNote').textContent = 'Lỗi: ' + err.message;
  }
});

/* ---------- Ảnh bìa (render/cover.py) ---------- */
const COVER_KIND = {v: 'Dọc 9:16 — Reels, Shorts, TikTok', h: 'Ngang 16:9 — thumbnail YouTube, chia sẻ link'};
const COVER_FIELDS = {tag: 'cvTag', line1: 'cvLine1', line2: 'cvLine2', banner1: 'cvBan1', banner2: 'cvBan2', question: 'cvQuestion'};
let coverPid = null;

async function loadCover(pid) {
  coverPid = pid;
  let c;
  try { c = await api(`/api/projects/${pid}/cover`); } catch { $('#coverBlock').classList.add('hidden'); return; }
  if (coverPid !== pid) return;
  renderCover(c);
}

function renderCover(c) {
  $('#coverBlock').classList.remove('hidden');
  const has = Object.keys(c.files).length;
  $('#coverNote').textContent = has
    ? 'Ảnh để đăng kèm video. Bấm “Tải về” để lưu, hoặc sửa chữ bên dưới rồi tạo lại. Muốn chỉnh bằng phần mềm khác thì tải về, sửa, rồi bấm “Thay bằng ảnh của tôi”.'
    : 'Video này chưa có ảnh bìa. Kiểm tra chữ bên dưới rồi bấm “Tạo ảnh bìa”.';
  $('#coverImgs').innerHTML = ['v', 'h'].map(k => {
    const f = c.files[k];
    if (!f) return '';
    return `<figure class="cover-${k}" data-kind="${k}">
      <a href="${esc(f.url)}" target="_blank" rel="noopener"><img src="${esc(f.url)}" alt="Ảnh bìa ${esc(COVER_KIND[k])}"></a>
      <figcaption><b>${esc(COVER_KIND[k])}</b><span>${esc(f.size)}${f.uploaded ? ' · ảnh bạn tải lên' : ''}</span></figcaption>
      <div class="cover-btns">
        <a class="btn sm" href="${esc(f.url)}" download="${esc((coverPid || 'video') + '_' + f.name)}">Tải về</a>
        <button class="btn sm cover-up" type="button">Thay bằng ảnh của tôi</button>
        <input type="file" class="hidden cover-file" accept="image/png,image/jpeg,image/webp">
      </div></figure>`;
  }).join('');
  $$('#coverImgs figure').forEach(fig => {
    const file = fig.querySelector('.cover-file'), kind = fig.dataset.kind;
    fig.querySelector('.cover-up').addEventListener('click', () => file.click());
    file.addEventListener('change', async () => {
      const f = file.files[0]; if (!f) return;
      if (f.size > c.max_mb * 1048576) { toast(`Ảnh quá lớn (tối đa ${c.max_mb} MB)`); file.value = ''; return; }
      const pid = coverPid;
      try {
        const r = await fetch(`/api/projects/${pid}/cover/upload?kind=${kind}`,
          {method: 'POST', headers: {'X-Xuong-Agent': '1'}, body: f});
        const j = await r.json().catch(() => ({}));
        if (!r.ok) throw new Error(j.detail || r.statusText);
        toast('Đã thay ảnh bìa'); if (coverPid === pid) renderCover(j);
      } catch (e) { toast('Lỗi: ' + e.message); }
      file.value = '';
    });
  });
  for (const [k, id] of Object.entries(COVER_FIELDS)) $('#' + id).value = c.opts[k] || '';
  const sel = $('#cvScene');
  sel.innerHTML = '<option value="0">Không dùng hình</option>' +
    Array.from({length: c.scenes}, (_, i) => `<option value="${i + 1}">Cảnh ${i + 1} (lúc vẽ xong)</option>`).join('');
  sel.value = String(c.opts.scene || 0);
  $('#coverMake').textContent = has ? 'Tạo lại ảnh bìa' : 'Tạo ảnh bìa';
  $('#coverMake').disabled = !c.has_video;
  if (!has) $('#coverEdit').open = true;
}

$('#coverForm').addEventListener('submit', async e => {
  e.preventDefault();
  const pid = coverPid; if (!pid) return;
  const opts = {scene: +$('#cvScene').value};
  for (const [k, id] of Object.entries(COVER_FIELDS)) opts[k] = $('#' + id).value.trim();
  const btn = $('#coverMake'), old = btn.textContent;
  btn.disabled = true; btn.textContent = 'Đang tạo…';
  try {
    const c = await post(`/api/projects/${pid}/cover`, {opts}, 'PUT');
    toast('Đã tạo ảnh bìa'); if (coverPid === pid) renderCover(c);
  } catch (err) { toast('Lỗi: ' + err.message); btn.textContent = old; }
  btn.disabled = false;
});

/* ---------- Ảnh của bạn cho từng cảnh (render/stickman/userphoto.py, v3.4) ---------- */
let upPid = null, upState = null;
async function loadUserPhotos(pid) {
  upPid = pid || null;
  if (!pid) { $('#userPhotoBlock').classList.add('hidden'); return; }
  let s;
  try { s = await api(`/api/projects/${pid}/user-photos`); } catch { $('#userPhotoBlock').classList.add('hidden'); return; }
  if (upPid === pid) renderUserPhotos(s);
}

function renderUserPhotos(s) {
  upState = s;
  $('#userPhotoBlock').classList.remove('hidden');
  const sel = $('#upScene'), old = sel.value;
  const titles = (state.studioProj?.script || []).map(x => x?.title || '');
  sel.innerHTML = Array.from({length: s.scenes}, (_, i) =>
    `<option value="${i + 1}">Cảnh ${i + 1}${titles[i] ? ' — ' + esc(titles[i].slice(0, 40)) : ''}</option>`).join('');
  if (old && +old <= s.scenes) sel.value = old;
  const keys = Object.keys(s.items).map(Number).sort((a, b) => a - b);
  const total = keys.reduce((n, k) => n + s.items[k].length, 0);
  $('#upSum').textContent = total ? `${total} ảnh · ${keys.length} cảnh` : '';
  $('#upList').innerHTML = keys.map(k => `<div class="up-scene"><b>Cảnh ${k}${k > s.scenes ? ' (video không còn cảnh này)' : ''}</b>
    <div class="up-thumbs">${s.items[k].map(x => `<figure>
      <a href="${esc(x.url)}" target="_blank" rel="noopener"><img src="${esc(x.url)}" alt="Ảnh cảnh ${k}"></a>
      <figcaption>${esc(x.credit ? 'Nguồn: ' + x.credit : 'Chưa ghi nguồn')}${x.label ? '<br>Nhãn: ' + esc(x.label) : ''}</figcaption>
      <button class="btn sm" type="button" data-del="${k}/${esc(x.id)}">Xoá</button></figure>`).join('')}</div></div>`).join('')
    || '<p class="muted">Chưa có ảnh nào.</p>';
  $$('#upList [data-del]').forEach(b => b.addEventListener('click', async () => {
    if (!b.dataset.sure) { b.dataset.sure = '1'; b.textContent = 'Bấm lần nữa để xoá'; return; }
    const pid = upPid;
    try {
      const r = await api(`/api/projects/${pid}/user-photos/${b.dataset.del}`, {method: 'DELETE'});
      toast('Đã xoá ảnh — bấm Tạo lại video để áp dụng'); if (upPid === pid) renderUserPhotos(r);
    } catch (e) { toast('Lỗi: ' + e.message); }
  }));
}

$('#upPick').addEventListener('click', () => $('#upFile').click());
$('#upFile').addEventListener('change', async () => {
  const files = [...$('#upFile').files]; $('#upFile').value = '';
  const pid = upPid; if (!pid || !files.length) return;
  const q = new URLSearchParams({scene: $('#upScene').value, credit: $('#upCredit').value.trim(), label: $('#upLabel').value.trim()});
  const btn = $('#upPick'); btn.disabled = true; btn.textContent = 'Đang tải lên…';
  let last = null;
  for (const f of files) {
    if (upState && f.size > upState.max_mb * 1048576) { toast(`${f.name}: quá lớn (tối đa ${upState.max_mb} MB)`); continue; }
    try {
      const r = await fetch(`/api/projects/${pid}/user-photos?${q}`, {method: 'POST', headers: {'X-Xuong-Agent': '1'}, body: f});
      const j = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(j.detail || r.statusText);
      last = j;
    } catch (e) { toast(`${f.name}: ${e.message}`); }
  }
  btn.disabled = false; btn.textContent = 'Chọn ảnh…';
  if (last) { $('#upLabel').value = ''; toast('Đã thêm ảnh — bấm Tạo video / Tạo lại video để dựng với ảnh này'); if (upPid === pid) renderUserPhotos(last); }
});

/* ---------- Đăng bài (Chrome DevTools MCP) ---------- */
const PF_NAME = {facebook: 'Facebook', youtube: 'YouTube Shorts', tiktok: 'TikTok'};
const POST_ST = {draft: 'chưa đăng', scheduled: 'đã hẹn', publishing: 'đang đăng…', posted: 'đã đăng',
  failed: 'lỗi', need_login: 'cần đăng nhập'};
let postTimer = null;
async function loadPosts(pid) {
  clearTimeout(postTimer);
  if (!pid || pid !== state.currentProject) return;
  let rows = [];
  try { rows = await api(`/api/projects/${pid}/posts`); } catch (e) { return; }
  $('#postList').innerHTML = rows.map(r => `<div class="post-row ${esc(r.status)}">
      <b>${esc(PF_NAME[r.platform] || r.platform)}</b> · ${esc(POST_ST[r.status] || r.status)}${r.status === 'scheduled' && r.due_at ? ' ' + esc(r.due_at) : ''}${r.status === 'posted' && r.posted_at ? ' ' + esc(r.posted_at) : ''}
      ${r.status === 'publishing' && r.message ? `<span class="muted">${esc(r.message)}</span>` : ''}
      ${r.error && ['failed', 'need_login'].includes(r.status) ? `<span class="post-err">${esc(r.error)}</span>` : ''}
      ${r.post_url ? `<a href="${esc(r.post_url)}" target="_blank" rel="noopener">Mở bài</a>` : ''}
    </div>`).join('');
  const busy = rows.some(r => r.status === 'publishing');
  $('#publishNowBtn').disabled = busy;
  if (busy) postTimer = setTimeout(() => loadPosts(pid), 3000);
}
$('#publishNowBtn').addEventListener('click', async () => {
  const pid = state.currentProject;
  if (!pid) return;
  const posts = await api(`/api/projects/${pid}/posts`).catch(() => []);
  const done = posts.filter(r => r.status === 'posted').map(r => r.platform);
  const pfs = ['facebook', 'youtube'].filter(p => !done.includes(p));
  let force = false;
  if (!pfs.length) {
    if (!confirm('Video này đã đăng lên cả Facebook và YouTube. Đăng lại (sẽ thành bài trùng)?')) return;
    pfs.push('facebook', 'youtube'); force = true;
  } else if (!confirm(`Đăng công khai video này lên ${pfs.map(p => PF_NAME[p]).join(' + ')} ngay bây giờ?`)) return;
  try {
    await post(`/api/projects/${pid}/publish`, {platforms: pfs, force});
    toast('Đang đăng — Claude đang điều khiển Chrome');
    loadPosts(pid);
  } catch (e) { toast('Lỗi: ' + e.message); }
});

async function schedule(pid, time) {
  const r = await post(`/api/projects/${pid}/schedule`, {scheduled_at: time, platforms: ['facebook', 'youtube']});
  await refreshProjects();
  return r;
}

$('#approveBtn').addEventListener('click', async () => {
  if (!state.currentProject) return;
  try {
    const r = await schedule(state.currentProject, $('#timeInput').value);
    $('#publishNote').textContent = `Đã hẹn đăng ${r.due_at || r.scheduled_at} (Facebook + YouTube). ${r.note}`;
    loadPosts(state.currentProject);
    $('#approveBtn').textContent = 'Đổi giờ hẹn đăng';
    toast('Đã hẹn đăng ' + r.scheduled_at);
    if (state.mode === 'suggest') loadSuggest(state.epId);
  } catch (e) { toast('Lỗi: ' + e.message); }
});


async function rebuildVoice(pid, btn) {
  const prevLabel = btn ? btn.textContent : '';
  if (btn) { btn.disabled = true; btn.textContent = 'Đang tạo giọng…'; }
  try {
    const r = await post(`/api/projects/${pid}/voice-rebuild`, {});
    state.videoBust = Date.now();
    await refreshProjects();
    if (r.voice_status === 'silent_sample') {
      toast(`Còn cảnh ${r.silent_scenes.join(', ')} thiếu giọng — kiểm tra mạng rồi thử lại.`);
    } else {
      toast(`Đã tạo lại giọng đủ ${r.total_scenes}/${r.total_scenes} cảnh (${r.duration_s}s).`);
    }
    if (state.currentProject === pid) await showResult(pid, true);
    renderMine();
  } catch (e) {
    toast('Lỗi: ' + e.message);
  } finally {
    if (btn && document.body.contains(btn)) { btn.disabled = false; btn.textContent = prevLabel; }
  }
}

$('#qcRevoiceBtn')?.addEventListener('click', ev => {
  if (!state.currentProject) return;
  rebuildVoice(state.currentProject, ev.currentTarget);
});

/* ---------- Video của tôi ---------- */
function renderMine() {
  const counts = {};
  state.projects.forEach(p => { counts[p.series_id] = (counts[p.series_id] || 0) + 1; });
  if (state.mineFilter !== 'all' && !counts[state.mineFilter]) state.mineFilter = 'all';
  $('#mineFilters').innerHTML = [['all', 'Tất cả', state.projects.length],
    ...state.series.filter(s => counts[s.id]).map(s => [s.id, s.name, counts[s.id]])]
    .map(([id, name, n]) => `<button class="filter ${id === state.mineFilter ? 'on' : ''}" data-f="${id}" role="tab" aria-selected="${id === state.mineFilter}">${esc(name)} <span>${n}</span></button>`).join('');
  $$('#mineFilters .filter').forEach(b => b.addEventListener('click', () => { state.mineFilter = b.dataset.f; renderMine(); }));

  const list = state.projects.filter(p => state.mineFilter === 'all' || p.series_id === state.mineFilter);
  if (!list.length) {
    $('#myList').innerHTML = `<div class="empty"><p>Chưa có video nào.</p>
      <button class="btn primary" id="emptyGo">Tạo video đầu tiên</button></div>`;
    $('#emptyGo').addEventListener('click', () => showTab('create'));
    return;
  }
  const bust = state.videoBust ? `?t=${state.videoBust}` : '';
  $('#myList').innerHTML = list.map(p => {
    const t = templateOf(p.template_id || 't1');
    const s = seriesById(p.series_id);
    const missingVoice = p.voice_status === 'silent_sample';
    const schedTime = s?.schedule_time || '19:30';
    const media = p.video_path
      ? (p.poster_path
          ? `<video src="/files/${esc(p.video_path)}${bust}" poster="/files/${esc(p.poster_path)}" preload="none" controls playsinline></video>`
          : `<video src="/files/${esc(p.video_path)}${bust}#t=1" preload="metadata" controls playsinline></video>`)
      : `${tplImg(t).replace('<img ', '<img class="ghost" ')}<span class="nofile">Chưa có file video trên máy này</span>`;
    const metaDetails = [
      p.duration_s ? `${p.duration_s}s` : '',
      t.name || '',
      (!missingVoice && p.voice_status) ? voiceLabel(p.voice_status) : '',
    ].filter(Boolean);
    const primarySched = p.status === 'done'
      ? (missingVoice
          ? `<button class="btn sm primary" data-revoice="${esc(p.id)}">Tạo lại giọng</button>`
            + `<button class="btn sm" data-sched="${esc(p.id)}" data-time="${esc(schedTime)}" title="Video đang thiếu giọng đọc — nên tạo lại giọng trước khi hẹn đăng">Hẹn đăng ${esc(schedTime)}</button>`
          : `<button class="btn sm primary" data-sched="${esc(p.id)}" data-time="${esc(schedTime)}">Hẹn đăng ${esc(schedTime)}</button>`)
      : (missingVoice && p.video_path ? `<button class="btn sm primary" data-revoice="${esc(p.id)}">Tạo lại giọng</button>` : '');
    return `<article class="vcard">
      <div class="vmedia">${media}</div>
      <div class="vcard-body">
        <span class="vday">${esc(s ? s.name : 'Không rõ series')} · ${esc(epLabel(p.series_id, p.day))}</span>
        <h3>${esc(p.title)}</h3>
        <div class="vmeta">
          <div class="vmeta-row">
            <span class="st ${p.status}"><i></i>${statusLabel(p.status)}${p.scheduled_at ? ' ' + esc(p.scheduled_at) : ''}</span>
            ${missingVoice ? '<span class="pill-warn">Thiếu giọng</span>' : ''}
          </div>
          <div class="vmeta-row">${metaDetails.map(x => `<span>${esc(x)}</span>`).join('<span>·</span>')}</div>
        </div>
      </div>
      <div class="vactions">
        ${primarySched}
        <button class="btn sm" data-open="${esc(p.episode_id)}" data-sid="${esc(p.series_id)}">Mở</button>
        ${p.video_path ? `<a class="btn sm" href="/files/${esc(p.video_path)}${bust}" download="${esc(p.id)}.mp4">Tải MP4</a>` : ''}
        <button class="btn sm ghost-danger" data-del="${esc(p.id)}" data-title="${esc(p.title)}">Xoá</button>
      </div>
    </article>`;
  }).join('');
  $$('[data-open]').forEach(b => b.addEventListener('click', () => openEpisode(b.dataset.open, b.dataset.sid)));
  $$('[data-revoice]').forEach(b => b.addEventListener('click', () => rebuildVoice(b.dataset.revoice, b)));
  $$('[data-sched]').forEach(b => b.addEventListener('click', async () => {
    b.disabled = true;
    try { const r = await schedule(b.dataset.sched, b.dataset.time); toast('Đã hẹn đăng ' + r.scheduled_at); renderMine(); }
    catch (e) { toast('Lỗi: ' + e.message); b.disabled = false; }
  }));
  $$('[data-del]').forEach(b => b.addEventListener('click', async () => {
    const pid = b.dataset.del, title = b.dataset.title || pid;
    if (!confirm(`Xoá video "${title}" và toàn bộ file liên quan?`)) return;
    b.disabled = true;
    try {
      await api('/api/projects/' + pid, {method: 'DELETE'});
      if (state.currentProject === pid) state.currentProject = null;
      if (state.manualPid === pid) state.manualPid = null;
      await refreshProjects();
      renderMine();
      toast('Đã xoá video.');
    } catch (e) { toast('Lỗi: ' + e.message); b.disabled = false; }
  }));
}

/* ---------- Lịch đăng (theo series đang làm) ---------- */
function renderSchedule() {
  const s = curSeries(), eps = state.detail?.episodes || [];
  if (!s) return;
  $('#schedEyebrow').textContent = `Lịch đăng · ${s.kind === 'loose' ? 'video lẻ' : `${s.episode_count} ${s.unit.toLowerCase()}`}`;
  $('#schedTitle').textContent = s.name;
  $('#schedSub').textContent = `Mỗi ngày 1 video, đăng lúc ${s.schedule_time} lên Facebook và YouTube Shorts. Đổi series ở thanh bên.`;
  const sts = eps.map(e => e.project ? e.project.status : 'todo');
  const count = k => sts.filter(x => k.includes(x)).length;
  $('#schedStats').innerHTML = [
    [count(['done', 'scheduled']), 'đã xong'], [count(['scheduled']), 'đã hẹn đăng'],
    [count(['draft', 'rendering', 'failed', 'qc_fail']), 'đang làm / lỗi'], [count(['todo']), 'chưa làm'],
  ].map(([n, l]) => `<div class="stat"><b>${n}</b><span>${l}</span></div>`).join('');
  if (!eps.length) {
    $('#schedList').innerHTML = `<div class="table-empty">Series chưa có tập nào. <button class="link" data-goto="series">Thêm tập ở trang Series</button></div>`;
    return;
  }
  const next = s.next_n;
  $('#schedList').innerHTML = `<div class="tr th" role="row"><span>${esc(s.unit)}</span><span>Chủ đề</span><span>Trạng thái</span><span class="w">Giờ đăng</span></div>` +
    eps.map(e => {
      const st = e.project ? e.project.status : 'todo';
      const label = e.n === next && st === 'todo' ? 'làm tiếp theo' : statusLabel(st);
      return `<button class="tr is-${st} ${e.n === next ? 'next' : ''}" data-ep="${e.id}" role="row">
        <span class="d">${String(e.n).padStart(2, '0')}</span>
        <span class="t"><b>${esc(e.title)}</b><span>${esc(e.hook || '')}</span></span>
        <span><span class="st ${st}"><i></i>${label}</span></span>
        <span class="w">${e.project?.scheduled_at ? esc(e.project.scheduled_at) : (st === 'todo' ? 'Tạo →' : 'Mở →')}</span>
      </button>`;
    }).join('');
  $$('#schedList [data-ep]').forEach(r => r.addEventListener('click', () => openEpisode(r.dataset.ep)));
}

/* ---------- Series: danh sách ---------- */
function showSeriesList() {
  setPath('/series');
  $('#seriesList').classList.remove('hidden'); $('#seriesDetail').classList.add('hidden');
  sdData = null;
  renderSeriesCards();
}
function renderSeriesCards() {
  $('#seriesCards').innerHTML = state.series.map(s => {
    const t = templateOf(s.template_id), stickS = s.build?.renderer === 'stickman' ? stickOf(s.build.stick_style) : null;
    const pct = s.episode_count ? Math.round(s.done_count / s.episode_count * 100) : 0;
    return `<article class="scard ${s.kind === 'loose' ? 'loose' : ''} ${s.id === state.sid ? 'cur' : ''}" data-sid="${s.id}" tabindex="0">
      <div class="scard-thumb">${stickS ? stickImg(stickS) : tplImg(t)}</div>
      <div class="scard-body">
        <div class="scard-top">
          <h3>${esc(s.name)}</h3>
          ${s.id === state.sid ? '<span class="pill-cur">Đang làm</span>' : ''}
        </div>
        <p class="scard-desc">${esc(s.description || 'Chưa có mô tả.')}</p>
        ${s.kind === 'loose' ? `<p class="scard-meta">${s.episode_count} video lẻ · ${esc(t.name)}</p>` : `
        <div class="progress" aria-label="${s.done_count}/${s.episode_count} đã xong"><i style="width:${pct}%"></i></div>
        <p class="scard-meta"><b>${s.done_count}/${s.episode_count}</b> đã xong · ${s.scheduled_count} đã hẹn · đăng ${esc(s.schedule_time)} · ${esc(t.name)}</p>`}
      </div>
    </article>`;
  }).join('') + `<button class="scard new" id="newSeriesCard"><span class="plus">+</span><b>Tạo series mới</b><span class="muted">Đặt tên, chọn template, rồi để AI lập danh sách tập.</span></button>`;
  $$('.scard[data-sid]').forEach(c => {
    c.addEventListener('click', () => openSeriesDetail(c.dataset.sid));
    c.addEventListener('keydown', e => { if (e.key === 'Enter') openSeriesDetail(c.dataset.sid); });
  });
  $('#newSeriesCard').addEventListener('click', () => openSeriesDetail(null));
}
$('#newSeriesBtn').addEventListener('click', () => openSeriesDetail(null));
$('#seriesBack').addEventListener('click', showSeriesList);

/* ---------- Series: chi tiết / tạo mới ---------- */
let sdData = null, sdTplId = 't1';

async function openSeriesDetail(sid) {
  if (activeTab() !== 'series') showTab('series');
  setPath('/series/' + (sid ? encodeURIComponent(sid) : 'new'));
  $('#seriesList').classList.add('hidden'); $('#seriesDetail').classList.remove('hidden');
  state.sdId = sid; state.drafts = []; renderDrafts();
  $('#aiDesc').value = ''; $('#aiPlanMsg').textContent = ''; $('#pasteMsg').textContent = ''; $('#oneMsg').textContent = '';
  sdData = sid ? await api(`/api/series/${sid}`) : null;
  fillSeriesForm();
  window.scrollTo({top: 0});
  if (!sid) setTimeout(() => $('#sdName').focus(), 0);
}

function fillSeriesForm() {
  const d = sdData, isNew = !d, loose = d?.kind === 'loose';
  $('#sdEyebrow').textContent = isNew ? 'Series mới' : loose ? 'Series · video ngoài kế hoạch' : `Series · ${d.episode_count} ${d.unit.toLowerCase()}`;
  $('#sdTitle').textContent = isNew ? 'Tạo series mới' : d.name;
  $('#sdName').value = d?.name || '';
  $('#sdDesc').value = d?.description || '';
  $('#sdUnit').value = d?.unit || 'Tập';
  $('#sdTime').innerHTML = timeOptions(d?.schedule_time || '19:30');
  $('#sdTags').value = d?.hashtags || '';
  fillFmt($('#sdScenes'), $('#sdDur'), d?.format || DEFAULT_FMT);
  updateSdFmtHint();
  fillBuild($('#sdBuild'), d?.build || {}, state.buildOpts?.defaults || {}, 'Theo Cài đặt chung', renderSdStyle);
  $('#sdNameErr').textContent = ''; $('#sdMsg').textContent = '';
  sdTplId = d?.template_id || 't1';
  renderSdStyle();
  $('#sdSave').textContent = isNew ? 'Tạo series' : 'Lưu thông tin';
  $('#sdActions').classList.toggle('hidden', isNew);
  $('#sdMakeCurrent').classList.toggle('hidden', !d || d.id === state.sid);
  $('#sdEpsBlock').classList.toggle('locked', isNew);
  $('#sdDanger').classList.toggle('hidden', isNew || loose);
  if (d && !loose) {
    const has = d.episodes.some(e => e.project);
    $('#sdDelete').disabled = has;
    $('#sdDangerHint').textContent = has ? 'Series đã có video nên không xoá được (tránh mất video).' : 'Xoá series và danh sách tập. Không ảnh hưởng series khác.';
  }
  $('#aiDesc').placeholder = d?.description ? `Bỏ trống thì dùng mô tả series: “${d.description.slice(0, 80)}”` : 'Ví dụ: 10 tập về tập tính lạ của động vật cho học sinh cấp 2.';
  renderEpList();
}

function updateSdFmtHint() {
  const f = readFmt($('#sdScenes'), $('#sdDur'));
  $('#sdFmtHint').textContent = `Mặc định cho mọi video của series: ${fmtLabel(f)}.` +
    (templateFits(f) ? ' Kịch bản viết theo khuôn có sẵn (nhanh).' : ' Kịch bản do AI viết theo đúng số cảnh và độ dài này.') +
    ' Từng video vẫn chọn khác được ở trang Tạo video.';
}
$('#sdScenes').addEventListener('change', updateSdFmtHint);
$('#sdDur').addEventListener('change', updateSdFmtHint);

function renderSdTpl() {
  $('#sdTpl').innerHTML = state.templates.map(t => `
    <button type="button" class="tm ${t.id === sdTplId ? 'on' : ''}" data-id="${t.id}" aria-pressed="${t.id === sdTplId}" title="${esc(t.name)}">
      ${tplImg(t)}<span>${esc(t.name)}</span></button>`).join('');
  $$('#sdTpl .tm').forEach(b => b.addEventListener('click', () => { sdTplId = b.dataset.id; renderSdTpl(); }));
}
// Form Series: kiểu video mặc định quyết định ô bên dưới là template vẽ tay hay phong cách người que
function renderSdStyle() {
  const box = $('#sdBuild'), eff = boxEff(box), kind = eff.renderer || 'local';
  if (!$('#sdKindSeg')) return;
  renderKindSeg($('#sdKindSeg'), kind, k => setBuildKey(box, 'renderer', k));
  $('#sdTpl').innerHTML = styleGroupsHtml({kind, stickId: stickOf(eff.stick_style).id, tplId: sdTplId, mini: true});
  bindStyleGroups($('#sdTpl'), box, id => { sdTplId = id; });
  $('#sdTplHint').textContent = kind === 'museai'
    ? 'Series đang mặc định dựng bằng MuseAI. Bấm một phong cách để đổi mặc định sang dựng tại máy theo phong cách đó.'
    : 'Từng video vẫn đổi được ở trang Tạo video.';
  if (sdData?.id) renderPersona($('#sdTplHint'), 'sdPersonaCard', box, eff, sdData.id, '');
}

$('#sdForm').addEventListener('submit', async e => {
  e.preventDefault();
  const name = $('#sdName').value.trim();
  if (!name) { $('#sdNameErr').textContent = 'Đặt tên cho series.'; $('#sdName').focus(); return; }
  const body = {name, description: $('#sdDesc').value.trim(), unit: $('#sdUnit').value,
    schedule_time: $('#sdTime').value, hashtags: $('#sdTags').value.trim(), template_id: sdTplId,
    format: readFmt($('#sdScenes'), $('#sdDur')), build: readBuild($('#sdBuild'))};
  const btn = $('#sdSave'); busy(btn, true, 'Đang lưu…');
  try {
    const isNew = !sdData;
    sdData = isNew ? await post('/api/series', body) : await post(`/api/series/${sdData.id}`, body, 'PUT');
    state.sdId = sdData.id;
    if (isNew) { state.sid = sdData.id; try { localStorage.setItem(SERIES_KEY, sdData.id); } catch { /* bỏ qua */ } }
    await refreshAll();
    busy(btn, false);
    fillSeriesForm();
    if (isNew) {
      toast('Đã tạo series — giờ thêm tập cho series');
      $('#sdEpsBlock').scrollIntoView({behavior: 'smooth', block: 'start'});
      setTimeout(() => $('#aiDesc').focus(), 400);
    } else { $('#sdMsg').textContent = 'Đã lưu.'; toast('Đã lưu series'); }
  } catch (err) { busy(btn, false); $('#sdMsg').textContent = 'Lỗi: ' + err.message; }
});

$('#sdMakeCurrent').addEventListener('click', async () => { await setCurrentSeries(sdData.id); fillSeriesForm(); });
$('#sdCreateVideo').addEventListener('click', async () => {
  if (sdData.id !== state.sid) await setCurrentSeries(sdData.id, {quiet: true});
  showTab('create'); setMode('suggest');
});
$('#sdDelete').addEventListener('click', e => confirmClick(e.currentTarget, 'Bấm lần nữa để xoá', async () => {
  try {
    await api(`/api/series/${sdData.id}`, {method: 'DELETE'});
    toast('Đã xoá series “' + sdData.name + '”');
    if (state.sid === sdData.id) state.sid = null;
    await refreshAll();
    showSeriesList();
  } catch (err) { toast('Lỗi: ' + err.message); }
}));

/* Danh sách tập: sửa tại chỗ, đổi thứ tự, xoá */
function renderEpList() {
  const eps = sdData?.episodes || [];
  const unit = sdData?.unit || 'Tập';
  $('#sdEpCount').textContent = eps.length ? `(${eps.length})` : '';
  $('#sdEpsHint').textContent = !sdData ? 'Lưu thông tin series trước, rồi thêm tập.'
    : 'Thứ tự tập là thứ tự làm và đăng. Tập đã có video thì không xoá được.';
  $('#sdEpList').innerHTML = eps.length ? eps.map((e, i) => {
    const st = e.project?.status;
    return `<li class="ep" data-ep="${e.id}">
      <span class="ep-n">${String(e.n).padStart(2, '0')}</span>
      <div class="ep-body">
        <b>${esc(e.title)}</b>
        ${e.hook ? `<span class="ep-hook">${esc(e.hook)}</span>` : ''}
        ${e.ideas?.length ? `<span class="ep-ideas">${e.ideas.map(esc).join(' · ')}</span>` : '<span class="ep-ideas warn">Chưa có ý chính — kịch bản sẽ chung chung</span>'}
      </div>
      <div class="ep-side">
        ${st ? statusChip(st) : ''}
        <div class="ep-actions">
          <button class="icon-btn sm" data-act="up" ${i === 0 ? 'disabled' : ''} aria-label="Lên trên">${ICON_UP}</button>
          <button class="icon-btn sm" data-act="down" ${i === eps.length - 1 ? 'disabled' : ''} aria-label="Xuống dưới">${ICON_DOWN}</button>
          <button class="btn sm" data-act="edit">Sửa</button>
          <button class="btn sm" data-act="make">Tạo video</button>
          ${st ? '' : '<button class="btn sm ghost-danger" data-act="del">Xoá</button>'}
        </div>
      </div>
    </li>`;
  }).join('') : `<li class="ep-empty">${sdData ? `Chưa có ${unit.toLowerCase()} nào — thêm bằng một trong 3 cách bên dưới.` : ''}</li>`;
  $$('#sdEpList [data-act]').forEach(b => b.addEventListener('click', () => epAction(b, b.dataset.act, b.closest('.ep').dataset.ep)));
}

async function epAction(btn, act, eid) {
  const eps = sdData.episodes, i = eps.findIndex(e => e.id === eid);
  try {
    if (act === 'up' || act === 'down') {
      const order = eps.map(e => e.id), j = act === 'up' ? i - 1 : i + 1;
      [order[i], order[j]] = [order[j], order[i]];
      sdData = await post(`/api/series/${sdData.id}/reorder`, {order});
      await afterEpChange();
    } else if (act === 'del') {
      confirmClick(btn, 'Bấm lần nữa', async () => {
        try { sdData = await api(`/api/episodes/${eid}`, {method: 'DELETE'}); await afterEpChange(); toast('Đã xoá tập'); }
        catch (e) { toast('Lỗi: ' + e.message); }
      });
    } else if (act === 'make') {
      openEpisode(eid, sdData.id);
    } else if (act === 'edit') {
      editEpInline(btn.closest('.ep'), eps[i]);
    }
  } catch (e) { toast('Lỗi: ' + e.message); }
}

function editEpInline(li, e) {
  li.classList.add('editing');
  li.innerHTML = `<span class="ep-n">${String(e.n).padStart(2, '0')}</span>
    <div class="ep-edit">
      <input type="text" class="ee-title" maxlength="120" value="${esc(e.title)}" aria-label="Tiêu đề">
      <input type="text" class="ee-hook" maxlength="200" value="${esc(e.hook || '')}" placeholder="Câu mở đầu" aria-label="Câu mở đầu">
      <textarea class="ee-ideas" rows="3" placeholder="3 ý chính, mỗi dòng 1 ý" aria-label="Ý chính">${esc((e.ideas || []).join('\n'))}</textarea>
      ${e.project && ['done', 'scheduled'].includes(e.project.status) ? '<p class="field-hint">Tập đã có video — nội dung mới áp dụng khi bạn bấm Tạo lại video.</p>' : ''}
      <div class="add-row"><button class="btn sm primary ee-save">Lưu</button><button class="btn sm ee-cancel">Huỷ</button></div>
    </div>`;
  li.querySelector('.ee-title').focus();
  li.querySelector('.ee-cancel').addEventListener('click', renderEpList);
  li.querySelector('.ee-save').addEventListener('click', async () => {
    const title = li.querySelector('.ee-title').value.trim();
    if (!title) { li.querySelector('.ee-title').focus(); return; }
    try {
      sdData = await post(`/api/episodes/${e.id}`, {title, hook: li.querySelector('.ee-hook').value.trim(),
        ideas: li.querySelector('.ee-ideas').value.split('\n').map(x => x.trim()).filter(Boolean)}, 'PUT');
      await afterEpChange(); toast('Đã lưu tập');
    } catch (err) { toast('Lỗi: ' + err.message); }
  });
}

async function afterEpChange() {
  fillSeriesForm();
  const [series, projects] = await Promise.all([api('/api/series'), api('/api/projects')]);
  state.series = series; state.projects = projects;
  if (sdData && sdData.id === state.sid) state.detail = sdData;
  renderChrome();
}

/* Thêm tập: AI / dán / 1 tập */
$$('.add-tab').forEach(b => b.addEventListener('click', () => {
  $$('.add-tab').forEach(x => { const on = x === b; x.classList.toggle('active', on); x.setAttribute('aria-selected', on); });
  $$('.add-pane').forEach(p => p.classList.toggle('hidden', p.dataset.pane !== b.dataset.add));
}));

$('#aiPlanBtn').addEventListener('click', async () => {
  if (!sdData) return;
  const btn = $('#aiPlanBtn'), n = +$('#aiCount').value;
  busy(btn, true, 'AI đang lập…');
  $('#aiPlanMsg').textContent = `Thường mất ${n > 15 ? '30–90' : '10–40'} giây.`;
  try {
    const r = await post('/api/series/plan', {series_id: sdData.id, series_name: sdData.name,
      description: $('#aiDesc').value.trim() || sdData.description, count: n});
    state.drafts = r.episodes.map(e => ({...e, on: true}));
    renderDrafts(`AI lập ${r.episodes.length} tập`, r.note);
    $('#aiPlanMsg').textContent = '';
  } catch (e) { $('#aiPlanMsg').textContent = aiErr(e); }
  busy(btn, false);
});

$('#pasteBtn').addEventListener('click', async () => {
  if (!sdData) return;
  const titles = $('#pasteText').value.split('\n').map(x => x.replace(/^\s*(\d+[.)]|[-–•*])\s*/, '').trim()).filter(Boolean).slice(0, 40);
  if (!titles.length) { $('#pasteMsg').textContent = 'Dán ít nhất 1 tiêu đề.'; return; }
  if (!$('#pasteFill').checked) {
    state.drafts = titles.map(title => ({title, hook: '', ideas: [], on: true}));
    renderDrafts(`${titles.length} tập từ danh sách dán`, 'Chưa có câu mở đầu và ý chính — có thể sửa từng tập sau.');
    return;
  }
  const btn = $('#pasteBtn');
  busy(btn, true, 'AI đang điền…'); $('#pasteMsg').textContent = 'Thường mất 10–60 giây.';
  try {
    const r = await post('/api/series/plan', {series_id: sdData.id, series_name: sdData.name,
      description: sdData.description, titles});
    state.drafts = r.episodes.map(e => ({...e, on: true}));
    renderDrafts(`${titles.length} tập từ danh sách dán`, r.note);
    $('#pasteMsg').textContent = '';
  } catch (e) { $('#pasteMsg').textContent = aiErr(e); }
  busy(btn, false);
});

$('#oneBtn').addEventListener('click', async () => {
  if (!sdData) return;
  const title = $('#oneTitle').value.trim();
  if (!title) { $('#oneMsg').textContent = 'Nhập tiêu đề.'; $('#oneTitle').focus(); return; }
  try {
    sdData = await post(`/api/series/${sdData.id}/episodes`, {episodes: [{title, hook: $('#oneHook').value.trim(),
      ideas: $('#oneIdeas').value.split('\n').map(x => x.trim()).filter(Boolean)}]});
    ['#oneTitle', '#oneHook', '#oneIdeas'].forEach(s => { $(s).value = ''; });
    $('#oneMsg').textContent = ''; toast('Đã thêm tập');
    await afterEpChange();
  } catch (e) { $('#oneMsg').textContent = 'Lỗi: ' + e.message; }
});

const aiErr = e => (e.status === 405 || e.status === 404)
  ? 'Server đang chạy bản cũ — tắt ./start.sh (Ctrl+C) rồi chạy lại.' : 'Chưa gọi được AI: ' + e.message;

function renderDrafts(title, note) {
  const box = $('#drafts');
  box.classList.toggle('hidden', !state.drafts.length);
  if (!state.drafts.length) return;
  if (title) $('#draftsTitle').textContent = title;
  if (note !== undefined) $('#draftsNote').textContent = note || '';
  $('#draftList').innerHTML = state.drafts.map((d, i) => `<li class="dft ${d.on ? '' : 'off'}">
    <input type="checkbox" ${d.on ? 'checked' : ''} data-i="${i}" aria-label="Chọn tập này">
    <div class="dft-body">
      <input type="text" class="dft-title" value="${esc(d.title)}" data-i="${i}" maxlength="120" aria-label="Tiêu đề">
      ${d.hook ? `<span class="ep-hook">${esc(d.hook)}</span>` : ''}
      ${d.ideas?.length ? `<span class="ep-ideas">${d.ideas.map(esc).join(' · ')}</span>` : ''}
    </div></li>`).join('');
  $$('#draftList input[type=checkbox]').forEach(c => c.addEventListener('change', () => {
    state.drafts[+c.dataset.i].on = c.checked; c.closest('.dft').classList.toggle('off', !c.checked); updateDraftBtn();
  }));
  $$('#draftList .dft-title').forEach(inp => inp.addEventListener('input', () => { state.drafts[+inp.dataset.i].title = inp.value; updateDraftBtn(); }));
  updateDraftBtn();
  box.scrollIntoView({behavior: 'smooth', block: 'nearest'});
}
function updateDraftBtn() {
  const n = state.drafts.filter(d => d.on && d.title.trim()).length;
  $('#draftsAdd').textContent = `Thêm ${n} tập đã chọn`;
  $('#draftsAdd').disabled = !n;
}
$('#draftsDiscard').addEventListener('click', () => { state.drafts = []; renderDrafts(); });
$('#draftsAdd').addEventListener('click', async () => {
  const eps = state.drafts.filter(d => d.on && d.title.trim()).map(({title, hook, ideas}) => ({title: title.trim(), hook, ideas}));
  if (!eps.length) return;
  const btn = $('#draftsAdd'); busy(btn, true, 'Đang thêm…');
  try {
    sdData = await post(`/api/series/${sdData.id}/episodes`, {episodes: eps});
    state.drafts = []; renderDrafts(); $('#pasteText').value = '';
    toast(`Đã thêm ${eps.length} tập`);
    await afterEpChange();
  } catch (e) { toast('Lỗi: ' + e.message); }
  busy(btn, false);
});

/* ---------- Template: danh sách ---------- */
function showTplList() {
  setPath('/templates');
  $('#tplList').classList.remove('hidden'); $('#tplEditor').classList.add('hidden');
  renderTplCards();
}
/* Trang Template: các phong cách Người que (bộ dựng riêng, chỉ xem + đặt làm mặc định cho series) */
function renderStickCards() {
  const list = state.stickStyles || [], cur = curSeries();
  $('#stickCount').textContent = list.length ? `· ${list.length} phong cách` : '';
  $('#tplStick').innerHTML = list.map(s => {
    const users = state.series.filter(x => x.build?.renderer === 'stickman' && (x.build.stick_style || 'b1') === s.id);
    const isCur = cur && users.some(u => u.id === cur.id);
    return `<article class="tcard" data-sid="${esc(s.id)}">
      <div class="tcard-thumb">${stickImg(s)}</div>
      <div class="tcard-body">
        <h3>${esc(s.name)}</h3>
        <p>${esc(s.desc || '')}</p>
        <p class="tcard-use">${users.length ? 'Series: ' + users.map(u => esc(u.name)).join(', ') : 'Chưa series nào dùng làm mặc định'}</p>
        <div class="tcard-actions">
          ${cur ? `<button class="btn sm" data-act="stick-default" title="${isCur ? 'Đang là mặc định của ' : 'Dùng cho series '}${esc(cur.name)}" ${isCur ? 'disabled' : ''}>${isCur ? 'Đang mặc định' : 'Dùng mặc định'}</button>` : ''}
        </div>
      </div></article>`;
  }).join('') || '<div class="tpl-empty">Chưa tải được danh sách phong cách người que.</div>';
  $$('#tplStick [data-act="stick-default"]').forEach(b => b.addEventListener('click', async () => {
    const sid = b.closest('.tcard').dataset.sid, s = curSeries();
    if (!s) return;
    busy(b, true, 'Đang lưu…');
    try {
      await post(`/api/series/${s.id}`, {build: {...(s.build || {}), renderer: 'stickman', stick_style: sid}}, 'PUT');
      state.series = await api('/api/series');
      toast(`Series “${s.name}” giờ mặc định dựng bằng Hoạt hình · ${stickOf(sid).name}. Video đã chọn kiểu riêng vẫn giữ nguyên.`);
      renderStickCards();
    } catch (e) { toast(e.message || 'Không lưu được'); busy(b, false); }
  }));
}

function renderTplCards() {
  const card = t => {
    const users = t.used_by || [];
    return `<article class="tcard" data-id="${t.id}">
      <button class="tcard-thumb" data-act="${t.builtin ? 'dup' : 'edit'}" aria-label="${t.builtin ? 'Nhân bản' : 'Sửa'} ${esc(t.name)}">${tplImg(t)}</button>
      <div class="tcard-body">
        <h3>${esc(t.name)}</h3>
        <p>${esc(t.desc || '')}</p>
        <p class="tcard-use">${users.length ? 'Series: ' + users.map(u => esc(u.name)).join(', ') : 'Chưa series nào dùng làm mặc định'}</p>
        <div class="tcard-actions">
          ${t.builtin ? '' : '<button class="btn sm" data-act="edit">Sửa</button>'}
          <button class="btn sm" data-act="dup">Nhân bản</button>
          ${t.builtin ? '' : '<button class="btn sm ghost-danger" data-act="del">Xoá</button>'}
        </div>
      </div></article>`;
  };
  const mine = state.templates.filter(t => !t.builtin), builtin = state.templates.filter(t => t.builtin);
  $('#tplMine').innerHTML = mine.length ? mine.map(card).join('')
    : '<div class="tpl-empty">Chưa có template nào của bạn. Bấm "Nhân bản" ở một mẫu có sẵn bên dưới, hoặc "Tạo template vẽ tay".</div>';
  $('#tplBuiltin').innerHTML = builtin.map(card).join('');
  renderStickCards();
  $$('.tcard [data-act]').forEach(b => b.addEventListener('click', () => {
    const id = b.closest('.tcard').dataset.id, act = b.dataset.act;
    if (act === 'edit') openTplEditor(id);
    if (act === 'dup') openTplEditor(null, id);
    if (act === 'del') confirmClick(b, 'Bấm lần nữa', async () => {
      try { await api(`/api/templates/${id}`, {method: 'DELETE'}); toast('Đã xoá template'); await reloadTemplates(); renderTplCards(); }
      catch (e) { toast(e.message); }
    });
  }));
}
$('#newTplBtn').addEventListener('click', () => openTplEditor(null, 't1'));
$('#tplBack').addEventListener('click', showTplList);
$('#teCancel').addEventListener('click', showTplList);

async function reloadTemplates() {
  state.templates = (await api('/api/templates')).templates;
  renderChrome();
  if (state.templates.length) selectTemplate(state.tplId);
}

/* ---------- Template: trình sửa ---------- */
const TE_COLORS = [['paper', 'Giấy'], ['ink', 'Mực'], ['accent', 'Nhấn'], ['highlight', 'Tô sáng chữ'],
  ['sun_fill', 'Mặt Trời'], ['earth_fill', 'Trái Đất']];

function openTplEditor(id, baseId) {
  setPath(id ? '/templates/' + encodeURIComponent(id) : '/templates/new' + (baseId ? '?from=' + encodeURIComponent(baseId) : ''));
  const src = templateOf(id || baseId);
  state.te = {id, base: baseId, data: {...src}};
  if (!id) state.te.data.name = (src.name + ' (bản sao)').slice(0, 40);
  $('#tplList').classList.add('hidden'); $('#tplEditor').classList.remove('hidden');
  $('#teEyebrow').textContent = id ? 'Sửa template' : `Template mới · nhân bản từ “${src.name}”`;
  $('#teTitle').textContent = id ? src.name : 'Template mới';
  const d = state.te.data;
  $('#teName').value = d.name; $('#teDesc').value = d.desc || '';
  $('#teColors').innerHTML = TE_COLORS.map(([k, l]) => `<label class="sw">
    <input type="color" data-k="${k}" value="${d[k]}"><span>${l}</span><code>${d[k]}</code></label>`).join('');
  $('#teHand').checked = !!d.hand; $('#teBorder').checked = !!d.border;
  $('#teStroke').value = d.stroke; $('#teTexture').value = d.texture;
  $('#teNameErr').textContent = ''; $('#teMsg').textContent = '';
  $$('#teColors input').forEach(inp => inp.addEventListener('input', () => {
    d[inp.dataset.k] = inp.value; inp.parentElement.querySelector('code').textContent = inp.value;
    if (inp.dataset.k === 'ink') d.speckle_color = inp.value;
    tePreview();
  }));
  tePreview();
  window.scrollTo({top: 0});
  setTimeout(() => $('#teName').focus(), 0);
}

function teRead() {
  const d = state.te.data;
  d.name = $('#teName').value; d.desc = $('#teDesc').value;
  d.hand = $('#teHand').checked; d.border = $('#teBorder').checked;
  d.stroke = +$('#teStroke').value; d.texture = +$('#teTexture').value;
  return d;
}
function tePreview() {
  if (!state.te) return;
  const d = teRead();
  $('#teStrokeOut').textContent = '×' + d.stroke.toFixed(1);
  $('#teTextureOut').textContent = d.texture ? d.texture + '/12' : 'không';
  $('#tePreview').src = svgPreview(d);
}
['#teName', '#teDesc', '#teHand', '#teBorder', '#teStroke', '#teTexture'].forEach(s => $(s).addEventListener('input', tePreview));

$('#teForm').addEventListener('submit', async e => {
  e.preventDefault();
  const d = teRead();
  if (!d.name.trim()) { $('#teNameErr').textContent = 'Đặt tên cho template.'; $('#teName').focus(); return; }
  const body = {name: d.name.trim(), desc: d.desc.trim(), hand: d.hand, border: d.border,
    stroke: d.stroke, texture: d.texture};
  TE_COLORS.forEach(([k]) => { body[k] = d[k]; });
  const btn = $('#teSave'); busy(btn, true, 'Đang lưu…');
  try {
    if (state.te.id) await post(`/api/templates/${state.te.id}`, body, 'PUT');
    else await post('/api/templates', {...body, base_id: state.te.base});
    toast('Đã lưu template “' + body.name + '”');
    await reloadTemplates();
    busy(btn, false);
    showTplList();
  } catch (err) { busy(btn, false); $('#teMsg').textContent = 'Lỗi: ' + err.message; }
});

/* ---------- Trợ lý AI: bảng trượt bên phải ---------- */
// Hội thoại lưu trên server (DB) — reload/đóng tab giữa lúc AI đang nghĩ không mất câu trả lời.
// Trình duyệt chỉ nhớ id cuộc đang mở.
const CHAT_KEY = 'xuong-video-chat';          // bản cũ (localStorage) — chuyển lên server 1 lần
const CHAT_ID_KEY = 'xuong-video-chat-id';
const lsGet = k => { try { return localStorage.getItem(k); } catch { return null; } };
const lsSet = (k, v) => { try { v == null ? localStorage.removeItem(k) : localStorage.setItem(k, v); } catch { /* bỏ qua */ } };
state.chat = []; state.chatId = lsGet(CHAT_ID_KEY); state.chatView = 'chat';
// Provider & Model cho Trợ lý AI — nhớ trên trình duyệt, gửi kèm mỗi tin
const CHAT_PROV_KEY = 'xuong-video-chat-provider';
const CHAT_MODEL_KEY = 'xuong-video-chat-model';
const CLAUDE_CHAT_MODELS = [
  ['', 'Mặc định tài khoản'],
  ['sonnet', 'Sonnet — cân bằng'],
  ['opus', 'Opus — kỹ nhất'],
  ['haiku', 'Haiku — nhanh'],
];
function syncChatModelOptions(keepSaved = true) {
  const sel = $('#chatModel');
  const pPick = $('#chatProvider')?.value || '';
  const effProv = pPick || state.providers?.default_provider || 'claude';
  const cur = keepSaved ? (lsGet(CHAT_MODEL_KEY) || sel.value || '') : '';
  let opts;
  if (effProv === 'agy') {
    const agyList = (state.providers?.agy?.models || []).map(m => [m.value, m.label]);
    const defAgy = state.providers?.agy_model ? `Mặc định (${state.providers.agy_model})` : 'Mặc định của agy';
    opts = [['', defAgy], ...agyList];
    if (cur && !opts.some(x => x[0] === cur) && !['sonnet', 'opus', 'haiku'].includes(cur)) opts.push([cur, cur]);
  } else {
    opts = CLAUDE_CHAT_MODELS;
  }
  sel.innerHTML = opts.map(([v, l]) => `<option value="${esc(v)}">${esc(l)}</option>`).join('');
  sel.value = opts.some(x => x[0] === cur) ? cur : '';
  const sub = $('#aiDrawerSub');
  if (sub) sub.textContent = effProv === 'agy' ? 'Antigravity CLI (agy) cục bộ' : 'Claude Code CLI cục bộ';
}
if ($('#chatProvider')) {
  $('#chatProvider').value = lsGet(CHAT_PROV_KEY) || '';
  $('#chatProvider').addEventListener('change', e => {
    lsSet(CHAT_PROV_KEY, e.target.value || null);
    syncChatModelOptions(false);
    lsSet(CHAT_MODEL_KEY, $('#chatModel').value || null);
  });
}
syncChatModelOptions(true);
$('#chatModel').addEventListener('change', e => lsSet(CHAT_MODEL_KEY, e.target.value || null));
// Trợ lý luôn chạy Toàn quyền (agent). Server tự chuyển sang trả lời thường khi mở từ máy khác.
lsSet('xuong-video-ai-mode', null); lsSet('xuong-video-ai-see', null);  // dọn khoá của bản có công tắc
function setCtx(ctx) { $('#aiCtx').innerHTML = ctx.html; }
const drawerOpen = () => $('#aiDrawer').classList.contains('open');
let lastFocus = null;

function openDrawer() {
  if (drawerOpen()) { $('#chatText').focus(); return; }
  lastFocus = document.activeElement;
  $('#aiDrawer').classList.add('open'); $('#aiDrawer').setAttribute('aria-hidden', 'false');
  $('#aiBackdrop').classList.add('open');
  $('#aiOpen').setAttribute('aria-expanded', 'true');
  setCtx(aiContext());
  renderChat();
  setTimeout(() => $('#chatText').focus(), 60);
}
function closeDrawer() {
  if (!drawerOpen()) return;
  $('#aiDrawer').classList.remove('open'); $('#aiDrawer').setAttribute('aria-hidden', 'true');
  $('#aiBackdrop').classList.remove('open');
  $('#aiOpen').setAttribute('aria-expanded', 'false');
  if (lastFocus && document.contains(lastFocus)) lastFocus.focus();
}
$('#aiOpen').addEventListener('click', () => drawerOpen() ? closeDrawer() : openDrawer());
$$('[data-ai-open]').forEach(b => b.addEventListener('click', openDrawer));
$('#aiClose').addEventListener('click', closeDrawer);
$('#aiBackdrop').addEventListener('click', closeDrawer);
document.addEventListener('keydown', e => {
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); drawerOpen() ? closeDrawer() : openDrawer(); }
  else if (e.key === 'Escape' && drawerOpen()) { e.preventDefault(); closeDrawer(); }
  else if (e.key === 'Escape') closeSwitcher();
  else if (e.key === 'Tab' && drawerOpen()) {
    const f = [...$('#aiDrawer').querySelectorAll('button:not([disabled]):not(.hidden),textarea,select')].filter(x => x.offsetParent);
    if (!f.length) return;
    if (e.shiftKey && document.activeElement === f[0]) { e.preventDefault(); f.at(-1).focus(); }
    else if (!e.shiftKey && document.activeElement === f.at(-1)) { e.preventDefault(); f[0].focus(); }
  }
});

// Ngữ cảnh gửi kèm: series + màn hình đang mở, để "video đang mở" là AI hiểu
function aiContext() {
  const tab = activeTab(), s = curSeries();
  const names = {create: 'Tạo video', mine: 'Video của tôi', schedule: 'Lịch đăng', series: 'Series',
    templates: 'Template', settings: 'Cài đặt'};
  const lines = [`Màn hình: ${names[tab] || tab}`];
  if (s) lines.push(`Series đang làm: ${s.name}${s.description ? ' — ' + s.description : ''} (${s.done_count}/${s.episode_count} ${s.unit.toLowerCase()} đã xong; định dạng mặc định ${fmtLabel(s.format)})`,
    `Các ${s.unit.toLowerCase()} trong series: ` + (state.detail?.episodes || []).map(e => `${e.n}. ${e.title}`).join(' | '));
  let label = s ? s.name : (names[tab] || '');
  let proj = null;
  if (tab === 'create' && state.mode === 'suggest' && state.sug && !$('#studio').classList.contains('hidden')) {
    const g = state.sug;
    proj = projectForEp(state.epId) || null;
    lines.push(`Video đang mở: ${g.unit} ${g.day}/${g.total} — ${g.title}`, `Câu mở đầu đang chọn: ${state.hook || ''}`,
      `Các câu mở đầu gợi ý: ${g.hooks.join(' | ')}`,
      `Định dạng đang chọn cho video này: ${fmtLabel(studioFmt())}${sameFmt(studioFmt(), state.seriesFmt) ? ' (theo series)' : ' (riêng)'}`,
      state.aiOutline?.status === 'done' && state.aiOutline.scenes.length
        ? `Dàn ý AI đang dùng: ${state.aiOutline.scenes.map((o, i) => `Cảnh ${i + 1} ${o.title}: ${o.text}`).join(' | ')}`
        : `Dàn ý gợi ý: ${g.outline.map(o => `Cảnh ${o.scene} ${o.title}: ${o.summary}`).join(' | ')}`,
      `Caption Facebook: ${g.captions.facebook}`);
    label = `${g.series_name} · ${g.unit} ${g.day} — ${g.title}`;
  } else if (tab === 'create' && state.mode === 'manual') {
    const t = $('#mTitle').value.trim();
    lines.push('Đang ở chế độ nhập thủ công (thêm 1 tập mới)',
      `Thêm vào series: ${seriesById($('#mSeries').value)?.name || ''}`,
      `Tiêu đề: ${t || '(chưa nhập)'}`, `Câu mở đầu: ${$('#mHook').value.trim() || '(chưa nhập)'}`,
      `Ý chính: ${$('#mIdeas').value.trim().split('\n').filter(Boolean).join(' | ') || '(chưa nhập)'}`);
    label = t ? `Nhập thủ công — ${t}` : 'Nhập thủ công';
  } else if (tab === 'series' && sdData) {
    lines.push(`Đang xem series: ${sdData.name} — ${sdData.description || ''}`);
    label = `Series — ${sdData.name}`;
  }
  const seriesId = state.mode === 'manual' && tab === 'create' ? $('#mSeries').value : (proj?.series_id || s?.id || null);
  const episodeId = tab === 'create' && !$('#studio').classList.contains('hidden') && state.epId ? state.epId : null;
  return {text: lines.join('\n').slice(0, 3000), projectId: proj?.id || null, hasVideo: !!proj?.video_path, label, seriesId, episodeId,
    html: `<span class="ctx-label">Đang xem: <b>${esc(label)}</b></span>`};
}

const chatBusy = () => state.chat.some(m => m.status === 'pending');

function fmtWhen(ts) {
  if (!ts) return '';
  const d = new Date(ts * 1000), now = new Date();
  const hm = d.toLocaleTimeString('vi-VN', {hour: '2-digit', minute: '2-digit'});
  const day = x => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
  const diff = Math.round((day(now) - day(d)) / 864e5);
  if (diff === 0) return 'hôm nay ' + hm;
  if (diff === 1) return 'hôm qua ' + hm;
  return d.toLocaleDateString('vi-VN', {day: '2-digit', month: '2-digit'}) + ' ' + hm;
}
const thinkSecs = m => Math.max(0, Math.round(Date.now() / 1000 -
  ((m.mode === 'agent' ? m.created_at : m.updated_at) || m.created_at || Date.now() / 1000)));
const fmtSecs = n => n < 60 ? `${n} giây` : `${Math.floor(n / 60)} phút ${String(n % 60).padStart(2, '0')} giây`;

function agentLog(m, limit) {
  const ev = (m.events || []).slice(-limit);
  return ev.length ? `<ol class="agent-log">${ev.map(e => `<li class="${esc(e.kind)}">${esc(e.text)}</li>`).join('')}</ol>` : '';
}
function agentCard(m, mi) {
  const a = m.agent || {}, d = a.diff || {};
  const files = [...(d.changed || []).map(f => ['sửa', f, '']), ...(d.added || []).map(f => ['thêm', f, 'tag-add']),
    ...(d.deleted || []).map(f => ['xoá', f, 'tag-del'])];
  const onlyFront = files.length && files.every(([, f]) => f.startsWith('frontend/'));
  const btns = [];
  if (files.length && !a.rolled_back) {
    if (a.needs_restart) btns.push(`<button class="btn sm primary" data-restart="1">Khởi động lại server</button>`);
    else if (onlyFront) btns.push(`<button class="btn sm primary" data-reload="1">Tải lại trang</button>`);
    if (a.run_id) btns.push(`<button class="btn sm" data-rollback="${mi}">Hoàn tác lần này</button>`);
  }
  const head = !files.length ? 'Không sửa file mã nguồn nào'
    : a.rolled_back ? `Đã hoàn tác ${files.length} file` : `Đã đổi ${files.length} file mã nguồn`;
  return `<div class="prop ${a.rolled_back ? '' : files.length ? 'used' : ''}">
    <h4>${head}</h4>
    ${files.length ? `<ul class="agent-files">${files.slice(0, 30).map(([k, f, c]) => `<li class="${c}">${k}: ${esc(f)}</li>`).join('')}${files.length > 30 ? `<li>… và ${files.length - 30} file nữa</li>` : ''}</ul>` : ''}
    ${(a.diff_outside || []).length ? `<p class="sv-meta">${a.diff_outside.length} file khác (${esc(a.diff_outside.slice(0, 4).join(', '))}${a.diff_outside.length > 4 ? '…' : ''}) bị sửa từ nơi khác trong lúc agent chạy — không phải agent sửa, không tính và không hoàn tác.</p>` : ''}
    ${(m.events || []).length ? `<details><summary>Xem nhật ký (${m.events.length} bước)</summary>${agentLog(m, 80)}</details>` : ''}
    ${btns.length ? `<div class="prop-actions">${btns.join('')}</div>` : ''}
    ${a.rolled_back ? '<p class="sv-meta">Mã nguồn đã về như trước lượt này. Khởi động lại server nếu có file .py.</p>' : ''}
  </div>`;
}

function renderChat() {
  if (state.chatView === 'history') return renderHistory();
  const log = $('#chatLog');
  $('#chatForm').classList.remove('hidden');
  $('#chatHistoryBtn').textContent = 'Lịch sử';
  $('#chatReset').classList.toggle('hidden', !state.chat.length);
  $('#chatSend').disabled = chatBusy();
  if (!state.chat.length && !state.chatError) {
    log.innerHTML = '';
    log.appendChild(chatEmptyEl);
    return;
  }
  const lastIdx = state.chat.length - 1;
  log.innerHTML = state.chat.map((m, mi) => {
    if (m.role === 'user') return `<div class="msg user">${esc(m.content)}</div>`;
    if (m.mode === 'agent' && m.status === 'pending') return `<div class="msg ai agent-msg"><span class="who agent">AI</span>
      <div class="agent-run"><span class="thinking"><i></i><i></i><i></i><span>Đang làm — <span class="think-sec">${fmtSecs(thinkSecs(m))}</span></span></span>
        <button class="btn sm" data-stop="${m.id || ''}" ${m.id ? '' : 'disabled'}>Dừng</button></div>
      ${agentLog(m, 14)}
      <span class="think-note">Đóng bảng hay tải lại trang, kể cả khởi động lại server, agent vẫn chạy tiếp.</span></div>`;
    if (m.mode === 'agent' && m.status === 'error') return `<div class="msg err agent-msg"><span class="who agent">AI</span>${esc(m.error || 'AI dừng giữa chừng.')}
      ${mi === lastIdx ? '<br><button class="btn sm retry" id="chatRetry">Thử lại</button>' : ''}${agentCard(m, mi)}</div>`;
    if (m.mode === 'agent') return `<div class="msg ai"><span class="who agent">AI${m.agent?.turns ? ` · ${m.agent.turns} bước` : ''}</span>${esc(m.content)}<div class="props">${agentCard(m, mi)}</div></div>`;
    if (m.status === 'pending') return `<div class="msg ai"><span class="thinking"><i></i><i></i><i></i><span>AI đang nghĩ — <span class="think-sec">${thinkSecs(m)}</span> giây (thường 5–30 giây)</span></span><span class="think-note">Tải lại trang hay đóng bảng này vẫn không mất câu trả lời.</span></div>`;
    if (m.status === 'error') return `<div class="msg err">${esc(m.error || 'AI chưa trả lời được lượt này.')}
      ${mi === lastIdx ? '<br><button class="btn sm retry" id="chatRetry">Thử lại</button>' : ''}</div>`;
    const props = (m.proposals || []).map((pr, pi) => `<div class="prop ${pr.used ? 'used' : ''}">
        <h4>${esc(pr.title)}</h4>
        ${pr.hook ? `<p class="ph">Mở đầu: “${esc(pr.hook)}”</p>` : ''}
        ${pr.ideas?.length ? `<ol>${pr.ideas.map(x => `<li>${esc(x)}</li>`).join('')}</ol>` : ''}
        <div class="prop-actions">
          <button class="btn sm primary" data-use="${mi}:${pi}">${pr.used ? 'Dùng lại ý này' : 'Dùng ý này'}</button>
          <button class="btn sm" data-tweak="${mi}:${pi}">Nhờ sửa</button>
          ${pr.used ? '<span class="used-note">Đã điền vào Nhập thủ công</span>' : ''}
        </div></div>`).join('');
    const fixes = m.visual_fixes?.length ? `<div class="prop vfix ${m.fixes_applied ? 'used' : ''}">
        <h4>Hình vẽ mới cho ${m.visual_fixes.length} cảnh</h4>
        <ol class="vfix-list">${m.visual_fixes.map(f => `<li value="${f.scene}"><b>Cảnh ${f.scene}</b>
          ${f.problem ? `<span class="vf-problem">Đang sai: ${esc(f.problem)}</span>` : ''}
          <span class="vf-new">${esc(f.visual)}</span></li>`).join('')}</ol>
        <div class="prop-actions">
          <button class="btn sm primary" data-fix="${mi}">${m.fixes_applied ? 'Áp dụng lại' : 'Áp dụng vào kịch bản'}</button>
          <button class="btn sm" data-fixtweak="${mi}">Nhờ sửa</button>
          ${m.fixes_applied ? '<span class="used-note">Đã lưu — bấm Làm lại video để dựng lại</span>' : ''}
        </div></div>` : '';
    const su = m.script_update;
    const script = su ? `<div class="prop ${m.script_applied ? 'used' : ''}">
        <h4>Kịch bản mới: ${su.scenes.length} cảnh</h4>
        <p class="sv-meta">${su.word_count} từ · đọc khoảng ${su.est_seconds} giây · định dạng ${esc(fmtLabel(su.format))}</p>
        <details ${mi === state.chat.length - 1 && !m.script_applied ? 'open' : ''}><summary>Xem ${su.scenes.length} cảnh</summary>
        <ol class="su-list">${su.scenes.map((x, i) => `<li><b>Cảnh ${i + 1} — ${esc(x.title)}</b>${esc(x.text)}
          ${x.visual ? `<span class="vf-problem">Hình: ${esc(x.visual)}</span>` : ''}</li>`).join('')}</ol></details>
        <div class="prop-actions">
          <button class="btn sm primary" data-script="${mi}">${m.script_applied ? 'Áp dụng lại' : 'Áp dụng cho video này'}</button>
          <button class="btn sm" data-scripttweak="${mi}">Nhờ sửa</button>
          ${m.script_applied ? '<span class="used-note">Đã lưu — bấm Tạo lại video để dựng</span>' : ''}
        </div></div>` : '';
    const sf = m.series_format;
    const sfmt = sf ? `<div class="prop ${m.series_format_applied ? 'used' : ''}">
        <h4>Định dạng mới cho series “${esc(sf.series_name)}”</h4>
        <p class="sv-meta">${esc(fmtLabel(sf.format))} — áp cho các video sau này của series; video đã dựng không đổi.</p>
        <div class="prop-actions">
          <button class="btn sm primary" data-sfmt="${mi}">${m.series_format_applied ? 'Áp dụng lại' : 'Áp dụng cho series'}</button>
          ${m.series_format_applied ? '<span class="used-note">Đã đổi định dạng series</span>' : ''}
        </div></div>` : '';
    const saw = m.saw_images ? `<span class="who">AI · đã xem ${m.saw_images} khung hình</span>` : '<span class="who">AI</span>';
    const cards = props + fixes + script + sfmt;
    return `<div class="msg ai">${saw}${esc(m.content)}${cards ? `<div class="props">${cards}</div>` : ''}</div>`;
  }).join('') +
    (state.chatError ? `<div class="msg err">${esc(state.chatError)}</div>` : '');
  const last = log.lastElementChild;
  log.scrollTop = last && last.classList.contains('ai') && !chatBusy() && !last.querySelector('.thinking')
    ? last.offsetTop - 12 : log.scrollHeight;
  $$('[data-use]').forEach(b => b.addEventListener('click', () => useProposal(...b.dataset.use.split(':').map(Number))));
  $$('[data-tweak]').forEach(b => b.addEventListener('click', () => {
    const [mi, pi] = b.dataset.tweak.split(':').map(Number);
    const t = $('#chatText');
    t.value = `Sửa đề xuất “${state.chat[mi].proposals[pi].title}”: `;
    t.focus(); autoGrow();
  }));
  $$('[data-fix]').forEach(b => b.addEventListener('click', () => applyFixes(Number(b.dataset.fix), b)));
  $$('[data-script]').forEach(b => b.addEventListener('click', () => applyScript(Number(b.dataset.script), b)));
  $$('[data-sfmt]').forEach(b => b.addEventListener('click', () => applySeriesFormat(Number(b.dataset.sfmt), b)));
  $$('[data-scripttweak]').forEach(b => b.addEventListener('click', () => {
    const t = $('#chatText');
    t.value = 'Sửa kịch bản vừa viết: ';
    t.focus(); autoGrow();
  }));
  $$('[data-fixtweak]').forEach(b => b.addEventListener('click', () => {
    const t = $('#chatText');
    t.value = 'Sửa hình cảnh ';
    t.focus(); autoGrow();
  }));
  $$('[data-stop]').forEach(b => b.addEventListener('click', () => stopAgent(+b.dataset.stop, b)));
  $$('[data-rollback]').forEach(b => b.addEventListener('click', () => confirmClick(b, 'Bấm lần nữa để hoàn tác', () => rollbackAgent(+b.dataset.rollback, b))));
  $$('[data-restart]').forEach(b => b.addEventListener('click', () => restartServer(b)));
  $$('[data-reload]').forEach(b => b.addEventListener('click', () => location.reload()));
  const retry = $('#chatRetry');
  if (retry) retry.addEventListener('click', retryChat);
}
const chatEmptyEl = $('#chatEmpty');

// Đồng hồ "AI đang nghĩ — n giây": chỉ cập nhật con số, không vẽ lại cả khung
setInterval(() => {
  const el = $('.think-sec'), m = state.chat.find(x => x.status === 'pending');
  if (el && m) el.textContent = m.mode === 'agent' ? fmtSecs(thinkSecs(m)) : thinkSecs(m);
}, 1000);

function chatErrText(e) {
  return (e.status === 405 || e.status === 404) && !state.chatId
    ? 'Server đang chạy bản cũ. Tắt cửa sổ ./start.sh (Ctrl+C), chạy lại ./start.sh rồi gửi lại.'
    : 'Chưa hỏi được AI: ' + e.message;
}

function setChat(c) {
  state.chatId = c.id; lsSet(CHAT_ID_KEY, c.id);
  const before = state.chat.filter(m => m.status === 'pending').map(m => m.id);
  state.chat = c.messages || [];
  // Câu trả lời về khi bảng AI đang đóng → báo nhẹ
  const arrived = state.chat.filter(m => before.includes(m.id) && m.status !== 'pending');
  // AI vừa làm xong → tải lại dàn ý / kết quả của tập đang mở để thấy ngay bản đã sửa
  if (arrived.some(m => m.status === 'done') && activeTab() === 'create' && state.epId) {
    if (state.mode === 'suggest') startAiOutline(false);
    const p = projectForEp(state.epId);
    if (p?.video_path && !state.runningPid) showResult(p.id, true);
  }
  if (arrived.length && !drawerOpen()) toast(arrived[0].status === 'done' ? 'AI đã trả lời — bấm Hỏi AI để xem' : 'AI chưa trả lời được — mở Hỏi AI để thử lại');
  if (c.pending) pollChat(); else stopChatPoll();
}

let chatPollTimer = null;
function stopChatPoll() { clearTimeout(chatPollTimer); chatPollTimer = null; }
function pollChat() {
  if (chatPollTimer) return;
  chatPollTimer = setTimeout(async () => {
    chatPollTimer = null;
    const id = state.chatId;
    if (!id) return;
    try {
      const c = await api('/api/chats/' + id);
      if (id !== state.chatId) return;
      const sig = x => x.map(m => m.id + ':' + m.status + ':' + (m.events?.at(-1)?.t || 0)).join(',');
      const before = sig(state.chat);
      setChat(c);
      // Chỉ vẽ lại khi có thay đổi — để người dùng cuộn lên đọc trong lúc chờ không bị kéo xuống
      if (state.chatView === 'chat' && sig(state.chat) !== before) renderChat();
    } catch (e) {
      if (e.status === 404) { newChat(); return; }
      pollChat();  // mạng chập chờn / server đang khởi động lại → thử lại nhịp sau
    }
  }, 1500);
}

async function loadChat(id) {
  try {
    const c = await api('/api/chats/' + id);
    stopChatPoll();
    state.chatError = null;
    setChat(c);
  } catch (e) {
    if (e.status === 404) { state.chatId = null; lsSet(CHAT_ID_KEY, null); state.chat = []; }
  }
  renderChat();
}

async function initChat() {
  // Chuyển hội thoại cũ trong localStorage (bản trước) lên server một lần
  let old = [];
  try { old = JSON.parse(lsGet(CHAT_KEY) || '[]'); } catch { old = []; }
  if (Array.isArray(old) && old.length) {
    try {
      const c = await post('/api/chats', {messages: old});
      lsSet(CHAT_KEY, null);
      if (!state.chatId) { setChat(c); renderChat(); return; }
    } catch { /* server cũ — để lần sau */ }
  }
  if (state.chatId) await loadChat(state.chatId);
}

async function sendChat(text) {
  text = text.trim();
  if (!text || chatBusy() || state.chatSending) return;
  state.chatSending = true;
  state.chatView = 'chat'; state.chatError = null;
  const ctx = aiContext();
  setCtx(ctx);
  // Hiện ngay câu hỏi + "đang nghĩ" trong lúc chờ server nhận
  const now = Date.now() / 1000;
  const draft = state.chat.filter(m => !(m.role === 'assistant' && m.status === 'error'));
  state.chat = [...draft, {role: 'user', content: text, status: 'done'},
    {role: 'assistant', status: 'pending', mode: 'agent', created_at: now, updated_at: now, events: []}];
  $('#chatText').value = ''; autoGrow();
  renderChat();
  const body = {content: text, context: ctx.text, context_label: ctx.label,
    project_id: ctx.projectId, series_id: ctx.seriesId, episode_id: ctx.episodeId, mode: 'agent',
    provider: $('#chatProvider')?.value || undefined,
    model: $('#chatModel').value || undefined};
  const fresh = async () => { const c = await post('/api/chats', {context_label: ctx.label}); state.chatId = c.id; lsSet(CHAT_ID_KEY, c.id); };
  try {
    if (!state.chatId) await fresh();
    let c;
    try { c = await post(`/api/chats/${state.chatId}/messages`, body); }
    catch (e) {
      if (e.status !== 404) throw e;
      await fresh();  // cuộc đang mở đã bị xoá (ở tab khác) → mở cuộc mới, gửi lại
      c = await post(`/api/chats/${state.chatId}/messages`, body);
    }
    setChat(c);
  } catch (e) {
    state.chat = draft;
    state.chatError = chatErrText(e);
    $('#chatText').value = text; autoGrow();
  }
  state.chatSending = false;
  renderChat();
}

async function stopAgent(mid, btn) {
  if (!mid || !state.chatId) return;
  btn.disabled = true;
  try { await post(`/api/chats/${state.chatId}/messages/${mid}/stop`, {}); toast('Đã dừng agent'); }
  catch (e) { btn.disabled = false; toast('Chưa dừng được: ' + e.message); }
}

async function rollbackAgent(mi, btn) {
  const m = state.chat[mi];
  if (!m?.id) return;
  btn.disabled = true;
  try {
    const r = await post(`/api/chats/${state.chatId}/messages/${m.id}/rollback`, {});
    m.agent = {...(m.agent || {}), rolled_back: true};
    renderChat();
    toast(`Đã hoàn tác ${r.restored.length} file` + (r.needs_restart ? ' — đang khởi động lại server…' : ' — tải lại trang để thấy bản cũ'));
    if (r.needs_restart) restartServer(null);
  } catch (e) { btn.disabled = false; toast('Chưa hoàn tác được: ' + e.message); }
}

// Khởi động lại server tại chỗ rồi tự tải lại trang khi server mới đã lên
async function restartServer(btn, force) {
  if (btn) btn.disabled = true;
  let before = null;
  try { before = (await api('/api/health')).server; } catch { /* bỏ qua */ }
  try { await post('/api/system/restart', force ? {force: true} : {}); }
  catch (e) {
    if (btn) btn.disabled = false;
    toast(e.message);
    return;
  }
  toast('Đang khởi động lại server…');
  for (let i = 0; i < 90; i++) {
    await new Promise(r => setTimeout(r, 1000));
    try {
      const h = await api('/api/health');
      if (h.server && h.server !== before) { location.reload(); return; }
    } catch { /* server đang khởi động */ }
  }
  toast('Server chưa lên lại sau 90 giây — xem cửa sổ Terminal chạy ./start.sh');
  if (btn) btn.disabled = false;
}

async function retryChat() {
  if (!state.chatId) return;
  try { setChat(await post(`/api/chats/${state.chatId}/retry`, {})); }
  catch (e) { toast('Chưa thử lại được: ' + e.message); }
  renderChat();
}

function newChat() {
  stopChatPoll();
  state.chatId = null; lsSet(CHAT_ID_KEY, null);
  state.chat = []; state.chatError = null; state.chatView = 'chat';
  renderChat();
  $('#chatText').focus();
}

const markMsg = (m, body) => m.id && state.chatId
  ? post(`/api/chats/${state.chatId}/messages/${m.id}`, body, 'PATCH').catch(() => {}) : Promise.resolve();

/* Lịch sử trò chuyện */
async function renderHistory() {
  const log = $('#chatLog');
  $('#chatForm').classList.add('hidden');
  $('#chatReset').classList.add('hidden');
  $('#chatHistoryBtn').textContent = 'Quay lại';
  log.innerHTML = '<p class="muted hist-note">Đang tải lịch sử…</p>';
  let list;
  try { list = await api('/api/chats'); }
  catch (e) { log.innerHTML = `<p class="msg err">Chưa tải được lịch sử: ${esc(e.message)}</p>`; return; }
  if (state.chatView !== 'history') return;
  log.innerHTML = `<div class="hist">
    <div class="hist-head"><h3>Lịch sử trò chuyện</h3>
      <button class="btn sm primary" id="histNew">Trò chuyện mới</button></div>
    ${list.length ? `<ul class="hist-list">${list.map(c => `<li class="${c.id === state.chatId ? 'on' : ''}">
      <button class="hist-open" data-chat="${esc(c.id)}">
        <span class="hist-title">${esc(c.title || 'Trò chuyện')}</span>
        <span class="hist-meta">${esc(fmtWhen(c.updated_at))} · ${c.turns} câu hỏi${c.context_label ? ' · ' + esc(c.context_label) : ''}${c.pending ? ' · <b>AI đang trả lời</b>' : ''}${c.id === state.chatId ? ' · đang mở' : ''}</span>
      </button>
      <button class="btn sm hist-del" data-del="${esc(c.id)}" ${c.pending ? 'disabled' : ''} aria-label="Xoá cuộc trò chuyện ${esc(c.title || '')}">Xoá</button>
    </li>`).join('')}</ul>` : '<p class="muted hist-note">Chưa có cuộc trò chuyện nào.</p>'}
  </div>`;
  $('#histNew').addEventListener('click', newChat);
  $$('[data-chat]').forEach(b => b.addEventListener('click', () => { state.chatView = 'chat'; loadChat(b.dataset.chat); }));
  $$('[data-del]').forEach(b => b.addEventListener('click', () => confirmClick(b, 'Xoá hẳn?', async () => {
    try {
      await api('/api/chats/' + b.dataset.del, {method: 'DELETE'});
      if (b.dataset.del === state.chatId) { stopChatPoll(); state.chatId = null; lsSet(CHAT_ID_KEY, null); state.chat = []; }
      renderHistory();
    } catch (e) { toast('Chưa xoá được: ' + e.message); }
  })));
}

async function applyScript(mi, btn) {
  const m = state.chat[mi], su = m?.script_update;
  if (!m?.project_id || !su) return;
  btn.disabled = true;
  try {
    const r = await post(`/api/projects/${m.project_id}/script`, {scenes: su.scenes, format: su.format}, 'PUT');
    m.script_applied = true;
    markMsg(m, {script_applied: true});
    renderChat();
    await refreshProjects();
    const proj = state.projects.find(p => p.id === m.project_id);
    if (proj && proj.episode_id === state.epId) {
      initStudioFmt(proj);
      if (state.currentProject === m.project_id) showResult(m.project_id, true);
    }
    toast(`Đã lưu kịch bản ${r.format.scenes} cảnh, ${r.word_count} từ (~${r.est_seconds} giây) — bấm Tạo lại video để dựng`);
  } catch (e) {
    btn.disabled = false;
    toast('Chưa lưu được kịch bản: ' + e.message);
  }
}

async function applySeriesFormat(mi, btn) {
  const m = state.chat[mi], sf = m?.series_format;
  if (!sf) return;
  btn.disabled = true;
  try {
    await post(`/api/series/${sf.series_id}`, {format: sf.format}, 'PUT');
    m.series_format_applied = true;
    markMsg(m, {series_format_applied: true});
    renderChat();
    await refreshAll();
    toast(`Series “${sf.series_name}” giờ mặc định ${fmtLabel(sf.format)}`);
  } catch (e) {
    btn.disabled = false;
    toast('Chưa đổi được định dạng: ' + e.message);
  }
}

async function applyFixes(mi, btn) {
  const m = state.chat[mi];
  if (!m?.project_id || !m.visual_fixes?.length) return;
  btn.disabled = true;
  try {
    const r = await post(`/api/projects/${m.project_id}/visuals`,
      {visuals: m.visual_fixes.map(({scene, visual}) => ({scene, visual}))}, 'PUT');
    m.fixes_applied = true;
    markMsg(m, {fixes_applied: true});
    renderChat();
    if (state.currentProject === m.project_id) showResult(m.project_id, true);
    toast(r.renderer === 'museai'
      ? `Đã lưu hình vẽ mới cho cảnh ${r.scenes.join(', ')} — bấm Làm lại video để MuseAI dựng lại`
      : `Đã lưu hình vẽ cho cảnh ${r.scenes.join(', ')}. Máy vẽ tại máy chưa đọc mô tả hình — chọn MuseAI trong Cài đặt để vẽ theo mô tả`);
  } catch (e) {
    btn.disabled = false;
    toast('Chưa lưu được: ' + e.message);
  }
}

function useProposal(mi, pi) {
  const m = state.chat[mi], pr = m.proposals[pi];
  closeDrawer();
  showTab('create');
  if (state.mode !== 'manual') setMode('manual');
  setStage('content');
  $('#mTitle').value = pr.title;
  $('#mHook').value = pr.hook || '';
  $('#mIdeas').value = (pr.ideas || []).join('\n');
  $('#mTitle').dispatchEvent(new Event('input'));
  state.chat.forEach(x => (x.proposals || []).forEach(y => { y.used = false; }));
  pr.used = true;
  markMsg(m, {used_proposal: pi});
  const blk = $('#manualBlock');
  setTimeout(() => {
    blk.scrollIntoView({behavior: 'smooth', block: 'start'});
    blk.classList.remove('flash'); void blk.offsetWidth; blk.classList.add('flash');
  }, 50);
  toast('Đã điền “' + pr.title + '” — chọn series và phong cách rồi bấm Tạo video');
}

function autoGrow() {
  const t = $('#chatText');
  t.style.height = 'auto';
  t.style.height = Math.min(t.scrollHeight + 2, Math.round(window.innerHeight * 0.45)) + 'px';
  // Đếm ký tự khi tin dài (dán cả kịch bản): giới hạn = maxlength của ô nhập
  const c = $('#chatCount'), n = t.value.length, max = +t.maxLength || 60000;
  if (c) {
    c.hidden = n < 2000;
    c.textContent = n.toLocaleString('vi-VN') + ' / ' + max.toLocaleString('vi-VN') + ' ký tự';
    c.classList.toggle('warn', n >= max);
  }
}

$('#chatForm').addEventListener('submit', e => { e.preventDefault(); sendChat($('#chatText').value); });
$('#chatText').addEventListener('input', autoGrow);
$('#chatText').addEventListener('keydown', e => {
  if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); sendChat(e.target.value); }
});
$$('.starter').forEach(b => b.addEventListener('click', () => sendChat(b.textContent)));
$('#chatReset').addEventListener('click', newChat);
$('#chatHistoryBtn').addEventListener('click', () => {
  state.chatView = state.chatView === 'history' ? 'chat' : 'history';
  renderChat();
});
initChat();

/* ---------- Cài đặt & AI Providers ---------- */
async function loadProviders() {
  try {
    state.providers = await api('/api/providers');
    const p = state.providers;
    const badge = $('#aiProvBadge');
    if (badge) badge.textContent = p.default_provider === 'agy' ? 'AGY' : 'CLAUDE';
    const dl = $('#agyModelList');
    if (dl) dl.innerHTML = (p.agy?.models || []).map(m => `<option value="${esc(m.value)}">${esc(m.label)}</option>`).join('');
    const txt = $('#agyStatusText');
    if (txt) {
      txt.textContent = p.agy?.installed
        ? `Đã cài đặt tại ${p.agy.path}${p.agy.models?.length ? ` · ${p.agy.models.length} model sẵn có` : ''}.`
        : 'Chưa tìm thấy lệnh agy trên máy. Cài Antigravity CLI hoặc đặt biến VIDEO_TOOL_AGY_BIN.';
    }
    syncChatModelOptions(true);
    syncHealthBadge();
    if (state.stage) updateStages();
  } catch { /* bỏ qua nếu offline */ }
}

function syncHealthBadge() {
  const hEl = $('#health'), hTxt = $('#healthText');
  if (!hEl || !hTxt || !state.providers) return;
  const p = state.providers, def = p.default_provider || 'claude';
  const ok = !!p[def]?.installed;
  hEl.classList.remove('ok', 'warn', 'bad');
  if (ok) {
    hEl.classList.add('ok');
    hTxt.textContent = `Sẵn sàng · ${def.toUpperCase()}`;
    hEl.onclick = null;
  } else {
    hEl.classList.add('warn');
    hTxt.textContent = `Thiếu CLI ${def} — mở Cài đặt`;
    hEl.onclick = () => showTab('settings');
  }
}

async function checkAgyStatus() {
  const btn = $('#agyCheckBtn'), out = $('#agyUsageOut'), txt = $('#agyStatusText');
  if (!btn) return;
  btn.disabled = true; btn.textContent = 'Đang kiểm tra…';
  try {
    const r = await api('/api/providers/agy/status');
    if (!r.installed) {
      txt.textContent = r.error || 'Chưa tìm thấy lệnh agy trên máy.';
      out.classList.add('hidden');
    } else {
      const mCount = (r.models || []).length;
      txt.textContent = `Đã cài tại ${r.path}` + (mCount ? ` · ${mCount} model` : '') + (r.error ? ` · Lưu ý: ${r.error}` : '');
      const dl = $('#agyModelList');
      if (dl && mCount) dl.innerHTML = r.models.map(m => `<option value="${esc(m.value)}">${esc(m.label)}</option>`).join('');
      if (state.providers?.agy) state.providers.agy.models = r.models || [];
      syncChatModelOptions(true);
      const lines = [r.usage_text, mCount ? 'Models:\n' + r.models.map(m => '  ' + m.label).join('\n') : ''].filter(Boolean).join('\n\n');
      if (lines) { out.textContent = lines; out.classList.remove('hidden'); }
      else out.classList.add('hidden');
    }
  } catch (e) {
    txt.textContent = 'Lỗi kiểm tra agy: ' + e.message;
  }
  btn.disabled = false; btn.textContent = 'Kiểm tra agy & quota';
}
$('#agyCheckBtn')?.addEventListener('click', checkAgyStatus);

async function loadSettings() {
  const s = await api('/api/settings');
  if ($('#setAiProvider')) $('#setAiProvider').value = s.ai_provider || 'claude';
  if ($('#setAgyModel')) $('#setAgyModel').value = s.agy_model || '';
  $('#setVoice').value = s.voice_provider || 'edge_tts_draft';
  $('#setRenderer').value = s.renderer || 'local';
  $('#setMuseUrl').value = s.museai_url || '';
  $('#setAutoPub').checked = s.auto_publish === '1';
  loadProviders();
  loadProfiles();
  $('#setMusicLib').dataset.loaded = '1';
  renderMusicLib($('#setMusicLib'));
}

/* Tài khoản Claude: admin chọn MỘT tài khoản cho cả tool (lưu bằng nút Lưu cài đặt) */
const PLAN_LABEL = {max: 'gói Max', pro: 'gói Pro', team: 'gói Team', enterprise: 'gói Enterprise'};
function cpStatusText(st) {
  if (!st) return {t: 'Đang kiểm tra đăng nhập…', bad: false};
  if (st.error) return {t: st.error, bad: true};
  if (!st.logged_in) return {t: 'Chưa đăng nhập', bad: true};
  const exp = st.expires ? new Date(st.expires) : null;
  const left = exp ? Math.round((exp - Date.now()) / 864e5) : null;
  const parts = [st.email, PLAN_LABEL[st.plan] || st.plan];
  if (left !== null) parts.push(left < 0 ? 'phiên đăng nhập đã hết hạn' : `phiên còn ${left} ngày`);
  return {t: parts.filter(Boolean).join(' · '), bad: left !== null && left < 0};
}
function renderProfiles() {
  const cp = state.cp, st = state.cpStatus || {};
  const pick = state.cpPick || cp.active;
  $('#cpList').innerHTML = cp.profiles.map(p => {
    const s = cpStatusText(st[p.id]);
    return `<label class="cp-row ${p.id === pick ? 'sel' : ''}">
      <input type="radio" name="cpActive" value="${esc(p.id)}" ${p.id === pick ? 'checked' : ''}>
      <span class="cp-info">
        <span class="cp-name">${esc(p.name)}${p.id === cp.active ? '<span class="cp-using">Đang dùng</span>' : ''}</span>
        <span class="cp-path">${esc(p.path)}</span>
        <span class="cp-status ${s.bad ? 'bad' : ''}">${esc(s.t)}</span>
      </span>
    </label>`;
  }).join('');
  $$('#cpList input').forEach(r => r.addEventListener('change', () => {
    state.cpPick = r.value;
    renderProfiles();
    const p = cp.profiles.find(x => x.id === r.value);
    $('#setMsg').textContent = r.value === cp.active ? ''
      : `Bấm "Lưu cài đặt" để cả tool chuyển sang ${p.name}.`;
  }));
}
async function loadProfiles() {
  try {
    state.cp = await api('/api/claude/profiles');
    state.cpPick = null;
    renderProfiles();
    checkProfiles();
  } catch (e) { $('#cpList').innerHTML = `<p class="hint">Lỗi: ${esc(e.message)}</p>`; }
}
async function checkProfiles() {
  const btn = $('#cpStatusBtn');
  btn.disabled = true; btn.textContent = 'Đang kiểm tra…';
  try {
    const r = await api('/api/claude/profiles/status');
    state.cpStatus = Object.fromEntries(r.status.map(x => [x.id, x]));
    renderProfiles();
  } catch (e) { $('#setMsg').textContent = 'Lỗi kiểm tra: ' + e.message; }
  btn.disabled = false; btn.textContent = 'Kiểm tra đăng nhập';
}
async function cpReplace(next, msg) {
  const pick = state.cpPick;
  state.cp = next;
  state.cpPick = pick && next.profiles.some(p => p.id === pick) ? pick : null;
  renderProfiles(); checkProfiles();
  $('#setMsg').textContent = msg;
}
$('#cpStatusBtn').addEventListener('click', checkProfiles);
$('#cpRescan').addEventListener('click', async () => {
  try {
    const before = state.cp.profiles.length;
    const next = await post('/api/claude/profiles/rescan', {});
    const n = next.profiles.length - before;
    cpReplace(next, n ? `Tìm thấy thêm ${n} tài khoản.` : 'Không có tài khoản mới trên máy.');
  } catch (e) { $('#setMsg').textContent = 'Lỗi: ' + e.message; }
});
$('#cpAddForm').addEventListener('submit', async e => {
  e.preventDefault();
  const path = $('#cpAddPath').value.trim();
  if (!path) return;
  try {
    const next = await post('/api/claude/profiles', {config_dir: path});
    $('#cpAddPath').value = '';
    cpReplace(next, 'Đã thêm vào danh sách — chọn rồi bấm Lưu cài đặt nếu muốn dùng tài khoản này.');
  } catch (err) { $('#setMsg').textContent = 'Lỗi: ' + err.message; }
});
$$('[data-pubopen]').forEach(b => b.addEventListener('click', async () => {
  try {
    const r = await post('/api/publish/open', {platform: b.dataset.pubopen});
    toast(`Đã mở ${r.platform} trên Chrome riêng của tool — đăng nhập ở đó`);
  } catch (e) { toast('Lỗi: ' + e.message); }
}));
$('#openMuse').addEventListener('click', async () => {
  try { await post('/api/museai/open'); toast('Đã mở MuseAI trên Chrome riêng — đăng nhập ở đó'); }
  catch (e) { toast('Lỗi: ' + e.message); }
});
$('#saveSettings').addEventListener('click', async () => {
  try {
    await post('/api/settings', {
      ai_provider: $('#setAiProvider')?.value || 'claude',
      agy_model: $('#setAgyModel')?.value.trim() || '',
      voice_provider: $('#setVoice').value,
      renderer: $('#setRenderer').value, museai_url: $('#setMuseUrl').value.trim(),
      auto_publish: $('#setAutoPub').checked ? '1' : '0'}, 'PUT');
    await Promise.all([loadProviders(), loadBuildOpts()]);
    let msg = 'Đã lưu.';
    if (state.cp && state.cpPick && state.cpPick !== state.cp.active) {
      state.cp = await post('/api/claude/profiles/active', {id: state.cpPick}, 'PUT');
      state.cpPick = null; renderProfiles();
      msg = 'Đã lưu. Cả tool giờ dùng ' + state.cp.profiles.find(p => p.id === state.cp.active).name + '.';
    }
    $('#setMsg').textContent = msg;
    toast('Đã lưu cài đặt');
  } catch (e) { $('#setMsg').textContent = 'Lỗi: ' + e.message; }
});

/* ---------- Khởi động ---------- */
async function init() {
  api('/api/health').then(h => {
    $('#health').classList.add('ok');
    $('#healthText').textContent = 'Máy chạy tốt · v' + h.version;
    if (parseFloat(h.version) < 0.6) $('#healthText').textContent = 'Server bản cũ — chạy lại ./start.sh';
  }).catch(() => {
    $('#health').classList.add('bad');
    $('#healthText').textContent = 'Không nối được backend';
  });
  try {
    await refreshAll();
  } catch (e) {
    $('#sugTitle').textContent = e.status === 404 || e.status === 405
      ? 'Server đang chạy bản cũ — tắt ./start.sh (Ctrl+C) rồi chạy lại' : 'Chưa tải được dữ liệu';
    $('#sugReasons').innerHTML = `<li>${esc(e.message)}</li>`;
    $('#whyBox').open = true;
    return;
  }
  selectTemplate(curSeries()?.template_id || 't1');
  await loadProviders();
  applyRoute();
  resumeRunningJob();
}
init();


// Thẻ giọng đọc [nghỉ 1s] [cười] [hắng giọng] [thở dài] hiện thành nhãn nhỏ, không lẫn với chữ đọc
const TAG_RE = /\[\s*(?:nghỉ|nghi|pause)[^\]]*\]|\[\s*(?:cười|hắng giọng|thở dài|lấy hơi)\s*\]/gi;
const tagHtml = t => esc(t).replace(TAG_RE, m => `<span class="vtag">${m.replace(/^\[\s*|\s*\]$/g, '')}</span>`);

/* ---------- Nghe mẫu giọng đọc theo dàn ý (giọng + tốc độ đang chọn ở "Cấu hình dựng") ---------- */
var LISTEN_BTN = ' <button class="btn sm say" type="button" data-say-btn title="Nghe cảnh này bằng giọng đang chọn">Nghe</button>';
const voiceAudio = {el: null, btn: null, token: 0};
// Dòng trạng thái ngay dưới cảnh đang đọc: biết đang tạo giọng, đang đọc, hay đã xong / lỗi
function sayStatus(li, text, kind) {
  $$('#sugOutline .say-status').forEach(n => { if (n.parentNode !== li) n.remove(); });
  $$('#sugOutline li.reading').forEach(n => { if (n !== li) n.classList.remove('reading'); });
  let n = li && li.querySelector('.say-status');
  if (!text) { n && n.remove(); li && li.classList.remove('reading'); return; }
  if (!n) { n = document.createElement('p'); n.setAttribute('role', 'status'); li.appendChild(n); }
  n.className = 'say-status ' + (kind || ''); n.textContent = text;
  li.classList.toggle('reading', kind === 'play');
  if (kind === 'wait') n.scrollIntoView({block: 'nearest', behavior: 'smooth'});
}
function stopVoice() {
  voiceAudio.token++; voiceAudio.btn = null;
  if (voiceAudio.el) { voiceAudio.el.pause(); voiceAudio.el = null; }
  $$('#sugOutline [data-say-btn], #listenAll, .say-try').forEach(b => {
    if (b.dataset.l) b.textContent = b.dataset.l; b.disabled = false; b.classList.remove('loading');
  });
  $$('#sugOutline li.reading').forEach(n => n.classList.remove('reading'));
}
// Tạo giọng một đoạn → blob URL. Dùng chung cho cảnh đang đọc và cảnh kế tiếp (tạo trước).
async function fetchVoice(text, eff) {
  const r = await fetch('/api/voice/preview', {method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({text, voice: eff.voice, rate: eff.voice_rate})});
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || 'Không tạo được giọng đọc thử');
  return URL.createObjectURL(await r.blob());
}
async function playVoice(items, btn, effOver) {       // items: [{li, text}]; effOver = thử giọng khác với giọng đang chọn
  const wasMine = voiceAudio.btn === btn;
  stopVoice();
  if (wasMine) { sayStatus(items[0].li, ''); return; }   // bấm lần nữa = dừng
  const eff = effOver || state.buildEff || {};
  if (eff.voice === 'silent') { toast('Video này đang chọn “Không giọng” — chọn một giọng đọc để nghe thử'); return; }
  const tok = voiceAudio.token; voiceAudio.btn = btn;
  btn.dataset.l = btn.dataset.l || btn.textContent;
  const total = items.length, jobs = new Array(total);
  const start = i => { if (i < total && !jobs[i]) { jobs[i] = fetchVoice(items[i].text, eff); jobs[i].catch(() => {}); } return jobs[i]; };
  const dropRest = from => { for (let k = from; k < total; k++) jobs[k]?.then(u => URL.revokeObjectURL(u), () => {}); };
  start(0);
  for (let i = 0; i < total; i++) {
    const {li} = items[i], pos = total > 1 ? ` (${i + 1}/${total})` : '';
    if (tok !== voiceAudio.token) { dropRest(i); return; }
    btn.textContent = 'Đang tạo giọng…'; btn.classList.add('loading');
    sayStatus(li, 'Đang tạo giọng đọc' + pos + '… lần đầu có thể mất vài giây', 'wait');
    let url;
    try { url = await start(i); }
    catch (e) {
      if (tok === voiceAudio.token) { stopVoice(); sayStatus(li, e.message, 'err'); toast(e.message); }
      dropRest(i + 1); return;
    }
    if (tok !== voiceAudio.token) { URL.revokeObjectURL(url); dropRest(i + 1); return; }
    start(i + 1);                            // vừa đọc cảnh này vừa tạo trước cảnh kế → không bị ngắt quãng
    btn.textContent = 'Dừng'; btn.classList.remove('loading');
    sayStatus(li, 'Đang đọc' + pos + '…', 'play');
    await new Promise(res => {
      const a = new Audio(url); voiceAudio.el = a;
      a.onended = a.onerror = res; a.play().catch(res);
    });
    URL.revokeObjectURL(url);
    if (tok === voiceAudio.token) sayStatus(li, '');
  }
  if (tok === voiceAudio.token) {
    stopVoice();
    sayStatus(items[total - 1].li, 'Đã đọc xong.', 'done');
    setTimeout(() => { if (!voiceAudio.btn) sayStatus(items[total - 1].li, ''); }, 2500);
  }
}
document.addEventListener('click', e => {
  const b = e.target.closest('[data-say-btn]');
  if (b) { const li = b.closest('li'); playVoice([{li, text: li.dataset.say}], b); return; }
  const all = e.target.closest('#listenAll');
  if (all) playVoice($$('#sugOutline li').map(li => ({li, text: li.dataset.say})), all);
});
