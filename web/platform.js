/* ============================================================================
   OVERDRIVE · 平台后台（平台方超管 / 平台运营）
   - 运营看板：跨客户 KPI、客户消耗排名、渠道分布、趋势、客户明细
   - 客户管理：新建客户、开通渠道/高级策略、额度上限、启停与删除
   - 客户用户：添加、启停、删除、重置密码；超级管理员可点击眼睛查看真实密码
   - 团队管理：平台同事账号（super_admin / platform_op）
   - 客户侧授权：按 /api/iam/me 返回的 platform / tenant 信息收敛导航与渠道
   ========================================================================== */
(function () {
  'use strict';

  const PLATFORM = {
    isPlatform: false, isSuperAdmin: false, canReveal: false, canManage: false,
    canManageUsers: false, isTenantAdmin: false, restricted: false,
    role: '', roleLabel: '', tenant: null,
    allowedChannels: [], allowedStrategies: [], perms: [],
    catalog: null, tab: 'dash', days: 30, data: null,
    usersTenant: null, users: [], tenantAccounts: [], unassignedAccounts: [], revealed: {},
    allUsers: [], allTenants: [], revealedAll: {}, audit: [], auditLimit: 300,
    auditTenant: '', auditTenants: [], auditScopeMeta: null,
    settings: null, settingsInfo: null, username: '', displayName: '',
    staff: [], seq: 0, formPlan: 'custom', _userId: null, _booted: false,
  };
  window.PLATFORM = PLATFORM;

  const PL_ICONS = {
    wallet: 'wallet', eye: 'eye', cursor: 'cursor', target: 'target', trend: 'trend',
    users: 'users', globe: 'globe', key: 'key', bolt: 'bolt', shield: 'shield', image: 'image',
  };

  function plIco(name, size) {
    if (typeof window.dashSvg === 'function') return window.dashSvg(PL_ICONS[name] || name, size || 18);
    return '';
  }

  function plEsc(v) { return (typeof esc === 'function') ? esc(v) : String(v == null ? '' : v).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c])); }
  function plNum(v, digits) {
    if (v === null || v === undefined || v === '' || !isFinite(Number(v))) return '—';
    const n = Number(v);
    if (typeof window.fmtNum === 'function') {
      try { return window.fmtNum(n, digits === undefined ? undefined : digits); } catch (e) { /* fall through */ }
    }
    return n.toLocaleString('en-US', { maximumFractionDigits: digits === undefined ? 2 : digits });
  }
  function plCompact(v) {
    const n = Number(v) || 0; const a = Math.abs(n);
    if (a >= 1e9) return (n / 1e9).toFixed(1).replace(/\.0$/, '') + 'B';
    if (a >= 1e6) return (n / 1e6).toFixed(1).replace(/\.0$/, '') + 'M';
    if (a >= 1e3) return (n / 1e3).toFixed(1).replace(/\.0$/, '') + 'K';
    return String(Math.round(n));
  }
  function plRatio(v) {
    if (v === null || v === undefined || !isFinite(Number(v))) return '—';
    return Number(v).toFixed(2);
  }
  function plToast(msg, type) { if (typeof toast === 'function') toast(msg, type || 'info'); }

  async function plPost(path, body) {
    if (typeof post === 'function') return post(path, body);
    const token = localStorage.getItem('addesk_session');
    const res = await fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json', ...(token ? { 'X-Session': token } : {}) }, body: JSON.stringify(body || {}) });
    const d = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(d.error || ('HTTP ' + res.status));
    return d;
  }

  /* ------------------------------ 身份与授权收敛 ------------------------------ */
  function platformOnIdentity(iam) {
    iam = iam || {};
    const p = iam.platform || {};
    const t = iam.tenant || null;
    const prevId = PLATFORM._userId;
    PLATFORM.isPlatform = !!p.is_platform;
    PLATFORM.isSuperAdmin = !!p.is_super_admin;
    PLATFORM.canReveal = !!p.can_reveal_password;
    PLATFORM.canManage = !!p.can_manage_tenants;
    PLATFORM.canManageUsers = !!p.can_manage_users;
    PLATFORM.isTenantAdmin = !!p.is_tenant_admin;
    PLATFORM.restricted = !!p.restricted;
    PLATFORM.role = p.role || '';
    PLATFORM.roleLabel = p.role_label || '';
    PLATFORM.perms = iam.perms || [];
    PLATFORM.tenant = t;
    PLATFORM.allowedChannels = (t && t.allowed_channels) || [];
    PLATFORM.allowedStrategies = (t && t.allowed_strategies) || [];
    PLATFORM.username = (iam.authenticated && iam.user) ? (iam.user.username || '') : '';
    PLATFORM.displayName = (iam.authenticated && iam.user) ? (iam.user.display_name || '') : '';
    if (PLATFORM._userId !== ((iam.authenticated && iam.user) ? iam.user.id : null)) {
      PLATFORM.settings = null; PLATFORM.settingsInfo = null;
    }
    PLATFORM._userId = (iam.authenticated && iam.user) ? iam.user.id : null;
    PLATFORM._authed = !!iam.authenticated;
    applyNav();
    const freshLogin = iam.authenticated && PLATFORM._lastAuthed !== true;
    PLATFORM._lastAuthed = !!iam.authenticated;
    if (!window.__overdriveAppStarted) {
      // 应用主体尚未启动（启动校验 / 登录屏阶段）：不切视图、不发起任何业务数据请求
      if (typeof renderUsersIamHint === 'function') renderUsersIamHint(iam);
      return;
    }
    if (!PLATFORM.isPlatform && state.currentView === 'platform') {
      if (typeof switchView === 'function') switchView('dashboard');
    }
    if (PLATFORM.isPlatform && state.currentView !== 'platform' && typeof switchView === 'function') {
      switchView('platform');
    }
    if (PLATFORM._authed && !PLATFORM.isPlatform && state.currentView && !viewAllowedByRole(state.currentView)) {
      if (typeof switchView === 'function') switchView('dashboard');
    }
    if (freshLogin || (iam.authenticated && PLATFORM._userId !== prevId)) {
      if (!PLATFORM.isPlatform && typeof loadPlatforms === 'function') { try { loadPlatforms(); } catch (e) { /* ignore */ } }
      setTimeout(() => {
        if (PLATFORM.isPlatform && state.currentView !== 'platform' && typeof switchView === 'function') switchView('platform');
        if (!PLATFORM.isPlatform && typeof switchView === 'function' && state.currentView && state.currentView !== 'platform') switchView(state.currentView);
        if (PLATFORM.isPlatform && state.currentView === 'platform') loadPlatform();
      }, 30);
    }
    if (typeof renderUsersIamHint === 'function') renderUsersIamHint(iam);
  }

  function hasStrategy(key) {
    if (PLATFORM.isPlatform || !PLATFORM._authed) return true;
    return PLATFORM.allowedStrategies.includes(key);
  }
  function hasChannel(pid) {
    if (PLATFORM.isPlatform || !PLATFORM._authed) return true;
    return PLATFORM.allowedChannels.includes(pid);
  }

  const STRATEGY_NAV = { rules: 'auto_rules', resources: 'resource_pools', growth: 'growth_plan', signals: 'fatigue_signals', guard: 'guardrails' };
  // 客户侧角色权限（RBAC）与菜单收敛：子用户只能看到自己角色允许的模块
  const PERM_NAV = { create: 'create.job', jobs: 'create.job', editor: 'create.job', run: 'run.dry', rules: 'view.rules', users: 'manage.users' };

  function canPerm(action) {
    if (PLATFORM.isPlatform || !PLATFORM._authed) return true;
    const perms = PLATFORM.perms || [];
    return perms.includes('*') || perms.includes(action);
  }
  function viewAllowedByRole(view) {
    if (PLATFORM.isPlatform || !PLATFORM._authed) return true;
    const need = PERM_NAV[view];
    if (need && !canPerm(need)) return false;
    const st = STRATEGY_NAV[view];
    if (st && !hasStrategy(st)) return false;
    return true;
  }

  function applyNav() {
    const showPlatform = PLATFORM.isPlatform;
    ['navPlatformLabel', 'navPlatformBtn', 'toolPlatformTab'].forEach(id => { const el = $(id); if (el) el.hidden = !showPlatform; });
    const settingsTop = $('pcSettingsBtn');
    const tabbar = $('tabbar');
    if (showPlatform) {
      // 平台账号是管理后台：侧栏只保留平台管理导航（运营看板 / 客户管理 / 用户管理 / 审计日志 /
      // 团队管理 / 系统设置），隐藏全部广告投放侧导航与移动端 Tab；要投广告请另开客户账号登录。
      document.querySelectorAll('.pc-nav .pc-nav-item').forEach(el => { el.hidden = el.dataset.nav !== 'platform'; });
      document.querySelectorAll('.pc-nav .pc-nav-item[data-pl-tab]').forEach(el => {
        el.hidden = el.dataset.plSuper === '1' && !PLATFORM.isSuperAdmin;
      });
      document.querySelectorAll('.pl-mtab[data-pl-super="1"]').forEach(el => {
        el.hidden = !PLATFORM.isSuperAdmin;
      });
      document.querySelectorAll('.pc-nav .pc-nav-label').forEach(el => { el.hidden = el.id !== 'navPlatformLabel'; });
      if (settingsTop) settingsTop.hidden = true;
      if (tabbar) tabbar.hidden = true;
      const toolNav = $('toolNav'); if (toolNav) toolNav.hidden = true;
      syncPlatformNav();
      return;
    }
    document.querySelectorAll('.pc-nav .pc-nav-item[data-pl-only="1"]').forEach(el => { el.hidden = true; });
    if (settingsTop) settingsTop.hidden = false;
    if (tabbar) tabbar.hidden = false;
    // 客户侧：未开通的渠道 / 策略入口收敛 + 角色权限收敛（合并判定，避免互相覆盖）
    const restrictedCustomer = PLATFORM._authed && !PLATFORM.isPlatform;
    const hidden = {};
    Object.keys(STRATEGY_NAV).forEach(nav => {
      hidden[nav] = restrictedCustomer && !hasStrategy(STRATEGY_NAV[nav]);
    });
    Object.keys(PERM_NAV).forEach(nav => {
      const off = restrictedCustomer && !canPerm(PERM_NAV[nav]);
      hidden[nav] = !!hidden[nav] || off;
    });
    hidden.settings = restrictedCustomer;
    Object.keys(hidden).forEach(nav => {
      document.querySelectorAll(`.pc-nav-item[data-nav="${nav}"], .tool-tab[data-tool="${nav}"]`).forEach(el => { el.hidden = hidden[nav]; });
    });
    if (restrictedCustomer && settingsTop) settingsTop.hidden = true;
    const exp = $('repExportLink');
    if (exp) exp.hidden = restrictedCustomer && !(hasStrategy('report_export') && canPerm('export.reports'));
    const quotaForm = $('quotaForm');
    if (quotaForm) quotaForm.hidden = restrictedCustomer;
    const quotaResult = $('quotaResult');
    if (quotaResult) quotaResult.hidden = restrictedCustomer;
    // 客户侧：创建页只显示已开通渠道
    if (restrictedCustomer && typeof renderCreateChannels === 'function') {
      try { renderCreateChannels(); refreshCreatePlatformView(); refreshCreateHeading(); } catch (e) { /* views not ready */ }
    }
    const pill = $('plScopePill');
    if (pill) pill.textContent = PLATFORM.isPlatform ? '平台口径 · 全部客户' : '客户口径';
  }

  /* ------------------------------ 目录与基础加载 ------------------------------ */
  async function ensureCatalog(force) {
    if (PLATFORM.catalog && !force) return PLATFORM.catalog;
    try {
      PLATFORM.catalog = await api('/api/platform/catalog');
    } catch (e) {
      PLATFORM.catalog = { channels: [], strategies: [], plans: [], statuses: {}, platform_roles: [], customer_roles: [] };
    }
    return PLATFORM.catalog;
  }

  const PL_TAB_META = {
    dash: { title: '运营看板', note: '跨客户 KPI、客户消耗排名、渠道分布、全平台消耗走势与客户数据明细；只读数据视图。' },
    tenants: { title: '客户管理', note: '开通客户（租户）、配置套餐与到期日、勾选已开通渠道与高级策略、设置额度；管客户用户与密码、归属投放账户。' },
    users: { title: '用户管理', note: '跨客户查看全部客户用户：按客户/角色筛选、搜索、重置密码、启停与删除；超级管理员可查看真实密码。' },
    audit: { title: '审计日志', note: '敏感操作留痕：客户开通与授权、用户与密码操作、渠道凭据与实例配置变更（不记录密码明文）。' },
    staff: { title: '团队管理', note: '平台同事账号（超级管理员 / 平台运营）；仅超级管理员可见与操作。' },
    settings: { title: '系统设置', note: '平台版本与运营概况、新客户默认套餐/渠道/策略/额度/有效期、超级管理员账号安全；仅超级管理员可见。' },
  };
  const PL_TABS = Object.keys(PL_TAB_META);

  function syncPlatformNav() {
    if (!PLATFORM.isPlatform) return;
    const cur = PLATFORM.tab || 'dash';
    document.querySelectorAll('.pc-nav-item[data-pl-tab], .pl-mtab[data-pl-tab]').forEach(el => {
      el.classList.toggle('active', el.dataset.plTab === cur);
    });
  }

  function setPlTab(tab) {
    PLATFORM.tab = PL_TAB_META[tab] ? tab : 'dash';
    if ((PLATFORM.tab === 'staff' || PLATFORM.tab === 'settings') && !PLATFORM.isSuperAdmin) PLATFORM.tab = 'dash';
    PL_TABS.forEach(t => {
      const el = $('plPane' + t.charAt(0).toUpperCase() + t.slice(1));
      if (el) el.hidden = t !== PLATFORM.tab;
    });
    syncPlatformNav();
  }

  function openPlatformTab(tab) {
    if (!PLATFORM.isPlatform) return;
    if (!PL_TAB_META[tab]) tab = 'dash';
    if ((tab === 'staff' || tab === 'settings') && !PLATFORM.isSuperAdmin) {
      plToast('该模块仅超级管理员可见', 'info');
      return;
    }
    PLATFORM.tab = tab;
    if (state.currentView !== 'platform') {
      if (typeof switchView === 'function') switchView('platform');
      return;
    }
    loadPlatform(tab);
  }

  async function loadPlatform(tab) {
    if (!PLATFORM.isPlatform) { if (typeof switchView === 'function') switchView('dashboard'); return; }
    if (tab) setPlTab(tab); else setPlTab(PLATFORM.tab);
    const hello = $('plHello'), sub = $('plSub'), note = $('plHeroNote');
    const meta = PL_TAB_META[PLATFORM.tab] || PL_TAB_META.dash;
    if (hello) hello.textContent = '平台后台 · ' + meta.title + (PLATFORM.isSuperAdmin ? ' · 超级管理员' : ' · 平台运营');
    if ($('pcCrumb')) $('pcCrumb').textContent = '平台后台 · ' + meta.title;
    if ($('pcDesc')) $('pcDesc').textContent = meta.note;
    if (sub && PLATFORM.isPlatform) {
      sub.textContent = PLATFORM.isSuperAdmin
        ? '管理后台 · 客户开通 / 用户与权限授权 / 团队管理 / 系统设置 / 查看客户数据（不提供广告投放；投广告请自建客户账号登录）'
        : '管理后台 · 客户开通 / 用户与权限授权 / 查看客户数据（不提供广告投放；投广告请自建客户账号登录）';
    }
    if (note) note.textContent = meta.note;
    await ensureCatalog();
    await ensurePlatformSettings();
    if (PLATFORM.tab === 'tenants') await loadPlatformTenants();
    else if (PLATFORM.tab === 'users') await loadPlatformAllUsers();
    else if (PLATFORM.tab === 'audit') await loadPlatformAudit();
    else if (PLATFORM.tab === 'staff') await loadPlatformStaff();
    else if (PLATFORM.tab === 'settings') await loadPlatformSettings();
    else await loadPlatformDash();
  }

  /* ------------------------------ 运营看板 ------------------------------ */
  async function loadPlatformDash() {
    const seq = ++PLATFORM.seq;
    const box = $('plKpis');
    if (box && !PLATFORM.data) box.innerHTML = '<div class="dash-empty"><b>正在读取平台数据…</b></div>';
    try {
      const d = await api('/api/platform/overview?days=' + encodeURIComponent(PLATFORM.days));
      if (seq !== PLATFORM.seq) return;
      PLATFORM.data = d;
      renderPlatformDash(d);
    } catch (e) {
      if (seq !== PLATFORM.seq) return;
      if (box) box.innerHTML = `<div class="dash-empty"><b>平台看板读取失败</b><span>${plEsc(e.message)}</span></div>`;
      plToast('平台看板读取失败：' + e.message, 'error');
    }
  }

  function renderPlatformDash(d) {
    const s = d.summary || {};
    if ($('plRangeNote')) {
      const days = Number(PLATFORM.days) || 0;
      $('plRangeNote').textContent = days > 0 ? `近 ${days} 天（${(d.range || {}).since || ''} ~ ${(d.range || {}).until || ''}）` : '全部历史数据';
    }
    const kpis = [
      { icon: 'users', tone: 'blue', label: '客户总数', cn: 'Tenants', value: String(s.tenants_total || 0), sub: `活跃 ${s.tenants_active || 0} · 停用/到期 ${s.tenants_suspended || 0}` },
      { icon: 'globe', tone: 'indigo', label: '已开通渠道', cn: 'Channels', value: String(s.enabled_channels || 0), sub: `8 个渠道可选 · 账户 ${s.accounts_total || 0} 个` },
      { icon: 'users', tone: 'pink', label: '客户用户', cn: 'Users', value: String(s.users_total || 0), sub: '全部客户名下账号' },
      { icon: 'wallet', tone: 'cyan', label: '平台总消耗', cn: 'Spend', value: s.rows ? plNum(s.spend) : '暂无数据', sub: s.rows ? `数据行 ${s.rows}` : '所选范围暂无 insights' },
      { icon: 'eye', tone: 'purple', label: '总展示', cn: 'Impressions', value: s.rows ? plNum(s.impressions, 0) : '暂无数据', sub: `点击 ${s.rows ? plNum(s.clicks, 0) : '—'}` },
      { icon: 'target', tone: 'green', label: '总转化', cn: 'Conversions', value: s.rows ? plNum(s.conversions) : '暂无数据', sub: `收入 ${s.rows ? plNum(s.revenue) : '—'}` },
      { icon: 'cursor', tone: 'orange', label: 'CPA', cn: '获客成本', value: s.cpa === null || s.cpa === undefined ? '—' : plNum(s.cpa, 2), sub: `CPC ${s.cpc === null || s.cpc === undefined ? '—' : plNum(s.cpc, 2)} · CTR ${s.ctr === null || s.ctr === undefined ? '—' : s.ctr + '%'}` },
      { icon: 'trend', tone: 'gold', label: '平台 ROAS', cn: '回报', value: plRatio(s.roas), sub: '总客户 + 未分配账户' },
    ];
    const box = $('plKpis');
    if (box) {
      box.innerHTML = kpis.map(k =>
        `<div class="dash-kpi dash-tone-${k.tone}">` +
          `<div class="dash-kpi-top"><span class="dash-ico tone-${k.tone}">${plIco(k.icon, 19)}</span>` +
            `<span class="dash-kpi-name"><b>${plEsc(k.label)}</b><em>${plEsc(k.cn)}</em></span></div>` +
          `<div class="dash-kpi-val">${plEsc(String(k.value))}</div>` +
          `<div class="dash-kpi-foot"><span class="muted pl-kpi-sub">${plEsc(k.sub)}</span></div>` +
        `</div>`).join('');
    }
    renderPlRanking(d);
    renderPlChannels(d);
    renderPlTrend(d);
    renderPlOverviewTable(d);
  }

  function renderPlRanking(d) {
    const box = $('plRanking'); if (!box) return;
    const rows = (d.ranking || []).slice();
    if ($('plRankSub')) $('plRankSub').textContent = `按消耗从高到低 · Top ${Math.max(rows.length, 1)}`;
    if (!rows.length) {
      box.innerHTML = '<div class="dash-empty"><b>还没有客户</b><span>到「客户管理」新建第一位客户并开通渠道，客户账户产生 insights 后这里会出现消耗排名。</span></div>';
      return;
    }
    const maxSpend = Math.max.apply(null, rows.map(r => Number(r.spend) || 0).concat([1]));
    box.innerHTML = rows.map((r, i) => {
      const spend = Number(r.spend) || 0;
      const pct = Math.max(3, Math.round(spend / maxSpend * 100));
      return `<div class="dash-rank pl-rank" data-pl-rank-tenant="${r.id}">` +
        `<span class="dash-rank-no${i < 3 ? ' top' : ''}">${i + 1}</span>` +
        `<div class="dash-rank-main">` +
          `<div class="dash-rank-top"><b>${plEsc(r.name)}</b><span class="dash-rank-amt">${plEsc(plNum(spend))}</span></div>` +
          `<div class="dash-rank-bar"><i style="width:${pct}%"></i></div>` +
          `<div class="dash-rank-meta"><span>${plEsc(r.status_label || r.status)}</span><span>${Number(r.user_count) || 0} 用户 · ${Number(r.account_count) || 0} 账户</span><span>转化 ${plEsc(plNum(r.conversions))}</span><span>ROAS ${plRatio(r.roas)}</span></div>` +
        `</div></div>`;
    }).join('');
  }

  function renderPlChannels(d) {
    const box = $('plChannels'); if (!box) return;
    const rows = d.channels || [];
    if (!rows.length) { box.innerHTML = '<div class="dash-empty"><b>暂无渠道消耗</b><span>所选范围没有 insights 数据。</span></div>'; return; }
    const maxV = Math.max.apply(null, rows.map(r => Number(r.spend) || 0).concat([1]));
    const total = rows.reduce((a, r) => a + (Number(r.spend) || 0), 0) || 1;
    box.innerHTML = rows.map(r => {
      const spend = Number(r.spend) || 0;
      const pct = Math.max(2, Math.round(spend / maxV * 100));
      const share = Math.round(spend / total * 100);
      return `<div class="pl-ch-row">` +
        `<div class="pl-ch-top"><b>${plEsc((r.label || r.id))}</b><span>${plEsc(plNum(spend))} · ${share}%</span></div>` +
        `<div class="pl-ch-bar"><i style="width:${pct}%"></i></div>` +
        `<div class="pl-ch-meta"><span>展示 ${plEsc(plNum(r.impressions, 0))}</span><span>转化 ${plEsc(plNum(r.conversions))}</span><span>ROAS ${plRatio(r.roas)}</span></div>` +
      `</div>`;
    }).join('');
  }

  function renderPlTrend(d) {
    const box = $('plTrendChart'); if (!box) return;
    const trend = (d.trend || []).slice().sort((a, b) => String(a.date).localeCompare(String(b.date)));
    if ($('plTrendSub')) $('plTrendSub').textContent = trend.length ? `按日汇总 · ${trend.length} 个数据点` : '按日汇总 · 暂无数据';
    if ($('plTrendNote')) $('plTrendNote').textContent = '指标：每日总消耗（Spend）· 缺失日期不补 0 · 悬停圆点查看数值。';
    if (!trend.length) { box.innerHTML = '<div class="dash-empty"><b>暂无可视化数据</b><span>所选日期范围内没有 insights 数据。</span></div>'; return; }
    const W = 720, H = 230, padL = 54, padR = 18, padT = 16, padB = 30;
    const plotW = W - padL - padR, plotH = H - padT - padB;
    const vals = trend.map(p => Number(p.spend) || 0);
    const maxV = Math.max.apply(null, vals.concat([1]));
    const exp = Math.pow(10, Math.floor(Math.log10(maxV || 1)));
    const f = maxV / exp;
    const top = (f <= 1 ? 1 : f <= 2 ? 2 : f <= 5 ? 5 : 10) * exp;
    const n = trend.length;
    const xAt = i => padL + (n === 1 ? plotW / 2 : plotW * i / (n - 1));
    const yAt = v => padT + plotH - (Math.max(0, Math.min(top, v)) / top) * plotH;
    let grid = '', line = '', area = '', dots = '';
    for (let k = 0; k <= 4; k++) {
      const gy = padT + plotH * k / 4; const gv = top * (4 - k) / 4;
      grid += `<line x1="${padL}" y1="${gy.toFixed(1)}" x2="${W - padR}" y2="${gy.toFixed(1)}" style="stroke:var(--line)" stroke-dasharray="${k === 4 ? '0' : '3 5'}" stroke-width="1"/>` +
        `<text x="${padL - 8}" y="${(gy + 4).toFixed(1)}" text-anchor="end" style="fill:var(--muted);font-size:10.5px">${plEsc(plCompact(gv))}</text>`;
    }
    trend.forEach((p, i) => {
      const v = Number(p.spend) || 0; const x = xAt(i), y = yAt(v);
      line += (i ? ' L ' : 'M ') + x.toFixed(1) + ' ' + y.toFixed(1);
      area += (i === 0 ? `M ${x.toFixed(1)} ${(padT + plotH).toFixed(1)} L ` : ' L ') + x.toFixed(1) + ' ' + y.toFixed(1);
      dots += `<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="${n > 16 ? 2.4 : 3.3}" style="fill:var(--accent);stroke:var(--glass-strong)" stroke-width="1.6"><title>${plEsc(String(p.date) + ' · 消耗 ' + plNum(v))}</title></circle>`;
    });
    area += ` L ${xAt(n - 1).toFixed(1)} ${(padT + plotH).toFixed(1)} Z`;
    const step = Math.max(1, Math.ceil(n / 6)); const idxs = [];
    for (let i = 0; i < n; i += step) idxs.push(i);
    if (idxs[idxs.length - 1] !== n - 1) idxs.push(n - 1);
    const xLabels = idxs.map(i => `<text x="${xAt(i).toFixed(1)}" y="${H - 8}" text-anchor="middle" style="fill:var(--muted);font-size:10.5px">${plEsc(String(trend[i].date).slice(5))}</text>`).join('');
    box.innerHTML = `<svg viewBox="0 0 ${W} ${H}" class="dash-svg" preserveAspectRatio="xMidYMid meet" role="img" aria-label="全平台消耗走势">` +
      `<defs><linearGradient id="plTrendGrad" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" style="stop-color:var(--accent);stop-opacity:.30"/><stop offset="100%" style="stop-color:var(--accent);stop-opacity:.02"/></linearGradient></defs>` +
      grid + `<path d="${area}" style="fill:url(#plTrendGrad)"/>` +
      `<path d="${line}" style="fill:none;stroke:var(--accent);stroke-width:2.4;stroke-linecap:round;stroke-linejoin:round"/>` +
      dots + xLabels + `</svg>`;
  }

  function renderPlOverviewTable(d) {
    const body = $('plOverviewBody'); if (!body) return;
    const rows = d.tenants || [];
    const note = $('plTenantsTableNote');
    if (note) note.textContent = `${rows.length} 位客户 · 按消耗排序`;
    body.innerHTML = rows.length ? rows.map((r, i) =>
      `<tr>` +
        `<td>${i + 1}</td>` +
        `<td><b>${plEsc(r.name)}</b><div class="muted pl-sub">${plEsc(r.code)}${r.contact ? ' · ' + plEsc(r.contact) : ''}</div></td>` +
        `<td><span class="pl-badge ${r.status === 'active' && !r.expired ? 'ok' : 'warn'}">${plEsc(r.expired && r.status === 'active' ? '已到期' : r.status_label)}</span></td>` +
        `<td>${(r.channel_labels || []).length ? (r.channel_labels || []).map(x => `<span class="pl-chip">${plEsc(x)}</span>`).join('') : '<span class="muted">未开通</span>'}</td>` +
        `<td>${Number(r.user_count) || 0}</td><td>${Number(r.account_count) || 0}</td>` +
        `<td><b>${plEsc(plNum(r.spend))}</b></td><td>${plEsc(plNum(r.impressions, 0))}</td><td>${plEsc(plNum(r.clicks, 0))}</td><td>${plEsc(plNum(r.conversions))}</td>` +
        `<td>${plRatio(r.roas)}</td><td class="muted">${plEsc(r.last_date || '—')}</td>` +
      `</tr>`).join('') : '<tr><td colspan="12" class="muted">暂无客户。到「客户管理」新建第一位客户。</td></tr>';
    const u = d.unassigned || {};
    if ($('plUnassignedNote')) {
      $('plUnassignedNote').textContent = `未分配账户 / 平台示例：${u.account_count || 0} 个账户，消耗 ${plNum(u.spend)}, 转化 ${plNum(u.conversions)}（未归属任何客户，不计入客户排名）。`;
    }
  }

  /* ------------------------------ 客户管理 ------------------------------ */
  async function loadPlatformTenants() {
    const body = $('plTenantBody'); if (!body) return;
    try {
      const d = await api('/api/platform/tenants');
      PLATFORM.tenants = d.tenants || [];
      renderTenantTable();
    } catch (e) {
      body.innerHTML = `<tr><td colspan="10" class="muted">读取失败：${plEsc(e.message)}</td></tr>`;
    }
  }

  function plChipList(labels, cls, max) {
    const list = labels || [];
    if (!list.length) return '<span class="muted">未开通</span>';
    const shown = list.slice(0, max);
    const rest = list.slice(max);
    const html = shown.map(x => `<span class="pl-chip${cls ? ' ' + cls : ''}">${plEsc(x)}</span>`).join('');
    return html + (rest.length
      ? `<span class="pl-chip more" title="${plEsc(rest.join('、'))}">+${rest.length}</span>`
      : '');
  }

  function renderTenantTable() {
    const body = $('plTenantBody'); if (!body) return;
    const rows = PLATFORM.tenants || [];
    if (!rows.length) { body.innerHTML = '<tr><td colspan="10" class="muted">暂无客户，点击右上角「＋ 新建客户」为第一位客户开通后台。</td></tr>'; return; }
    body.innerHTML = rows.map(r => {
      const maxU = Number((r.limits || {}).max_users) || 0;
      const on = r.status === 'active' && !r.expired;
      const planFull = String(r.plan_label || r.plan || '自定义');
      const planShort = planFull.split(' · ')[0];
      const metaBits = [r.code, r.contact, r.note].filter(Boolean).map(x => plEsc(x));
      const metaText = [r.code, r.contact, r.note].filter(Boolean).join(' · ');
      return `<tr data-tenant-row="${r.id}">` +
        `<td class="pl-muted-id">${r.id}</td>` +
        `<td class="pl-tenant-name" title="${plEsc(metaText)}"><b>${plEsc(r.name)}</b><div class="muted pl-sub">${metaBits.join(' · ')}</div></td>` +
        `<td><span class="pl-badge ${on ? 'ok' : 'warn'}">${plEsc(r.expired && r.status === 'active' ? '已到期' : r.status_label)}</span></td>` +
        `<td class="pl-nowrap" title="${plEsc(planFull)}">${plEsc(planShort)}</td>` +
        `<td class="pl-cell-chips">${plChipList(r.channel_labels, '', 3)}</td>` +
        `<td class="pl-cell-chips">${plChipList(r.strategy_labels, 'soft', 2)}</td>` +
        `<td class="pl-nowrap pl-num-cell">${Number(r.user_count) || 0}<span class="pl-limit-sep"> / </span>${maxU || '不限'}</td>` +
        `<td class="pl-num-cell"><b>${plEsc(plNum(r.spend))}</b></td>` +
        `<td class="muted pl-nowrap">${plEsc(r.expires_at || '长期')}</td>` +
        `<td class="pl-tenant-ops"><div class="pl-tenant-ops-in">` +
          `<button class="btn tiny" type="button" data-pl-tenant-users="${r.id}">用户 / 密码</button>` +
          `<div class="pl-tenant-ops-sub">` +
            `<button class="btn ghost tiny" type="button" data-pl-tenant-edit="${r.id}" title="编辑客户与授权">编辑</button>` +
            `<button class="btn ghost tiny" type="button" data-pl-tenant-toggle="${r.id}">${r.status === 'active' ? '停用' : '启用'}</button>` +
            `<button class="btn ghost tiny danger" type="button" data-pl-tenant-del="${r.id}">删除</button>` +
          `</div>` +
        `</div></td></tr>`;
    }).join('');
  }

  function tenantById(id) { return (PLATFORM.tenants || []).find(t => Number(t.id) === Number(id)) || null; }

  /* ----- 新建/编辑客户弹层 ----- */
  function defaultTenantPreset() {
    const def = PLATFORM.settings || {};
    const cat = PLATFORM.catalog || { plans: [] };
    const plan = def.plan || 'meta';
    const planObj = (cat.plans || []).find(p => p.id === plan) || null;
    return {
      plan,
      channels: Array.isArray(def.channels) ? def.channels : ((planObj && planObj.channels) || ['facebook']),
      strategies: Array.isArray(def.strategies) ? def.strategies : ((planObj && planObj.strategies) || ['report_export']),
      limits: (def.limits && typeof def.limits === 'object') ? def.limits : { max_users: 0, max_accounts: 0 },
      expires_days: Number(def.expires_days) || 0,
    };
  }

  function plDateAfter(days) {
    const d = new Date();
    d.setDate(d.getDate() + Math.max(0, Number(days) || 0));
    const p = (x) => String(x).padStart(2, '0');
    return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
  }

  function openTenantModal(tenant) {
    const cat = PLATFORM.catalog || { channels: [], strategies: [], plans: [] };
    const def = defaultTenantPreset();
    PLATFORM.formPlan = tenant ? (tenant.plan || 'custom') : (def.plan || 'meta');
    $('plTenantModalTitle').textContent = tenant ? ('编辑客户 · ' + tenant.name) : '新建客户';
    $('plTenantId').value = tenant ? tenant.id : '';
    $('plTenantName').value = tenant ? tenant.name : '';
    $('plTenantCode').value = tenant ? tenant.code : '';
    $('plTenantCode').disabled = !!tenant;
    $('plTenantContact').value = tenant ? (tenant.contact || '') : '';
    $('plTenantExpires').value = tenant ? (tenant.expires_at || '') : (def.expires_days > 0 ? plDateAfter(def.expires_days) : '');
    $('plTenantNote').value = tenant ? (tenant.note || '') : '';
    const lim = tenant ? (tenant.limits || {}) : (def.limits || {});
    $('plTenantMaxUsers').value = lim.max_users || 0;
    $('plTenantMaxAccounts').value = lim.max_accounts || 0;

    const preset = tenant || { channels: def.channels, strategies: def.strategies };
    const chSel = new Set(preset.channels || []);
    const stSel = new Set(preset.strategies || []);

    $('plPlanGrid').innerHTML = (cat.plans || []).map(p =>
      `<button type="button" class="pl-plan${p.id === PLATFORM.formPlan ? ' active' : ''}" data-pl-plan="${plEsc(p.id)}">` +
        `<b>${plEsc(p.label)}</b><span>${plEsc(p.desc || '')}</span>` +
        `<em>${(p.channels || []).length} 渠道 · ${(p.strategies || []).length} 策略</em></button>`).join('');

    $('plChannelChecks').innerHTML = (cat.channels || []).map(c =>
      `<label class="pl-check"><input type="checkbox" data-pl-ch="${plEsc(c.id)}"${chSel.has(c.id) ? ' checked' : ''}>` +
        `<span class="pl-check-dot" style="background:${plEsc(c.color || '#0a84ff')}"></span>` +
        `<span class="pl-check-main"><b>${plEsc(c.label)}</b><em>${plEsc(c.name)}</em></span></label>`).join('');
    $('plStrategyChecks').innerHTML = (cat.strategies || []).map(s =>
      `<label class="pl-check pl-check-wide"><input type="checkbox" data-pl-st="${plEsc(s.key)}"${stSel.has(s.key) ? ' checked' : ''}>` +
        `<span class="pl-check-main"><b>${plEsc(s.label)}</b><em>${plEsc(s.desc || '')}</em></span></label>`).join('');
    updatePlCheckCounts();
    $('plTenantModal').hidden = false;
    setTimeout(() => { if (!tenant) $('plTenantName').focus(); }, 50);
  }

  function updatePlCheckCounts() {
    const ch = document.querySelectorAll('#plChannelChecks [data-pl-ch]:checked').length;
    const st = document.querySelectorAll('#plStrategyChecks [data-pl-st]:checked').length;
    const chAll = document.querySelectorAll('#plChannelChecks [data-pl-ch]').length;
    const stAll = document.querySelectorAll('#plStrategyChecks [data-pl-st]').length;
    if ($('plChanCount')) $('plChanCount').textContent = `已选 ${ch} / ${chAll}`;
    if ($('plStratCount')) $('plStratCount').textContent = `已选 ${st} / ${stAll}`;
  }

  function collectTenantForm() {
    const channels = [...document.querySelectorAll('#plChannelChecks [data-pl-ch]:checked')].map(x => x.dataset.plCh);
    const strategies = [...document.querySelectorAll('#plStrategyChecks [data-pl-st]:checked')].map(x => x.dataset.plSt);
    return {
      name: $('plTenantName').value.trim(),
      code: $('plTenantCode').value.trim(),
      contact: $('plTenantContact').value.trim(),
      expires_at: $('plTenantExpires').value || '',
      note: $('plTenantNote').value.trim(),
      plan: PLATFORM.formPlan || 'custom',
      features: {
        channels, strategies,
        limits: { max_users: Number($('plTenantMaxUsers').value || 0), max_accounts: Number($('plTenantMaxAccounts').value || 0) },
      },
    };
  }

  async function saveTenant() {
    const form = collectTenantForm();
    if (!form.name) { plToast('请填写客户名称', 'error'); $('plTenantName').focus(); return; }
    const id = $('plTenantId').value;
    const btn = $('plTenantSaveBtn');
    if (btn) btn.disabled = true;
    try {
      if (id) {
        await plPost('/api/platform/tenants', { action: 'update', id: Number(id), ...form });
        plToast('客户配置已保存', 'success');
      } else {
        await plPost('/api/platform/tenants', { action: 'create', ...form });
        plToast('客户已创建', 'success');
      }
      $('plTenantModal').hidden = true;
      await loadPlatformTenants();
      await loadPlatformDash();
    } catch (e) {
      plToast(e.message, 'error');
    } finally { if (btn) btn.disabled = false; }
  }

  /* ----- 客户用户 / 密码 / 账户弹层 ----- */
  async function openUsersModal(tenantId) {
    PLATFORM.usersTenant = Number(tenantId);
    PLATFORM.revealed = {};
    PLATFORM.users = [];
    $('plUsersModal').hidden = false;
    $('plUsersTitle').textContent = '客户用户';
    $('plUsersBody').innerHTML = '<tr><td colspan="7" class="muted">加载中…</td></tr>';
    await loadTenantUsers();
    await loadTenantAccounts();
  }

  async function loadTenantUsers() {
    const tid = PLATFORM.usersTenant; if (!tid) return;
    try {
      const d = await api('/api/platform/users?tenant_id=' + encodeURIComponent(tid));
      PLATFORM.users = d.users || [];
      PLATFORM.usersTenantInfo = d.tenant || null;
      const t = d.tenant || {};
      const feat = t.features || {};
      $('plUsersTitle').textContent = '客户用户 · ' + (t.name || '');
      $('plUsersMeta').innerHTML =
        `<span class="pl-badge ${t.status === 'active' && !t.expired ? 'ok' : 'warn'}">${plEsc(t.expired && t.status === 'active' ? '已到期' : (t.status_label || t.status))}</span>` +
        `<span class="env-pill">已开通渠道：${(feat.channel_labels || []).length ? plEsc((feat.channel_labels || []).join(' / ')) : '未开通'}</span>` +
        `<span class="env-pill">高级策略：${(feat.strategy_labels || []).length ? plEsc((feat.strategy_labels || []).join(' / ')) : '未开通'}</span>` +
        `<span class="env-pill">额度：用户 ${((feat.limits || {}).max_users) || '不限'} · 账户 ${((feat.limits || {}).max_accounts) || '不限'}</span>`;
      const roleSel = $('plUserRole');
      if (roleSel) roleSel.innerHTML = (d.roles || []).map(r => `<option value="${plEsc(r.value)}">${plEsc(r.label)}</option>`).join('');
      renderUsersTable();
    } catch (e) {
      $('plUsersBody').innerHTML = `<tr><td colspan="7" class="muted">读取失败：${plEsc(e.message)}</td></tr>`;
    }
  }

  function renderUsersTable() {
    const body = $('plUsersBody'); if (!body) return;
    const rows = PLATFORM.users || [];
    const roles = (PLATFORM.catalog && PLATFORM.catalog.customer_roles) || [];
    const roleLabel = v => (roles.find(r => r.value === v) || {}).label || v;
    if (!rows.length) { body.innerHTML = '<tr><td colspan="7" class="muted">该客户还没有用户，使用上方表单添加第一位。</td></tr>'; return; }
    body.innerHTML = rows.map(u => {
      const shown = PLATFORM.revealed[u.id];
      const canEye = PLATFORM.canReveal;
      let pwdCell;
      if (!u.has_password) {
        pwdCell = '<span class="muted">仅哈希 · 重置后可查看</span>';
      } else if (shown !== undefined) {
        pwdCell = `<span class="pl-pwd-wrap"><code class="pl-pwd">${plEsc(shown)}</code>` +
          (canEye ? `<button class="pl-eye on" type="button" data-pl-user-hide="${u.id}" title="隐藏密码" aria-label="隐藏密码">${eyeSvg(true)}</button>` : '') + `</span>`;
      } else {
        pwdCell = `<span class="pl-pwd-wrap"><span class="pl-pwd-mask">••••••••</span>` +
          (canEye
            ? `<button class="pl-eye" type="button" data-pl-user-reveal="${u.id}" title="查看真实密码（仅超级管理员，操作将记入审计）" aria-label="查看密码">${eyeSvg(false)}</button>`
            : `<span class="muted pl-eye-note" title="仅超级管理员可查看真实密码">仅超管可见</span>`) + `</span>`;
      }
      return `<tr>` +
        `<td>${u.id}</td><td><b>${plEsc(u.username)}</b></td><td>${plEsc(u.display_name || '')}</td>` +
        `<td>${plEsc(roleLabel(u.role))}${u.restricted ? ' <span class="pl-badge warn" title="客户管理员已缩小该子用户可见渠道/策略">受限</span>' : ''}</td>` +
        `<td><span class="pl-badge ${u.active ? 'ok' : 'warn'}">${u.active ? '启用' : '停用'}</span></td>` +
        `<td>${pwdCell}</td>` +
        `<td class="pl-ops">` +
          `<button class="btn ghost tiny" type="button" data-pl-user-reset="${u.id}">重置密码</button>` +
          `<button class="btn ghost tiny" type="button" data-pl-user-toggle="${u.id}">${u.active ? '停用' : '启用'}</button>` +
          `<button class="btn ghost tiny danger" type="button" data-pl-user-del="${u.id}">删除</button>` +
        `</td></tr>`;
    }).join('');
  }

  function eyeSvg(off) {
    if (off) return '<svg viewBox="0 0 24 24" width="15" height="15" fill="none"><path d="M3 3l18 18" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"/><path d="M10.6 6.8A9.8 9.8 0 0112 6.5c6 0 9.5 5.5 9.5 5.5a15 15 0 01-3 3.4M6.3 8.2A15 15 0 002.5 12S6 17.5 12 17.5c1 0 2-.15 2.9-.4" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"/></svg>';
    return '<svg viewBox="0 0 24 24" width="15" height="15" fill="none"><path d="M2.5 12S6 6.5 12 6.5 21.5 12 21.5 12 18 17.5 12 17.5 2.5 12 2.5 12z" stroke="currentColor" stroke-width="1.7"/><circle cx="12" cy="12" r="2.7" stroke="currentColor" stroke-width="1.7"/></svg>';
  }

  async function loadTenantAccounts() {
    const box = $('plTenantAccounts'); if (!box) return;
    const tid = PLATFORM.usersTenant;
    try {
      const d = await api('/api/platform/accounts');
      const all = d.accounts || [];
      const mine = all.filter(a => Number(a.tenant_id) === Number(tid));
      const unassigned = all.filter(a => !Number(a.tenant_id));
      PLATFORM.tenantAccounts = mine; PLATFORM.unassignedAccounts = unassigned;
      const cat = PLATFORM.catalog || { channels: [] };
      const labelOf = pid => ((cat.channels || []).find(c => c.id === pid) || {}).label || pid;
      const rowHtml = (a, mineRow) =>
        `<div class="pl-acc-row"><span class="pl-chip">${plEsc(labelOf(a.platform))}</span>` +
          `<b>${plEsc(a.name || '未命名账户')}</b><code>${plEsc(a.primary || '—')}</code>` +
          `<button class="btn ghost tiny${mineRow ? ' danger' : ''}" type="button" data-pl-assign-account="${plEsc(a.platform)}|${plEsc(a.record_id)}|${mineRow ? 0 : Number(tid)}">${mineRow ? '移出客户' : '归属本客户'}</button></div>`;
      box.innerHTML =
        `<div class="pl-acc-block"><div class="pl-acc-title">已归属本客户（${mine.length}）</div>` +
          (mine.length ? mine.map(a => rowHtml(a, true)).join('') : '<div class="muted pl-acc-empty">暂无归属账户。客户在「渠道接入」添加账户会自动归属自己，也可在这里把未分配账户归属给该客户。</div>') + `</div>` +
        `<div class="pl-acc-block"><div class="pl-acc-title">未分配账户（${unassigned.length}）</div>` +
          (unassigned.length ? unassigned.map(a => rowHtml(a, false)).join('') : '<div class="muted pl-acc-empty">没有未分配账户。</div>') + `</div>`;
    } catch (e) { box.innerHTML = `<div class="muted">读取账户失败：${plEsc(e.message)}</div>`; }
  }

  async function revealUserPassword(uid) {
    try {
      const d = await plPost('/api/platform/users', { action: 'reveal_password', id: Number(uid) });
      PLATFORM.revealed[uid] = d.password;
      renderUsersTable();
      plToast('已显示真实密码（本次查看已写入审计日志）', 'success');
    } catch (e) { plToast(e.message, 'error'); }
  }

  function resetUserPassword(uid) {
    const u = (PLATFORM.users || []).find(x => Number(x.id) === Number(uid));
    if (!u) return;
    if (typeof window.openResetPwdDialog !== 'function') return;
    const tn = (PLATFORM.tenant && PLATFORM.tenant.name) || '';
    window.openResetPwdDialog({
      title: '重置客户用户密码',
      subject: `用户「${u.username}」${u.display_name ? '（' + u.display_name + '）' : ''}${tn ? ' · 客户「' + tn + '」' : ''}`,
      confirmText: '确认重置',
    }, async (pwd) => {
      await plPost('/api/platform/users', { action: 'reset_password', id: Number(uid), password: pwd });
      delete PLATFORM.revealed[uid];
      await loadTenantUsers();
      plToast(`已重置「${u.username}」的密码`, 'success');
    });
  }

  async function assignTenantAccount(spec) {
    const parts = String(spec || '').split('|');
    const platform = parts[0], recordId = parts[1], tenantId = Number(parts[2]);
    try {
      await plPost('/api/platform/accounts/assign', { platform, account_id: recordId, tenant_id: tenantId });
      plToast(tenantId ? '账户已归属给本客户' : '账户已移出客户', 'success');
      await loadTenantAccounts();
      await loadPlatformDash();
    } catch (e) { plToast(e.message, 'error'); }
  }

  /* ------------------------------ 团队管理 ------------------------------ */
  async function loadPlatformStaff() {
    const body = $('plStaffBody'); if (!body) return;
    const form = $('plStaffForm');
    if (!PLATFORM.isSuperAdmin) {
      if (form) form.hidden = true;
      body.innerHTML = '<tr><td colspan="7" class="muted">仅超级管理员可管理平台团队账号。</td></tr>';
      return;
    }
    if (form) form.hidden = false;
    try {
      const d = await api('/api/platform/staff');
      PLATFORM.staff = d.staff || [];
      const roleSel = $('plStaffRole');
      if (roleSel) roleSel.innerHTML = (d.roles || []).map(r => `<option value="${plEsc(r.value)}">${plEsc(r.label)}</option>`).join('');
      renderStaffTable();
    } catch (e) {
      body.innerHTML = `<tr><td colspan="7" class="muted">读取失败：${plEsc(e.message)}</td></tr>`;
    }
  }

  function renderStaffTable() {
    const body = $('plStaffBody'); if (!body) return;
    const rows = PLATFORM.staff || [];
    const roles = (PLATFORM.catalog && PLATFORM.catalog.platform_roles) || [];
    const roleLabel = v => (roles.find(r => r.value === v) || {}).label || v;
    if (!rows.length) { body.innerHTML = '<tr><td colspan="7" class="muted">暂无平台成员。</td></tr>'; return; }
    body.innerHTML = rows.map(u =>
      `<tr><td>${u.id}</td><td><b>${plEsc(u.username)}</b></td><td>${plEsc(u.display_name || '')}</td>` +
      `<td>${plEsc(roleLabel(u.role))}</td>` +
      `<td><span class="pl-badge ${u.active ? 'ok' : 'warn'}">${u.active ? '启用' : '停用'}</span></td>` +
      `<td><span class="muted">—</span></td>` +
      `<td class="pl-ops">` +
        `<button class="btn ghost tiny" type="button" data-pl-staff-reset="${u.id}">重置密码</button>` +
        `<button class="btn ghost tiny" type="button" data-pl-staff-toggle="${u.id}">${u.active ? '停用' : '启用'}</button>` +
        `<button class="btn ghost tiny danger" type="button" data-pl-staff-del="${u.id}">删除</button>` +
      `</td></tr>`).join('');
  }

  /* ------------------------------ 事件绑定 ------------------------------ */
  function closeModal(id) { const el = $(id); if (el) el.hidden = true; }

  /* ------------------------------ 用户管理（跨客户全部用户） ------------------------------ */
  function plRoleLabel(role) {
    const roles = (PLATFORM.catalog && PLATFORM.catalog.customer_roles) || [];
    return (roles.find(r => r.value === role) || {}).label || role || '';
  }
  function plScopeLabels(sc) {
    if (!sc) return '';
    const cat = PLATFORM.catalog || {};
    const chMap = {}, stMap = {};
    (cat.channels || []).forEach(c => { chMap[c.id] = c.label || c.id; });
    (cat.strategies || []).forEach(s => { stMap[s.key] = s.label || s.key; });
    const parts = [];
    if (Array.isArray(sc.channels)) parts.push('渠道：' + (sc.channels.length ? sc.channels.map(x => chMap[x] || x).join(' / ') : '无'));
    if (Array.isArray(sc.strategies)) parts.push('策略：' + (sc.strategies.length ? sc.strategies.map(x => stMap[x] || x).join(' / ') : '无'));
    return parts.join(' · ');
  }

  async function loadPlatformAllUsers() {
    const body = $('plAllUsersBody'); if (!body) return;
    if (!PLATFORM.allUsers.length) body.innerHTML = '<tr><td colspan="9" class="muted">加载中…</td></tr>';
    try {
      const d = await api('/api/platform/users');
      PLATFORM.allUsers = d.users || [];
      PLATFORM.allTenants = d.tenants || [];
      // 筛选与新建表单的客户下拉
      const tsel = $('plAllUsersTenant'), ntsel = $('plAllUserTenant');
      if (tsel) {
        const cur = tsel.value;
        tsel.innerHTML = '<option value="">全部客户</option>' + PLATFORM.allTenants.map(t =>
          `<option value="${t.id}">${plEsc(t.name)}${(t.status === 'active' && !t.expired) ? '' : '（' + plEsc(t.expired ? '已到期' : (t.status_label || t.status)) + '）'}</option>`).join('');
        if (cur && [...tsel.options].some(o => o.value === cur)) tsel.value = cur; else tsel.value = '';
      }
      if (ntsel) {
        const cur2 = ntsel.value;
        ntsel.innerHTML = PLATFORM.allTenants.length
          ? PLATFORM.allTenants.map(t => `<option value="${t.id}">${plEsc(t.name)}</option>`).join('')
          : '<option value="">请先在「客户管理」新建客户</option>';
        if (cur2 && [...ntsel.options].some(o => o.value === cur2)) ntsel.value = cur2;
      }
      const rflt = $('plAllUsersRole');
      if (rflt) {
        const curR = rflt.value;
        rflt.innerHTML = '<option value="">全部角色</option>' + (d.roles || []).map(r => `<option value="${r.value}">${plEsc(r.label)}</option>`).join('');
        if (curR) rflt.value = curR;
      }
      const rnew = $('plAllUserRole');
      if (rnew) rnew.innerHTML = (d.roles || []).map(r => `<option value="${r.value}">${plEsc(r.label)}</option>`).join('');
      renderAllUsersTable();
    } catch (e) {
      if (body) body.innerHTML = `<tr><td colspan="9" class="muted">读取失败：${plEsc(e.message)}</td></tr>`;
    }
  }

  function renderAllUsersTable() {
    const body = $('plAllUsersBody'); if (!body) return;
    const q = String(($('plAllUsersSearch') && $('plAllUsersSearch').value) || '').trim().toLowerCase();
    const ft = ($('plAllUsersTenant') && $('plAllUsersTenant').value) || '';
    const fr = ($('plAllUsersRole') && $('plAllUsersRole').value) || '';
    const all = PLATFORM.allUsers || [];
    const rows = all.filter(u => {
      if (ft && String(u.tenant_id) !== ft) return false;
      if (fr && u.role !== fr) return false;
      if (q) {
        const hay = [u.username, u.display_name, u.tenant_name, u.role, plRoleLabel(u.role)].join(' ').toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
    if ($('plAllUsersNote')) $('plAllUsersNote').textContent = `共 ${all.length} 个客户用户 · 当前显示 ${rows.length} 个`;
    if (!rows.length) {
      body.innerHTML = `<tr><td colspan="9" class="muted">${all.length ? '没有符合筛选条件的用户' : '还没有客户用户：可在上方选择客户并添加，或在「客户管理」为客户创建第一位管理员。'}</td></tr>`;
      return;
    }
    body.innerHTML = rows.map(u => {
      const shown = PLATFORM.revealedAll[u.id];
      let pwd;
      if (!u.has_password) pwd = '<span class="muted">仅哈希 · 重置后可查看</span>';
      else if (shown !== undefined) {
        pwd = `<span class="pl-pwd-wrap"><code class="pl-pwd">${plEsc(shown)}</code>` +
          (PLATFORM.canReveal ? `<button class="pl-eye on" type="button" data-plu-hide="${u.id}" title="隐藏密码" aria-label="隐藏密码">${eyeSvg(true)}</button>` : '') + '</span>';
      } else {
        pwd = `<span class="pl-pwd-wrap"><span class="pl-pwd-mask">••••••••</span>` +
          (PLATFORM.canReveal
            ? `<button class="pl-eye" type="button" data-plu-reveal="${u.id}" title="查看真实密码（仅超级管理员，操作写入审计）" aria-label="查看密码">${eyeSvg(false)}</button>`
            : '<span class="muted pl-eye-note" title="仅超级管理员可查看真实密码">仅超管可见</span>') + '</span>';
      }
      const scopeCell = u.role === 'admin'
        ? '<span class="pl-badge ok">全部权限</span>'
        : (u.feature_scope
          ? `<span class="pl-chip soft" title="${plEsc(plScopeLabels(u.feature_scope))}">${plEsc(plScopeLabels(u.feature_scope))}</span>`
          : '<span class="pl-badge">跟随客户全部</span>');
      return `<tr>` +
        `<td>${u.id}</td>` +
        `<td><b>${plEsc(u.tenant_name || '未分配客户')}</b></td>` +
        `<td><b>${plEsc(u.username)}</b></td><td>${plEsc(u.display_name || '')}</td>` +
        `<td>${plEsc(plRoleLabel(u.role))}</td>` +
        `<td class="pl-cell-chips">${scopeCell}</td>` +
        `<td><span class="pl-badge ${u.active ? 'ok' : 'warn'}">${u.active ? '启用' : '停用'}</span></td>` +
        `<td>${pwd}</td>` +
        `<td class="pl-ops">` +
          `<button class="btn ghost tiny" type="button" data-plu-reset="${u.id}">重置密码</button>` +
          `<button class="btn ghost tiny" type="button" data-plu-toggle="${u.id}">${u.active ? '停用' : '启用'}</button>` +
          `<button class="btn ghost tiny danger" type="button" data-plu-del="${u.id}">删除</button>` +
        `</td></tr>`;
    }).join('');
  }

  async function revealAllUserPassword(id) {
    try {
      const d = await plPost('/api/platform/users', { action: 'reveal_password', id: Number(id) });
      PLATFORM.revealedAll[id] = d.password;
      renderAllUsersTable();
    } catch (e) { plToast(e.message, 'error'); }
  }
  function resetAllUserPassword(id) {
    const u = (PLATFORM.allUsers || []).find(x => Number(x.id) === Number(id)); if (!u) return;
    if (typeof window.openResetPwdDialog !== 'function') return;
    window.openResetPwdDialog({
      title: '重置客户用户密码',
      subject: `用户「${u.username}」${u.display_name ? '（' + u.display_name + '）' : ''} · 客户「${u.tenant_name || ''}」`,
      confirmText: '确认重置',
    }, async (pwd) => {
      await plPost('/api/platform/users', { action: 'reset_password', id: Number(id), password: pwd });
      delete PLATFORM.revealedAll[id];
      plToast(`已重置「${u.username}」的密码`, 'success');
      await loadPlatformAllUsers();
    });
  }

  /* ------------------------------ 审计日志 ------------------------------ */
  const PL_AUDIT_LABELS = {
    tenant_create: '开通客户', tenant_update: '修改客户 / 授权', tenant_delete: '删除客户',
    tenant_account_assign: '归属投放账户', platform_owner_migrated: '旧管理员升级',
    user_create: '创建用户', user_update: '修改用户', user_delete: '删除用户', user_reset_password: '重置密码',
    user_change_password: '修改登录密码', platform_settings_save: '保存平台默认配置',
    platform_settings_reset: '恢复平台默认配置',
    platform_password_reveal: '查看客户密码', config_secret_update: '更新实例凭据',
    platform_save: '保存渠道凭据', platform_test: '渠道连通性测试',
    platform_account_add: '添加投放账户', platform_account_update: '修改投放账户',
    platform_account_delete: '删除投放账户', platform_account_default: '设置默认账户',
    quota_save: '保存额度', quota_commit: '提交额度', safety_config_save: '保存风控配置',
    safety_config_delete: '删除风控配置', safety_evaluate: '风控评估', signal_config_save: '保存信号配置',
    signal_config_delete: '删除信号配置', signal_capi_audit: 'CAPI 审计', signal_capi_live: 'CAPI 真实请求',
    template_save: '保存模板', template_delete: '删除模板', rule_create: '创建规则', rule_toggle: '启停规则',
    rule_delete: '删除规则', rule_evaluate: '规则巡检', rule_rollback: '规则回滚', growth_plan: '增长规划',
    target_save: '保存投放目标', target_delete: '删除投放目标', resource_add: '保存资源',
    strategy_save: '保存策略组', asset_upload: '上传素材', asset_update: '修改素材', asset_delete: '删除素材',
    job_cancel: '取消任务', job_retry: '重试任务', reports_sync: '同步报表', reports_demo: '生成演示数据',
    ads_archive_search: '广告库检索',
  };
  function plAuditLabel(a) { return PL_AUDIT_LABELS[a] || '其他操作'; }
  function parseAuditDetail(raw) {
    if (raw == null || raw === '') return {};
    if (typeof raw === 'object') return raw;
    try { const d = JSON.parse(String(raw)); return (d && typeof d === 'object') ? d : { raw: String(raw) }; }
    catch (e) { return { raw: String(raw) }; }
  }
  const PL_AUDIT_OBJECTS = {
    user: '用户', tenant: '客户', platform: '渠道', vault: '凭据库', asset: '素材',
    resource: '资源', strategy: '策略组', quota: '额度', job: '任务', template: '模板',
    insights: '报表', safety: '风控', signal: '信号', goal: '投放目标', growth: '增长规划',
    rule: '规则', ads_archive: '广告库',
  };
  const PL_AUDIT_GENERIC = {
    name: '名称', code: '编号', plan: '套餐', role: '角色', scope: '范围', tenant_id: '客户',
    username: '用户名', target: '目标用户', channels: '渠道', strategies: '策略', limits: '数量上限',
    days: '天数', rows: '数据行数', since: '起始日期', until: '截止日期', filename: '文件',
    size: '大小', kind: '类型', enabled: '是否启用', status: '状态', spend: '消耗',
    breaches: '触发项', proposals: '优化建议', ok: '是否通过', accounts: '账户数',
    fields: '变更项', params: '检索条件', type: '类型', account_id: '投放账户',
    new_job: '新任务编号', primary: '主账户', default: '设为默认', expires_days: '有效期天数',
    restricted: '限定权限', contact: '联系人', note: '备注', expires_at: '到期日',
    live: '真实请求', live_called: '已真实调用',
  };
  function plAuditRole(role, scope) {
    const cat = PLATFORM.catalog || {};
    const list = scope === 'platform' ? (cat.platform_roles || []) : (cat.customer_roles || []);
    const hit = list.find(r => r.value === role);
    if (hit && hit.label) return hit.label;
    return ({ admin: '管理员', operator: '投手', analyst: '分析师', viewer: '访客',
      super_admin: '超级管理员', platform_op: '平台运营' })[role] || role || '—';
  }
  function plAuditCatalogLabel(kind, id) {
    const cat = PLATFORM.catalog || {};
    const list = kind === 'plans' ? (cat.plans || []) : (cat[kind] || []);
    const hit = list.find(x => String(x.id != null ? x.id : x.key) === String(id));
    return hit ? String(hit.label || hit.name || id) : String(id == null ? '' : id);
  }
  function plAuditTenantRef(id) {
    const n = Number(id) || 0;
    if (!n) return '未分配客户';
    const lists = [PLATFORM.auditTenants || [], PLATFORM.tenants || [], PLATFORM.allTenants || []];
    for (const l of lists) {
      const t = l.find(x => Number(x.id) === n);
      if (t && t.name) return '客户「' + t.name + '」';
    }
    return '客户 #' + n;
  }
  function plAuditActor(action, d, x) {
    const col = (x && x.actor) ? String(x.actor) : '';
    if (col) return col;
    if (!d || typeof d !== 'object') return '';
    const by = d.by || d.actor;
    if (by) return String(by);
    if (action === 'user_change_password') return String(d.username || '');
    return '';
  }
  function plAuditValueText(v, key) {
    if (v == null || v === '') return '—';
    if (typeof v === 'boolean') return v ? '是' : '否';
    if (Array.isArray(v)) {
      if (!v.length) return '无';
      const shown = v.slice(0, 4).map(x => (typeof x === 'object' ? '…' : String(x)));
      return shown.join('、') + (v.length > 4 ? ` 等 ${v.length} 项` : '');
    }
    if (typeof v === 'object') return '';
    return String(v);
  }
  function plAuditGenericText(d) {
    if (!d || typeof d !== 'object') return '';
    if (d.raw && Object.keys(d).length === 1) return String(d.raw);
    const skip = new Set(['by', 'actor', 'password', 'new_password', 'raw', 'username', 'target']);
    const bits = [];
    Object.keys(d).forEach(k => {
      if (skip.has(k)) return;
      const val = plAuditValueText(d[k], k);
      if (!val) return;
      bits.push(`${PL_AUDIT_GENERIC[k] || '其他信息'}：${val}`);
    });
    return bits.join('，');
  }
  /* 把审计详情翻成一句人话：直接说清「谁对什么做了什么」，不展示字段名 / JSON */
  function plAuditDescribe(action, d, x) {
    const v = d || {};
    const chLabel = id => plAuditCatalogLabel('channels', id);
    switch (action) {
      case 'tenant_create': {
        const f = v.features || {};
        const ch = Array.isArray(f.channels) ? f.channels.length : 0;
        const st = Array.isArray(f.strategies) ? f.strategies.length : 0;
        const planHit = (PLATFORM.catalog && PLATFORM.catalog.plans || []).find(p => p.id === v.plan);
        const plan = (!v.plan || v.plan === 'custom' || !planHit) ? '自定义套餐' : planHit.label;
        return `开通了客户「${v.name || ''}」（编号 ${v.code || '—'}，${plan}，已开通 ${ch} 个渠道 / ${st} 项高级策略）`;
      }
      case 'tenant_update':
        return v.fields ? `修改了客户资料或开通权限（共 ${v.fields} 项变更）` : '修改了客户资料或开通权限';
      case 'tenant_delete':
        return `删除了客户「${v.name || ''}」`;
      case 'tenant_account_assign':
        return v.tenant_id
          ? `把投放账户 ${v.account_id || ''} 归属到${plAuditTenantRef(v.tenant_id)}`
          : `把投放账户 ${v.account_id || ''} 移出客户（改为未分配）`;
      case 'platform_owner_migrated':
        return '把旧管理员账号升级为平台超级管理员';
      case 'user_create': {
        const isPl = v.scope === 'platform';
        const bits = [plAuditRole(v.role, v.scope), isPl ? '平台团队' : plAuditTenantRef(v.tenant_id)];
        if (v.restricted) bits.push('限定了可见渠道与策略');
        return `创建了用户「${v.username || ''}」（${bits.join('，')}）`;
      }
      case 'user_update':
        return v.fields ? `修改了账号资料、角色或可见权限（共 ${v.fields} 项变更）` : '修改了账号资料、角色或可见权限';
      case 'user_delete':
        return '删除了该账号';
      case 'user_reset_password':
        return `重置了用户「${v.username || ''}」的登录密码（旧密码已失效）`;
      case 'user_change_password':
        return '修改了自己的登录密码（其他设备已下线）';
      case 'platform_password_reveal':
        return `查看了用户「${v.target || ''}」的登录密码（${plAuditTenantRef(v.tenant_id)}）`;
      case 'platform_settings_save':
        return '保存了新客户默认配置（下次新建客户自动带入）';
      case 'platform_settings_reset':
        return '把新客户默认配置恢复为出厂默认';
      case 'platform_save': {
        const n = Array.isArray(v.fields) ? v.fields.length : 0;
        return `保存了渠道「${chLabel(x.object_id)}」的凭据配置${n ? `（更新 ${n} 项）` : ''}`;
      }
      case 'platform_test':
        return `校验了渠道「${chLabel(x.object_id)}」的凭据配置（${v.ok ? '全部通过' : '存在未通过项'}）`;
      case 'platform_account_add':
        return `添加了投放账户${v.name ? '「' + v.name + '」' : ''}${v.account_id ? '（' + v.account_id + '）' : ''}`;
      case 'platform_account_update':
        return `修改了投放账户${v.name ? '「' + v.name + '」' : ''}${v.account_id ? '（' + v.account_id + '）' : ''}的设置`;
      case 'platform_account_delete':
        return `删除了投放账户${v.name ? '「' + v.name + '」' : ''}${v.account_id ? '（' + v.account_id + '）' : ''}`;
      case 'platform_account_default':
        return `把投放账户 ${v.account_id || ''} 设为默认账户`;
      case 'config_secret_update':
        return '更新了实例级访问凭据（API 令牌 / App Secret）';
      case 'asset_upload':
        return `上传了素材「${v.filename || ''}」`;
      case 'asset_update':
        return '修改了素材信息';
      case 'asset_delete':
        return `删除了素材「${v.filename || ''}」`;
      case 'resource_add':
        return `保存了资源「${v.name || ''}」`;
      case 'strategy_save':
        return `保存了策略组「${v.name || ''}」`;
      case 'template_save':
        return `保存了任务模板「${v.name || ''}」`;
      case 'template_delete':
        return '删除了任务模板';
      case 'quota_save':
        return '保存了数量额度设置';
      case 'rule_create':
        return `创建了自动规则「${v.name || ''}」`;
      case 'rule_toggle':
        return v.enabled ? '启用了自动规则' : '停用了自动规则';
      case 'rule_delete':
        return '删除了自动规则';
      case 'rule_evaluate':
        return '执行了规则巡检';
      case 'rule_rollback':
        return '回滚了规则配置';
      case 'safety_config_save':
        return '保存了风控配置';
      case 'safety_config_delete':
        return '删除了风控配置';
      case 'safety_evaluate':
        return `执行了风控评估（${v.status || '已完成'}${v.breaches ? '，触发 ' + v.breaches + ' 项' : ''}）`;
      case 'signal_config_save':
        return '保存了信号配置';
      case 'signal_config_delete':
        return '删除了信号配置';
      case 'signal_capi_audit':
        return '检查了转化回传（CAPI）数据';
      case 'signal_capi_live':
        return '向 Meta 发送了真实转化回传（CAPI）';
      case 'target_save':
        return '保存了投放目标';
      case 'target_delete':
        return '删除了投放目标';
      case 'growth_plan':
        return '生成了增长规划';
      case 'job_cancel':
        return '取消了任务';
      case 'job_retry':
        return v.new_job ? `重试了任务，生成新任务 #${v.new_job}` : '重试了任务';
      case 'reports_demo':
        return `生成了 ${v.days || 0} 天的演示报表数据（${v.rows || 0} 行）`;
      case 'reports_sync':
        return `同步了 ${v.since || ''} 至 ${v.until || ''} 的报表数据（${v.rows || 0} 行）`;
      case 'ads_archive_search':
        return '检索了 Meta 广告库';
      default:
        return plAuditGenericText(v);
    }
  }
  function plAuditObjectType(t) { return PL_AUDIT_OBJECTS[t] || '其他'; }
  function plAuditObjectId(t, id) {
    if (id == null || id === '') return '—';
    if (t === 'platform' && ['facebook', 'tiktok', 'google', 'kwai', 'taboola', 'outbrain', 'microsoft', 'apple'].includes(String(id))) {
      return plAuditCatalogLabel('channels', id);
    }
    return String(id);
  }

  function auditTenantName(tid) {
    const id = Number(tid) || 0;
    if (!id) return '平台级';
    const lists = [PLATFORM.auditTenants || [], PLATFORM.tenants || [], PLATFORM.allTenants || []];
    for (const l of lists) {
      const t = l.find(x => Number(x.id) === id);
      if (t && t.name) return t.name;
    }
    return '客户 #' + id;
  }

  function renderAuditTenantMenu() {
    const meta = PLATFORM.auditScopeMeta || {};
    const ts = PLATFORM.auditTenants || [];
    const cur = PLATFORM.auditTenant || '';
    const sel = $('plAuditTenant');
    if (sel) {
      sel.innerHTML = [
        `<option value="">全部客户（${Number(meta.total_count) || 0} 条）</option>`,
        ...ts.map(t => `<option value="${t.id}">${plEsc(t.name)}（${Number(t.user_count) || 0} 个用户 · ${Number(t.audit_count) || 0} 条）</option>`),
        `<option value="platform">平台级 / 未归属（${Number(meta.platform_count) || 0} 条）</option>`,
      ].join('');
      sel.value = cur;
    }
    const box = $('plAuditTenantMeta');
    if (!box) return;
    if (cur === 'platform') {
      box.innerHTML = `<span class="pl-audit-meta-pill"><b>平台级操作</b>${Number(meta.platform_count) || 0} 条</span>` +
        `<span class="pl-audit-meta-hint">渠道凭据、实例配置、平台团队等不属于具体客户的记录</span>`;
      return;
    }
    if (/^\d+$/.test(cur)) {
      const t = ts.find(x => String(x.id) === cur);
      const nm = t ? t.name : ('客户 #' + cur);
      const cnt = t ? Number(t.audit_count) || 0 : 0;
      const ucnt = t ? Number(t.user_count) || 0 : 0;
      box.innerHTML = `<span class="pl-audit-meta-pill strong"><b>客户「${plEsc(nm)}」</b>${ucnt} 个账号 · 累计 ${cnt} 条操作</span>` +
        `<span class="pl-audit-meta-hint">包含该客户管理员与全部子用户的每一项操作，以及平台方对该客户的授权 / 用户 / 密码操作</span>`;
      return;
    }
    box.innerHTML = `<span class="pl-audit-meta-pill"><b>全部客户</b>${ts.length} 个客户 · 累计 ${Number(meta.total_count) || 0} 条</span>` +
      `<span class="pl-audit-meta-hint">从左侧「客户账号」菜单选择具体客户，可查看该账号及其子用户的全部操作记录</span>`;
  }

  function auditScopeSummary() {
    const scope = PLATFORM.auditTenant || '';
    if (scope === 'platform') return '平台级记录累计 ' + (Number((PLATFORM.auditScopeMeta || {}).platform_count) || 0) + ' 条';
    if (/^\d+$/.test(scope)) {
      const t = (PLATFORM.auditTenants || []).find(x => String(x.id) === scope);
      return '客户「' + (t ? t.name : '#' + scope) + '」累计 ' + (t ? (Number(t.audit_count) || 0) : 0) + ' 条';
    }
    return '全部客户累计 ' + (Number((PLATFORM.auditScopeMeta || {}).total_count) || 0) + ' 条';
  }

  async function loadPlatformAudit() {
    const body = $('plAuditBody'); if (!body) return;
    const limSel = $('plAuditLimit');
    const limit = Number((limSel && limSel.value) || PLATFORM.auditLimit || 300);
    PLATFORM.auditLimit = limit;
    if (!PLATFORM.audit.length) body.innerHTML = '<tr><td colspan="7" class="muted">加载中…</td></tr>';
    const scope = PLATFORM.auditTenant || '';
    const params = new URLSearchParams({ limit: String(limit) });
    if (scope === 'platform') params.set('tenant_id', '0');
    else if (/^\d+$/.test(scope)) params.set('tenant_id', scope);
    try {
      const d = await api('/api/audit?' + params.toString());
      PLATFORM.audit = d.audit || [];
      PLATFORM.auditTenants = d.tenants || [];
      PLATFORM.auditScopeMeta = { platform_count: d.platform_count || 0, total_count: d.total_count || 0, tenant_id: d.tenant_id };
      // 选中的客户被删除或不存在：回落到全部客户
      if (/^\d+$/.test(scope) && !PLATFORM.auditTenants.some(t => String(t.id) === scope)) {
        PLATFORM.auditTenant = '';
        await loadPlatformAudit();
        return;
      }
      renderAuditTenantMenu();
      const sel = $('plAuditAction');
      if (sel) {
        const cur = sel.value;
        const actions = [...new Set(PLATFORM.audit.map(x => x.action))].sort();
        sel.innerHTML = '<option value="">全部动作</option>' + actions.map(a =>
          `<option value="${plEsc(a)}">${plEsc(plAuditLabel(a))}</option>`).join('');
        if (cur && actions.includes(cur)) sel.value = cur; else sel.value = '';
      }
      renderPlatformAudit();
    } catch (e) {
      if (body) body.innerHTML = `<tr><td colspan="7" class="muted">读取失败：${plEsc(e.message)}</td></tr>`;
    }
  }

  function renderPlatformAudit() {
    const body = $('plAuditBody'); if (!body) return;
    const searchEl = $('plAuditSearch');
    const q = String((searchEl && searchEl.value) || '').trim().toLowerCase();
    const fa = ($('plAuditAction') && $('plAuditAction').value) || '';
    const all = PLATFORM.audit || [];
    const rowTenant = x => (Number(x.tenant_id) || 0) ? auditTenantName(x.tenant_id) : '平台级';
    const rows = all.filter(x => {
      if (fa && x.action !== fa) return false;
      if (!q) return true;
      const d = parseAuditDetail(x.detail);
      const actor = plAuditActor(x.action, d, x);
      const hay = [x.action, plAuditLabel(x.action), plAuditObjectType(x.object_type), x.object_id, x.at,
        actor, rowTenant(x), plAuditDescribe(x.action, d, x)].join(' ').toLowerCase();
      return hay.includes(q);
    });
    const limitN = Number(PLATFORM.auditLimit) || 300;
    if ($('plAuditNote')) {
      $('plAuditNote').textContent = `${auditScopeSummary()} · 已载入最近 ${all.length} 条 · 当前显示 ${rows.length} 条` +
        (all.length >= limitN ? `（默认最多显示 ${limitN} 条）` : '');
    }
    // 操作账号汇总：所选客户下的管理员与全部子用户，点账号即可按其筛选
    const actorsBox = $('plAuditActors');
    if (actorsBox) {
      const amap = new Map();
      all.forEach(x => {
        const d = parseAuditDetail(x.detail);
        const a = plAuditActor(x.action, d, x) || '未记录';
        amap.set(a, (amap.get(a) || 0) + 1);
      });
      const list = [...amap.entries()].sort((a, b) => b[1] - a[1]);
      if (!list.length) { actorsBox.hidden = true; actorsBox.innerHTML = ''; }
      else {
        actorsBox.hidden = false;
        const raw = String((searchEl && searchEl.value) || '').trim();
        actorsBox.innerHTML = '<span class="pl-audit-actors-label">操作账号</span>' + list.map(([name, n]) => {
          const dis = name === '未记录';
          const on = !dis && raw === name;
          return `<button type="button" class="pl-audit-actor-chip${on ? ' active' : ''}" data-pl-audit-actor="${plEsc(name)}"${dis ? ' disabled' : ''} title="${on ? '再点一次取消筛选' : '只看该账号的操作'}">` +
            `<i>${plEsc(dis ? '?' : name.slice(0, 1).toUpperCase())}</i><b>${plEsc(name)}</b><span>${n}</span></button>`;
        }).join('');
      }
    }
    const statBox = $('plAuditStats');
    if (statBox) {
      const counts = {};
      all.forEach(x => { counts[x.action] = (counts[x.action] || 0) + 1; });
      const picks = ['platform_password_reveal', 'user_create', 'user_reset_password', 'tenant_create', 'tenant_update', 'platform_save', 'config_secret_update'];
      const chips = picks.filter(k => counts[k]).map(k =>
        `<span class="pl-audit-chip${k === 'platform_password_reveal' ? ' warn' : ''}"><b>${plEsc(plAuditLabel(k))}</b><span>${counts[k]}</span></span>`).join('');
      statBox.innerHTML = chips || '<span class="muted">所选范围暂无重点动作记录</span>';
    }
    if (!rows.length) {
      const scope = PLATFORM.auditTenant || '';
      const empty = all.length ? '没有符合筛选条件的记录'
        : (/^\d+$/.test(scope) ? '该客户暂无操作记录' : (scope === 'platform' ? '暂无平台级操作记录' : '暂无审计记录'));
      body.innerHTML = `<tr><td colspan="7" class="muted">${empty}</td></tr>`;
      return;
    }
    body.innerHTML = rows.map(x => {
      const d = parseAuditDetail(x.detail);
      const actor = plAuditActor(x.action, d, x);
      const desc = plAuditDescribe(x.action, d, x);
      const danger = x.action === 'platform_password_reveal';
      const tid = Number(x.tenant_id) || 0;
      const tname = auditTenantName(tid);
      const objType = plAuditObjectType(x.object_type);
      const objId = plAuditObjectId(x.object_type, x.object_id);
      const objCell = (objId && objId !== '—') ? `${plEsc(objType)} <em>${plEsc(objId)}</em>` : plEsc(objType);
      const initial = actor ? actor.slice(0, 1).toUpperCase() : '·';
      return `<tr>` +
        `<td class="pl-muted-id">${x.id}</td>` +
        `<td class="pl-nowrap pl-audit-time">${plEsc(String(x.at || '').replace('T', ' ').slice(0, 19))}</td>` +
        `<td class="pl-nowrap">${tid ? `<span class="pl-tenant-tag" title="客户 #${tid}">${plEsc(tname)}</span>` : '<span class="muted">平台级</span>'}</td>` +
        `<td class="pl-nowrap"><span class="pl-audit-actor">${actor ? `<i>${plEsc(initial)}</i><b>${plEsc(actor)}</b>` : '<span class="muted">—</span>'}</span></td>` +
        `<td><span class="pl-badge${danger ? ' warn' : ''}">${plEsc(plAuditLabel(x.action))}</span></td>` +
        `<td class="pl-nowrap pl-audit-obj">${objCell}</td>` +
        `<td class="pl-audit-detail">${plEsc(desc)}</td>` +
        `</tr>`;
    }).join('');
  }

  /* ------------------------------ 系统设置（仅超级管理员）：平台信息 + 新客户默认配置 + 账号安全 ------------------------------ */
  async function ensurePlatformSettings(force) {
    if (PLATFORM.settings && !force) return PLATFORM.settings;
    try {
      const d = await api('/api/platform/settings');
      PLATFORM.settings = d.settings || null;
      PLATFORM.settingsInfo = d.info || null;
    } catch (e) { /* keep cached / null */ }
    return PLATFORM.settings;
  }

  function updatePlatformDefCounts() {
    const chBox = $('plDefChannels'), stBox = $('plDefStrategies');
    if ($('plDefChanCount') && chBox) $('plDefChanCount').textContent = `已选 ${chBox.querySelectorAll('[data-pl-def-ch]:checked').length} / ${chBox.querySelectorAll('[data-pl-def-ch]').length}`;
    if ($('plDefStratCount') && stBox) $('plDefStratCount').textContent = `已选 ${stBox.querySelectorAll('[data-pl-def-st]:checked').length} / ${stBox.querySelectorAll('[data-pl-def-st]').length}`;
  }

  function renderPlatformSettings() {
    const cat = PLATFORM.catalog || { channels: [], strategies: [], plans: [] };
    const def = PLATFORM.settings || {};
    const info = PLATFORM.settingsInfo || {};
    const box = $('plSysInfo');
    if (box) {
      const n = (v, fallback) => (v == null ? fallback : v);
      const db = Number(info.db_bytes);
      const dbText = !isFinite(db) || db < 0 ? '—' : (db >= 1048576 ? (db / 1048576).toFixed(1) + ' MB' : Math.max(1, Math.round(db / 1024)) + ' KB');
      const cells = [
        ['平台版本', 'v' + n(info.version, '—'), ''],
        ['客户总数', `${n(info.tenants_total, '—')} 位`, `活跃 ${n(info.tenants_active, 0)} · 停用/到期 ${n(info.tenants_suspended, 0)}`],
        ['平台团队账号', `${n(info.platform_users, '—')} 个`, ''],
        ['客户用户', `${n(info.customer_users, '—')} 个`, ''],
        ['渠道 / 策略 / 套餐', `${n(info.channels_total, (cat.channels || []).length)} / ${n(info.strategies_total, (cat.strategies || []).length)} / ${n(info.plans_total, (cat.plans || []).length)}`, ''],
        ['数据库大小', dbText, ''],
        ['审计日志', `${n(info.audit_count, '—')} 条`, ''],
      ];
      box.innerHTML = cells.map(([k, v, sub]) =>
        `<div class="pl-sys-cell"><span>${plEsc(k)}</span><b>${plEsc(String(v))}</b>${sub ? `<em>${plEsc(sub)}</em>` : ''}</div>`).join('');
    }
    const psel = $('plDefPlan');
    if (psel) {
      psel.innerHTML = (cat.plans || []).map(p => `<option value="${plEsc(p.id)}">${plEsc(p.label)}</option>`).join('') +
        '<option value="custom">自定义组合</option>';
      psel.value = (cat.plans || []).some(p => p.id === def.plan) ? def.plan : 'custom';
    }
    if ($('plDefExpireDays')) $('plDefExpireDays').value = Number(def.expires_days) || 0;
    if ($('plDefMaxUsers')) $('plDefMaxUsers').value = Number((def.limits || {}).max_users) || 0;
    if ($('plDefMaxAccounts')) $('plDefMaxAccounts').value = Number((def.limits || {}).max_accounts) || 0;
    const chSet = new Set(Array.isArray(def.channels) ? def.channels : ['facebook']);
    const stSet = new Set(Array.isArray(def.strategies) ? def.strategies : ['report_export']);
    const chBox = $('plDefChannels'), stBox = $('plDefStrategies');
    if (chBox) chBox.innerHTML = (cat.channels || []).map(c =>
      `<label class="pl-check"><input type="checkbox" data-pl-def-ch="${plEsc(c.id)}"${chSet.has(c.id) ? ' checked' : ''}>` +
      `<span class="pl-check-dot" style="background:${plEsc(c.color || '#0a84ff')}"></span>` +
      `<span class="pl-check-main"><b>${plEsc(c.label)}</b><em>${plEsc(c.name || c.id)}</em></span></label>`).join('');
    if (stBox) stBox.innerHTML = (cat.strategies || []).map(s =>
      `<label class="pl-check pl-check-wide"><input type="checkbox" data-pl-def-st="${plEsc(s.key)}"${stSet.has(s.key) ? ' checked' : ''}>` +
      `<span class="pl-check-main"><b>${plEsc(s.label)}</b><em>${plEsc(s.desc || '')}</em></span></label>`).join('');
    updatePlatformDefCounts();
    if ($('plPwdAccount')) {
      const role = PLATFORM.isSuperAdmin ? '超级管理员' : (PLATFORM.roleLabel || '平台运营');
      $('plPwdAccount').value = (PLATFORM.username || '当前账号') + ' · ' + role;
    }
  }

  function collectPlatformDefaults() {
    return {
      plan: ($('plDefPlan') && $('plDefPlan').value) || 'meta',
      channels: [...document.querySelectorAll('#plDefChannels [data-pl-def-ch]:checked')].map(x => x.dataset.plDefCh),
      strategies: [...document.querySelectorAll('#plDefStrategies [data-pl-def-st]:checked')].map(x => x.dataset.plDefSt),
      limits: {
        max_users: Math.max(0, Number(($('plDefMaxUsers') && $('plDefMaxUsers').value) || 0) || 0),
        max_accounts: Math.max(0, Number(($('plDefMaxAccounts') && $('plDefMaxAccounts').value) || 0) || 0),
      },
      expires_days: Math.max(0, Math.min(3650, Number(($('plDefExpireDays') && $('plDefExpireDays').value) || 0) || 0)),
    };
  }

  async function submitPlatformDefaults(action) {
    const msg = $('plDefMsg');
    try {
      const body = action === 'reset' ? { action: 'reset' } : { action: 'save', settings: collectPlatformDefaults() };
      await plPost('/api/platform/settings', body);
      await ensurePlatformSettings(true);
      renderPlatformSettings();
      if (msg) {
        msg.textContent = action === 'reset' ? '已恢复为平台默认配置' : '新客户默认配置已保存，下次新建客户自动带入';
        msg.className = 'msg ok';
      }
      plToast(action === 'reset' ? '已恢复默认配置' : '默认配置已保存', 'success');
    } catch (e) {
      if (msg) { msg.textContent = e.message; msg.className = 'msg err'; }
      plToast(e.message, 'error');
    }
  }

  async function submitPlatformPassword(e) {
    if (e) e.preventDefault();
    const msg = $('plPwdMsg');
    const oldP = ($('plPwdOld') && $('plPwdOld').value) || '';
    const newP = ($('plPwdNew') && $('plPwdNew').value) || '';
    const cf = ($('plPwdConfirm') && $('plPwdConfirm').value) || '';
    let err = '';
    if (!oldP) err = '请输入当前密码';
    else if (newP.length < 6) err = '新密码至少 6 位';
    else if (newP !== cf) err = '两次输入的新密码不一致';
    else if (newP === oldP) err = '新密码不能与当前密码相同';
    if (err) {
      if (msg) { msg.textContent = err; msg.className = 'msg err'; }
      plToast(err, 'error');
      return;
    }
    try {
      await plPost('/api/platform/password', { old_password: oldP, new_password: newP });
      ['plPwdOld', 'plPwdNew', 'plPwdConfirm'].forEach(id => { if ($(id)) $(id).value = ''; });
      if (msg) { msg.textContent = '密码已修改；当前登录保持有效，其他登录会话已失效'; msg.className = 'msg ok'; }
      plToast('登录密码已修改', 'success');
    } catch (e2) {
      if (msg) { msg.textContent = e2.message; msg.className = 'msg err'; }
      plToast(e2.message, 'error');
    }
  }

  async function loadPlatformSettings() {
    if (!PLATFORM.isSuperAdmin) { setPlTab('dash'); return; }
    await ensurePlatformSettings(true);
    renderPlatformSettings();
  }

  function bindPlatform() {
    const root = $('view-platform');

    if ($('plRefreshBtn')) $('plRefreshBtn').addEventListener('click', () => loadPlatform(PLATFORM.tab));
    if ($('plLogoutBtn')) $('plLogoutBtn').addEventListener('click', () => {
      const btn = $('iamLogoutBtn');
      if (btn) btn.click();
    });
    const mobileTabs = $('plMobileTabs');
    if (mobileTabs) mobileTabs.addEventListener('click', (e) => {
      const b = e.target.closest('.pl-mtab');
      if (b) openPlatformTab(b.dataset.plTab);
    });

    // 用户管理（跨客户全部客户用户）
    if ($('plAllUsersRefresh')) $('plAllUsersRefresh').addEventListener('click', () => loadPlatformAllUsers());
    ['plAllUsersSearch', 'plAllUsersTenant', 'plAllUsersRole'].forEach(id => {
      const el = $(id); if (!el) return;
      el.addEventListener(id === 'plAllUsersSearch' ? 'input' : 'change', () => renderAllUsersTable());
    });
    if ($('plAllUsersAddForm')) $('plAllUsersAddForm').addEventListener('submit', async (e) => {
      e.preventDefault();
      const tsel = $('plAllUserTenant');
      const tid = Number((tsel && tsel.value) || 0);
      if (!tid) { plToast('请先在「客户管理」新建客户，再为客户添加用户', 'error'); return; }
      try {
        await plPost('/api/platform/users', {
          action: 'create', tenant_id: tid,
          username: $('plAllUserUsername').value.trim(),
          display_name: $('plAllUserDisplay').value.trim(),
          password: $('plAllUserPassword').value,
          role: $('plAllUserRole').value,
        });
        ['plAllUserUsername', 'plAllUserDisplay', 'plAllUserPassword'].forEach(id => { if ($(id)) $(id).value = ''; });
        plToast('客户用户已添加', 'success');
        await loadPlatformAllUsers();
      } catch (err) { plToast(err.message, 'error'); }
    });
    if ($('plAllUsersBody')) $('plAllUsersBody').addEventListener('click', (e) => {
      const rv = e.target.closest('[data-plu-reveal]');
      if (rv) { revealAllUserPassword(rv.dataset.pluReveal); return; }
      const hd = e.target.closest('[data-plu-hide]');
      if (hd) { delete PLATFORM.revealedAll[hd.dataset.pluHide]; renderAllUsersTable(); return; }
      const rs = e.target.closest('[data-plu-reset]');
      if (rs) { resetAllUserPassword(rs.dataset.pluReset); return; }
      const tg = e.target.closest('[data-plu-toggle]');
      if (tg) {
        const u = (PLATFORM.allUsers || []).find(x => String(x.id) === String(tg.dataset.pluToggle)); if (!u) return;
        plPost('/api/platform/users', { action: 'update', id: Number(u.id), active: !u.active })
          .then(() => { plToast(u.active ? '用户已停用' : '用户已启用', 'success'); return loadPlatformAllUsers(); })
          .catch(err => plToast(err.message, 'error'));
        return;
      }
      const dl = e.target.closest('[data-plu-del]');
      if (dl) {
        const u = (PLATFORM.allUsers || []).find(x => String(x.id) === String(dl.dataset.pluDel)); if (!u) return;
        if (!window.confirm(`删除客户「${u.tenant_name || ''}」用户「${u.username}」？该操作不可撤销。`)) return;
        plPost('/api/platform/users', { action: 'delete', id: Number(u.id) })
          .then(() => { plToast('用户已删除', 'success'); return loadPlatformAllUsers(); })
          .catch(err => plToast(err.message, 'error'));
      }
    });

    // 审计日志
    if ($('plAuditRefresh')) $('plAuditRefresh').addEventListener('click', () => loadPlatformAudit());
    if ($('plAuditSearch')) $('plAuditSearch').addEventListener('input', () => renderPlatformAudit());
    if ($('plAuditAction')) $('plAuditAction').addEventListener('change', () => renderPlatformAudit());
    if ($('plAuditLimit')) $('plAuditLimit').addEventListener('change', () => loadPlatformAudit());
    if ($('plAuditTenant')) $('plAuditTenant').addEventListener('change', () => {
      PLATFORM.auditTenant = $('plAuditTenant').value || '';
      const inp = $('plAuditSearch'); if (inp) inp.value = '';
      loadPlatformAudit();
    });
    if ($('plAuditActors')) $('plAuditActors').addEventListener('click', (e) => {
      const chip = e.target.closest('[data-pl-audit-actor]');
      if (!chip || chip.disabled) return;
      const name = chip.dataset.plAuditActor || '';
      const inp = $('plAuditSearch'); if (!inp) return;
      inp.value = inp.value.trim() === name ? '' : name;
      renderPlatformAudit();
    });

    // 系统设置（仅超级管理员）：新客户默认配置 + 账号安全
    if ($('plDefSave')) $('plDefSave').addEventListener('click', () => submitPlatformDefaults('save'));
    if ($('plDefReset')) $('plDefReset').addEventListener('click', () => submitPlatformDefaults('reset'));
    if ($('plPwdForm')) $('plPwdForm').addEventListener('submit', submitPlatformPassword);
    if ($('plDefPlan')) $('plDefPlan').addEventListener('change', (e) => {
      const p = ((PLATFORM.catalog && PLATFORM.catalog.plans) || []).find(x => x.id === e.target.value);
      if (!p) return;
      document.querySelectorAll('#plDefChannels [data-pl-def-ch]').forEach(x => { x.checked = (p.channels || []).includes(x.dataset.plDefCh); });
      document.querySelectorAll('#plDefStrategies [data-pl-def-st]').forEach(x => { x.checked = (p.strategies || []).includes(x.dataset.plDefSt); });
      updatePlatformDefCounts();
    });
    if (root) {
      root.addEventListener('change', (e) => {
        if (e.target.matches('#plDefChannels [data-pl-def-ch], #plDefStrategies [data-pl-def-st]')) {
          const psel = $('plDefPlan'); if (psel) psel.value = 'custom';
          updatePlatformDefCounts();
        }
      });
      root.addEventListener('click', (e) => {
        const ca = e.target.closest('[data-pl-def-chan-all]');
        if (ca) {
          const on = ca.dataset.plDefChanAll === '1';
          document.querySelectorAll('#plDefChannels [data-pl-def-ch]').forEach(x => { x.checked = on; });
          const psel = $('plDefPlan'); if (psel) psel.value = 'custom';
          updatePlatformDefCounts();
          return;
        }
        const sa = e.target.closest('[data-pl-def-strat-all]');
        if (sa) {
          const on = sa.dataset.plDefStratAll === '1';
          document.querySelectorAll('#plDefStrategies [data-pl-def-st]').forEach(x => { x.checked = on; });
          const psel = $('plDefPlan'); if (psel) psel.value = 'custom';
          updatePlatformDefCounts();
        }
      });
    }
    document.querySelectorAll('#plDaysSeg [data-pl-days]').forEach(btn => btn.addEventListener('click', () => {
      PLATFORM.days = Number(btn.dataset.plDays) || 0;
      document.querySelectorAll('#plDaysSeg [data-pl-days]').forEach(b => b.classList.toggle('active', b === btn));
      loadPlatformDash();
    }));
    if ($('plNewTenantBtn')) $('plNewTenantBtn').addEventListener('click', () => openTenantModal(null));
    if ($('plTenantSaveBtn')) $('plTenantSaveBtn').addEventListener('click', saveTenant);

    // tenant modal: plan cards / checkboxes / select all
    const tenantModal = $('plTenantModal');
    if (tenantModal) tenantModal.addEventListener('click', (e) => {
      const close = e.target.closest('[data-pl-close]'); if (close) { closeModal(close.dataset.plClose); return; }
      if (e.target === tenantModal) { closeModal('plTenantModal'); return; }
      const plan = e.target.closest('[data-pl-plan]');
      if (plan) {
        const p = (PLATFORM.catalog.plans || []).find(x => x.id === plan.dataset.plPlan); if (!p) return;
        PLATFORM.formPlan = p.id;
        document.querySelectorAll('#plPlanGrid [data-pl-plan]').forEach(b => b.classList.toggle('active', b === plan));
        document.querySelectorAll('#plChannelChecks [data-pl-ch]').forEach(x => { x.checked = (p.channels || []).includes(x.dataset.plCh); });
        document.querySelectorAll('#plStrategyChecks [data-pl-st]').forEach(x => { x.checked = (p.strategies || []).includes(x.dataset.plSt); });
        updatePlCheckCounts(); return;
      }
      const chAll = e.target.closest('[data-pl-chan-all]');
      if (chAll) {
        const mode = chAll.dataset.plChanAll;
        document.querySelectorAll('#plChannelChecks [data-pl-ch]').forEach(x => {
          x.checked = mode === '1' ? true : (mode === 'meta' ? x.dataset.plCh === 'facebook' : false);
        });
        updatePlCheckCounts(); return;
      }
      const stAll = e.target.closest('[data-pl-strat-all]');
      if (stAll) {
        const mode = stAll.dataset.plStratAll;
        document.querySelectorAll('#plStrategyChecks [data-pl-st]').forEach(x => { x.checked = mode === '1'; });
        updatePlCheckCounts(); return;
      }
    });
    if (tenantModal) tenantModal.addEventListener('change', (e) => {
      if (e.target.matches('#plChannelChecks [data-pl-ch], #plStrategyChecks [data-pl-st]')) {
        PLATFORM.formPlan = 'custom';
        document.querySelectorAll('#plPlanGrid [data-pl-plan]').forEach(b => b.classList.remove('active'));
        updatePlCheckCounts();
      }
    });

    // users modal
    const usersModal = $('plUsersModal');
    if (usersModal) usersModal.addEventListener('click', (e) => {
      const close = e.target.closest('[data-pl-close]'); if (close) { closeModal(close.dataset.plClose); return; }
      if (e.target === usersModal) { closeModal('plUsersModal'); return; }
      const rv = e.target.closest('[data-pl-user-reveal]');
      if (rv) { revealUserPassword(rv.dataset.plUserReveal); return; }
      const hd = e.target.closest('[data-pl-user-hide]');
      if (hd) { delete PLATFORM.revealed[hd.dataset.plUserHide]; renderUsersTable(); return; }
      const rs = e.target.closest('[data-pl-user-reset]');
      if (rs) { resetUserPassword(rs.dataset.plUserReset); return; }
      const tg = e.target.closest('[data-pl-user-toggle]');
      if (tg) {
        const u = (PLATFORM.users || []).find(x => String(x.id) === String(tg.dataset.plUserToggle)); if (!u) return;
        plPost('/api/platform/users', { action: 'update', id: Number(u.id), active: !u.active })
          .then(() => { plToast(u.active ? '用户已停用' : '用户已启用', 'success'); return loadTenantUsers(); })
          .catch(err => plToast(err.message, 'error'));
        return;
      }
      const dl = e.target.closest('[data-pl-user-del]');
      if (dl) {
        const u = (PLATFORM.users || []).find(x => String(x.id) === String(dl.dataset.plUserDel)); if (!u) return;
        if (!window.confirm(`删除用户「${u.username}」？该操作不可撤销。`)) return;
        plPost('/api/platform/users', { action: 'delete', id: Number(u.id) })
          .then(() => { plToast('用户已删除', 'success'); return loadTenantUsers(); })
          .catch(err => plToast(err.message, 'error'));
        return;
      }
      const asg = e.target.closest('[data-pl-assign-account]');
      if (asg) { assignTenantAccount(asg.dataset.plAssignAccount); return; }
    });
    if ($('plUserForm')) $('plUserForm').addEventListener('submit', async (e) => {
      e.preventDefault();
      const tid = PLATFORM.usersTenant; if (!tid) return;
      try {
        await plPost('/api/platform/users', {
          action: 'create', tenant_id: Number(tid),
          username: $('plUserUsername').value.trim(),
          display_name: $('plUserDisplay').value.trim(),
          password: $('plUserPassword').value,
          role: $('plUserRole').value,
        });
        $('plUserUsername').value = ''; $('plUserDisplay').value = ''; $('plUserPassword').value = '';
        plToast('客户用户已添加', 'success');
        await loadTenantUsers();
      } catch (err) { plToast(err.message, 'error'); }
    });

    // tenant table action delegation
    document.addEventListener('click', async (e) => {
      const users = e.target.closest('[data-pl-tenant-users]');
      if (users) { openUsersModal(Number(users.dataset.plTenantUsers)); return; }
      const edit = e.target.closest('[data-pl-tenant-edit]');
      if (edit) { const t = tenantById(edit.dataset.plTenantEdit); if (t) openTenantModal(t); return; }
      const tg = e.target.closest('[data-pl-tenant-toggle]');
      if (tg) {
        const t = tenantById(tg.dataset.plTenantToggle); if (!t) return;
        const next = t.status === 'active' ? 'suspended' : 'active';
        plPost('/api/platform/tenants', { action: 'update', id: t.id, status: next })
          .then(() => { plToast(next === 'active' ? '客户已启用' : '客户已停用', 'success'); return Promise.all([loadPlatformTenants(), loadPlatformDash()]); })
          .catch(err => plToast(err.message, 'error'));
        return;
      }
      const del = e.target.closest('[data-pl-tenant-del]');
      if (del) {
        const t = tenantById(del.dataset.plTenantDel); if (!t) return;
        if (!window.confirm(`删除客户「${t.name}」？\n仅当该客户名下没有用户时可删除；否则请先停用或删除用户。`)) return;
        plPost('/api/platform/tenants', { action: 'delete', id: t.id })
          .then(() => { plToast('客户已删除', 'success'); return Promise.all([loadPlatformTenants(), loadPlatformDash()]); })
          .catch(err => plToast(err.message, 'error'));
        return;
      }
      const rank = e.target.closest('[data-pl-rank-tenant]');
      if (rank) {
        const id = Number(rank.dataset.plRankTenant);
        if (id) { setPlTab('tenants'); loadPlatform('tenants'); }
        return;
      }
      // staff actions
      const sr = e.target.closest('[data-pl-staff-reset]');
      if (sr) {
        const u = (PLATFORM.staff || []).find(x => String(x.id) === String(sr.dataset.plStaffReset)); if (!u) return;
        if (typeof window.openResetPwdDialog !== 'function') return;
        window.openResetPwdDialog({
          title: '重置平台成员密码',
          subject: `平台成员「${u.username}」${u.display_name ? '（' + u.display_name + '）' : ''}`,
          confirmText: '确认重置',
        }, async (pwd) => {
          await plPost('/api/platform/staff', { action: 'reset_password', id: Number(u.id), password: pwd });
          plToast(`已重置「${u.username}」的密码`, 'success');
          await loadPlatformStaff();
        });
        return;
      }
      const st = e.target.closest('[data-pl-staff-toggle]');
      if (st) {
        const u = (PLATFORM.staff || []).find(x => String(x.id) === String(st.dataset.plStaffToggle)); if (!u) return;
        plPost('/api/platform/staff', { action: 'update', id: Number(u.id), active: !u.active })
          .then(() => { plToast(u.active ? '成员已停用' : '成员已启用', 'success'); return loadPlatformStaff(); })
          .catch(err => plToast(err.message, 'error'));
        return;
      }
      const sd = e.target.closest('[data-pl-staff-del]');
      if (sd) {
        const u = (PLATFORM.staff || []).find(x => String(x.id) === String(sd.dataset.plStaffDel)); if (!u) return;
        if (!window.confirm(`删除平台成员「${u.username}」？`)) return;
        plPost('/api/platform/staff', { action: 'delete', id: Number(u.id) })
          .then(() => { plToast('成员已删除', 'success'); return loadPlatformStaff(); })
          .catch(err => plToast(err.message, 'error'));
        return;
      }
    });

    if ($('plStaffForm')) $('plStaffForm').addEventListener('submit', async (e) => {
      e.preventDefault();
      try {
        await plPost('/api/platform/staff', {
          action: 'create',
          username: $('plStaffUsername').value.trim(),
          display_name: $('plStaffDisplay').value.trim(),
          password: $('plStaffPassword').value,
          role: $('plStaffRole').value,
        });
        $('plStaffUsername').value = ''; $('plStaffDisplay').value = ''; $('plStaffPassword').value = '';
        plToast('平台成员已添加', 'success');
        await loadPlatformStaff();
      } catch (err) { plToast(err.message, 'error'); }
    });

    document.addEventListener('keydown', (e) => {
      if (e.key !== 'Escape') return;
      ['plTenantModal', 'plUsersModal'].forEach(id => { const el = $(id); if (el && !el.hidden) el.hidden = true; });
    });
  }

  function boot() {
    if (PLATFORM._booted) return;
    PLATFORM._booted = true;
    bindPlatform();
    // app.js 的首次 switchView('platform') 可能早于 /api/iam/me 返回，这里兜底
    if (location.hash === '#platform' && PLATFORM.isPlatform && state.currentView !== 'platform') switchView('platform');
  }

  window.renderUsersIamHint = function (iam) {
    const el = $('usersHint'); if (!el || !iam) return;
    const pl = iam.platform || {};
    if (pl.is_platform) {
      el.textContent = '平台账号：可在此查看全部客户用户；客户用户、密码查看与重置、权限开通请在「平台后台 → 客户管理」中操作。';
    } else if (iam.tenant) {
      const t = iam.tenant, f = t.features || {};
      const base = '当前客户：<b>' + plEsc(t.name) + '</b> · 已开通渠道：' +
        ((f.channel_labels || []).length ? plEsc(f.channel_labels.join(' / ')) : '未开通') +
        ' · 高级策略：' + ((f.strategy_labels || []).length ? plEsc(f.strategy_labels.join(' / ')) : '未开通');
      if (pl.is_tenant_admin) {
        el.innerHTML = base + '<br>你是本客户的<b>管理员</b>，可在下方创建子用户并逐个设置其可见渠道与高级策略。';
      } else {
        const tn = (iam.user && iam.user.role) || '';
        const roleLabel = (iam.roles || []).find(r => r.value === tn) ? (iam.roles.find(r => r.value === tn).label || tn) : tn;
        const shownCh = (t.allowed_channels || []).map(id => (f.channels || []).indexOf(id) >= 0
          ? ((f.channel_labels || [])[(f.channels || []).indexOf(id)] || id) : id);
        el.innerHTML = base + '<br>你的角色：<b>' + plEsc(roleLabel) + '</b> · 你可用的渠道：' +
          (shownCh.length ? plEsc(shownCh.join(' / ')) : '无') + '（由本客户管理员分配）';
      }
    } else { el.textContent = ''; }
  };

  window.platformOnIdentity = platformOnIdentity;
  window.loadPlatform = loadPlatform;
  window.openPlatformTab = openPlatformTab;
  window.applyPlatformEntitlements = applyNav;
  window.platformHasChannel = hasChannel;
  window.platformHasStrategy = hasStrategy;
  window.platformCanPerm = canPerm;
  window.platformViewAllowed = viewAllowedByRole;

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
  else boot();
})();
