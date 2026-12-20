// flow-core.js — MAIN world bridge for Google Flow (v0.5.4-clean).
// Uses native window.grecaptcha.enterprise.execute directly (no Object.defineProperty injection).
// Key capabilities:
//  - CHUNK_MAX up to 23 takes in eb1hJf (default chunk = 4 per reCAPTCHA token)
//  - 120000ms timeout on eb1hJf / ogiZ0b / nprQif / MZZa6b / YhhmEf / agJzFb
//  - Per-row error parsing (rowErr): 1 failed slot does not discard valid opIds in the batch
//  - Sliding-window reCAPTCHA pacer: <= 4 tokens per 15.5s per tab/account
//  - Coalesced batch jwpduf status polling + selective as29s fallback
//  - Web Lock keepawake against background tab throttling (Windows / macOS / Linux)
(function () {
  const protocol = 'zerum-candidate-core-v1';
  if (window.__zerumCandidateCoreV1) {
    if (window.__zerumCandidateCoreV1.protocol !== protocol) throw new Error('CORE_CANDIDATA_INCOMPATIVEL');
    if (
      window.__zerumCandidateCoreV1.v === '0.5.4-clean' &&
      window.__zerumCandidateCoreV1.maxVideoBatch === 23 &&
      window.__zerumCandidateCoreV1.eb1hJfTimeout === 120000
    ) {
      return;
    }
  }
  const U = () => crypto.randomUUID().toUpperCase();
  const SEED = () => Math.floor(Math.random() * 2147483647);
  const RID = () => Math.floor(1000000 + Math.random() * 8000000);
  const W = () => window.WIZ_global_data || {};
  const CONTA = () => (location.pathname.match(/^\/u\/\d+/) || [''])[0];
  const PROJ_URL = () => (location.href.match(/project\/([0-9a-fA-F\-]{36})/) || [])[1] || '';
  const clean = (t) => (t || '').replace(/\\+u([0-9a-fA-F]{4})/g, (m, h) => String.fromCharCode(parseInt(h, 16))).replace(/\\+\//g, '/');
  const uuids = (t) => Array.from(new Set(clean(t).match(/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/g) || []));
  const erro = (t) => {
    if (t.indexOf('UNUSUAL_ACTIVITY') !== -1 || /recaptcha evaluation failed/i.test(t)) return 'INCOMUM';
    const m = t.match(/PUBLIC_ERROR_[A-Z_]+/); if (m) return m[0];
    if (/PER_MODEL_DAILY_QUOTA|DAILY_QUOTA_REACHED|QUOTA_EXCEEDED/i.test(t)) return 'COTA';
    if (/TOO_MUCH_TRAFFIC|RESOURCE_EXHAUSTED/.test(t)) return 'TRAFEGO';
    return '';
  };
  function uploadId(t) { try { const line = t.split('\n').find(x => x.startsWith('[[\"wrb.fr\"')); const rows = JSON.parse(line); const row = rows.find(x => x[1] === 'maseQ'); const payload = JSON.parse(row[2]); const id = payload[0]?.[0]; return /^[0-9a-f-]{36}$/i.test(id) ? id : ''; } catch { return ''; } }
  function rpcPayload(text, rpc) {
    for (const line of text.split('\n')) {
      if (!line.trim().startsWith('[')) continue;
      try { for (const row of JSON.parse(line)) if (row[0] === 'wrb.fr' && row[1] === rpc && typeof row[2] === 'string') return JSON.parse(row[2]); } catch {}
    }
    return null;
  }
  function siteKey() {
    for (const s of document.querySelectorAll('script[src*="recaptcha"]')) { const m = s.src.match(/[?&]render=([^&]+)/); if (m && m[1] !== 'explicit') return m[1]; }
    try { const c = window.___grecaptcha_cfg && window.___grecaptcha_cfg.clients; for (const k in c) { const st = JSON.stringify(c[k], (kk, v) => (typeof v === 'object' && v && v.window ? undefined : v)); const m = st && st.match(/"sitekey":"([^"]+)"/); if (m) return m[1]; } } catch (e) {}
    return '';
  }

  // Keepawake Web Lock to prevent background tab throttling
  try {
    if (navigator.locks && typeof navigator.locks.request === 'function') {
      navigator.locks.request('flow-turbo-keepawake', () => new Promise(() => {})).catch(() => {});
    }
  } catch (e) {}

  // Sliding-window reCAPTCHA limiter: max 4 tokens per 15.5s per tab/account
  const _tokenTimestamps = [];
  const MAX_TOKENS_JANELA = 4;
  const JANELA_TOKENS_MS = 15500;

  function execOriginal() {
    const ex = window.grecaptcha && window.grecaptcha.enterprise && window.grecaptcha.enterprise.execute;
    if (typeof ex === 'function') {
      try {
        const src = Function.prototype.toString.call(ex);
        if (!src.includes('extension_hijack_detected')) {
          return ex.bind(window.grecaptcha.enterprise);
        }
      } catch (e) {}
    }
    return null;
  }
  async function token(action) {
    const ex = execOriginal(); if (!ex) throw new Error('SEM_RECAPTCHA_EXEC');
    const g = window.grecaptcha && window.grecaptcha.enterprise; if (!g) throw new Error('SEM_RECAPTCHA');
    while (true) {
      const agora = Date.now();
      while (_tokenTimestamps.length > 0 && (agora - _tokenTimestamps[0]) >= JANELA_TOKENS_MS) {
        _tokenTimestamps.shift();
      }
      if (_tokenTimestamps.length < MAX_TOKENS_JANELA) {
        _tokenTimestamps.push(agora);
        break;
      }
      const esperaMs = Math.max(250, JANELA_TOKENS_MS - (agora - _tokenTimestamps[0]) + 150);
      await new Promise((r) => setTimeout(r, esperaMs));
    }
    await Promise.race([new Promise((r) => g.ready(r)), new Promise((_, j) => setTimeout(() => j(new Error('RECAPTCHA_TIMEOUT')), 12000))]);
    const t = await Promise.race([ex(siteKey(), { action }), new Promise((_, reject) => setTimeout(() => reject(new Error('RECAPTCHA_EXEC_TIMEOUT')), 12000))]);
    if (!t || t.length < 100) throw new Error('TOKEN_VAZIO');
    return t;
  }
  let bound = null;
  function bind(c) { bound = c; }
  async function batch(rpc, inner, proj) {
    const allowCrossProj = (rpc === 'jwpduf' || rpc === 'as29s' || rpc === 'nzlxg' || rpc === 'HTrJv');
    if (bound && !allowCrossProj) { const i = info(); if (i.email.toLowerCase() !== bound.accountId.toLowerCase() || i.projeto !== bound.projectId || i.conta !== bound.accountPath || (proj && proj !== bound.projectId)) throw new Error('CONTA_OU_PROJETO_MUDOU'); }
    const w = W(); const P = proj; if (!P || (!allowCrossProj && P !== PROJ_URL())) throw new Error('PROJETO_DIVERGENTE'); const C = CONTA();
    const url = C + '/_/AiSandboxAngularFrontend/data/batchexecute?rpcids=' + rpc + '&source-path=' + encodeURIComponent(C + (P ? '/project/' + P : '/'))
      + '&bl=' + encodeURIComponent(w.cfb2h) + '&f.sid=' + encodeURIComponent(w.FdrFJe) + '&hl=en&_reqid=' + RID() + '&rt=c';
    const body = 'f.req=' + encodeURIComponent(JSON.stringify([[[rpc, JSON.stringify(inner), null, 'generic']]])) + '&at=' + encodeURIComponent(w.SNlM0e) + '&';
    return await new Promise((res) => {
      const x = new XMLHttpRequest(); x.open('POST', url, true);
      x.setRequestHeader('X-Same-Domain', '1'); x.setRequestHeader('Content-Type', 'application/x-www-form-urlencoded;charset=utf-8');
      x.timeout = (rpc === 'agJzFb' || rpc === 'ogiZ0b' || rpc === 'eb1hJf' || rpc === 'nprQif' || rpc === 'YhhmEf' || rpc === 'MZZa6b') ? 120000 : rpc === 'as29s' ? 20000 : 30000;
      x.ontimeout = () => res({ s: 0, t: 'TIMEOUT_AMBIGUO' });
      x.onabort = () => res({ s: 0, t: 'ABORT_AMBIGUO' });
      x.withCredentials = true;
      x.onload = () => res({ s: x.status, t: x.responseText || '' });
      x.onerror = () => res({ s: 0, t: 'onerror' });
      x.send(body);
    });
  }
  const CTX = (proj, tk) => [null, 22, null, null, null, proj, null, null, null, null, [tk, 1]];
  function info() {
    const el = [...document.querySelectorAll('[aria-label]')].find((x) => /@/.test(x.getAttribute('aria-label') || '') && /Google/.test(x.getAttribute('aria-label') || ''));
    const email = el ? ((el.getAttribute('aria-label').match(/[\w.+-]+@[\w.-]+/) || [])[0] || '') : '';
    const projects = [...document.querySelectorAll('a[href]')].map(a=>a.href).filter(h=>{try{const u=new URL(h);return u.origin===location.origin && /^\/(?:u\/\d+\/)?project\/[a-f0-9-]{36}\/?$/i.test(u.pathname);}catch{return false;}});
    const hasNativeExec = !!execOriginal();
    return { email, projects:[...new Set(projects)], projeto: PROJ_URL(), conta: CONTA(), armadilha: hasNativeExec, nativeRecaptcha: hasNativeExec, recaptcha: !!(window.grecaptcha && window.grecaptcha.enterprise), wiz: !!W().SNlM0e };
  }
  async function credito(proj) {
    const r = await batch('nzlxg', [], proj); const m = r.t.match(/"nzlxg","\[(\d+)/);
    return { s: r.s, creditos: m ? parseInt(m[1]) : null };
  }
  async function catalogo(proj) {
    const r = await batch('HTrJv', [], proj), payload = rpcPayload(r.t, 'HTrJv');
    const root = Array.isArray(payload?.[0]) ? payload[0] : payload;
    const families = Array.isArray(root?.[4]) ? root[4] : null;
    if (r.s !== 200 || erro(r.t) || !families) return { ok: false, s: r.s, erro: erro(r.t) || 'CATALOGO_ATUAL_ILEGIVEL' };
    const models = [];
    for (const family of families) for (const u of Array.isArray(family?.[1]) ? family[1] : []) {
      if (!Array.isArray(u) || typeof u[0] !== 'string') continue;
      const costs = {};
      for (const pair of Array.isArray(u[4]) ? u[4] : []) {
        const cost = pair?.[1]?.[0]?.[1];
        if ([1, 2, 3].includes(pair?.[0])) costs[pair[0]] = typeof cost === 'number' && Number.isFinite(cost) && cost >= 0 ? cost : null;
      }
      models.push({ key: u[0], family: family[3], displayName: family[0], costs,
        requirements: (Array.isArray(u[7]?.[0]) ? u[7][0] : []).map(g => Array.isArray(g?.[0]) ? g[0] : []),
        outputsAudio: u[10] === true, duration: u[16],
        aspects: Array.isArray(u[12]?.[0]) ? u[12][0] : [], resolutions: Array.isArray(u[23]?.[0]) ? u[23][0] : [] });
    }
    return { ok: true, s: r.s, models, accountTier: null };
  }
  async function catalogoImagem(proj) {
    const r = await batch('HTrJv', [], proj), payload = rpcPayload(r.t, 'HTrJv');
    const root = Array.isArray(payload?.[0]) ? payload[0] : payload;
    const families = Array.isArray(root?.[5]) ? root[5] : null;
    if (r.s !== 200 || erro(r.t) || !families) return { ok: false, s: r.s, erro: erro(r.t) || 'CATALOGO_IMAGEM_ILEGIVEL' };
    const models = [];
    for (const f of families) {
      if (!Array.isArray(f) || typeof f[0] !== 'string') continue;
      const aliases = (Array.isArray(f[4]) ? f[4] : []).map(a => Array.isArray(a) ? a[0] : a).filter(a => typeof a === 'string');
      for (const u of Array.isArray(f[1]) ? f[1] : []) if (Array.isArray(u) && typeof u[0] === 'string') models.push({ key: u[0], displayName: f[0], aliases, slug: typeof f[3] === 'string' ? f[3] : '' });
    }
    return { ok: true, s: r.s, models };
  }
  function contextoUpload(proj) {
    const i = info();
    if (!proj || proj !== i.projeto) throw new Error('PROJETO_DIVERGENTE');
    if (bound && (i.email.toLowerCase() !== bound.accountId.toLowerCase() || i.projeto !== bound.projectId || i.conta !== bound.accountPath)) throw new Error('CONTA_OU_PROJETO_MUDOU');
  }
  async function subirVideo(b64, mime, nome, proj) {
    contextoUpload(proj);
    if (mime !== 'video/mp4') throw new Error('UPLOAD_MIME_NAO_SUPORTADO');
    if (typeof b64 !== 'string' || !b64.length || b64.length % 4 || !/^[A-Za-z0-9+/]+={0,2}$/.test(b64)) throw new Error('UPLOAD_BASE64_INVALIDO');
    const chunks = [];
    for (let offset = 0; offset < b64.length; offset += 4 * 16384) {
      const text = atob(b64.slice(offset, offset + 4 * 16384));
      const bytes = new Uint8Array(text.length);
      for (let i = 0; i < text.length; i++) bytes[i] = text.charCodeAt(i);
      chunks.push(bytes);
    }
    const blob = new Blob(chunks, { type: mime });
    const xsrf = W().SNlM0e;
    if (!xsrf) throw new Error('UPLOAD_SEM_XSRF');
    const headers = { 'X-Framework-Xsrf-Token': xsrf, Slug: encodeURIComponent(nome || 'video.mp4') };
    const authUser = (CONTA().match(/^\/u\/(\d+)$/) || [])[1];
    if (authUser && authUser !== '0') headers['X-Goog-AuthUser'] = authUser;
    const send = (url, body, extra) => {
      contextoUpload(proj);
      return new Promise(resolve => {
        const x = new XMLHttpRequest(); x.open('POST', url, true); x.withCredentials = true; x.timeout = 20000;
        for (const [k, v] of Object.entries({ ...headers, ...extra })) x.setRequestHeader(k, v);
        const uncertain = () => resolve({ s: 0, t: '', status: '', url: '' });
        x.onerror = uncertain; x.ontimeout = uncertain; x.onabort = uncertain;
        x.onload = () => resolve({ s: x.status, t: x.responseText || '', status: x.getResponseHeader('X-Goog-Upload-Status') || '', url: x.getResponseHeader('X-Goog-Upload-URL') || '' });
        try { x.send(body); } catch { uncertain(); }
      });
    };
    const fail = (r, fallback) => ({ ok: false, s: r.s, erro: erro(r.t) || (r.s === 429 ? 'COTA_HTTP_429' : fallback), state: r.s === 0 || r.s === 408 || r.s >= 500 || (r.s >= 200 && r.s < 300) ? 'unknown' : 'failed' });
    const start = await send('/upload/v1/flow/upload/video/' + proj + (authUser && authUser !== '0' ? '?authuser=' + authUser : ''), '', {
      'X-Goog-Upload-Protocol': 'resumable', 'X-Goog-Upload-Command': 'start',
      'X-Goog-Upload-Header-Content-Length': String(blob.size),
    });
    if (start.s !== 200 || start.status !== 'active' || !start.url) return fail(start, 'UPLOAD_INICIO_INCERTO');
    let url;
    try { url = new URL(start.url, location.href); } catch { return fail(start, 'UPLOAD_URL_INVALIDA'); }
    if (url.protocol !== 'https:' || url.origin !== new URL(location.href).origin) return fail(start, 'UPLOAD_ORIGEM_NAO_VALIDADA');
    let result;
    try { result = await send(url.href, blob, { 'Content-Type': mime, 'X-Goog-Upload-Command': 'upload, finalize', 'X-Goog-Upload-Offset': '0' }); }
    catch { return fail({ s: 0, t: '' }, 'UPLOAD_CONTEXTO_MUDOU_APOS_INICIO'); }
    if (result.s < 200 || result.s >= 300 || result.status !== 'final') return fail(result, 'UPLOAD_FINAL_INCERTO');
    let data; try { data = JSON.parse(result.t); } catch { return fail(result, 'UPLOAD_RESPOSTA_INVALIDA'); }
    const basename = v => typeof v === 'string' ? v.split('/').pop() : '';
    const media = basename(data?.media?.name);
    const id = data?.mediaId != null ? basename(data.mediaId) : media;
    if (typeof id !== 'string' || !/^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i.test(id) || (media && media.toLowerCase() !== id.toLowerCase())) return fail(result, 'UPLOAD_SEM_ID_EXATO');
    if (erro(result.t)) return fail(result, 'UPLOAD_RECUSADO');
    return { ok: true, mediaId: id, s: result.s };
  }
  async function subir(b64, mime, nome, proj) {
    if (mime === 'video/mp4') return subirVideo(b64, mime, nome, proj);
    const P = proj; if (!P || P !== PROJ_URL()) throw new Error('PROJETO_DIVERGENTE'); const tk = await token('UPLOAD_IMAGE');
    const r = await batch('maseQ', [CTX(P, tk), b64, mime || 'image/jpeg', 1, null, null, null, null, nome || 'foto.jpg', null, U(), U()], P);
    const e = erro(r.t);
    return { ok: r.s === 200 && !e && !!uploadId(r.t), mediaId: uploadId(r.t), erro: e, s: r.s, raw: r.t.slice(0, 300) };
  }
  // imagem: refs = [mediaId,...] (i2i) or []; aspecto 2=9:16 3=16:9
  async function imagem({ prompt, refs, aspecto, modelo, proj }) {
    const P = proj; if (!P || P !== PROJ_URL()) throw new Error('PROJETO_DIVERGENTE'); const tk = await token('IMAGE_GENERATION');
    const rs = refs && refs.length ? refs.map((x) => [x, null, null, null, 1]) : null;
    const F = [null, null, rs, SEED(), aspecto || 2, modelo || 'BELUGA', null, CTX(P, tk), [[[prompt]]], null, null, null, U(), U()];
    const r = await batch('ogiZ0b', [null, [F], 1, CTX(P, tk), [U()]], P);
    const e = erro(r.t); const c = clean(r.t);
    const url = (c.match(/https?:\/\/flow-content\.google\/image\/[^"\s\\]+/) || [])[0] || '';
    const ids = uuids(r.t); const mid = (url.match(/image\/([0-9a-f-]{36})/) || [])[1] || ids[0] || '';
    return { ok: r.s === 200 && !e && !!mid, cands: ids.filter(x => ![P, ...(refs || [])].map(x => String(x).toLowerCase()).includes(x)), mediaId: url ? mid : '', url, erro: e, s: r.s, raw: e ? r.t.slice(0, 400) : '' };
  }
  // imagemLote: multiple images in 1 RPC ogiZ0b call (1 reCAPTCHA token)
  async function imagemLote(itens, proj) {
    const P = proj || PROJ_URL(); if (!P || P !== PROJ_URL()) throw new Error('PROJETO_DIVERGENTE');
    if (!Array.isArray(itens) || !itens.length) return { ok: false, items: [], erro: 'LOTE_VAZIO' };
    const tk = await token('IMAGE_GENERATION');
    const Fs = itens.map((it) => {
      const refs = it.refs || [];
      const rs = refs.length ? refs.map((x) => [x, null, null, null, 1]) : null;
      return [null, null, rs, SEED(), it.aspecto || 2, it.modelo || 'BELUGA', null, CTX(P, tk), [[[it.prompt]]], null, null, null, U(), U()];
    });
    const r = await batch('ogiZ0b', [null, Fs, 1, CTX(P, tk), [U()]], P);
    const e = erro(r.t);
    const payload = rpcPayload(r.t, 'ogiZ0b');
    const rows = Array.isArray(payload?.[0]) ? payload[0] : [];
    const items = rows.map((row) => {
      const mid = row?.[0] || '';
      const rawRow = clean(JSON.stringify(row || []));
      const url = (rawRow.match(/https?:\/\/flow-content\.google\/image\/[^"\s\\]+/) || [])[0] || '';
      return { ok: !!mid && !e, mediaId: mid, url, cands: mid ? [mid] : [] };
    });
    return { ok: r.s === 200 && !e && items.length === itens.length && items.every(x => x.ok), items, erro: e, s: r.s, raw: e ? r.t.slice(0, 400) : '' };
  }
  // single video: r2v, i2v, interpolation (img + imgFim), t2v; aspecto 1=9:16 2=16:9
  async function video({ tipo, prompt, refs, img, imgFim, modelo, aspecto, proj }) {
    const P = proj; if (!P || P !== PROJ_URL()) throw new Error('PROJETO_DIVERGENTE');
    const validId = x => typeof x === 'string' && /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i.test(x);
    if ((!tipo || tipo === 'i2v') && !validId(img)) {
      tipo = (Array.isArray(refs) && refs.some(validId)) ? 'r2v' : 't2v';
    }
    if (!['r2v', 'i2v', 't2v', 'interpolation'].includes(tipo)) throw new Error('TIPO_VIDEO_INVALIDO');
    if (typeof modelo === 'string') {
      if (tipo === 't2v' && modelo.includes('_i2v_')) modelo = modelo.replace('_i2v_', '_t2v_');
      else if (tipo === 'r2v' && modelo.includes('_i2v_')) modelo = modelo.replace('_i2v_', '_r2v_');
      else if (tipo === 'i2v' && modelo.includes('_t2v_')) modelo = modelo.replace('_t2v_', '_i2v_');
    }
    if (typeof modelo !== 'string' || !/^[a-z0-9_]{3,80}$/.test(modelo)) throw new Error('MODELO_VIDEO_INVALIDO');
    if (tipo === 'interpolation' ? (!validId(img) || !validId(imgFim) || refs?.length) : imgFim != null) throw new Error('QUADRO_FINAL_REQUER_INTERPOLATION');
    const tk = await token('VIDEO_GENERATION'); const A = aspecto || 1; let rpc, inner;
    if (tipo === 'r2v') {
      rpc = 'MZZa6b'; const M = modelo;
      inner = [[[[null, null, [[[prompt]]]], (refs || []).map((x) => [null, x]), M, A, null, [null, null, null, null, U(), U()]]], CTX(P, tk), [U(), 1]];
    } else if (tipo === 'interpolation') {
      rpc = 'nprQif';
      inner = [[[[null, null, [[[prompt]]]], modelo, A, null, [null, img], [null, imgFim], [null, null, null, null, U(), U()]]], CTX(P, tk), [U(), 2]];
    } else if (tipo === 'i2v') {
      rpc = 'eb1hJf'; const M = modelo;
      inner = [[[[null, null, [[[prompt]]]], M, A, null, [null, img, null, null, null, [0, null, 1, 1]], [null, null, null, null, U(), U()]]], CTX(P, tk), [U(), 2]];
    } else {
      rpc = 'YhhmEf'; const M = modelo;
      inner = [[[[null, null, [[[prompt]]]], M, A, null, [null, null, null, null, U(), U()]]], CTX(P, tk), [U(), 2]];
    }
    const r = await batch(rpc, inner, P); const e = erro(r.t); const ids = uuids(r.t);
    const fora = new Set([P, img, imgFim, ...(refs || [])].filter(Boolean).map((x) => String(x).toLowerCase()));
    const cands = ids.filter((x) => !fora.has(x));
    return { ok: r.s === 200 && !e && cands.length >= 1, videoId: '', cands, fluxoId: ids[0] || '', erro: e, s: r.s, rpc, raw: e ? r.t.slice(0, 400) : '' };
  }
  // videoLote: packs up to CHUNK_MAX=23 (default 4) per eb1hJf RPC call with per-row error isolation
  async function videoLote(itens, proj, chunkMaxOverride) {
    const P = proj || PROJ_URL(); if (!P || P !== PROJ_URL()) throw new Error('PROJETO_DIVERGENTE');
    if (!Array.isArray(itens) || !itens.length) return { ok: false, items: [], erro: 'LOTE_VAZIO' };
    const validId = x => typeof x === 'string' && /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i.test(x);

    async function _dispararUm(it) {
      const imgId = it.img || it.first_frame_id || undefined;
      const imgFimId = it.imgFim || it.last_frame_id || undefined;
      const hasStart = validId(imgId);
      const hasEnd = validId(imgFimId);
      const tipo = (hasStart && hasEnd) ? 'interpolation' : (hasStart ? 'i2v' : ((Array.isArray(it.refs) && it.refs.some(validId)) ? 'r2v' : 't2v'));
      const r = await video({
        tipo,
        prompt: it.prompt,
        refs: (hasStart && hasEnd) ? [] : (it.refs || []),
        img: hasStart ? imgId : undefined,
        imgFim: (hasStart && hasEnd) ? imgFimId : undefined,
        modelo: it.modelo || (tipo === 'interpolation' ? 'veo_3_1_interpolation_lite_low_priority' : 'veo_3_1_i2v_lite_low_priority'),
        aspecto: it.aspecto || 1,
        proj: P
      });
      return {
        ok: !!(r && r.ok && r.cands && r.cands.length),
        mediaId: (r.cands && r.cands[0]) || '',
        workflowId: r.fluxoId || '',
        cands: r.cands || [],
        erro: r.erro || '',
        raw: r.raw || ''
      };
    }

    const CHUNK_MAX = Math.min(23, Math.max(1, Number(chunkMaxOverride) || 4));
    const finalItems = new Array(itens.length);
    let lastErr = '';
    let lastRaw = '';

    for (let start = 0; start < itens.length; start += CHUNK_MAX) {
      const slice = itens.slice(start, start + CHUNK_MAX);
      if (slice.some(it => !validId(it.img || it.first_frame_id) || validId(it.imgFim || it.last_frame_id))) {
        for (let k = 0; k < slice.length; k++) {
          const r1 = await _dispararUm(slice[k]);
          finalItems[start + k] = r1;
          if (r1.erro) lastErr = r1.erro;
          if (r1.raw) lastRaw = r1.raw;
          if (r1.erro === 'INCOMUM' || r1.erro === 'TRAFEGO') break;
        }
        if (lastErr === 'INCOMUM' || lastErr === 'TRAFEGO') break;
        continue;
      }

      const tk = await token('VIDEO_GENERATION');
      const reqs = slice.map((it) => {
        const M = it.modelo || 'veo_3_1_i2v_lite_low_priority';
        const A = it.aspecto || 1;
        const img = it.img || it.first_frame_id;
        return [[null, null, [[[it.prompt]]]], M, A, null, [null, img, null, null, null, [0, null, 1, 1]], [null, null, null, null, U(), U()]];
      });
      const inner = [reqs, CTX(P, tk), [U(), 2]];
      const r = await batch('eb1hJf', inner, P);
      const globalErr = erro(r.t);
      if (globalErr || r.s !== 200) {
        lastRaw = (r.t || '').replace(/\s+/g, ' ').slice(0, 300);
      }
      const payload = rpcPayload(r.t, 'eb1hJf');
      const rows = Array.isArray(payload?.[2]) ? payload[2] : [];
      const fora = new Set([P, ...slice.map(it => it.img || it.first_frame_id)].filter(Boolean).map(x => String(x).toLowerCase()));

      let aceitosNoBloco = 0;
      for (let k = 0; k < slice.length; k++) {
        const row = rows[k];
        const rowStr = row ? JSON.stringify(row) : '';
        const rowErr = erro(rowStr);
        const wfId = row?.[0] || '';
        const mid = row?.[3]?.[4] || '';
        const rowUuids = row ? uuids(rowStr).filter(x => !fora.has(String(x).toLowerCase())) : [];
        const cands = Array.from(new Set([mid, ...rowUuids, wfId].filter(Boolean)));
        if (cands.length > 0 && !rowErr) {
          aceitosNoBloco++;
          finalItems[start + k] = { ok: true, mediaId: mid || cands[0] || '', workflowId: wfId, cands, erro: '' };
        } else {
          const errItem = rowErr || globalErr || 'SLOT_VAZIO_NO_LOTE';
          if (errItem) lastErr = errItem;
          finalItems[start + k] = { ok: false, mediaId: '', workflowId: wfId, cands: [], erro: errItem };
        }
      }
      if (aceitosNoBloco === 0 && (globalErr === 'INCOMUM' || globalErr === 'TRAFEGO')) {
        lastErr = globalErr;
        break;
      }
    }

    for (let i = 0; i < itens.length; i++) {
      if (!finalItems[i]) finalItems[i] = { ok: false, mediaId: '', workflowId: '', cands: [], erro: lastErr || 'NAO_DISPARADO' };
    }
    const allOk = finalItems.length === itens.length && finalItems.every(x => x && x.ok && Array.isArray(x.cands) && x.cands.length > 0);
    return { ok: allOk, items: finalItems, erro: allOk ? '' : (lastErr || 'FALHA_PARCIAL_LOTE'), raw: allOk ? '' : lastRaw, s: 200 };
  }
  async function texto({ prompt, sistema, partes, modelo, proj }) {
    const tk = await token('TEXT_GENERATION');
    const conteudo = [[String(prompt || '')]].concat((partes || []).map((x) => [null, [x.mime, x.b64]]));
    const req = [modelo || 'gemini-3-flash-preview', null, null, null, null, null, null, null, null, [[conteudo, 'user']], null, sistema ? [[[String(sistema)]]] : null, null, null, null, [tk, 1]];
    const r = await batch('agJzFb', req, proj); let e = erro(r.t);
    let txt = '';
    try { const l = r.t.split('\n').find((x) => x.startsWith('[["wrb.fr"')); const inn = JSON.parse(JSON.parse(l)[0][2]); for (const p of inn[3][0][1][0]) if (p && typeof p[0] === 'string' && !p[4]) txt += p[0]; } catch (er) {}
    if (!txt && !e && r.s === 200) {
      for (const line of r.t.split('\n')) {
        try { for (const row of JSON.parse(line)) {
          if (row?.[0] !== 'wrb.fr' || row?.[1] !== 'agJzFb') continue;
          const payload = typeof row[2] === 'string' ? JSON.parse(row[2]) : null;
          if (Array.isArray(row[5]) && row[5].length === 1 && row[5][0] === 3 || Array.isArray(payload) && payload.length === 1 && payload[0] === 3) e = 'FLOW_TEXT_CODE_3';
        } } catch {}
      }
    }
    return { ok: r.s === 200 && !e && !!txt, texto: txt, erro: e || (txt ? '' : 'SEM_TEXTO'), s: r.s, raw: txt ? '' : r.t.slice(0, 300) };
  }
  // Coalesced BatchCheckAsyncVideoGenerationStatus (jwpduf) + selective as29s fallback
  async function status(itens, proj) {
    const out = {};
    const videos = itens.filter(it => it.tipo === 'video');
    const videosProntosSemUrl = new Set();
    let jwpdufOk = false;
    if (videos.length) {
      try {
        const r = await batch('jwpduf', [null, null, videos.map(it => [it.id])], proj);
        const rows = rpcPayload(r.t, 'jwpduf')?.[2];
        if (r.s === 200 && Array.isArray(rows)) {
          jwpdufOk = true;
          for (const media of rows) {
            const it = videos.find(it => media?.[0] === it.id);
            if (!it || media?.[1] !== proj) continue;
            const generation = media?.[5]?.[8], generationCode = generation?.[0];
            const encoded = clean(JSON.stringify(media));
            const urls = encoded.match(/https?:[^"\s]+/g) || [];
            const url = urls.find(value => { try { const u = new URL(value); return u.protocol === 'https:' && u.hostname === 'flow-content.google' && u.pathname === '/video/' + it.id; } catch { return false; } }) || '';
            const falhou = [4, 5, 7].includes(generationCode);
            if (!falhou && !url && ![1, 2, 6].includes(generationCode)) {
              videosProntosSemUrl.add(it.id);
              continue;
            }
            const codigo = String(generationCode ?? '');
            const errStr = falhou ? (String(generation?.[1]?.[1] || '').match(/PUBLIC_ERROR_[A-Z_]+/) || [])[0] || (generationCode === 5 ? 'MEDIA_GENERATION_CANCELED' : 'MEDIA_GENERATION_STATUS_FAILED') : '';
            const estado = falhou ? 'falhou' : url ? 'pronto' : generationCode === 6 ? 'fila_google' : 'gerando';
            out[it.id] = { verified: true, pronto: !!url && !falhou, url: falhou ? '' : url, mediaType: 'video', falhou, sumiu: false, estado, codigo, erro: errStr, s: r.s, fonte: 'generation-status' };
          }
          for (const vIt of videos) {
            if (!out[vIt.id] && !videosProntosSemUrl.has(vIt.id)) {
              out[vIt.id] = { verified: false, pronto: false, url: '', mediaType: 'video', falhou: false, sumiu: true, estado: 'workflow_id_ignorado', codigo: '5', erro: '', s: 200 };
            }
          }
        }
      } catch {}
    }
    await Promise.all(itens.filter(it => !out[it.id] && (it.tipo !== 'video' || !jwpdufOk || videosProntosSemUrl.has(it.id))).map(async (it) => {
      const r = await batch('as29s', [it.id], proj); const c = clean(r.t);
      const media = rpcPayload(r.t, 'as29s');
      const exact = media?.[0] === it.id && media?.[1] === proj;
      const isImage = exact && Array.isArray(media[6]), isVideo = exact && Array.isArray(media[7]);
      const mediaType = isImage !== isVideo ? (isVideo ? 'video' : 'image') : '';
      const url = (c.match(new RegExp('https?://flow-content\\.google/' + (it.tipo || 'video') + '/' + it.id + '[^"\\s\\\\]*')) || [])[0] || '';
      const codigo = (c.match(/"as29s",null,null,null,\[(\d+)\]/) || [])[1] || '';
      const naoEncontrado = (codigo === '5' || /Media not found/.test(c)) && !url;
      const falhou = /MEDIA_GENERATION_STATUS_FAILED|PUBLIC_ERROR/.test(c) && !url;
      const estado = url ? 'pronto' : falhou ? 'falhou' : naoEncontrado ? 'nao_encontrado' : exact ? 'gerando' : 'desconhecido';
      const raw = c.replace(/^\)\]\}'[\s\S]*?\n(?=\[)/, '').replace(/\s+/g, ' ').slice(0, 200);
      out[it.id] = { verified: exact, pronto: !!url, url, mediaType, falhou, sumiu: naoEncontrado, estado, codigo, raw, erro: falhou ? ((c.match(/PUBLIC_ERROR_[A-Z_]+/) || [''])[0] || 'MEDIA_GENERATION_STATUS_FAILED') : '', s: r.s };
    }));
    return out;
  }
  async function baixarBase64(url) {
    const r = await fetch(url, { credentials: 'include', signal: AbortSignal.timeout(60000) });
    if (!r.ok) return { ok: false, s: r.status, erro: 'DOWNLOAD_HTTP_' + r.status };
    const bytes = new Uint8Array(await r.arrayBuffer());
    let bin = '';
    for (let i = 0; i < bytes.length; i += 32768) {
      bin += String.fromCharCode(...bytes.subarray(i, i + 32768));
    }
    const b64 = btoa(bin);
    return { ok: true, s: 200, base64: b64, b64, mimeType: r.headers.get('content-type') || '' };
  }
  const coreObj = { protocol, v: '0.5.4-clean', maxVideoBatch: 23, eb1hJfTimeout: 120000, bind, info, credito, catalogo, catalogoImagem, token, batch, subir, imagem, imagemLote, video, videoLote, status, texto, baixarBase64 };
  window.__zerumCandidateCoreV1 = coreObj;

  // Universal window.__FLOW bridge (Python & Node.js/TypeScript compatible)
  window.__FLOW = {
    core: coreObj,
    info: () => info(),
    uploadImage: async (b64DataUrl, nome = 'frame.jpg') => {
      const p = PROJ_URL();
      const rawB64 = String(b64DataUrl || '').replace(/^data:[^;]+;base64,/, '');
      const mimeMatch = String(b64DataUrl || '').match(/^data:([^;]+);base64,/);
      const mime = mimeMatch ? mimeMatch[1] : 'image/jpeg';
      return await subir(rawB64, mime, nome, p);
    },
    generateImageBatch: async (itens) => await imagemLote(itens, PROJ_URL()),
    generateVideoBatch: async (itens, chunkMaxOverride) => await videoLote(itens, PROJ_URL(), chunkMaxOverride),
    generateImage: async (prompt, count = 1, model = 'BELUGA', ratio = '9:16', refs = []) => {
      const p = PROJ_URL();
      const aspecto = ratio === '16:9' ? 3 : 2;
      const r = await imagem({ prompt, refs: refs || [], aspecto, modelo: model || 'BELUGA', proj: p });
      const mid = r.mediaId || (Array.isArray(r.cands) && r.cands[0]) || '';
      return { ok: !!(r && r.ok && mid), mediaId: mid, images: mid ? [{ mediaId: mid, url: r.url || '' }] : [], erro: r ? r.erro : 'FALHA_IMAGEM', raw: r };
    },
    generateVideo: async (prompt, startFrameId = null, ratio = '9:16', model = 'veo_3_1_i2v_lite_low_priority', endFrameId = null, refs = []) => {
      const p = PROJ_URL();
      const aspecto = ratio === '16:9' ? 2 : 1;
      let tipo = 't2v';
      if (startFrameId && endFrameId) tipo = 'interpolation';
      else if (startFrameId) tipo = 'i2v';
      else if (refs && refs.length > 0) tipo = 'r2v';
      const r = await video({ tipo, prompt, refs: refs || [], img: startFrameId || undefined, imgFim: endFrameId || undefined, modelo: model || `veo_3_1_${tipo}_lite_low_priority`, aspecto, proj: p });
      return { ok: !!(r && r.ok && r.cands?.length), uuids: r?.cands || [], modeloUsado: model, erro: r?.erro || '', raw: r };
    },
    checkStatus: async (uuidArray = []) => {
      const p = PROJ_URL();
      const stMap = await status((uuidArray || []).map(id => ({ id: String(id), tipo: 'video' })), p);
      const items = Object.entries(stMap || {}).map(([uuid, st]) => ({ uuid, code: st.pronto ? 3 : st.falhou ? 4 : 1, url: st.url || '', estado: st.estado || '', erro: st.erro || '' }));
      return { ok: true, items, map: stMap };
    }
  };
})();
