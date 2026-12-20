const STATE = {
  virals: [],
  assets: [],
  leftTab: 'virals',
  selectedComposerIdx: 0,
  board: {
    format_name: 'Brainstorm Matrix Mix',
    product_name: 'Daily Wellness Ritual',
    niche: 'wellness',
    language: 'en',
    cta_mode: 'dm_keyword',
    cta_word: 'YES',
    max_matrix_variations: 24,
    pinned_viral_ids: [],
    cards: [],
    chat_history: [],
  },
  copilotProvider: 'offline_heuristic',
  centerMode: 'matrix',
  matrixPreview: null,
  linearScenes: [
    {
      role: 'hook',
      layout: 'fullscreen',
      primary_source_type: 'generated',
      primary_asset_id: '',
      primary_media_path: '',
      primary_trim_start: 0.0,
      primary_duration_s: 6.0,
      audio_source: 'primary',
      pip_position: 'bottom_right',
      secondary_slot: { source_type: 'clip', asset_id: '', media_path: '', trim_start: 0.0, duration_s: 6.0, speech: '', action: '', visual_description: '', persona: 'female_nurse' },
      speech: 'Stir one measured spoon of baking soda into warm lemon water before breakfast.',
      visual_description: 'Pastel home kitchen counter',
      action: 'Scoops baking soda into glass',
      camera_framing: '24mm smartphone counter framing',
      visual_preset: 'kitchen_pastel',
      persona: 'female_nurse',
      source_viral_id: '',
      source_label: 'Autoral',
    },
    {
      role: 'mechanism',
      layout: 'fullscreen',
      primary_source_type: 'generated',
      primary_asset_id: '',
      primary_media_path: '',
      primary_trim_start: 0.0,
      primary_duration_s: 6.0,
      audio_source: 'primary',
      pip_position: 'bottom_right',
      secondary_slot: { source_type: 'clip', asset_id: '', media_path: '', trim_start: 0.0, duration_s: 6.0, speech: '', action: '', visual_description: '', persona: 'female_nurse' },
      speech: 'Supporting natural morning hydration steadies cravings before your first meal.',
      visual_description: 'Same kitchen counter',
      action: 'Stirs glass steadily',
      camera_framing: '24mm smartphone counter framing',
      visual_preset: 'kitchen_pastel',
      persona: 'female_nurse',
      source_viral_id: '',
      source_label: 'Autoral',
    },
    {
      role: 'cta',
      layout: 'fullscreen',
      primary_source_type: 'generated',
      primary_asset_id: '',
      primary_media_path: '',
      primary_trim_start: 0.0,
      primary_duration_s: 6.0,
      audio_source: 'primary',
      pip_position: 'bottom_right',
      secondary_slot: { source_type: 'clip', asset_id: '', media_path: '', trim_start: 0.0, duration_s: 6.0, speech: '', action: '', visual_description: '', persona: 'female_nurse' },
      speech: 'Save this video, comment yes below, and follow for the morning steps.',
      visual_description: 'Same kitchen counter',
      action: 'Sets spoon beside glass and nods',
      camera_framing: '24mm smartphone counter framing',
      visual_preset: 'kitchen_pastel',
      persona: 'female_nurse',
      source_viral_id: '',
      source_label: 'Autoral',
    },
  ],
  jobs: [],
  engineStatus: null,
};

let __viralDebounce = null;
let __boardSaveTimer = null;

function showToast(msg, duration = 3400) {
  const el = document.getElementById('toast');
  if (!el) return;
  el.textContent = msg;
  el.classList.add('show');
  clearTimeout(window.__toastTimer);
  window.__toastTimer = setTimeout(() => el.classList.remove('show'), duration);
}

