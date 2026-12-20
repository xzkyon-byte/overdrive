/* Parity features: resource pools, cross preview, local RBAC, quota.
   Loaded after app.js; reuses $, api, post, esc, toast, openInfoModal, switchView. */
(function () {
  'use strict';

  const kindOptions = [
    ['copy', '文案库 / 文案'], ['copy_pack', '文案包'], ['audience', '定向模板'],
    ['geo', '地域包'], ['landing', '目标页面'], ['tracking', '第三方监测组'], ['deeplink', '深度链接'],
  ];
  let iamState = { authenticated: false, user: null, perms: [], bootstrap: { initialized: true } };
  let resKind = 'geo';
  let quotaCfg = null;

  function rawPost(path, body) {
    const headers = { 'Content-Type': 'application/json' };
    const token = localStorage.getItem('addesk_session');
    if (token) headers['X-Session'] = token;
    return fetch(path, { method: 'POST', headers, body: JSON.stringify(body || {}) })
      .then(async (res) => { const d = await res.json(); if (!res.ok) throw new Error(d.error || ('HTTP ' + res.status)); return d; });
  }

  function can(action) { return iamState.perms.includes('*') || iamState.perms.includes(action); }

  function jsonOf(id, fallback) {
    const el = $(id); if (!el || !el.value.trim()) return fallback || {};
    try { return JSON.parse(el.value); } catch (e) { toast('JSON 格式错误：' + e.message, 'error'); throw e; }
  }

  /* ---------------- 登录 / 引导（品牌化认证界面） ---------------- */
  const ICON = {
    user: '<svg viewBox="0 0 24 24" fill="none"><circle cx="12" cy="8" r="3.4" stroke="currentColor" stroke-width="1.7"/><path d="M4.6 20a7.4 7.4 0 0114.8 0" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"/></svg>',
    lock: '<svg viewBox="0 0 24 24" fill="none"><rect x="5" y="10.5" width="14" height="9.5" rx="2.4" stroke="currentColor" stroke-width="1.7"/><path d="M8 10.5V8a4 4 0 018 0v2.5" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"/></svg>',
    badge: '<svg viewBox="0 0 24 24" fill="none"><circle cx="12" cy="9" r="3.2" stroke="currentColor" stroke-width="1.7"/><path d="M5.5 19.5a6.5 6.5 0 0113 0" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"/></svg>',
    eye: '<svg viewBox="0 0 24 24" fill="none"><path d="M2.5 12S6 6.5 12 6.5 21.5 12 21.5 12 18 17.5 12 17.5 2.5 12 2.5 12z" stroke="currentColor" stroke-width="1.7"/><circle cx="12" cy="12" r="2.7" stroke="currentColor" stroke-width="1.7"/></svg>',
    eyeOff: '<svg viewBox="0 0 24 24" fill="none"><path d="M3 3l18 18" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"/><path d="M10.6 6.8A9.8 9.8 0 0112 6.5c6 0 9.5 5.5 9.5 5.5a15 15 0 01-3 3.4M6.3 8.2A15 15 0 002.5 12S6 17.5 12 17.5c1 0 2-.15 2.9-.4" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"/></svg>',
    shield: '<svg viewBox="0 0 24 24" fill="none"><path d="M12 3l7.5 3v5.5c0 4.4-3 8.1-7.5 9.5-4.5-1.4-7.5-5.1-7.5-9.5V6L12 3z" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round"/><path d="M9 12l2 2 4-4" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/></svg>',
    brand: '<svg viewBox="0 0 24 24" fill="none"><rect x="3" y="4" width="18" height="14" rx="3" stroke="#fff" stroke-width="1.8"/><path d="M13.4 2.8 5 13.2h5.6L9.2 21.2 18.6 9.8h-5.8l.6-7z" fill="#fff" stroke="none"/></svg>',
  };

  let iamAuthMode = null; // 'bootstrap' | 'login' | null

  function ensureAuthDom() {
    if ($('authScreen')) return $('authScreen');
    const wrap = document.createElement('div');
    wrap.className = 'auth-screen';
    wrap.id = 'authScreen';
    wrap.hidden = true;
    wrap.setAttribute('role', 'dialog');
    wrap.setAttribute('aria-modal', 'true');
    wrap.innerHTML =
      '<div class="auth-orb one"></div><div class="auth-orb two"></div>' +
      '<div class="auth-card">' +
        '<div class="lang-switch auth-lang-switch" data-lang-switch data-no-i18n role="group" aria-label="Language / 语言">' +
          '<button type="button" data-lang="zh">中文</button>' +
          '<button type="button" data-lang="en">EN</button>' +
          '<button type="button" data-lang="ja">日本語</button>' +
        '</div>' +
        '<div class="auth-brand"><div class="auth-logo">' + ICON.brand + '</div>' +
          '<div class="auth-brand-text"><h1>OVERDRIVE</h1><p>超频投放中枢 · 多平台广告投放运营</p></div></div>' +
        '<div class="auth-heading"><h2 id="authTitle"></h2><p id="authSub"></p></div>' +
        '<form class="auth-form" id="authForm">' +
          '<div class="auth-field"><span class="auth-ico">' + ICON.user + '</span>' +
            '<input class="auth-input" id="authUser" autocomplete="username" placeholder="用户名" /></div>' +
          '<div class="auth-field"><span class="auth-ico">' + ICON.lock + '</span>' +
            '<input class="auth-input" id="authPass" type="password" autocomplete="current-password" placeholder="密码" />' +
            '<button class="auth-eye" type="button" id="authEye" aria-label="显示密码">' + ICON.eye + '</button></div>' +
          '<div class="auth-field" id="authDisplayField"><span class="auth-ico">' + ICON.badge + '</span>' +
            '<input class="auth-input" id="authDisplay" placeholder="显示名（可选）" /></div>' +
          '<div class="auth-error" id="authError"></div>' +
          '<button class="auth-submit" type="submit" id="authSubmit">' +
            '<span class="auth-submit-label" id="authSubmitLabel">进入工作台</span><span class="spinner"></span></button>' +
        '</form>' +
        '<div class="auth-foot">' + ICON.shield +
          '<span>密码经加盐哈希后仅保存在实例数据库，不上传、不接触任何广告平台凭证。</span></div>' +
      '</div>';
    document.body.appendChild(wrap);
    bindAuthEvents();
    return wrap;
  }

  function bindAuthEvents() {
    const form = $('authForm');
    if (form) form.addEventListener('submit', async (e) => {
      e.preventDefault();
      if (!iamAuthMode) return;
      const u = ($('authUser') || {}).value || '';
      const p = ($('authPass') || {}).value || '';
      const d = ($('authDisplay') || {}).value || '管理员';
      const err = $('authError');
      if (err) { err.textContent = ''; err.classList.remove('show'); }
      if (!u.trim()) { authShowError('请输入用户名'); return; }
      if (p.length < 6) { authShowError('密码至少需要 6 位'); return; }
      const btn = $('authSubmit');
      if (btn) { btn.disabled = true; btn.classList.add('loading'); }
      try {
        let r;
        if (iamAuthMode === 'bootstrap') {
          r = await rawPost('/api/iam/bootstrap', { username: u, password: p, display_name: d });
          toast('管理员账号已创建', 'success');
        } else {
          r = await rawPost('/api/iam/login', { username: u, password: p });
          toast('已登录：' + r.user.username, 'success');
        }
        localStorage.setItem('addesk_session', r.token);
        await loadIam(false);
        hideAuth();
        // 登录成功后才显示后台并启动数据加载（登录前不渲染后台、不请求业务接口）
        if (typeof window.__startAuthedApp === 'function') await window.__startAuthedApp();
        else switchView((iamState.platform && iamState.platform.is_platform) ? 'platform' : 'dashboard');
      } catch (err2) {
        authShowError(err2.message || '操作失败');
        if (btn) { btn.disabled = false; btn.classList.remove('loading'); }
      }
    });
    const eye = $('authEye');
    if (eye) eye.addEventListener('click', () => {
      const inp = $('authPass'); if (!inp) return;
      const toText = inp.type === 'password';
      inp.type = toText ? 'text' : 'password';
      eye.innerHTML = toText ? ICON.eyeOff : ICON.eye;
      eye.setAttribute('aria-label', toText ? '隐藏密码' : '显示密码');
    });
    const skip = $('authSkip');
    if (skip) skip.addEventListener('click', () => hideAuth());
  }

  function authShowError(msg) {
    const err = $('authError'); if (!err) return;
    err.textContent = msg;
    err.classList.remove('show'); void err.offsetWidth; err.classList.add('show');
  }
  function hideAuth() {
    const w = $('authScreen'); if (w) w.hidden = true;
    iamAuthMode = null;
  }
  function showAuth(mode) {
    iamAuthMode = mode;
    const gate = $('bootGate'); if (gate) gate.hidden = true;
    const appRoot = $('appRoot'); if (appRoot) appRoot.hidden = true;
    const w = ensureAuthDom();
    w.hidden = false;
    const boot = mode === 'bootstrap';
    $('authTitle').textContent = boot ? '初始化管理员账号' : '欢迎回来';
    $('authSub').textContent = boot
      ? '首次使用需要创建管理员账号。之后可在「用户管理」中分配角色与权限。'
      : '登录后按你的角色使用对应功能；账号由平台管理员或本客户管理员分配。';
    $('authSubmitLabel').textContent = boot ? '创建管理员' : '进入工作台';
    $('authDisplayField').style.display = boot ? '' : 'none';
    $('authPass').placeholder = boot ? '密码（至少 6 位）' : '密码';
    const err = $('authError'); if (err) { err.textContent = ''; err.classList.remove('show'); }
    const btn = $('authSubmit'); if (btn) { btn.disabled = false; btn.classList.remove('loading'); }
    setTimeout(() => { const u = $('authUser'); if (u) u.focus(); }, 60);
  }

  async function loadIam(interactive) {
    try {
      iamState = await api('/api/iam/me');
    } catch (e) {
      if (typeof window.__resolveIamReady === 'function') window.__resolveIamReady(null);
      return null;
    }
    // 右上角全局「退出登录」：所有已登录账号（超管 / 平台运营 / 客户管理员 / 子用户）共用
    const topLogout = $('topLogoutBtn');
    if (topLogout) topLogout.hidden = !iamState.authenticated;
    if ($('iamCurrent')) {
      let who = '未登录（访客只读）';
      if (iamState.authenticated) {
        const pl = iamState.platform || {};
        const tn = iamState.tenant || null;
        if (pl.is_platform) who = (iamState.user.display_name || iamState.user.username) + ' · ' + (pl.role_label || '平台团队');
        else if (tn) who = (iamState.user.display_name || iamState.user.username) + ' · ' + tn.name + ' · ' + (iamState.user.role || '');
        else who = (iamState.user.display_name || iamState.user.username) + ' · ' + (iamState.user.role || '');
      }
      $('iamCurrent').textContent = '当前身份：' + who;
    }
    if (typeof window.platformOnIdentity === 'function') window.platformOnIdentity(iamState);
    if (typeof window.renderUsersIamHint === 'function') window.renderUsersIamHint(iamState);
    if (!iamState.authenticated) {
      // 未登录：先呈现登录屏（后台保持隐藏），不做任何业务数据加载
      if (interactive) {
        let justOut = false;
        try { justOut = sessionStorage.getItem('addesk.signed_out') === '1'; if (justOut) sessionStorage.removeItem('addesk.signed_out'); } catch (e) {}
        showAuth(!iamState.bootstrap.initialized ? 'bootstrap' : 'login');
        if (justOut) setTimeout(() => { try { toast('已退出登录', 'success'); } catch (e) {} }, 80);
      }
      if (typeof window.__resolveIamReady === 'function') window.__resolveIamReady(iamState);
      return iamState;
    }
    // 已登录：通知首屏初始化 -> 由 app.js 的 __startAuthedApp 显示后台并加载数据
    if (typeof window.__resolveIamReady === 'function') window.__resolveIamReady(iamState);
    return iamState;
  }

  /* ---------------- 资源池 ---------------- */
  async function loadResources() {
    const sel = $('resKindSel');
    if (sel && !sel.options.length) {
      sel.innerHTML = kindOptions.map(([v, l]) => `<option value="${v}">${esc(l)}</option>`).join('');
      sel.value = resKind;
      const tabs = $('resKindTabs');
      if (tabs) tabs.innerHTML = kindOptions.map(([v, l]) =>
        `<button type="button" data-res-kind="${esc(v)}"${v === resKind ? ' class="active"' : ''}>${esc(l)}</button>`).join('');
    }
    const resTabs = $('resKindTabs');
    if (resTabs) resTabs.querySelectorAll('[data-res-kind]').forEach(b => b.classList.toggle('active', b.dataset.resKind === resKind));
    try {
      const data = await api('/api/resources?kind=' + encodeURIComponent(resKind));
      const body = $('resBody');
      if (body) {
        body.innerHTML = data.resources.length ? data.resources.map(r => {
          const cfg = JSON.stringify(r.config || {});
          return `<tr><td>${r.id}</td><td>${esc(r.kind)}</td><td>${esc(r.name)}</td>` +
            `<td class="cell-clip" title="${esc(cfg)}">${esc(cfg.slice(0, 60))}</td>` +
            `<td>${can('manage.resources') ? `<button class="btn ghost tiny" data-res-del="${r.id}">删除</button>` : '—'}</td></tr>`;
        }).join('') : '<tr><td colspan="5" class="muted">暂无资源</td></tr>';
      }
      const stratBody = $('stratBody');
      if (stratBody) {
        const sd = await api('/api/strategies');
        stratBody.innerHTML = sd.strategies.length ? sd.strategies.map(s =>
          `<tr><td>${s.id}</td><td>${esc(s.name)}</td><td>${esc(s.updated_at)}</td>` +
          `<td>${can('manage.resources') ? `<button class="btn ghost tiny" data-strat-del="${s.id}">删除</button>` : '—'}</td></tr>`
        ).join('') : '<tr><td colspan="4" class="muted">暂无策略组</td></tr>';
      }
      const qd = await api('/api/quotas');
      if ($('quotaPeriod')) $('quotaPeriod').textContent = '周期 ' + qd.usage_month;
      if (qd.quotas && qd.quotas.length) {
        quotaCfg = qd.quotas[0].config || {};
        if ($('quotaMonthly')) $('quotaMonthly').value = quotaCfg.monthly_total || '';
        if ($('quotaPersonal')) $('quotaPersonal').value = quotaCfg.personal_default || '';
        if ($('quotaWhitelist')) $('quotaWhitelist').value = JSON.stringify(quotaCfg.whitelist || {});
      }
    } catch (e) { toast('加载资源失败：' + e.message, 'error'); }
  }

  async function bindResources() {
    const sel = $('resKindSel');
    if (sel) sel.addEventListener('change', () => { resKind = sel.value; loadResources(); });
    const kindTabs = $('resKindTabs');
    if (kindTabs) kindTabs.addEventListener('click', (e) => {
      const b = e.target.closest('[data-res-kind]');
      if (!b) return;
      const kind = b.dataset.resKind;
      if (!kind || kind === resKind) return;
      resKind = kind;
      if (sel) { sel.value = kind; sel.dispatchEvent(new Event('change', { bubbles: true })); }
      else loadResources();
    });
    if ($('resRefreshBtn')) $('resRefreshBtn').addEventListener('click', loadResources);
    const addForm = $('resAddForm');
    if (addForm) addForm.addEventListener('submit', async (e) => {
      e.preventDefault();
      try {
        await rawPost('/api/resources', { kind: resKind, name: $('resName').value.trim(), config: jsonOf('resConfig', {}) });
        $('resName').value = ''; $('resConfig').value = '';
        toast('资源已添加', 'success'); loadResources();
      } catch (err) { toast(err.message, 'error'); }
    });
    const stratForm = $('stratAddForm');
    if (stratForm) stratForm.addEventListener('submit', async (e) => {
      e.preventDefault();
      try {
        await rawPost('/api/strategies', { name: $('stratName').value.trim(), config: jsonOf('stratConfig', {}) });
        $('stratName').value = ''; $('stratConfig').value = '';
        toast('策略组已保存', 'success'); loadResources();
      } catch (err) { toast(err.message, 'error'); }
    });
    document.addEventListener('click', async (e) => {
      const d = e.target.closest('[data-res-del]');
      if (d) {
        try { await rawPost('/api/resources/' + d.dataset.resDel, { action: 'delete' }); toast('已删除', 'success'); loadResources(); }
        catch (err) { toast(err.message, 'error'); }
      }
      const s = e.target.closest('[data-strat-del]');
      if (s) {
        try { await rawPost('/api/strategies/' + s.dataset.stratDel + '/delete', {}); toast('已删除', 'success'); loadResources(); }
        catch (err) { toast(err.message, 'error'); }
      }
    });
    if ($('crossPreviewBtn')) $('crossPreviewBtn').addEventListener('click', async () => {
      const split = (v) => (v || '').split(/[,，\s]+/).map(s => s.trim()).filter(Boolean);
      const spec = {
        accounts: split($('crossAccounts').value),
        creatives: split($('crossCreatives').value),
        naming: $('crossNaming').value.trim(),
        max_adgroups: 30, max_ads_per_adgroup: 30,
      };
      if ($('crossUseRes') && $('crossUseRes').checked) {
        try {
          const all = await api('/api/resources');
          spec.geos = (all.resources || []).filter(r => r.kind === 'geo').map(r => r.id);
          spec.audiences = (all.resources || []).filter(r => r.kind === 'audience').map(r => r.id);
          spec.copy_packs = (all.resources || []).filter(r => r.kind === 'copy_pack').map(r => r.id);
        } catch (e) { /* ignore; cross will report unavailable */ }
      }
      try {
        const r = await rawPost('/api/resources/cross-preview', spec);
        const c = r.counts || {};
        $('crossResult').className = 'cross-result' + (r.status === 'unavailable' ? ' warn' : '');
        $('crossResult').innerHTML =
          `<div class="cross-grid">` +
          `<div><b>状态</b><span>${esc(r.status === 'unavailable' ? '数据不足' : r.status)}</span></div>` +
          `<div><b>系列</b><span>${c.series ?? '—'}</span></div>` +
          `<div><b>广告组</b><span>${c.adgroups ?? '—'}</span></div>` +
          `<div><b>广告数</b><span>${c.effective_ads ?? '—'}</span></div>` +
          `</div>` +
          (r.issues && r.issues.length ? `<ul class="cross-issues">${r.issues.map(x => `<li>${esc(x)}</li>`).join('')}</ul>` : '') +
          (r.sample && r.sample.length ? `<details><summary>预览样例（前 ${r.sample.length} 条，名称含占位符）</summary><pre class="raw-table">${esc(r.sample.map(s => s.name).join('\n'))}</pre></details>` : '') +
          `<p class="muted">${esc(r.mode)} · 不发送任何请求</p>`;
      } catch (e) { toast('预览失败：' + e.message, 'error'); }
    });
    const qForm = $('quotaForm');
    if (qForm) qForm.addEventListener('submit', async (e) => {
      e.preventDefault();
      try {
        await rawPost('/api/quotas', {
          scope: 'default',
          config: {
            monthly_total: Number($('quotaMonthly').value || 0),
            personal_default: Number($('quotaPersonal').value || 0),
            whitelist: jsonOf('quotaWhitelist', {}),
          },
        });
        toast('额度已保存', 'success');
        const d = await rawPost('/api/quota/evaluate', { requested: 1 });
        $('quotaResult').textContent = d.status === 'unavailable' ? d.reason :
          ('校验通过：' + (d.checks || []).map(c => `${c.scope} 剩余 ${c.remaining}`).join('，'));
      } catch (err) { toast(err.message, 'error'); }
    });
  }

  /* ---------------- 用户与权限（客户侧：用户组 + 子用户可见范围） ---------------- */
  let iamUsers = [];
  let userSel = new Set();

  function usersCanManage() {
    const isPlatformActor = !!(window.PLATFORM && window.PLATFORM.isPlatform)
      || !!(iamState.platform && iamState.platform.is_platform);
    return can('manage.users') && !isPlatformActor;
  }

  function syncUserBatch(canManage) {
    const bar = $('usersBatchBar');
    if (!bar) return;
    const editable = canManage === false ? [] : iamUsers
      .filter(u => u.scope !== 'platform' && u.role !== 'admin')
      .map(u => String(u.id));
    Array.from(userSel).forEach(id => { if (!editable.includes(id)) userSel.delete(id); });
    const n = userSel.size;
    bar.hidden = !(iamState.authenticated && editable.length);
    if ($('usersBatchCount')) $('usersBatchCount').textContent = '已选 ' + n + ' 条 / 可管理 ' + editable.length + ' 条';
    ['usersBatchEnable', 'usersBatchDisable', 'usersBatchDelete', 'usersBatchClear'].forEach(id => {
      const b = $(id); if (b) b.disabled = n === 0;
    });
    const all = $('usersCheckAll');
    if (all) {
      all.disabled = !editable.length;
      all.checked = n > 0 && n === editable.length;
      all.indeterminate = n > 0 && n < editable.length;
    }
  }

  function tenantFeatures() {
    const t = (iamState && iamState.tenant) || null;
    const f = (t && t.features) || {};
    const channels = (f.channel_options && f.channel_options.length) ? f.channel_options
      : (f.channels || []).map((id, i) => ({ id, label: (f.channel_labels || [])[i] || id, name: id, color: '#0a84ff' }));
    const strategies = (f.strategy_options && f.strategy_options.length) ? f.strategy_options
      : (f.strategies || []).map((key, i) => ({ key, label: (f.strategy_labels || [])[i] || key, desc: '' }));
    return { channels, strategies };
  }

  function scopeCheckHtml(kind, item, checked) {
    if (kind === 'ch') {
      return `<label class="pl-check"><input type="checkbox" data-scope-ch="${esc(item.id)}"${checked ? ' checked' : ''}>` +
        `<span class="pl-check-dot" style="background:${esc(item.color || '#0a84ff')}"></span>` +
        `<span class="pl-check-main"><b>${esc(item.label)}</b><em>${esc(item.name || item.id)}</em></span></label>`;
    }
    return `<label class="pl-check pl-check-wide"><input type="checkbox" data-scope-st="${esc(item.key)}"${checked ? ' checked' : ''}>` +
      `<span class="pl-check-main"><b>${esc(item.label)}</b><em>${esc(item.desc || item.key)}</em></span></label>`;
  }

  function renderScopeChecks(hostCh, hostSt, chList, stList) {
    const tf = tenantFeatures();
    const chSet = new Set(chList === null || chList === undefined ? tf.channels.map(c => c.id) : chList);
    const stSet = new Set(stList === null || stList === undefined ? tf.strategies.map(s => s.key) : stList);
    if (hostCh) {
      hostCh.innerHTML = tf.channels.length
        ? tf.channels.map(c => scopeCheckHtml('ch', c, chSet.has(c.id))).join('')
        : '<span class="muted iam-scope-empty">本客户暂未开通任何渠道，请联系平台管理员</span>';
    }
    if (hostSt) {
      hostSt.innerHTML = tf.strategies.length
        ? tf.strategies.map(s => scopeCheckHtml('st', s, stSet.has(s.key))).join('')
        : '<span class="muted iam-scope-empty">本客户暂未开通高级策略</span>';
    }
  }

  function collectScope(hostCh, hostSt) {
    const channels = hostCh ? [...hostCh.querySelectorAll('[data-scope-ch]:checked')].map(x => x.dataset.scopeCh) : [];
    const strategies = hostSt ? [...hostSt.querySelectorAll('[data-scope-st]:checked')].map(x => x.dataset.scopeSt) : [];
    return { channels, strategies };
  }

  function updatePermCounts() {
    const chBox = $('iamPermChannels'), stBox = $('iamPermStrategies');
    if ($('iamPermChCount') && chBox) $('iamPermChCount').textContent = `已选 ${chBox.querySelectorAll('[data-scope-ch]:checked').length} / ${chBox.querySelectorAll('[data-scope-ch]').length}`;
    if ($('iamPermStCount') && stBox) $('iamPermStCount').textContent = `已选 ${stBox.querySelectorAll('[data-scope-st]:checked').length} / ${stBox.querySelectorAll('[data-scope-st]').length}`;
  }

  function scopeText(u) {
    const tf = tenantFeatures();
    if (u.role === 'admin') return '<span class="pl-badge ok">全部权限</span>';
    const sc = u.feature_scope;
    if (!sc) return '<span class="pl-badge">跟随客户全部</span>';
    const parts = [];
    if (sc.channels) {
      const map = {}; tf.channels.forEach(c => { map[c.id] = c.label; });
      parts.push('渠道：' + (sc.channels.length ? sc.channels.map(id => map[id] || id).join(' / ') : '无'));
    }
    if (sc.strategies) {
      const map = {}; tf.strategies.forEach(s => { map[s.key] = s.label; });
      parts.push('策略：' + (sc.strategies.length ? sc.strategies.map(k => map[k] || k).join(' / ') : '无'));
    }
    return '<span class="iam-scope-tag">' + esc(parts.join(' · ')) + '</span>';
  }

  async function loadUsers() {
    const isPlatformActor = !!(window.PLATFORM && window.PLATFORM.isPlatform)
      || !!(iamState.platform && iamState.platform.is_platform);
    const canManage = can('manage.users') && !isPlatformActor;
    const roleSel = $('userRole');
    if (roleSel) {
      const subRoles = (iamState.roles || []).filter(r => r.value !== 'admin');
      roleSel.innerHTML = subRoles.map(r => `<option value="${r.value}">${esc(r.label)}</option>`).join('');
    }
    if ($('userAddWrap')) $('userAddWrap').hidden = !canManage;
    if ($('usersGroupNote')) $('usersGroupNote').hidden = isPlatformActor;
    if (canManage) renderScopeChecks($('userAddChannels'), $('userAddStrategies'), null, null);
    try {
      const data = await api('/api/iam/users');
      const body = $('usersBody');
      if (!body) return;
      iamUsers = data.users || [];
      const roles = iamState.roles || [];
      const roleLabel = v => (roles.find(r => r.value === v) || {}).label || v;
      body.innerHTML = iamUsers.length ? iamUsers.map(u => {
        const isPlatformRow = u.scope === 'platform';
        const isAdminRole = u.role === 'admin';
        const editable = canManage && !isPlatformRow && !isAdminRole;
        const ops = [];
        if (editable) {
          ops.push(`<button class="btn ghost tiny" type="button" data-iam-perm="${u.id}">权限设置</button>`);
          ops.push(`<button class="btn ghost tiny" type="button" data-iam-reset="${u.id}">重置密码</button>`);
          ops.push(`<button class="btn ghost tiny" type="button" data-user-toggle="${u.id}" data-active="${u.active ? 0 : 1}">${u.active ? '停用' : '启用'}</button>`);
          ops.push(`<button class="btn ghost tiny danger" type="button" data-iam-del="${u.id}">删除</button>`);
        } else if (canManage && isAdminRole && !isPlatformRow) {
          ops.push('<span class="muted iam-op-note">平台管理</span>');
        }
        return `<tr>` +
          `<td>${editable ? `<input type="checkbox" data-user-check="${u.id}" aria-label="选择子用户"${userSel.has(String(u.id)) ? ' checked' : ''}>` : ''}</td>` +
          `<td>${u.id}</td><td><b>${esc(u.username)}</b></td><td>${esc(u.display_name || '')}</td>` +
          `<td>${esc(isPlatformRow ? ('平台账号 · ' + (u.role || '')) : roleLabel(u.role))}</td>` +
          `<td>${isPlatformRow ? '—' : scopeText(u)}</td>` +
          `<td>${u.active ? '<span class="pl-badge ok">启用</span>' : '<span class="pl-badge warn">停用</span>'}</td>` +
          `<td class="pl-ops">${ops.length ? ops.join('') : '—'}</td></tr>`;
      }).join('') : '<tr><td colspan="8" class="muted">暂无用户</td></tr>';
      syncUserBatch(canManage);
      const quota = $('usersQuota');
      if (quota) {
        const lim = (iamState.tenant && iamState.tenant.features && iamState.tenant.features.limits) || {};
        const maxUsers = Number(lim.max_users || 0);
        const tenantUsers = iamUsers.filter(u => u.scope !== 'platform').length;
        if (iamState.tenant && !isPlatformActor) {
          quota.hidden = false;
          quota.textContent = maxUsers > 0
            ? `用户配额：已用 ${tenantUsers} / 上限 ${maxUsers}${tenantUsers >= maxUsers ? '（已达上限，如需增加请联系平台管理员调整套餐）' : ''}`
            : `用户配额：已用 ${tenantUsers} / 不限`;
        } else {
          quota.hidden = true;
        }
      }
    } catch (e) {
      if ($('usersBody')) $('usersBody').innerHTML = `<tr><td colspan="8" class="muted">${esc(e.message)}</td></tr>`;
      syncUserBatch(canManage);
    }
  }

  function openIamPerm(uid) {
    const u = iamUsers.find(x => Number(x.id) === Number(uid));
    if (!u) return;
    $('iamPermUserId').value = u.id;
    $('iamPermTitle').textContent = '子用户权限 · ' + u.username;
    const roleSel = $('iamPermRole');
    if (roleSel) {
      roleSel.innerHTML = (iamState.roles || []).filter(r => r.value !== 'admin')
        .map(r => `<option value="${r.value}">${esc(r.label)}</option>`).join('');
      roleSel.value = u.role;
    }
    const sc = u.feature_scope || {};
    renderScopeChecks($('iamPermChannels'), $('iamPermStrategies'),
      'channels' in sc ? sc.channels : null,
      'strategies' in sc ? sc.strategies : null);
    if ($('iamPermPassword')) $('iamPermPassword').value = '';
    updatePermCounts();
    $('iamPermModal').hidden = false;
  }

  async function saveIamPerm() {
    const uid = Number($('iamPermUserId').value || 0);
    if (!uid) return;
    const payload = {
      action: 'update', id: uid, role: $('iamPermRole').value,
      ...collectScope($('iamPermChannels'), $('iamPermStrategies')),
    };
    const pwd = $('iamPermPassword') ? $('iamPermPassword').value : '';
    if (pwd) payload.password = pwd;
    try {
      await rawPost('/api/iam/users', payload);
      $('iamPermModal').hidden = true;
      toast('子用户权限已保存', 'success');
      loadUsers();
    } catch (err) { toast(err.message, 'error'); }
  }

  /* ---------------- 手动设置新密码弹层（所有「重置密码」统一走这里，不再随机生成） ---------------- */
  let resetPwdSubmit = null;
  function closeResetPwdDialog() {
    const m = $('resetPwdModal'); if (m) m.hidden = true;
    resetPwdSubmit = null;
    ['resetPwdNew', 'resetPwdConfirm'].forEach(id => { const el = $(id); if (el) el.value = ''; });
    const msg = $('resetPwdMsg'); if (msg) { msg.textContent = ''; msg.className = 'msg'; }
    const btn = $('resetPwdSave'); if (btn) btn.disabled = false;
  }
  function openResetPwdDialog(opts, onSubmit) {
    const m = $('resetPwdModal'); if (!m) return;
    const o = opts || {};
    resetPwdSubmit = onSubmit;
    if ($('resetPwdTitle')) $('resetPwdTitle').textContent = o.title || '重置密码';
    if ($('resetPwdSubject')) $('resetPwdSubject').textContent = o.subject || '';
    if ($('resetPwdHint')) $('resetPwdHint').textContent = o.hint || '手动设置新密码后，旧密码立即失效，该账号已登录的会话会被强制下线；新密码不会写入审计日志。';
    if ($('resetPwdSave')) { $('resetPwdSave').textContent = o.confirmText || '确认重置'; $('resetPwdSave').disabled = false; }
    ['resetPwdNew', 'resetPwdConfirm'].forEach(id => { const el = $(id); if (el) el.value = ''; });
    const msg = $('resetPwdMsg'); if (msg) { msg.textContent = ''; msg.className = 'msg'; }
    m.hidden = false;
    setTimeout(() => { const el = $('resetPwdNew'); if (el) el.focus(); }, 30);
  }
  async function submitResetPwdDialog() {
    if (!resetPwdSubmit) return;
    const msg = $('resetPwdMsg');
    const fail = (t) => { if (msg) { msg.textContent = t; msg.className = 'msg err'; } };
    const pwd = String(($('resetPwdNew') && $('resetPwdNew').value) || '');
    const cf = String(($('resetPwdConfirm') && $('resetPwdConfirm').value) || '');
    if (pwd.trim().length < 6) return fail('新密码至少 6 位');
    if (pwd !== cf) return fail('两次输入的新密码不一致');
    const btn = $('resetPwdSave'); if (btn) btn.disabled = true;
    try {
      await resetPwdSubmit(pwd.trim());
      closeResetPwdDialog();
    } catch (e) {
      fail((e && e.message) || '重置失败，请重试');
      if (btn) btn.disabled = false;
    }
  }
  function bindResetPwdDialog() {
    const m = $('resetPwdModal'); if (!m) return;
    m.addEventListener('click', (e) => {
      if (e.target === m || e.target.closest('[data-reset-pwd-close]')) closeResetPwdDialog();
    });
    const form = $('resetPwdForm');
    if (form) form.addEventListener('submit', (e) => { e.preventDefault(); submitResetPwdDialog(); });
    if ($('resetPwdSave')) $('resetPwdSave').addEventListener('click', () => { submitResetPwdDialog(); });
    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape' && $('resetPwdModal') && !$('resetPwdModal').hidden) closeResetPwdDialog();
    });
  }
  window.openResetPwdDialog = openResetPwdDialog;
  window.closeResetPwdDialog = closeResetPwdDialog;

  async function resetSubPassword(uid) {
    const u = iamUsers.find(x => Number(x.id) === Number(uid));
    if (!u) return;
    if (typeof openResetPwdDialog !== 'function') return;
    openResetPwdDialog({
      title: '重置子用户密码',
      subject: `子用户「${u.username}」${u.display_name ? '（' + u.display_name + '）' : ''}`,
      hint: '手动设置新密码后，旧密码立即失效，该子用户会被强制重新登录；新密码不会写入审计日志。',
      confirmText: '确认重置',
    }, async (pwd) => {
      await rawPost('/api/iam/users', { action: 'reset_password', id: Number(uid), password: pwd });
      toast(`已重置子用户「${u.username}」的密码`, 'success');
      loadUsers();
    });
  }

  async function deleteSubUser(uid) {
    const u = iamUsers.find(x => Number(x.id) === Number(uid));
    if (!u) return;
    if (!window.confirm(`确定删除子用户「${u.username}」？删除后该账号将无法登录。`)) return;
    try {
      await rawPost('/api/iam/users', { action: 'delete', id: Number(uid) });
      toast('子用户已删除', 'success');
      loadUsers();
    } catch (err) { toast(err.message, 'error'); }
  }

  async function performLogout() {
    const token = localStorage.getItem('addesk_session');
    try { await rawPost('/api/iam/logout', { token }); } catch (e) { /* ignore */ }
    localStorage.removeItem('addesk_session');
    try { sessionStorage.setItem('addesk.signed_out', '1'); } catch (e) { /* ignore */ }
    // 整页重载：清空内存中的账号/客户数据并重新走启动校验闸门（登录屏），不残留上一账号界面
    location.replace(location.pathname + location.search);
  }

  function bindUsers() {
    const form = $('userAddForm');
    if (form) form.addEventListener('submit', async (e) => {
      e.preventDefault();
      const { channels, strategies } = collectScope($('userAddChannels'), $('userAddStrategies'));
      try {
        await rawPost('/api/iam/users', {
          action: 'create', username: $('userUsername').value.trim(),
          display_name: $('userDisplay').value.trim(),
          password: $('userPassword').value, role: $('userRole').value,
          channels, strategies,
        });
        $('userUsername').value = ''; $('userPassword').value = '';
        toast('子用户已创建', 'success'); loadUsers();
      } catch (err) { toast(err.message, 'error'); }
    });
    if ($('iamPermSave')) $('iamPermSave').addEventListener('click', saveIamPerm);
    const permModal = $('iamPermModal');
    if (permModal) {
      permModal.addEventListener('click', (e) => { if (e.target === permModal) permModal.hidden = true; });
      permModal.addEventListener('change', (e) => { if (e.target.matches('input[type=checkbox]')) updatePermCounts(); });
    }
    document.addEventListener('click', async (e) => {
      const bulk = e.target.closest('[data-iam-all],[data-iam-none]');
      if (bulk) {
        const kind = bulk.dataset.iamAll || bulk.dataset.iamNone;
        const on = bulk.dataset.iamAll !== undefined;
        const target = bulk.dataset.iamTarget === 'perm' ? 'iamPerm' : 'userAdd';
        const host = $(target + (kind === 'ch' ? 'Channels' : 'Strategies'));
        if (host) host.querySelectorAll('input[type=checkbox]').forEach(cb => { cb.checked = on; });
        if (target === 'iamPerm') updatePermCounts();
        return;
      }
      const closeBtn = e.target.closest('[data-iam-close]');
      if (closeBtn) { const el = $(closeBtn.dataset.iamClose); if (el) el.hidden = true; return; }
      const permBtn = e.target.closest('[data-iam-perm]');
      if (permBtn) { openIamPerm(Number(permBtn.dataset.iamPerm)); return; }
      const resetBtn = e.target.closest('[data-iam-reset]');
      if (resetBtn) { await resetSubPassword(Number(resetBtn.dataset.iamReset)); return; }
      const delBtn = e.target.closest('[data-iam-del]');
      if (delBtn) { await deleteSubUser(Number(delBtn.dataset.iamDel)); return; }
      const b = e.target.closest('[data-user-toggle]');
      if (b) {
        try {
          await rawPost('/api/iam/users', { action: 'update', id: Number(b.dataset.userToggle), active: b.dataset.active === '1' });
          loadUsers();
        } catch (err) { toast(err.message, 'error'); }
      }
    });
    if ($('iamLogoutBtn')) $('iamLogoutBtn').addEventListener('click', performLogout);
    if ($('topLogoutBtn')) $('topLogoutBtn').addEventListener('click', performLogout);

    /* 批量操作：全选 / 勾选 / 批量启用·停用·删除（逐条走现有单条接口，权限与审计不变） */
    const ub = $('usersBody');
    if (ub) ub.addEventListener('change', (e) => {
      const cb = e.target.closest('[data-user-check]');
      if (!cb) return;
      if (cb.checked) userSel.add(String(cb.dataset.userCheck));
      else userSel.delete(String(cb.dataset.userCheck));
      syncUserBatch(usersCanManage());
    });
    if ($('usersCheckAll')) $('usersCheckAll').addEventListener('change', () => {
      const on = !!$('usersCheckAll').checked;
      userSel = new Set();
      document.querySelectorAll('#usersBody [data-user-check]').forEach(cb => {
        cb.checked = on;
        if (on) userSel.add(String(cb.dataset.userCheck));
      });
      syncUserBatch(usersCanManage());
    });
    const runUserBatch = async (fn) => {
      const ids = Array.from(userSel);
      if (!ids.length) return;
      try {
        const done = await fn(ids);
        if (done) { userSel = new Set(); loadUsers(); }
      } catch (err) { toast(err.message, 'error'); loadUsers(); }
    };
    if ($('usersBatchEnable')) $('usersBatchEnable').addEventListener('click', () => runUserBatch(async (ids) => {
      for (const id of ids) await rawPost('/api/iam/users', { action: 'update', id: Number(id), active: true });
      toast('已批量启用 ' + ids.length + ' 个用户', 'success');
      return true;
    }));
    if ($('usersBatchDisable')) $('usersBatchDisable').addEventListener('click', () => runUserBatch(async (ids) => {
      for (const id of ids) await rawPost('/api/iam/users', { action: 'update', id: Number(id), active: false });
      toast('已批量停用 ' + ids.length + ' 个用户', 'success');
      return true;
    }));
    if ($('usersBatchDelete')) $('usersBatchDelete').addEventListener('click', () => runUserBatch(async (ids) => {
      if (!confirm('删除选中的 ' + ids.length + ' 个子用户？删除后这些账号将无法登录。')) return false;
      for (const id of ids) await rawPost('/api/iam/users', { action: 'delete', id: Number(id) });
      toast('已批量删除 ' + ids.length + ' 个用户', 'success');
      return true;
    }));
    if ($('usersBatchClear')) $('usersBatchClear').addEventListener('click', () => {
      userSel = new Set();
      document.querySelectorAll('#usersBody [data-user-check]').forEach(cb => { cb.checked = false; });
      syncUserBatch(usersCanManage());
    });
  }

  function boot() {
    bindResources();
    bindUsers();
    bindResetPwdDialog();
    loadIam(true);
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
  else boot();

  window.loadResources = loadResources;
  window.loadUsers = loadUsers;
  window.showAuthPreview = showAuth; // 调试用：预览 bootstrap / login 认证界面
  window.hideAuthPreview = hideAuth;
})();