function escapeHtml(str) {
  return String(str || '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function switchTab(tab) {
  document.querySelectorAll('.nav-tab').forEach((btn) => {
    btn.setAttribute('aria-selected', btn.dataset.tab === tab ? 'true' : 'false');
  });
  document.querySelectorAll('.tab-pane').forEach((pane) => pane.classList.remove('active'));
  const target = document.getElementById('tab-' + tab);
  if (target) target.classList.add('active');
}

function formatCompactViews(n) {
  const num = Number(n || 0);
  if (num >= 1000000) return (num / 1000000).toFixed(1) + 'M';
  if (num >= 1000) return Math.round(num / 1000) + 'K';
  return String(num);
}

function setCenterMode(mode) {
  STATE.centerMode = mode;
  document.getElementById('mode-btn-matrix').classList.toggle('active', mode === 'matrix');
  document.getElementById('mode-btn-linear').classList.toggle('active', mode === 'linear');
  document.getElementById('center-mode-matrix').style.display = mode === 'matrix' ? 'block' : 'none';
  document.getElementById('center-mode-linear').style.display = mode === 'linear' ? 'block' : 'none';
  document.getElementById('btn-launch-matrix').style.display = mode === 'matrix' ? 'inline-flex' : 'none';
  document.getElementById('btn-launch-linear').style.display = mode === 'linear' ? 'inline-flex' : 'none';
  if (mode === 'linear') renderLinearScenes();
}

// ── ZONE 1: BANCO DE VIRAIS ────────────────────────────────────────────────

function debouncedLoadVirals() {
  clearTimeout(__viralDebounce);
  __viralDebounce = setTimeout(loadVirals, 220);
}

async function loadVirals() {
  const params = new URLSearchParams();
  const q = document.getElementById('viral-search-input')?.value.trim();
  const lang = document.getElementById('viral-filter-lang')?.value;
  const tier = document.getElementById('viral-filter-tier')?.value;
  const sortBy = document.getElementById('viral-sort-by')?.value || 'sales';
  if (q) params.set('q', q);
  if (lang) params.set('language', lang);
  if (tier) params.set('performance_tier', tier);
  params.set('sort_by', sortBy);

  const r = await fetch('/api/virals?' + params.toString());
  const data = await r.json();
  STATE.virals = data.items || [];
  renderViralBank();
}

function tierBadge(item) {
  if (item.performance_tier === 'vendas') return `<span class="pill pill-green">💰 ${item.sales}v · ${item.checkouts}chk</span>`;
  if (item.performance_tier === 'viralizando') return `<span class="pill pill-yellow">📈 ${formatCompactViews(item.max_views || item.total_views)}</span>`;
  if (item.performance_tier === 'teste') return `<span class="pill pill-blue">🧪 ${formatCompactViews(item.max_views || item.total_views)}</span>`;
  return `<span class="pill pill-red">❄️ Seco</span>`;
}

function renderViralBank() {
  const list = document.getElementById('viral-bank-list');
  document.getElementById('virals-count-pill').textContent = `${STATE.virals.length} itens`;
  if (!STATE.virals.length) {
    list.innerHTML = '<div style="color:var(--text-muted);padding:8px;">Nenhum viral encontrado.</div>';
    return;
  }
  const pinnedSet = new Set(STATE.board.pinned_viral_ids || []);
  list.innerHTML = STATE.virals.map((v) => {
    const code = v.format_code || v.viral_id;
    const isPinned = pinnedSet.has(v.viral_id);
    return `
      <div class="viral-card ${isPinned ? 'pinned' : ''}">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:4px;flex-wrap:wrap;">
          <strong style="font-size:12px;">${escapeHtml(code)}</strong>
          <div style="display:flex;gap:4px;">
            <span class="pill">${escapeHtml((v.language || 'en').toUpperCase())}</span>
            ${tierBadge(v)}
          </div>
        </div>
        <div style="font-weight:600;font-size:11.5px;">${escapeHtml(v.title)}</div>
        <div class="viral-tx">${escapeHtml(v.full_transcript || '(Sem transcrição)')}</div>
        <div style="display:flex;gap:4px;flex-wrap:wrap;">
          <button class="btn-xs ${isPinned ? 'btn-green' : ''}" onclick="togglePinViral('${escapeHtml(v.viral_id)}')">${isPinned ? '📌 Pinado' : '📌 Pinar na IA'}</button>
          <button class="btn-xs" onclick="addFromViralToBoard('${escapeHtml(v.viral_id)}', 'hook', 0)">+ Gancho</button>
          <button class="btn-xs" onclick="addFromViralToBoard('${escapeHtml(v.viral_id)}', 'mechanism', 1)">+ Mecanismo</button>
          <button class="btn-xs" onclick="addFromViralToBoard('${escapeHtml(v.viral_id)}', 'visual', 0)">+ Visual</button>
          <button class="btn-xs" onclick="addFromViralToBoard('${escapeHtml(v.viral_id)}', 'cta', 2)">+ CTA</button>
        </div>
      </div>
    `;
  }).join('');
}

function togglePinViral(viralId) {
  const arr = STATE.board.pinned_viral_ids || [];
  const idx = arr.indexOf(viralId);
  if (idx >= 0) arr.splice(idx, 1);
  else arr.push(viralId);
  STATE.board.pinned_viral_ids = arr;
  renderViralBank();
  renderPinnedChips();
  saveBoardImmediate();
}

function addFromViralToBoard(viralId, column, sceneIdx) {
  const v = STATE.virals.find((x) => x.viral_id === viralId);
  if (!v) return;
  const scenes = v.scenes || [];
  const sc = scenes[sceneIdx] || scenes[Math.min(sceneIdx, Math.max(0, scenes.length - 1))] || {};
  const code = v.format_code || v.viral_id;
  const card = {
    id: 'card_' + Math.random().toString(36).slice(2, 10),
    column,
    title: `${code} · ${column.toUpperCase()}`,
    text: column === 'visual' ? (sc.visual_prompt || v.title) : (sc.spoken_copy || v.full_transcript || v.title),
    visual_prompt: sc.visual_prompt || '',
    action: sc.action || '',
    camera: sc.camera || 'Front-facing 24mm smartphone framing, broad depth of field, zero zoom.',
    persona: v.has_person === false ? 'pov_no_presenter' : 'female_nurse',
    visual_preset: v.has_person === false ? 'pov_tabletop' : 'kitchen_pastel',
    preview_image_url: '',
    source_viral_id: v.viral_id,
    badge: v.sales ? `💰 ${v.sales}v · ${code}` : code,
    selected: true,
  };
  STATE.board.cards.push(card);
  renderBoardColumns();
  saveBoardImmediate();
  showToast(`➕ "${card.title}" adicionado à coluna ${column}!`);
}

// ── ZONE 2: LOUSA 4 COLUNAS + MATRIZ ───────────────────────────────────────

function updateBoardHeaderInputs() {
  document.getElementById('board-format-name').value = STATE.board.format_name || 'Brainstorm Matrix Mix';
  document.getElementById('board-product').value = STATE.board.product_name || 'Daily Wellness Ritual';
  document.getElementById('board-lang').value = STATE.board.language || 'en';
  document.getElementById('board-cta-mode').value = STATE.board.cta_mode || 'dm_keyword';
  document.getElementById('board-cta-word').value = STATE.board.cta_word || 'YES';
}

function syncBoardHeaderFromInputs() {
  STATE.board.format_name = document.getElementById('board-format-name')?.value.trim() || 'Brainstorm Matrix Mix';
  STATE.board.product_name = document.getElementById('board-product')?.value.trim() || 'Daily Wellness Ritual';
  STATE.board.language = document.getElementById('board-lang')?.value || 'en';
  STATE.board.cta_mode = document.getElementById('board-cta-mode')?.value || 'dm_keyword';
  STATE.board.cta_word = document.getElementById('board-cta-word')?.value.trim() || 'YES';
}

function addBoardCard(column) {
  const defaults = {
    hook: { title: 'Novo Gancho', text: 'Watch what happens when you add one spoon to warm water before breakfast.' },
    mechanism: { title: 'Novo Mecanismo', text: 'This simple mineral rhythm supports natural morning balance effortlessly.' },
    visual: { title: 'Novo Visual Pastel', text: 'Lived-in home kitchen counter with off-white cabinets, ceramic bowl, and water glass.' },
    cta: { title: 'Novo CTA', text: 'Save this video and comment yes below so I can send the steps.' },
  };
  const d = defaults[column] || defaults.hook;
  STATE.board.cards.push({
    id: 'card_' + Math.random().toString(36).slice(2, 10),
    column,
    title: d.title,
    text: d.text,
    visual_prompt: column === 'visual' ? d.text : '',
    action: 'Actively demonstrates props with natural two-handed grip.',
    camera: 'Front-facing 24mm smartphone counter framing, broad depth of field.',
    persona: 'female_nurse',
    visual_preset: 'kitchen_pastel',
    preview_image_url: '',
    source_viral_id: '',
    badge: 'Autoral',
    selected: true,
  });
  renderBoardColumns();
  saveBoardImmediate();
}

function updateCardField(cardId, field, value) {
  const c = STATE.board.cards.find((x) => x.id === cardId);
  if (!c) return;
  c[field] = value;
  if (field === 'text' && c.column === 'visual') c.visual_prompt = value;
  updateMatrixFormulaDisplay();
  saveBoardDebounced();
}

function toggleCardSelected(cardId, checked) {
  const c = STATE.board.cards.find((x) => x.id === cardId);
  if (!c) return;
  c.selected = !!checked;
  renderBoardColumns();
  saveBoardImmediate();
}

function duplicateBoardCard(cardId) {
  const c = STATE.board.cards.find((x) => x.id === cardId);
  if (!c) return;
  const copy = { ...c, id: 'card_' + Math.random().toString(36).slice(2, 10), title: c.title + ' (Cópia)' };
  STATE.board.cards.push(copy);
  renderBoardColumns();
  saveBoardImmediate();
}

function removeBoardCard(cardId) {
  STATE.board.cards = STATE.board.cards.filter((x) => x.id !== cardId);
  renderBoardColumns();
  saveBoardImmediate();
}

async function generateVisualCardPreview(cardId) {
  const c = STATE.board.cards.find((x) => x.id === cardId);
  if (!c) return;
  showToast('🖼️ Gerando prévia visual...');
  const r = await fetch('/api/brainstorm/visual-preview', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      card_id: c.id,
      visual_setting: c.visual_prompt || c.text,
      action: c.action,
      persona: c.persona || 'female_nurse',
    }),
  });
  const data = await r.json();
  if (data.ok && data.preview_url) {
    c.preview_image_url = data.preview_url;
    renderBoardColumns();
    saveBoardImmediate();
    showToast(data.live ? '✅ Prévia BELUGA gerada ao vivo!' : '🖼️ Prévia storyboard gerada (modo offline)!');
  } else {
    showToast('❌ Falha ao gerar prévia.');
  }
}

function renderBoardColumns() {
  const cols = ['hook', 'mechanism', 'visual', 'cta'];
  cols.forEach((col) => {
    const el = document.getElementById('col-' + col);
    if (!el) return;
    const cards = (STATE.board.cards || []).filter((c) => c.column === col);
    if (!cards.length) {
      el.innerHTML = '<div style="font-size:11px;color:var(--text-muted);padding:6px;">Sem cartões. Clique "+ Novo" ou adicione do Banco.</div>';
      return;
    }
    el.innerHTML = cards.map((c) => {
      const isVis = col === 'visual';
      const thumbHtml = isVis && c.preview_image_url
        ? `<img class="vis-thumb" src="${escapeHtml(c.preview_image_url)}" alt="${escapeHtml(c.title)}" />`
        : '';
      const visControls = isVis
        ? `
          <div style="display:flex;gap:5px;align-items:center;">
            <select onchange="updateCardField('${c.id}', 'persona', this.value)" style="flex:1;padding:3px 6px;font-size:11px;">
              <option value="female_nurse" ${c.persona === 'female_nurse' ? 'selected' : ''}>Enfermeira</option>
              <option value="male_specialist" ${c.persona === 'male_specialist' ? 'selected' : ''}>Especialista M</option>
              <option value="pov_no_presenter" ${c.persona === 'pov_no_presenter' ? 'selected' : ''}>POV Só Mãos</option>
            </select>
            <button class="btn-xs btn-yellow" onclick="generateVisualCardPreview('${c.id}')">🖼️ Gerar Prévia</button>
          </div>
          ${thumbHtml}
        `
        : '';

      return `
        <div class="board-card ${c.selected ? 'selected-card' : ''}">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:4px;">
            <label style="display:flex;align-items:center;gap:5px;flex:1;min-width:0;cursor:pointer;">
              <input type="checkbox" ${c.selected ? 'checked' : ''} onchange="toggleCardSelected('${c.id}', this.checked)" />
              <input type="text" value="${escapeHtml(c.title)}" onchange="updateCardField('${c.id}', 'title', this.value)" style="padding:3px 6px;font-weight:700;" />
            </label>
            <button class="btn-xs" title="Duplicar" onclick="duplicateBoardCard('${c.id}')">⧉</button>
            <button class="btn-xs" title="Remover" onclick="removeBoardCard('${c.id}')">✕</button>
          </div>
          ${c.badge ? `<span class="pill pill-blue" style="align-self:flex-start;">${escapeHtml(c.badge)}</span>` : ''}
          <textarea rows="3" placeholder="Texto exato / descrição..." onchange="updateCardField('${c.id}', 'text', this.value)">${escapeHtml(c.text)}</textarea>
          ${visControls}
        </div>
      `;
    }).join('');
  });
  updateMatrixFormulaDisplay();
}

function updateMatrixFormulaDisplay() {
  const cards = STATE.board.cards || [];
  const h = cards.filter((c) => c.column === 'hook' && c.selected).length;
  const m = cards.filter((c) => c.column === 'mechanism' && c.selected).length;
  const v = cards.filter((c) => c.column === 'visual' && c.selected).length;
  const ct = cards.filter((c) => c.column === 'cta' && c.selected).length;
  const total = h * m * v * Math.max(1, ct);
  const capped = Math.min(total, STATE.board.max_matrix_variations || 24);
  const pill = document.getElementById('matrix-formula-pill');
  if (pill) {
    const ctaPart = ct > 0 ? ` × ${ct} CTAs` : '';
    const capNote = total > capped ? ` (teto ${capped})` : '';
    pill.textContent = `Matriz: ${h} Ganchos × ${m} Mecanismos × ${v} Visuais${ctaPart} = ${total} Criativos${capNote}`;
  }
}

async function toggleMatrixPreview() {
  const drawer = document.getElementById('matrix-preview-drawer');
  if (!drawer) return;
  if (drawer.style.display === 'block') {
    drawer.style.display = 'none';
    return;
  }
  syncBoardHeaderFromInputs();
  const r = await fetch('/api/brainstorm/matrix/preview', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(STATE.board),
  });
  const data = await r.json();
  if (!r.ok || !data.ok) {
    showToast('⚠️ ' + (data.error || 'Selecione ao menos 1 Gancho, 1 Mecanismo e 1 Visual.'));
    return;
  }
  STATE.matrixPreview = data;
  drawer.style.display = 'block';
  drawer.innerHTML = `
    <div style="font-weight:700;margin-bottom:6px;">Prévia da Matriz (${data.capped_count} variações · preserve_exact_copy=true):</div>
    <div class="grid-3">
      ${(data.variations || []).map((vr) => `
        <div class="board-card">
          <strong>${escapeHtml(vr.title)}</strong>
          <div style="font-size:11px;color:var(--text-secondary);">🎣 ${escapeHtml(vr.hook_text)}</div>
          <div style="font-size:11px;color:var(--text-muted);">⚙️ ${escapeHtml(vr.mechanism_text)}</div>
        </div>
      `).join('')}
    </div>
  `;
}

async function launchMatrixOneClick() {
  syncBoardHeaderFromInputs();
  const countPerVar = Number(document.getElementById('matrix-count-per-var')?.value || 1);
  const r = await fetch('/api/brainstorm/matrix/launch', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      board: STATE.board,
      count_per_variation: countPerVar,
      model: 'veo_3_1_i2v_lite_low_priority',
      allow_paid_model: false,
    }),
  });
  const data = await r.json();
  if (!r.ok || !data.ok) {
    showToast('❌ ' + (data.error || 'Erro ao lançar matriz'));
    return;
  }
  showToast(`🚀 Matriz lançada! ${data.capped_count} variações no Job ${data.job.id} (0 créditos)!`);
  await refreshEngineAndJobs();
  switchTab('monitor');
}

// ── LEFT TABS: VIRAIS vs ELEMENTOS (UPLOADS) ───────────────────────────────

function setLeftTab(tab) {
  STATE.leftTab = tab;
  document.getElementById('left-tab-virals').classList.toggle('active', tab === 'virals');
  document.getElementById('left-tab-assets').classList.toggle('active', tab === 'assets');
  document.getElementById('left-pane-virals').style.display = tab === 'virals' ? 'flex' : 'none';
  document.getElementById('left-pane-assets').style.display = tab === 'assets' ? 'flex' : 'none';
}

async function loadAssets() {
  const r = await fetch('/api/assets');
  const data = await r.json();
  STATE.assets = data.items || [];
  const pill = document.getElementById('assets-count-pill');
  if (pill) pill.textContent = String(STATE.assets.length);
  renderAssetsBank();
  if (STATE.centerMode === 'linear') renderLinearScenes();
}

async function uploadAssetElement(file) {
  if (!file) return;
  const fd = new FormData();
  fd.append('file', file);
  showToast(`📤 Subindo ${file.name}...`);
  const r = await fetch('/api/assets/upload', { method: 'POST', body: fd });
  const data = await r.json();
  if (!r.ok || !data.ok) {
    showToast('❌ ' + (data.error || 'Erro ao subir elemento'));
    return;
  }
  showToast(`✅ ${file.name} adicionado à Biblioteca!`);
  await loadAssets();
}

function renderAssetsBank() {
  const list = document.getElementById('assets-bank-list');
  if (!list) return;
  if (!STATE.assets.length) {
    list.innerHTML = '<div style="color:var(--text-muted);padding:8px;">Suba clipes .mp4 ou imagens .jpg/.png para encaixar em Tela Dividida / PiP.</div>';
    return;
  }
  list.innerHTML = STATE.assets.map((a) => {
    const tag = a.kind === 'video' ? `🎬 ${a.duration_s || 0}s` : '🖼️ IMG';
    return `
      <div class="asset-card">
        <img class="asset-thumb" src="${escapeHtml(a.thumb_url)}" alt="${escapeHtml(a.filename)}" />
        <div style="flex:1;min-width:0;display:flex;flex-direction:column;gap:4px;">
          <div style="font-weight:700;font-size:11.5px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${escapeHtml(a.filename)}</div>
          <span class="pill pill-blue" style="align-self:flex-start;">${tag}</span>
          <div style="display:flex;gap:4px;flex-wrap:wrap;">
            <button class="btn-xs btn-yellow" onclick="assignAssetToComposerSlot('${escapeHtml(a.asset_id)}', 'primary')">➡️ Topo</button>
            <button class="btn-xs btn-green" onclick="assignAssetToComposerSlot('${escapeHtml(a.asset_id)}', 'secondary')">➡️ Base</button>
          </div>
        </div>
      </div>
    `;
  }).join('');
}

function assignAssetToComposerSlot(assetId, slotTarget) {
  const asset = STATE.assets.find((a) => a.asset_id === assetId);
  if (!asset) return;
  setCenterMode('linear');
  const idx = Math.min(STATE.selectedComposerIdx || 0, STATE.linearScenes.length - 1);
  const sc = STATE.linearScenes[idx];
  const srcType = asset.kind === 'video' ? 'clip' : 'image';
  if (slotTarget === 'primary') {
    sc.primary_source_type = srcType;
    sc.primary_asset_id = asset.asset_id;
    sc.primary_media_path = asset.file_path;
  } else {
    if (sc.layout === 'fullscreen') sc.layout = 'split_vertical';
    sc.secondary_slot = sc.secondary_slot || { source_type: srcType, asset_id: '', media_path: '', trim_start: 0.0, duration_s: 6.0 };
    sc.secondary_slot.source_type = srcType;
    sc.secondary_slot.asset_id = asset.asset_id;
    sc.secondary_slot.media_path = asset.file_path;
  }
  renderLinearScenes();
  showToast(`🎞️ "${asset.filename}" encaixado no ${slotTarget === 'primary' ? 'Topo' : 'Base'} da Cena ${idx + 1}!`);
}

// ── COMPOSITOR LIVRE (TELA DIVIDIDA / LADO A LADO / PIP / TELA CHEIA) ──────

function addPuzzleScene() {
  STATE.linearScenes.push({
    role: 'continuation',
    layout: 'fullscreen',
    primary_source_type: 'generated',
    primary_asset_id: '',
    primary_media_path: '',
    primary_trim_start: 0.0,
    primary_duration_s: 6.0,
    audio_source: 'primary',
    pip_position: 'bottom_right',
    secondary_slot: { source_type: 'clip', asset_id: '', media_path: '', trim_start: 0.0, duration_s: 6.0, speech: '', action: '', visual_description: '', persona: 'female_nurse' },
    speech: 'Follow this step daily.',
    visual_description: 'Same kitchen.',
    action: 'Demonstrates props.',
    camera_framing: '24mm framing',
    visual_preset: 'kitchen_pastel',
    persona: 'female_nurse',
    source_viral_id: '',
    source_label: 'Autoral',
  });
  STATE.selectedComposerIdx = STATE.linearScenes.length - 1;
  renderLinearScenes();
}

function setSceneLayout(idx, layout) {
  const sc = STATE.linearScenes[idx];
  if (!sc) return;
  sc.layout = layout;
  STATE.selectedComposerIdx = idx;
  if (layout !== 'fullscreen' && !sc.secondary_slot) {
    sc.secondary_slot = { source_type: 'clip', asset_id: '', media_path: '', trim_start: 0.0, duration_s: 6.0, speech: '', action: '', visual_description: '', persona: 'female_nurse' };
  }
  renderLinearScenes();
}

function buildMiniPreviewHtml(sc) {
  const layout = sc.layout || 'fullscreen';
  const pipCls = sc.pip_position || 'bottom_right';
  const pAsset = STATE.assets.find((a) => a.asset_id === sc.primary_asset_id || a.file_path === sc.primary_media_path);
  const sSlot = sc.secondary_slot || {};
  const sAsset = STATE.assets.find((a) => a.asset_id === sSlot.asset_id || a.file_path === sSlot.media_path);

  const pImg = pAsset ? `<img class="slot-bg-img" src="${escapeHtml(pAsset.thumb_url)}" alt="" />` : '';
  const sImg = sAsset ? `<img class="slot-bg-img" src="${escapeHtml(sAsset.thumb_url)}" alt="" />` : '';
  const pLbl = sc.primary_source_type === 'generated'
    ? `✨ Flow AI\n${(sc.speech || '').slice(0, 34)}`
    : `${sc.primary_source_type === 'clip' ? '🎬' : '🖼️'} ${pAsset ? pAsset.filename : 'Selecionar'}`;
  const sLbl = sSlot.source_type === 'generated'
    ? `✨ Flow AI\n${(sSlot.speech || sc.speech || '').slice(0, 26)}`
    : `${sSlot.source_type === 'clip' ? '🎬' : '🖼️'} ${sAsset ? sAsset.filename : 'Selecionar'}`;

  const slot2Html = layout === 'fullscreen'
    ? ''
    : `<div class="preview-slot preview-slot-2 pip-${pipCls}">${sImg}<div class="preview-slot-label">${escapeHtml(sLbl)}</div></div>`;

  return `
    <div style="display:flex;flex-direction:column;align-items:center;gap:4px;">
      <div class="phone-preview-9x16 layout-${layout}">
        <div class="preview-slot preview-slot-1">${pImg}<div class="preview-slot-label">${escapeHtml(pLbl)}</div></div>
        ${slot2Html}
      </div>
      <span class="pill">🔊 ${escapeHtml((sc.audio_source || 'primary').toUpperCase())}</span>
    </div>
  `;
}

function renderLinearScenes() {
  const el = document.getElementById('puzzle-scenes-list');
  if (!el) return;
  const assetOptions = (selectedId) => {
    const opts = ['<option value="">-- Selecione um Elemento --</option>'];
    STATE.assets.forEach((a) => {
      const sel = (a.asset_id === selectedId) ? 'selected' : '';
      opts.push(`<option value="${escapeHtml(a.asset_id)}" ${sel}>${a.kind === 'video' ? '🎬' : '🖼️'} ${escapeHtml(a.filename)}</option>`);
    });
    return opts.join('');
  };

  el.innerHTML = STATE.linearScenes.map((sc, idx) => {
    const layout = sc.layout || 'fullscreen';
    const sSlot = sc.secondary_slot || { source_type: 'clip', asset_id: '', media_path: '', trim_start: 0.0, duration_s: 6.0, speech: '' };
    const showPrimaryMedia = sc.primary_source_type !== 'generated';
    const showSecondary = layout !== 'fullscreen';
    const showSecondaryMedia = sSlot.source_type !== 'generated';

    return `
      <div class="puzzle-piece-card ${idx === STATE.selectedComposerIdx ? 'selected' : ''}" onclick="STATE.selectedComposerIdx=${idx}">
        <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:6px;">
          <strong style="color:var(--accent-yellow);">CENA ${idx + 1} (${escapeHtml(sc.role.toUpperCase())})</strong>
          <div class="sub-tabs">
            <button class="btn-xs sub-tab ${layout === 'fullscreen' ? 'active' : ''}" onclick="event.stopPropagation();setSceneLayout(${idx}, 'fullscreen')">📱 Tela Cheia</button>
            <button class="btn-xs sub-tab ${layout === 'split_vertical' ? 'active' : ''}" onclick="event.stopPropagation();setSceneLayout(${idx}, 'split_vertical')">⬆️⬇️ Tela Dividida</button>
            <button class="btn-xs sub-tab ${layout === 'split_horizontal' ? 'active' : ''}" onclick="event.stopPropagation();setSceneLayout(${idx}, 'split_horizontal')">⬅️➡️ Lado a Lado</button>
            <button class="btn-xs sub-tab ${layout === 'pip' ? 'active' : ''}" onclick="event.stopPropagation();setSceneLayout(${idx}, 'pip')">🪟 PiP</button>
          </div>
        </div>

        <div class="composer-row">
          <div style="display:flex;flex-direction:column;gap:8px;">
            <!-- Slot 1: Topo / Principal -->
            <div class="slot-box">
              <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;">
                <span class="section-label" style="margin:0;">Slot 1 · ${layout === 'split_horizontal' ? 'Esquerda' : 'Topo / Principal'}</span>
                <select style="width:auto;padding:3px 6px;" onchange="STATE.linearScenes[${idx}].primary_source_type=this.value;renderLinearScenes()">
                  <option value="generated" ${sc.primary_source_type === 'generated' ? 'selected' : ''}>✨ Gerar no Flow (Prompt/Copy)</option>
                  <option value="clip" ${sc.primary_source_type === 'clip' ? 'selected' : ''}>🎬 Clipe .mp4 (Biblioteca)</option>
                  <option value="image" ${sc.primary_source_type === 'image' ? 'selected' : ''}>🖼️ Imagem (Biblioteca)</option>
                </select>
              </div>
              ${showPrimaryMedia ? `
                <div class="grid-3">
                  <select onchange="STATE.linearScenes[${idx}].primary_asset_id=this.value;renderLinearScenes()">${assetOptions(sc.primary_asset_id)}</select>
                  <input type="number" step="0.5" min="0" value="${sc.primary_trim_start || 0}" placeholder="Início (s)" onchange="STATE.linearScenes[${idx}].primary_trim_start=Number(this.value)" />
                  <input type="number" step="0.5" min="1" value="${sc.primary_duration_s || 6}" placeholder="Duração (s)" onchange="STATE.linearScenes[${idx}].primary_duration_s=Number(this.value)" />
                </div>
              ` : `
                <textarea rows="2" placeholder="Copy exata falada..." onchange="STATE.linearScenes[${idx}].speech=this.value;renderLinearScenes()">${escapeHtml(sc.speech)}</textarea>
                <input type="text" value="${escapeHtml(sc.action)}" placeholder="Ação física..." onchange="STATE.linearScenes[${idx}].action=this.value" />
              `}
            </div>

            <!-- Slot 2: Base / Secundário -->
            ${showSecondary ? `
              <div class="slot-box">
                <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;">
                  <span class="section-label" style="margin:0;">Slot 2 · ${layout === 'split_horizontal' ? 'Direita' : (layout === 'pip' ? 'Janela PiP' : 'Base')}</span>
                  <select style="width:auto;padding:3px 6px;" onchange="STATE.linearScenes[${idx}].secondary_slot.source_type=this.value;renderLinearScenes()">
                    <option value="clip" ${sSlot.source_type === 'clip' ? 'selected' : ''}>🎬 Clipe .mp4 (Biblioteca)</option>
                    <option value="image" ${sSlot.source_type === 'image' ? 'selected' : ''}>🖼️ Imagem (Biblioteca)</option>
                    <option value="generated" ${sSlot.source_type === 'generated' ? 'selected' : ''}>✨ Gerar no Flow</option>
                  </select>
                </div>
                ${showSecondaryMedia ? `
                  <div class="grid-3">
                    <select onchange="STATE.linearScenes[${idx}].secondary_slot.asset_id=this.value;renderLinearScenes()">${assetOptions(sSlot.asset_id)}</select>
                    <input type="number" step="0.5" min="0" value="${sSlot.trim_start || 0}" placeholder="Início (s)" onchange="STATE.linearScenes[${idx}].secondary_slot.trim_start=Number(this.value)" />
                    <input type="number" step="0.5" min="1" value="${sSlot.duration_s || 6}" placeholder="Duração (s)" onchange="STATE.linearScenes[${idx}].secondary_slot.duration_s=Number(this.value)" />
                  </div>
                ` : `
                  <textarea rows="2" placeholder="Fala/Prompt do Slot 2..." onchange="STATE.linearScenes[${idx}].secondary_slot.speech=this.value;renderLinearScenes()">${escapeHtml(sSlot.speech || '')}</textarea>
                `}
              </div>
            ` : ''}

            <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;">
              <label style="display:flex;align-items:center;gap:4px;font-size:11.5px;">
                🔊 Áudio:
                <select style="width:auto;padding:3px 6px;" onchange="STATE.linearScenes[${idx}].audio_source=this.value;renderLinearScenes()">
                  <option value="primary" ${sc.audio_source === 'primary' ? 'selected' : ''}>Topo / Principal</option>
                  <option value="secondary" ${sc.audio_source === 'secondary' ? 'selected' : ''}>Base / Secundário</option>
                  <option value="mix" ${sc.audio_source === 'mix' ? 'selected' : ''}>Mix (Ambos)</option>
                </select>
              </label>
              ${layout === 'pip' ? `
                <label style="display:flex;align-items:center;gap:4px;font-size:11.5px;">
                  Posição PiP:
                  <select style="width:auto;padding:3px 6px;" onchange="STATE.linearScenes[${idx}].pip_position=this.value;renderLinearScenes()">
                    <option value="bottom_right" ${sc.pip_position === 'bottom_right' ? 'selected' : ''}>Inferior Direito</option>
                    <option value="bottom_left" ${sc.pip_position === 'bottom_left' ? 'selected' : ''}>Inferior Esquerdo</option>
                    <option value="top_right" ${sc.pip_position === 'top_right' ? 'selected' : ''}>Superior Direito</option>
                    <option value="top_left" ${sc.pip_position === 'top_left' ? 'selected' : ''}>Superior Esquerdo</option>
                  </select>
                </label>
              ` : ''}
            </div>
          </div>

          <!-- Mini-Preview 9:16 ao Vivo -->
          ${buildMiniPreviewHtml(sc)}
        </div>
      </div>
    `;
  }).join('');
}

function buildComposerScenesPayload() {
  return STATE.linearScenes.map((s, idx) => ({
    scene_index: idx,
    role: s.role,
    speech: s.speech || 'Morning ritual demonstration.',
    visual_description: s.visual_description || '',
    action: s.action || '',
    camera_framing: s.camera_framing || '',
    visual_preset: s.visual_preset || 'kitchen_pastel',
    persona: s.persona || 'female_nurse',
    source_viral_id: s.source_viral_id || '',
    source_label: s.source_label || '',
    layout: s.layout || 'fullscreen',
    primary_source_type: s.primary_source_type || 'generated',
    primary_asset_id: s.primary_asset_id || '',
    primary_media_path: s.primary_media_path || '',
    primary_trim_start: Number(s.primary_trim_start || 0),
    primary_duration_s: Number(s.primary_duration_s || 6),
    audio_source: s.audio_source || 'primary',
    pip_position: s.pip_position || 'bottom_right',
    secondary_slot: (s.layout && s.layout !== 'fullscreen' && s.secondary_slot)
      ? {
          source_type: s.secondary_slot.source_type || 'clip',
          asset_id: s.secondary_slot.asset_id || '',
          media_path: s.secondary_slot.media_path || '',
          trim_start: Number(s.secondary_slot.trim_start || 0),
          duration_s: Number(s.secondary_slot.duration_s || 6),
          speech: s.secondary_slot.speech || '',
          action: s.secondary_slot.action || '',
          visual_description: s.secondary_slot.visual_description || '',
          persona: s.secondary_slot.persona || 'female_nurse',
        }
      : null,
  }));
}

async function compilePuzzlePreview() {
  syncBoardHeaderFromInputs();
  const r = await fetch('/api/puzzle/compile', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      format_name: STATE.board.format_name,
      product_name: STATE.board.product_name,
      language: STATE.board.language,
      cta_mode: STATE.board.cta_mode,
      cta_word: STATE.board.cta_word,
      preserve_exact_copy: true,
      scenes: buildComposerScenesPayload(),
    }),
  });
  const data = await r.json();
  if (data.ok) {
    document.getElementById('inspector-output').textContent = JSON.stringify(data.flow_engine_recipe || data.recipe, null, 2);
    showToast('🔄 Composição compilada!');
  }
}

async function launchLinearPuzzle() {
  syncBoardHeaderFromInputs();
  const r = await fetch('/api/puzzle/launch', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      launch_mode: 'pilots',
      count: 3,
      puzzle: {
        format_name: STATE.board.format_name,
        product_name: STATE.board.product_name,
        language: STATE.board.language,
        cta_mode: STATE.board.cta_mode,
        cta_word: STATE.board.cta_word,
        preserve_exact_copy: true,
        scenes: buildComposerScenesPayload(),
      },
    }),
  });
  const data = await r.json();
  if (data.ok) {
    showToast(`🚀 Composição lançada (${data.job.id})!`);
    await refreshEngineAndJobs();
    switchTab('monitor');
  }
}

// ── ZONE 3: CHAT COPILOTO IA ───────────────────────────────────────────────

function renderPinnedChips() {
  const el = document.getElementById('pinned-virals-chips');
  if (!el) return;
  const ids = STATE.board.pinned_viral_ids || [];
  if (!ids.length) {
    el.innerHTML = '<span style="font-size:11px;color:var(--text-muted);">Clique "📌 Pinar na IA" em um viral à esquerda</span>';
    return;
  }
  el.innerHTML = ids.map((vid) => {
    const v = STATE.virals.find((x) => x.viral_id === vid);
    const label = v ? (v.format_code || v.viral_id) : vid;
    return `<span class="pill pill-blue">${escapeHtml(label)} <button class="btn-xs" style="border:none;background:transparent;padding:0 2px;" onclick="togglePinViral('${escapeHtml(vid)}')">✕</button></span>`;
  }).join('');
}

function renderChatHistory() {
  const feed = document.getElementById('chat-feed');
  if (!feed) return;
  const hist = STATE.board.chat_history || [];
  if (!hist.length) return;
  feed.innerHTML = hist.map((msg, mIdx) => {
    if (msg.role === 'user') {
      return `<div class="chat-msg user">${escapeHtml(msg.content)}</div>`;
    }
    const cardsHtml = (msg.suggested_cards || []).map((sc, cIdx) => `
      <div class="suggested-card-box">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:4px;">
          <span class="pill pill-yellow">${escapeHtml(sc.column)}</span>
          <button class="btn-xs btn-green" onclick="dropSuggestedCard(${mIdx}, ${cIdx})">➕ Jogar na Lousa</button>
        </div>
        <strong style="font-size:11.5px;">${escapeHtml(sc.title)}</strong>
        <div style="font-size:11px;color:var(--text-secondary);">${escapeHtml(sc.text)}</div>
      </div>
    `).join('');
    return `
      <div class="chat-msg assistant">
        <div>${escapeHtml(msg.content)}</div>
        ${cardsHtml}
      </div>
    `;
  }).join('');
  feed.scrollTop = feed.scrollHeight;
}

function quickChatPrompt(txt) {
  document.getElementById('copilot-input').value = txt;
  sendCopilotChat();
}

async function sendCopilotChat() {
  const input = document.getElementById('copilot-input');
  const msg = (input?.value || '').trim();
  if (!msg) return;
  input.value = '';
  syncBoardHeaderFromInputs();

  STATE.board.chat_history = STATE.board.chat_history || [];
  STATE.board.chat_history.push({ role: 'user', content: msg });
  renderChatHistory();

  const btn = document.getElementById('btn-send-chat');
  if (btn) btn.disabled = true;
  try {
    const r = await fetch('/api/brainstorm/chat', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        message: msg,
        pinned_viral_ids: STATE.board.pinned_viral_ids || [],
        board_cards: STATE.board.cards || [],
        history: STATE.board.chat_history.slice(-8),
        language: STATE.board.language || 'en',
      }),
    });
    const data = await r.json();
    if (data.provider) {
      document.getElementById('copilot-provider-pill').textContent = data.provider;
    }
    STATE.board.chat_history.push({
      role: 'assistant',
      content: data.reply || 'Sugestões geradas:',
      suggested_cards: data.suggested_cards || [],
    });
    renderChatHistory();
    saveBoardImmediate();
  } finally {
    if (btn) btn.disabled = false;
  }
}

function dropSuggestedCard(msgIdx, cardIdx) {
  const msg = (STATE.board.chat_history || [])[msgIdx];
  if (!msg || !msg.suggested_cards || !msg.suggested_cards[cardIdx]) return;
  const sc = msg.suggested_cards[cardIdx];
  STATE.board.cards.push({
    id: 'card_' + Math.random().toString(36).slice(2, 10),
    column: ['hook', 'mechanism', 'visual', 'cta'].includes(sc.column) ? sc.column : 'hook',
    title: sc.title || 'Sugestão IA',
    text: sc.text || sc.visual_prompt || '',
    visual_prompt: sc.visual_prompt || '',
    action: sc.action || '',
    camera: 'Front-facing 24mm smartphone counter framing, broad depth of field.',
    persona: 'female_nurse',
    visual_preset: 'kitchen_pastel',
    preview_image_url: '',
    source_viral_id: sc.source_viral_id || '',
    badge: '🤖 Copiloto IA',
    selected: true,
  });
  renderBoardColumns();
  saveBoardImmediate();
  showToast(`➕ "${sc.title}" jogado na coluna ${sc.column}!`);
}

// ── BOARD PERSISTENCE, SYNC, MONITOR & SETTINGS ────────────────────────────

function saveBoardDebounced() {
  syncBoardHeaderFromInputs();
  clearTimeout(__boardSaveTimer);
  __boardSaveTimer = setTimeout(saveBoardImmediate, 350);
}

async function saveBoardImmediate() {
  syncBoardHeaderFromInputs();
  try {
    await fetch('/api/brainstorm/board', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(STATE.board),
    });
  } catch { /* non-blocking */ }
}

async function loadBoard() {
  const r = await fetch('/api/brainstorm/board');
  const data = await r.json();
  if (data.ok && data.board) {
    STATE.board = data.board;
    if (data.copilot && data.copilot.provider) {
      document.getElementById('copilot-provider-pill').textContent = data.copilot.provider;
    }
    updateBoardHeaderInputs();
    renderBoardColumns();
    renderPinnedChips();
    renderChatHistory();
  }
}

async function syncViralsCatalog() {
  const r = await fetch('/api/virals/sync', { method: 'POST' });
  const data = await r.json();
  if (data.ok) {
    showToast(`🔄 Catálogo sincronizado (${data.synced} itens)!`);
    await loadVirals();
  }
}

async function syncViralsFromSettings() {
  const r = await fetch('/api/virals/sync', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      recipes_file: document.getElementById('sync-recipes-file')?.value.trim() || '',
      sales_file: document.getElementById('sync-sales-file')?.value.trim() || '',
      ranking_file: document.getElementById('sync-ranking-file')?.value.trim() || '',
      spy_db_file: document.getElementById('sync-spy-file')?.value.trim() || '',
    }),
  });
  const data = await r.json();
  showToast(data.ok ? `🔄 ${data.synced} virais sincronizados!` : 'Erro ao sincronizar');
  await loadVirals();
}

async function importMp4ToCatalog(file) {
  if (!file) return;
  const fd = new FormData();
  fd.append('file', file);
  fd.append('title', file.name.replace(/\.[^.]+$/, ''));
  showToast(`🎙️ Transcrevendo ${file.name} via Whisper...`);
  const r = await fetch('/api/virals/import-mp4', { method: 'POST', body: fd });
  const data = await r.json();
  if (!r.ok || !data.ok) {
    showToast('❌ ' + (data.error || 'Falha ao importar MP4'));
    return;
  }
  showToast(`✅ ${file.name} importado!`);
  await loadVirals();
}

async function refreshEngineAndJobs() {
  const [stRes, jobsRes] = await Promise.all([fetch('/api/engine/status'), fetch('/api/jobs')]);
  const st = await stRes.json();
  const jb = await jobsRes.json();
  STATE.engineStatus = st;
  STATE.jobs = jb.jobs || [];

  const statusText = document.getElementById('engine-status-text');
  const statusPill = document.getElementById('engine-status-pill');
  if (st.active_cdp_count > 0) {
    statusPill.className = 'pill pill-green';
    statusText.textContent = `${st.active_cdp_count} Chrome CDP Ativo(s)`;
  } else {
    statusPill.className = 'pill pill-amber';
    statusText.textContent = `Modo Recipe Queue (${st.flow_engine_available ? 'Engine Pronto' : 'Standalone'})`;
  }
  document.getElementById('badge-jobs').textContent = STATE.jobs.length;
  renderMonitor();
  renderCdpProbe(st.cdp_endpoints || []);
}

function renderMonitor() {
  const st = STATE.engineStatus || {};
  document.getElementById('monitor-kpis').innerHTML = `
    <div class="card"><span class="section-label">Modo Ativo</span><div style="font-weight:800;font-size:15px;">${escapeHtml(st.execution_mode || 'standalone')}</div></div>
    <div class="card"><span class="section-label">Portas CDP Ativas</span><div style="font-weight:800;font-size:15px;">${st.active_cdp_count || 0} / ${(st.cdp_endpoints || []).length}</div></div>
    <div class="card"><span class="section-label">Modelo Travado</span><div class="mono" style="font-weight:700;color:var(--accent-yellow);">${escapeHtml(st.default_model || 'veo_3_1_i2v_lite_low_priority')}</div></div>
    <div class="card"><span class="section-label">Jobs na Fila</span><div style="font-weight:800;font-size:15px;color:var(--accent-green);">${STATE.jobs.length}</div></div>
  `;
  const list = document.getElementById('jobs-list');
  if (!STATE.jobs.length) {
    list.innerHTML = '<div style="color:var(--text-muted);">Nenhum job na fila ainda.</div>';
    return;
  }
  list.innerHTML = STATE.jobs.map((j) => `
    <div class="card" style="background:var(--bg-elevated);">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
        <div><strong>${escapeHtml(j.id)}</strong> · ${escapeHtml(j.title)} <span class="pill ${j.status === 'failed' ? 'pill-red' : 'pill-green'}">${escapeHtml(j.status)}</span></div>
      </div>
      <div style="color:var(--text-secondary);font-size:12px;margin-top:5px;">${escapeHtml(j.progress || '')}</div>
      <div style="display:flex;gap:5px;flex-wrap:wrap;margin-top:7px;">
        ${(j.items || []).slice(0, 12).map((it) => `<span class="pill">${escapeHtml(it.label)}: ${escapeHtml(it.status)}</span>`).join('')}
      </div>
    </div>
  `).join('');
}

function renderCdpProbe(endpoints) {
  const el = document.getElementById('cdp-probe-list');
  if (!el) return;
  el.innerHTML = endpoints.map((ep) => {
    const badge = ep.reachable ? `<span class="pill pill-green">ONLINE (${ep.tabs} abas)</span>` : `<span class="pill pill-red">OFFLINE</span>`;
    return `<div style="display:flex;justify-content:space-between;padding:5px 0;border-bottom:1px solid var(--border-subtle);"><span>${escapeHtml(ep.cdp_url)}</span>${badge}</div>`;
  }).join('');
}

async function loadSettings() {
  const r = await fetch('/api/settings');
  const data = await r.json();
  if (!data.ok) return;
  const s = data.settings;
  document.getElementById('cfg-cdp-ports').value = (s.cdp_ports || []).join(', ');
  document.getElementById('cfg-output-dir').value = s.output_dir || '';
  document.getElementById('cfg-webhook-url').value = s.webhook_url || '';
  document.getElementById('cfg-hub-url').value = s.hub_upload_url || '';
  document.getElementById('cfg-pilot-first').checked = !!s.pilot_first_required;
  document.getElementById('cfg-allow-paid').checked = !!s.allow_paid_model;
}

async function saveSettings() {
  const payload = {
    cdp_ports: document.getElementById('cfg-cdp-ports').value,
    output_dir: document.getElementById('cfg-output-dir').value,
    webhook_url: document.getElementById('cfg-webhook-url').value,
    hub_upload_url: document.getElementById('cfg-hub-url').value,
    pilot_first_required: document.getElementById('cfg-pilot-first').checked,
    allow_paid_model: document.getElementById('cfg-allow-paid').checked,
  };
  const r = await fetch('/api/settings', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
  const data = await r.json();
  if (data.ok) {
    showToast('⚙️ Configurações salvas!');
    await refreshEngineAndJobs();
  }
}

window.addEventListener('DOMContentLoaded', async () => {
  await Promise.all([loadVirals(), loadAssets(), loadBoard(), loadSettings(), refreshEngineAndJobs()]);
  renderViralBank();
  renderPinnedChips();
});
