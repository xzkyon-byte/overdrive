const $ = (id) => document.getElementById(id);
/* 首屏初始化等待身份就绪：平台账号只加载平台后台，不请求广告侧接口 */
let _resolveIamReady;
window.__overdriveAppStarted = false;
window.__iamReadyPromise = new Promise((resolve) => { _resolveIamReady = resolve; });
window.__resolveIamReady = (value) => {
  if (_resolveIamReady) { const fn = _resolveIamReady; _resolveIamReady = null; fn(value || null); }
};
const TOOL_VIEWS = ['platform', 'dashboard', 'dramas', 'templates', 'overview', 'assets', 'resources', 'reports', 'rules', 'growth', 'signals', 'guard', 'editor', 'run', 'runs', 'platforms', 'users', 'settings'];
const TAB_VIEWS = ['create', 'jobs', 'me'];
const state = {
  doctor: null, doctorError: null, meta: null, tasks: null, theme: 'auto',
  selectedCountries: new Set(),
  selectedLocales: [],
  selectedPlatforms: new Set(),
  positionsExcluded: {},
  posDraft: {},
  localeOptions: [],
  localeReq: 0,
  jobs: [],
  runningJobs: 0,
  jobsPollBusy: false,
  currentView: 'dashboard',
  jobsTimer: null,
  lastRenderedJobs: '',
  localAccounts: [],
  selectedAccountId: null,
  defaultAccountId: null,
  postModalCard: null,
  infoModalOnOk: null,
  jobErrors: [],
  runs: [], runFilter: 'all', runSearch: '', runSelected: null, runDetails: {},
  platforms: [], platformSummary: null, pfModal: null, me: null, createPlatform: 'facebook',
  pfAcct: null, targetSel: {}, accountPoolReady: false,
  selAudiences: [], selExcludedAudiences: [], selInterests: [], selBehaviors: [],
  metaAudiences: [], audAccount: '', targetResults: { interests: [], behaviors: [] },
  ruleSel: new Set(), rulesCount: 0,
  assetSel: new Set(), assetsCount: 0,
};

const VIEW_META = {
  platform: ['平台后台', '客户（租户）管理、渠道与高级策略授权、跨客户消耗看板与平台团队账号'],
  dashboard: ['看板', '当前账户广告投放、数据汇总与运营信号总览'],
  dramas: ['剧目', '短剧剧目档案：目标 CPA·ROAS 与投放汇总（按 #剧名 项目标记自动归集）'],
  templates: ['模板库', '保存的创建配置：一键载入到「创建广告」或删除，与任务编辑模板同源'],
  overview: ['概览', '查看服务环境与当前配置状态'],
  create: ['创建广告', '选择投放渠道并填写对应表单，默认干跑，加入后台任务队列'],
  jobs: ['任务列表', '实时查看任务状态、进度与成功/失败数'],
  me: ['我的资料', '实例信息与工作台工具入口'],
  editor: ['任务编辑', '用可视化表单配置批量任务，展开底部 JSON 可微调'],
  run: ['预览与运行', '生成计划、干跑执行，或显式开启真实请求'],
  runs: ['运行记录', '查看每次执行的台账与每一步请求'],
  platforms: ['渠道接入', '管理 Meta、TikTok、Google Ads 等海外投放渠道的凭据与接入状态'],
  assets: ['素材库', '素材上传、MD5 去重与缓存'],
  resources: ['资源池', '文案/定向/地域/落地页/监测/深链复用与策略组，叉乘预览'],
  users: ['用户与权限', '多用户、角色权限与数据归属（RBAC）'],
  reports: ['报表', 'Meta Insights 数据、演示数据、聚合与 CSV 导出'],
  rules: ['规则', '多条件巡检、执行门槛、dry-run 与回滚'],
  growth: ['增长', 'ABO 概念测试 → CBO 赢家扩量的专业工作流'],
  signals: ['信号', 'CAPI / EMQ 只读审计与素材疲劳诊断'],
  guard: ['风控', '账户 kill switch、素材去重、学习期检查'],
  settings: ['设置', '管理服务配置、投放目标与盈亏线'],
};

const STATUS_TEXT = { waiting: '等待发布', publishing: '正在发布', success: '发布成功', failed: '发布失败', cancelled: '已取消' };
const STATUS_TAG = { waiting: 'waiting', publishing: 'publishing', success: 'success', failed: 'failed', cancelled: 'failed' };
const PIXEL_REQUIRED_GOALS = new Set(['OFFSITE_CONVERSIONS', 'VALUE', 'LANDING_PAGE_VIEWS', 'LEAD_GENERATION', 'QUALITY_LEAD']);
const ATTRIBUTION_FALLBACK = {
  '7d_click_1d_view': [{ event_type: 'CLICK_THROUGH', window_days: 7 }, { event_type: 'VIEW_THROUGH', window_days: 1 }],
  '7d_click': [{ event_type: 'CLICK_THROUGH', window_days: 7 }],
  '1d_click_1d_view': [{ event_type: 'CLICK_THROUGH', window_days: 1 }, { event_type: 'VIEW_THROUGH', window_days: 1 }],
  '1d_click': [{ event_type: 'CLICK_THROUGH', window_days: 1 }],
  '1d_view': [{ event_type: 'VIEW_THROUGH', window_days: 1 }],
};

let localeTimer = null;

async function api(path, options) {
  options = options || {};
  options.headers = Object.assign({}, options.headers || {});
  const token = localStorage.getItem('addesk_session');
  if (token) options.headers['X-Session'] = token;
  const res = await fetch(path, options);
  let data;
  try { data = await res.json(); } catch { throw new Error('响应不是 JSON'); }
  if (res.status === 403) {
    const err = new Error(data.error || '权限缺失：当前账号无权执行此操作');
    err.status = 403; err.forbidden = true;
    throw err;
  }
  if (!res.ok) {
    const err = new Error(data.error || ('HTTP ' + res.status));
    err.status = res.status;
    throw err;
  }
  return data;
}
const isPermError = (e) => !!(e && (e.forbidden || e.status === 403 || /权限|未开通|未被分配|无权|仅平台管理员/.test(String(e.message || ''))));
const post = (path, body) => api(path, {
  method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}),
});
const show = (id, text, bad) => { const el = $(id); if (!el) return; el.textContent = text || ''; el.classList.toggle('err', !!bad); };
const esc = (s) => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const options = (items, selected) => items.map(it => {
  const value = it.value ?? '';
  const sel = String(value) === String(selected ?? '') ? ' selected' : '';
  return `<option value="${esc(value)}"${sel}>${esc(it.label ?? it.name ?? value)}</option>`;
}).join('');

/* ---------- toast / 通用弹窗（对齐原程序 message / modal 交互） ---------- */

function toast(text, type = 'info') {
  const wrap = $('toastWrap');
  if (!wrap) return;
  const el = document.createElement('div');
  el.className = 'toast' + (type === 'error' ? ' error' : type === 'success' ? ' success' : '');
  el.textContent = text;
  wrap.appendChild(el);
  setTimeout(() => { el.remove(); }, 2200);
}

function openInfoModal(title, html, onOk) {
  $('infoTitle').textContent = title;
  $('infoBody').innerHTML = html;
  state.infoModalOnOk = onOk || null;
  $('infoModal').hidden = false;
}
function closeInfoModal(runCallback) {
  $('infoModal').hidden = true;
  const cb = state.infoModalOnOk;
  state.infoModalOnOk = null;
  if (runCallback && cb) cb();
}
function modalError(title, text) {
  openInfoModal(title, `<p>${esc(text)}</p>`);
}
function modalSuccess(title, text, onOk) {
  openInfoModal(title, `<p>${esc(text)}</p>`, onOk);
}

function tabForView(name) {
  if (TAB_VIEWS.includes(name)) return name;
  return 'me';
}

function switchView(name) {
  if (!VIEW_META[name]) name = 'dashboard';
  // 平台账号仅有平台后台（客户开通 / 用户与权限 / 查看客户数据），不进入广告投放视图
  if (window.PLATFORM && window.PLATFORM.isPlatform && name !== 'platform') name = 'platform';
  if (name === 'platform' && !(window.PLATFORM && window.PLATFORM.isPlatform)) name = 'dashboard';
  const _stratView = { rules: 'auto_rules', resources: 'resource_pools', growth: 'growth_plan', signals: 'fatigue_signals', guard: 'guardrails' };
  if (_stratView[name] && window.PLATFORM && window.PLATFORM._authed && !window.PLATFORM.isPlatform
      && !(window.PLATFORM.allowedStrategies || []).includes(_stratView[name])) {
    if (typeof toast === 'function') toast('该模块未开通（高级投放策略），请联系平台管理员', 'info');
    name = 'dashboard';
  }
  // 子用户角色权限（RBAC）：无权访问的模块直接回退看板
  if (name !== 'platform' && window.PLATFORM && window.PLATFORM._authed && !window.PLATFORM.isPlatform
      && typeof window.platformViewAllowed === 'function' && !window.platformViewAllowed(name)) {
    if (typeof toast === 'function') toast('当前角色无权访问该模块，请联系本客户管理员', 'info');
    name = 'dashboard';
  }
  state.currentView = name;
  const tab = tabForView(name);
  document.querySelectorAll('.tab-item').forEach(b => b.classList.toggle('active', b.dataset.tab === tab));
  document.querySelectorAll('.view').forEach(v => v.classList.toggle('active', v.id === 'view-' + name));
  const isTool = TOOL_VIEWS.includes(name);
  if ($('toolNav')) $('toolNav').hidden = !isTool || !!(window.PLATFORM && window.PLATFORM.isPlatform);
  document.querySelectorAll('.tool-tab').forEach(b => b.classList.toggle('active', b.dataset.tool === name));
  // 旧顶栏已隐藏，保留兼容更新
  if ($('viewTitle')) $('viewTitle').textContent = VIEW_META[name][0];
  if ($('viewDesc')) $('viewDesc').textContent = VIEW_META[name][1];
  // PC 桌面壳：左侧导航高亮 + 顶部面包屑
  document.querySelectorAll('.pc-nav-item').forEach(b => b.classList.toggle('active', b.dataset.nav === name));
  if ($('pcCrumb')) $('pcCrumb').textContent = VIEW_META[name][0];
  if ($('pcDesc')) $('pcDesc').textContent = VIEW_META[name][1] || '';
  if (location.hash.slice(1) !== name) history.replaceState(null, '', '#' + name);
  if (name === 'platform' && typeof loadPlatform === 'function') loadPlatform();
  if (name === 'dashboard') loadDashboard();
  if (name === 'dramas') loadDramas();
  if (name === 'templates') loadTemplatesView();
  if (name === 'jobs') refreshJobs();
  if (name === 'me') refreshMe();
  if (name === 'runs') refreshRuns();
  if (name === 'platforms') loadPlatforms();
  if (name === 'create') { renderCreateChannels(); refreshCreatePlatformView(); refreshCreateHeading(); }
  if (name === 'run') autoPreviewRun();
  if (name === 'assets') loadAssets();
  if (name === 'reports') { loadReports(); loadReportSchedules(); }
  if (name === 'rules') { loadRules(); loadRuleRuns(); }
  if (name === 'settings') { if (state.doctor) renderConfigForm(state.doctor.settings); loadTargets(); }
  if (name === 'growth') loadGrowthDefaults();
  if (name === 'signals') { loadSignals(); loadTrendDefaults(); }
  if (name === 'guard') loadGuard();
  if (name === 'resources' && typeof loadResources === 'function') loadResources();
  if (name === 'users' && typeof loadUsers === 'function') loadUsers();
  window.scrollTo(0, 0);
}

/* ============================ overview / environment ============================ */

function goTo(view, focusId) {
  switchView(view);
  if (focusId) {
    setTimeout(() => {
      const el = $(focusId);
      if (el) { el.scrollIntoView({ block: 'center', behavior: 'smooth' }); el.focus({ preventScroll: true }); }
    }, 80);
  }
}

async function copyText(text, okMsg) {
  const legacy = () => {
    const ta = document.createElement('textarea');
    ta.value = text;
    ta.setAttribute('readonly', '');
    ta.style.cssText = 'position:fixed;left:-9999px;top:0;opacity:0';
    document.body.appendChild(ta);
    ta.select();
    const ok = document.execCommand('copy');
    ta.remove();
    if (!ok) throw new Error('copy failed');
  };
  try {
    if (navigator.clipboard && window.isSecureContext) await navigator.clipboard.writeText(text);
    else legacy();
    toast(okMsg || '已复制', 'success');
  } catch (e) {
    try { legacy(); toast(okMsg || '已复制', 'success'); }
    catch { toast('复制失败，请手动选择文本复制', 'error'); }
  }
}

function fmtBytes(n) {
  n = Number(n) || 0;
  if (n < 1024) return n + ' B';
  if (n < 1024 * 1024) return (n / 1024).toFixed(1) + ' KB';
  return (n / 1024 / 1024).toFixed(1) + ' MB';
}

const SCHEME_LABEL = { dpapi: 'Windows DPAPI 加密', base64: 'Base64 编码', plain: '明文存储', none: '未创建' };
const svgIcon = (paths, size = 16, width = 1.8) =>
  `<svg viewBox="0 0 24 24" width="${size}" height="${size}" fill="none" stroke="currentColor" stroke-width="${width}" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${paths}</svg>`;
const HERO_ICON = {
  check: '<path d="M5 12.5l4.2 4.2L19 7.5"/>',
  alert: '<path d="M12 7.5v5.5"/><circle cx="12" cy="16.8" r=".7" fill="currentColor" stroke="none"/>',
};
const ENV_ICONS = {
  server: '<rect x="3" y="4" width="18" height="7" rx="2"/><rect x="3" y="13" width="18" height="7" rx="2"/><path d="M7 7.5h.01M7 16.5h.01"/>',
  play: '<path d="M7 5l12 7-12 7V5z"/>',
  key: '<circle cx="8" cy="15" r="4"/><path d="M11 12l9-9M17 6l2 2M14 9l2 2"/>',
  account: '<rect x="3" y="7" width="18" height="13" rx="2"/><path d="M8 7V5a2 2 0 012-2h4a2 2 0 012 2v2M3 13h18"/>',
  graph: '<circle cx="12" cy="12" r="3"/><circle cx="5" cy="5" r="2"/><circle cx="19" cy="5" r="2"/><circle cx="5" cy="19" r="2"/><circle cx="19" cy="19" r="2"/><path d="M6.7 6.7l3.1 3.1M17.3 6.7l-3.1 3.1M6.7 17.3l3.1-3.1M17.3 17.3l-3.1-3.1"/>',
  sliders: '<path d="M4 6h10M18 6h2M4 12h4M12 12h8M4 18h12M20 18h0"/><circle cx="16" cy="6" r="2"/><circle cx="10" cy="12" r="2"/><circle cx="18" cy="18" r="2"/>',
  db: '<ellipse cx="12" cy="6" rx="8" ry="3"/><path d="M4 6v6c0 1.7 3.6 3 8 3s8-1.3 8-3V6M4 12v6c0 1.7 3.6 3 8 3s8-1.3 8-3v-6"/>',
  shield: '<path d="M12 3l7 3v6c0 4.5-3 7.5-7 9-4-1.5-7-4.5-7-9V6l7-3z"/><path d="M9 12l2 2 4-4"/>',
};

function envContext(d) {
  const s = d?.settings || {};
  const c = d?.credentials || {};
  const v = d?.vault || {};
  const st = d?.storage || {};
  return { s, c, v, st, vaultLabel: SCHEME_LABEL[v.scheme || 'none'] || v.scheme || '未知' };
}

function buildEnvChecks(d) {
  const { s, c, v, st, vaultLabel } = envContext(d);
  const checks = [];
  checks.push({
    title: '服务配置',
    state: d.config_exists ? 'ok' : 'warn',
    text: d.config_exists ? `已读取 ${d.config_path}` : '尚未生成 config.json，在「设置」保存一次即可创建',
    fix: d.config_exists ? null : { label: '去设置', view: 'settings' },
  });
  checks.push({
    title: '访问令牌 Access Token',
    state: c.token_set ? 'ok' : 'warn',
    text: c.token_set
      ? (c.token_from_vault ? `已加密保存在凭据保险库（${vaultLabel}）` : '已配置（来自环境变量或 config.json）')
      : (c.token_placeholder ? '当前仍是占位值 REPLACE_ME，需替换为你自己的 Meta 长期令牌' : '未设置；干跑不受影响，真实投放前需要填写'),
    fix: c.token_set ? null : { label: '填写令牌', view: 'settings', focus: 'f_access_token' },
  });
  checks.push({
    title: '默认广告账户',
    state: c.account_set ? 'ok' : 'warn',
    text: c.account_set ? String(s.account_id) : '未设置 act_ 账户编号，真实投放前需要填写',
    fix: c.account_set ? null : { label: '填写账户', view: 'settings', focus: 'f_account_id' },
  });
  checks.push({
    title: '默认主页 Page ID',
    state: c.page_set ? 'ok' : 'warn',
    text: c.page_set ? String(s.page_id) : '未设置默认主页编号，创建创意时需要手动填写',
    fix: c.page_set ? null : { label: '填写主页', view: 'settings', focus: 'f_page_id' },
  });
  checks.push({
    title: 'App Secret（可选）',
    state: c.app_secret_set ? 'ok' : 'skip',
    text: c.app_secret_set
      ? '已配置，Graph 请求自动附带 appsecret_proof 签名'
      : '未配置。建议填写以启用 appsecret_proof 校验，降低令牌被盗用风险',
    fix: c.app_secret_set ? null : { label: '去配置', view: 'settings', focus: 'f_app_secret' },
  });
  checks.push({
    title: '凭据保险库',
    state: v.configured ? 'ok' : ((c.token_set || c.app_secret_set) ? 'warn' : 'skip'),
    text: v.configured
      ? `data/token.dpapi · ${vaultLabel} · 字段：${(v.fields || []).join('、') || '无'}`
      : ((c.token_set || c.app_secret_set) ? '凭据未写入保险库，可能来自环境变量或明文配置' : '尚未保存密钥；在设置中保存时会自动创建'),
  });
  const useSdk = s.api_backend === 'sdk';
  checks.push({
    title: 'Graph API 实现',
    state: (useSdk && !d.sdk_installed) ? 'warn' : 'ok',
    text: useSdk
      ? (d.sdk_installed ? '官方 facebook-business SDK 已安装' : `未安装官方 SDK，运行时会自动回退到内置 REST（${d.base_url}）`)
      : `内置 REST（${d.base_url}），零第三方依赖`,
    fix: (useSdk && !d.sdk_installed) ? { label: '改为 REST', view: 'settings', focus: 'f_api_backend' } : null,
  });
  checks.push({
    title: '实例数据库',
    state: st.db_exists ? 'ok' : 'skip',
    text: st.db_exists
      ? `data/addesk.db · ${fmtBytes(st.db_bytes)} · 素材 ${st.assets ?? 0} / 模板 ${st.templates ?? 0} / 规则 ${st.rules ?? 0} / 报表 ${st.reports ?? 0}`
      : '尚未创建，首次写入时自动初始化（data/addesk.db）',
  });
  return checks;
}

function renderEnv() {
  const heroEl = $('envHero');
  const gridEl = $('envGrid');
  if (!heroEl || !gridEl) return;
  const d = state.doctor;
  if (!d) {
    heroEl.className = 'env-hero error';
    heroEl.innerHTML = `
      <div class="env-hero-main">
        <div class="env-hero-ico">${svgIcon(HERO_ICON.alert, 24, 2.2)}</div>
        <div><h2>无法读取服务环境</h2><p>${esc(state.doctorError || '服务暂不可用，请确认服务仍在运行。')}</p></div>
      </div>
      <div class="env-hero-actions"><button class="btn tiny" type="button" data-act="refresh">重新检测</button></div>`;
    gridEl.innerHTML = '';
    return;
  }
  const { s, c, v, st, vaultLabel } = envContext(d);
  const tokenOk = !!c.token_set, accountOk = !!c.account_set, pageOk = !!c.page_set;

  let tone = 'ready', title = '', desc = '', actions = '';
  if (!tokenOk) {
    tone = 'warn';
    title = c.token_placeholder ? '访问令牌仍是占位值' : '还差一步：配置访问凭据';
    desc = c.token_placeholder
      ? '当前令牌是示例占位值 REPLACE_ME，只能干跑预览。替换为你自己的 Meta 长期令牌后，即可开启真实投放。'
      : '当前仅支持干跑预览。填入你自己的 Meta 长期令牌后，才能开启真实投放。';
    actions = '<button class="btn tiny" type="button" data-tool="settings" data-focus="f_access_token">去配置凭据</button>' +
      '<button class="btn ghost tiny" type="button" data-tool="run">先干跑预览</button>';
  } else if (!accountOk) {
    tone = 'warn';
    title = '还差默认广告账户';
    desc = '访问令牌已就绪，再填写默认广告账户（act_ 开头）就可以开启真实投放了。';
    actions = '<button class="btn tiny" type="button" data-tool="settings" data-focus="f_account_id">设置默认账户</button>' +
      '<button class="btn ghost tiny" type="button" data-act="check">运行环境自检</button>';
  } else {
    tone = 'ready';
    title = '环境已就绪';
    desc = '凭据与默认广告账户均已配置。默认仍为干跑，真实投放需在运行时显式开启「真实执行」。';
    actions = '<button class="btn tiny" type="button" data-tool="create">开始创建广告</button>' +
      '<button class="btn ghost tiny" type="button" data-act="check">运行环境自检</button>';
  }
  const pills = [
    tokenOk ? '凭据已配置' : '凭据未配置',
    accountOk ? `账户 ${s.account_id}` : '账户未设置',
    `Graph ${s.api_version || 'v24.0'}`,
    v.configured ? `保险库 ${vaultLabel}` : '保险库未创建',
  ];
  heroEl.className = 'env-hero ' + tone;
  heroEl.innerHTML = `
    <div class="env-hero-main">
      <div class="env-hero-ico">${svgIcon(tone === 'ready' ? HERO_ICON.check : HERO_ICON.alert, 24, 2.2)}</div>
      <div>
        <h2>${esc(title)}</h2>
        <p>${esc(desc)}</p>
        <div class="env-hero-pills">${pills.map(p => `<span class="env-pill">${esc(p)}</span>`).join('')}</div>
      </div>
    </div>
    <div class="env-hero-actions">${actions}</div>`;

  const tiles = [
    {
      icon: 'server', label: '服务状态', tag: ['ok', '运行中'],
      value: '服务端 · 私有部署', mono: true,
      note: `Python ${d.python || '-'} · 数据仅存部署实例`,
      action: { act: 'refresh', label: '刷新状态' },
    },
    {
      icon: 'play', label: '运行模式', tag: ['info', '干跑默认'],
      value: 'DRY-RUN',
      note: d.live_ready ? '凭据齐备，可在运行页显式开启真实执行' : '不会访问 Meta；凭据齐备后才可开启真实执行',
      action: { tool: 'run', label: '前往运行' },
    },
    {
      icon: 'key', label: '访问凭据',
      tag: tokenOk ? ['ok', '已配置'] : ['warn', c.token_placeholder ? '占位值' : '未设置'],
      value: tokenOk ? '已安全保存' : (c.token_placeholder ? 'REPLACE_ME（未生效）' : '未配置'),
      note: tokenOk
        ? (c.token_from_vault ? `存于凭据保险库 · ${vaultLabel}` : '来自环境变量或服务配置')
        : '填入你自己的 Meta 长期令牌，界面永不回显',
      action: { tool: 'settings', focus: 'f_access_token', label: tokenOk ? '更换令牌' : '去配置' },
    },
    {
      icon: 'shield', label: 'App Secret',
      tag: c.app_secret_set ? ['ok', '已配置'] : ['info', '可选'],
      value: c.app_secret_set ? 'appsecret_proof 已启用' : '未配置',
      note: c.app_secret_set ? '与令牌一同存入凭据保险库，请求自动签名' : '配置后所有 Graph 请求自动附带签名校验',
      action: { tool: 'settings', focus: 'f_app_secret', label: c.app_secret_set ? '更换' : '去配置' },
    },
    {
      icon: 'account', label: '默认投放对象',
      tag: accountOk ? ['ok', '已设置'] : ['warn', '未设置'],
      value: accountOk ? s.account_id : '未设置广告账户', mono: accountOk,
      note: `主页 Page ID：${pageOk ? s.page_id : '未设置'}`,
      action: { tool: 'settings', focus: 'f_account_id', label: '修改' },
    },
    {
      icon: 'graph', label: 'Graph API', tag: ['info', s.api_backend === 'sdk' ? 'SDK' : 'REST'],
      value: s.api_version || 'v24.0', mono: true,
      note: (s.api_backend === 'sdk'
        ? (d.sdk_installed ? '官方 facebook-business SDK 已安装' : '官方 SDK 未安装，自动回退内置 REST')
        : '内置 REST 实现 · 零第三方依赖') + ` · ${d.base_url || ''}`,
      action: { tool: 'settings', focus: 'f_api_version', label: '调整' },
    },
    {
      icon: 'sliders', label: '执行参数', tag: ['info', '并发'],
      value: `${s.task_concurrency ?? '-'} 任务 / ${s.sub_task_concurrency ?? '-'} 单元`,
      note: `超时 ${s.timeout ?? '-'}s · 重试 ${s.max_attempts ?? '-'} 次 · 退避基数 ${s.retry_base_delay ?? 0.5}s`,
      action: { tool: 'settings', focus: 'f_task_concurrency', label: '调整' },
    },
    {
      icon: 'db', label: '实例数据',
      tag: st.db_exists ? ['ok', 'SQLite'] : ['info', '待创建'],
      value: fmtBytes(st.db_bytes || 0),
      note: `素材 ${st.assets ?? 0} · 模板 ${st.templates ?? 0} · 规则 ${st.rules ?? 0} · 报表 ${st.reports ?? 0}`,
      action: { act: 'copy', copy: d.db_path || '', copyMsg: '已复制数据库路径', label: '复制路径' },
    },
  ];

  gridEl.innerHTML = tiles.map(t => {
    const [tagTone, tagText] = t.tag;
    const act = t.action || {};
    const attrs = act.act
      ? `data-act="${act.act}"${act.copy ? ` data-copy="${esc(act.copy)}" data-copy-msg="${esc(act.copyMsg || '')}"` : ''}`
      : `data-tool="${act.tool}"${act.focus ? ` data-focus="${act.focus}"` : ''}`;
    return `<div class="env-tile">
      <div class="env-tile-head">
        <span class="env-tile-ico">${svgIcon(ENV_ICONS[t.icon] || '', 15)}</span>
        <span class="env-tile-label">${esc(t.label)}</span>
        <span class="env-tag ${tagTone}">${esc(tagText)}</span>
      </div>
      <div class="env-tile-value${t.mono ? ' mono' : ''}">${esc(t.value)}</div>
      <div class="env-tile-note">${esc(t.note)}</div>
      ${t.action ? `<button class="env-tile-act" type="button" ${attrs}>${esc(t.action.label)} →</button>` : ''}
    </div>`;
  }).join('');
}

function openEnvCheck() {
  const d = state.doctor;
  if (!d) { modalError('环境自检', state.doctorError || '服务暂不可用，请稍后重试。'); return; }
  const checks = buildEnvChecks(d);
  const okCount = checks.filter(c => c.state === 'ok').length;
  const todo = checks.filter(c => c.state === 'warn' || c.state === 'fail').length;
  const icons = { ok: '✓', warn: '!', fail: '✕', skip: '–' };
  const rows = checks.map(c => `
    <div class="check-row ${c.state}">
      <span class="check-ico">${icons[c.state] || '·'}</span>
      <div class="check-text"><b>${esc(c.title)}</b><small>${esc(c.text)}</small></div>
      ${c.fix ? `<button class="btn ghost tiny" type="button" data-tool="${c.fix.view}"${c.fix.focus ? ` data-focus="${c.fix.focus}"` : ''}>${esc(c.fix.label)}</button>` : ''}
    </div>`).join('');
  const html = `
    <div class="check-banner ${todo ? 'warn' : 'ok'}">${okCount} 项就绪${todo ? ` · ${todo} 项建议处理` : ' · 没有发现需要处理的问题'}</div>
    <div class="check-list">${rows}</div>`;
  openInfoModal('环境自检', html);
}

/* ============================ settings ============================ */

const CONFIG_GROUPS = [
  {
    title: '访问凭据',
    desc: '令牌与 App Secret 加密保存在凭据保险库，界面永不回显明文；留空表示保持原值。',
    fields: [
      { key: 'access_token', label: '访问令牌 Access Token', type: 'password', hint: 'Meta 长期令牌，需具备 ads_management、ads_read 权限' },
      { key: 'app_secret', label: '应用 App Secret', type: 'password', hint: '可选。填写后所有 Graph 请求自动附带 appsecret_proof' },
      { key: 'app_id', label: '应用 App ID', type: 'text', placeholder: '例如 1234567890', hint: '可选。供 OAuth 授权链接与官方 SDK 使用' },
      {
        key: 'api_backend', label: 'API 实现方式', type: 'select',
        options: [['rest', '内置 REST（零依赖，推荐）'], ['sdk', '官方 SDK（facebook-business，可选）']],
        hint: '未安装官方 SDK 时选择 SDK 会自动回退到内置 REST',
      },
    ],
  },
  {
    title: '网络与重试',
    desc: '影响 Graph API 请求节奏与失败重试；只有限流、网络错误和服务端错误会自动重试。',
    fields: [
      { key: 'api_version', label: 'Graph API 版本', type: 'text', placeholder: 'v24.0', hint: '默认 v24.0，升级前建议先在测试账户验证' },
      { key: 'timeout', label: '请求超时（秒）', type: 'number', min: 5, hint: '单个 HTTP 请求的最长等待时间' },
      { key: 'max_attempts', label: '失败最大重试次数', type: 'number', min: 1, hint: '包含首次请求在内的总尝试次数' },
      { key: 'retry_base_delay', label: '重试退避基数（秒）', type: 'number', min: 0, step: '0.1', hint: '第 n 次重试等待时间 = 基数 × 2ⁿ' },
    ],
  },
  {
    title: '并发与输出',
    desc: '控制同时发布的任务数；台账目录保存每次运行的请求与响应明细。',
    fields: [
      { key: 'task_concurrency', label: '任务级并发', type: 'number', min: 1, hint: '同时执行的独立任务数' },
      { key: 'sub_task_concurrency', label: '广告单元并发', type: 'number', min: 1, hint: '单个任务内同时发布的广告组数' },
      { key: 'ledger_dir', label: '运行台账目录', type: 'text', placeholder: 'runs', hint: '相对工程根目录，例如 runs' },
    ],
  },
];

function renderConfigForm(s) {
  const el = $('configForm');
  if (!el) return;
  const d = state.doctor || {};
  const c = d.credentials || {};
  const value = (k) => { const x = s?.[k]; return (x === '(unset)' || x == null) ? '' : x; };
  const fieldHtml = (f) => {
    const id = 'f_' + f.key;
    if (f.type === 'select') {
      const cur = String(value(f.key) || 'rest');
      const opts = f.options.map(([v, t]) => `<option value="${v}"${cur === v ? ' selected' : ''}>${esc(t)}</option>`).join('');
      return `<div class="field"><div class="cfg-label-row"><label for="${id}">${esc(f.label)}</label></div>` +
        `<select id="${id}" data-config-key="${f.key}" data-config-type="select">${opts}</select>` +
        `<small class="cfg-hint">${esc(f.hint || '')}</small></div>`;
    }
    const isSecret = f.type === 'password';
    let chip = '';
    if (isSecret) {
      const has = f.key === 'access_token' ? c.token_set : c.app_secret_set;
      const fromVault = f.key === 'access_token' ? c.token_from_vault : c.secret_from_vault;
      if (has) chip = `<span class="cfg-state ok">已保存 · ${fromVault ? '凭据保险库' : '服务配置'}</span>`;
      else if (f.key === 'access_token' && c.token_placeholder) chip = '<span class="cfg-state">占位值 REPLACE_ME</span>';
      else chip = '<span class="cfg-state">未设置</span>';
    }
    const inputType = isSecret ? 'password' : (f.type === 'number' ? 'number' : 'text');
    const numAttrs = f.type === 'number' ? ` step="${f.step || '1'}"${f.min != null ? ` min="${f.min}"` : ''}` : '';
    const cur = isSecret ? '' : value(f.key);
    const ph = isSecret ? '留空保持原值' : (f.placeholder || '');
    return `<div class="field"><div class="cfg-label-row"><label for="${id}">${esc(f.label)}</label>${chip}</div>` +
      `<input id="${id}" type="${inputType}" autocomplete="off" spellcheck="false"${numAttrs} ` +
      `data-config-key="${f.key}" data-config-type="${f.type}" value="${esc(cur)}" placeholder="${esc(ph)}">` +
      `<small class="cfg-hint">${esc(f.hint || '')}</small></div>`;
  };
  el.innerHTML = CONFIG_GROUPS.map(g =>
    `<div class="cfg-group"><div class="cfg-group-head"><h3>${esc(g.title)}</h3><p class="muted">${esc(g.desc)}</p></div>` +
    `<div class="form cfg-fields">${g.fields.map(fieldHtml).join('')}</div></div>`
  ).join('');
}

const EFFECTIVE_ROWS = [
  ['access_token', '访问令牌', 'secret'],
  ['app_secret', 'App Secret', 'secret'],
  ['app_id', 'App ID'],
  ['api_backend', 'API 实现方式', 'backend'],
  ['account_id', '默认广告账户', 'id'],
  ['page_id', '默认主页 Page ID', 'id'],
  ['api_version', 'Graph API 版本', 'mono'],
  ['task_concurrency', '任务级并发', 'plain'],
  ['sub_task_concurrency', '广告单元并发', 'plain'],
  ['timeout', '请求超时', 'second'],
  ['max_attempts', '最大重试次数', 'times'],
  ['retry_base_delay', '重试退避基数', 'second'],
  ['ledger_dir', '运行台账目录', 'mono'],
];

function renderEffectiveConfig(d) {
  const el = $('configView');
  if (!el) return;
  const s = d?.settings || {}, c = d?.credentials || {};
  const rows = EFFECTIVE_ROWS.map(([key, label, fmt]) => {
    let text = s[key], cls = '';
    if (fmt === 'secret') {
      if (key === 'access_token' && c.token_placeholder) { text = '占位值 · 未生效'; cls = 'unset'; }
      else if (key === 'access_token' ? c.token_set : c.app_secret_set) { text = '已配置（已脱敏）'; cls = 'secret'; }
      else { text = '未设置'; cls = 'unset'; }
    } else if (key === 'account_id' && !c.account_set) { text = '未设置'; cls = 'unset'; }
    else if (key === 'page_id' && !c.page_set) { text = '未设置'; cls = 'unset'; }
    else if (fmt === 'backend') text = text === 'sdk' ? '官方 SDK（facebook-business）' : '内置 REST（零依赖）';
    else if (fmt === 'second') text = `${text ?? '-'} 秒`;
    else if (fmt === 'times') text = `${text ?? '-'} 次`;
    else if (text === undefined || text === null || text === '' || text === '(unset)') { text = '未设置'; cls = 'unset'; }
    if ((fmt === 'id' || fmt === 'mono') && cls !== 'unset') cls = 'mono';
    return `<div class="kv-row"><span class="kv-key">${esc(label)}</span><span class="kv-val ${cls}">${esc(String(text))}</span></div>`;
  }).join('');
  el.innerHTML = rows;
  const note = $('configSourceNote');
  if (note) {
    const env = d?.env_overrides || [];
    note.textContent = env.length ? `环境变量优先生效：${env.join('、')}` : '';
  }
  const raw = $('configRaw');
  if (raw) raw.textContent = JSON.stringify(d?.settings || {}, null, 2);
}

async function refreshStatus() {
  try {
    state.doctor = await api('/api/doctor');
    state.doctorError = null;
    const dj = $('doctorJson');
    if (dj) dj.textContent = JSON.stringify(state.doctor, null, 2);
    $('statusDot').classList.remove('err');
    $('statusText').textContent = '服务运行正常';
    if ($('pcStatusDot')) $('pcStatusDot').classList.remove('err');
    if ($('pcStatusText')) $('pcStatusText').textContent = '服务运行正常';
    renderEnv();
    renderConfigForm(state.doctor.settings);
    renderEffectiveConfig(state.doctor);
  } catch (e) {
    state.doctor = null;
    state.doctorError = e.message;
    $('statusDot').classList.add('err');
    $('statusText').textContent = '服务异常：' + e.message;
    if ($('pcStatusDot')) $('pcStatusDot').classList.add('err');
    if ($('pcStatusText')) $('pcStatusText').textContent = '服务异常';
    renderEnv();
  }
}

async function loadTasks() {
  const data = await api('/api/tasks');
  state.tasks = data;
  setEditorDoc(data.document, { from: 'load' });
  $('taskPath').textContent = data.path + (data.is_example ? '（示例文件，保存后生成 tasks.json）' : '');
}

/* ============================ creation form ============================ */


function campaignSelectionValue() {
  const el = document.querySelector('input[name="cc_campaign_selection"]:checked');
  return el ? el.value : 'new';
}
function setCampaignSelection(value) {
  const v = value === 'existing' ? 'existing' : 'new';
  document.querySelectorAll('input[name="cc_campaign_selection"]').forEach(el => { el.checked = el.value === v; });
}

function positionCounts(excluded) {
  const total = Object.values(state.meta?.positions || {}).reduce((n, v) => n + v.length, 0);
  const exc = Object.values(excluded || {}).reduce((n, v) => n + (v ? v.length : 0), 0);
  return { total, selected: total - exc, excluded: exc };
}

function syncCreateConditions() {
  const strategy = $('cc_budget_strategy').value;
  $('wrap_campaign_budget').hidden = strategy !== 'campaign';
  $('wrap_adset_budget').hidden = strategy !== 'adset';
  $('wrap_adset_spend_limit').hidden = strategy !== 'campaign';
  $('wrap_budget_sharing').hidden = strategy !== 'adset';

  const bid = $('cc_bid_strategy').value;
  $('wrap_bid_amount').hidden = !['COST_CAP', 'LOWEST_COST_WITH_BID_CAP'].includes(bid);
  $('wrap_roas').hidden = bid !== 'LOWEST_COST_WITH_MIN_ROAS';
  $('wrap_pacing').hidden = bid !== 'LOWEST_COST_WITH_BID_CAP';

  const existing = campaignSelectionValue() === 'existing';
  $('wrap_campaign_id').hidden = !existing;
  $('wrap_campaign_name').hidden = existing;

  const conv = $('cc_conversion_event').value;
  $('wrap_custom_event').hidden = conv !== 'OTHER';

  const mobile = $('cc_device_platforms').value === 'mobile';
  $('wrap_user_os').hidden = !mobile;

  if ($('cc_schedule_enabled') && $('cc_sched_fields')) {
    $('cc_sched_fields').hidden = !$('cc_schedule_enabled').checked;
    const lt = $('cc_budget_type') && $('cc_budget_type').value === 'lifetime';
    const bf = $('cc_budget_type') && $('cc_budget_type').closest('.field');
    if (bf) bf.classList.toggle('soft-warn', $('cc_schedule_enabled').checked && !lt);
  }
  if ($('cc_optimization_goal')) {
    const optGoal = $('cc_optimization_goal').value || 'OFFSITE_CONVERSIONS';
    const needPixel = PIXEL_REQUIRED_GOALS.has(optGoal);
    if ($('cc_pixel_req')) $('cc_pixel_req').hidden = !needPixel;
    if ($('cc_pixel_hint')) {
      $('cc_pixel_hint').textContent = needPixel
        ? '当前优化目标需要像素编号'
        : '当前优化目标不依赖像素：可留空（推广像素转化时再填写）';
    }
  }
  if ($('ccReady')) updateMetaReadiness();
}

/* ---------- 投放账户池：按平台分桶（先选平台 → 再选该平台的账户，可多选） ---------- */

const TARGET_STORE_KEY = 'addesk.targetAccounts.v2';

function lsGet(key, fallback) { try { const raw = localStorage.getItem(key); return raw ? JSON.parse(raw) : fallback; } catch (e) { return fallback; } }
function lsSet(key, value) { try { localStorage.setItem(key, JSON.stringify(value)); } catch (e) { /* ignore */ } }
function targetKey(pid, aid) { return pid + ':' + aid; }
function platformById(pid) { return (state.platforms || []).find(p => p.id === pid) || null; }
function metaAccountFields(a) {
  const f = (a && a.fields) || {};
  return { accountId: f.account_id || (a && a.primary) || '', pageId: f.page_id || '' };
}
function persistSelectedTargets() { lsSet(TARGET_STORE_KEY, state.targetSel || {}); }

/* 选中状态按平台分桶：{ facebook: [账户id...], tiktok: [...] }，互不聚合 */
function accountSelFor(pid) {
  const v = state.targetSel && state.targetSel[pid];
  return Array.isArray(v) ? v : [];
}
function setAccountSel(pid, aids) {
  state.targetSel = state.targetSel || {};
  state.targetSel[pid] = Array.from(new Set(aids || []));
  persistSelectedTargets();
}
function platformAccounts(pid) {
  const p = platformById(pid);
  return (p && p.accounts) || [];
}
function selectedPlatformAccounts(pid) {
  const sel = new Set(accountSelFor(pid));
  return platformAccounts(pid).filter(a => sel.has(a.id));
}
function getSelectedMetaAccounts() { return selectedPlatformAccounts('facebook'); }

/* 首次进入某平台时自动勾选默认账户；被手动清空过的平台保持清空 */
function ensurePlatformSelection(pid) {
  if (!pid) return;
  const accs = platformAccounts(pid);
  if (!accs.length) return;
  state.targetSel = state.targetSel || {};
  const touched = Object.prototype.hasOwnProperty.call(state.targetSel, pid);
  if (!touched) {
    const d = accs.find(a => a.default) || accs[0];
    state.targetSel[pid] = [d.id];
    persistSelectedTargets();
    return;
  }
  const cur = accountSelFor(pid);
  const valid = new Set(accs.map(a => a.id));
  const next = cur.filter(id => valid.has(id));
  if (next.length !== cur.length) {
    state.targetSel[pid] = next;
    persistSelectedTargets();
  }
}
function pruneSelectedTargets() {
  const next = {};
  const src = state.targetSel || {};
  (state.platforms || []).forEach(p => {
    if (!Object.prototype.hasOwnProperty.call(src, p.id)) return;
    const validAids = new Set((p.accounts || []).map(a => a.id));
    next[p.id] = (Array.isArray(src[p.id]) ? src[p.id] : []).filter(aid => validAids.has(aid));
  });
  state.targetSel = next;
}
function syncFormAccountFields(forceClear) {
  const accEl = $('cc_account'), pageEl = $('cc_page');
  if (!accEl || !pageEl) return;
  const acc = getSelectedMetaAccounts()[0];
  if (acc) {
    const f = metaAccountFields(acc);
    accEl.value = f.accountId || '';
    if (f.pageId) pageEl.value = f.pageId;
    accEl.classList.remove('invalid');
    pageEl.classList.remove('invalid');
  } else if (forceClear || Object.prototype.hasOwnProperty.call(state.targetSel || {}, 'facebook')) {
    accEl.value = '';
    pageEl.value = '';
  }
  updateMetaReadiness();
}
function loadAccountState() {
  const saved = lsGet(TARGET_STORE_KEY, null);
  // v2 按平台分桶；旧的“全平台聚合勾选”格式直接丢弃，重新按各平台默认账户初始化
  state.targetSel = (saved && typeof saved === 'object' && !Array.isArray(saved)) ? saved : {};
  pruneSelectedTargets();
  state.accountPoolReady = true;
  persistSelectedTargets();
  ensurePlatformSelection(state.createPlatform || 'facebook');
  syncFormAccountFields(true);
  renderCreateAccounts();
}
function refreshAccountPoolUI() {
  pruneSelectedTargets();
  ensurePlatformSelection(state.createPlatform || 'facebook');
  persistSelectedTargets();
  syncFormAccountFields(false);
  renderCreateAccounts();
}

/* 顶部账户区的计数 / 提示（只随当前所选平台变化） */
function updateCreateAccountMeta() {
  const pid = state.createPlatform || 'facebook';
  const p = platformById(pid);
  const accs = (p && p.accounts) || [];
  const shortName = p ? (CREATE_CHANNEL_SHORT[pid] || p.short || p.name) : (pid === 'facebook' ? 'Meta' : pid);
  const loaded = !!(state.platforms && state.platforms.length);
  const n = loaded ? selectedPlatformAccounts(pid).length : 0;
  const countEl = $('createAccCount');
  if (countEl) countEl.innerHTML = (loaded && accs.length) ? `已选 <b>${n}</b> / ${accs.length}` : '';
  if ($('createAccAll')) $('createAccAll').hidden = !loaded || !accs.length || n === accs.length;
  if ($('createAccNone')) $('createAccNone').hidden = !loaded || !accs.length || n === 0;
  if ($('createAccAdd')) $('createAccAdd').textContent = p ? `＋ 添加 ${shortName} 账户` : '＋ 添加账户';
  const hint = $('createAccHint');
  if (!hint) return;
  let t = '';
  let warn = false;
  if (loaded && p) {
    if (p.adapter_ready) {
      if (!accs.length) {
        t = pid === 'facebook'
          ? '还没有可选的投放账户：可直接在下方表单手动填写广告账户与主页编号，或先点「添加账户」录入后再回来多选。'
          : `还没有可选的 ${shortName} 投放账户：请先点「添加账户」录入并通过自检后再回来勾选。`;
      } else if (!n) {
        t = '请至少勾选 1 个投放账户' + (pid === 'facebook' ? '（或在下方表单手动填写广告账户）' : '')
          + '；勾选多个账户时，同一素材会按所选账户分别各建一条任务。';
        warn = true;
      } else {
        t = `已选 ${n} 个 ${shortName} 账户：点击「立即创建」会为每个所选账户各生成 1 条任务（${pid === 'facebook' ? '同一素材与配置，默认干跑' : '按平台参数生成干跑任务，不发送网络请求'}）。`;
      }
    } else {
      t = accs.length
        ? `${p.name} 适配器待接入：可先选好账户作为规划，接入后按所选账户批量创建；当前仅 Meta 可实际创建。`
        : `${p.name} 适配器待接入：可先添加投放账户并选好，接入后即可直接选用；当前仅 Meta 可实际创建。`;
    }
  }
  hint.textContent = t;
  hint.hidden = !t;
  hint.classList.toggle('warn', warn);
}

/* 只渲染当前所选平台的账户卡片（不再聚合所有平台的账户） */
function renderCreateAccounts() {
  if (!$('createAccounts')) return;
  const pid = state.createPlatform || 'facebook';
  const p = platformById(pid);
  const listEl = $('createAccountList');
  const platEl = $('createAccPlat');
  if (platEl) platEl.textContent = p ? p.name : (pid === 'facebook' ? 'Meta Ads' : pid);
  if (!state.platforms || !state.platforms.length) {
    if (listEl) listEl.innerHTML = '<div class="ca-empty"><span>渠道与账户尚未加载，请稍候或刷新</span></div>';
    updateCreateAccountMeta();
    return;
  }
  const accs = (p && p.accounts) || [];
  const selIds = new Set(accountSelFor(pid));
  if (listEl) {
    if (!accs.length) {
      const label = (p && p.account_label) || '投放账户';
      const tip = pid === 'facebook'
        ? '还没有 Meta 投放账户：添加后可在上方多选，同一素材一次投多个账号'
        : `${p ? p.name : pid} 还没有${label}：点「添加首个账户」录入并通过自检后，即可在创建页勾选投放`;
      listEl.innerHTML = `<div class="ca-empty"><span>${esc(tip)}</span><button type="button" class="btn ghost tiny" data-ca-add="${esc(pid)}">＋ 添加首个${pid === 'facebook' ? ' Meta ' : ''}账户</button></div>`;
    } else {
      listEl.innerHTML = accs.map(a => {
        const on = selIds.has(a.id);
        const extra = (p.account_fields || []).slice(1)
          .map(f => (a.fields && a.fields[f.key]) ? `${String(f.label).split(' ')[0]} ${a.fields[f.key]}` : '')
          .filter(Boolean).join(' · ');
        const sub = [a.primary || '', extra].filter(Boolean).join(' · ');
        const key = targetKey(pid, a.id);
        return `<label class="ca-card${on ? ' on' : ''}${p.adapter_ready ? '' : ' pending'}" data-acc-row="${esc(key)}">
          <input type="checkbox" data-acc-target="${esc(key)}"${on ? ' checked' : ''}>
          <span class="ca-tick" aria-hidden="true">✓</span>
          <span class="ca-card-main">
            <span class="ca-card-title"><b>${esc(a.name)}</b>${a.default ? '<span class="acc-default-tag">默认</span>' : ''}${p.adapter_ready ? '' : '<span class="ca-pending-tag">待接入</span>'}</span>
            <span class="ca-card-id">${esc(sub || a.id)}</span>
          </span>
        </label>`;
      }).join('');
    }
  }
  updateCreateAccountMeta();
}

/* ---------- 国家/地区多选 ---------- */

function countryLabel(code) {
  const found = (state.meta?.countries || []).find(c => c.value === code);
  return found ? found.label : code;
}
function renderCountryTags() {
  $('cc_countries_tags').innerHTML = Array.from(state.selectedCountries).map(code =>
    `<span class="ms-tag">${esc(countryLabel(code))} <button type="button" data-remove-country="${esc(code)}" aria-label="移除">×</button></span>`
  ).join('');
  $('cc_country_search').placeholder = state.selectedCountries.size ? '' : '请选择国家或地区';
  $('cc_countries_box').classList.remove('invalid');
  if ($('cc_countries_clear')) $('cc_countries_clear').hidden = state.selectedCountries.size === 0;
  const auto = $('cc_countries_box').parentElement?.querySelector('.field-error[data-auto]');
  if (auto) auto.remove();
}
function renderCountryOptions(keyword) {
  const q = String(keyword || '').trim().toLowerCase();
  const rows = state.meta.countries.filter(c =>
    !q || c.label.toLowerCase().includes(q) || c.value.toLowerCase().includes(q));
  $('cc_countries').innerHTML = rows.length ? rows.map(c => {
    const sel = state.selectedCountries.has(c.value);
    return `<button type="button" class="ms-option ${sel ? 'selected' : ''}" data-country-option="${esc(c.value)}">` +
      `<span>${sel ? '✓ ' : ''}${esc(c.label)}</span><span class="code-key">${esc(c.value)}</span></button>`;
  }).join('') : '<div class="ms-empty">暂无数据</div>';
}
function openCountryDropdown() {
  renderCountryOptions($('cc_country_search').value);
  $('cc_countries').hidden = false;
}
function closeCountryDropdown() {
  $('cc_countries').hidden = true;
  $('cc_country_search').value = '';
  $('cc_country_search').placeholder = state.selectedCountries.size ? '' : '请选择国家或地区';
}

/* ---------- 语言：300ms 防抖远程搜索 + 多选（最多 50） ---------- */

function localeLabel(key) {
  const k = String(key);
  const fromOptions = (state.localeOptions || []).find(x => String(x.key) === k);
  const fromMeta = (state.meta?.locales_fallback || []).find(x => String(x.key) === k);
  return (fromOptions || fromMeta || {}).name || `语言 ${k}`;
}
function renderLocaleChips() {
  $('cc_locale_chips').innerHTML = state.selectedLocales.map(k =>
    `<span class="ms-tag">${esc(localeLabel(k))} <button type="button" data-remove-locale="${esc(k)}" aria-label="移除">×</button></span>`
  ).join('');
  $('cc_locale_search').placeholder = state.selectedLocales.length ? '' : '搜索语言';
}
function renderLocaleOptions() {
  const opts = state.localeOptions || [];
  $('cc_locale_results').innerHTML = opts.length ? opts.map(l => {
    const key = String(l.key);
    const sel = state.selectedLocales.includes(key);
    return `<button type="button" class="ms-option ${sel ? 'selected' : ''}" data-locale-option="${esc(key)}">` +
      `<span>${sel ? '✓ ' : ''}${esc(l.name)}</span><span class="code-key">key ${esc(key)}</span></button>`;
  }).join('') : '<div class="ms-empty">暂无数据</div>';
}
async function searchLocales(keyword, keepOpen) {
  const token = ++state.localeReq;
  try {
    const data = await api('/api/locales?q=' + encodeURIComponent(keyword || ''));
    if (token !== state.localeReq) return;
    state.localeOptions = data.locales || [];
    renderLocaleOptions();
    if (keepOpen) $('cc_locale_results').hidden = false;
  } catch (e) {
    if (token !== state.localeReq) return;
    $('cc_locale_results').innerHTML = `<div class="ms-empty">搜索语言失败：${esc(e.message)}</div>`;
    if (keepOpen) $('cc_locale_results').hidden = false;
  }
}
function toggleLocale(key) {
  const k = String(key || '');
  if (!k) return;
  if (state.selectedLocales.includes(k)) {
    state.selectedLocales = state.selectedLocales.filter(x => x !== k);
  } else {
    if (state.selectedLocales.length >= 50) { toast('最多选择 50 个语言', 'error'); return; }
    state.selectedLocales.push(k);
  }
  renderLocaleChips();
  renderLocaleOptions();
}
function closeLocaleDropdown() {
  $('cc_locale_results').hidden = true;
  $('cc_locale_search').value = '';
  $('cc_locale_search').placeholder = state.selectedLocales.length ? '' : '搜索语言';
}

/* ---------- 投放平台多选（替代原程序 Select mode=multiple 固定 5 项） ---------- */

function platformLabel(value) {
  const found = (state.meta?.publisher_platforms || []).find(p => p.value === value);
  return found ? found.label : value;
}
function renderPlatformTags() {
  $('cc_platform_tags').innerHTML = Array.from(state.selectedPlatforms).map(v =>
    `<span class="ms-tag">${esc(platformLabel(v))} <button type="button" data-remove-platform="${esc(v)}" aria-label="移除">×</button></span>`
  ).join('');
  $('cc_platform_search').placeholder = state.selectedPlatforms.size ? '' : '请选择';
  $('cc_platform_box').classList.remove('invalid');
}
function renderPlatformOptions(keyword) {
  const q = String(keyword || '').trim().toLowerCase();
  const rows = (state.meta?.publisher_platforms || []).filter(p => !q || p.label.toLowerCase().includes(q) || p.value.toLowerCase().includes(q));
  $('cc_platform_options').innerHTML = rows.length ? rows.map(p => {
    const sel = state.selectedPlatforms.has(p.value);
    return `<button type="button" class="ms-option ${sel ? 'selected' : ''}" data-platform-option="${esc(p.value)}">` +
      `<span>${sel ? '✓ ' : ''}${esc(p.label)}</span><span class="code-key">${esc(p.value)}</span></button>`;
  }).join('') : '<div class="ms-empty">暂无数据</div>';
}
function openPlatformDropdown() {
  renderPlatformOptions($('cc_platform_search').value);
  $('cc_platform_options').hidden = false;
}
function closePlatformDropdown() {
  $('cc_platform_options').hidden = true;
  $('cc_platform_search').value = '';
  $('cc_platform_search').placeholder = state.selectedPlatforms.size ? '' : '请选择';
}
function togglePlatform(value) {
  const v = String(value || '');
  if (!v) return;
  if (state.selectedPlatforms.has(v)) state.selectedPlatforms.delete(v); else state.selectedPlatforms.add(v);
  renderPlatformTags();
  renderPlatformOptions($('cc_platform_search').value);
}

/* ---------- 版位弹窗（草稿修改，确定生效 / 关闭放弃） ---------- */

function cloneExcluded(src) {
  const out = {};
  Object.keys(src || {}).forEach(k => { if ((src[k] || []).length) out[k] = src[k].slice(); });
  return out;
}
function updatePositionsSummary() {
  const c = positionCounts(state.positionsExcluded);
  $('cc_positions_btn').textContent = `选择版位（已选 ${c.selected} 排除 ${c.excluded}）`;
}
function renderPositionModal() {
  const m = state.meta;
  if (!m) return;
  const draft = state.posDraft || {};
  const labels = Object.fromEntries(m.publisher_platforms.map(p => [p.value, p.label]));
  const activePlatforms = state.selectedPlatforms;
  $('positionsBody').innerHTML = Object.entries(m.positions).map(([platform, values]) => {
    const excluded = draft[platform] || [];
    const inactive = !activePlatforms.has(platform);
    return `<div class="positions-group${inactive ? ' inactive' : ''}"><h4>${esc(labels[platform] || platform)}</h4><div class="checks">` +
      values.map(v => `<label class="chk"><input type="checkbox" data-pos-platform="${platform}" value="${v.value}" ${excluded.includes(v.value) ? '' : 'checked'}> ${esc(v.label)}</label>`).join('') +
      '</div></div>';
  }).join('');
  const c = positionCounts(draft);
  $('positionsCount').textContent = `已选 ${c.selected}（排除 ${c.excluded}）`;
}
function openPositionsModal() {
  state.posDraft = cloneExcluded(state.positionsExcluded);
  renderPositionModal();
  $('positionsModal').hidden = false;
}

/* ---------- 创意卡片（对齐原程序 AdCreativeItem 交互） ---------- */

function pathBasename(path) {
  return String(path || '').split(/[\\/]/).pop() || String(path || '');
}
function creativeTypeLabel(kind) {
  const found = (state.meta?.creative_types || []).find(t => t.value === kind);
  return found ? found.label : kind;
}
function ctaOptions(selected) {
  return `<option value="">请选择</option>` + (state.meta?.call_to_actions || []).map(o =>
    `<option value="${esc(o.value)}"${String(o.value) === String(selected ?? '') ? ' selected' : ''}>${esc(o.label)}</option>`).join('');
}
function setCardHelp(card, text, cls) {
  const el = card.querySelector('[data-role="type-help"]');
  if (!el) return;
  el.textContent = text || '';
  el.className = 'upload-help' + (cls ? ' ' + cls : '');
}
function closeCTypeMenus(except) {
  document.querySelectorAll('#cc_creatives [data-role="ctype-menu"]').forEach(m => {
    if (m !== except) m.hidden = true;
  });
}
function setCreativeTypeUI(card, kind) {
  const typeInput = card.querySelector('[data-f="type"]');
  if (kind !== undefined) typeInput.value = kind || '';
  const cur = typeInput.value;
  const trigger = card.querySelector('[data-role="ctype-btn"]');
  const label = card.querySelector('[data-role="ctype-text"]');
  label.textContent = cur ? creativeTypeLabel(cur) : '请选择';
  trigger.classList.toggle('placeholder', !cur);
  card.querySelectorAll('[data-show="media"]').forEach(el => { el.hidden = !(cur === 'image' || cur === 'video'); });
  card.querySelectorAll('[data-ctype-option]').forEach(b => b.classList.toggle('selected', b.dataset.ctypeOption === cur));
  const fi = card.querySelector('[data-role="file"]');
  fi.accept = cur === 'video' ? '.mp4,.mov,.avi,.mkv' : '.png,.jpg,.jpeg,.bmp,.gif';
  updateMetaReadiness();
}
function resetCreativeType(card) {
  const fi = card.querySelector('[data-role="file"]');
  fi.value = '';
  card.dataset.awaitingFile = '0';
  card.querySelector('[data-f="path"]').value = '';
  card.querySelector('[data-f="post_id"]').value = '';
  card.querySelector('[data-role="ctype-btn"]').disabled = false;
  setCreativeTypeUI(card, '');
  setCardHelp(card, '', '');
  const trigger = card.querySelector('[data-role="ctype-btn"]');
  trigger.classList.remove('invalid');
  const err = trigger.closest('.field')?.querySelector('.field-error[data-auto]');
  if (err) err.remove();
  updateMetaReadiness();
}
function openPostModal(card) {
  state.postModalCard = card;
  setCardHelp(card, '', '');
  $('postIdInput').value = '';
  $('postIdModal').hidden = false;
  setTimeout(() => $('postIdInput').focus(), 0);
}
function closePostModal() {
  $('postIdModal').hidden = true;
  state.postModalCard = null;
}
function confirmPostModal() {
  const card = state.postModalCard;
  const pid = $('postIdInput').value.trim();
  if (!/^\d+_\d+$/.test(pid)) {
    closePostModal();
    modalError('错误', '格式有误');
    if (card) resetCreativeType(card);
    return;
  }
  if (card) {
    card.querySelector('[data-f="post_id"]').value = pid;
    setCreativeTypeUI(card, 'post');
    setCardHelp(card, `现有帖子: ${pid}`, 'done');
  }
  closePostModal();
  updateMetaReadiness();
}
function cancelPostModal() {
  const card = state.postModalCard;
  closePostModal();
  if (card) resetCreativeType(card);
}

function uploadCreativeFile(card, file, kind) {
  const trigger = card.querySelector('[data-role="ctype-btn"]');
  trigger.disabled = true;
  setCardHelp(card, `正在上传: ${file.name}`, 'uploading');
  const xhr = new XMLHttpRequest();
  xhr.open('POST', '/api/assets/upload');
  xhr.setRequestHeader('X-Filename', encodeURIComponent(file.name));
  xhr.onload = () => {
    let data = {};
    try { data = JSON.parse(xhr.responseText || '{}'); } catch (e) { data = {}; }
    if (xhr.status >= 200 && xhr.status < 300 && data.asset && data.asset.path) {
      if (card.querySelector('[data-f="type"]').value === kind) {
        card.querySelector('[data-f="path"]').value = data.asset.path;
        setCardHelp(card, `已选择: ${data.asset.filename}`, 'done');
        updateMetaReadiness();
      }
    } else {
      setCardHelp(card, `上传失败: ${file.name}`, 'error');
      modalError('错误', data.error || `上传失败: ${file.name}`);
    }
    trigger.disabled = false;
  };
  xhr.onerror = () => {
    setCardHelp(card, `上传失败: ${file.name}`, 'error');
    modalError('错误', '网络异常，上传失败');
    trigger.disabled = false;
  };
  xhr.send(file);
}

function selectCreativeType(card, kind) {
  closeCTypeMenus();
  const account = $('cc_account').value.trim();
  if (!account) {
    toast('请先填写广告账户', 'error');
    resetCreativeType(card);
    return;
  }
  const oldErr = card.querySelector('.cselect-trigger').closest('.field')?.querySelector('.field-error[data-auto]');
  if (oldErr) oldErr.remove();
  card.querySelector('.cselect-trigger').classList.remove('invalid');

  if (kind === 'post') {
    setCreativeTypeUI(card, 'post');
    openPostModal(card);
    return;
  }
  // 图片 / 视频：清掉旧值，立刻打开文件选择框；取消则提示“未选择文件”并重置类型
  card.querySelector('[data-f="path"]').value = '';
  card.querySelector('[data-f="post_id"]').value = '';
  setCardHelp(card, '', '');
  setCreativeTypeUI(card, kind);
  const fi = card.querySelector('[data-role="file"]');
  fi.value = '';
  card.dataset.awaitingFile = '1';
  fi.click();
}

function refreshCreativeCards() {
  const cards = Array.from(document.querySelectorAll('#cc_creatives .creative-card'));
  cards.forEach((c, i) => {
    const title = c.querySelector('.title');
    if (title) title.textContent = `广告 ${i + 1}`;
    const del = c.querySelector('[data-remove]');
    if (del) del.hidden = cards.length <= 1;
  });
}

function addCreativeCard(data = {}) {
  const m = state.meta;
  const list = $('cc_creatives');
  const kind = data.type || '';
  const card = document.createElement('div');
  card.className = 'creative-card';
  card.innerHTML = `
    <div class="head">
      <span class="title">广告</span>
      <button class="btn ghost tiny danger-link" type="button" data-remove>删除</button>
    </div>
    <div class="form">
      <div class="field">
        <label>广告创意 <span class="req">*</span></label>
        <div class="cselect">
          <button type="button" class="cselect-trigger placeholder" data-role="ctype-btn"><span data-role="ctype-text">请选择</span><span class="caret">▾</span></button>
          <div class="cselect-menu" data-role="ctype-menu" hidden>
            <button type="button" data-ctype-option="image">图片广告</button>
            <button type="button" data-ctype-option="video">视频广告</button>
            <button type="button" data-ctype-option="post">现有帖子</button>
          </div>
        </div>
        <input type="file" data-role="file" hidden>
        <div class="upload-help" data-role="type-help"></div>
      </div>
      <div class="field" data-show="media" hidden>
        <label>投放链接 <span class="req">*</span></label>
        <input data-f="link" value="${esc(data.link || '')}" autocomplete="off">
      </div>
      <div class="field">
        <label>追踪参数</label>
        <input data-f="url_tags" value="${esc(data.url_tags || '')}" placeholder="key1=value1&key2=value2" autocomplete="off">
      </div>
      <div class="field" data-show="media" hidden>
        <label>行动号召 <span class="req">*</span></label>
        <select data-f="call_to_action">${ctaOptions(data.call_to_action || '')}</select>
      </div>
      <div class="field" data-show="media" hidden>
        <label>显示链接</label>
        <input data-f="display_link" value="${esc(data.display_link || '')}" autocomplete="off">
      </div>
      <div class="field" data-show="media" hidden>
        <label>Instagram 账号 ID（可选）</label>
        <input data-f="instagram_user_id" value="${esc(data.instagram_user_id || '')}" placeholder="object_story_spec.instagram_user_id" autocomplete="off">
      </div>
      <div class="field" data-show="media" hidden>
        <label>帖子正文</label>
        <textarea data-f="message">${esc(data.message || '')}</textarea>
      </div>
      <div class="field" data-show="media" hidden>
        <label>帖子标题</label>
        <input data-f="headline" value="${esc(data.headline || '')}" autocomplete="off">
      </div>
      <div class="field" data-show="media" hidden>
        <label>帖子描述</label>
        <input data-f="description" value="${esc(data.description || '')}" autocomplete="off">
      </div>
    </div>
    <input type="hidden" data-f="type" value="">
    <input type="hidden" data-f="path" value="">
    <input type="hidden" data-f="post_id" value="">
  `;

  const trigger = card.querySelector('[data-role="ctype-btn"]');
  const menu = card.querySelector('[data-role="ctype-menu"]');
  const fileInput = card.querySelector('[data-role="file"]');

  trigger.addEventListener('click', (e) => {
    e.stopPropagation();
    const willOpen = menu.hidden;
    closeCTypeMenus(menu);
    menu.hidden = !willOpen;
  });
  menu.addEventListener('click', (e) => {
    const opt = e.target.closest('[data-ctype-option]');
    if (!opt) return;
    e.stopPropagation();
    menu.hidden = true;
    selectCreativeType(card, opt.dataset.ctypeOption);
  });
  fileInput.addEventListener('change', () => {
    card.dataset.awaitingFile = '0';
    const f = fileInput.files && fileInput.files[0];
    if (!f) return;
    uploadCreativeFile(card, f, card.querySelector('[data-f="type"]').value);
  });
  fileInput.addEventListener('cancel', () => {
    if (card.dataset.awaitingFile === '1') {
      card.dataset.awaitingFile = '0';
      toast('未选择文件', 'error');
      resetCreativeType(card);
    }
  });
  card.querySelector('[data-remove]').addEventListener('click', () => {
    if ($('cc_creatives').children.length <= 1) return;
    card.remove();
    refreshCreativeCards();
  });

  if (kind) card.querySelector('[data-f="type"]').value = kind;
  if (data.path) card.querySelector('[data-f="path"]').value = data.path;
  if (data.post_id) card.querySelector('[data-f="post_id"]').value = data.post_id;
  setCreativeTypeUI(card, kind);
  if (kind === 'post' && data.post_id) {
    setCardHelp(card, `现有帖子: ${data.post_id}`, 'done');
  } else if ((kind === 'image' || kind === 'video') && data.path) {
    setCardHelp(card, `已选择: ${pathBasename(data.path)}`, 'done');
  } else {
    setCardHelp(card, '', '');
  }
  list.appendChild(card);
  refreshCreativeCards();
}

function collectCreatives() {
  const out = [];
  document.querySelectorAll('#cc_creatives .creative-card').forEach(card => {
    const read = (f) => {
      const el = card.querySelector(`[data-f="${f}"]`);
      return el ? String(el.value || '').trim() : '';
    };
    const kind = read('type');
    if (!kind) return;
    const item = { type: kind };
    const tags = read('url_tags');
    if (tags) item.url_tags = tags;
    if (kind === 'post') {
      item.post_id = read('post_id');
    } else {
      item.path = read('path');
      ['link', 'display_link', 'call_to_action', 'headline', 'description', 'message', 'instagram_user_id'].forEach(k => {
        const v = read(k);
        if (v) item[k] = v;
      });
    }
    out.push(item);
  });
  return out;
}

function toFbTime(localValue) {
  if (!localValue) return '';
  const d = new Date(localValue);
  if (Number.isNaN(d.getTime())) return '';
  const pad = (n) => String(Math.abs(Math.trunc(n))).padStart(2, '0');
  const offsetMin = -d.getTimezoneOffset();
  const sign = offsetMin >= 0 ? '+' : '-';
  const date = `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
  const time = `${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
  return `${date}T${time}${sign}${pad(offsetMin / 60)}${pad(offsetMin % 60)}`;
}

function collectPositions() {
  const m = state.meta;
  const checkedPlatforms = new Set(state.selectedPlatforms);
  const positions = {};
  const excluded = {};
  Object.keys(m.positions).forEach(platform => {
    if (!checkedPlatforms.has(platform)) return;
    const all = m.positions[platform].map(v => v.value);
    const excludedValues = state.positionsExcluded[platform] || [];
    const selected = all.filter(v => !excludedValues.includes(v));
    if (selected.length > 0) positions[platform] = selected;
    if (excludedValues.length > 0) excluded[platform] = excludedValues.slice();
  });
  return { checkedPlatforms: Array.from(checkedPlatforms), positions, excluded };
}

function parseExcludedCountries() {
  const el = $('cc_excluded_countries');
  if (!el) return [];
  const out = [];
  String(el.value || '').split(/[\s,，、;；]+/).forEach(raw => {
    const c = raw.trim().toUpperCase();
    if (c && !out.includes(c)) out.push(c);
  });
  return out;
}
function collectAdsetSchedule() {
  if (!$('cc_schedule_enabled') || !$('cc_schedule_enabled').checked) return undefined;
  const days = Array.from(document.querySelectorAll('[data-sched-day]:checked')).map(e => Number(e.dataset.schedDay));
  const startH = Number($('cc_sched_start').value || 0);
  const endH = Number($('cc_sched_end').value || 24);
  return { days, start_minute: startH * 60, end_minute: endH * 60 };
}
function attributionSpecFromForm() {
  const key = $('cc_attribution') ? $('cc_attribution').value : '';
  if (!key) return undefined;
  const specs = (state.meta && state.meta.attribution_specs) || [];
  const hit = specs.find(x => x.value === key);
  if (hit) return hit.spec;
  return ATTRIBUTION_FALLBACK[key];
}

function collectForm() {
  const strategy = $('cc_budget_strategy').value;
  const bid = $('cc_bid_strategy').value;
  const conv = $('cc_conversion_event').value;
  const pos = collectPositions();
  const campaignName = $('cc_campaign_name').value.trim();
  const ageMin = $('cc_age_min').value;
  const ageMax = $('cc_age_max').value;
  const budgetType = $('cc_budget_type') ? $('cc_budget_type').value : 'daily';
  const schedule = collectAdsetSchedule();
  const freqMax = $('cc_freq_max') ? $('cc_freq_max').value : '';
  const freqDays = $('cc_freq_days') ? $('cc_freq_days').value : '';
  const form = {
    name: campaignName || '未命名任务',
    account_id: $('cc_account').value.trim(),
    page_id: $('cc_page').value.trim(),
    status: $('cc_default_enabled').checked ? 'ACTIVE' : 'PAUSED',
    campaign_selection: campaignSelectionValue(),
    campaign_name: campaignName,
    campaign_id: $('cc_campaign_id').value.trim(),
    series_count: Number($('cc_series_count').value || 1),
    adset_count: Number($('cc_adset_count').value || 200),
    objective: ($('cc_objective') && $('cc_objective').value) || 'OUTCOME_SALES',
    special_ad_categories: Array.from(document.querySelectorAll('[data-special]:checked')).map(e => e.value),
    spend_cap: $('cc_spend_cap') && $('cc_spend_cap').value !== '' ? Number($('cc_spend_cap').value) : undefined,
    billing_event: ($('cc_billing_event') && $('cc_billing_event').value) || 'IMPRESSIONS',
    budget: {
      strategy,
      budget_type: budgetType,
      campaign_budget: strategy === 'campaign' && $('cc_campaign_budget').value !== '' ? Number($('cc_campaign_budget').value) : undefined,
      adset_budget: strategy === 'adset' && $('cc_adset_budget').value !== '' ? Number($('cc_adset_budget').value) : undefined,
      adset_spend_limit: $('cc_adset_spend_limit').value !== '' ? Number($('cc_adset_spend_limit').value) : undefined,
      bid_strategy: bid,
      bid_amount: ['COST_CAP', 'LOWEST_COST_WITH_BID_CAP'].includes(bid) && $('cc_bid_amount').value !== '' ? Number($('cc_bid_amount').value) : undefined,
      roas_target: bid === 'LOWEST_COST_WITH_MIN_ROAS' && $('cc_roas_target').value !== '' ? Number($('cc_roas_target').value) : undefined,
      pacing_type: $('cc_pacing_type').value,
      start_time: toFbTime($('cc_start_time').value),
      end_time: toFbTime($('cc_end_time').value),
      is_adset_budget_sharing_enabled: $('cc_budget_sharing').checked,
      adset_schedule: schedule,
      frequency_max: freqMax !== '' ? Number(freqMax) : undefined,
      frequency_interval_days: freqDays !== '' ? Number(freqDays) : undefined,
    },
    advertiser: {
      is_add: $('cc_add_advertiser').checked,
      advertiser_id: $('cc_add_advertiser').checked ? $('cc_advertiser_id').value.trim() : '',
    },
    optimization: {
      performance_goal: $('cc_performance_goal').value,
      optimization_goal: $('cc_optimization_goal') ? $('cc_optimization_goal').value : '',
      pixel_id: $('cc_pixel_id').value.trim(),
      conversion_event: conv,
      custom_event_name: conv === 'OTHER' ? $('cc_custom_event').value.trim() : '',
      attribution_spec: attributionSpecFromForm(),
    },
    targeting: {
      countries: Array.from(state.selectedCountries),
      excluded_countries: parseExcludedCountries(),
      device_platforms: $('cc_device_platforms').value,
      user_os: $('cc_device_platforms').value === 'mobile' ? $('cc_user_os').value : 'all',
      age_range: [Number(ageMin || 18), Number(ageMax || 65)],
      gender: $('cc_gender').value,
      locales: state.selectedLocales.slice(),
      publisher_platforms: pos.checkedPlatforms,
      positions: pos.positions,
      excluded_positions: pos.excluded,
      custom_audiences: state.selAudiences.map(a => ({ id: a.id, name: a.name || '' })),
      excluded_custom_audiences: state.selExcludedAudiences.map(a => ({ id: a.id, name: a.name || '' })),
      interests: state.selInterests.map(a => ({ id: a.id, name: a.name || '' })),
      behaviors: state.selBehaviors.map(a => ({ id: a.id, name: a.name || '' })),
      advantage_audience: $('cc_advantage_audience') ? $('cc_advantage_audience').value : '',
    },
    creatives: collectCreatives(),
  };
  return form;
}

/* ---------- 表单初始化 ---------- */

function initCreateForm() {
  const m = state.meta;
  $('cc_objective').innerHTML = options(m.objectives, 'OUTCOME_SALES');
  $('cc_optimization_goal').innerHTML = options(m.optimization_goals || [], 'OFFSITE_CONVERSIONS');
  $('cc_billing_event').innerHTML = options(m.billing_events || [], 'IMPRESSIONS');
  $('cc_attribution').innerHTML = '<option value="">跟随账户 / 系列默认</option>' + options(m.attribution_specs || [], '');
  const hourOpts = (max, def) => Array.from({ length: max + 1 }, (_, i) =>
    `<option value="${i}"${i === def ? ' selected' : ''}>${String(i).padStart(2, '0')}:00</option>`).join('');
  $('cc_sched_start').innerHTML = hourOpts(23, 0);
  $('cc_sched_end').innerHTML = hourOpts(24, 24);
  $('cc_bid_strategy').innerHTML = options(m.bid_strategies, 'LOWEST_COST_WITHOUT_CAP');
  $('cc_pacing_type').innerHTML = options(m.pacing_types, 'standard');
  $('cc_performance_goal').innerHTML = options(m.performance_goals, 'MAXIMIZE_CONVERSIONS');
  $('cc_conversion_event').innerHTML = options(m.conversion_events, 'PURCHASE');
  $('cc_device_platforms').innerHTML = options(m.device_platforms, 'all');
  $('cc_user_os').innerHTML = options(m.user_os, 'all');
  $('cc_gender').innerHTML = options(m.genders, 'all');

  // 投放账户池（多账户 / 多渠道）
  loadAccountState();

  // 原程序默认值
  setCampaignSelection('new');
  $('cc_objective').value = 'OUTCOME_SALES';
  $('cc_budget_strategy').value = 'campaign';
  $('cc_budget_type').value = 'daily';
  $('cc_spend_cap').value = '';
  $('cc_optimization_goal').value = 'OFFSITE_CONVERSIONS';
  $('cc_billing_event').value = 'IMPRESSIONS';
  $('cc_attribution').value = '';
  $('cc_schedule_enabled').checked = false;
  document.querySelectorAll('[data-sched-day]').forEach(el => { el.checked = false; });
  $('cc_freq_max').value = '';
  $('cc_freq_days').value = '';
  $('cc_campaign_budget').value = '';
  $('cc_adset_count').value = 200;
  $('cc_adset_budget').value = 1;
  $('cc_adset_spend_limit').value = 1;
  $('cc_bid_strategy').value = 'LOWEST_COST_WITHOUT_CAP';
  $('cc_bid_amount').value = '';
  $('cc_roas_target').value = '';
  $('cc_pacing_type').value = 'standard';
  $('cc_start_time').value = '';
  $('cc_end_time').value = '';
  $('cc_pixel_id').value = '';
  $('cc_conversion_event').value = 'PURCHASE';
  $('cc_custom_event').value = 'firstDepositArrival';
  $('cc_device_platforms').value = 'all';
  $('cc_user_os').value = 'all';
  $('cc_gender').value = 'all';
  $('cc_age_min').value = '';
  $('cc_age_max').value = '';
  $('cc_series_count').value = 1;
  $('cc_default_enabled').checked = false;
  $('cc_add_advertiser').checked = false;
  $('cc_advertiser_id').disabled = true;
  $('cc_advertiser_id').value = '';
  $('cc_budget_sharing').checked = true;
  $('cc_live').checked = false;
  $('cc_hint').textContent = '默认干跑：只生成计划与台账，不访问任何服务';

  state.selectedCountries = new Set();
  state.selectedLocales = [];
  state.selectedPlatforms = new Set(m.publisher_platforms.map(p => p.value));
  state.positionsExcluded = {};
  state.posDraft = {};
  state.localeOptions = [];
  state.localeReq = 0;

  state.selAudiences = [];
  state.selExcludedAudiences = [];
  state.selInterests = [];
  state.selBehaviors = [];
  state.metaAudiences = [];
  state.targetResults = { interests: [], behaviors: [] };
  state.audAccount = '';
  $('cc_excluded_countries').value = '';
  $('cc_advantage_audience').value = '';
  if ($('cc_aud_status')) { $('cc_aud_status').hidden = true; $('cc_aud_status').textContent = ''; }
  ['cc_custom_aud_manual', 'cc_excluded_custom_aud_manual', 'cc_custom_aud_search', 'cc_excluded_custom_aud_search',
    'cc_interest_q', 'cc_behavior_q', 'cc_interest_manual', 'cc_behavior_manual'].forEach(id => { if ($(id)) $(id).value = ''; });
  renderAudienceUI();
  renderTargetUI();

  renderCountryTags();
  renderCountryOptions('');
  renderLocaleChips();
  renderPlatformTags();
  renderPlatformOptions('');
  renderPositionModal();
  updatePositionsSummary();

  $('cc_creatives').innerHTML = '';
  addCreativeCard({});
  clearCreateErrors();
  syncCreateConditions();
  updateMetaReadiness();
}

/* ---------- 自定义受众（人群包）与细分定位（兴趣 / 行为） ---------- */

function audTypeLabel(sub) {
  const map = (state.meta && state.meta.audience_subtypes) || {};
  return map[sub] || sub || '自定义受众';
}
function renderAudChips(kind) {
  const include = kind === 'include';
  const list = include ? state.selAudiences : state.selExcludedAudiences;
  const box = $(include ? 'cc_custom_aud_chips' : 'cc_excluded_custom_aud_chips');
  const countEl = $(include ? 'cc_custom_aud_count' : 'cc_excluded_custom_aud_count');
  if (box) {
    box.innerHTML = list.length ? list.map(a => `<span class="aud-chip" title="${esc((a.name || '') + ' · ' + a.id)}">
        <b>${esc(a.name || ('ID ' + a.id))}</b><em>${esc(audTypeLabel(a.subtype))}${a.count ? ' · 约 ' + Number(a.count).toLocaleString() + ' 人' : ''}</em>
        <button type="button" data-aud-remove="${include ? 'include' : 'exclude'}" data-aud-id="${esc(a.id)}" aria-label="移除">×</button>
      </span>`).join('') : '<span class="aud-empty">未选择</span>';
  }
  if (countEl) countEl.textContent = list.length + ' 个';
}
function renderAudPicker(kind) {
  const include = kind === 'include';
  const prefix = include ? 'cc_custom_aud' : 'cc_excluded_custom_aud';
  const wrap = $(prefix + '_picker_wrap'), listEl = $(prefix + '_picker'), search = $(prefix + '_search');
  if (!wrap || !listEl) return;
  const all = state.metaAudiences || [];
  wrap.hidden = !all.length;
  if (!all.length) { listEl.innerHTML = ''; return; }
  const q = String(search && search.value || '').trim().toLowerCase();
  const cur = new Set((include ? state.selAudiences : state.selExcludedAudiences).map(a => String(a.id)));
  const rows = all.filter(a => !q || String(a.name || '').toLowerCase().includes(q) || String(a.id).includes(q) || audTypeLabel(a.subtype).toLowerCase().includes(q));
  listEl.innerHTML = rows.length ? rows.map(a => `<label class="aud-opt${cur.has(String(a.id)) ? ' on' : ''}">
      <input type="checkbox" data-aud-pick="${include ? 'include' : 'exclude'}" data-aud-id="${esc(a.id)}"${cur.has(String(a.id)) ? ' checked' : ''}>
      <span class="aud-opt-main"><b>${esc(a.name || ('ID ' + a.id))}</b><em>${esc(audTypeLabel(a.subtype))}${a.count ? ' · 约 ' + Number(a.count).toLocaleString() + ' 人' : ''} · ID ${esc(a.id)}${a.delivery_status ? ' · ' + esc(a.delivery_status) : ''}</em></span>
    </label>`).join('') : '<div class="aud-empty">没有匹配的受众</div>';
}
function renderAudienceUI() {
  renderAudChips('include');
  renderAudChips('exclude');
  renderAudPicker('include');
  renderAudPicker('exclude');
}
function findAudienceRecord(id) {
  const hit = (state.metaAudiences || []).find(a => String(a.id) === String(id));
  return hit
    ? { id: String(hit.id), name: hit.name || '', subtype: hit.subtype || '', count: hit.count || 0, delivery_status: hit.delivery_status || '' }
    : { id: String(id), name: '', subtype: '', count: 0, delivery_status: '' };
}
function addAudienceTo(kind, id, fallback) {
  const sid = String(id || '').trim();
  if (!/^\d+$/.test(sid)) { toast('受众 ID 必须是数字', 'error'); return false; }
  const list = (kind === 'include' ? state.selAudiences : state.selExcludedAudiences).slice();
  if (list.some(a => String(a.id) === sid)) { toast('该受众已添加', 'info'); return false; }
  const rec = fallback ? Object.assign({}, fallback) : findAudienceRecord(sid);
  rec.id = sid;
  list.push(rec);
  if (kind === 'include') state.selAudiences = list; else state.selExcludedAudiences = list;
  renderAudienceUI();
  return true;
}
function removeAudienceFrom(kind, id) {
  if (kind === 'include') state.selAudiences = state.selAudiences.filter(a => String(a.id) !== String(id));
  else state.selExcludedAudiences = state.selExcludedAudiences.filter(a => String(a.id) !== String(id));
  renderAudienceUI();
}
function showAudStatus(text, bad) {
  const el = $('cc_aud_status');
  if (!el) return;
  el.hidden = !text;
  el.textContent = text || '';
  el.classList.toggle('err', !!bad);
}
async function fetchMetaAudiences() {
  const acc = ($('cc_account').value || '').trim() || ((getSelectedMetaAccounts()[0] || {}).primary || '');
  if (!acc) { showAudStatus('请先在上方选择投放账户，或在「广告账户」中填写账户 ID', true); return; }
  const btn = $('cc_aud_fetch_btn');
  if (btn) btn.disabled = true;
  showAudStatus('正在向 Meta 读取受众列表（只读，不会修改任何数据）…');
  try {
    const d = await api('/api/meta/audiences?live=1&account_id=' + encodeURIComponent(acc));
    state.metaAudiences = (d.audiences || []).map(a => ({
      id: String(a.id), name: a.name || '', subtype: a.subtype || '',
      count: Number(a.count || 0), delivery_status: a.delivery_status || '',
    }));
    state.audAccount = d.account_id || acc;
    const byId = {};
    state.metaAudiences.forEach(a => { byId[a.id] = a; });
    [state.selAudiences, state.selExcludedAudiences].forEach(list => list.forEach(x => {
      const f = byId[String(x.id)];
      if (f) { x.name = f.name; x.subtype = f.subtype; x.count = f.count; x.delivery_status = f.delivery_status; }
    }));
    const empty = state.metaAudiences.length === 0;
    showAudStatus(empty
      ? `账户 ${state.audAccount} 下没有返回任何自定义受众（需先在 Meta 受众管理后台创建，且令牌具备 ads_read 权限）`
      : `已读取 ${state.metaAudiences.length} 个受众（账户 ${state.audAccount}，只读）`, empty);
    renderAudienceUI();
  } catch (e) {
    showAudStatus('拉取失败：' + e.message, true);
  } finally {
    if (btn) btn.disabled = false;
  }
}

function targetList(kind) { return kind === 'interests' ? state.selInterests : state.selBehaviors; }
function setTargetList(kind, list) { if (kind === 'interests') state.selInterests = list; else state.selBehaviors = list; }
function targetPrefix(kind) { return kind === 'interests' ? 'cc_interest' : 'cc_behavior'; }
function renderTargetChips(kind) {
  const list = targetList(kind);
  const box = $(targetPrefix(kind) + '_chips');
  const countEl = $(targetPrefix(kind) + '_count');
  if (box) {
    box.innerHTML = list.length ? list.map(t => `<span class="aud-chip" title="${esc((t.name || '') + ' · ' + t.id)}">
        <b>${esc(t.name || ('ID ' + t.id))}</b><em>${t.name ? 'ID ' + esc(t.id) : esc(kind === 'interests' ? '兴趣' : '行为')}</em>
        <button type="button" data-target-remove="${kind}" data-target-id="${esc(t.id)}" aria-label="移除">×</button>
      </span>`).join('') : '<span class="aud-empty">未选择</span>';
  }
  if (countEl) countEl.textContent = list.length + ' 个';
}
function renderTargetPicker(kind) {
  const wrap = $(targetPrefix(kind) + '_picker_wrap');
  const listEl = $(targetPrefix(kind) + '_picker');
  if (!wrap || !listEl) return;
  const rows = (state.targetResults && state.targetResults[kind]) || [];
  wrap.hidden = !rows.length;
  if (!rows.length) { listEl.innerHTML = ''; return; }
  const cur = new Set(targetList(kind).map(t => String(t.id)));
  listEl.innerHTML = rows.map(r => `<label class="aud-opt${cur.has(String(r.id)) ? ' on' : ''}">
      <input type="checkbox" data-target-pick="${kind}" data-target-id="${esc(r.id)}" data-target-name="${esc(r.name || '')}"${cur.has(String(r.id)) ? ' checked' : ''}>
      <span class="aud-opt-main"><b>${esc(r.name || ('ID ' + r.id))}</b><em>ID ${esc(r.id)}${r.audience_size_upper_bound ? ' · 覆盖约 ' + Number(r.audience_size_upper_bound).toLocaleString() + ' 人' : ''}${r.path && r.path.length ? ' · ' + esc(r.path.join(' › ')) : ''}</em></span>
    </label>`).join('');
}
function renderTargetUI() {
  renderTargetChips('interests');
  renderTargetChips('behaviors');
  renderTargetPicker('interests');
  renderTargetPicker('behaviors');
}
function addTargetId(kind, id, name) {
  const sid = String(id || '').trim();
  if (!/^\d+$/.test(sid)) { toast('ID 必须是数字', 'error'); return false; }
  const list = targetList(kind).slice();
  if (list.some(t => String(t.id) === sid)) { toast('已添加过该 ID', 'info'); return false; }
  list.push({ id: sid, name: name || '' });
  setTargetList(kind, list);
  renderTargetUI();
  return true;
}
function removeTargetId(kind, id) {
  setTargetList(kind, targetList(kind).filter(t => String(t.id) !== String(id)));
  renderTargetUI();
}
async function searchTargeting(kind) {
  const prefix = targetPrefix(kind);
  const qEl = $(prefix + '_q'), listEl = $(prefix + '_picker'), wrap = $(prefix + '_picker_wrap');
  const q = String(qEl && qEl.value || '').trim();
  if (!q) { toast('请输入搜索关键词', 'error'); if (qEl) qEl.focus(); return; }
  if (wrap) wrap.hidden = false;
  if (listEl) listEl.innerHTML = '<div class="aud-empty">正在向 Meta 搜索（只读）…</div>';
  try {
    const d = await api(`/api/meta/targeting-search?live=1&class=${encodeURIComponent(kind)}&q=${encodeURIComponent(q)}`);
    state.targetResults = state.targetResults || {};
    state.targetResults[kind] = d.results || [];
    renderTargetPicker(kind);
    if (!(d.results || []).length && listEl) listEl.innerHTML = '<div class="aud-empty">没有匹配结果，换个关键词或手动填 ID</div>';
  } catch (e) {
    if (listEl) listEl.innerHTML = `<div class="aud-empty err">搜索失败：${esc(e.message)}</div>`;
  }
}

/* ---------- 校验 ---------- */

function clearCreateErrors() {
  document.querySelectorAll('#view-create .invalid').forEach(el => el.classList.remove('invalid'));
  document.querySelectorAll('#view-create .field-error[data-auto]').forEach(el => el.remove());
}
function markElementError(el, msg) {
  if (!el) return;
  el.classList.add('invalid');
  const field = el.closest('.field');
  const host = field || el.parentElement;
  if (!host) return;
  let e = field ? field.querySelector(':scope > .field-error[data-auto]') : null;
  if (!e) {
    e = document.createElement('div');
    e.className = 'field-error';
    e.dataset.auto = '1';
    if (field) field.appendChild(e); else el.insertAdjacentElement('afterend', e);
  }
  e.textContent = msg;
}

function validateCreateForm() {
  clearCreateErrors();
  const errs = [];
  const add = (el, msg) => {
    const node = typeof el === 'string' ? $(el) : el;
    markElementError(node, msg);
    errs.push(node);
  };
  const num = (id) => Number($(id).value || 0);

  const selection = campaignSelectionValue();
  if (selection === 'new' && !$('cc_campaign_name').value.trim()) add('cc_campaign_name', '系列名称必填');
  if (selection === 'existing' && !$('cc_campaign_id').value.trim()) add('cc_campaign_id', '系列编号必填');

  if (!$('cc_account').value.trim()) {
    add('cc_account', platformAccounts('facebook').length
      ? '请先在上方勾选至少一个 Meta 投放账户（或在此手动填写广告账户）'
      : '广告账户必填');
  }
  if (!$('cc_page').value.trim()) add('cc_page', '主页编号必填');

  const strategy = $('cc_budget_strategy').value;
  const budgetType = $('cc_budget_type') ? $('cc_budget_type').value : 'daily';
  if (strategy === 'campaign' && !(num('cc_campaign_budget') >= 1)) add('cc_campaign_budget', '系列预算必填');
  if (strategy === 'adset' && !(num('cc_adset_budget') >= 1)) add('cc_adset_budget', '每组预算必填');
  if (!Number.isInteger(num('cc_adset_count')) || num('cc_adset_count') < 1) add('cc_adset_count', '广告组数量需为 ≥1 的整数');
  if (strategy === 'campaign' && $('cc_adset_spend_limit').value !== '' && !(num('cc_adset_spend_limit') >= 1)) add('cc_adset_spend_limit', '每组限额需 ≥1');
  if ($('cc_spend_cap').value !== '' && !(num('cc_spend_cap') >= 1)) add('cc_spend_cap', '系列花费上限需 ≥1（单位分）');
  if (budgetType === 'lifetime') {
    if (!$('cc_start_time').value) add('cc_start_time', '总预算需填写开始时间');
    if (!$('cc_end_time').value) add('cc_end_time', '总预算需填写结束时间');
    if ($('cc_start_time').value && $('cc_end_time').value && new Date($('cc_end_time').value) <= new Date($('cc_start_time').value)) add('cc_end_time', '结束时间需晚于开始时间');
  }
  const schedOn = $('cc_schedule_enabled') && $('cc_schedule_enabled').checked;
  if (schedOn) {
    if (budgetType !== 'lifetime') add('cc_budget_type', '分时排期需使用总预算（预算周期选「总预算」）');
    if (!document.querySelector('[data-sched-day]:checked')) add('cc_sched_days', '分时排期至少勾选一天');
    const sh = Number($('cc_sched_start').value || 0), eh = Number($('cc_sched_end').value || 24);
    if (eh <= sh) add('cc_sched_end', '结束时间需晚于开始时间');
  }
  const fmax = $('cc_freq_max').value, fdays = $('cc_freq_days').value;
  if ((fmax !== '' || fdays !== '') && !(fmax !== '' && fdays !== '')) {
    add(fmax === '' ? 'cc_freq_max' : 'cc_freq_days', '频次控制需同时填写次数与统计天数');
  } else if (fmax !== '' || fdays !== '') {
    const fm = Number(fmax), fd = Number(fdays);
    if (!Number.isInteger(fm) || fm < 1 || fm > 90) add('cc_freq_max', '最多展示次数需为 1–90 的整数');
    if (!Number.isInteger(fd) || fd < 1 || fd > 90) add('cc_freq_days', '统计周期需为 1–90 的整数');
  }

  const bid = $('cc_bid_strategy').value;
  if (['COST_CAP', 'LOWEST_COST_WITH_BID_CAP'].includes(bid) && !(num('cc_bid_amount') >= 1)) add('cc_bid_amount', '竞价金额必填');
  if (bid === 'LOWEST_COST_WITH_MIN_ROAS' && !(parseFloat($('cc_roas_target').value) > 0)) add('cc_roas_target', '回报目标必填');

  const goal = ($('cc_optimization_goal') && $('cc_optimization_goal').value) || 'OFFSITE_CONVERSIONS';
  if (PIXEL_REQUIRED_GOALS.has(goal) && !$('cc_pixel_id').value.trim()) add('cc_pixel_id', '像素编号必填');
  if ($('cc_pixel_id').value.trim() && $('cc_conversion_event').value === 'OTHER' && !$('cc_custom_event').value.trim()) add('cc_custom_event', '自定义事件必填');

  const ageMinRaw = $('cc_age_min').value;
  const ageMaxRaw = $('cc_age_max').value;
  if (ageMinRaw !== '' && !(Number(ageMinRaw) >= 18 && Number(ageMinRaw) <= 65)) add('cc_age_min', '年龄下限需在 18–65 之间');
  if (ageMaxRaw !== '' && !(Number(ageMaxRaw) >= 18 && Number(ageMaxRaw) <= 65)) add('cc_age_max', '年龄上限需在 18–65 之间');
  if (ageMinRaw !== '' && ageMaxRaw !== '' && Number(ageMaxRaw) < Number(ageMinRaw)) add('cc_age_max', '年龄上限需大于等于下限');

  if (!state.selectedCountries.size) add($('cc_countries_box'), '投放地区必选');
  if (!state.selectedPlatforms.size) add($('cc_platform_box'), '投放平台必选');

  const exclCodes = parseExcludedCountries();
  const ctrySet = new Set((state.meta.countries || []).map(c => String(c.value).toUpperCase()));
  const badExcl = exclCodes.filter(c => !/^[A-Z]{2}$/.test(c) || !ctrySet.has(c));
  const dupExcl = exclCodes.filter(c => state.selectedCountries.has(c));
  if (badExcl.length) add('cc_excluded_countries', '排除地区代码不合法：' + badExcl.join('、'));
  else if (dupExcl.length) add('cc_excluded_countries', '排除地区与投放地区重复：' + dupExcl.join('、'));

  const incIds = state.selAudiences.map(a => String(a.id));
  const excIds = state.selExcludedAudiences.map(a => String(a.id));
  const bothAud = incIds.filter(id => excIds.includes(id));
  if (bothAud.length) add('cc_custom_aud_chips', '同一受众不能同时纳入和排除：' + bothAud.join('、'));

  const cards = Array.from(document.querySelectorAll('#cc_creatives .creative-card'));
  if (!cards.length) {
    markElementError($('cc_add_creative'), '请添加广告');
    errs.push($('cc_add_creative'));
  }
  cards.forEach(card => {
    const read = (f) => {
      const el = card.querySelector(`[data-f="${f}"]`);
      return el ? String(el.value || '').trim() : '';
    };
    const kind = read('type');
    const trigger = card.querySelector('[data-role="ctype-btn"]');
    if (!kind) {
      add(trigger, '请选择广告创意');
      return;
    }
    if (kind === 'post') {
      if (!/^\d+_\d+$/.test(read('post_id'))) add(trigger, '请选择现有帖子');
      return;
    }
    if (!read('path')) add(trigger, `请选择${kind === 'video' ? '视频' : '图片'}文件`);
    if (!read('link')) add(card.querySelector('[data-f="link"]'), '投放链接必填');
    if (!read('call_to_action')) add(card.querySelector('[data-f="call_to_action"]'), '行动号召必选');
  });

  if (!errs.length) return true;
  const first = errs[0];
  if (first) {
    first.scrollIntoView({ behavior: 'smooth', block: 'center' });
    try { if (first.focus) first.focus({ preventScroll: true }); } catch (e) { /* ignore */ }
  }
  return false;
}

/* ---------- 发布设置：必填项就绪度（与适配器表单共用 .form-ready 视觉） ---------- */

/* 与 validateCreateForm 的「必填」判定保持一致的轻量清单：只统计当前条件下真正必填的项 */
function metaRequiredChecks() {
  const items = [];
  const val = (id) => { const el = $(id); return el ? String(el.value || '').trim() : ''; };
  const num = (id) => Number(val(id) || 0);
  const selection = campaignSelectionValue();
  if (selection === 'new') items.push({ el: $('cc_campaign_name'), label: '系列名称', ok: !!val('cc_campaign_name') });
  else items.push({ el: $('cc_campaign_id'), label: '系列编号', ok: !!val('cc_campaign_id') });

  items.push({ el: $('cc_account'), label: '广告账户', ok: !!val('cc_account') });
  items.push({ el: $('cc_page'), label: '主页编号', ok: !!val('cc_page') });

  const strategy = $('cc_budget_strategy') ? $('cc_budget_strategy').value : 'campaign';
  const budgetType = $('cc_budget_type') ? $('cc_budget_type').value : 'daily';
  if (strategy === 'campaign') items.push({ el: $('cc_campaign_budget'), label: '系列预算', ok: num('cc_campaign_budget') >= 1 });
  if (strategy === 'adset') items.push({ el: $('cc_adset_budget'), label: '每组预算', ok: num('cc_adset_budget') >= 1 });
  items.push({ el: $('cc_adset_count'), label: '广告组数量', ok: Number.isInteger(num('cc_adset_count')) && num('cc_adset_count') >= 1 });
  if (budgetType === 'lifetime') {
    items.push({ el: $('cc_start_time'), label: '开始时间', ok: !!val('cc_start_time') });
    items.push({ el: $('cc_end_time'), label: '结束时间', ok: !!val('cc_end_time') });
  }
  const schedOn = $('cc_schedule_enabled') && $('cc_schedule_enabled').checked;
  if (schedOn) {
    items.push({ el: $('cc_budget_type'), label: '预算周期（总预算）', ok: budgetType === 'lifetime' });
    items.push({ el: $('cc_sched_days'), label: '分时排期天数', ok: !!document.querySelector('[data-sched-day]:checked') });
  }

  const bid = $('cc_bid_strategy') ? $('cc_bid_strategy').value : '';
  if (['COST_CAP', 'LOWEST_COST_WITH_BID_CAP'].includes(bid)) items.push({ el: $('cc_bid_amount'), label: '竞价金额', ok: num('cc_bid_amount') >= 1 });
  if (bid === 'LOWEST_COST_WITH_MIN_ROAS') items.push({ el: $('cc_roas_target'), label: '回报目标', ok: parseFloat(val('cc_roas_target')) > 0 });

  const goal = ($('cc_optimization_goal') && $('cc_optimization_goal').value) || 'OFFSITE_CONVERSIONS';
  if (PIXEL_REQUIRED_GOALS.has(goal)) items.push({ el: $('cc_pixel_id'), label: '像素编号', ok: !!val('cc_pixel_id') });
  if (val('cc_pixel_id') && $('cc_conversion_event') && $('cc_conversion_event').value === 'OTHER') {
    items.push({ el: $('cc_custom_event'), label: '自定义事件', ok: !!val('cc_custom_event') });
  }

  items.push({ el: $('cc_countries_box'), label: '投放地区', ok: state.selectedCountries.size > 0 });
  items.push({ el: $('cc_platform_box'), label: '投放平台', ok: state.selectedPlatforms.size > 0 });

  const cards = Array.from(document.querySelectorAll('#cc_creatives .creative-card'));
  if (!cards.length) {
    items.push({ el: $('cc_add_creative'), label: '广告创意', ok: false });
  } else {
    cards.forEach((card, idx) => {
      const read = (f) => { const el = card.querySelector(`[data-f="${f}"]`); return el ? String(el.value || '').trim() : ''; };
      const suffix = cards.length > 1 ? ` #${idx + 1}` : '';
      const kind = read('type');
      const trigger = card.querySelector('[data-role="ctype-btn"]');
      if (!kind) { items.push({ el: trigger, label: `广告创意${suffix}`, ok: false }); return; }
      if (kind === 'post') {
        items.push({ el: trigger, label: `现有帖子${suffix}`, ok: /^\d+_\d+$/.test(read('post_id')) });
        return;
      }
      items.push({ el: trigger, label: `${kind === 'video' ? '视频' : '图片'}文件${suffix}`, ok: !!read('path') });
      items.push({ el: card.querySelector('[data-f="link"]'), label: `投放链接${suffix}`, ok: !!read('link') });
      items.push({ el: card.querySelector('[data-f="call_to_action"]'), label: `行动号召${suffix}`, ok: !!read('call_to_action') });
    });
  }
  return items;
}

function updateMetaReadiness() {
  const ready = $('ccReady');
  if (!ready || !state.meta) return;
  const items = metaRequiredChecks();
  const missing = items.filter(x => !x.ok);
  const total = items.length;
  const done = total - missing.length;
  const pct = total ? Math.round(done / total * 100) : 100;
  const count = $('ccReadyCount');
  if (count) count.textContent = `${done} / ${total}`;
  const bar = $('ccReadyBar');
  if (bar) bar.style.width = pct + '%';
  ready.classList.toggle('ok', missing.length === 0);
  const miss = $('ccReadyMiss');
  if (miss) {
    if (!missing.length) miss.textContent = '必填项已完整，可立即创建';
    else miss.innerHTML = '还差：<b>' + missing.slice(0, 4).map(x => esc(x.label)).join('、') + '</b>' + (missing.length > 4 ? ` 等 ${missing.length} 项` : '');
  }
}

/* ---------- 创建页「来源：选择已有」资源引用 + 提交前数量预览/配额/二次确认 ---------- */

const CREATE_RES_LABELS = { geo: '地域包', audience: '定向模板', copy_pack: '文案包', copy: '文案', landing: '目标页面', tracking: '监测组', deeplink: '深链' };

async function loadCreateResourceOptions() {
  const sels = Array.from(document.querySelectorAll('#view-create .res-ref-sel'));
  if (!sels.length) return;
  if (!dashStrategyAllowed('resource_pools')) {
    document.querySelectorAll('#view-create [data-res-note]').forEach(el => { el.textContent = '资源池策略未开通，无法选择已有资源（可手动填写表单）'; });
    return;
  }
  try {
    const d = await api('/api/resources');
    const all = d.resources || [];
    state.createResAll = all;
    sels.forEach(sel => {
      const kind = sel.dataset.resKind;
      const label = CREATE_RES_LABELS[kind] || kind;
      const cur = sel.value || String((state.createRes || {})[kind] || '');
      const opts = all.filter(r => r.kind === kind);
      sel.innerHTML = `<option value="">${esc(label)}：不使用</option>` +
        opts.map(r => `<option value="${r.id}">${esc(label)} #${r.id} · ${esc(r.name)}</option>`).join('');
      sel.value = opts.some(r => String(r.id) === cur) ? cur : '';
    });
    refreshCreateResNote();
  } catch (e) { /* 资源池读取失败时保持「不使用」，不阻塞表单 */ }
}

function refreshCreateResNote(extra) {
  const names = Object.entries(state.createRes || {}).map(([k, id]) => `${CREATE_RES_LABELS[k] || k} #${id}`);
  const text = names.length ? '已引用：' + names.join('、') : '';
  document.querySelectorAll('#view-create [data-res-note]').forEach(el => { el.textContent = text; });
  if (extra) toast(extra);
}

function applyResourceConfig(kind, cfg) {
  const s = (cfg && typeof cfg === 'object') ? cfg : {};
  const notes = [];
  const countrySet = () => new Set((state.meta && state.meta.countries || []).map(c => String(c.value).toUpperCase()));

  if (Array.isArray(s.countries)) {
    const valid = countrySet();
    const picked = s.countries.map(c => String(c).trim().toUpperCase()).filter(c => valid.has(c));
    if (picked.length) {
      state.selectedCountries = new Set(picked);
      renderCountryTags(); renderCountryOptions('');
      notes.push(`已套用 ${picked.length} 个投放地区`);
    }
    const skipped = s.countries.length - picked.length;
    if (skipped > 0) notes.push(`${skipped} 个地区不在可用列表已忽略`);
  }
  if (kind === 'audience') {
    if (Array.isArray(s.age_range) && s.age_range.length === 2) {
      const a = Number(s.age_range[0]), b = Number(s.age_range[1]);
      if (Number.isFinite(a)) $('cc_age_min').value = a;
      if (Number.isFinite(b)) $('cc_age_max').value = b;
      notes.push('已套用年龄范围');
    }
    let g = s.gender || '';
    if (!g && Array.isArray(s.genders)) g = s.genders.length >= 2 ? 'all' : (s.genders[0] || '');
    if (g && Array.from($('cc_gender').options).some(o => o.value === String(g))) { $('cc_gender').value = String(g); notes.push('已套用性别'); }
    if (Array.isArray(s.interests)) {
      const list = s.interests.map(x => (x && typeof x === 'object') ? { id: String(x.id || ''), name: x.name || '' } : { id: String(x), name: '' }).filter(x => x.id);
      if (list.length) { state.selInterests = list; renderTargetUI(); notes.push(`已引用 ${list.length} 个兴趣定向`); }
    }
  }
  if (kind === 'copy' || kind === 'copy_pack') {
    const copies = kind === 'copy_pack' ? (Array.isArray(s.copies) ? s.copies : []) : [s];
    const cards = Array.from(document.querySelectorAll('#cc_creatives .creative-card'));
    let applied = 0;
    copies.forEach((c, i) => {
      if (!c || typeof c !== 'object') return;
      let card = cards[i];
      if (!card) { addCreativeCard({}); cards.push(document.querySelector('#cc_creatives .creative-card:last-child')); card = cards[cards.length - 1]; }
      if (!card) return;
      const put = (f, v) => { if (v === undefined || v === null) return; const el = card.querySelector(`[data-f="${f}"]`); if (el) el.value = typeof v === 'object' ? (v.id || '') : String(v); };
      put('message', c.text ?? c.message);
      put('headline', c.headline);
      put('description', c.description);
      put('link', c.link);
      put('display_link', c.display_link);
      put('url_tags', c.url_tags);
      if (c.call_to_action) { const cta = card.querySelector('[data-f="call_to_action"]'); if (cta && Array.from(cta.options).some(o => o.value === String(c.call_to_action))) cta.value = String(c.call_to_action); }
      applied += 1;
    });
    if (applied) notes.push(`已套用 ${applied} 条文案到创意`);
    else notes.push('该文案资源没有可识别的字段（text / headline / description / link）');
  }
  if (kind === 'landing' || kind === 'deeplink') {
    const url = s.url || s.href || '';
    if (url) {
      document.querySelectorAll('#cc_creatives .creative-card').forEach(card => { const link = card.querySelector('[data-f="link"]'); if (link) link.value = url; });
      notes.push(kind === 'landing' ? '已套用目标页面链接到创意' : '已套用深链到创意投放链接');
    } else notes.push('该资源没有 url 字段，未写入');
  }
  if (kind === 'tracking') {
    const tg = s.url_tags || [s.click_url, s.impression_url].filter(Boolean).join('&');
    if (tg) {
      document.querySelectorAll('#cc_creatives .creative-card').forEach(card => { const el = card.querySelector('[data-f="url_tags"]'); if (el) el.value = tg; });
      notes.push('已套用监测参数（url_tags）到创意');
    } else notes.push('监测组已引用（无可写入 Meta 的字段，仅记录选择）');
  }
  updateMetaReadiness();
  return notes;
}

function bindCreateResourceRefs() {
  const sels = Array.from(document.querySelectorAll('#view-create .res-ref-sel'));
  sels.forEach(sel => sel.addEventListener('change', () => {
    const kind = sel.dataset.resKind;
    state.createRes = state.createRes || {};
    if (!sel.value) {
      delete state.createRes[kind];
      refreshCreateResNote(`已取消引用${CREATE_RES_LABELS[kind] || kind}`);
      return;
    }
    const res = (state.createResAll || []).find(r => String(r.id) === String(sel.value) && r.kind === kind);
    if (!res) { refreshCreateResNote('资源池里找不到该资源，请刷新后重试'); return; }
    state.createRes[kind] = Number(res.id);
    const notes = applyResourceConfig(kind, res.config || {}) || [];
    refreshCreateResNote(`已引用${CREATE_RES_LABELS[kind] || kind} #${res.id} ${res.name}：` + (notes.join('，') || '已记录'));
  }));
}

function createScaleSummary() {
  const targets = getSelectedMetaAccounts();
  const accounts = Math.max(targets.length, 1);
  const series = Math.max(1, Number($('cc_series_count').value || 1) || 1);
  const adsets = Math.max(1, Number($('cc_adset_count').value || 1) || 1);
  const creatives = Math.max(1, document.querySelectorAll('#cc_creatives .creative-card').length);
  return { accounts, series, adsets, creatives, ads: accounts * series * adsets * creatives };
}

async function guardCreateSubmit(live) {
  if (!validateCreateForm()) return;
  const s = createScaleSummary();
  let quota = null;
  try { quota = await post('/api/quota/evaluate', { requested: s.ads }); }
  catch (e) { quota = { status: 'unavailable', denied: isPermError(e), reason: e.message }; }
  if (quota && quota.status === 'blocked') {
    modalError('超出数量配额', (quota.reason || '数量额度不足') + `（本次申请 ${s.ads} 个广告单元；可到「资源池 → 数量额度」调整，或减少账户/组数/创意数）`);
    return;
  }
  const quotaLine = !quota || quota.status === 'unavailable'
    ? `<b>${quota && quota.denied ? '权限缺失' : '未校验'}</b> — ${esc((quota && quota.reason) || '未配置数量额度')}（不把未知当作通过，仍可继续）`
    : `<b>通过</b> — ${(quota.checks || []).map(c => `${esc(c.scope)} 剩余 ${esc(String(c.remaining))}`).join('，')}`;
  const refVals = Object.entries(state.createRes || {});
  const refLine = refVals.length ? refVals.map(([k, id]) => `${esc(CREATE_RES_LABELS[k] || k)} #${esc(String(id))}`).join('、') : '未引用资源池资源';
  const html = `<p>请确认本次创建的规模（提交前二次确认；取消返回修改，不会修改任何远端对象）：</p>
    <ul class="confirm-list">
      <li>投放账户：<b>${s.accounts}</b> 个${getSelectedMetaAccounts().length ? '' : '（使用表单手填账户）'}</li>
      <li>系列条数 × 广告组数量 × 创意数：<b>${s.series} × ${s.adsets} × ${s.creatives}</b></li>
      <li>预计广告单元（账户 × 系列 × 组 × 创意）：<b>${s.ads}</b> 个</li>
      <li>数量配额：${quotaLine}</li>
      <li>引用资源：${refLine}</li>
      <li>执行方式：${live ? '<b>真实执行（live）</b> — 将向 Facebook Graph API 发送请求（默认 PAUSED）' : '干跑（dry-run）— 只生成计划与台账，不访问任何服务'}</li>
    </ul>
    <p class="muted">点「确定」开始创建；点 × 或遮罩取消。</p>`;
  openInfoModal('确认创建（数量预览）', html, () => submitCreate(live));
}

/* ---------- 提交 ---------- */

async function submitCreate(live) {
  if (!validateCreateForm()) return;
  const metaTargets = getSelectedMetaAccounts();
  const btn = $('cc_submit');
  btn.disabled = true;
  btn.classList.add('is-loading');
  try {
    const form = collectForm();
    // 顶部账户区只展示当前平台（Meta）的账户；勾选的每个 Meta 账户各生成一条任务
    const targets = metaTargets.length
      ? metaTargets.map(a => ({
          platform: 'facebook',
          account_id: (a.fields && a.fields.account_id) || a.primary || '',
          page_id: (a.fields && a.fields.page_id) || $('cc_page').value.trim() || '',
          name: metaTargets.length > 1 ? a.name : '',
        }))
      : [{ platform: 'facebook', account_id: form.account_id, page_id: form.page_id, name: '' }];
    await post('/api/jobs/start', { form, targets, live });
    if (live) {
      $('cc_live').checked = false;
      $('cc_live').dispatchEvent(new Event('change'));
    }
    await refreshJobs();
    modalSuccess('提示', '已添加到任务，您可继续创建广告');
  } catch (e) {
    modalError('提示', `发生未知的错误：${e.message}`);
  } finally {
    btn.disabled = false;
    btn.classList.remove('is-loading');
  }
}

async function syncFormToJson() {
  try {
    const form = collectForm();
    const res = await post('/api/form-to-task', { form });
    const doc = { defaults: { status: 'PAUSED' }, tasks: [res.task] };
    setEditorDoc(doc, { from: 'visual' });
    show('cc_template_msg', '已同步到「任务编辑」，可在可视化表单里继续调整');
    toast('已同步到任务编辑');
  } catch (e) { show('cc_template_msg', e.message, true); }
}

function bindCreateAccounts() {
  const listEl = $('createAccountList');
  if (!listEl) return;
  listEl.addEventListener('change', (e) => {
    const cb = e.target.closest('[data-acc-target]');
    if (!cb) return;
    const pid = state.createPlatform || 'facebook';
    const key = cb.dataset.accTarget || '';
    if (!key.startsWith(pid + ':')) return;
    const aid = key.slice(pid.length + 1);
    const cur = new Set(accountSelFor(pid));
    if (cb.checked) cur.add(aid); else cur.delete(aid);
    setAccountSel(pid, Array.from(cur));
    const row = cb.closest('[data-acc-row]');
    if (row) row.classList.toggle('on', cb.checked);
    if (pid === 'facebook') syncFormAccountFields(false);
    updateCreateAccountMeta();
  });
  listEl.addEventListener('click', (e) => {
    const add = e.target.closest('[data-ca-add]');
    if (add) { e.preventDefault(); openAccountModal(add.dataset.caAdd); }
  });
  if ($('createAccAdd')) $('createAccAdd').addEventListener('click', () => openAccountModal(state.createPlatform || 'facebook'));
  if ($('createAccManage')) $('createAccManage').addEventListener('click', () => switchView('platforms'));
  if ($('createAccAll')) $('createAccAll').addEventListener('click', () => {
    const pid = state.createPlatform || 'facebook';
    setAccountSel(pid, platformAccounts(pid).map(a => a.id));
    if (pid === 'facebook') syncFormAccountFields(false);
    renderCreateAccounts();
  });
  if ($('createAccNone')) $('createAccNone').addEventListener('click', () => {
    const pid = state.createPlatform || 'facebook';
    setAccountSel(pid, []);
    if (pid === 'facebook') syncFormAccountFields(true);
    renderCreateAccounts();
  });
}

function bindCreateForm() {
  bindCreateResourceRefs();
  document.querySelectorAll('input[name="cc_campaign_selection"]').forEach(el =>
    el.addEventListener('change', syncCreateConditions));
  $('cc_budget_strategy').addEventListener('change', syncCreateConditions);
  $('cc_bid_strategy').addEventListener('change', syncCreateConditions);
  $('cc_device_platforms').addEventListener('change', syncCreateConditions);
  $('cc_conversion_event').addEventListener('change', syncCreateConditions);
  $('cc_add_advertiser').addEventListener('change', (e) => {
    $('cc_advertiser_id').disabled = !e.target.checked;
    if (e.target.checked) $('cc_advertiser_id').focus();
  });

  bindCreateAccounts();

  // ---- 新增：人群包 / 细分定位 / 排期 / 优化目标联动 ----
  if ($('cc_aud_fetch_btn')) $('cc_aud_fetch_btn').addEventListener('click', fetchMetaAudiences);
  if ($('cc_interest_search_btn')) $('cc_interest_search_btn').addEventListener('click', () => searchTargeting('interests'));
  if ($('cc_behavior_search_btn')) $('cc_behavior_search_btn').addEventListener('click', () => searchTargeting('behaviors'));
  if ($('cc_budget_type')) $('cc_budget_type').addEventListener('change', syncCreateConditions);
  if ($('cc_schedule_enabled')) $('cc_schedule_enabled').addEventListener('change', syncCreateConditions);
  if ($('cc_performance_goal')) $('cc_performance_goal').addEventListener('change', () => {
    const pg = $('cc_performance_goal').value;
    if (pg === 'MAXIMIZE_VALUE') $('cc_optimization_goal').value = 'VALUE';
    else if ($('cc_optimization_goal').value === 'VALUE') $('cc_optimization_goal').value = 'OFFSITE_CONVERSIONS';
    syncCreateConditions();
  });
  if ($('cc_optimization_goal')) $('cc_optimization_goal').addEventListener('change', syncCreateConditions);
  if ($('cc_objective')) $('cc_objective').addEventListener('change', syncCreateConditions);
  ['cc_custom_aud_search', 'cc_excluded_custom_aud_search'].forEach(id => {
    if ($(id)) $(id).addEventListener('input', () => renderAudPicker(id.includes('excluded') ? 'exclude' : 'include'));
  });
  const vc = $('view-create');
  if (vc) {
    vc.addEventListener('click', (e) => {
      const audAdd = e.target.closest('[data-aud-manual]');
      if (audAdd) {
        const kind = audAdd.dataset.audManual === 'exclude' ? 'exclude' : 'include';
        const input = $(kind === 'include' ? 'cc_custom_aud_manual' : 'cc_excluded_custom_aud_manual');
        if (input && addAudienceTo(kind, input.value.trim())) input.value = '';
        return;
      }
      const audRm = e.target.closest('[data-aud-remove]');
      if (audRm) { removeAudienceFrom(audRm.dataset.audRemove, audRm.dataset.audId); return; }
      const tgtAdd = e.target.closest('[data-target-manual]');
      if (tgtAdd) {
        const kind = tgtAdd.dataset.targetManual === 'behaviors' ? 'behaviors' : 'interests';
        const input = $(targetPrefix(kind) + '_manual');
        if (input && addTargetId(kind, input.value.trim())) input.value = '';
        return;
      }
      const tgtRm = e.target.closest('[data-target-remove]');
      if (tgtRm) { removeTargetId(tgtRm.dataset.targetRemove, tgtRm.dataset.targetId); return; }
    });
    vc.addEventListener('change', (e) => {
      const aud = e.target.closest('[data-aud-pick]');
      if (aud) {
        const kind = aud.dataset.audPick === 'exclude' ? 'exclude' : 'include';
        if (aud.checked) addAudienceTo(kind, aud.dataset.audId, findAudienceRecord(aud.dataset.audId));
        else removeAudienceFrom(kind, aud.dataset.audId);
        renderAudienceUI();
        return;
      }
      const tgt = e.target.closest('[data-target-pick]');
      if (tgt) {
        const kind = tgt.dataset.targetPick === 'behaviors' ? 'behaviors' : 'interests';
        if (tgt.checked) addTargetId(kind, tgt.dataset.targetId, tgt.dataset.targetName || '');
        else removeTargetId(kind, tgt.dataset.targetId);
        renderTargetUI();
      }
    });
  }
  ['cc_custom_aud_manual', 'cc_excluded_custom_aud_manual', 'cc_interest_manual', 'cc_behavior_manual'].forEach(id => {
    const el = $(id);
    if (!el) return;
    el.addEventListener('keydown', (e) => {
      if (e.key !== 'Enter') return;
      e.preventDefault();
      const val = el.value.trim();
      let ok = false;
      if (id === 'cc_custom_aud_manual') ok = addAudienceTo('include', val);
      else if (id === 'cc_excluded_custom_aud_manual') ok = addAudienceTo('exclude', val);
      else if (id === 'cc_interest_manual') ok = addTargetId('interests', val);
      else if (id === 'cc_behavior_manual') ok = addTargetId('behaviors', val);
      if (ok) el.value = '';
    });
  });
  ['cc_interest_q', 'cc_behavior_q'].forEach(id => {
    const el = $(id);
    if (!el) return;
    el.addEventListener('keydown', (e) => {
      if (e.key === 'Enter') { e.preventDefault(); searchTargeting(id === 'cc_interest_q' ? 'interests' : 'behaviors'); }
    });
  });

  // ---- 国家多选 ----
  const countryBox = $('cc_countries_box');
  countryBox.addEventListener('click', (e) => {
    if (e.target.closest('[data-remove-country]')) {
      const code = e.target.closest('[data-remove-country]').dataset.removeCountry;
      state.selectedCountries.delete(code);
      renderCountryTags();
      renderCountryOptions($('cc_country_search').value);
      e.stopPropagation();
      return;
    }
    if (e.target.id === 'cc_countries_clear') {
      state.selectedCountries.clear();
      renderCountryTags();
      renderCountryOptions($('cc_country_search').value);
      $('cc_country_search').focus();
      e.stopPropagation();
      return;
    }
    $('cc_country_search').focus();
    openCountryDropdown();
  });
  $('cc_country_search').addEventListener('focus', openCountryDropdown);
  $('cc_country_search').addEventListener('input', (e) => {
    renderCountryOptions(e.target.value);
    $('cc_countries').hidden = false;
  });
  $('cc_country_search').addEventListener('keydown', (e) => {
    if (e.key === 'Escape') { closeCountryDropdown(); $('cc_country_search').blur(); }
    if (e.key === 'Enter') {
      e.preventDefault();
      const first = $('cc_countries').querySelector('[data-country-option]');
      if (first) {
        const code = first.dataset.countryOption;
        if (state.selectedCountries.has(code)) state.selectedCountries.delete(code); else state.selectedCountries.add(code);
        renderCountryTags();
        renderCountryOptions($('cc_country_search').value);
      }
    }
  });
  $('cc_countries').addEventListener('mousedown', (e) => e.preventDefault());
  $('cc_countries').addEventListener('click', (e) => {
    const opt = e.target.closest('[data-country-option]');
    if (!opt) return;
    const code = opt.dataset.countryOption;
    if (state.selectedCountries.has(code)) state.selectedCountries.delete(code); else state.selectedCountries.add(code);
    renderCountryTags();
    renderCountryOptions($('cc_country_search').value);
    $('cc_country_search').focus();
  });

  // ---- 语言多选（300ms 防抖） ----
  const localeBox = $('cc_locale_box');
  localeBox.addEventListener('click', (e) => {
    if (e.target.closest('[data-remove-locale]')) {
      const key = e.target.closest('[data-remove-locale]').dataset.removeLocale;
      state.selectedLocales = state.selectedLocales.filter(k => k !== key);
      renderLocaleChips();
      renderLocaleOptions();
      e.stopPropagation();
      return;
    }
    $('cc_locale_search').focus();
  });
  $('cc_locale_search').addEventListener('focus', () => {
    searchLocales($('cc_locale_search').value, true);
  });
  $('cc_locale_search').addEventListener('input', (e) => {
    clearTimeout(localeTimer);
    const value = e.target.value;
    localeTimer = setTimeout(() => searchLocales(value, true), 300);
  });
  $('cc_locale_search').addEventListener('keydown', (e) => {
    if (e.key === 'Escape') { closeLocaleDropdown(); $('cc_locale_search').blur(); }
    if (e.key === 'Enter') {
      e.preventDefault();
      const opts = state.localeOptions || [];
      const pick = opts.find(l => !state.selectedLocales.includes(String(l.key))) || opts[0];
      if (pick) toggleLocale(pick.key);
    }
  });
  $('cc_locale_results').addEventListener('mousedown', (e) => e.preventDefault());
  $('cc_locale_results').addEventListener('click', (e) => {
    const opt = e.target.closest('[data-locale-option]');
    if (!opt) return;
    toggleLocale(opt.dataset.localeOption);
    $('cc_locale_search').focus();
  });

  // ---- 投放平台多选 ----
  const platformBox = $('cc_platform_box');
  platformBox.addEventListener('click', (e) => {
    if (e.target.closest('[data-remove-platform]')) {
      const v = e.target.closest('[data-remove-platform]').dataset.removePlatform;
      state.selectedPlatforms.delete(v);
      renderPlatformTags();
      renderPlatformOptions($('cc_platform_search').value);
      if (!$('positionsModal').hidden) renderPositionModal();
      e.stopPropagation();
      return;
    }
    $('cc_platform_search').focus();
    openPlatformDropdown();
  });
  $('cc_platform_search').addEventListener('focus', openPlatformDropdown);
  $('cc_platform_search').addEventListener('input', (e) => {
    renderPlatformOptions(e.target.value);
    $('cc_platform_options').hidden = false;
  });
  $('cc_platform_search').addEventListener('keydown', (e) => {
    if (e.key === 'Escape') { closePlatformDropdown(); $('cc_platform_search').blur(); }
    if (e.key === 'Enter') {
      e.preventDefault();
      const first = $('cc_platform_options').querySelector('[data-platform-option]');
      if (first) {
        togglePlatform(first.dataset.platformOption);
        if (!$('positionsModal').hidden) renderPositionModal();
      }
    }
  });
  $('cc_platform_options').addEventListener('mousedown', (e) => e.preventDefault());
  $('cc_platform_options').addEventListener('click', (e) => {
    const opt = e.target.closest('[data-platform-option]');
    if (!opt) return;
    togglePlatform(opt.dataset.platformOption);
    if (!$('positionsModal').hidden) renderPositionModal();
    $('cc_platform_search').focus();
  });

  // ---- 全局点击关闭下拉 ----
  document.addEventListener('click', (e) => {
    if (!e.target.closest('#cc_country_ms')) closeCountryDropdown();
    if (!e.target.closest('#cc_locale_ms')) { $('cc_locale_results').hidden = true; $('cc_locale_search').value = ''; $('cc_locale_search').placeholder = state.selectedLocales.length ? '' : '搜索语言'; }
    if (!e.target.closest('#cc_platform_ms')) closePlatformDropdown();
    if (!e.target.closest('.cselect')) closeCTypeMenus();
  });
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
      closeCountryDropdown();
      $('cc_locale_results').hidden = true;
      $('cc_platform_options').hidden = true;
      closeCTypeMenus();
      if (!$('positionsModal').hidden) $('positionsModal').hidden = true;
    }
  });

  // ---- 帖子编号弹窗 ----
  $('postIdOk').addEventListener('click', confirmPostModal);
  $('postIdCancel').addEventListener('click', cancelPostModal);
  $('postIdClose').addEventListener('click', cancelPostModal);
  $('postIdModal').addEventListener('click', (e) => { if (e.target.id === 'postIdModal') cancelPostModal(); });
  $('postIdInput').addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); confirmPostModal(); } });

  // ---- 版位弹窗 ----
  $('cc_positions_btn').addEventListener('click', openPositionsModal);
  $('positionsClose').addEventListener('click', () => { $('positionsModal').hidden = true; });
  $('positionsModal').addEventListener('click', (e) => { if (e.target.id === 'positionsModal') $('positionsModal').hidden = true; });
  $('positionsBody').addEventListener('change', (e) => {
    const box = e.target.closest('[data-pos-platform]');
    if (!box) return;
    const platform = box.dataset.posPlatform;
    const set = new Set((state.posDraft || {})[platform] || []);
    if (box.checked) set.delete(box.value); else set.add(box.value);
    if (set.size) state.posDraft[platform] = Array.from(set); else delete state.posDraft[platform];
    const c = positionCounts(state.posDraft);
    $('positionsCount').textContent = `已选 ${c.selected}（排除 ${c.excluded}）`;
  });
  $('positionsAll').addEventListener('click', () => {
    state.posDraft = {};
    renderPositionModal();
  });
  $('positionsDone').addEventListener('click', () => {
    state.positionsExcluded = cloneExcluded(state.posDraft);
    updatePositionsSummary();
    $('positionsModal').hidden = true;
  });

  // ---- 创意与提交 ----
  $('cc_add_creative').addEventListener('click', () => {
    const err = $('cc_add_creative').nextElementSibling;
    if (err && err.classList.contains('field-error')) err.remove();
    $('cc_add_creative').classList.remove('invalid');
    addCreativeCard({});
  });
  $('cc_submit').addEventListener('click', () => guardCreateSubmit($('cc_live').checked));
  $('cc_live').addEventListener('change', (e) => {
    $('cc_hint').textContent = e.target.checked
      ? '真实执行：将向 Graph API 发送请求，提交前会二次确认'
      : '默认干跑：只生成计划与台账，不访问任何服务';
  });
  $('cc_to_json').addEventListener('click', syncFormToJson);

  syncCreateConditions();
}

/* ============================ jobs ============================ */

async function refreshJobs() {
  if (state.jobsPollBusy) return;
  state.jobsPollBusy = true;
  try {
    const data = await api('/api/jobs');
    state.jobs = data.jobs || [];
    state.runningJobs = state.jobs.filter(j => ['waiting', 'publishing'].includes(j.status)).length;
    const key = JSON.stringify(state.jobs);
    if (key !== state.lastRenderedJobs) {
      state.lastRenderedJobs = key;
      renderJobs();
    }
  } catch (e) { /* 轮询失败静默 */ }
  finally { state.jobsPollBusy = false; }
}

function renderJobsStats() {
  const host = $('jobsStats');
  if (!host) return;
  const jobs = state.jobs || [];
  if (!jobs.length) { host.hidden = true; host.innerHTML = ''; return; }
  const month = localDate(new Date()).slice(0, 7);
  let monthCount = 0, running = 0, ok = 0, bad = 0, cancelled = 0;
  jobs.forEach(j => {
    if (String(j.created_at || '').slice(0, 7) === month) monthCount += 1;
    if (j.status === 'waiting' || j.status === 'publishing') running += 1;
    else if (j.status === 'success') ok += 1;
    else if (j.status === 'failed') bad += 1;
    else if (j.status === 'cancelled') cancelled += 1;
  });
  host.hidden = false;
  host.innerHTML =
    '<span class="stat-pill"><b>' + esc(monthCount) + '</b><i>本月创建</i></span>' +
    '<span class="stat-pill warn"><b>' + esc(running) + '</b><i>运行中</i></span>' +
    '<span class="stat-pill ok"><b>' + esc(ok) + '</b><i>成功</i></span>' +
    '<span class="stat-pill bad"><b>' + esc(bad) + '</b><i>失败</i></span>' +
    '<span class="stat-pill muted"><b>' + esc(cancelled) + '</b><i>已取消</i></span>';
}

function renderJobs() {
  const body = $('jobsBody');
  if (!body) return;
  renderJobsStats();
  if (!state.jobs.length) {
    body.innerHTML = '<tr><td colspan="6" class="muted" style="text-align:center">暂无数据</td></tr>';
    return;
  }
  body.innerHTML = state.jobs.map(j => {
    const pct = Math.max(0, Math.min(100, Math.round(Number(j.progress || 0))));
    const cls = j.status === 'failed' || j.status === 'cancelled' ? 'failed' : (j.status === 'success' ? 'success' : '');
    const statusCls = STATUS_TAG[j.status] || 'waiting';
    const statusText = STATUS_TEXT[j.status] || j.status;
    return `<tr data-job-id="${j.id}">
      <td class="muted">${esc(j.created_at || '-')}</td>
      <td><span class="task-name" title="${esc(j.name || '')}">${esc(j.name || '-')}</span></td>
      <td><span class="task-status ${statusCls}">${esc(statusText)}</span></td>
      <td><div class="task-progress ${cls}"><div class="bar"><span style="width:${pct}%"></span></div><span class="pct">${pct}%</span></div></td>
      <td><span class="task-counts"><span class="ok">${j.success ?? 0}</span> / <span class="bad">${j.failed ?? 0}</span> / <span>${j.total ?? 0}</span></span></td>
      <td class="muted">${esc(j.finished_at || '-')}</td>
    </tr>`;
  }).join('');
}

function renderJobErrors(page) {
  const wrap = $('jobErrorsWrap');
  if (!wrap) return;
  const all = state.jobErrors || [];
  const pageSize = 5;
  const pages = Math.max(1, Math.ceil(all.length / pageSize));
  const cur = Math.max(1, Math.min(pages, page));
  const slice = all.slice((cur - 1) * pageSize, cur * pageSize);
  const rows = slice.map((err, i) =>
    `<tr><td style="width:64px">${(cur - 1) * pageSize + i + 1}</td><td>${esc(err)}</td></tr>`).join('');
  let pager = '';
  if (pages > 1) {
    pager = `<div class="err-pager"><button type="button" class="btn ghost tiny" data-err-page="${cur - 1}" ${cur <= 1 ? 'disabled' : ''}>上一页</button>` +
      `<span>${cur} / ${pages}</span>` +
      `<button type="button" class="btn ghost tiny" data-err-page="${cur + 1}" ${cur >= pages ? 'disabled' : ''}>下一页</button></div>`;
  }
  wrap.innerHTML = `<table class="err-table"><thead><tr><th>序号</th><th>错误</th></tr></thead><tbody>${rows}</tbody></table>${pager}`;
  wrap.querySelectorAll('[data-err-page]').forEach(btn => btn.addEventListener('click', () => {
    if (!btn.disabled) renderJobErrors(Number(btn.dataset.errPage));
  }));
}

async function openJobInfo(id) {
  let job;
  try { job = await api('/api/jobs/' + id); }
  catch (e) { modalError('错误', e.message); return; }
  const errors = [];
  (job.results || []).forEach(r => (r.failures || []).forEach(f => errors.push(`广告单元 ${f.unit}：${f.error}`)));
  let html = '';
  if (job.remark) html += `<p>${esc(job.remark)}</p>`;
  if (errors.length) html += '<div id="jobErrorsWrap"></div>';
  if (!html) html = '<p class="muted">暂无详细信息</p>';
  state.jobErrors = errors;
  openInfoModal('详细信息', html);
  if (errors.length) renderJobErrors(1);
}

async function refreshMe() {
  try {
    const [me, pf, jobsData] = await Promise.all([
      api('/api/me'),
      api('/api/platforms'),
      api('/api/jobs').catch(() => ({ jobs: [] })),
    ]);
    state.me = me;
    state.platforms = pf.platforms || [];
    state.platformSummary = pf.summary || me.platforms || null;
    state.jobs = jobsData.jobs || [];
    state.lastRenderedJobs = JSON.stringify(state.jobs);
    renderJobs();
    renderMe(me);
  } catch (e) {
    if ($('mePlatSummary')) $('mePlatSummary').textContent = '读取失败：' + e.message;
  }
}

function startJobsPolling() {
  if (state.jobsTimer) clearInterval(state.jobsTimer);
  // 原程序任务页每 100ms 刷新；这里在任务页可见或有任务运行时同样保持 100ms
  state.jobsTimer = setInterval(() => {
    if (state.currentView === 'jobs' || state.runningJobs > 0) refreshJobs();
  }, 100);
}

function bindJobs() {
  $('jobsClearBtn').addEventListener('click', async () => {
    try {
      await post('/api/jobs/clear', {});
      await refreshJobs();
    } catch (e) { modalError('错误', e.message); }
  });
  $('jobsBody').addEventListener('click', (e) => {
    const tr = e.target.closest('tr[data-job-id]');
    if (tr) openJobInfo(Number(tr.dataset.jobId));
  });
}

/* ============================ preview / run / runs ============================ */

function currentDocument() {
  try { return JSON.parse($('taskEditor').value); }
  catch (e) { throw new Error('任务 JSON 格式错误：' + e.message); }
}

/* ---- visual execution plan (replaces raw JSON dump) ---- */

const PLAN_MAX_GROUPS = 20;
const STATUS_CN = { PAUSED: '暂停', ACTIVE: '投放中', ARCHIVED: '已归档', DELETED: '已删除' };

function metaLabel(key, value) {
  const list = state.meta?.[key] || [];
  const hit = list.find(x => String(x.value ?? '') === String(value));
  return hit && hit.label ? hit.label : String(value ?? '');
}
function fmtBudget(cents) {
  const n = Number(cents);
  return Number.isFinite(n) ? (n / 100).toFixed(2) : '';
}
function hostOf(url) {
  try { return new URL(String(url)).hostname.replace(/^www\./, ''); } catch { return String(url || ''); }
}
function fileNameOf(p) { return String(p || '').split(/[\\/]/).pop() || ''; }
function errText(v) {
  if (!v) return '';
  if (typeof v === 'string') return v;
  try { return JSON.stringify(v); } catch { return String(v); }
}
function statusTagOf(status) {
  if (!status) return '';
  const s = String(status).toUpperCase();
  return `<span class="plan-st ${s === 'ACTIVE' ? 'live' : 'draft'}">${esc(STATUS_CN[s] || status)}</span>`;
}

function targetingBits(t) {
  if (!t || typeof t !== 'object') return [];
  const bits = [];
  const geo = t.geo_locations || {};
  const countries = Array.isArray(geo.countries) ? geo.countries : [];
  if (countries.length) {
    bits.push(countries.length > 6
      ? `国家/地区 ${countries.slice(0, 6).join('、')} 等 ${countries.length} 个`
      : `国家/地区 ${countries.join('、')}`);
  }
  if (geo.regions?.length) bits.push(`地区 ${geo.regions.length} 个`);
  if (geo.cities?.length) bits.push(`城市 ${geo.cities.length} 个`);
  if (geo.custom_locations?.length) bits.push(`自定义位置 ${geo.custom_locations.length} 个`);
  if (t.age_min != null || t.age_max != null) bits.push(`年龄 ${t.age_min ?? 18}-${t.age_max ?? 65} 岁`);
  if (Array.isArray(t.genders) && t.genders.length) bits.push('性别 ' + t.genders.map(g => ({ 1: '男', 2: '女' }[g] || '不限')).join('/'));
  const pub = Array.isArray(t.publisher_platforms) ? t.publisher_platforms : [];
  if (pub.length) bits.push('平台 ' + pub.map(p => metaLabel('publisher_platforms', p)).join(' / '));
  const dev = Array.isArray(t.device_platforms) ? t.device_platforms : [];
  if (dev.length) bits.push('设备 ' + dev.map(d => ({ mobile: '移动', desktop: '桌面' }[d] || d)).join(' / '));
  const os = Array.isArray(t.user_os) ? t.user_os : [];
  if (os.length) bits.push('系统 ' + os.join(' / '));
  const loc = Array.isArray(t.locales) ? t.locales : [];
  if (loc.length) bits.push(`语言 ${loc.length} 种`);
  const pos = t.positions;
  if (pos && typeof pos === 'object') {
    const n = Object.values(pos).reduce((a, arr) => a + (Array.isArray(arr) ? arr.length : 0), 0);
    if (n) bits.push(`版位 ${n} 个`);
  }
  if (t.excluded_positions && Object.values(t.excluded_positions).some(a => Array.isArray(a) && a.length)) bits.push('含排除版位');
  if (Array.isArray(t.custom_audiences) && t.custom_audiences.length) bits.push(`自定受众 ${t.custom_audiences.length} 个`);
  if (Array.isArray(t.excluded_custom_audiences) && t.excluded_custom_audiences.length) bits.push(`排除受众 ${t.excluded_custom_audiences.length} 个`);
  return bits;
}

function adsetMetaBits(a) {
  const bits = [];
  if (a.daily_budget != null) bits.push(`日预算 ${fmtBudget(a.daily_budget)}`);
  if (a.lifetime_budget != null) bits.push(`总预算 ${fmtBudget(a.lifetime_budget)}`);
  if (a.daily_spend_cap != null) bits.push(`日花费上限 ${fmtBudget(a.daily_spend_cap)}`);
  if (a.optimization_goal) bits.push(`优化目标 ${metaLabel('optimization_goals', a.optimization_goal)}`);
  if (a.billing_event) bits.push(`计费 ${metaLabel('billing_events', a.billing_event)}`);
  if (a.bid_strategy) bits.push(`竞价 ${metaLabel('bid_strategies', a.bid_strategy)}`);
  if (a.bid_amount != null) bits.push(`出价 ${fmtBudget(a.bid_amount)}`);
  if (Array.isArray(a.pacing_type) && a.pacing_type.length) bits.push(`节奏 ${a.pacing_type.map(p => metaLabel('pacing_types', p)).join('/')}`);
  if (a.start_time) bits.push(`开始 ${a.start_time}`);
  if (a.end_time) bits.push(`结束 ${a.end_time}`);
  const po = a.promoted_object;
  if (po && typeof po === 'object') {
    const ev = po.custom_event_type || po.custom_event_str || '未指定';
    bits.push(`转化事件 ${ev}${po.pixel_id ? ' · 像素 ' + po.pixel_id : ''}`);
  }
  return bits;
}

function assetInfo(u) {
  const a = u.asset || {};
  const story = u.creative?.object_story_spec || {};
  const kindRaw = a.type || (story.video_data ? 'video' : (story.link_data ? 'image' : ''));
  const kind = ['image', 'video', 'post'].includes(kindRaw) ? kindRaw : 'other';
  const label = { image: '图片', video: '视频', post: '帖子', other: '素材' }[kind];
  const ref = a.image_hash || a.video_id || a.object_story_id || (a.path ? fileNameOf(a.path) : '');
  return { kind, label, ref: String(ref || '') };
}

function previewAdRow(u) {
  const ad = u.ad || {}, cr = u.creative || {};
  const story = cr.object_story_spec || {};
  const data = story.link_data || story.video_data || {};
  const asset = assetInfo(u);
  const msg = String(data.message || data.title || '');
  const link = data.link || '';
  const cta = data.call_to_action?.type || '';
  const sub = [cr.name || cr.object_story_id || ''];
  if (asset.ref) sub.push(`${asset.label} ${asset.ref}`);
  if (cr.url_tags) sub.push('含 URL 参数');
  const shortMsg = msg.length > 80 ? msg.slice(0, 80) + '…' : msg;
  return `<div class="plan-ad">
    <span class="plan-asset ${asset.kind}">${esc(asset.label)}</span>
    <div class="plan-ad-body">
      <b>${esc(ad.name || cr.name || '广告')}</b>
      <span class="plan-ad-sub">${sub.filter(Boolean).map(esc).join(' · ')}</span>
      ${(msg || link) ? `<span class="plan-ad-copy">${shortMsg ? '“' + esc(shortMsg) + '”' : ''}${link ? ` <em>${esc(hostOf(link))}</em>` : ''}</span>` : ''}
    </div>
    ${cta ? `<span class="plan-cta">${esc(metaLabel('call_to_actions', cta))}</span>` : ''}
  </div>`;
}

function previewTaskCard(t, idx) {
  const c = t.campaign;
  const units = t.units || [];
  const groups = new Map();
  units.forEach(u => {
    const a = u.adset || {};
    const key = a.name || ('adset-' + (groups.size + 1));
    if (!groups.has(key)) groups.set(key, { adset: a, units: [] });
    groups.get(key).units.push(u);
  });
  const all = Array.from(groups.values());
  const shown = all.slice(0, PLAN_MAX_GROUPS);
  const hidden = all.length - shown.length;
  const tags = [];
  if (c) {
    if (c.objective) tags.push(`<span class="plan-chip obj">${esc(metaLabel('objectives', c.objective))}</span>`);
    if (c.status) tags.push(statusTagOf(c.status));
    if (c.daily_budget != null) tags.push(`<span class="plan-chip">系列日预算 ${fmtBudget(c.daily_budget)}</span>`);
  } else {
    tags.push('<span class="plan-chip">沿用现有系列</span>');
  }
  tags.push(`<span class="plan-chip">${groups.size} 个广告组 · ${units.length} 个广告</span>`);
  const sub = [c && c.name && c.name !== t.task ? '系列 ' + c.name : '', t.account_id ? '账户 ' + t.account_id : ''].filter(Boolean).join(' · ');
  const body = shown.map(g => {
    const a = g.adset || {};
    const meta = adsetMetaBits(a);
    const tgt = targetingBits(a.targeting);
    return `<div class="plan-adset">
      <div class="plan-adset-head">
        <span class="plan-node-tag">广告组</span>
        <b>${esc(a.name || '广告组')}</b>
        ${statusTagOf(a.status)}
      </div>
      ${meta.length ? `<div class="plan-meta">${meta.map(x => `<span class="plan-kv">${esc(x)}</span>`).join('')}</div>` : ''}
      ${tgt.length ? `<div class="plan-target"><span class="plan-target-k">定向</span>${tgt.map(x => `<span class="plan-kv">${esc(x)}</span>`).join('')}</div>` : ''}
      <div class="plan-ads">${g.units.map(previewAdRow).join('')}</div>
    </div>`;
  }).join('');
  return `<article class="plan-task">
    <div class="plan-task-head">
      <span class="plan-idx">${idx + 1}</span>
      <div class="plan-title"><b>${esc(t.task || c?.name || '未命名任务')}</b>${sub ? `<span class="plan-sub">${esc(sub)}</span>` : ''}</div>
      <div class="plan-tags">${tags.join('')}</div>
    </div>
    <div class="plan-body">${body}${hidden > 0 ? `<div class="plan-more">另有 ${hidden} 个广告组未展开，完整内容见下方原始 JSON。</div>` : ''}</div>
  </article>`;
}

function renderPlanPreview(d) {
  const tasks = d.tasks || [];
  const warns = d.warnings || [];
  const warnHtml = warns.length
    ? `<div class="plan-alert amber"><b>预检提醒（${warns.length}）</b><ul>${warns.map(w => `<li>${esc(w)}</li>`).join('')}</ul></div>`
    : '';
  $('runOutput').innerHTML = `${warnHtml}${tasks.map(previewTaskCard).join('')}`;
  setRunRaw(d);
}

function runUnitRow(u) {
  const bits = [];
  if (u.adset_id) bits.push(`广告组 <code class="plan-id">${esc(u.adset_id)}</code>`);
  if (u.creative_id) bits.push(`创意 <code class="plan-id">${esc(u.creative_id)}</code>`);
  if (u.ad_id) bits.push(`广告 <code class="plan-id">${esc(u.ad_id)}</code>`);
  return `<div class="plan-ad">
    <span class="plan-asset ok">成功</span>
    <div class="plan-ad-body">
      <b>广告单元 #${esc(u.unit ?? '-')}</b>
      <span class="plan-ad-sub">${bits.join(' · ')}</span>
    </div>
  </div>`;
}

function runTaskCard(r, idx) {
  if (r.error) {
    return `<article class="plan-task failed">
      <div class="plan-task-head">
        <span class="plan-idx">${idx + 1}</span>
        <div class="plan-title"><b>${esc(r.task || '未知任务')}</b></div>
        <div class="plan-tags"><span class="env-tag warn">失败</span></div>
      </div>
      <div class="plan-body"><div class="plan-alert danger"><b>任务执行失败</b><span>${esc(errText(r.error))}</span></div></div>
    </article>`;
  }
  const units = r.units || [];
  const failures = r.failures || [];
  const skipped = r.skipped || [];
  const groups = new Map();
  units.forEach(u => {
    const k = u.adset_index ?? 0;
    if (!groups.has(k)) groups.set(k, { adsetId: u.adset_id || '', units: [] });
    groups.get(k).units.push(u);
  });
  const failByAdset = new Map();
  const failUnits = [];
  failures.forEach(f => {
    if (f.unit != null) failUnits.push(f);
    else failByAdset.set(f.adset_index ?? 0, f);
  });
  const tags = [`<span class="plan-chip">${groups.size} 个广告组</span>`, `<span class="plan-chip ok">成功 ${units.length}</span>`];
  if (failures.length) tags.push(`<span class="plan-chip bad">失败 ${failures.length}</span>`);
  if (skipped.length) tags.push(`<span class="plan-chip amber">跳过 ${skipped.length}</span>`);
  const sub = r.campaign_id ? '系列 ID ' + r.campaign_id : '未创建系列';
  const groupHtml = Array.from(groups.entries()).map(([k, g]) => {
    const f = failByAdset.get(k);
    return `<div class="plan-adset">
      <div class="plan-adset-head">
        <span class="plan-node-tag">广告组</span>
        <b>广告组 #${esc(k)}</b>
        ${g.adsetId ? `<code class="plan-id">${esc(g.adsetId)}</code>` : ''}
      </div>
      ${f ? `<div class="plan-alert danger"><b>广告组创建失败</b><span>${esc(errText(f.error))}</span></div>` : ''}
      ${g.units.length ? `<div class="plan-ads">${g.units.map(runUnitRow).join('')}</div>` : ''}
    </div>`;
  }).join('');
  const otherFail = Array.from(failByAdset.entries()).filter(([k]) => !groups.has(k))
    .map(([k, f]) => `<div class="plan-alert danger"><b>广告组 #${esc(k)} 创建失败</b><span>${esc(errText(f.error))}</span></div>`).join('');
  const failHtml = failUnits.map(f => `<div class="plan-alert danger"><b>单元 #${esc(f.unit)} 失败</b><span>${esc(errText(f.error))}</span></div>`).join('');
  const skipHtml = skipped.length
    ? `<div class="plan-alert amber"><b>已跳过单元</b><span>${skipped.map(n => '#' + esc(n)).join('、')}（任务取消前未执行）</span></div>`
    : '';
  const empty = (!groupHtml && !otherFail && !failHtml && !skipHtml)
    ? '<div class="plan-more">该任务没有产生任何广告单元。</div>' : '';
  return `<article class="plan-task${failures.length ? ' has-fail' : ''}">
    <div class="plan-task-head">
      <span class="plan-idx">${idx + 1}</span>
      <div class="plan-title"><b>${esc(r.task || '未命名任务')}</b><span class="plan-sub">${esc(sub)}</span></div>
      <div class="plan-tags">${tags.join('')}</div>
    </div>
    <div class="plan-body">${otherFail}${groupHtml}${failHtml}${skipHtml}${empty}</div>
  </article>`;
}

function renderRunResult(d) {
  const results = d.results || [];
  const failedSteps = d.failed_steps || [];
  const live = d.mode === 'live';
  const okUnits = results.reduce((n, r) => n + ((r.units && r.units.length) || 0), 0);
  const failCount = results.reduce((n, r) => n + ((r.failures && r.failures.length) || 0) + (r.error ? 1 : 0), 0);
  const skipped = results.reduce((n, r) => n + ((r.skipped && r.skipped.length) || 0), 0);
  const bad = failCount > 0 || failedSteps.length > 0;
  const tone = bad ? 'danger' : (live ? 'live' : 'ok');
  const reqCount = d.request_count ?? 0;
  const facts = [
    `<span class="run-fact">成功单元 <b>${okUnits}</b></span>`,
    failCount ? `<span class="run-fact bad">失败 <b>${failCount}</b></span>` : '',
    skipped ? `<span class="run-fact amber">跳过 <b>${skipped}</b></span>` : '',
    live
      ? `<span class="run-fact">请求数 <b>${reqCount}</b></span>`
      : `<span class="run-fact">计划调用 <b>${reqCount}</b> · 未发送</span>`,
    d.ledger ? `<span class="run-fact mono">台账 ${esc(d.ledger)}</span>` : '',
  ].join('');
  const banner = `<div class="run-banner ${tone}">
    <span class="run-banner-ico">${svgIcon(bad ? HERO_ICON.alert : HERO_ICON.check, 22, 2.2)}</span>
    <div class="run-banner-main">
      <b>${bad ? (live ? '真实执行完成，但有步骤失败' : '干跑完成，但有步骤失败') : (live ? '真实执行完成' : '干跑完成')}</b>
      <span>${live ? '已按计划向 Meta 发送请求，新建对象默认处于暂停状态。' : '未发送任何真实请求，仅生成计划并写入台账。'}</span>
    </div>
    <div class="run-banner-facts">${facts}</div>
  </div>`;
  const sorted = results.slice().sort((a, b) => String(a.task || '').localeCompare(String(b.task || '')));
  const cards = sorted.map(runTaskCard).join('');
  const failedHtml = failedSteps.length
    ? `<div class="plan-alert danger"><b>失败步骤（${failedSteps.length}）</b><ul>${failedSteps.map(s =>
        `<li><code>${esc(s.step || '')}</code>：${esc(errText(s.error) || errText(s.response?.error?.message) || '未知错误')}</li>`).join('')}</ul></div>`
    : '';
  $('runOutput').innerHTML = `${banner}${failedHtml}${cards}`;
  setRunRaw(d);
}

function setRunRaw(d) {
  $('runRawJson').textContent = JSON.stringify(d, null, 2);
  $('runRawWrap').hidden = false;
  $('runRawWrap').open = false;
}

function renderRunError(title, msg) {
  $('runOutput').innerHTML = `<div class="plan-alert danger"><b>${esc(title)}</b><span>${esc(msg || '')}</span></div>`;
  $('runRawWrap').hidden = true;
}

function setRunBusy(text) {
  $('runOutput').innerHTML = `<div class="plan-loading"><span class="plan-spinner" aria-hidden="true"></span><span>${esc(text)}</span></div>`;
  $('runRawWrap').hidden = true;
}

function renderSummary(data, kind) {
  const pills = [];
  if (kind === 'preview') {
    const s = data.summary || {};
    pills.push(['任务 ' + (s.tasks ?? 0), '']);
    pills.push(['广告单元 ' + (s.units ?? 0), '']);
    pills.push(['预览 · 尚未发送请求', 'gray']);
    const w = (data.warnings || []).length;
    if (w) pills.push([`预检提醒 ${w}`, 'amber']);
  } else {
    const results = data.results || [];
    const ok = results.reduce((n, r) => n + ((r.units && r.units.length) || 0), 0);
    const fail = results.reduce((n, r) => n + ((r.failures && r.failures.length) || 0) + (r.error ? 1 : 0), 0);
    const skip = results.reduce((n, r) => n + ((r.skipped && r.skipped.length) || 0), 0);
    const live = data.mode === 'live';
    pills.push(['任务 ' + results.length, '']);
    pills.push(['成功单元 ' + ok, ok ? 'ok' : '']);
    if (fail) pills.push(['失败 ' + fail, 'warn']);
    if (skip) pills.push(['跳过 ' + skip, 'amber']);
    pills.push([live ? '真实执行' : '干跑 DRY-RUN', live ? 'amber' : 'gray']);
    pills.push(live
      ? ['请求数 ' + (data.request_count ?? 0), '']
      : ['计划调用 ' + (data.request_count ?? 0) + '（未发送）', 'gray']);
    if (data.ledger) pills.push(['台账 ' + data.ledger, 'gray']);
  }
  $('runSummary').innerHTML = pills.map(([t, tone]) =>
    `<span class="pill${tone ? ' ' + tone : ''}">${esc(t)}</span>`).join('');
}

async function doPreview() {
  const out = $('runOutput');
  if (out.dataset.busy === '1') return;
  out.dataset.busy = '1';
  $('runHint').textContent = '正在根据任务文档生成计划（不访问任何服务）…';
  setRunBusy('正在生成执行计划…');
  try {
    const d = await post('/api/preview', { document: currentDocument() });
    renderPlanPreview(d);
    renderSummary(d, 'preview');
    out.dataset.filled = '1';
    const w = (d.warnings || []).length;
    $('runHint').textContent = w
      ? `预览已生成，有 ${w} 条预检提醒，请先确认。尚未发送任何请求。`
      : '预览已生成：尚未发送任何请求，确认无误后可干跑或真实执行。';
  } catch (e) {
    out.dataset.filled = '0';
    renderRunError('预览失败', e.message);
    $('runSummary').innerHTML = '';
    $('runHint').textContent = '预览失败：请检查任务文档 JSON 或服务状态。';
  } finally {
    out.dataset.busy = '0';
  }
}

async function doRun(live) {
  if (live && !confirm('这会真的向 Facebook Graph API 发送请求并创建广告对象（默认 PAUSED）。确认继续？')) return;
  const out = $('runOutput');
  if (out.dataset.busy === '1') return;
  out.dataset.busy = '1';
  $('runHint').textContent = live ? '真实执行中：请核对返回的 ID 与台账。' : '干跑中：只生成计划与台账，不访问任何服务。';
  setRunBusy(live ? '正在发送真实请求，请稍候…' : '正在干跑，仅生成计划与台账…');
  try {
    const d = await post('/api/run', { document: currentDocument(), live });
    renderRunResult(d);
    renderSummary(d, 'run');
    out.dataset.filled = '1';
    $('runHint').textContent = d.mode === 'live'
      ? '真实执行完成，台账：' + (d.ledger || '-')
      : '干跑完成，台账：' + (d.ledger || '-');
  } catch (e) {
    out.dataset.filled = '0';
    renderRunError('执行失败', e.message);
    $('runSummary').innerHTML = '';
    $('runHint').textContent = '执行失败，未产生有效结果。';
  } finally {
    out.dataset.busy = '0';
  }
}

function autoPreviewRun() {
  const out = $('runOutput');
  if (!out || out.dataset.filled === '1' || out.dataset.busy === '1') return;
  doPreview();
}

/* ---- runs · visual ledger browser ---- */

const RUN_ACTION_CN = {
  campaign: '创建广告系列', adset: '创建广告组', upload: '上传素材', image: '上传图片',
  video: '上传视频', creative: '创建创意', ad: '创建广告', video_status: '查询视频状态',
  preview: '获取广告预览', thumbnail: '获取素材缩略图', validate: '校验配置',
  replace: '替换素材', update: '更新对象', delete: '删除对象',
};
const RUN_ICON = {
  check: '<path d="M5 12.5l4.2 4.2L19 7.5"/>',
  cross: '<path d="M7 7l10 10M17 7L7 17"/>',
  play: '<path d="M8 5.5l10 6.5-10 6.5V5.5z"/>',
  flag: '<path d="M6 4v16M6 5h10l-2 3.5L16 12H6"/>',
};

function pad2(n) { return String(n).padStart(2, '0'); }
function asDate(v) {
  if (!v) return null;
  const d = new Date(v);
  return Number.isNaN(d.getTime()) ? null : d;
}
function runNameTime(name) {
  const m = String(name || '').match(/run_(\d{4})(\d{2})(\d{2})_(\d{2})(\d{2})(\d{2})/);
  if (!m) return null;
  return new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]), Number(m[4]), Number(m[5]), Number(m[6]));
}
function fmtDateTime(v) {
  const d = v instanceof Date ? v : asDate(v);
  if (!d) return '时间未知';
  return `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())} ${pad2(d.getHours())}:${pad2(d.getMinutes())}:${pad2(d.getSeconds())}`;
}
function fmtClock(v) {
  const d = asDate(v);
  return d ? `${pad2(d.getHours())}:${pad2(d.getMinutes())}:${pad2(d.getSeconds())}` : '';
}
function fmtRel(v) {
  const d = v instanceof Date ? v : asDate(v);
  if (!d) return '';
  const diff = Date.now() - d.getTime();
  if (diff < 60000) return '刚刚';
  const min = Math.floor(diff / 60000);
  if (min < 60) return `${min} 分钟前`;
  const hr = Math.floor(min / 60);
  if (hr < 24) return `${hr} 小时前`;
  const day = Math.floor(hr / 24);
  if (day === 1) return '昨天';
  if (day < 30) return `${day} 天前`;
  return `${pad2(d.getMonth() + 1)}-${pad2(d.getDate())}`;
}
function runStartDate(r) { return asDate(r && r.started_at) || runNameTime(r && r.name); }
function runDurationText(r, records) {
  let a = asDate(r && r.started_at), b = asDate(r && r.ended_at);
  if ((!a || !b) && Array.isArray(records) && records.length) {
    a = a || asDate(records[0].at);
    b = b || asDate(records[records.length - 1].at);
  }
  if (!a || !b) return '';
  const ms = Math.max(0, b.getTime() - a.getTime());
  if (ms < 1000) return ms < 20 ? '不到 1 秒' : `${ms} 毫秒`;
  if (ms < 60000) return `${(ms / 1000).toFixed(1)} 秒`;
  return `${Math.floor(ms / 60000)} 分 ${Math.round((ms % 60000) / 1000)} 秒`;
}
function cutText(s, n) {
  const t = String(s == null ? '' : s);
  return t.length > n ? t.slice(0, Math.max(1, n - 1)) + '…' : t;
}
function runStatusOf(r) {
  return (r && (r.status === 'failed' || Number(r.failed || 0) > 0)) ? 'failed' : 'ok';
}
function runsVisible() {
  const list = state.runs || [];
  const f = state.runFilter || 'all';
  const kw = (state.runSearch || '').trim().toLowerCase();
  return list.filter(r => {
    const failed = runStatusOf(r) === 'failed';
    if (f === 'failed' && !failed) return false;
    if (f === 'live' && !r.live) return false;
    if (f === 'dry' && r.live) return false;
    if (!kw) return true;
    const hay = [r.name, r.started_at, ...(r.task_names || []), r.live ? '真实执行 live' : '干跑 dry-run'].join(' ').toLowerCase();
    return hay.includes(kw);
  });
}

function syncRunFilters() {
  const seg = $('runsFilter');
  if (!seg) return;
  seg.querySelectorAll('button').forEach(b => b.classList.toggle('active', b.dataset.runsFilter === (state.runFilter || 'all')));
}

function renderRunsHero() {
  const list = state.runs || [];
  const pill = $('runsHeroPills'), title = $('runsHeroTitle');
  if (!title || !pill) return;
  if (!list.length) {
    title.textContent = '运行台账';
    pill.innerHTML = '<span class="env-pill">暂无记录</span>';
    return;
  }
  const liveN = list.filter(r => r.live).length;
  const dryN = list.length - liveN;
  const failN = list.filter(r => runStatusOf(r) === 'failed').length;
  const latest = list.reduce((best, r) => {
    const d = runStartDate(r);
    if (!d) return best;
    return (!best || d > best) ? d : best;
  }, null);
  title.textContent = `台账共 ${list.length} 份`;
  pill.innerHTML = [
    `<span class="env-pill">干跑 ${dryN}</span>`,
    liveN ? `<span class="env-pill info">真实执行 ${liveN}</span>` : '',
    failN ? `<span class="env-pill bad">有失败 ${failN}</span>` : '<span class="env-pill ok">全部成功</span>',
    latest ? `<span class="env-pill">最近 ${esc(fmtDateTime(latest))}（${esc(fmtRel(latest))}）</span>` : '',
  ].filter(Boolean).join('');
}

function runItemHtml(r, selected) {
  const failed = runStatusOf(r) === 'failed';
  const d = runStartDate(r);
  const when = d ? fmtDateTime(d) : String(r.name || '').replace(/^run_|\.jsonl$/g, '');
  const shortWhen = /^\d{4}-/.test(when) && String(d ? d.getFullYear() : '') === String(new Date().getFullYear())
    ? when.slice(5) : when;
  const rel = d ? fmtRel(d) : '';
  const tasksN = Number(r.tasks || 0) || (r.task_names || []).length;
  const tone = failed ? 'bad' : (r.live ? 'live' : 'ok');
  const ico = failed ? RUN_ICON.cross : (r.live ? RUN_ICON.play : RUN_ICON.check);
  const tags = [
    `<span class="run-tag ${r.live ? 'live' : 'dry'}">${r.live ? '真实执行' : '干跑'}</span>`,
    failed ? `<span class="run-tag bad">失败 ${Number(r.failed || 0)}</span>` : '',
    `<span class="run-tag">${tasksN} 任务</span>`,
    `<span class="run-tag">${Number(r.steps || 0)} 步</span>`,
  ].join('');
  const names = (r.task_names || []).slice(0, 2).join('、');
  return `<button type="button" class="run-item${failed ? ' failed' : ''}${selected ? ' sel' : ''}" data-run-name="${esc(r.name)}" aria-pressed="${selected ? 'true' : 'false'}">
    <span class="run-ico ${tone}" aria-hidden="true">${svgIcon(ico, 12, 2.4)}</span>
    <span class="run-item-body">
      <span class="run-item-top"><b>${esc(shortWhen)}</b><span class="run-rel">${esc(rel)}</span></span>
      <span class="run-item-tags">${tags}</span>
      <span class="run-item-sub">${names ? esc(cutText(names, 22)) + ' · ' : ''}${esc(r.name)}<span class="run-size"> · ${esc(fmtBytes(r.size))}</span></span>
    </span>
    <span class="run-item-go" aria-hidden="true">›</span>
  </button>`;
}

function renderRunsList() {
  const el = $('runsList');
  if (!el) return;
  const all = state.runs || [];
  const vis = runsVisible();
  if (!all.length) {
    el.innerHTML = '<div class="run-empty"><b>暂无台账</b><span>去「预览与运行」点一次「干跑」，这里就会出现第一条执行记录。</span></div>';
  } else if (!vis.length) {
    el.innerHTML = '<div class="run-empty"><b>没有符合条件的台账</b><span>换个筛选条件或清空搜索框试试。</span></div>';
  } else {
    el.innerHTML = vis.map(r => runItemHtml(r, r.name === state.runSelected)).join('');
  }
  const cnt = $('runsCount');
  if (cnt) cnt.textContent = all.length ? `显示 ${vis.length} / ${all.length} 份台账 · 按时间倒序` : '';
  syncRunFilters();
}

function markRunSelection() {
  document.querySelectorAll('#runsList .run-item').forEach(el => {
    const on = el.dataset.runName === state.runSelected;
    el.classList.toggle('sel', on);
    el.setAttribute('aria-pressed', on ? 'true' : 'false');
  });
}

function renderRunDetailEmpty() {
  if ($('runDetailName')) $('runDetailName').textContent = '';
  if ($('runDetailHint')) $('runDetailHint').textContent = '';
  const el = $('runDetail');
  if (el) el.innerHTML = '<div class="run-empty"><b>还没有选中的台账</b><span>在左侧列表点一份台账，这里会按时间顺序展示每一步的请求与结果。</span></div>';
}

async function refreshRuns() {
  try {
    const d = await api('/api/runs');
    state.runs = d.runs || [];
    state.runsDir = d.directory || '';
    state.runDetails = {};
    renderRunsHero();
    const vis = runsVisible();
    const target = vis.find(r => r.name === state.runSelected) || vis[0];
    state.runSelected = target ? target.name : null;
    renderRunsList();
    if (target) await openRun(target.name);
    else renderRunDetailEmpty();
  } catch (e) {
    $('runsHeroPills').innerHTML = '<span class="env-pill bad">读取失败</span>';
    $('runsList').innerHTML = `<div class="run-empty"><b>台账读取失败</b><span>${esc(e.message)}</span></div>`;
    if ($('runsCount')) $('runsCount').textContent = '';
  }
}

async function openRun(name) {
  const item = (state.runs || []).find(r => r.name === name);
  state.runSelected = name;
  markRunSelection();
  if ($('runDetailName')) $('runDetailName').textContent = name;
  if ($('runDetailHint')) $('runDetailHint').textContent = '正在读取步骤…';
  $('runDetail').innerHTML = `<div class="plan-loading"><span class="plan-spinner" aria-hidden="true"></span><span>正在读取台账 ${esc(name)}…</span></div>`;
  let records = state.runDetails ? state.runDetails[name] : null;
  if (!records) {
    try {
      const d = await api('/api/runs/' + encodeURIComponent(name));
      records = d.records || [];
      if (!state.runDetails) state.runDetails = {};
      state.runDetails[name] = records;
    } catch (e) {
      if (state.runSelected === name) {
        if ($('runDetailHint')) $('runDetailHint').textContent = '';
        $('runDetail').innerHTML = `<div class="plan-alert danger"><b>台账读取失败</b><span>${esc(e.message)}</span></div>`;
      }
      return;
    }
  }
  if (state.runSelected !== name) return;
  renderRunDetail(item || { name }, records);
}

function runStepInfo(step) {
  const raw = String(step || '');
  if (raw === 'run_start') return { task: '', title: '开始执行', kind: 'start' };
  if (raw === 'run_end') return { task: '', title: '执行结束', kind: 'end' };
  if (raw === 'task_failed') return { task: '', title: '任务失败', kind: 'fail' };
  const parts = raw.split('/').filter(Boolean);
  const task = parts.shift() || '';
  if (!parts.length) return { task: '', title: raw || '步骤', kind: 'step' };
  const labels = parts.map(p => {
    let m = p.match(/^unit(\d+)$/i); if (m) return `广告单元 #${m[1]}`;
    m = p.match(/^adset(\d+)$/i); if (m) return `广告组 #${m[1]}`;
    m = p.match(/^campaign(\d+)$/i); if (m) return `系列 #${m[1]}`;
    m = p.match(/^task(\d+)$/i); if (m) return `任务 #${m[1]}`;
    const base = p.replace(/\d+$/, '');
    return RUN_ACTION_CN[p] || RUN_ACTION_CN[base] || p;
  });
  return { task, title: labels.join(' · '), kind: 'step' };
}

function runKv(label, html, cls) {
  return `<span class="run-kv${cls ? ' ' + cls : ''}"><em>${esc(label)}</em><span>${html}</span></span>`;
}
function runKvText(label, value, mono) {
  if (value === null || value === undefined || value === '') return '';
  return `<span class="run-kv"><em>${esc(label)}</em><span${mono ? ' class="mono"' : ''}>${esc(String(value))}</span></span>`;
}
function runErrText(v) {
  if (!v) return '';
  if (typeof v === 'string') return v;
  if (typeof v === 'object' && v.message) return String(v.message);
  try { return JSON.stringify(v); } catch (e) { return String(v); }
}

function runPayloadChips(p) {
  if (!p || typeof p !== 'object') return '';
  const chips = [];
  const push = (label, value, mono) => { const c = runKvText(label, value, mono); if (c) chips.push(c); };
  push('名称', p.name);
  if (p.objective) push('目标', metaLabel('objectives', p.objective));
  if (p.status) chips.push(`<span class="run-kv"><em>状态</em>${statusTagOf(p.status)}</span>`);
  if (p.daily_budget != null) push('日预算', fmtBudget(p.daily_budget));
  if (p.lifetime_budget != null) push('总预算', fmtBudget(p.lifetime_budget));
  if (p.billing_event) push('计费', metaLabel('billing_events', p.billing_event));
  if (p.optimization_goal) push('优化目标', metaLabel('optimization_goals', p.optimization_goal));
  if (p.bid_strategy) push('竞价策略', metaLabel('bid_strategies', p.bid_strategy));
  if (p.buying_type) push('购买方式', p.buying_type);
  if (p.link) push('落地页', hostOf(p.link));
  if (p.message) push('文案', '“' + cutText(p.message, 30) + '”');
  if (p.page_id) push('主页', p.page_id, true);
  if (p.image_hash) push('图片哈希', cutText(p.image_hash, 22), true);
  if (p.video_id) push('视频 ID', p.video_id, true);
  if (p.path) push('存储文件', fileNameOf(p.path));
  if (p.campaign_id) push('所属系列', p.campaign_id, true);
  if (p.adset_id) push('所属广告组', p.adset_id, true);
  if (p.creative && typeof p.creative === 'object' && p.creative.creative_id) push('创意 ID', p.creative.creative_id, true);
  if (p.object_story_id) push('帖子', p.object_story_id, true);
  if (p.targeting && typeof p.targeting === 'object') {
    const bits = targetingBits(p.targeting);
    if (bits.length) {
      const txt = bits.slice(0, 3).join(' · ') + (bits.length > 3 ? ` 等 ${bits.length} 项` : '');
      chips.push(runKv('定向', esc(txt), 'run-kv-wide'));
    }
  }
  const spec = p.object_story_spec;
  if (spec && typeof spec === 'object') {
    const ld = spec.link_data || spec.video_data || spec.photo_data || {};
    if (ld.message) push('正文', '“' + cutText(ld.message, 32) + '”');
    if (ld.link) push('链接', hostOf(ld.link));
    if (ld.name) push('标题', cutText(ld.name, 24));
    if (ld.description) push('描述', cutText(ld.description, 24));
    if (ld.call_to_action && ld.call_to_action.type) push('CTA', metaLabel('call_to_actions', ld.call_to_action.type));
    if (ld.image_hash) push('图片哈希', cutText(ld.image_hash, 22), true);
    if (ld.video_id) push('视频 ID', ld.video_id, true);
  }
  if (p.tags) push('标签', Array.isArray(p.tags) ? p.tags.join('、') : p.tags);
  return chips.join('');
}

function runResponseChips(rec) {
  const res = rec.response;
  if (res === undefined || res === null) return '';
  if (typeof res !== 'object') return runKvText('返回', cutText(String(res), 40));
  const chips = [];
  if (res.id) chips.push(runKv('对象 ID', `<span class="mono">${esc(res.id)}</span>`));
  if (res.dry_run) chips.push(runKv('结果', '干跑占位（未发送请求）'));
  ['name', 'status', 'hash', 'image_hash', 'video_id', 'post_id'].forEach(k => {
    if (res[k] != null && res[k] !== '' && typeof res[k] !== 'object') {
      chips.push(runKvText(k === 'status' ? '返回状态' : k, cutText(String(res[k]), 36), k !== 'status'));
    }
  });
  if (!chips.length) {
    Object.keys(res).slice(0, 3).forEach(k => {
      const v = res[k];
      if (v === null || v === undefined || typeof v === 'object') return;
      const c = runKvText(k, cutText(String(v), 30));
      if (c) chips.push(c);
    });
  }
  return chips.filter(Boolean).join('');
}

function runStepHtml(rec, idx, total) {
  const ok = !rec.status || rec.status === 'ok';
  const info = runStepInfo(rec.step);
  const time = fmtClock(rec.at);
  const isStart = rec.step === 'run_start', isEnd = rec.step === 'run_end', isTaskFail = rec.step === 'task_failed';
  const chips = [];
  if (isStart) {
    chips.push(runKv('模式', rec.live ? '真实执行（live）' : '干跑（dry-run）'));
    chips.push(runKvText('任务数', rec.tasks != null ? rec.tasks : '-'));
  } else if (isEnd) {
    chips.push(runKvText('任务数', rec.tasks != null ? rec.tasks : '-'));
  } else if (isTaskFail || rec.error) {
    chips.push(runKv('错误原因', esc(runErrText(rec.error) || '未知错误'), 'bad'));
  }
  if (!isStart && !isEnd && !isTaskFail) {
    const pc = runPayloadChips(rec.payload);
    if (pc) chips.push(pc);
    const rc = runResponseChips(rec);
    if (rc) chips.push(rc);
    if (rec.error) chips.push(runKv('错误', esc(runErrText(rec.error)), 'bad'));
    if (rec.response && rec.response.error) chips.push(runKv('错误', esc(runErrText(rec.response.error)), 'bad'));
  }
  if (rec.attempts != null && Number(rec.attempts) > 1) {
    chips.push(runKv('重试', `第 ${esc(rec.attempts)} 次尝试`, 'warn'));
  }

  const detailBits = [];
  if (rec.payload !== undefined) detailBits.push(`<div class="run-json-col"><em>请求载荷</em><pre class="code">${esc(JSON.stringify(rec.payload, null, 2))}</pre></div>`);
  if (rec.response !== undefined) detailBits.push(`<div class="run-json-col"><em>响应结果</em><pre class="code">${esc(JSON.stringify(rec.response, null, 2))}</pre></div>`);
  if (rec.error !== undefined) detailBits.push(`<div class="run-json-col"><em>错误信息</em><pre class="code">${esc(typeof rec.error === 'string' ? rec.error : JSON.stringify(rec.error, null, 2))}</pre></div>`);
  if (!detailBits.length) {
    const meta = { at: rec.at, step: rec.step, status: rec.status };
    if (rec.tasks !== undefined) meta.tasks = rec.tasks;
    if (rec.live !== undefined) meta.live = rec.live;
    if (rec.attempts !== undefined) meta.attempts = rec.attempts;
    detailBits.push(`<div class="run-json-col"><em>原始记录</em><pre class="code">${esc(JSON.stringify(meta, null, 2))}</pre></div>`);
  }
  const tone = ok ? 'ok' : 'failed';
  const icon = ok ? (isStart ? RUN_ICON.play : (isEnd ? RUN_ICON.flag : RUN_ICON.check)) : RUN_ICON.cross;
  return `<div class="run-step ${tone}${idx === 0 ? ' first' : ''}${idx === total - 1 ? ' last' : ''}" data-step-idx="${idx}">
    <div class="run-step-rail"><span class="run-step-dot ${tone}" aria-hidden="true">${svgIcon(icon, 11, 2.5)}</span></div>
    <div class="run-step-card">
      <div class="run-step-head">
        <span class="run-step-time" title="${esc(rec.at || '')}">${esc(time || '--:--:--')}</span>
        <b class="run-step-title">${esc(info.title)}</b>
        ${info.task ? `<span class="run-step-task">${esc(info.task)}</span>` : ''}
        <span class="run-step-tag ${ok ? 'ok' : 'bad'}">${ok ? '成功' : '失败'}</span>
      </div>
      ${chips.filter(Boolean).length ? `<div class="run-step-kv">${chips.filter(Boolean).join('')}</div>` : ''}
      <details class="run-step-more">
        <summary>查看这一步的请求与响应</summary>
        <div class="run-json-grid${detailBits.length === 1 ? ' single' : ''}">${detailBits.join('')}</div>
      </details>
    </div>
  </div>`;
}

function renderRunDetail(meta, records) {
  const failed = records.filter(r => r.status && r.status !== 'ok').length;
  const ok = records.length - failed;
  const live = !!meta.live || records.some(r => r.step === 'run_start' && r.live);
  const startD = runStartDate(meta) || asDate(records[0] && records[0].at);
  const dur = runDurationText(meta, records);
  const tone = failed ? 'danger' : (live ? 'live' : 'ok');
  const facts = [
    `<span class="run-fact">${records.length} 个步骤</span>`,
    `<span class="run-fact">成功 <b>${ok}</b></span>`,
    failed ? `<span class="run-fact bad">失败 <b>${failed}</b></span>` : '',
    `<span class="run-fact mono">${esc(fmtBytes(meta.size || 0))}</span>`,
    dur ? `<span class="run-fact">耗时 <b>${esc(dur)}</b></span>` : '',
  ].join('');
  const title = failed ? '执行结束，但有失败步骤' : (live ? '真实执行完成' : '干跑完成');
  const desc = live ? '已按计划向 Meta 发送请求，新建对象默认处于暂停状态。' : '未发送任何真实请求，仅生成计划并写入台账。';
  const summary = `<div class="run-banner ${tone}">
    <span class="run-banner-ico">${svgIcon(failed ? HERO_ICON.alert : HERO_ICON.check, 22, 2.2)}</span>
    <div class="run-banner-main">
      <b>${esc(title)}</b>
      <span>${esc(desc)}</span>
    </div>
    <div class="run-banner-facts">${facts}</div>
  </div>`;
  const stepsHtml = records.map((rec, i) => runStepHtml(rec, i, records.length)).join('');
  const rawJson = JSON.stringify(records, null, 2);
  const raw = `<details class="env-raw run-raw">
    <summary>查看台账原始记录（JSON，排障用）</summary>
    <div class="raw-tools">
      <span class="muted">共 ${records.length} 条 JSONL 记录，已同步展示在上方时间线；需要原文时可一键复制。</span>
      <button class="btn ghost tiny" type="button" data-run-copy="1">复制原始 JSON</button>
    </div>
    <pre class="code" id="runLedgerRawJson">${esc(rawJson)}</pre>
  </details>`;
  if ($('runDetailName')) $('runDetailName').textContent = meta.name || '';
  if ($('runDetailHint')) $('runDetailHint').textContent = startD ? `开始于 ${fmtDateTime(startD)}（${fmtRel(startD)}）` : '';
  $('runDetail').innerHTML = `${summary}<div class="run-timeline">${stepsHtml || '<div class="run-empty"><b>台账为空</b><span>该文件没有任何记录。</span></div>'}</div>${raw}`;
}

function afterRunFilterChange() {
  renderRunsList();
  const vis = runsVisible();
  if (state.runSelected && vis.some(r => r.name === state.runSelected)) return;
  if (vis.length) openRun(vis[0].name);
  else { state.runSelected = null; renderRunDetailEmpty(); }
}

/* ============================ templates & csv ============================ */

let templates = [];

async function loadTemplates() {
  try {
    const d = await api('/api/templates');
    templates = d.templates || [];
    const sel = $('cc_template_select');
    const cur = sel.value;
    sel.innerHTML = '<option value="">选择已有模板…</option>' + templates.map(t =>
      `<option value="${t.id}">${esc(t.name)}（${esc((t.updated_at || '').slice(0, 10))}）</option>`).join('');
    sel.value = templates.some(t => String(t.id) === cur) ? cur : '';
  } catch (e) { /* ignore */ }
}

function fireChange(id) {
  const el = $(id);
  if (el) el.dispatchEvent(new Event('change', { bubbles: true }));
}

function applyFormConfig(f) {
  if (!f || typeof f !== 'object') return;
  const setv = (id, v) => { const el = $(id); if (el && v !== undefined && v !== null) el.value = v; };
  const setChecked = (id, v) => { if ($(id)) $(id).checked = !!v; };

  clearCreateErrors();
  show('cc_template_msg', '');

  setv('cc_account', f.account_id);
  setv('cc_page', f.page_id);
  setCampaignSelection(f.campaign_selection || 'new');
  setv('cc_campaign_name', f.campaign_name);
  setv('cc_campaign_id', f.campaign_id);
  setv('cc_objective', f.objective || (f.campaign && f.campaign.objective) || 'OUTCOME_SALES');
  setv('cc_billing_event', f.billing_event || 'IMPRESSIONS');
  const specials = new Set(f.special_ad_categories || (f.campaign && f.campaign.special_ad_categories) || []);
  document.querySelectorAll('[data-special]').forEach(el => { el.checked = specials.has(el.value); });
  setv('cc_series_count', f.series_count || 1);
  setv('cc_adset_count', f.adset_count || 200);

  const b = f.budget || {};
  setv('cc_budget_strategy', b.strategy || 'campaign');
  setv('cc_budget_type', b.budget_type || 'daily');
  setv('cc_spend_cap', b.spend_cap ?? f.spend_cap ?? '');
  setv('cc_campaign_budget', b.campaign_budget ?? '');
  setv('cc_adset_budget', b.adset_budget ?? 1);
  setv('cc_adset_spend_limit', b.adset_spend_limit ?? 1);
  setv('cc_bid_strategy', b.bid_strategy || 'LOWEST_COST_WITHOUT_CAP');
  setv('cc_bid_amount', b.bid_amount ?? '');
  setv('cc_roas_target', b.roas_target ?? '');
  setv('cc_pacing_type', b.pacing_type || 'standard');
  if ($('cc_schedule_enabled')) {
    const s = b.adset_schedule || null;
    $('cc_schedule_enabled').checked = !!s;
    document.querySelectorAll('[data-sched-day]').forEach(el => {
      el.checked = !!s && (s.days || []).map(Number).includes(Number(el.dataset.schedDay));
    });
    if ($('cc_sched_start')) $('cc_sched_start').value = s ? String(Math.floor(Number(s.start_minute || 0) / 60)) : '0';
    if ($('cc_sched_end')) $('cc_sched_end').value = s ? String(Math.floor(Number(s.end_minute || 1440) / 60)) : '24';
  }
  const freq = b.frequency_control || {};
  if ($('cc_freq_max')) $('cc_freq_max').value = freq.max_frequency ?? b.frequency_max ?? '';
  if ($('cc_freq_days')) $('cc_freq_days').value = freq.interval_days ?? b.frequency_interval_days ?? '';
  const toLocal = (v) => (v && String(v).length >= 16 ? String(v).slice(0, 16) : '');
  $('cc_start_time').value = toLocal(b.start_time);
  $('cc_end_time').value = toLocal(b.end_time);
  setChecked('cc_budget_sharing', b.is_adset_budget_sharing_enabled !== false);

  const adv = f.advertiser || {};
  setChecked('cc_add_advertiser', adv.is_add);
  $('cc_advertiser_id').disabled = !adv.is_add;
  setv('cc_advertiser_id', adv.advertiser_id || '');

  const o = f.optimization || {};
  setv('cc_performance_goal', o.performance_goal || 'MAXIMIZE_CONVERSIONS');
  setv('cc_optimization_goal', o.optimization_goal || (o.performance_goal === 'MAXIMIZE_VALUE' ? 'VALUE' : 'OFFSITE_CONVERSIONS'));
  setv('cc_pixel_id', o.pixel_id);
  setv('cc_conversion_event', o.conversion_event || 'PURCHASE');
  setv('cc_custom_event', o.custom_event_name || 'firstDepositArrival');
  if ($('cc_attribution')) {
    const specJson = JSON.stringify(o.attribution_spec || []);
    $('cc_attribution').value = (o.attribution_spec && o.attribution_spec.length)
      ? (Object.keys(ATTRIBUTION_FALLBACK).find(k => JSON.stringify(ATTRIBUTION_FALLBACK[k]) === specJson) || '')
      : '';
  }

  const t = f.targeting || {};
  state.selectedCountries = new Set(t.countries || []);
  renderCountryTags();
  renderCountryOptions('');
  $('cc_country_search').value = '';
  setv('cc_device_platforms', t.device_platforms || 'all');
  setv('cc_user_os', t.user_os || 'all');
  $('cc_age_min').value = (t.age_range && t.age_range[0] !== undefined) ? t.age_range[0] : '';
  $('cc_age_max').value = (t.age_range && t.age_range[1] !== undefined) ? t.age_range[1] : '';
  setv('cc_gender', String(t.gender ?? 'all'));
  state.selectedLocales = (t.locales || []).map(String);
  state.localeOptions = [];
  renderLocaleChips();
  const plats = t.publisher_platforms && t.publisher_platforms.length
    ? t.publisher_platforms : state.meta.publisher_platforms.map(p => p.value);
  state.selectedPlatforms = new Set(plats);
  renderPlatformTags();
  renderPlatformOptions('');
  state.positionsExcluded = cloneExcluded(t.excluded_positions || {});
  if ($('cc_excluded_countries')) $('cc_excluded_countries').value = (t.excluded_countries || []).join(',');
  state.selAudiences = (t.custom_audiences || []).map(a => ({ id: String(a.id), name: a.name || '', subtype: '', count: 0 }));
  state.selExcludedAudiences = (t.excluded_custom_audiences || []).map(a => ({ id: String(a.id), name: a.name || '', subtype: '', count: 0 }));
  state.selInterests = (t.interests || []).map(a => ({ id: String(a.id), name: a.name || '' }));
  state.selBehaviors = (t.behaviors || []).map(a => ({ id: String(a.id), name: a.name || '' }));
  setv('cc_advantage_audience', t.advantage_audience || '');
  renderAudienceUI();
  renderTargetUI();
  renderPositionModal();
  updatePositionsSummary();

  const list = $('cc_creatives');
  list.innerHTML = '';
  const creatives = f.creatives && f.creatives.length ? f.creatives : [{}];
  creatives.forEach(c => addCreativeCard(Object.assign({}, c)));

  syncCreateConditions();
}

function parseCsvText(text) {
  const rows = [];
  let row = [], field = '', inQuotes = false;
  const pushField = () => { row.push(field); field = ''; };
  for (let i = 0; i < text.length; i++) {
    const ch = text[i];
    if (inQuotes) {
      if (ch === '"' && text[i + 1] === '"') { field += '"'; i++; }
      else if (ch === '"') inQuotes = false;
      else field += ch;
    } else if (ch === '"') inQuotes = true;
    else if (ch === ',') pushField();
    else if (ch === '\n' || ch === '\r') {
      if (ch === '\r' && text[i + 1] === '\n') i++;
      pushField();
      if (row.some(x => x.trim() !== '')) rows.push(row);
      row = [];
    } else field += ch;
  }
  pushField();
  if (row.some(x => x.trim() !== '')) rows.push(row);
  return rows;
}

function csvToCreatives(text) {
  const rows = parseCsvText(text);
  if (rows.length < 2) throw new Error('CSV 至少需要表头 + 一行数据');
  const header = rows[0].map(h => h.trim().toLowerCase());
  const out = [];
  rows.slice(1).forEach(cols => {
    const item = {};
    header.forEach((h, i) => {
      const value = (cols[i] || '').trim();
      if (value) item[h] = value;
    });
    if (!item.type) item.type = 'image';
    if (!item.call_to_action) item.call_to_action = 'LEARN_MORE';
    if (!item.path && !item.post_id && !item.image_hash && !item.video_id) return;
    out.push(item);
  });
  if (!out.length) throw new Error('CSV 中没有可用的创意行（需要 path 或 post_id）');
  return out;
}

/* ============================ assets ============================ */

function fmtBytes(n) {
  const v = Number(n || 0);
  if (v < 1024) return v + ' B';
  if (v < 1024 * 1024) return (v / 1024).toFixed(1) + ' KB';
  return (v / 1024 / 1024).toFixed(1) + ' MB';
}

async function loadAssets() {
  try {
    const d = await api('/api/assets');
    const items = d.assets || [];
    // 相似标签映射（P1）：由相似性启发式推导，仅供筛选参考；失败时明确显示不可用
    let labelMap = {};
    let labelNames = {};
    let labelNote = '';
    if (!dashStrategyAllowed('fatigue_signals')) {
      labelNote = '相似标签需开通「素材疲劳与信号诊断」策略';
      if ($('assetLabelFilter')) $('assetLabelFilter').hidden = true;
    } else {
      try {
        const lr = await api('/api/creative/labels');
        labelMap = lr.item_labels || {};
        labelNames = lr.labels || {};
        labelNote = lr.note || '';
      } catch (e) { labelNote = '相似标签暂不可用：' + e.message; }
    }
    if ($('assetLabelNote')) $('assetLabelNote').textContent = labelNote || '相似标签由相似性启发式推导（供筛选参考，不伪造质量/消耗数据）。';
    const filter = ($('assetLabelFilter') && $('assetLabelFilter').value) || '';
    const rows = filter ? items.filter(a => String(labelMap[String(a.id)] || '') === filter) : items;
    state.assetsCount = items.length;
    if (!(state.assetSel instanceof Set)) state.assetSel = new Set();
    const ids = new Set(items.map(a => String(a.id)));
    Array.from(state.assetSel).forEach(id => { if (!ids.has(id)) state.assetSel.delete(id); });
    const labelChip = (a) => {
      const k = labelMap[String(a.id)];
      if (!k) return '<span class="muted">—</span>';
      const cls = (k === 'potential' || k === 'original') ? 'pass' : 'warn';
      const name = (labelNames[k] && labelNames[k].label) || k;
      return `<span class="sig-badge ${cls}">${esc(name)}</span>`;
    };
    $('assetsBody').innerHTML = rows.length ? rows.map(a => `<tr>
      <td><input type="checkbox" data-asset-check="${a.id}" aria-label="选择素材"${state.assetSel.has(String(a.id)) ? ' checked' : ''}></td>
      <td>${a.id}</td><td>${esc(a.filename)}</td>
      <td><span class="status-badge ${a.kind === 'video' ? 'publishing' : 'waiting'}">${a.kind === 'video' ? '视频' : '图片'}</span></td>
      <td>${fmtBytes(a.size)}</td><td title="${esc(a.md5)}" class="muted">${esc((a.md5 || '').slice(0, 10))}…</td>
      <td>${esc(a.language || '')}</td><td>${esc(a.tags || '')}</td>
      <td>${labelChip(a)}</td>
      <td class="muted" title="${esc(a.path)}">${esc((a.path || '').slice(-42))}</td>
      <td><button class="btn ghost tiny" data-asset-del="${a.id}">删除</button></td>
    </tr>`).join('') : `<tr><td colspan="11" class="muted">${items.length ? '没有符合该相似标签的素材' : '暂无素材，上传一个图片或视频试试'}</td></tr>`;
    const cap = $('assetsCapacity');
    if (cap) {
      const totalBytes = items.reduce((s, a) => s + Number(a.size || 0), 0);
      cap.hidden = false;
      cap.innerHTML = '<span class="cap-label">素材存储</span>' +
        '<span class="cap-val">已用 ' + esc(fmtBytes(totalBytes)) + ' · ' + esc(items.length) + ' 个素材</span>' +
        '<span class="cap-note muted">存储在本地 data/assets；单文件上限 200 MB</span>';
    }
    syncAssetBatch();
  } catch (e) { $('assetsBody').innerHTML = `<tr><td colspan="11" class="muted">读取失败：${esc(e.message)}</td></tr>`; syncAssetBatch(); }
}

function syncAssetBatch() {
  const sel = state.assetSel instanceof Set ? state.assetSel : (state.assetSel = new Set());
  const n = sel.size;
  const bar = $('assetsBatchBar');
  if (bar) bar.hidden = !(state.assetsCount > 0);
  if ($('assetsBatchCount')) $('assetsBatchCount').textContent = '已选 ' + n + ' 条' + (state.assetsCount ? ' / 共 ' + state.assetsCount + ' 条' : '');
  ['assetsBatchDelete', 'assetsBatchClear'].forEach(id => { const b = $(id); if (b) b.disabled = n === 0; });
  const all = $('assetCheckAll');
  if (all) {
    all.checked = n > 0 && n === state.assetsCount;
    all.indeterminate = n > 0 && n < state.assetsCount;
  }
}

async function uploadAsset() {
  const file = $('assetFile').files[0];
  if (!file) { show('assetMsg', '请选择图片或视频文件', true); return; }
  show('assetMsg', `上传中：${file.name}（${fmtBytes(file.size)}）…`);
  try {
    const res = await fetch('/api/assets/upload', {
      method: 'POST',
      headers: {
        'X-Filename': encodeURIComponent(file.name),
        'X-Language': encodeURIComponent($('assetLang').value.trim()),
        'X-Tags': encodeURIComponent($('assetTags').value.trim()),
      },
      body: file,
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || ('HTTP ' + res.status));
    show('assetMsg', `已上传 ${data.asset.filename} → 素材 #${data.asset.id}（MD5 ${data.asset.md5.slice(0, 10)}…）`);
    $('assetFile').value = '';
    await loadAssets();
  } catch (e) { show('assetMsg', '上传失败：' + e.message, true); }
}

function bindAssets() {
  $('assetUploadBtn').addEventListener('click', uploadAsset);
  $('assetsRefreshBtn').addEventListener('click', loadAssets);
  if ($('assetLabelFilter')) $('assetLabelFilter').addEventListener('change', loadAssets);
  $('assetsBody').addEventListener('click', async (e) => {
    const btn = e.target.closest('[data-asset-del]');
    if (!btn) return;
    if (!confirm('删除该素材记录与存储文件？')) return;
    try { await post(`/api/assets/${btn.dataset.assetDel}/delete`, {}); await loadAssets(); }
    catch (err) { show('assetMsg', '删除失败：' + err.message, true); }
  });
  $('assetsBody').addEventListener('change', (e) => {
    const cb = e.target.closest('[data-asset-check]');
    if (!cb) return;
    if (!(state.assetSel instanceof Set)) state.assetSel = new Set();
    if (cb.checked) state.assetSel.add(String(cb.dataset.assetCheck));
    else state.assetSel.delete(String(cb.dataset.assetCheck));
    syncAssetBatch();
  });
  if ($('assetCheckAll')) $('assetCheckAll').addEventListener('change', () => {
    const on = !!$('assetCheckAll').checked;
    state.assetSel = new Set();
    document.querySelectorAll('#assetsBody [data-asset-check]').forEach(cb => {
      cb.checked = on;
      if (on) state.assetSel.add(String(cb.dataset.assetCheck));
    });
    syncAssetBatch();
  });
  if ($('assetsBatchClear')) $('assetsBatchClear').addEventListener('click', () => {
    state.assetSel = new Set();
    document.querySelectorAll('#assetsBody [data-asset-check]').forEach(cb => { cb.checked = false; });
    syncAssetBatch();
  });
  if ($('assetsBatchDelete')) $('assetsBatchDelete').addEventListener('click', async () => {
    const ids = Array.from(state.assetSel || []);
    if (!ids.length) return;
    if (!confirm(`删除选中的 ${ids.length} 个素材记录与存储文件？`)) return;
    let ok = 0, fail = 0;
    for (const id of ids) {
      try { await post(`/api/assets/${id}/delete`, {}); ok += 1; } catch (err) { fail += 1; }
    }
    state.assetSel = new Set();
    show('assetMsg', `批量删除完成：成功 ${ok} 个${fail ? ' · 失败 ' + fail + ' 个' : ''}`, fail > 0);
    await loadAssets();
  });
}


/* ============================ dashboard（看板） ============================ */

const DASH_PATHS = {
  wallet: '<rect x="3" y="6" width="18" height="13" rx="3"/><path d="M3 10.5h18"/><circle cx="16.5" cy="15" r="1.2"/>',
  eye: '<path d="M2.5 12s3.5-6.2 9.5-6.2S21.5 12 21.5 12 18 18.2 12 18.2 2.5 12 2.5 12z"/><circle cx="12" cy="12" r="2.8"/>',
  cursor: '<path d="M6 3.5l12.2 7.3-5.6 1.4-2.1 5.6L6 3.5z"/>',
  percent: '<rect x="4" y="4" width="16" height="16" rx="4.5"/><path d="M9 15l6-6"/><circle cx="9.2" cy="9.2" r="1"/><circle cx="14.8" cy="14.8" r="1"/>',
  coin: '<circle cx="12" cy="12" r="8.2"/><path d="M12 7.6v8.8M9.2 10.4h5.6M9.2 13h5.6"/>',
  target: '<circle cx="12" cy="12" r="8.2"/><path d="M8.3 12.3l2.5 2.5 4.9-5.4"/>',
  crosshair: '<circle cx="12" cy="12" r="7.6"/><circle cx="12" cy="12" r="3"/><path d="M12 2.4v3.6M12 18v3.6M2.4 12H6M18 12h3.6"/>',
  trend: '<path d="M4 17l5.6-6.2 3.6 3.1L20 6.6"/><path d="M14.6 6.6H20v5.4"/>',
  shield: '<path d="M12 3l8 3v6c0 5-3.5 8.1-8 9-4.5-.9-8-4-8-9V6l8-3z"/><path d="M9 12l2 2 4-4"/>',
  bolt: '<path d="M13 3 5.5 13.3h5.4L9.2 21 18 10.2h-5.5L13 3z"/>',
  clock: '<circle cx="12" cy="12" r="8.4"/><path d="M12 7.6V12l3.1 1.9"/>',
  database: '<ellipse cx="12" cy="6" rx="7.6" ry="3"/><path d="M4.4 6v6c0 1.7 3.4 3 7.6 3s7.6-1.3 7.6-3V6"/><path d="M4.4 12v6c0 1.7 3.4 3 7.6 3s7.6-1.3 7.6-3v-6"/>',
  image: '<rect x="3.5" y="4.5" width="17" height="15" rx="3"/><circle cx="9" cy="10" r="1.5"/><path d="M4 17l4.6-4.4 3.2 3 3.3-2.6L20 17"/>',
  users: '<circle cx="9" cy="8" r="3.2"/><path d="M3 20c0-3.3 2.7-6 6-6s6 2.7 6 6"/><path d="M16 5.2a3 3 0 010 5.6M18 20c0-2.2-.8-4.2-2.2-5.6"/>',
  layout: '<rect x="3.5" y="4.5" width="17" height="15" rx="3"/><path d="M3.5 9.5h17M9.5 9.5v10"/>',
  jobs: '<path d="M8 6h12M8 12h12M8 18h12M4 6h.01M4 12h.01M4 18h.01"/>',
  check: '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
  cross: '<path d="M6.5 6.5l11 11M17.5 6.5l-11 11"/>',
  info: '<circle cx="12" cy="12" r="8.4"/><path d="M12 11v5M12 7.8h.01"/>',
  alert: '<path d="M12 4 3.4 19.2h17.2L12 4z"/><path d="M12 10v4.2M12 16.6h.01"/>',
  spark: '<path d="M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9L12 3z"/>',
  key: '<circle cx="8" cy="15" r="4"/><path d="M11 12l8.5-8.5M16 7l2.5 2.5M14 9.5l2 2"/>',
  gauge: '<path d="M4 13a8 8 0 0 1 16 0"/><path d="M12 13l3.2-3.2"/><path d="M4 17h16M6.5 20h11"/>',
  plus: '<rect x="3.5" y="4.5" width="17" height="15" rx="3"/><path d="M12 9v6M9 12h6"/>',
  chart: '<path d="M4 20h16"/><path d="M7 16V9M12 16V5M17 16v-4"/>',
  globe: '<circle cx="12" cy="12" r="8.5"/><path d="M3.5 12h17M12 3.5c2.5 2.4 3.8 5.3 3.8 8.5s-1.3 6.1-3.8 8.5c-2.5-2.4-3.8-5.3-3.8-8.5S9.5 5.9 12 3.5z"/>',
  sliders: '<path d="M4 7h9M17 7h3M4 17h3M11 17h9"/><circle cx="15" cy="7" r="2"/><circle cx="9" cy="17" r="2"/>',
  play: '<circle cx="12" cy="12" r="8.4"/><path d="M10 9l5 3-5 3z"/>',
  code: '<path d="M9 5C7 5 7 8 7 9s0 3-2 3c2 0 2 2 2 3s0 4 2 4M15 5c2 0 2 3 2 4s0 3 2 3c-2 0-2 2-2 3s0 4-2 4"/>',
  gear: '<circle cx="12" cy="12" r="3"/><path d="M19 12a7 7 0 00-.1-1.2l2-1.5-2-3.5-2.4 1a7 7 0 00-2-1.2L14 3h-4l-.5 2.6a7 7 0 00-2 1.2l-2.4-1-2 3.5 2 1.5A7 7 0 005 12c0 .4 0 .8.1 1.2l-2 1.5 2 3.5 2.4-1a7 7 0 002 1.2L10 21h4l.5-2.6a7 7 0 002-1.2l2.4 1 2-3.5-2-1.5c.1-.4.1-.8.1-1.2z"/>',
};

function dashSvg(name, size) {
  const p = DASH_PATHS[name] || DASH_PATHS.info;
  const s = Number(size) || 18;
  return '<svg viewBox="0 0 24 24" width="' + s + '" height="' + s + '" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + p + '</svg>';
}

const dashState = {
  preset: 7, metric: 'spend', account: '', channel: '',
  board: (function () { try { return localStorage.getItem('overdrive.dash.board.v1') || 'all'; } catch (e) { return 'all'; } })(),
  seq: 0, data: null,
};

/* 预置看板（控制面板显隐）与指标设置（隐藏 KPI 卡；按浏览器持久化） */
const DASH_BOARDS = [
  { key: 'all', label: '综合看板', panels: ['trend', 'signals', 'stats', 'platforms', 'ranking', 'runs', 'quick'] },
  { key: 'delivery', label: '投放与回报', panels: ['trend', 'ranking', 'runs', 'quick'] },
  { key: 'creative', label: '素材与信号', panels: ['signals', 'stats', 'platforms', 'quick'] },
];
const DASH_HIDDEN_KEY = 'overdrive.dash.hidden.v1';

function dashHiddenMetrics() {
  try {
    const arr = JSON.parse(localStorage.getItem(DASH_HIDDEN_KEY) || '[]');
    return new Set(Array.isArray(arr) ? arr : []);
  } catch (e) { return new Set(); }
}

function saveDashHiddenMetrics(set) {
  try { localStorage.setItem(DASH_HIDDEN_KEY, JSON.stringify(Array.from(set))); } catch (e) { /* ignore */ }
}

function applyDashBoard() {
  const board = DASH_BOARDS.find(b => b.key === dashState.board) || DASH_BOARDS[0];
  document.querySelectorAll('#view-dashboard [data-dash-panel]').forEach(el => {
    el.hidden = !board.panels.includes(el.dataset.dashPanel);
  });
  const seg = $('dashBoardSeg');
  if (seg) seg.querySelectorAll('[data-dash-board]').forEach(b => b.classList.toggle('active', b.dataset.dashBoard === board.key));
}

function renderDashBoards() {
  const seg = $('dashBoardSeg'); if (!seg) return;
  if (!seg.children.length) {
    seg.innerHTML = DASH_BOARDS.map(b => '<button type="button" data-dash-board="' + esc(b.key) + '">' + esc(b.label) + '</button>').join('');
  }
  applyDashBoard();
}

function openDashMetricSettings() {
  const hidden = dashHiddenMetrics();
  const html = '<div class="metric-grid">' + DASH_KPIS.map(k =>
    '<label class="chk"><input type="checkbox" data-kpi-opt="' + esc(k.key) + '"' + (hidden.has(k.key) ? '' : ' checked') + '> ' +
    esc(k.cn) + '（' + esc(k.label) + '）</label>').join('') +
    '</div><p class="muted">取消勾选可隐藏对应指标卡；设置保存在本机浏览器，至少保留一个。</p>';
  openInfoModal('指标设置', html, () => {
    const sel = new Set();
    document.querySelectorAll('#infoBody [data-kpi-opt]').forEach(cb => { if (!cb.checked) sel.add(cb.dataset.kpiOpt); });
    if (sel.size >= DASH_KPIS.length) { toast('至少保留一个指标卡', 'error'); return; }
    saveDashHiddenMetrics(sel);
    if (dashState.data) renderDashKpis(dashState.data);
    toast('指标设置已保存', 'success');
  });
}

const DASH_KPIS = [
  { key: 'spend', label: 'Spend', cn: '花费', icon: 'wallet', tone: 'blue', fmt: v => fmtNum(v), lowerBetter: false, neutral: true },
  { key: 'impressions', label: 'Impressions', cn: '展示', icon: 'eye', tone: 'cyan', fmt: v => fmtNum(v, 0), lowerBetter: false },
  { key: 'clicks', label: 'Clicks', cn: '点击', icon: 'cursor', tone: 'indigo', fmt: v => fmtNum(v, 0), lowerBetter: false },
  { key: 'ctr', label: 'CTR', cn: '点击率', icon: 'percent', tone: 'purple', fmt: v => fmtPct(v), lowerBetter: false },
  { key: 'cpc', label: 'CPC', cn: '单次点击', icon: 'coin', tone: 'orange', fmt: v => fmtNum(v, 2), lowerBetter: true },
  { key: 'conversions', label: 'Conversions', cn: '转化', icon: 'target', tone: 'green', fmt: v => fmtNum(v), lowerBetter: false },
  { key: 'cpa', label: 'CPA', cn: '转化成本', icon: 'crosshair', tone: 'pink', fmt: v => fmtNum(v, 2), lowerBetter: true },
  { key: 'roas', label: 'ROAS', cn: '广告回报', icon: 'trend', tone: 'gold', fmt: v => fmtRatio(v), lowerBetter: false },
];

const DASH_METRICS = {
  spend: { label: 'Spend 花费', fmt: v => fmtNum(v), axis: v => compactNum(v) },
  impressions: { label: 'Impressions 展示', fmt: v => fmtNum(v, 0), axis: v => compactNum(v) },
  clicks: { label: 'Clicks 点击', fmt: v => fmtNum(v, 0), axis: v => compactNum(v) },
  conversions: { label: 'Conversions 转化', fmt: v => fmtNum(v), axis: v => compactNum(v) },
  revenue: { label: 'Revenue 收入', fmt: v => fmtNum(v), axis: v => compactNum(v) },
};

function dashStrategyAllowed(key) {
  if (window.PLATFORM && window.PLATFORM._authed && !window.PLATFORM.isPlatform) {
    return (window.PLATFORM.allowedStrategies || []).includes(key);
  }
  return true;
}
function dashChannelAllowed(pid) {
  if (window.PLATFORM && window.PLATFORM._authed && !window.PLATFORM.isPlatform) {
    return (window.PLATFORM.allowedChannels || []).includes(pid);
  }
  return true;
}
/* 当前账号是否被客户管理员收窄了可见渠道 / 高级策略：缺失的指标提示「权限缺失」而不是像故障 */
function dashRestrictedUser() {
  return !!(window.PLATFORM && window.PLATFORM._authed && !window.PLATFORM.isPlatform && window.PLATFORM.restricted);
}
function dashMissingText() { return dashRestrictedUser() ? '权限缺失' : '暂无数据'; }
function dashMetricMissing() { return dashRestrictedUser() ? '权限缺失' : '—'; }

const DASH_QUICK = [
  { go: 'create', icon: 'plus', tone: 'blue', label: '创建广告', desc: '新建投放任务' },
  { go: 'reports', icon: 'chart', tone: 'cyan', label: '报表', desc: 'Insights 明细与导出' },
  { go: 'rules', icon: 'bolt', tone: 'amber', label: '规则', desc: '巡检、门槛与回滚' },
  { go: 'guard', icon: 'shield', tone: 'green', label: '风控', desc: '护栏、去重与学习期' },
  { go: 'platforms', icon: 'globe', tone: 'purple', label: '渠道接入', desc: '凭据与投放账户' },
  { go: 'assets', icon: 'image', tone: 'pink', label: '素材库', desc: '上传、MD5 与标签' },
  { go: 'resources', icon: 'sliders', tone: 'indigo', label: '资源池', desc: '复用资源与叉乘预览' },
  { go: 'run', icon: 'play', tone: 'blue', label: '预览与运行', desc: '生成计划并干跑' },
  { go: 'runs', icon: 'clock', tone: 'purple', label: '运行记录', desc: '每步执行台账' },
  { go: 'editor', icon: 'code', tone: 'cyan', label: '任务编辑', desc: '可视化批量配置' },
];

function dashRange() {
  const today = new Date();
  const until = localDate(today);
  const days = Number(dashState.preset) || 0;
  const since = days > 0 ? repAddDays(until, -(days - 1)) : '';
  return { since, until: days > 0 ? until : '', days };
}

function dashQuery(extra) {
  const r = dashRange();
  const p = new URLSearchParams();
  if (r.since) { p.set('since', r.since); p.set('until', r.until); }
  if (dashState.account) p.set('account_id', dashState.account);
  if (dashState.channel) p.set('platform', dashState.channel);
  if (extra) Object.keys(extra).forEach(k => {
    if (extra[k] !== '' && extra[k] !== undefined && extra[k] !== null) p.set(k, extra[k]);
  });
  return p;
}

async function loadDashboard() {
  if (!$('view-dashboard')) return;
  const seq = ++dashState.seq;
  const settle = p => p.then(v => ({ ok: true, v })).catch(e => ({ ok: false, e }));
  const r = dashRange();
  const q = dashQuery({ group_by: 'date' });
  const qc = dashQuery({ group_by: 'campaign' });
  let prevP = null;
  if (r.days > 0) {
    prevP = dashQuery({ group_by: 'date' });
    prevP.set('since', repAddDays(r.since, -r.days));
    prevP.set('until', repAddDays(r.since, -1));
  }
  const accQS = dashState.account ? '?account_id=' + encodeURIComponent(dashState.account) : '';
  const channelQS = dashState.channel ? 'platform=' + encodeURIComponent(dashState.channel) : '';
  const trendQS = [dashState.account ? 'account_id=' + encodeURIComponent(dashState.account) : '', channelQS].filter(Boolean).join('&');
  const skipRes = () => Promise.resolve({ ok: false, skipped: true, e: { message: '未开通对应能力' } });
  const emptyRes = (v) => Promise.resolve({ ok: true, v });
  const resp = await Promise.all([
    settle(api('/api/reports/summary?' + q.toString())),
    settle(api('/api/reports/summary?' + qc.toString())),
    prevP ? settle(api('/api/reports/summary?' + prevP.toString())) : Promise.resolve({ ok: false }),
    settle(api('/api/reports/filters')),
    settle(api('/api/reports/trend?days=14' + (trendQS ? '&' + trendQS : ''))),
    dashStrategyAllowed('guardrails') ? settle(api('/api/safety/status' + accQS)) : skipRes(),
    dashStrategyAllowed('fatigue_signals') ? settle(api('/api/signals/fatigue' + (channelQS ? '?' + channelQS : ''))) : skipRes(),
    dashStrategyAllowed('auto_rules') ? settle(api('/api/rules')) : emptyRes({ rules: [] }),
    settle(api('/api/runs')),
    settle(api('/api/me')),
    settle(api('/api/platforms')),
    settle(api('/api/quotas')),
    settle(api('/api/iam/me')),
    dashStrategyAllowed('auto_rules') ? settle(api('/api/rules/runs')) : emptyRes({ runs: [] }),
  ]);
  if (seq !== dashState.seq) return;
  const d = {
    sum: resp[0].ok ? resp[0].v : null, sumErr: resp[0].ok ? '' : (resp[0].e && resp[0].e.message) || '读取失败',
    sumDenied: !resp[0].ok && isPermError(resp[0].e),
    camp: resp[1].ok ? resp[1].v : null,
    prev: resp[2].ok ? resp[2].v : null,
    filters: resp[3].ok ? resp[3].v : null,
    trend: resp[4].ok ? resp[4].v : null,
    safety: resp[5].ok ? resp[5].v : null,
    fatigue: resp[6].ok ? resp[6].v : null,
    rules: resp[7].ok ? (resp[7].v.rules || []) : [],
    runs: resp[8].ok ? (resp[8].v.runs || []) : [],
    me: resp[9].ok ? resp[9].v : null,
    platforms: resp[10].ok ? (resp[10].v.platforms || []) : [],
    platSummary: resp[10].ok ? (resp[10].v.summary || {}) : {},
    quotas: resp[11].ok ? (resp[11].v.quotas || []) : [],
    iam: resp[12].ok ? resp[12].v : null,
    ruleRuns: resp[13].ok ? (resp[13].v.runs || []) : [],
  };
  dashState.data = d;
  renderDashboard(d);
}

function dashDeltaHtml(key, cur, prev, hasPrev, def, missingLabel) {
  const denied = (missingLabel || '') === '权限缺失';
  if (cur === null || cur === undefined || !Number.isFinite(Number(cur))) {
    return '<span class="rep-delta"><em>' + (denied ? '无法查看上期对比' : '上期暂无数据') + '</em></span>';
  }
  if (!hasPrev || prev === null || prev === undefined || !Number.isFinite(Number(prev))) {
    return '<span class="rep-delta"><em>' + (denied ? '上期权限缺失' : '上期暂无数据') + '</em></span>';
  }
  const c = Number(cur), p = Number(prev);
  if (p === 0) {
    if (c === 0) return '<span class="rep-delta"><em>与上期持平</em></span>';
    return '<span class="rep-delta ' + (def.neutral ? 'neutral' : (def.lowerBetter ? 'bad' : 'good')) + '">新增 <em>上期为 0</em></span>';
  }
  const pct = (c - p) / Math.abs(p) * 100;
  const up = pct >= 0;
  let cls = 'neutral';
  if (!def.neutral) cls = def.lowerBetter ? (up ? 'bad' : 'good') : (up ? 'good' : 'bad');
  return '<span class="rep-delta ' + cls + '">' + (up ? '▲' : '▼') + ' ' + Math.abs(pct).toFixed(1) + '% <em>较上期</em></span>';
}

function renderDashKpis(d) {
  const box = $('dashKpis'); if (!box) return;
  const sum = d.sum;
  const hasData = !!(sum && Number(sum.row_count) > 0);
  const t = (sum && sum.totals) || {};
  const pv = (d.prev && Number(d.prev.row_count) > 0 && d.prev.totals) ? d.prev.totals : null;
  const missingLabel = (d.sumDenied || dashRestrictedUser()) ? '权限缺失' : '暂无数据';
  const hiddenKpis = dashHiddenMetrics();
  box.innerHTML = DASH_KPIS.filter(def => !hiddenKpis.has(def.key)).map(def => {
    const raw = hasData ? t[def.key] : null;
    const valHtml = (raw === null || raw === undefined)
      ? '<span class="dash-unavail">' + esc(missingLabel) + '</span>' : esc(def.fmt(raw));
    const prevVal = pv ? pv[def.key] : null;
    const foot = sum
      ? dashDeltaHtml(def.key, raw, prevVal, !!pv, def, missingLabel)
      : '<span class="rep-delta bad"><em>' + (d.sumDenied ? '权限缺失' : '报表读取失败') + '</em></span>';
    return '<div class="dash-kpi dash-tone-' + def.tone + '">' +
      '<div class="dash-kpi-top"><span class="dash-ico tone-' + def.tone + '">' + dashSvg(def.icon, 19) + '</span>' +
      '<span class="dash-kpi-name"><b>' + esc(def.label) + '</b><em>' + esc(def.cn) + '</em></span></div>' +
      '<div class="dash-kpi-val">' + valHtml + '</div>' +
      '<div class="dash-kpi-foot">' + foot + '</div></div>';
  }).join('');
}

function dashNice(maxV) {
  const v = Math.abs(Number(maxV) || 0);
  if (v <= 0) return 1;
  const exp = Math.pow(10, Math.floor(Math.log10(v)));
  const f = v / exp;
  const nf = f <= 1 ? 1 : f <= 2 ? 2 : f <= 5 ? 5 : 10;
  return nf * exp;
}

function renderDashTrend(d) {
  const box = $('dashTrendChart'); if (!box) return;
  const metric = dashState.metric;
  const m = DASH_METRICS[metric] || DASH_METRICS.spend;
  const rows = ((d.sum && d.sum.rows) || []).slice().sort((a, b) => String(a.key).localeCompare(String(b.key)));
  const pts = rows.map(r => ({ date: String(r.key || ''), v: (r[metric] === null || r[metric] === undefined) ? null : Number(r[metric]) }));
  const vals = pts.map(p => p.v).filter(v => v !== null && Number.isFinite(v));
  if ($('dashTrendSub')) $('dashTrendSub').textContent = m.label + ' · ' + (pts.length ? pts.length + ' 个数据点' : '无数据');
  if (!pts.length || !vals.length) {
    box.innerHTML = '<div class="dash-empty"><b>暂无可视化数据</b><span>当前范围没有 ' + esc(m.label) + ' 数据；可去「报表」生成演示数据或同步真实数据。</span></div>';
    if ($('dashTrendNote')) $('dashTrendNote').textContent = '缺失数据不按 0 绘制。';
    return;
  }
  const W = 720, H = 240, padL = 54, padR = 18, padT = 16, padB = 30;
  const plotW = W - padL - padR, plotH = H - padT - padB;
  const maxV = Math.max.apply(null, vals.concat([0]));
  const top = dashNice(maxV || 1);
  const n = pts.length;
  const xAt = i => padL + (n === 1 ? plotW / 2 : plotW * i / (n - 1));
  const yAt = v => padT + plotH - (Math.max(0, Math.min(top, v)) / top) * plotH;
  let line = '', area = '', dots = '', grid = '';
  for (let k = 0; k <= 4; k++) {
    const gy = padT + plotH * k / 4;
    const gv = top * (4 - k) / 4;
    grid += '<line x1="' + padL + '" y1="' + gy.toFixed(1) + '" x2="' + (W - padR) + '" y2="' + gy.toFixed(1) + '" style="stroke:var(--line)" stroke-dasharray="' + (k === 4 ? '0' : '3 5') + '" stroke-width="1"/>' +
      '<text x="' + (padL - 8) + '" y="' + (gy + 4).toFixed(1) + '" text-anchor="end" style="fill:var(--muted);font-size:10.5px">' + esc(m.axis(gv)) + '</text>';
  }
  let started = false;
  pts.forEach((p, i) => {
    if (p.v === null || !Number.isFinite(p.v)) return;
    const x = xAt(i), y = yAt(p.v);
    line += (started ? ' L ' : 'M ') + x.toFixed(1) + ' ' + y.toFixed(1) + ' ';
    if (!started) area += 'M ' + x.toFixed(1) + ' ' + (padT + plotH).toFixed(1) + ' L ' + x.toFixed(1) + ' ' + y.toFixed(1) + ' ';
    else area += 'L ' + x.toFixed(1) + ' ' + y.toFixed(1) + ' ';
    started = true;
    dots += '<circle cx="' + x.toFixed(1) + '" cy="' + y.toFixed(1) + '" r="' + (n > 14 ? 2.6 : 3.4) + '" style="fill:var(--accent);stroke:var(--glass-strong)" stroke-width="1.6"><title>' + esc(p.date + ' · ' + m.label + ' ' + m.fmt(p.v)) + '</title></circle>';
    if (i === n - 1) area += 'L ' + x.toFixed(1) + ' ' + (padT + plotH).toFixed(1) + ' Z';
  });
  const xl = [];
  const stepI = Math.max(1, Math.ceil(n / 5));
  for (let i = 0; i < n; i += stepI) xl.push(i);
  if (xl[xl.length - 1] !== n - 1) xl.push(n - 1);
  const xLabels = xl.map(i => '<text x="' + xAt(i).toFixed(1) + '" y="' + (H - 8) + '" text-anchor="middle" style="fill:var(--muted);font-size:10.5px">' + esc(String(pts[i].date).slice(5)) + '</text>').join('');
  box.innerHTML = '<svg viewBox="0 0 ' + W + ' ' + H + '" class="dash-svg" preserveAspectRatio="xMidYMid meet" role="img" aria-label="' + esc(m.label) + '走势">' +
    '<defs><linearGradient id="dashAreaGrad" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" style="stop-color:var(--accent);stop-opacity:.32"/><stop offset="100%" style="stop-color:var(--accent);stop-opacity:.02"/></linearGradient></defs>' +
    grid +
    '<path d="' + area + '" style="fill:url(#dashAreaGrad)"/>' +
    '<path d="' + line.trim() + '" style="fill:none;stroke:var(--accent);stroke-width:2.4;stroke-linecap:round;stroke-linejoin:round"/>' +
    dots + xLabels + '</svg>';
  if ($('dashTrendNote')) $('dashTrendNote').textContent = '共 ' + pts.length + ' 天 · 指标：' + m.label + ' · 悬停圆点查看当日数值；缺失日不补 0。';
}

function renderDashSignals(d) {
  const box = $('dashSignals'); if (!box) return;
  const items = [];
  const push = (tone, icon, title, desc, go) => items.push({ tone, icon, title, desc, go });

  // 1) 护栏 / Kill Switch（未开通策略则不展示对应信号）
  const s = d.safety;
  if (dashStrategyAllowed('guardrails')) {
  if (!s) push('warn', 'shield', '护栏状态：' + (dashRestrictedUser() ? '权限缺失' : '暂无数据'), '未能读取风控评估结果', 'guard');
  else if (s.status === 'ok') push('ok', 'shield', '护栏正常', '今日花费 ' + fmtNum(s.spend) + ' ' + esc(s.currency || '') + ' · 未触发护栏', 'guard');
  else if (s.status === 'breach') push('danger', 'shield', '护栏触发 ' + ((s.breaches || []).length) + ' 项', '待人工审批的提议 ' + ((s.proposals || []).length) + ' 条 · 点击到风控处理', 'guard');
  else if (s.status === 'disabled') push('muted', 'shield', '护栏未启用', '可在「风控」配置账户级 Kill Switch', 'guard');
  else push('warn', 'shield', '护栏状态：' + esc(s.status === 'unavailable' ? '暂无数据' : s.status), '数据不足，无法评估护栏', 'guard');
  }

  // 2) 规则
  if (dashStrategyAllowed('auto_rules')) {
  const enabled = d.rules.filter(r => r.enabled).length;
  const lastRun = d.ruleRuns.slice().sort((a, b) => String(b.at || '').localeCompare(String(a.at || '')))[0];
  let ruleDesc = '暂无规则执行记录';
  if (lastRun) {
    const act = (typeof ruleActionName === 'function') ? ruleActionName(lastRun.action) : (lastRun.action || '');
    ruleDesc = '最近执行：' + (act || '动作') + ' · ' + (lastRun.target_name || lastRun.target_id || '对象') + ' · ' + String(lastRun.at || '').slice(5, 16);
  }
  push(enabled ? 'info' : 'muted', 'bolt', '规则 ' + enabled + ' / ' + d.rules.length + ' 启用', ruleDesc, 'rules');
  }

  // 3) 素材疲劳 / 信号
  const f = d.fatigue;
  if (dashStrategyAllowed('fatigue_signals')) {
  if (!f || !f.summary) push('warn', 'spark', '素材疲劳：暂无数据', '暂未读取到疲劳评估数据', 'signals');
  else {
    const sm = f.summary;
    if (!(sm.total > 0)) push('muted', 'spark', '素材库为空', '上传素材后可按疲劳/相似度做诊断', 'assets');
    else if ((sm.fatigue || 0) + (sm.limited || 0) > 0) push('warn', 'spark', '素材疲劳：' + ((sm.fatigue || 0) + (sm.limited || 0)) + ' 条需关注', '疑似疲劳 ' + (sm.fatigue || 0) + ' · Creative limited ' + (sm.limited || 0) + ' · 共评估 ' + sm.total + ' 条', 'signals');
    else if ((sm.unavailable || 0) >= sm.total) push('muted', 'spark', '素材疲劳：' + sm.total + ' 条数据不足', '数据不足不伪造结论，补全素材表现数据后再评估', 'signals');
    else push('ok', 'spark', '素材疲劳正常', '已评估 ' + sm.total + ' 条素材', 'signals');
  }
  }

  // 4) 趋势提醒
  const warnings = (d.trend && d.trend.warnings) || [];
  if (warnings.length) {
    const w = warnings[0];
    push(w.level === 'danger' ? 'danger' : 'warn', 'alert', esc(w.title || '趋势提醒'), esc(w.detail || '') + (warnings.length > 1 ? ' 等 ' + warnings.length + ' 条' : ''), 'reports');
  } else if (d.trend && !(d.trend.series || []).length) {
    push('muted', 'alert', '趋势检查：' + (dashRestrictedUser() ? '权限缺失' : '暂无数据'), '当前范围暂无可用的 insights 数据，无法评估趋势', 'reports');
  } else push('ok', 'alert', '趋势检查正常', '近 14 天未见创意疲劳或竞价异常信号', 'reports');

  // 5) 渠道凭据
  const ps = d.platSummary || {};
  const connected = Number(ps.connected || 0);
  const partial = Number(ps.partial || 0);
  if (connected > 0) push('ok', 'key', '渠道凭据就绪：' + connected + ' 个已连接', '可显式开启「真实执行」并人工确认后投放', 'platforms');
  else push('warn', 'key', '渠道凭据未就绪 · 当前干跑', partial + ' 个渠道待补全凭据 · 到「渠道接入」配置后可真实投放', 'platforms');

  // 6) 数量额度（平台级配置；客户只展示已配置的额度，不引导去改）
  if (d.quotas && d.quotas.length) {
    const cfg = d.quotas[0].config || {};
    push('info', 'coin', '数量额度已配置', '企业月度 ' + (cfg.monthly_total || 0) + ' · 个人默认 ' + (cfg.personal_default || 0), 'resources');
  } else if (dashStrategyAllowed('resource_pools')) {
    push('muted', 'coin', '数量额度未配置', '提交前配额校验不会把未知当作通过；可在「资源池 → 数量额度」配置', 'resources');
  }

  box.innerHTML = items.map(it =>
    '<button type="button" class="dash-signal tone-' + it.tone + '" data-dash-go="' + esc(it.go) + '">' +
      '<span class="dash-signal-ico">' + dashSvg(it.icon, 17) + '</span>' +
      '<span class="dash-signal-text"><b>' + (it.title) + '</b><em>' + (it.desc) + '</em></span>' +
    '</button>'
  ).join('');
}

function renderDashStats(d) {
  const box = $('dashStats'); if (!box) return;
  const u = (d.me && d.me.usage) || {};
  const jobs = u.jobs || {};
  const ps = d.platSummary || {};
  const s = d.safety;
  const missing = dashMissingText();
  const guardVal = !s ? missing : (s.status === 'ok' ? '正常' : s.status === 'breach' ? '触发 ' + ((s.breaches || []).length) + ' 项' : s.status === 'disabled' ? '未启用' : missing);
  const guardTone = !s ? 'warn' : (s.status === 'ok' ? 'green' : (s.status === 'breach' ? 'red' : 'amber'));
  const tiles = [
    { icon: 'jobs', tone: 'blue', label: '任务总数', value: jobs.total !== undefined ? jobs.total : '—', sub: '成功 ' + (jobs.success || 0) + ' · 失败 ' + (jobs.failed || 0) + ' · 运行 ' + (jobs.running || 0), go: 'jobs' },
    { icon: 'clock', tone: 'purple', label: '运行台账', value: u.ledgers !== undefined ? u.ledgers : '—', sub: u.latest_ledger ? cutText(u.latest_ledger, 24) : '暂无台账', go: 'runs' },
    { icon: 'database', tone: 'cyan', label: '洞察数据', value: u.insights !== undefined ? u.insights : '—', sub: '当前筛选 ' + (d.sum ? d.sum.row_count : '±') + ' 行', go: 'reports' },
    { icon: 'bolt', tone: 'amber', label: '启用规则', value: ((u.rules && u.rules.enabled !== undefined) ? u.rules.enabled : (d.rules.filter(r => r.enabled).length)) + ' / ' + ((u.rules && u.rules.total !== undefined) ? u.rules.total : d.rules.length), sub: '巡检 · 门槛 · 回滚', go: 'rules' },
    { icon: 'shield', tone: guardTone, label: '护栏状态', value: guardVal, sub: (s && s.status === 'ok') ? '今日花费 ' + fmtNum(s.spend) : '点击到风控查看', go: 'guard' },
    { icon: 'image', tone: 'pink', label: '素材库', value: u.assets !== undefined ? u.assets : '—', sub: fmtBytes(u.asset_bytes || 0) + ' 已缓存', go: 'assets' },
    { icon: 'users', tone: 'green', label: '投放账户', value: ps.accounts_total !== undefined ? ps.accounts_total : '—', sub: (ps.adapter_ready || 0) + ' / ' + (ps.total || 0) + ' 渠道适配器就绪', go: 'platforms' },
    { icon: 'layout', tone: 'indigo', label: '创建模板', value: u.templates !== undefined ? u.templates : '—', sub: '可复用创建配置', go: 'editor' },
  ];
  box.innerHTML = tiles.map(t =>
    '<button type="button" class="dash-stat" data-dash-go="' + esc(t.go) + '">' +
      '<span class="dash-ico tone-' + t.tone + '">' + dashSvg(t.icon, 18) + '</span>' +
      '<span class="dash-stat-main"><em>' + esc(t.label) + '</em><b>' + esc(String(t.value)) + '</b><span>' + esc(t.sub) + '</span></span>' +
      '<span class="dash-stat-arrow" aria-hidden="true">›</span>' +
    '</button>'
  ).join('');
}

function renderDashPlatforms(d) {
  const box = $('dashPlatforms'); if (!box) return;
  const ps = d.platSummary || {};
  if ($('dashPlatSub')) $('dashPlatSub').textContent = (ps.accounts_total || 0) + ' 账户 · ' + (ps.adapter_ready || 0) + '/' + (ps.total || 0) + ' 适配器就绪 · ' + (ps.connected || 0) + ' 已连接';
  if (!d.platforms.length) { box.innerHTML = '<div class="dash-empty"><b>渠道状态：' + esc(dashMissingText()) + '</b><span>未能读取渠道列表。</span></div>'; return; }
  box.innerHTML = d.platforms.map(p => {
    const tone = (p.status === 'configured' || p.status === 'connected') ? 'pass' : (p.status === 'partial' ? 'warn' : '');
    const logo = (typeof platformLogoSvg === 'function' && platformLogoSvg(p.id)) || ('<span class="dash-dot" style="background:' + esc(p.color || 'var(--accent)') + '"></span>');
    return '<button type="button" class="dash-plat" data-dash-go="platforms">' +
      '<span class="dash-plat-logo">' + logo + '</span>' +
      '<span class="dash-plat-main"><b>' + esc(p.short || p.name || p.id) + '</b><em>' + esc(p.name || '') + '</em></span>' +
      '<span class="dash-plat-acct">' + (Number(p.accounts_count) || 0) + ' 账户</span>' +
      '<span class="sig-badge ' + tone + '">' + esc(p.status_label || p.status || '') + '</span>' +
    '</button>';
  }).join('');
}

function renderDashRanking(d) {
  const box = $('dashRanking'); if (!box) return;
  const rows = ((d.camp && d.camp.rows) || []).filter(r => r && Number.isFinite(Number(r.spend))).slice().sort((a, b) => Number(b.spend) - Number(a.spend)).slice(0, 6);
  if (!rows.length) {
    box.innerHTML = '<div class="dash-empty"><b>暂无广告系列数据</b><span>当前范围没有 campaign 级 insights；可在「报表」生成演示数据或同步真实数据。</span></div>';
    return;
  }
  const maxS = Math.max.apply(null, rows.map(r => Number(r.spend) || 0).concat([1]));
  box.innerHTML = rows.map((r, i) => {
    const spend = Number(r.spend) || 0;
    const pct = Math.max(3, Math.round(spend / maxS * 100));
    const cpa = (r.cpa === null || r.cpa === undefined) ? dashMetricMissing() : fmtNum(r.cpa, 2);
    const roas = (r.roas === null || r.roas === undefined) ? dashMetricMissing() : fmtRatio(r.roas);
    return '<div class="dash-rank">' +
      '<span class="dash-rank-no' + (i < 3 ? ' top' : '') + '">' + (i + 1) + '</span>' +
      '<div class="dash-rank-main">' +
        '<div class="dash-rank-top"><b>' + esc(cutText(r.name || r.key || '未命名系列', 34)) + '</b><span class="dash-rank-amt">' + esc(fmtNum(spend)) + '</span></div>' +
        '<div class="dash-rank-bar"><i style="width:' + pct + '%"></i></div>' +
        '<div class="dash-rank-meta"><span>' + esc(r.account_id || '—') + '</span><span>CPA ' + esc(cpa) + '</span><span>ROAS ' + esc(roas) + '</span></div>' +
      '</div></div>';
  }).join('');
}

function renderDashRuns(d) {
  const box = $('dashRecentRuns'); if (!box) return;
  const runs = (d.runs || []).slice(0, 5);
  if (!runs.length) {
    box.innerHTML = '<div class="dash-empty"><b>暂无运行台账</b><span>去「预览与运行」点一次干跑，这里会出现最近的执行记录。</span></div>';
    return;
  }
  box.innerHTML = runs.map(r => {
    const failed = r.failed > 0 || r.status === 'failed';
    const when = r.ended_at || r.started_at || '';
    const rel = (typeof fmtRel === 'function' && when) ? fmtRel(when) : '';
    const tasks = (r.task_names || []).slice(0, 2).join('、') || '—';
    return '<button type="button" class="dash-run" data-dash-run="' + esc(r.name) + '" data-dash-go="runs">' +
      '<span class="dash-run-ico ' + (failed ? 'bad' : 'ok') + '">' + dashSvg(failed ? 'cross' : 'check', 14) + '</span>' +
      '<span class="dash-run-main"><b>' + esc(cutText(r.name || '', 30)) + '</b><span>' + esc(cutText(tasks, 26)) + ' · ' + (Number(r.steps) || 0) + ' 步 · ' + esc(fmtBytes(r.size || 0)) + '</span></span>' +
      '<span class="dash-run-side"><em>' + esc(rel) + '</em><span class="run-tag ' + (r.live ? 'live' : 'dry') + '">' + (r.live ? '真实' : '干跑') + '</span></span>' +
    '</button>';
  }).join('');
}

function renderDashQuick() {
  const box = $('dashQuick'); if (!box) return;
  const quickStrategy = { rules: 'auto_rules', guard: 'guardrails', resources: 'resource_pools', signals: 'fatigue_signals', growth: 'growth_plan' };
  box.innerHTML = DASH_QUICK.filter(q => !quickStrategy[q.go] || dashStrategyAllowed(quickStrategy[q.go])).map(q =>
    '<button type="button" class="dash-quick-btn" data-dash-go="' + esc(q.go) + '">' +
      '<span class="dash-ico tone-' + q.tone + '">' + dashSvg(q.icon, 18) + '</span>' +
      '<span class="dash-quick-text"><b>' + esc(q.label) + '</b><em>' + esc(q.desc) + '</em></span>' +
    '</button>'
  ).join('');
}

function renderDashboard(d) {
  const sum = d.sum;
  const rows = (sum && sum.rows) || [];
  const r = dashRange();
  const rangeLabel = r.days > 0 ? '近 ' + r.days + ' 天' : '全部日期';
  if ($('dashHello')) $('dashHello').textContent = (d.iam && d.iam.authenticated && d.iam.user)
    ? ((d.iam.user.display_name || d.iam.user.username) + '，这是你的投放看板')
    : '投放看板';
  if ($('dashSub')) {
    $('dashSub').textContent = sumErrNote(d)
      ? '当前范围 · ' + (dashState.account || '全部账户') + ' · ' + rangeLabel + ' · 报表读取失败：' + sumErrNote(d)
      : '当前范围 · ' + (dashState.account || '全部账户') + ' · ' + rangeLabel + ' · 汇总花费、展示、点击、转化与回报，一眼看清投放全貌与运营信号。';
  }
  if ($('dashPills')) {
    const lastDate = rows.length ? rows.map(x => String(x.key)).sort().slice(-1)[0] : '';
    const chLabel = dashState.channel
      ? ((((d.filters && d.filters.platforms) || []).find(p => p.value === dashState.channel) || {}).label || dashState.channel)
      : '全部渠道';
    const pills = [
      '渠道：' + esc(chLabel),
      '账户：' + esc(dashState.account || '全部账户'),
      '范围：' + esc(rangeLabel + (r.since ? '（' + r.since + ' ~ ' + r.until + '）' : '')),
      'insights：' + (sum ? (Number(sum.row_count) || 0) + ' 行' : (d.sumDenied || dashRestrictedUser() ? '权限缺失' : '暂无数据')),
      '数据截至：' + esc(lastDate || '—'),
      '口径：insights 缺失不按 0 计',
    ];
    $('dashPills').innerHTML = pills.map(x => '<span class="env-pill">' + x + '</span>').join('');
  }
  renderDashAccounts(d.filters);
  renderDashChannels(d);
  renderDashBoards();
  renderDashKpis(d);
  renderDashTrend(d);
  renderDashSignals(d);
  renderDashStats(d);
  renderDashPlatforms(d);
  renderDashRanking(d);
  renderDashRuns(d);
  renderDashQuick();
  const pg = $('dashPresetGroup');
  if (pg) pg.querySelectorAll('button').forEach(b => b.classList.toggle('active', Number(b.dataset.dashPreset) === Number(dashState.preset)));
  const mg = $('dashMetricSeg');
  if (mg) mg.querySelectorAll('button').forEach(b => b.classList.toggle('active', b.dataset.dashMetric === dashState.metric));
}

function sumErrNote(d) { return d && d.sumErr ? d.sumErr : ''; }

function renderDashChannels(d) {
  const box = $('dashChannelGroup'); if (!box) return;
  const list = ((d && d.filters && d.filters.platforms) || []).filter(p => p && p.value);
  if (!list.length) { box.hidden = true; box.innerHTML = ''; return; }
  if (dashState.channel && !list.some(p => p.value === dashState.channel)) dashState.channel = '';
  const totalRows = list.reduce((s, p) => s + Number(p.rows || 0), 0);
  const cur = dashState.channel;
  const opts = [{ value: '', label: '全部渠道', rows: totalRows }].concat(list);
  box.hidden = false;
  box.innerHTML = opts.map(o =>
    '<button type="button" data-dash-channel="' + esc(o.value) + '"' + (o.value === cur ? ' class="active"' : '') + '>' +
    esc(o.label || o.value) + '</button>'
  ).join('');
}

function renderDashAccounts(filters) {
  const sel = $('dashAccount'); if (!sel) return;
  const accounts = (filters && filters.accounts) || [];
  const cur = dashState.account;
  sel.innerHTML = '<option value="">全部账户</option>' + accounts.map(a => {
    const label = a.account_id + (a.currency ? ' · ' + a.currency : '') + ' · ' + (a.rows || 0) + ' 行';
    return '<option value="' + esc(a.account_id) + '">' + esc(label) + '</option>';
  }).join('');
  if (accounts.some(a => a.account_id === cur)) sel.value = cur;
  else if (cur) { sel.insertAdjacentHTML('beforeend', '<option value="' + esc(cur) + '">' + esc(cur) + '</option>'); sel.value = cur; }
}

function bindDashboard() {
  const root = $('view-dashboard'); if (!root) return;
  root.addEventListener('click', (e) => {
    const preset = e.target.closest('[data-dash-preset]');
    if (preset) { dashState.preset = Number(preset.dataset.dashPreset) || 0; loadDashboard(); return; }
    const chan = e.target.closest('[data-dash-channel]');
    if (chan) {
      const v = chan.dataset.dashChannel || '';
      if (v !== dashState.channel) { dashState.channel = v; loadDashboard(); }
      return;
    }
    const board = e.target.closest('[data-dash-board]');
    if (board) {
      dashState.board = board.dataset.dashBoard || 'all';
      try { localStorage.setItem('overdrive.dash.board.v1', dashState.board); } catch (err) { /* ignore */ }
      applyDashBoard();
      return;
    }
    const metric = e.target.closest('[data-dash-metric]');
    if (metric) {
      dashState.metric = metric.dataset.dashMetric || 'spend';
      if (dashState.data) renderDashboard(dashState.data);
      return;
    }
    const go = e.target.closest('[data-dash-go]');
    if (go) {
      const run = e.target.closest('[data-dash-run]');
      if (run && go.dataset.dashGo === 'runs') {
        state.runSelected = run.dataset.dashRun;
        state.runFilter = 'all';
        state.runSearch = '';
        if ($('runsSearch')) $('runsSearch').value = '';
        switchView('runs');
        return;
      }
      switchView(go.dataset.dashGo);
    }
  });
  if ($('dashRefreshBtn')) $('dashRefreshBtn').addEventListener('click', loadDashboard);
  if ($('dashMetricSettingsBtn')) $('dashMetricSettingsBtn').addEventListener('click', openDashMetricSettings);
  if ($('dashAccount')) $('dashAccount').addEventListener('change', () => {
    dashState.account = $('dashAccount').value || '';
    loadDashboard();
  });
}

/* ============================ reports ============================ */

function localDate(d) {
  const p = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
}

/* ---- reports: visual analytics dashboard (vanilla canvas, offline) ---- */

const REP_METRICS = [
  { key: 'spend', label: 'Spend', cn: '消耗', fmt: v => fmtNum(v), axis: v => compactNum(v) },
  { key: 'impressions', label: 'Impressions', cn: '展示', fmt: v => fmtNum(v, 0), axis: v => compactNum(v) },
  { key: 'clicks', label: 'Clicks', cn: '点击', fmt: v => fmtNum(v, 0), axis: v => compactNum(v) },
  { key: 'ctr', label: 'CTR', cn: '点击率 %', fmt: v => fmtPct(v), axis: v => fmtNum(v, 2) + '%' },
  { key: 'cpc', label: 'CPC', cn: '单次点击成本', fmt: v => fmtNum(v, 2), axis: v => fmtNum(v, 2) },
  { key: 'conversions', label: 'Conversions', cn: '转化数', fmt: v => fmtNum(v), axis: v => compactNum(v) },
  { key: 'cpa', label: 'CPA', cn: '单次转化成本', fmt: v => fmtNum(v, 2), axis: v => fmtNum(v, 2) },
  { key: 'roas', label: 'ROAS', cn: '广告花费回报', fmt: v => fmtRatio(v), axis: v => fmtNum(v, 2) },
  { key: 'revenue', label: 'Revenue', cn: '收入', fmt: v => fmtNum(v), axis: v => compactNum(v) },
];
const REP_GOOD_DIR = { impressions: 'up', clicks: 'up', ctr: 'up', conversions: 'up', roas: 'up', revenue: 'up', cpc: 'down', cpa: 'down', spend: null };
const REP_KPI_DEFS = [
  { key: 'spend', label: 'Spend', cn: '消耗', fmt: v => fmtNum(v) },
  { key: 'impressions', label: 'Impressions', cn: '展示', fmt: v => fmtNum(v, 0) },
  { key: 'clicks', label: 'Clicks', cn: '点击', fmt: v => fmtNum(v, 0) },
  { key: 'ctr', label: 'CTR', cn: '点击率', fmt: v => fmtPct(v) },
  { key: 'cpc', label: 'CPC', cn: '单次点击成本', fmt: v => fmtNum(v, 2) },
  { key: 'conversions', label: 'Conversions', cn: '转化', fmt: v => fmtNum(v) },
  { key: 'cpa', label: 'CPA', cn: '单次转化成本', fmt: v => fmtNum(v, 2) },
  { key: 'roas', label: 'ROAS', cn: '广告花费回报', fmt: v => fmtRatio(v) },
];
const REP_COLUMNS = [
  { key: 'name', label: '维度' },
  { key: 'spend', label: 'Spend 消耗', tip: 'Spend：消耗花费' },
  { key: 'impressions', label: 'Impressions 展示', tip: 'Impressions：展示次数' },
  { key: 'clicks', label: 'Clicks 点击', tip: 'Clicks：点击次数' },
  { key: 'ctr', label: 'CTR', tip: 'CTR：点击率 Click-Through Rate' },
  { key: 'cpc', label: 'CPC', tip: 'CPC：单次点击成本 Cost Per Click' },
  { key: 'conversions', label: 'Conversions 转化', tip: 'Conversions：转化数' },
  { key: 'cpa', label: 'CPA', tip: 'CPA：单次转化成本 Cost Per Action' },
  { key: 'roas', label: 'ROAS', tip: 'ROAS：广告花费回报 Return On Ad Spend' },
  { key: 'revenue', label: 'Revenue 收入', tip: 'Revenue：收入' },
];
const repState = {
  data: null, prevTotals: null, filters: { accounts: [], campaigns: [] }, filtersLoaded: false,
  group: 'date', metric: 'spend', kind: 'trend', sortKey: 'name', sortDir: 'desc',
  search: '', preset: 7, chart: null, hover: null, reqSeq: 0,
};

function fmtNum(n, digits) {
  if (n === null || n === undefined || Number.isNaN(Number(n))) return '-';
  return Number(n).toLocaleString('zh-CN', { maximumFractionDigits: digits ?? 2 });
}
function fmtPct(n) { return (n === null || n === undefined) ? '-' : (Number(n).toFixed(2) + '%'); }
function fmtRatio(n) { return (n === null || n === undefined) ? '-' : Number(n).toFixed(2); }
function compactNum(v) {
  const n = Number(v) || 0;
  const abs = Math.abs(n);
  if (abs >= 1e8) return (n / 1e8).toFixed(1).replace(/\.0$/, '') + '亿';
  if (abs >= 1e4) return (n / 1e4).toFixed(1).replace(/\.0$/, '') + '万';
  return fmtNum(n, abs < 10 && !Number.isInteger(n) ? 2 : 0);
}
function repMetric(key) { return REP_METRICS.find(m => m.key === key) || REP_METRICS[0]; }
function repAddDays(iso, n) {
  const [y, m, d] = String(iso).split('-').map(Number);
  const dt = new Date(y, m - 1, d);
  dt.setDate(dt.getDate() + n);
  return localDate(dt);
}
function repDiffDays(a, b) {
  const pa = String(a).split('-').map(Number), pb = String(b).split('-').map(Number);
  return Math.round((Date.UTC(pb[0], pb[1] - 1, pb[2]) - Date.UTC(pa[0], pa[1] - 1, pa[2])) / 86400000);
}
function repWeekday(iso) {
  const [y, m, d] = String(iso).split('-').map(Number);
  if (!y) return '';
  return '周' + '日一二三四五六'[new Date(y, m - 1, d).getDay()];
}

function repSearchRows() {
  const d = repState.data;
  if (!d) return [];
  const all = d.rows || [];
  const kw = repState.search.trim().toLowerCase();
  if (!kw) return all.slice();
  return all.filter(r => `${r.name || ''} ${r.key || ''} ${r.account_id || ''} ${r.currency || ''}`.toLowerCase().includes(kw));
}

function syncReportControls() {
  const preset = $('repPresetGroup');
  const presetKey = repState.preset === 0 ? 'all' : String(repState.preset);
  if (preset) preset.querySelectorAll('button').forEach(b => b.classList.toggle('active', presetKey === b.dataset.repPreset));
  const gs = $('repGroupSeg');
  if (gs) gs.querySelectorAll('button').forEach(b => b.classList.toggle('active', b.dataset.repGroup === repState.group));
  const kind = $('repKindToggle');
  if (kind) {
    kind.hidden = repState.group !== 'date';
    kind.querySelectorAll('button').forEach(b => b.classList.toggle('active', b.dataset.repKind === repState.kind));
  }
  const chips = $('repMetrics');
  if (chips) chips.querySelectorAll('button').forEach(b => b.classList.toggle('active', b.dataset.repMetric === repState.metric));
  document.querySelectorAll('#repKpis .rep-kpi').forEach(b => b.classList.toggle('active', b.dataset.repKpi === repState.metric));
}

function ensureReportUi() {
  const chips = $('repMetrics');
  if (chips && chips.dataset.ready !== '1') {
    chips.innerHTML = REP_METRICS.map(m =>
      `<button type="button" class="rep-mchip" data-rep-metric="${esc(m.key)}"><b>${esc(m.label)}</b><em>${esc(m.cn)}</em></button>`).join('');
    chips.dataset.ready = '1';
  }
  syncReportControls();
}

function reportQuery() {
  const q = new URLSearchParams();
  q.set('group_by', repState.group);
  if ($('repSince').value) q.set('since', $('repSince').value);
  if ($('repUntil').value) q.set('until', $('repUntil').value);
  const acc = $('repAccount')?.value || '';
  if (acc) q.set('account_id', acc);
  const camp = $('repCampaignSelect')?.value || '';
  if (camp) q.set('entity_id', camp);
  const pf = $('repPlatform')?.value || '';
  if (pf) q.set('platform', pf);
  return q;
}

function renderCampaignOptions(reset) {
  const sel = $('repCampaignSelect');
  if (!sel) return;
  const cur = sel.value;
  const acc = $('repAccount')?.value || '';
  const pf = $('repPlatform')?.value || '';
  const camps = (repState.filters.campaigns || []).filter(c =>
    (!acc || c.account_id === acc) && (!pf || (c.platform || 'facebook') === pf));
  sel.innerHTML = '<option value="">全部系列</option>' + camps.map(c =>
    `<option value="${esc(c.entity_id)}">${esc(c.name)}${acc ? '' : ' · ' + esc(c.account_id)}</option>`).join('');
  sel.value = (!reset && [...sel.options].some(o => o.value === cur)) ? cur : '';
}

async function loadReportFilters() {
  try {
    const d = await api('/api/reports/filters');
    repState.filters = { accounts: d.accounts || [], campaigns: d.campaigns || [], platforms: d.platforms || [] };
    repState.filtersLoaded = true;
    const pfSel = $('repPlatform');
    if (pfSel) {
      const curPf = pfSel.value;
      pfSel.innerHTML = '<option value="">全部渠道</option>' + repState.filters.platforms.map(p =>
        `<option value="${esc(p.value)}">${esc(p.name || p.label)}${p.rows ? `（${esc(p.rows)} 行）` : ''}</option>`).join('');
      pfSel.value = [...pfSel.options].some(o => o.value === curPf) ? curPf : '';
    }
    const accSel = $('repAccount');
    const cur = accSel.value;
    accSel.innerHTML = '<option value="">全部账户</option>' + repState.filters.accounts.map(a =>
      `<option value="${esc(a.account_id)}">${esc(a.account_id)} · ${esc(a.currency || 'USD')}（${esc(a.rows)} 行）</option>`).join('');
    accSel.value = [...accSel.options].some(o => o.value === cur) ? cur : '';
    renderCampaignOptions();
  } catch (e) { /* 筛选下拉降级为全部，不影响报表读取 */ }
}

function deltaHtml(cur, prev, key) {
  if (cur === null || cur === undefined || prev === null || prev === undefined) return '<span class="rep-delta flat">—</span>';
  const c = Number(cur), p = Number(prev);
  if (!Number.isFinite(c) || !Number.isFinite(p)) return '<span class="rep-delta flat">—</span>';
  if (p === 0) return `<span class="rep-delta flat">${c === 0 ? '—' : '上期 0'}</span>`;
  const pct = (c - p) / Math.abs(p) * 100;
  const dir = pct > 0.05 ? 'up' : (pct < -0.05 ? 'down' : 'flat');
  if (dir === 'flat') return '<span class="rep-delta flat">→ 0.0% <em>较上期</em></span>';
  const good = REP_GOOD_DIR[key];
  let tone = 'neutral';
  if (good === 'up') tone = dir === 'up' ? 'good' : 'bad';
  else if (good === 'down') tone = dir === 'down' ? 'good' : 'bad';
  return `<span class="rep-delta ${dir} ${tone}">${dir === 'up' ? '↑' : '↓'} ${Math.abs(pct).toFixed(1)}% <em>较上期</em></span>`;
}

function renderReportKpis() {
  const el = $('repKpis');
  if (!el) return;
  const d = repState.data;
  if (!d) { el.innerHTML = ''; return; }
  const t = d.totals || {};
  const prev = repState.prevTotals;
  el.innerHTML = REP_KPI_DEFS.map(def => {
    const val = t[def.key];
    const show = (val === null || val === undefined) ? '—' : def.fmt(val);
    const delta = prev ? deltaHtml(val, prev[def.key], def.key) : '<span class="rep-delta flat">—</span>';
    return `<button type="button" class="rep-kpi${repState.metric === def.key ? ' active' : ''}" data-rep-kpi="${esc(def.key)}">
      <span class="rep-kpi-label"><b>${esc(def.label)}</b><em>${esc(def.cn)}</em></span>
      <span class="rep-kpi-val">${esc(show)}</span>
      ${delta}
    </button>`;
  }).join('');
}

function renderRepInsights() {
  const el = $('repInsights');
  if (!el) return;
  const rows = repSearchRows();
  if (!rows.length) { el.innerHTML = ''; return; }
  const pick = (key, dir) => rows.reduce((best, r) => {
    const v = r[key];
    if (v === null || v === undefined || !Number.isFinite(Number(v))) return best;
    if (!best) return r;
    const bv = Number(best[key]);
    return (dir > 0 ? Number(v) > bv : Number(v) < bv) ? r : best;
  }, null);
  const topSpend = pick('spend', 1), topRoas = pick('roas', 1), lowCpa = pick('cpa', -1);
  const items = [];
  if (topSpend) items.push(['Spend 最高', topSpend.name || topSpend.key, fmtNum(topSpend.spend)]);
  if (topRoas) items.push(['ROAS 最高', topRoas.name || topRoas.key, fmtRatio(topRoas.roas)]);
  if (lowCpa) items.push(['CPA 最低', lowCpa.name || lowCpa.key, fmtNum(lowCpa.cpa, 2)]);
  el.innerHTML = items.map(([k, n, v]) =>
    `<span class="rep-insight"><em>${esc(k)}</em><b>${esc(n)}</b><span>${esc(v)}</span></span>`).join('');
}

function renderReportHead() {
  const head = $('repHead');
  if (!head) return;
  head.innerHTML = '<tr>' + REP_COLUMNS.map(c => {
    const isNum = c.key !== 'name';
    const active = repState.sortKey === c.key;
    const cls = [isNum ? 'td-num' : '', 'th-sort', active ? (repState.sortDir === 'asc' ? 'sort-asc' : 'sort-desc') : ''].filter(Boolean).join(' ');
    const tip = c.tip ? ` title="${esc(c.tip)}"` : '';
    return `<th class="${cls}" data-rep-sort="${esc(c.key)}"${tip}>${esc(c.label)}</th>`;
  }).join('') + '</tr>';
}

function repFilteredSortedRows() {
  const rows = repSearchRows();
  const key = repState.sortKey, dir = repState.sortDir === 'asc' ? 1 : -1;
  const valOf = (r) => key === 'key' ? String(r.key ?? '') : (key === 'name' ? String(r.name ?? r.key ?? '') : r[key]);
  rows.sort((a, b) => {
    const va = valOf(a), vb = valOf(b);
    const aNil = va === null || va === undefined || va === '';
    const bNil = vb === null || vb === undefined || vb === '';
    if (aNil || bNil) return aNil === bNil ? 0 : (aNil ? 1 : -1);
    if (typeof va === 'number' || typeof vb === 'number') return (Number(va) - Number(vb)) * dir;
    return String(va).localeCompare(String(vb), 'zh-CN') * dir;
  });
  return rows;
}

function renderReportTable() {
  const d = repState.data;
  const body = $('repBody');
  if (!body) return;
  if (!d) { body.innerHTML = ''; $('repCount').textContent = ''; return; }
  const rows = repFilteredSortedRows();
  const total = (d.rows || []).length;
  const dimName = ({ date: '日期', campaign: '广告系列', account: '账户', project: '项目', optimizer: '优化师', department: '部门' })[d.group_by] || d.group_by;
  const orgDim = { project: '项目', optimizer: '优化师', department: '部门' }[d.group_by] || '';
  $('repCount').textContent = total ? `共 ${rows.length}${rows.length !== total ? ' / ' + total : ''} 行 · 统计维度：${dimName}${orgDim ? `（按名称中的 ${d.group_by === 'project' ? '#' : d.group_by === 'optimizer' ? '@' : '$'}${orgDim} 标记聚合，未标注归入 (未标注)）` : ''}` : '';
  if (!rows.length) {
    const pf = $('repPlatform')?.value || '';
    let emptyTitle = '当前筛选条件下暂无数据';
    let emptyHint = '调整日期范围，或点击上方「生成演示数据」/「同步真实数据」。';
    if (total) {
      emptyTitle = '没有符合搜索条件的行';
      emptyHint = '清空搜索框即可恢复全部数据。';
    } else if (pf && pf !== 'facebook') {
      emptyTitle = '该渠道暂无报表数据';
      emptyHint = '当前只有 Meta 数据；该渠道接入并同步后，数据会自动出现在这里。';
    }
    body.innerHTML = `<tr><td colspan="10"><div class="rep-empty"><b>${esc(emptyTitle)}</b><span>${esc(emptyHint)}</span></div></td></tr>`;
    return;
  }
  const maxSpend = Math.max(1, ...rows.map(r => Number(r.spend) || 0));
  const num = (v, fn) => (v === null || v === undefined) ? '<span class="muted">—</span>' : esc(fn(v));
  body.innerHTML = rows.map(r => {
    let sub = '';
    if (d.group_by === 'date') sub = `<span class="rep-dim-sub">${esc(repWeekday(r.key))}</span>`;
    else if (d.group_by === 'campaign') sub = `<span class="rep-dim-sub mono">${esc(r.key || '')} · ${esc(r.account_id || '')}</span>`;
    else if (orgDim) sub = `<span class="rep-dim-sub">${esc(r.key === '(未标注)' ? '未标注标记' : orgDim + '标记')}${r.account_id ? ' · ' + esc(r.account_id) : ''}</span>`;
    else sub = `<span class="rep-dim-sub">${esc(r.currency || 'USD')}</span>`;
    const pct = Math.max(2, Math.round((Number(r.spend) || 0) / maxSpend * 100));
    return `<tr>
      <td class="rep-dim"><b>${esc(r.name || r.key || '—')}</b>${sub}</td>
      <td class="td-num"><div class="rep-spend"><span>${num(r.spend, v => fmtNum(v))}</span><i class="rep-mini"><b style="width:${pct}%"></b></i></div></td>
      <td class="td-num">${num(r.impressions, v => fmtNum(v, 0))}</td>
      <td class="td-num">${num(r.clicks, v => fmtNum(v, 0))}</td>
      <td class="td-num">${num(r.ctr, v => fmtPct(v))}</td>
      <td class="td-num">${num(r.cpc, v => fmtNum(v, 2))}</td>
      <td class="td-num">${num(r.conversions, v => fmtNum(v))}</td>
      <td class="td-num">${num(r.cpa, v => fmtNum(v, 2))}</td>
      <td class="td-num">${num(r.roas, v => fmtRatio(v))}</td>
      <td class="td-num">${num(r.revenue, v => fmtNum(v))}</td>
    </tr>`;
  }).join('');
}

/* ---- canvas chart ---- */

function repThemeColors() {
  const cs = getComputedStyle(document.documentElement);
  const v = (n, fb) => ((cs.getPropertyValue(n) || '').trim() || fb);
  return {
    text: v('--text', '#0b1220'), muted: v('--muted', '#64748b'),
    grid: v('--line', 'rgba(120,130,150,.18)'), strong: v('--line-strong', 'rgba(120,130,150,.3)'),
    accent: v('--accent', '#007aff'), accent2: v('--accent-2', '#5e5ce6'),
    card: v('--glass-strong', 'rgba(255,255,255,.86)'),
  };
}
function repAlpha(color, a) {
  const c = String(color || '').trim();
  if (c.startsWith('#')) {
    let h = c.slice(1);
    if (h.length === 3) h = h.split('').map(x => x + x).join('');
    const n = parseInt(h.slice(0, 6), 16);
    if (Number.isFinite(n)) return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${a})`;
  }
  const m = c.match(/rgba?\(([^)]+)\)/);
  if (m) { const p = m[1].split(',').map(parseFloat); return `rgba(${p[0]}, ${p[1]}, ${p[2]}, ${a})`; }
  return `rgba(0, 122, 255, ${a})`;
}
function repFont(size, weight) { return `${weight || 500} ${size}px -apple-system, "SF Pro Text", "PingFang SC", "Microsoft YaHei", sans-serif`; }
function repRoundRect(ctx, x, y, w, h, r) {
  const rr = Math.max(0, Math.min(r, Math.abs(w) / 2, Math.abs(h) / 2));
  ctx.beginPath();
  ctx.moveTo(x + rr, y);
  ctx.lineTo(x + w - rr, y); ctx.arcTo(x + w, y, x + w, y + rr, rr);
  ctx.lineTo(x + w, y + h - rr); ctx.arcTo(x + w, y + h, x + w - rr, y + h, rr);
  ctx.lineTo(x + rr, y + h); ctx.arcTo(x, y + h, x, y + h - rr, rr);
  ctx.lineTo(x, y + rr); ctx.arcTo(x, y, x + rr, y, rr);
  ctx.closePath();
}
function repTruncate(ctx, text, maxW) {
  const s = String(text ?? '');
  if (ctx.measureText(s).width <= maxW) return s;
  let lo = 0, hi = s.length;
  while (lo < hi) { const mid = (lo + hi + 1) >> 1; if (ctx.measureText(s.slice(0, mid) + '…').width <= maxW) lo = mid; else hi = mid - 1; }
  return s.slice(0, Math.max(1, lo)) + '…';
}
function repNiceStep(x) {
  if (!(x > 0)) return 1;
  const exp = Math.floor(Math.log10(x));
  const f = x / Math.pow(10, exp);
  const nf = f <= 1 ? 1 : f <= 2 ? 2 : f <= 2.5 ? 2.5 : f <= 5 ? 5 : 10;
  return nf * Math.pow(10, exp);
}

function updateReportChartHeading() {
  const m = repMetric(repState.metric);
  $('repChartTitle').textContent = repState.group === 'date' ? `${m.label} ${m.cn}趋势` : `${m.label} ${m.cn}排行`;
  const repDimLabel = { campaign: '广告系列', account: '广告账户', project: '项目', optimizer: '优化师', department: '部门' }[repState.group] || '维度';
  $('repChartSub').textContent = repState.group === 'date'
    ? `按日期每日走势 · 悬停查看数值`
    : `按${repDimLabel}对比 · 最多显示前 12 项${['project', 'optimizer', 'department'].includes(repState.group) ? '（按名称标记聚合）' : ''}`;
  const kind = $('repKindToggle');
  if (kind) kind.hidden = repState.group !== 'date';
}

function drawReportChart() {
  const canvas = $('repChart'), wrap = $('repChartWrap'), tip = $('repTip');
  if (!canvas || !wrap) return;
  const W = Math.max(280, Math.round(wrap.clientWidth || 640));
  const H = Math.max(220, Math.round(wrap.clientHeight || 300));
  const dpr = window.devicePixelRatio || 1;
  canvas.width = Math.round(W * dpr); canvas.height = Math.round(H * dpr);
  canvas.style.width = W + 'px'; canvas.style.height = H + 'px';
  const ctx = canvas.getContext('2d');
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, W, H);
  const th = repThemeColors();
  const m = repMetric(repState.metric);
  const d = repState.data;
  const rows = repSearchRows();
  const note = $('repChartNote');
  repState.chart = null;
  if (tip) tip.hidden = true;
  const emptyMsg = (msg) => {
    ctx.fillStyle = th.muted; ctx.font = repFont(13); ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
    ctx.fillText(msg, W / 2, H / 2);
    if (note) note.textContent = '';
  };
  if (!d) { emptyMsg('正在读取报表数据…'); return; }
  if (!rows.length) { emptyMsg((d.rows || []).length ? '没有符合搜索条件的数据' : '当前筛选条件下没有数据，调整日期或点击「生成演示数据」'); return; }

  if (d.group_by === 'date') {
    const items = rows.slice().sort((a, b) => String(a.key).localeCompare(String(b.key)))
      .map(r => ({ name: String(r.name || r.key), sub: repWeekday(r.key), value: r[m.key], row: r }));
    const nums = items.map(it => (it.value === null || it.value === undefined || !Number.isFinite(Number(it.value))) ? null : Number(it.value));
    if (!nums.some(v => v !== null)) { emptyMsg(`当前数据没有 ${m.label} 数值（例如还没有转化时的 CPA）`); return; }
    const vals = nums.map(v => (v === null ? 0 : Math.max(0, v)));
    const maxVal = Math.max(...vals, 0);
    const step = repNiceStep(maxVal / 4 || 1);
    const top = Math.max(step, Math.ceil(maxVal / step) * step);
    const pad = { l: 56, r: 18, t: 16, b: 30 };
    const plotW = W - pad.l - pad.r, plotH = H - pad.t - pad.b;
    const baseY = pad.t + plotH;
    const n = items.length;
    const xAt = (i) => n === 1 ? pad.l + plotW / 2 : pad.l + plotW * (i / (n - 1));
    const yAt = (v) => baseY - plotH * Math.min(1, Math.max(0, v / top));
    // grid + y ticks
    ctx.font = repFont(11);
    ctx.textBaseline = 'middle';
    for (let k = 0; k <= 4; k++) {
      const y = baseY - plotH * k / 4;
      ctx.strokeStyle = th.grid; ctx.lineWidth = 1;
      ctx.beginPath(); ctx.moveTo(pad.l, Math.round(y) + 0.5); ctx.lineTo(W - pad.r, Math.round(y) + 0.5); ctx.stroke();
      ctx.fillStyle = th.muted; ctx.textAlign = 'right';
      ctx.fillText(m.axis(top * k / 4), pad.l - 9, y);
    }
    // x labels
    ctx.fillStyle = th.muted; ctx.textAlign = 'center'; ctx.textBaseline = 'top';
    const every = Math.max(1, Math.ceil(n / Math.max(2, Math.floor(plotW / 76))));
    items.forEach((it, i) => {
      if (i % every !== 0 && i !== n - 1) return;
      const x = Math.min(W - pad.r - 18, Math.max(pad.l + 18, xAt(i)));
      ctx.fillText(it.sub || it.name, x, baseY + 10);
    });
    const pts = [];
    const useBar = repState.kind === 'bar';
    if (useBar) {
      const band = plotW / n;
      const barW = Math.max(6, Math.min(30, band * 0.56));
      items.forEach((it, i) => {
        const v = nums[i];
        const cx = pad.l + band * (i + 0.5);
        let topY = baseY - 2;
        if (v !== null) {
          const h = Math.max(2, plotH * Math.min(1, Math.max(0, v) / top));
          topY = baseY - h;
          const hot = repState.hover === i;
          const grad = ctx.createLinearGradient(0, topY, 0, baseY);
          grad.addColorStop(0, hot ? th.accent2 : th.accent);
          grad.addColorStop(1, hot ? th.accent : th.accent2);
          ctx.fillStyle = grad;
          ctx.globalAlpha = repState.hover === null || hot ? 1 : 0.55;
          repRoundRect(ctx, cx - barW / 2, topY, barW, h, 5); ctx.fill();
          ctx.globalAlpha = 1;
        }
        pts.push({ idx: i, band: [pad.l + band * i, pad.l + band * (i + 1)], px: cx, py: topY });
      });
      repState.chart = { kind: 'vbar', pts, items, W, H };
    } else {
      const drawSmooth = (seg) => {
        ctx.moveTo(seg[0].x, seg[0].y);
        if (seg.length === 2) { ctx.lineTo(seg[1].x, seg[1].y); return; }
        for (let j = 1; j < seg.length - 1; j++) {
          const p = seg[j], q = seg[j + 1];
          ctx.quadraticCurveTo(p.x, p.y, (p.x + q.x) / 2, (p.y + q.y) / 2);
        }
        const last = seg[seg.length - 1], prev = seg[seg.length - 2];
        ctx.quadraticCurveTo(prev.x, prev.y, last.x, last.y);
      };
      const segs = []; let cur = [];
      nums.forEach((v, i) => {
        if (v === null) { if (cur.length) { segs.push(cur); cur = []; } return; }
        cur.push({ x: xAt(i), y: yAt(Math.max(0, v)), idx: i });
      });
      if (cur.length) segs.push(cur);
      segs.forEach(seg => {
        ctx.beginPath(); drawSmooth(seg);
        ctx.lineTo(seg[seg.length - 1].x, baseY);
        ctx.lineTo(seg[0].x, baseY);
        ctx.closePath();
        const grad = ctx.createLinearGradient(0, pad.t, 0, baseY);
        grad.addColorStop(0, repAlpha(th.accent, 0.26));
        grad.addColorStop(1, repAlpha(th.accent, 0.02));
        ctx.fillStyle = grad; ctx.fill();
      });
      segs.forEach(seg => {
        ctx.beginPath(); drawSmooth(seg);
        ctx.strokeStyle = th.accent; ctx.lineWidth = 2.6; ctx.lineJoin = 'round'; ctx.lineCap = 'round';
        ctx.shadowColor = repAlpha(th.accent, 0.26); ctx.shadowBlur = 10; ctx.shadowOffsetY = 4;
        ctx.stroke();
        ctx.shadowColor = 'transparent'; ctx.shadowBlur = 0; ctx.shadowOffsetY = 0;
      });
      segs.flat().forEach(p => {
        const hot = repState.hover === p.idx;
        if (hot) {
          ctx.strokeStyle = repAlpha(th.accent, 0.42); ctx.lineWidth = 1; ctx.setLineDash([4, 4]);
          ctx.beginPath(); ctx.moveTo(p.x, pad.t); ctx.lineTo(p.x, baseY); ctx.stroke(); ctx.setLineDash([]);
          ctx.fillStyle = repAlpha(th.accent, 0.14);
          ctx.beginPath(); ctx.arc(p.x, p.y, 10, 0, Math.PI * 2); ctx.fill();
        }
        const r = hot ? 5 : 3.5;
        ctx.fillStyle = th.card; ctx.beginPath(); ctx.arc(p.x, p.y, r, 0, Math.PI * 2); ctx.fill();
        ctx.lineWidth = 2.2; ctx.strokeStyle = th.accent; ctx.beginPath(); ctx.arc(p.x, p.y, r, 0, Math.PI * 2); ctx.stroke();
        pts.push({ idx: p.idx, x: p.x, y: p.y, px: p.x, py: p.y });
      });
      repState.chart = { kind: 'line', pts, items, W, H };
    }
    if (note) note.textContent = `共 ${n} 个数据点 · 指标：${m.label}（${m.cn}）· 悬停查看具体数值`;
    return;
  }

  // ranking bars (campaign / account)
  const all = rows.slice().sort((a, b) => {
    const an = (a[m.key] === null || a[m.key] === undefined) ? -Infinity : Number(a[m.key]);
    const bn = (b[m.key] === null || b[m.key] === undefined) ? -Infinity : Number(b[m.key]);
    return bn - an;
  });
  const top = all.slice(0, 12).map(r => ({ name: String(r.name || r.key), sub: String(r.account_id || r.key), value: r[m.key], row: r }));
  if (!top.some(it => it.value !== null && it.value !== undefined && Number.isFinite(Number(it.value)))) {
    emptyMsg(`当前数据没有 ${m.label} 数值`); return;
  }
  const maxVal = Math.max(1e-9, ...top.map(it => { const v = Number(it.value); return Number.isFinite(v) && v > 0 ? v : 0; }));
  const labelW = Math.min(210, Math.max(104, W * 0.24));
  const valW = 88;
  const x0 = 12 + labelW + 10;
  const barMaxW = Math.max(40, W - x0 - valW - 12);
  const n = top.length;
  const padTop = 8, rowH = (H - 16) / n;
  const pts = [];
  ctx.textBaseline = 'middle';
  top.forEach((it, i) => {
    const cy = padTop + rowH * (i + 0.5);
    const barH = Math.max(8, Math.min(18, rowH * 0.52));
    const has = it.value !== null && it.value !== undefined && Number.isFinite(Number(it.value));
    const hot = repState.hover === i;
    const y0 = padTop + rowH * i, y1 = y0 + rowH;
    ctx.font = repFont(12, hot ? 620 : 500);
    ctx.fillStyle = has ? (hot ? th.text : th.text) : th.muted;
    ctx.textAlign = 'right';
    ctx.fillText(repTruncate(ctx, it.name, labelW), 12 + labelW, cy);
    ctx.fillStyle = repAlpha(th.strong, 0.2);
    repRoundRect(ctx, x0, cy - barH / 2, barMaxW, barH, barH / 2); ctx.fill();
    if (has) {
      const bw = Math.max(3, barMaxW * Math.min(1, Math.max(0, Number(it.value)) / maxVal));
      const grad = ctx.createLinearGradient(x0, 0, x0 + barMaxW, 0);
      grad.addColorStop(0, hot ? th.accent2 : th.accent);
      grad.addColorStop(1, th.accent2);
      ctx.fillStyle = grad;
      ctx.globalAlpha = repState.hover === null || hot ? 1 : 0.55;
      repRoundRect(ctx, x0, cy - barH / 2, bw, barH, barH / 2); ctx.fill();
      ctx.globalAlpha = 1;
    }
    ctx.font = repFont(12, 650);
    ctx.fillStyle = has ? th.text : th.muted;
    ctx.textAlign = 'left';
    ctx.fillText(has ? m.fmt(Number(it.value)) : '—', x0 + barMaxW + 10, cy);
    pts.push({ idx: i, y0, y1, px: x0 + 36, py: cy });
  });
  repState.chart = { kind: 'rank', pts, items: top, W, H };
  if (note) note.textContent = all.length > 12
    ? `共 ${all.length} 项，图中仅显示 ${m.label} 前 12 项，其余请查看下方明细报表。`
    : `共 ${all.length} 项 · 指标：${m.label}（${m.cn}）· 悬停查看具体数值`;
}

function repShowTip(idx, px, py) {
  const tip = $('repTip');
  if (!tip) return;
  const ch = repState.chart;
  if (idx === null || idx === undefined || !ch || !ch.items) { tip.hidden = true; return; }
  const it = ch.items[idx];
  if (!it) { tip.hidden = true; return; }
  const m = repMetric(repState.metric);
  const has = it.value !== null && it.value !== undefined && Number.isFinite(Number(it.value));
  tip.innerHTML = `<b>${esc(it.name)}</b>${it.sub ? `<em>${esc(it.sub)}</em>` : ''}<span>${esc(m.label)} ${esc(m.cn)}：<strong>${has ? esc(m.fmt(Number(it.value))) : '—'}</strong></span>`;
  tip.hidden = false;
  const tw = tip.offsetWidth, thh = tip.offsetHeight;
  const left = Math.max(6, Math.min(ch.W - tw - 6, px - tw / 2));
  let top = py - thh - 12;
  if (top < 6) top = Math.min(ch.H - thh - 6, py + 16);
  tip.style.left = Math.round(left) + 'px';
  tip.style.top = Math.round(top) + 'px';
}

function repChartMove(e) {
  const canvas = $('repChart');
  const ch = repState.chart;
  if (!ch || !ch.pts) return;
  const rect = canvas.getBoundingClientRect();
  const x = e.clientX - rect.left, y = e.clientY - rect.top;
  let idx = null;
  if (ch.kind === 'rank') {
    const p = ch.pts.find(p => y >= p.y0 && y < p.y1);
    idx = p ? p.idx : null;
  } else if (ch.kind === 'vbar') {
    const p = ch.pts.find(p => x >= p.band[0] && x < p.band[1]);
    idx = p ? p.idx : null;
  } else {
    let best = null, bd = 46;
    ch.pts.forEach(p => { const dd = Math.abs(p.x - x); if (dd <= bd) { bd = dd; best = p; } });
    idx = best ? best.idx : null;
  }
  if (idx !== repState.hover) { repState.hover = idx; drawReportChart(); }
  const p = idx === null ? null : ((repState.chart && repState.chart.pts) || []).find(q => q.idx === idx);
  if (p) repShowTip(idx, p.px, p.py); else repShowTip(null);
}
function repChartLeave() {
  if (repState.hover !== null) { repState.hover = null; drawReportChart(); }
  repShowTip(null);
}

function renderReportAll() {
  renderReportKpis();
  renderRepInsights();
  ensureReportUi();
  updateReportChartHeading();
  renderReportHead();
  renderReportTable();
  drawReportChart();
}

function setRepMetric(key) {
  if (!REP_METRICS.some(m => m.key === key)) return;
  repState.metric = key;
  repState.hover = null;
  syncReportControls();
  updateReportChartHeading();
  drawReportChart();
}

async function loadReports() {
  ensureReportUi();
  if (!repState.filtersLoaded) loadReportFilters();
  const seq = ++repState.reqSeq;
  const q = reportQuery();
  try {
    const d = await api('/api/reports/summary?' + q.toString());
    if (seq !== repState.reqSeq) return;
    repState.data = d;
    $('repExportLink').href = '/api/reports/export?' + q.toString();
    repState.prevTotals = null;
    const since = $('repSince').value, until = $('repUntil').value;
    if (since && until && repDiffDays(since, until) >= 0) {
      const len = repDiffDays(since, until) + 1;
      const pq = new URLSearchParams(q);
      pq.set('since', repAddDays(since, -len));
      pq.set('until', repAddDays(since, -1));
      try {
        const prev = await api('/api/reports/summary?' + pq.toString());
        if (seq !== repState.reqSeq) return;
        // 上期没有数据时不得把 0 当作对比基准（缺失=unavailable，不当 0）
        repState.prevTotals = (Number(prev.row_count) > 0) ? (prev.totals || null) : null;
      } catch (e) { repState.prevTotals = null; }
    }
    renderReportAll();
  } catch (e) {
    if (seq !== repState.reqSeq) return;
    repState.data = null; repState.prevTotals = null; repState.chart = null;
    $('repKpis').innerHTML = `<div class="plan-alert danger" style="grid-column:1/-1"><b>报表读取失败</b><span>${esc(e.message)}</span></div>`;
    $('repInsights').innerHTML = '';
    renderReportHead();
    $('repBody').innerHTML = `<tr><td colspan="10"><div class="rep-empty"><b>报表读取失败</b><span>${esc(e.message)}</span></div></td></tr>`;
    $('repCount').textContent = '';
    drawReportChart();
  }
}

function applyRepPreset(days) {
  repState.preset = days;
  const today = new Date();
  if (days === 0) { $('repSince').value = ''; $('repUntil').value = ''; }
  else {
    $('repUntil').value = localDate(today);
    $('repSince').value = repAddDays(localDate(today), -(days - 1));
  }
  syncReportControls();
  loadReports();
}

async function reportDemo() {
  show('repMsg', '正在生成 7 天演示数据…');
  try {
    const d = await post('/api/reports/demo', { days: 7 });
    show('repMsg', `已生成演示数据 ${d.written} 行（7 天）`);
    await loadReportFilters();
    await loadReports();
  } catch (e) { show('repMsg', e.message, true); }
}

async function reportSync() {
  if (!$('repLive').checked) { show('repMsg', '同步真实数据需要勾选「真实连接（live）」', true); return; }
  const account = ($('repAccount')?.value || '').trim();
  if (!account) { show('repMsg', '请先在上方「广告账户」中选择具体账户（不能是全部账户）', true); return; }
  if (!$('repSince').value || !$('repUntil').value) { show('repMsg', '请选择开始和结束日期（预设「全部」时需手动选日期）', true); return; }
  show('repMsg', '正在从 Meta Insights 同步…');
  try {
    const d = await post('/api/reports/sync', {
      account_id: account, since: $('repSince').value, until: $('repUntil').value, live: true,
    });
    show('repMsg', `同步完成：${d.synced} 行`);
    await loadReportFilters();
    await loadReports();
  } catch (e) { show('repMsg', '同步失败：' + e.message, true); }
}

function bindReports() {
  const today = new Date();
  $('repUntil').value = localDate(today);
  $('repSince').value = repAddDays(localDate(today), -6);
  repState.preset = 7;
  ensureReportUi();
  $('repRefreshBtn').addEventListener('click', () => loadReports());
  $('repDemoBtn').addEventListener('click', reportDemo);
  $('repSyncBtn').addEventListener('click', reportSync);
  $('repPresetGroup').addEventListener('click', (e) => {
    const b = e.target.closest('[data-rep-preset]');
    if (b) applyRepPreset(b.dataset.repPreset === 'all' ? 0 : Number(b.dataset.repPreset));
  });
  $('repGroupSeg').addEventListener('click', (e) => {
    const b = e.target.closest('[data-rep-group]');
    if (!b) return;
    const g = b.dataset.repGroup;
    if (g === repState.group) return;
    repState.group = g;
    repState.sortKey = g === 'date' ? 'name' : 'spend';
    repState.sortDir = 'desc';
    repState.hover = null;
    syncReportControls();
    updateReportChartHeading();
    renderReportHead();
    loadReports();
  });
  $('repKindToggle').addEventListener('click', (e) => {
    const b = e.target.closest('[data-rep-kind]');
    if (!b) return;
    repState.kind = b.dataset.repKind;
    syncReportControls();
    drawReportChart();
  });
  $('repMetrics').addEventListener('click', (e) => {
    const b = e.target.closest('[data-rep-metric]');
    if (b) setRepMetric(b.dataset.repMetric);
  });
  $('repKpis').addEventListener('click', (e) => {
    const b = e.target.closest('[data-rep-kpi]');
    if (b) setRepMetric(b.dataset.repKpi);
  });
  $('repHead').addEventListener('click', (e) => {
    const th = e.target.closest('[data-rep-sort]');
    if (!th) return;
    const key = th.dataset.repSort;
    if (repState.sortKey === key) repState.sortDir = repState.sortDir === 'asc' ? 'desc' : 'asc';
    else { repState.sortKey = key; repState.sortDir = (key === 'key' || key === 'name') ? 'asc' : 'desc'; }
    renderReportHead();
    renderReportTable();
  });
  const onDates = () => { repState.preset = 'custom'; syncReportControls(); loadReports(); };
  $('repSince').addEventListener('change', onDates);
  $('repUntil').addEventListener('change', onDates);
  $('repPlatform').addEventListener('change', () => { renderCampaignOptions(true); loadReports(); });
  $('repAccount').addEventListener('change', () => { renderCampaignOptions(true); loadReports(); });
  $('repCampaignSelect').addEventListener('change', () => loadReports());
  let searchTimer = null;
  $('repSearch').addEventListener('input', (e) => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => {
      repState.search = e.target.value || '';
      repState.hover = null;
      renderRepInsights();
      renderReportTable();
      drawReportChart();
    }, 160);
  });
  const canvas = $('repChart');
  canvas.addEventListener('mousemove', repChartMove);
  canvas.addEventListener('mouseleave', repChartLeave);
  let resizeTimer = null;
  window.addEventListener('resize', () => {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(() => { if (state.currentView === 'reports') drawReportChart(); }, 140);
  });
  if (window.matchMedia) {
    const mq = window.matchMedia('(prefers-color-scheme: dark)');
    const redraw = () => { if (state.currentView === 'reports') drawReportChart(); };
    if (mq.addEventListener) mq.addEventListener('change', redraw);
  }
}

/* ============================ rules ============================ */

/* 指标与动作的标准写法：缩写一律大写（CPC / CPA / CTR / ROAS），英文词首字母大写 */
const METRIC_NAMES = {
  spend: 'Spend', cpa: 'CPA', ctr: 'CTR', roas: 'ROAS',
  conversions: 'Conversions', impressions: 'Impressions', clicks: 'Clicks',
  cpc: 'CPC', revenue: 'Revenue',
};
const METRIC_FULL_LABELS = {
  spend: 'Spend（消耗）', cpa: 'CPA（单次转化成本）', ctr: 'CTR（点击率 %）',
  roas: 'ROAS（广告花费回报）', conversions: 'Conversions（转化数）',
  impressions: 'Impressions（展示次数）', clicks: 'Clicks（点击次数）',
  cpc: 'CPC（单次点击成本）', revenue: 'Revenue（收入）',
};
const OP_SYMBOLS = { '>=': '≥', '<=': '≤', '==': '=' };
const RULE_RESULT_LABELS = { proposed: '提议', simulated: '模拟执行', executed: '已执行', failed: '执行失败' };

function metricName(m) {
  const k = String(m || '').toLowerCase();
  return METRIC_NAMES[k] || String(m || '');
}
function metricFullLabel(m) {
  const k = String(m || '').toLowerCase();
  return METRIC_FULL_LABELS[k] || String(m || '');
}
function opSymbol(op) { return OP_SYMBOLS[op] || op || ''; }
function numText(v) {
  if (v === '' || v == null) return '';
  return Number.isFinite(Number(v)) ? String(Number(v)) : String(v);
}
function ruleActionName(a) {
  const key = String(a || '');
  if (key.startsWith('rollback_')) return '回滚 · ' + ruleActionName(key.slice('rollback_'.length));
  return RULE_ACTION_LABEL[key] || key || '-';
}
function ruleResultName(r) { return RULE_RESULT_LABELS[r] || r || '-'; }

function ruleConditionText(c) {
  const cond = c.condition || {}, guards = c.guards || {};
  let text = `${metricName(cond.metric)} ${opSymbol(cond.operator)} ${numText(cond.value)}`;
  const bits = [];
  if (guards.min_impressions) bits.push(`展示 ≥ ${guards.min_impressions}`);
  if (guards.min_conversions) bits.push(`转化 ≥ ${guards.min_conversions}`);
  if (guards.min_age_min) bits.push(`对象年龄 ≥ ${guards.min_age_min} 分钟`);
  if (guards.grace_min) bits.push(`回传宽限 ${guards.grace_min} 分钟`);
  if (guards.cooldown_min) bits.push(`冷却 ${guards.cooldown_min} 分钟`);
  if (guards.max_actions_per_day) bits.push(`日动作上限 ${guards.max_actions_per_day}`);
  return text + (bits.length ? `（${bits.join('，')}）` : '');
}

function ruleActionText(c) {
  const action = c.action || {};
  const type = action.type;
  if (type === 'update_budget') return `调整预算 → ${numText(action.value)}`;
  return RULE_ACTION_LABEL[type] || type;
}

function syncRuleBatch() {
  const sel = state.ruleSel instanceof Set ? state.ruleSel : (state.ruleSel = new Set());
  const n = sel.size;
  const bar = $('rulesBatchBar');
  if (bar) bar.hidden = !(state.rulesCount > 0);
  if ($('rulesBatchCount')) $('rulesBatchCount').textContent = '已选 ' + n + ' 条' + (state.rulesCount ? ' / 共 ' + state.rulesCount + ' 条' : '');
  ['rulesBatchEnable', 'rulesBatchDisable', 'rulesBatchDelete', 'rulesBatchClear'].forEach(id => {
    const b = $(id); if (b) b.disabled = n === 0;
  });
  const all = $('rulesCheckAll');
  if (all) {
    all.checked = n > 0 && n === state.rulesCount;
    all.indeterminate = n > 0 && n < state.rulesCount;
  }
}

async function loadRules() {
  try {
    const d = await api('/api/rules');
    const items = d.rules || [];
    state.rulesCount = items.length;
    if (!(state.ruleSel instanceof Set)) state.ruleSel = new Set();
    const ids = new Set(items.map(r => String(r.id)));
    Array.from(state.ruleSel).forEach(id => { if (!ids.has(String(id))) state.ruleSel.delete(String(id)); });
    $('rulesBody').innerHTML = items.length ? items.map(r => `<tr>
      <td><input type="checkbox" data-rule-check="${r.id}" aria-label="选择规则"${state.ruleSel.has(String(r.id)) ? ' checked' : ''}></td>
      <td>${r.id}</td><td>${esc(r.name)}</td>
      <td class="muted">${esc(ruleConditionText(r.config))}</td>
      <td>${esc(ruleActionText(r.config))}</td>
      <td>${r.config.dry_run ? '<span class="status-badge waiting">是</span>' : '<span class="status-badge failed">否</span>'}</td>
      <td><span class="status-badge ${r.enabled ? 'success' : 'waiting'}">${r.enabled ? '启用' : '停用'}</span></td>
      <td><div class="row">
        <button class="btn ghost tiny" data-rule-toggle="${r.id}" data-rule-enabled="${r.enabled ? 0 : 1}">${r.enabled ? '停用' : '启用'}</button>
        <button class="btn ghost tiny" data-rule-run="${r.id}">巡检此规则</button>
        <button class="btn ghost tiny" data-rule-del="${r.id}">删除</button>
      </div></td>
    </tr>`).join('') : '<tr><td colspan="8" class="muted">暂无规则，先创建一个（建议先在报表页生成演示数据）</td></tr>';
    syncRuleBatch();
  } catch (e) { $('rulesBody').innerHTML = `<tr><td colspan="8" class="muted">读取失败：${esc(e.message)}</td></tr>`; syncRuleBatch(); }
}

async function loadRuleRuns() {
  try {
    const d = await api('/api/rules/runs');
    const items = d.runs || [];
    $('ruleRunsBody').innerHTML = items.length ? items.map(r => {
      const canRollback = ['executed', 'simulated'].includes(r.result) && !String(r.action).startsWith('rollback');
      const badge = r.result === 'failed' ? 'failed' : (r.result === 'proposed' ? 'waiting' : 'success');
      return `<tr>
        <td>${r.id}</td><td class="muted">${esc(r.at)}</td><td>${r.rule_id}</td>
        <td>${esc(r.target_name || r.target_id)}<div class="muted">${esc(r.target_id)}</div></td>
        <td>${esc(metricName(r.metric))} = ${fmtNum(r.metric_value)}</td>
        <td>${esc(ruleActionName(r.action))}</td>
        <td><span class="status-badge ${badge}">${esc(ruleResultName(r.result))}</span>${r.dry_run ? ' <span class="muted">dry-run</span>' : ''}</td>
        <td class="muted">${esc(r.note || '')}</td>
        <td>${canRollback ? `<button class="btn ghost tiny" data-rollback="${r.id}">回滚</button>` : ''}</td>
      </tr>`;
    }).join('') : '<tr><td colspan="9" class="muted">暂无执行记录，点击「立即巡检」</td></tr>';
  } catch (e) { $('ruleRunsBody').innerHTML = `<tr><td colspan="9" class="muted">读取失败：${esc(e.message)}</td></tr>`; }
}

function ruleConditionInput(raw) {
  const v = String(raw ?? '').trim();
  if (v.startsWith('@')) return { value: 0, value_ref: v };
  return { value: Number(v || 0), value_ref: '' };
}

async function createRule() {
  const name = $('ruleName').value.trim();
  if (!name) { show('ruleMsg', '请填写规则名称', true); return; }
  const conditions = [{
    metric: $('ruleMetric').value, operator: $('ruleOp').value, ...ruleConditionInput($('ruleValue').value),
  }];
  const m2 = $('ruleMetric2').value;
  if (m2) conditions.push({ metric: m2, operator: $('ruleOp2').value, ...ruleConditionInput($('ruleValue2').value) });
  const config = {
    scope: { account_id: $('ruleAccount').value.trim(), level: 'campaign', cbo: $('ruleCbo').checked },
    conditions,
    condition: conditions[0],
    guards: {
      min_impressions: Number($('ruleMinImpr').value || 0),
      min_conversions: Number($('ruleMinConv').value || 0),
      min_age_min: Number($('ruleMinAge').value || 0),
      grace_min: 0,
      cooldown_min: Number($('ruleCooldown').value || 0),
      max_actions_per_day: Number($('ruleMaxActions').value || 5),
      min_frequency: Number($('ruleMinFreq').value || 0),
      max_daily_budget: Number($('ruleCap').value || 0),
    },
    action: {
      type: $('ruleAction').value, value: Number($('ruleActionValue').value || 0),
      max_daily_budget: Number($('ruleCap').value || 0),
      channels: Array.from(document.querySelectorAll('#ruleNotifyChannels [data-notify-ch]:checked')).map(x => x.value),
      cadence: ($('ruleNotifyCadence') && $('ruleNotifyCadence').value) || 'instant',
      dnd: {
        enabled: !!($('ruleDndEnabled') && $('ruleDndEnabled').checked),
        start_hour: Number(($('ruleDndStart') && $('ruleDndStart').value) ?? 22),
        end_hour: Number(($('ruleDndEnd') && $('ruleDndEnd').value) ?? 8),
      },
    },
    dry_run: $('ruleDry').checked,
    window: $('ruleWindow').value,
    schedule: {
      days: ($('ruleDays').value || '').split(',').map(s => s.trim()).filter(s => s !== '').map(Number),
      start_hour: Number($('ruleStartHour').value || 0),
      end_hour: Number($('ruleEndHour').value || 24),
      mode: $('ruleScheduleMode').value,
    },
  };
  try {
    await post('/api/rules', { name, config, enabled: true });
    show('ruleMsg', `规则已创建：${name}`);
    $('ruleName').value = '';
    await loadRules();
  } catch (e) { show('ruleMsg', e.message, true); }
}

async function loadRuleTemplates() {
  const box = $('ruleTemplates');
  if (!box) return;
  box.hidden = false;
  box.innerHTML = '<span class="muted">载入中…</span>';
  try {
    const d = await api('/api/targets/templates');
    const derived = d.derived || {};
    const list = d.templates || [];
    box.innerHTML = `<div class="muted rule-tpl-note">${derived.available
      ? `基准：盈亏 ROAS ${derived.break_even_roas}，目标 CPA ${derived.target_cpa} ${derived.currency || ''}`
      : '尚未配置投放目标；模板里的 @引用需先到设置页配置盈亏线'}</div>` +
      list.map((t, i) => `<button class="rule-tpl" type="button" data-tpl="${i}">
        <b>${esc(t.name)}</b><span class="muted">${esc(t.desc)}</span></button>`).join('');
    box.querySelectorAll('[data-tpl]').forEach(btn => {
      btn.addEventListener('click', () => {
        const t = list[Number(btn.dataset.tpl)];
        const c = t.config || {};
        const cond = (c.conditions || [])[0] || {};
        $('ruleMetric').value = cond.metric || 'spend';
        $('ruleOp').value = cond.operator || '>=';
        $('ruleValue').value = cond.value_ref || String(cond.value ?? 0);
        $('ruleAction').value = (c.action || {}).type || 'notify';
        $('ruleActionValue').value = String((c.action || {}).value || 0);
        $('ruleWindow').value = c.window || 'latest';
        $('ruleName').value = t.name;
        show('ruleMsg', `已套用模板「${t.name}」，请核对阈值后创建`);
      });
    });
  } catch (e) { box.innerHTML = `<span class="muted">载入失败：${esc(e.message)}</span>`; }
}

/* ---- 投放目标 / 盈亏线 ---- */
async function loadTargets() {
  try {
    const d = await api('/api/targets?account_id=' + encodeURIComponent($('targetAccount').value.trim()));
    const c = d.config || {};
    $('targetAov').value = c.aov ?? '';
    $('targetMargin').value = c.gross_margin ?? '';
    $('targetRoas').value = c.target_roas ?? '';
    $('targetCurrency').value = c.currency || 'USD';
    renderDerived(d.derived);
  } catch (e) { show('targetMsg', e.message, true); }
}

function renderDerived(d) {
  const box = $('targetDerived');
  if (!d || !d.available) {
    box.innerHTML = `<div class="muted">${dashMissingText()} — ${esc(d?.reason || '未配置投放目标')}</div>`;
    return;
  }
  const row = (k, v) => `<div class="derived-row"><span>${k}</span><b>${v}</b></div>`;
  box.innerHTML =
    row('盈亏平衡 ROAS', d.break_even_roas) +
    row('盈亏平衡 CPA', `${d.break_even_cpa} ${d.currency || ''}`) +
    row('目标 ROAS', d.target_roas) +
    row('目标 CPA', `${d.target_cpa} ${d.currency || ''}`) +
    (d.warning ? `<div class="derived-warn">${esc(d.warning)}</div>` : '');
}

/* ---- 增长：测试 → 扩量 ---- */
async function loadGrowthDefaults() {
  try {
    const d = await api('/api/targets?account_id=');
    if (d.derived && d.derived.available && !$('growthTestCpa').value) {
      $('growthTestCpa').placeholder = `如 ${d.derived.target_cpa}（目标推导）`;
    }
  } catch (e) { /* 非关键 */ }
}

async function runGrowthPlan(kind) {
  const isTest = kind === 'test';
  const msgId = isTest ? 'growthTestMsg' : 'growthScaleMsg';
  const outId = isTest ? 'growthTestResult' : 'growthScaleResult';
  try {
    let body;
    if (isTest) {
      const concepts = $('growthTestConcepts').value.split('\n').map(s => s.trim()).filter(Boolean);
      if (!concepts.length) { show(msgId, '请至少填写一个测试概念', true); return; }
      body = { type: 'test', account_id: $('growthTestAccount').value.trim(),
        weekly_budget: Number($('growthTestBudget').value),
        target_cpa: $('growthTestCpa').value === '' ? null : Number($('growthTestCpa').value),
        test_share: Number($('growthTestShare').value), concepts };
    } else {
      body = { type: 'scale', account_id: $('growthScaleAccount').value.trim(),
        winner: { adset_id: $('growthScaleAdset').value.trim(), post_id: $('growthScalePost').value.trim() },
        current_daily_budget: Number($('growthScaleCurrent').value),
        step_percent: Number($('growthScaleStep').value),
        hard_cap_daily_budget: Number($('growthScaleCap').value) };
    }
    const d = await post('/api/growth/plan', body);
    const p = d.plan;
    show(msgId, '规划已生成（草稿，全部保持暂停）');
    const box = $(outId);
    box.hidden = false;
    const warn = (p.warnings || []).map(w => `<div class="derived-warn">${esc(w)}</div>`).join('');
    if (isTest) {
      const s = p.summary;
      box.innerHTML = `<div class="growth-summary">
          <span>概念 <b>${s.concepts}</b></span><span>测试周预算 <b>${s.test_weekly_budget}</b></span>
          <span>每概念日预算 <b>${s.per_concept_daily}</b></span><span>判读门槛 <b>${s.read_threshold_spend}</b></span>
          <span>学习期可支撑 <b>${s.max_supported_adsets}</b> 个 ad set</span></div>${warn}
        <div class="table-wrap"><table><thead><tr><th>概念</th><th>预算策略</th><th>日预算（最小单位）</th><th>判读门槛</th><th>状态</th></tr></thead><tbody>
          ${(p.units || []).map(u => `<tr><td>${esc(u.concept)}</td><td>${esc(u.budget_strategy)}</td>
            <td>${u.daily_budget_minor}</td><td>${u.read_threshold_spend}</td>
            <td><span class="status-badge waiting">${esc(u.status)}</span></td></tr>`).join('')}
        </tbody></table></div><p class="muted">${esc(p.next || '')}</p>`;
    } else {
      const s = p.summary;
      box.innerHTML = `<div class="growth-summary">
          <span>当前日预算 <b>${p.inputs.current_daily_budget}</b></span><span>新日预算 <b>${s.new_daily_budget}</b></span>
          <span>增量 <b>${s.increase}</b></span><span>步长 <b>${s.step_percent}%</b></span>
          <span>硬上限 <b>${s.hard_cap ?? '未设'}</b></span></div>${warn}
        <ol class="growth-steps">${(p.steps || []).map(st =>
          `<li><b>${esc(st.action)}</b><span class="muted">${esc(st.note || '')}</span></li>`).join('')}</ol>
        <p class="muted">${esc(p.next || '')}</p>`;
    }
  } catch (e) { show(msgId, e.message, true); }
}

/* ---- visual rule inspection result ---- */

const RULE_RESULT_LABEL = { proposed: '提议（未执行）', simulated: '模拟执行', executed: '已执行', failed: '执行失败' };
const RULE_RESULT_TONE = { proposed: 'amber', simulated: 'ok', executed: 'ok', failed: 'bad' };
const RULE_ACTION_LABEL = { pause: '暂停', enable: '启用', update_budget: '调整预算',
  notify: '仅通知', scale_budget: '渐进扩量' };

function ruleRunItem(x) {
  const tone = RULE_RESULT_TONE[x.result] || 'gray';
  const action = x.action || '';
  return `<div class="rule-run-item${x.result === 'failed' ? ' failed' : ''}">
    <span class="rule-action-tag act-${esc(action)}">${esc(RULE_ACTION_LABEL[action] || action || '动作')}</span>
    <div class="rule-run-body">
      <div class="rule-run-title">
        <b>${esc(x.target_name || x.target_id || '对象')}</b>
        <span class="plan-chip ${tone}">${esc(RULE_RESULT_LABEL[x.result] || x.result || '')}</span>
        ${x.id ? `<span class="rule-run-id">记录 #${esc(x.id)}</span>` : ''}
      </div>
      <div class="rule-run-sub"><code class="plan-id">${esc(x.target_id || '')}</code>${x.metric ? ` · <b>${esc(metricName(x.metric))}</b> = ${esc(fmtNum(x.metric_value, 4))}` : ''}${x.dry_run ? ' · dry-run' : ''}</div>
      ${x.note ? `<div class="rule-run-note">${esc(x.note)}</div>` : ''}
    </div>
  </div>`;
}

function ruleSkipItem(s) {
  return `<div class="rule-skip-item">
    <span class="rule-skip-ico" aria-hidden="true">!</span>
    <div class="rule-run-body">
      <div class="rule-run-title">
        <b>${esc(s.target_name || s.target_id || '对象')}</b>
        <span class="plan-chip amber">跳过</span>
      </div>
      <div class="rule-run-sub"><code class="plan-id">${esc(s.target_id || '')}</code>${s.metric ? ` · <b>${esc(metricName(s.metric))}</b> = ${esc(fmtNum(s.metric_value, 4))}` : ''}</div>
      <div class="rule-run-note">${esc(s.reason || '未满足执行门槛')}</div>
    </div>
  </div>`;
}

function ruleCondText(r) {
  const c = r.condition || {};
  if (!c.metric) return '';
  return `${metricName(c.metric)} ${opSymbol(c.operator)} ${numText(c.value)}`.trim();
}

function ruleActionBrief(r) {
  const a = r.action || {};
  const label = RULE_ACTION_LABEL[a.type] || a.type || '';
  if (a.type === 'update_budget' && a.value) return `${label} → ${numText(a.value)}`;
  return label;
}

function ruleResultCard(r, idx, liveRequested) {
  const runs = r.runs || [];
  const skipped = r.skipped || [];
  const sm = r.summary || {};
  const disabled = !!r.disabled;
  const dry = r.dry_run !== false;
  const failCount = runs.filter(x => x.result === 'failed').length;
  const condText = ruleCondText(r);
  const actBrief = ruleActionBrief(r);
  const tags = [];
  if (disabled) tags.push('<span class="plan-chip">已停用</span>');
  else if (runs.some(x => x.result === 'executed')) tags.push('<span class="plan-chip ok">真实执行</span>');
  else if (!dry) tags.push(liveRequested ? '<span class="plan-chip ok">真实执行模式</span>' : '<span class="plan-chip info">模拟执行</span>');
  else tags.push('<span class="plan-chip">dry-run · 仅提议</span>');
  tags.push(`<span class="plan-chip">评估 ${sm.evaluated ?? 0}</span>`);
  if (sm.matched) tags.push(`<span class="plan-chip">命中 ${sm.matched}</span>`);
  if (runs.length) tags.push(`<span class="plan-chip ${failCount ? 'bad' : 'ok'}">处理 ${runs.length}${failCount ? ` · 失败 ${failCount}` : ''}</span>`);
  if (skipped.length) tags.push(`<span class="plan-chip amber">跳过 ${skipped.length}</span>`);

  const condHtml = (condText || actBrief)
    ? `<div class="rule-cond">${condText ? `<span class="rule-cond-k">触发条件</span><code class="plan-id">${esc(condText)}</code>` : ''}${actBrief ? `<span class="rule-cond-k">动作</span><code class="plan-id">${esc(actBrief)}</code>` : ''}</div>`
    : '';

  let body;
  if (disabled) {
    body = '<div class="plan-more">规则已停用，本次巡检未参与。</div>';
  } else if (!runs.length && !skipped.length) {
    body = sm.matched
      ? `<div class="plan-more">命中 ${sm.matched} 个对象，但没有产生处理动作。</div>`
      : `<div class="plan-more">评估了 ${sm.evaluated ?? 0} 个对象，没有对象命中${condText ? `「${esc(condText)}」` : '条件'}。</div>`;
  } else {
    body = (runs.length ? `<div class="rule-run-list">${runs.map(ruleRunItem).join('')}</div>` : '') +
      (skipped.length ? `<div class="rule-skip-list">${skipped.map(ruleSkipItem).join('')}</div>` : '');
  }
  return `<article class="rule-card${failCount ? ' has-fail' : ''}${disabled ? ' is-off' : ''}">
    <div class="rule-card-head">
      <span class="plan-idx">${idx + 1}</span>
      <div class="rule-card-title"><b>${esc(r.rule_name || '未命名规则')}</b><span class="plan-sub">规则 #${esc(r.rule_id ?? '-')}</span></div>
      <div class="plan-tags">${tags.join('')}</div>
    </div>
    <div class="rule-card-body">${condHtml}${body}</div>
  </article>`;
}

function renderRuleRun(d, liveRequested) {
  const results = d?.results || [];
  const out = $('ruleRunResult');
  const allRuns = results.flatMap(r => r.runs || []);
  const allSkipped = results.flatMap(r => r.skipped || []);
  const failed = allRuns.filter(x => x.result === 'failed').length;
  const executed = allRuns.filter(x => x.result === 'executed').length;
  const simulated = allRuns.filter(x => x.result === 'simulated').length;
  const proposed = allRuns.filter(x => x.result === 'proposed').length;
  const acted = allRuns.length - failed;
  const tone = failed ? 'danger' : (executed ? 'live' : 'ok');

  let title, desc;
  if (!results.length) {
    title = '没有可巡检的规则';
    desc = '先在上方创建一条规则，再点击「立即巡检」。';
  } else if (failed) {
    title = '巡检完成，但有执行失败';
    desc = '部分动作执行失败，请查看下方红色条目中的错误信息与「执行记录」。';
  } else if (executed) {
    title = '巡检完成 · 真实执行';
    desc = '已通过 Meta API 真实执行规则动作，可在「执行记录」中逐条回滚。';
  } else if (liveRequested && proposed) {
    title = '巡检完成 · 仅记录提议';
    desc = '已勾选「真实执行」，但命中的规则都开启了 dry-run，因此只记录提议，没有调用 Meta。';
  } else if (simulated) {
    title = '巡检完成 · 模拟执行';
    desc = '未勾选「真实执行」：动作只在实例内模拟并记入执行记录，不调用 Meta。';
  } else if (proposed) {
    title = '巡检完成 · dry-run 仅提议';
    desc = '干跑模式：只记录提议，不修改任何投放对象。';
  } else {
    title = '巡检完成 · 无需处理';
    desc = '没有对象命中条件，或被门槛/冷却拦截。';
  }

  const facts = [
    `<span class="run-fact">规则 <b>${results.length}</b></span>`,
    `<span class="run-fact">处理 <b>${acted}</b> 个对象</span>`,
    failed ? `<span class="run-fact bad">失败 <b>${failed}</b></span>` : '',
    `<span class="run-fact">跳过 <b>${allSkipped.length}</b> 个</span>`,
    executed ? `<span class="run-fact">真实执行 <b>${executed}</b></span>` : '',
    simulated ? `<span class="run-fact">模拟执行 <b>${simulated}</b></span>` : '',
    proposed ? `<span class="run-fact">提议 <b>${proposed}</b></span>` : '',
  ].filter(Boolean).join('');

  const banner = `<div class="run-banner ${tone}">
    <span class="run-banner-ico">${svgIcon(failed ? HERO_ICON.alert : HERO_ICON.check, 22, 2.2)}</span>
    <div class="run-banner-main"><b>${esc(title)}</b><span>${esc(desc)}</span></div>
    <div class="run-banner-facts">${facts}</div>
  </div>`;
  out.innerHTML = `${banner}${results.map((r, i) => ruleResultCard(r, i, liveRequested)).join('')}`;
  out.hidden = false;
  renderRuleRawDetail(results);
  $('ruleRunRaw').textContent = JSON.stringify(results, null, 2);
  $('ruleRawWrap').hidden = false;
  $('ruleRawWrap').open = false;
  if ($('ruleRawJsonWrap')) $('ruleRawJsonWrap').open = false;
}

function renderRuleRawDetail(results) {
  const el = $('ruleRawDetail');
  if (!el) return;
  const sumRows = results.map(r => {
    const sm = r.summary || {};
    return `<tr>
      <td>${esc(r.rule_id ?? '—')}</td>
      <td>${esc(r.rule_name || '—')}${r.disabled ? ' <span class="plan-chip">已停用</span>' : ''}</td>
      <td class="mono">${esc(ruleCondText(r) || '—')}</td>
      <td>${esc(ruleActionBrief(r) || '—')}</td>
      <td>${r.dry_run === false ? '否' : '是'}</td>
      <td class="num">${esc(sm.evaluated ?? 0)}</td>
      <td class="num">${esc(sm.matched ?? 0)}</td>
      <td class="num">${esc(sm.acted ?? 0)}</td>
      <td class="num">${esc(sm.skipped ?? 0)}</td>
    </tr>`;
  }).join('');
  const sumTable = `<div class="raw-block">
    <div class="raw-block-title">规则汇总 <span class="muted">${results.length} 条规则</span></div>
    <div class="table-wrap"><table class="raw-table">
      <thead><tr><th>规则 ID</th><th>规则名称</th><th>触发条件</th><th>动作</th><th>dry_run</th><th class="num">评估</th><th class="num">命中</th><th class="num">处理</th><th class="num">跳过</th></tr></thead>
      <tbody>${sumRows || '<tr><td colspan="9" class="muted">本次没有返回任何规则结果</td></tr>'}</tbody>
    </table></div>
  </div>`;

  const items = [];
  results.forEach(r => {
    (r.runs || []).forEach(x => items.push({ kind: 'run', rule: r, x }));
    (r.skipped || []).forEach(s => items.push({ kind: 'skip', rule: r, x: s }));
  });
  const objRows = items.map(({ kind, rule, x }) => {
    const isRun = kind === 'run';
    const resChip = isRun
      ? `<span class="plan-chip ${RULE_RESULT_TONE[x.result] || ''}">${esc(RULE_RESULT_LABEL[x.result] || x.result || '—')}</span>`
      : '<span class="plan-chip amber">门槛 / 冷却拦截</span>';
    const note = isRun ? (x.note || (x.id ? `执行记录 #${x.id}` : '')) : (x.reason || '');
    return `<tr>
      <td>${esc(rule.rule_name || ('规则 #' + (rule.rule_id ?? '—')))}</td>
      <td>${isRun ? '处理' : '跳过'}</td>
      <td>${esc(x.target_name || '—')}<div class="muted mono">${esc(x.target_id || '')}</div></td>
      <td class="mono">${esc(metricName(x.metric) || '—')}</td>
      <td class="num">${x.metric_value === null || x.metric_value === undefined ? '—' : esc(fmtNum(x.metric_value, 4))}</td>
      <td>${isRun ? esc(ruleActionName(x.action)) : '—'}</td>
      <td>${resChip}</td>
      <td class="muted">${esc(note || '—')}</td>
    </tr>`;
  }).join('');
  const runCount = items.filter(i => i.kind === 'run').length;
  const skipCount = items.length - runCount;
  const objTable = `<div class="raw-block">
    <div class="raw-block-title">对象明细 <span class="muted">处理 ${runCount} 条 · 跳过 ${skipCount} 条</span></div>
    <div class="table-wrap"><table class="raw-table">
      <thead><tr><th>规则</th><th>类型</th><th>目标对象</th><th>指标</th><th class="num">指标值</th><th>动作</th><th>结果</th><th>备注 / 原因</th></tr></thead>
      <tbody>${objRows || '<tr><td colspan="8" class="muted">本次没有处理或跳过的对象</td></tr>'}</tbody>
    </table></div>
  </div>`;
  el.innerHTML = sumTable + objTable;
}

async function runRules(ruleId) {
  const live = $('ruleLive').checked;
  if (live && !confirm('将真实调用 Meta API 执行规则动作（暂停/启用/调预算）。确认继续？')) return;
  try {
    const body = { live };
    if (ruleId) body.rule_id = ruleId;
    const d = await post('/api/rules/run', body);
    show('ruleRunMsg', '');
    renderRuleRun(d, live);
    await loadRuleRuns();
  } catch (e) {
    show('ruleRunMsg', '巡检失败：' + e.message, true);
    $('ruleRunResult').hidden = true;
    $('ruleRawWrap').hidden = true;
  }
}

/* ============================ signals / CAPI / fatigue ============================ */

const SIG_MATCH_KEYS = [
  ['em', '邮箱 em（高）'], ['fbc', '点击 ID fbc（高）'], ['ph', '电话 ph'],
  ['external_id', '外部客户 ID'], ['fbp', '浏览器 ID fbp'],
  ['client_ip_address', '客户端 IP'], ['client_user_agent', '客户端 UA'],
  ['fn', '名 fn'], ['ln', '姓 ln'], ['ct', '城市 ct'], ['st', '州/省 st'],
  ['zp', '邮编 zp'], ['country', '国家 country'],
];
const SIG_SOURCES = ['website', 'app', 'offline', 'email', 'chat', 'phone_call',
  'physical_store', 'system_generated', 'business_extensions', 'other'];
const SIG_STATUS = { pass: '通过', warn: '待优化', fail: '缺失', unavailable: '不可用' };
const SIG_DIAG = {
  creative_fatigue: '素材疲劳（已确认）', creative_fatigue_suspected: '疑似素材疲劳',
  creative_limited: '成本偏高', auction_pressure: '竞价 / 季节压力',
  tracking_or_attribution: '埋点或归因异常', landing_page_or_offer: '落地页 / 报价问题',
  weak_creative: '弱素材（从未跑出）', insufficient_data: '数据不足',
};

function sigEventHtml(idx, ev) {
  const e = ev || {};
  const ud = e.user_data || {};
  const checked = (v) => v ? ' checked' : '';
  const keys = SIG_MATCH_KEYS.map(([k, label]) =>
    `<label class="chk chip sig-key"><input type="checkbox" data-sig-key="${k}"${checked(ud[k])}> ${label}</label>`).join('');
  return `<div class="sig-event" data-index="${idx}">
    <div class="sig-event-head"><b>事件 ${idx + 1}</b><button type="button" class="btn ghost tiny" data-sig-remove="${idx}">移除</button></div>
    <div class="form sig-ev-form">
      <div class="field"><label>事件名</label><input class="sig-ev-name" value="${esc(e.name || 'Purchase')}" placeholder="Purchase"></div>
      <div class="field"><label>action_source</label><select class="sig-ev-source">${options(SIG_SOURCES.map(s => ({ value: s, label: s })), e.action_source || 'website')}</select></div>
      <div class="field"><label>上传频率</label><select class="sig-ev-freq">${options([
        { value: 'real_time', label: 'real_time' }, { value: 'hourly', label: 'hourly' },
        { value: 'daily', label: 'daily' }, { value: '', label: '未填写' },
      ], e.upload_frequency || 'real_time')}</select></div>
      <div class="field"><label>test_event_code（生产留空）</label><input class="sig-ev-test" value="${esc(e.test_event_code || '')}" placeholder=""></div>
    </div>
    <div class="sig-ev-flags">
      <label class="chk chip"><input type="checkbox" class="sig-ev-dedup"${checked(e.event_id_shared !== false)}> Pixel / CAPI 共用 event_id</label>
      <label class="chk chip"><input type="checkbox" class="sig-ev-url"${checked(e.event_source_url || ud.event_source_url)}> 已发送 event_source_url</label>
    </div>
    <div class="sig-keys">${keys}</div>
  </div>`;
}

function renderSigEvents(events) {
  const host = $('sigEvents');
  if (!host) return;
  const list = Array.isArray(events) && events.length ? events : [{}];
  host.innerHTML = list.map((ev, i) => sigEventHtml(i, ev)).join('');
}

function collectSigConfig() {
  const events = [];
  document.querySelectorAll('#sigEvents .sig-event').forEach((node) => {
    const user_data = {};
    node.querySelectorAll('[data-sig-key]').forEach((cb) => { user_data[cb.dataset.sigKey] = cb.checked; });
    user_data.event_source_url = !!(node.querySelector('.sig-ev-url') || {}).checked;
    events.push({
      name: (node.querySelector('.sig-ev-name') || {}).value?.trim() || '',
      action_source: (node.querySelector('.sig-ev-source') || {}).value || 'website',
      upload_frequency: (node.querySelector('.sig-ev-freq') || {}).value || '',
      test_event_code: (node.querySelector('.sig-ev-test') || {}).value?.trim() || '',
      event_id_shared: !!(node.querySelector('.sig-ev-dedup') || {}).checked,
      user_data,
    });
  });
  return { dataset_id: $('sigDatasetId').value.trim(), agent_name: $('sigAgent').value.trim(), events };
}

async function loadSignals() {
  if (!$('sigEvents')) return;
  const plats = (state.platforms || []).map(p => ({ value: p.id, label: p.short || p.name || p.id }));
  if ($('sigFatiguePlatform')) {
    $('sigFatiguePlatform').innerHTML = '<option value="">全部渠道</option>' + options(plats, '');
  }
  try {
    const data = await api('/api/signals/config?key=capi');
    const cfg = data.config || {};
    $('sigDatasetId').value = cfg.dataset_id || '';
    $('sigAgent').value = cfg.agent_name || '';
    renderSigEvents(cfg.events);
    if (data.updated_at) show('sigMsg', '已载入上次保存的自检配置');
  } catch (e) { renderSigEvents([{}]); }
  try { await runFatigue(); } catch (e) { /* 空库时静默 */ }
}

function renderCapiResult(res) {
  const host = $('sigCapiResult');
  if (!host) return;
  host.hidden = false;
  const s = res.summary || {};
  const badge = (st) => `<span class="sig-badge ${esc(st)}">${esc(SIG_STATUS[st] || st)}</span>`;
  const checks = (res.checks || []).map(c => `<div class="sig-check">
      ${badge(c.status)}<div><b>${esc(c.title)}</b><div class="muted">${esc(c.detail)}</div>
      ${c.recommendation ? `<div class="sig-rec">建议：${esc(c.recommendation)}</div>` : ''}</div></div>`).join('');
  host.innerHTML = `<div class="sig-summary">
      <span>通过 <b>${s.pass || 0}</b></span><span>待优化 <b>${s.warn || 0}</b></span>
      <span>缺失 <b>${s.fail || 0}</b></span><span>不可用 <b>${s.unavailable || 0}</b></span>
    </div>
    <div class="sig-checks">${checks || '<p class="muted">没有可检查的事件</p>'}</div>
    <div class="derived-warn">${esc((res.emq || {}).reason || '')}</div>`;
}

async function runCapiAudit() {
  try {
    const res = await post('/api/signals/capi/audit', { key: 'capi', config: collectSigConfig() });
    renderCapiResult(res);
    show('sigMsg', '自检完成（仅实例清单，未估算 EMQ）');
  } catch (e) { show('sigMsg', e.message, true); }
}

function renderOnlineResult(res) {
  const host = $('sigCapiResult');
  if (!host) return;
  host.hidden = false;
  if (!res.available) {
    host.innerHTML = `<div class="derived-warn">${esc(res.reason || '无法读取')}</div>
      ${res.request ? `<pre class="sig-raw">${esc(JSON.stringify(res.request, null, 2))}</pre>` : ''}`;
    return;
  }
  const badge = (st) => `<span class="sig-badge ${esc(st)}">${esc(SIG_STATUS[st] || st)}</span>`;
  const cards = (res.events || []).map(ev => {
    const emq = ev.emq || {};
    const keys = (emq.match_keys || []).map(k => `<span class="sig-key-pill">${esc(k.identifier)} ${(k.coverage_pct === null || k.coverage_pct === undefined) ? '—' : esc(k.coverage_pct) + '%'}</span>`).join('');
    const recs = (ev.recommendations || []).map(r => `<li>${esc(r)}</li>`).join('');
    return `<div class="sig-ev-card">
      <div class="sig-ev-title"><b>${esc(ev.event_name || '(未命名事件)')}</b>${badge(emq.status || 'unavailable')}
        <span class="muted">EMQ ${emq.score === null || emq.score === undefined ? '—' : esc(emq.score) + ' / 10'}</span></div>
      <div class="growth-summary">
        <span>事件覆盖率 ${ev.event_coverage && ev.event_coverage.percentage !== undefined ? esc(ev.event_coverage.percentage) + '%' : '暂无数据'}</span>
        <span>上传频率 ${esc(ev.data_freshness?.upload_frequency || '暂无数据')}</span>
      </div>
      <div class="sig-keys">${keys || '<span class="muted">未返回匹配键</span>'}</div>
      ${recs ? `<ul class="sig-recs">${recs}</ul>` : ''}
      <details class="sig-raw-wrap"><summary>原始响应片段</summary><pre class="sig-raw">${esc(ev.raw || '')}</pre></details>
    </div>`;
  }).join('');
  const su = res.summary || {};
  host.innerHTML = `<div class="sig-summary">
      <span>事件 <b>${su.total || 0}</b></span><span>达标 <b>${su.pass || 0}</b></span>
      <span>待优化 <b>${su.warn || 0}</b></span><span>低分 <b>${su.fail || 0}</b></span>
      <span>目标 EMQ <b>≥${esc(su.goal_emq || 6)}</b></span>
    </div>${cards || '<p class="muted">没有网站事件</p>'}
    <div class="derived-warn">${esc(res.note || '')}</div>`;
}

async function runCapiLive() {
  const datasetId = $('sigDatasetId').value.trim();
  if (!datasetId) { show('sigMsg', '请先填写 Dataset / Pixel ID', true); return; }
  if (!$('sigLive').checked) {
    show('sigMsg', '只读探测需勾选「真实只读连接」；未发送任何请求', true);
    const host = $('sigCapiResult');
    if (host) { host.hidden = false; host.innerHTML = '<div class="derived-warn">dry-run：未发送任何请求。</div>'; }
    return;
  }
  try {
    const res = await post('/api/signals/capi/live', {
      dataset_id: datasetId, agent_name: $('sigAgent').value.trim(), live: true,
    });
    renderOnlineResult(res);
    show('sigMsg', res.available ? '只读探测完成' : (res.reason || '未取得数据'));
  } catch (e) { show('sigMsg', e.message, true); }
}

function renderFatigue(data) {
  const host = $('sigFatigueBody');
  if (!host) return;
  const s = data.summary || {};
  const sum = $('sigFatigueSummary');
  if (sum) {
    sum.hidden = false;
    sum.innerHTML = `<span>对象 <b>${s.total || 0}</b></span><span>疲劳 <b>${s.fatigue || 0}</b></span>
      <span>成本偏高 <b>${s.limited || 0}</b></span><span>健康 <b>${s.healthy || 0}</b></span>
      <span>不可用 <b>${s.unavailable || 0}</b></span><span>经验预警 <b>${s.heuristic_triggers || 0}</b></span>`;
  }
  const badge = (st) => `<span class="sig-badge ${esc(st)}">${{ fatigue: '疲劳', limited: '偏高', healthy: '健康', unavailable: '不可用' }[st] || esc(st)}</span>`;
  host.innerHTML = (data.items || []).map(i => `<tr>
      <td><b>${esc(i.entity_name || i.entity_id)}</b><div class="muted">${esc(i.account_id)} · ${esc(i.level)}</div></td>
      <td>${badge(i.official_status)}</td>
      <td>${i.cpa_ratio === null ? '—' : esc(i.cpa_ratio) + '×'}</td>
      <td>${i.current.frequency === null ? '—' : esc(i.current.frequency)}</td>
      <td>${i.ctr_drop_pct === null ? '—' : esc(i.ctr_drop_pct) + '%'}</td>
      <td>${i.cpm_change_pct === null ? '—' : esc(i.cpm_change_pct) + '%'}</td>
      <td>${esc(SIG_DIAG[i.diagnosis] || i.diagnosis)}</td>
      <td class="sig-rec-cell">${(i.recommendations || []).slice(0, 2).map(r => esc(r)).join('<br>')}</td>
    </tr>`).join('') || '<tr><td colspan="8" class="muted">实例库暂无可判定的数据</td></tr>';
  const note = $('sigFatigueNote');
  if (note) {
    note.textContent = [data.data_quality?.hint, data.official_basis, data.heuristic_basis,
      data.frequency_note, '本页不会自动暂停或修改任何广告对象。'].filter(Boolean).join(' ');
  }
}

async function runFatigue() {
  const q = new URLSearchParams({
    account_id: $('sigFatigueAccount').value.trim(),
    days: $('sigFatigueDays').value,
    level: $('sigFatigueLevel').value,
    platform: $('sigFatiguePlatform').value,
  });
  try {
    const data = await api('/api/signals/fatigue?' + q.toString());
    renderFatigue(data);
    show('sigFatigueMsg', `已分析 ${data.summary?.total || 0} 个对象`);
  } catch (e) { show('sigFatigueMsg', e.message, true); }
}

function bindSignals() {
  if (!$('sigEvents')) return;
  $('sigAddEventBtn').addEventListener('click', () => {
    const host = $('sigEvents');
    host.insertAdjacentHTML('beforeend', sigEventHtml(host.children.length, {}));
  });
  $('sigEvents').addEventListener('click', (e) => {
    const btn = e.target.closest('[data-sig-remove]');
    if (!btn) return;
    const nodes = $('sigEvents').children;
    if (nodes.length <= 1) { show('sigMsg', '至少保留一个事件', true); return; }
    btn.closest('.sig-event').remove();
    Array.from($('sigEvents').children).forEach((n, i) => { n.dataset.index = i; n.querySelector('.sig-event-head b').textContent = `事件 ${i + 1}`; });
  });
  $('sigAuditBtn').addEventListener('click', runCapiAudit);
  $('sigLiveBtn').addEventListener('click', runCapiLive);
  $('sigFatigueBtn').addEventListener('click', runFatigue);
}

/* ==================== 风控：护栏 / 素材去重 / 学习期 ==================== */

function guardConfigFromForm() {
  return {
    account_id: $('guardAccount').value.trim(),
    enabled: $('guardEnabled').checked,
    daily_cap: Number($('guardDailyCap').value || 0),
    adset_cap: Number($('guardAdsetCap').value || 0),
    kill_switch: $('guardKill').checked,
    level: $('guardLevel').value,
  };
}

async function loadGuard() {
  if (!$('guardKey')) return;
  try {
    const d = await api('/api/safety/config?key=' + encodeURIComponent($('guardKey').value || 'default'));
    const c = d.config || {};
    $('guardAccount').value = c.account_id || '';
    $('guardDailyCap').value = String(c.daily_cap ?? 0);
    $('guardAdsetCap').value = String(c.adset_cap ?? 0);
    $('guardLevel').value = c.level || 'campaign';
    $('guardEnabled').checked = c.enabled !== false;
    $('guardKill').checked = c.kill_switch !== false;
    show('guardMsg', d.updated_at ? `配置更新于 ${d.updated_at}` : '尚未保存护栏配置');
  } catch (e) { show('guardMsg', e.message, true); }
}

function renderSafetyResult(res) {
  const tone = res.status === 'breach' ? 'fail' : (res.status === 'ok' ? 'pass' : 'warn');
  const labels = { ok: '正常', breach: '超限', unavailable: '数据不可用', disabled: '已停用' };
  const facts = [
    `<span>状态 <b>${esc(labels[res.status] || res.status)}</b></span>`,
    `<span>基准日 <b>${esc(res.basis_date || '—')}</b></span>`,
    `<span>账户日消耗 <b>${res.spend === null ? '—' : esc(res.spend)}</b> ${esc(res.currency || '')}</span>`,
    `<span>超限项 <b>${(res.breaches || []).length}</b></span>`,
    `<span>提议 <b>${(res.proposals || []).length}</b></span>`,
  ];
  const breaches = (res.breaches || []).map(b => `<div class="sig-check"><span class="sig-badge fail">超限</span><div><b>${esc(b.reason)}</b><div class="muted">${esc(b.scope)} · ${esc(b.entity_id)} · 超出 ${esc(b.over_by)} ${esc(b.currency)}</div></div></div>`).join('');
  const proposals = (res.proposals || []).length
    ? `<div class="sig-recs">${res.proposals.map(p => `<li>${esc(p.action)} · ${esc(p.level)} · ${esc(p.entity_name || p.entity_id)} — ${esc(p.reason)}</li>`).join('')}</div>` : '';
  const notes = (res.notes || []).filter(Boolean).map(n => `<div class="derived-warn">${esc(n)}</div>`).join('');
  $('guardResult').innerHTML = `<div class="sig-summary"><span class="sig-badge ${tone}">${esc(labels[res.status] || res.status)}</span>${facts.join('')}</div>${breaches}${notes}${proposals ? `<div class="sig-note"><b>人工审批后可执行的提议：</b>${proposals}</div>` : ''}<p class="muted sig-note">${esc(res.basis || '')}</p>`;
  $('guardResult').hidden = false;
}

async function saveGuard() {
  try {
    const d = await post('/api/safety/config', { key: $('guardKey').value || 'default', config: guardConfigFromForm() });
    show('guardMsg', '护栏配置已保存（不执行任何广告修改）');
    await loadGuard();
    await evalGuard(false);
  } catch (e) { show('guardMsg', e.message, true); }
}

async function evalGuard(record) {
  try {
    const res = record
      ? await post('/api/safety/evaluate', { key: $('guardKey').value || 'default', config: guardConfigFromForm() })
      : await api('/api/safety/status?key=' + encodeURIComponent($('guardKey').value || 'default') +
                  '&account_id=' + encodeURIComponent($('guardAccount').value.trim()));
    renderSafetyResult(res);
    show('guardMsg', record ? '评估完成，已写入审计' : '评估完成（只读）');
  } catch (e) { show('guardMsg', e.message, true); }
}

async function deleteGuard() {
  try {
    await post('/api/safety/config/delete', { key: $('guardKey').value || 'default' });
    show('guardMsg', '护栏配置已删除');
    $('guardResult').hidden = true;
  } catch (e) { show('guardMsg', e.message, true); }
}

function parseDupItems() {
  return ($('dupItems').value || '').split('\n').map((line, i) => {
    const parts = line.split('|').map(s => s.trim());
    if (!parts[0]) return null;
    return { id: `M${i + 1}`, name: parts[0], concept: parts[1] || '', hook: parts[2] || '',
             visual: parts[3] || '', format: parts[4] || '', tags: parts[5] || '' };
  }).filter(Boolean);
}

function renderDupResult(res) {
  const groups = res.groups || [];
  const summary = `<div class="sig-summary"><span>检查素材 <b>${res.checked}</b></span><span>相似组 <b>${groups.length}</b></span><span>涉及素材 <b>${res.duplicate_items}</b></span><span class="sig-badge ${groups.length ? 'warn' : 'pass'}">${groups.length ? '需补充差异化' : '未见明显重复'}</span></div>`;
  const cards = groups.map(g => `<div class="sig-ev-card">
    <div class="sig-ev-title"><b>${esc(g.risk === 'high' ? '高相似' : '可能相似')}</b><span class="muted">相似度 ${esc(g.similarity)}</span></div>
    <div>${g.members.map(m => `<span class="sig-key-pill">${esc(m.name || m.id)}</span>`).join(' ')}</div>
    ${(g.reasons || []).length ? `<div class="muted">${esc(g.reasons.join('；'))}</div>` : ''}
    <div class="derived-warn">${esc(g.recommendation)}</div>
  </div>`).join('');
  $('dupResult').innerHTML = summary + (cards || '<p class="muted">没有检测到会被归为同一创意的变体。仍建议按人设/场景/动机/证明方式核对。</p>');
  $('dupResult').hidden = false;
}

async function runDupCheck(source) {
  try {
    const body = { source, threshold: Number($('dupThreshold').value || 0.55) };
    if (source === 'manual') {
      body.items = parseDupItems();
      if (!body.items.length) { show('dupMsg', '请先填写至少一条素材', true); return; }
    }
    const res = await post('/api/creative/check', body);
    renderDupResult(res);
    show('dupMsg', `已检查 ${res.checked} 条素材`);
  } catch (e) { show('dupMsg', e.message, true); }
}

function renderLearningResult(res) {
  const tone = res.significant_edit ? 'warn' : 'pass';
  const items = (res.advisories || []).map(a => `<div class="sig-check"><span class="sig-badge ${a.level === 'warn' ? 'warn' : ''}">${esc(a.level === 'warn' ? '注意' : '提示')}</span><div><b>${esc(a.title)}</b><div class="muted">${esc(a.detail)}</div></div></div>`).join('');
  $('learnResult').innerHTML = `<div class="sig-summary"><span class="sig-badge ${tone}">${res.significant_edit ? '存在显著改动' : '未发现显著改动'}</span><span>基线 <b>${res.baseline_available ? '已提供' : '暂无'}</b></span></div><div class="sig-checks">${items}</div><p class="muted sig-note">${esc(res.note)}</p>`;
  $('learnResult').hidden = false;
}

async function runLearningCheck() {
  try {
    const task = JSON.parse($('learnTaskJson').value || '{}');
    let baseline = null;
    if (($('learnBaseJson').value || '').trim()) baseline = JSON.parse($('learnBaseJson').value);
    const res = await post('/api/learning/review', { task, baseline });
    renderLearningResult(res);
    show('learnMsg', '检查完成：只给建议，不修改任务');
  } catch (e) { show('learnMsg', 'JSON 解析或检查失败：' + e.message, true); }
}

/* ==================== 趋势图 / Ad Library ==================== */

const TREND_METRICS = [
  { key: 'cpa', label: 'CPA', color: 'var(--danger)' },
  { key: 'cpm', label: 'CPM', color: 'var(--warn)' },
  { key: 'ctr', label: 'CTR (%)', color: 'var(--accent)' },
  { key: 'frequency', label: 'Frequency', color: 'var(--ok)' },
];

function trendLine(series, key) {
  const pts = series.map((s, i) => ({ i, v: s[key] })).filter(p => typeof p.v === 'number');
  if (!pts.length) return '<text x="8" y="66" class="muted" font-size="11">暂无数据</text>';
  const vals = pts.map(p => p.v);
  const min = Math.min(...vals), max = Math.max(...vals);
  const span = max - min || 1;
  const n = Math.max(1, series.length - 1);
  const xy = p => [10 + p.i / n * 620, 100 - (p.v - min) / span * 82];
  let path = '', seg = false;
  for (let i = 0; i < series.length; i++) {
    const v = series[i][key];
    if (typeof v !== 'number') { seg = false; continue; }
    const [x, y] = xy({ i, v });
    path += (seg ? ' L' : ' M') + x.toFixed(1) + ' ' + y.toFixed(1);
    seg = true;
  }
  const [lx, ly] = xy(pts[pts.length - 1]);
  return `<path d="${path}" fill="none" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/><circle cx="${lx.toFixed(1)}" cy="${ly.toFixed(1)}" r="3"/>`;
}

function renderTrend(data) {
  const series = data.series || [];
  $('trendSummary').innerHTML = `<span>区间 <b>${esc(data.start || '—')} → ${esc(data.end || '—')}</b></span><span>天数 <b>${series.length}</b></span><span>预警 <b>${(data.warnings || []).length}</b></span>`;
  $('trendSummary').hidden = false;
  $('trendChart').innerHTML = TREND_METRICS.map(m => `<div class="trend-row">
    <div class="trend-label">${esc(m.label)}</div>
    <svg viewBox="0 0 640 118" preserveAspectRatio="none" style="color:${m.color}" role="img" aria-label="${esc(m.label)}趋势">${trendLine(series, m.key)}</svg>
    <div class="trend-last">${series.length ? (series[series.length - 1][m.key] ?? '—') : '—'}</div>
  </div>`).join('') + (data.warnings || []).map(w => `<div class="derived-warn"><b>${esc(w.title)}：</b>${esc(w.detail)}</div>`).join('');
  $('trendChart').hidden = false;
  $('trendNote').textContent = [data.metric_note, data.official_basis].filter(Boolean).join(' ');
}

function loadTrendDefaults() {
  if (!$('trendAccount')) return;
  if (!state.doctor || !$('trendAccount').value) return;
  const acc = state.doctor.settings && state.doctor.settings.account_id;
  if (acc && !String(acc).startsWith('PLACEHOLDER')) $('trendAccount').value = acc;
}

async function runTrend() {
  const q = new URLSearchParams();
  ['account', 'entity', 'level', 'days'].forEach(k => {
    const el = $('trend' + k.charAt(0).toUpperCase() + k.slice(1));
    if (el && el.value.trim()) q.set(k === 'account' ? 'account_id' : k, el.value.trim());
  });
  try {
    const data = await api('/api/reports/trend?' + q.toString());
    renderTrend(data);
    show('trendMsg', `已绘制 ${data.series.length} 天趋势`);
  } catch (e) { show('trendMsg', e.message, true); }
}

function renderLibResult(res) {
  if (!res.available) {
    $('libResult').innerHTML = `<div class="derived-warn">${esc(res.reason || '只读外部查询未开启')}</div>`;
    $('libResult').hidden = false;
    return;
  }
  const data = res.data || {};
  const rows = data.data || [];
  $('libResult').innerHTML = `<div class="sig-summary"><span>返回 <b>${rows.length}</b> 条</span><span>模式 <b>只读 GET</b></span></div>` +
    (rows.length ? rows.map(r => `<div class="sig-ev-card">
      <div class="sig-ev-title"><b>${esc(r.page_name || r.id || '未命名主页')}</b><span class="muted">${esc(r.id || '')}</span></div>
      <div class="muted">${esc((r.ad_creative_link_titles || []).join(' / ') || (r.ad_creative_bodies || []).join(' / ') || '')}</div>
    </div>`).join('') : '<p class="muted">没有返回广告。可换关键词或地区。</p>');
  $('libResult').hidden = false;
}

async function runLib() {
  try {
    const res = await post('/api/ads-archive/search', {
      q: $('libQuery').value.trim(), country: $('libCountry').value.trim(),
      search_type: $('libType').value, limit: Number($('libLimit').value || 10),
      live: $('libLive').checked,
    });
    renderLibResult(res);
    show('libMsg', res.available ? '查询完成' : '未开启 live：只返回说明，未发起外部请求');
  } catch (e) { show('libMsg', e.message, true); }
}

function bindGuard() {
  if (!$('guardKey')) return;
  $('guardSaveBtn').addEventListener('click', saveGuard);
  $('guardEvalBtn').addEventListener('click', () => evalGuard(true));
  $('guardDeleteBtn').addEventListener('click', deleteGuard);
  $('dupCheckBtn').addEventListener('click', () => runDupCheck('manual'));
  $('dupAssetsBtn').addEventListener('click', () => runDupCheck('assets'));
  $('learnBtn').addEventListener('click', runLearningCheck);
  $('trendBtn').addEventListener('click', runTrend);
  $('libBtn').addEventListener('click', runLib);
}

function bindRules() {
  $('ruleCreateBtn').addEventListener('click', createRule);
  if ($('ruleTemplatesBtn')) $('ruleTemplatesBtn').addEventListener('click', loadRuleTemplates);
  if ($('targetSaveBtn')) $('targetSaveBtn').addEventListener('click', async () => {
    try {
      const config = { aov: Number($('targetAov').value), gross_margin: Number($('targetMargin').value),
        target_roas: Number($('targetRoas').value || 0), currency: $('targetCurrency').value };
      const d = await post('/api/targets', { account_id: $('targetAccount').value.trim(), config });
      show('targetMsg', '投放目标已保存');
      renderDerived(d.derived);
    } catch (e) { show('targetMsg', e.message, true); }
  });
  if ($('targetDeleteBtn')) $('targetDeleteBtn').addEventListener('click', async () => {
    try { await post('/api/targets/delete', { account_id: $('targetAccount').value.trim() });
      show('targetMsg', '已删除'); renderDerived(null); } catch (e) { show('targetMsg', e.message, true); }
  });
  if ($('targetAccount')) $('targetAccount').addEventListener('change', loadTargets);
  if ($('growthTestBtn')) $('growthTestBtn').addEventListener('click', () => runGrowthPlan('test'));
  if ($('growthScaleBtn')) $('growthScaleBtn').addEventListener('click', () => runGrowthPlan('scale'));
  $('ruleRefreshBtn').addEventListener('click', loadRules);
  $('ruleRunsRefresh').addEventListener('click', loadRuleRuns);
  $('ruleRunAllBtn').addEventListener('click', () => runRules(null));
  $('ruleRawCopyBtn').addEventListener('click', () => {
    const raw = $('ruleRunRaw')?.textContent || '';
    if (!raw) { toast('暂无可复制的数据', 'error'); return; }
    copyText(raw, '原始 JSON 已复制');
  });
  $('rulesBody').addEventListener('change', (e) => {
    const cb = e.target.closest('[data-rule-check]');
    if (!cb) return;
    if (!(state.ruleSel instanceof Set)) state.ruleSel = new Set();
    if (cb.checked) state.ruleSel.add(String(cb.dataset.ruleCheck));
    else state.ruleSel.delete(String(cb.dataset.ruleCheck));
    syncRuleBatch();
  });
  if ($('rulesCheckAll')) $('rulesCheckAll').addEventListener('change', () => {
    const on = !!$('rulesCheckAll').checked;
    state.ruleSel = new Set();
    document.querySelectorAll('#rulesBody [data-rule-check]').forEach(cb => {
      cb.checked = on;
      if (on) state.ruleSel.add(String(cb.dataset.ruleCheck));
    });
    syncRuleBatch();
  });
  const runRuleBatch = async (fn) => {
    const ids = Array.from(state.ruleSel || []);
    if (!ids.length) return;
    try {
      await fn(ids);
      state.ruleSel = new Set();
      await loadRules();
      await loadRuleRuns();
    } catch (err) { show('ruleMsg', err.message, true); }
  };
  if ($('rulesBatchEnable')) $('rulesBatchEnable').addEventListener('click', () => runRuleBatch(async ids => {
    for (const id of ids) await post(`/api/rules/${id}/toggle`, { enabled: true });
  }));
  if ($('rulesBatchDisable')) $('rulesBatchDisable').addEventListener('click', () => runRuleBatch(async ids => {
    for (const id of ids) await post(`/api/rules/${id}/toggle`, { enabled: false });
  }));
  if ($('rulesBatchDelete')) $('rulesBatchDelete').addEventListener('click', () => {
    const n = (state.ruleSel || new Set()).size;
    if (!n) return;
    if (!confirm(`删除选中的 ${n} 条规则及其执行记录？`)) return;
    runRuleBatch(async ids => { for (const id of ids) await post(`/api/rules/${id}/delete`, {}); });
  });
  if ($('rulesBatchClear')) $('rulesBatchClear').addEventListener('click', () => {
    state.ruleSel = new Set();
    document.querySelectorAll('#rulesBody [data-rule-check]').forEach(cb => { cb.checked = false; });
    syncRuleBatch();
  });
  $('rulesBody').addEventListener('click', async (e) => {
    const toggle = e.target.closest('[data-rule-toggle]');
    if (toggle) {
      try {
        await post(`/api/rules/${toggle.dataset.ruleToggle}/toggle`, { enabled: toggle.dataset.ruleEnabled === '1' });
        await loadRules();
      } catch (err) { show('ruleMsg', err.message, true); }
      return;
    }
    const run = e.target.closest('[data-rule-run]');
    if (run) { runRules(Number(run.dataset.ruleRun)); return; }
    const del = e.target.closest('[data-rule-del]');
    if (del) {
      if (!confirm('删除该规则及其执行记录？')) return;
      try { await post(`/api/rules/${del.dataset.ruleDel}/delete`, {}); await loadRules(); await loadRuleRuns(); }
      catch (err) { show('ruleMsg', err.message, true); }
    }
  });
  $('ruleRunsBody').addEventListener('click', async (e) => {
    const btn = e.target.closest('[data-rollback]');
    if (!btn) return;
    const live = $('ruleLive').checked;
    if (live && !confirm('将真实调用 Meta API 回滚该动作，确认继续？')) return;
    try {
      const d = await post('/api/rules/rollback', { run_id: Number(btn.dataset.rollback), live });
      show('ruleRunMsg', `已回滚：${ruleActionName(d.rollback.action)} → ${ruleResultName(d.rollback.result)}`);
      await loadRuleRuns();
    } catch (err) { show('ruleRunMsg', '回滚失败：' + err.message, true); }
  });
}

function bindTemplates() {
  $('cc_template_load').addEventListener('click', () => {
    const id = $('cc_template_select').value;
    if (!id) { show('cc_template_msg', '请先选择模板', true); return; }
    const tpl = templates.find(t => String(t.id) === id);
    if (!tpl) return;
    applyFormConfig(tpl.config);
    show('cc_template_msg', `已载入模板：${tpl.name}`);
  });
  $('cc_template_save').addEventListener('click', async () => {
    const name = prompt('模板名称', $('cc_name').value.trim() || '我的模板');
    if (!name) return;
    try {
      await post('/api/templates', { name: name.trim(), config: collectForm() });
      show('cc_template_msg', `已保存模板：${name.trim()}`);
      await loadTemplates();
    } catch (e) { show('cc_template_msg', e.message, true); }
  });
  $('cc_csv_btn').addEventListener('click', () => $('cc_csv_file').click());
  $('cc_csv_file').addEventListener('change', (e) => {
    const file = e.target.files[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => {
      try {
        const creatives = csvToCreatives(String(reader.result || ''));
        $('cc_creatives').innerHTML = '';
        creatives.forEach(c => addCreativeCard(Object.assign({ call_to_action: 'LEARN_MORE' }, c)));
        show('cc_template_msg', `已从 CSV 导入 ${creatives.length} 个创意卡片`);
      } catch (err) { show('cc_template_msg', err.message, true); }
      $('cc_csv_file').value = '';
    };
    reader.readAsText(file, 'utf-8');
  });
}

/* ============================ visual task editor ============================ */

const EDITOR_META_FALLBACK = {
  objectives: [
    { value: 'OUTCOME_SALES', label: '销售（转化）' }, { value: 'OUTCOME_LEADS', label: '潜在客户' },
    { value: 'OUTCOME_TRAFFIC', label: '流量' }, { value: 'OUTCOME_ENGAGEMENT', label: '互动' },
    { value: 'OUTCOME_AWARENESS', label: '知名度' }, { value: 'OUTCOME_APP_PROMOTION', label: '应用推广' },
  ],
  billing_events: [{ value: 'IMPRESSIONS', label: '展示次数（IMPRESSIONS）' }, { value: 'LINK_CLICKS', label: '链接点击（LINK_CLICKS）' }],
  optimization_goals: [{ value: 'OFFSITE_CONVERSIONS', label: '转化量（OFFSITE_CONVERSIONS）' }, { value: 'VALUE', label: '转化价值（VALUE）' }],
  bid_strategies: [
    { value: 'LOWEST_COST_WITHOUT_CAP', label: '最高数量或价值' }, { value: 'COST_CAP', label: '单次成效费用目标' },
    { value: 'LOWEST_COST_WITH_MIN_ROAS', label: '广告花费回报目标' }, { value: 'LOWEST_COST_WITH_BID_CAP', label: '竞价上限' },
  ],
  publisher_platforms: [
    { value: 'facebook', label: 'Facebook' }, { value: 'instagram', label: 'Instagram' },
    { value: 'audience_network', label: 'Audience Network' }, { value: 'messenger', label: 'Messenger' },
    { value: 'threads', label: 'Threads' },
  ],
  device_platforms: [{ value: 'all', label: '所有设备' }, { value: 'mobile', label: '移动设备' }, { value: 'desktop', label: '桌面设备' }],
  countries: [],
};
const EDITOR_STATUS_OPTIONS = [{ value: 'PAUSED', label: '暂停（PAUSED，推荐）' }, { value: 'ACTIVE', label: '启用（ACTIVE）' }];
const ASSET_TYPE_OPTIONS = [{ value: 'image', label: '图片' }, { value: 'video', label: '视频' }, { value: 'post', label: '现有帖子' }];
const ASSET_PLACEHOLDER = {
  image: 'image_hash，例如 abc123…（也可填服务端文件路径）',
  video: 'video_id，例如 123456789…（也可填服务端文件路径）',
  post: '帖子编号：主页编号_帖子编号',
};
const ASSET_ID_KEY = { image: 'image_hash', video: 'video_id', post: 'object_story_id' };
let editorJsonTimer = null;

function metaOptions(key) {
  const list = state.meta?.[key];
  return Array.isArray(list) && list.length ? list : (EDITOR_META_FALLBACK[key] || []);
}
function countryLabel(code) {
  const hit = metaOptions('countries').find(c => String(c.value) === String(code));
  return hit ? hit.label : String(code);
}
function isRichTask(t) {
  return !!(t && typeof t === 'object' && (t.creatives || t.budget || t.optimization || t.campaign_selection));
}
function editorSelect(attrs, list, current, placeholder) {
  const cur = current == null ? '' : String(current);
  let opts = '';
  if (placeholder != null) opts += `<option value=""${cur === '' ? ' selected' : ''}>${esc(placeholder)}</option>`;
  if (cur !== '' && !list.some(o => String(o.value) === cur)) {
    opts += `<option value="${esc(cur)}" selected>${esc(cur)}（当前值）</option>`;
  }
  opts += list.map(o => `<option value="${esc(o.value)}"${String(o.value) === cur ? ' selected' : ''}>${esc(o.label)}</option>`).join('');
  return `<select ${attrs}>${opts}</select>`;
}
function numOrEmpty(v) { return (v === null || v === undefined || v === '') ? '' : String(v); }

function renderDefaultsForm(doc) {
  const d = (doc.defaults && typeof doc.defaults === 'object') ? doc.defaults : {};
  const tg = (d.targeting && typeof d.targeting === 'object') ? d.targeting : {};
  const countries = Array.isArray(tg.countries) ? tg.countries.map(String) : [];
  const pubs = Array.isArray(tg.publisher_platforms) ? tg.publisher_platforms.map(String) : [];
  const devRaw = Array.isArray(tg.device_platforms) ? tg.device_platforms.map(String) : [];
  const devVal = devRaw.length === 0 ? '' : (devRaw.includes('all') ? 'all' : (devRaw.includes('mobile') && devRaw.includes('desktop') ? 'mobile,desktop' : devRaw[0]));
  const devOpts = [
    ['', '所有设备（不限制）'], ['all', '所有设备（显式 all）'], ['mobile', '仅移动设备'],
    ['desktop', '仅桌面设备'], ['mobile,desktop', '移动 + 桌面'],
  ];
  const addable = metaOptions('countries').filter(c => !countries.includes(String(c.value)));
  const countryHtml = `
    <div class="field full-row">
      <label>投放国家/地区 <span class="req">*</span></label>
      <div class="ed-country-picker" id="edCountryPicker">
        ${countries.length ? countries.map(c => `<span class="ed-country-chip">${esc(countryLabel(c))} <code>${esc(c)}</code><button type="button" data-ed-act="del-country" data-code="${esc(c)}" aria-label="移除 ${esc(c)}">×</button></span>`).join('') : '<span class="muted">尚未选择地区，从右侧下拉添加</span>'}
        <select class="ed-country-add" id="edCountryAdd" data-ed-country-add="1" aria-label="添加国家或地区">
          <option value="">＋ 添加国家/地区…</option>
          ${addable.map(c => `<option value="${esc(c.value)}">${esc(c.label)}（${esc(c.value)}）</option>`).join('')}
        </select>
      </div>
      <small class="cfg-hint">已选 ${countries.length} 个：标签上的 × 可移除，下拉选择即添加。</small>
    </div>`;

  return `
  <div class="cfg-group ed-group">
    <div class="cfg-group-head"><h3>系列与预算</h3><p class="muted">决定每个任务创建的广告系列目标、初始状态与出价方式。</p></div>
    <div class="form cfg-fields">
      <div class="field"><label>系列目标 Objective</label>${editorSelect('data-ed="objective"', metaOptions('objectives'), d.objective ?? '', '不设置（系统默认销售）')}<small class="cfg-hint">新建广告系列使用的投放目标</small></div>
      <div class="field"><label>投放状态 Status</label>${editorSelect('data-ed="status"', EDITOR_STATUS_OPTIONS, d.status ?? '', '不设置（默认暂停）')}<small class="cfg-hint">推荐保持暂停，核对后再到 Meta 后台开启</small></div>
      <div class="field"><label>每组日预算 Daily Budget</label><input type="number" min="1" step="1" data-ed="daily_budget" value="${esc(numOrEmpty(d.daily_budget))}" placeholder="例如 2000"><small class="cfg-hint">账户币种最小单位：2000 = 20.00，每个广告组每天的上限</small></div>
      <div class="field"><label>计费方式 Billing Event</label>${editorSelect('data-ed="billing_event"', metaOptions('billing_events'), d.billing_event ?? '', '不设置（默认展示计费）')}<small class="cfg-hint">按展示或按链接点击计费</small></div>
      <div class="field"><label>优化目标 Optimization Goal</label>${editorSelect('data-ed="optimization_goal"', metaOptions('optimization_goals'), d.optimization_goal ?? '', '不设置（默认转化量）')}<small class="cfg-hint">广告系统优先为你争取的转化动作</small></div>
      <div class="field"><label>竞价策略 Bid Strategy</label>${editorSelect('data-ed="bid_strategy"', metaOptions('bid_strategies'), d.bid_strategy ?? '', '不设置（默认最高数量或价值）')}<small class="cfg-hint">控制出价上限或回报目标</small></div>
    </div>
  </div>
  <div class="cfg-group ed-group">
    <div class="cfg-group-head"><h3>广告文案与链接</h3><p class="muted">所有任务默认使用的落地页与主文案；单个任务里的创意可以另行覆盖。</p></div>
    <div class="form cfg-fields">
      <div class="field"><label>落地页链接 Link</label><input type="url" data-ed="link" value="${esc(d.link ?? '')}" placeholder="https://example.com/landing" autocomplete="off" spellcheck="false"><small class="cfg-hint">用户点击广告后跳转的网址</small></div>
      <div class="field"><label>广告主文案 Message</label><input type="text" data-ed="message" value="${esc(d.message ?? '')}" placeholder="例如：限时优惠，立即领取" autocomplete="off"><small class="cfg-hint">展示在广告图片/视频旁边的正文</small></div>
    </div>
  </div>
  <div class="cfg-group ed-group">
    <div class="cfg-group-head"><h3>受众定向</h3><p class="muted">决定广告投给哪些地区、年龄段、设备与平台。</p></div>
    <div class="form cfg-fields">
      ${countryHtml}
      <div class="field"><label>年龄下限</label><input type="number" min="13" max="65" data-ed="age_min" value="${esc(numOrEmpty(tg.age_min))}" placeholder="18"><small class="cfg-hint">最小 13 岁</small></div>
      <div class="field"><label>年龄上限</label><input type="number" min="13" max="65" data-ed="age_max" value="${esc(numOrEmpty(tg.age_max))}" placeholder="65"><small class="cfg-hint">最大 65 岁</small></div>
      <div class="field"><label>投放设备</label><select data-ed="device_platforms">${devOpts.map(([v, l]) => `<option value="${v}"${v === devVal ? ' selected' : ''}>${esc(l)}</option>`).join('')}</select><small class="cfg-hint">不限制，或只投移动 / 桌面</small></div>
      <div class="field full-row"><label>投放平台 Publisher Platforms</label>
        <div class="ed-platforms" id="edPlatforms">
          ${metaOptions('publisher_platforms').map(p => `<label class="ed-check"><input type="checkbox" data-ed-pub="${esc(p.value)}"${pubs.includes(String(p.value)) ? ' checked' : ''}><span>${esc(p.label)}</span></label>`).join('')}
        </div>
        <small class="cfg-hint">可多选；一个都不勾选则由系统按版位默认投放</small>
      </div>
    </div>
  </div>`;
}

function assetValue(a) {
  if (!a || typeof a !== 'object') return '';
  return a.path || a.image_hash || a.video_id || a.object_story_id || '';
}
function taskEstimate(task) {
  const series = Math.max(1, parseInt(task.series_count, 10) || 1);
  const adsets = Math.max(1, parseInt(task.adset_count, 10) || (isRichTask(task) ? 1 : Math.max(1, Array.isArray(task.assets) ? task.assets.length : 0)));
  const rich = isRichTask(task);
  return `约 ${series} 个系列 · ${adsets} 个广告组` + (rich ? '' : ` · ${series * adsets} 个广告`);
}

function renderTaskCard(t, i) {
  const task = (t && typeof t === 'object') ? t : {};
  const rich = isRichTask(task);
  const cam = (task.campaign && typeof task.campaign === 'object') ? task.campaign : {};
  const objective = cam.objective ?? task.objective ?? '';
  const assets = Array.isArray(task.assets) ? task.assets : [];
  const name = task.name == null ? '' : String(task.name);
  const fields = [
    `<div class="field"><label>任务名称 <span class="req">*</span></label><input data-ti="${i}" data-tk="name" value="${esc(name)}" placeholder="例如 demo-alpha" autocomplete="off"><small class="cfg-hint">用于生成系列/广告组/广告名称前缀，不可重复</small></div>`,
    `<div class="field"><label>广告组数量 Ad Set Count</label><input type="number" min="1" max="200" data-ti="${i}" data-tk="adset_count" value="${esc(numOrEmpty(task.adset_count))}" placeholder="留空按 1 个"><small class="cfg-hint">同一组素材与文案复制成几个广告组</small></div>`,
  ];
  if (rich) {
    fields.push(`<div class="field"><label>系列条数 Series Count</label><input type="number" min="1" max="50" data-ti="${i}" data-tk="series_count" value="${esc(numOrEmpty(task.series_count))}" placeholder="留空按 1 条"><small class="cfg-hint">复制成几条独立系列</small></div>`);
  } else {
    fields.push(`<div class="field"><label>单独日预算（可选）</label><input type="number" min="1" data-ti="${i}" data-tk="daily_budget" value="${esc(numOrEmpty(task.daily_budget))}" placeholder="留空继承默认"><small class="cfg-hint">只改这个任务的预算，单位同默认</small></div>`);
  }
  fields.push(`<div class="field"><label>系列目标覆盖</label>${editorSelect(`data-ti="${i}" data-tk="objective"`, metaOptions('objectives'), objective, '继承默认')}<small class="cfg-hint">只改这个任务的投放目标</small></div>`);
  fields.push(`<div class="field"><label>投放状态覆盖</label>${editorSelect(`data-ti="${i}" data-tk="status"`, EDITOR_STATUS_OPTIONS, task.status ?? '', '继承默认')}<small class="cfg-hint">只改这个任务的新建状态</small></div>`);

  let extra = '';
  if (rich) {
    extra = '<div class="ed-note">该任务由「创建广告」表单生成（包含预算 / 定向 / 像素优化 / 素材 creatives）：这些字段请回「创建广告」调整，其余高级字段可在底部「高级：直接编辑 JSON」修改。</div>';
  } else {
    const rows = assets.map((a, ai) => {
      const kind = (a && a.type) || 'image';
      return `<div class="ed-asset-row">
        ${editorSelect(`data-ti="${i}" data-ai="${ai}" data-tasset="type"`, ASSET_TYPE_OPTIONS, kind, null)}
        <input class="ed-asset-val" data-ti="${i}" data-ai="${ai}" data-tasset="value" value="${esc(assetValue(a))}" placeholder="${esc(ASSET_PLACEHOLDER[kind] || ASSET_PLACEHOLDER.image)}" autocomplete="off" spellcheck="false">
        <button class="btn ghost tiny" type="button" data-ed-act="del-asset" data-ti="${i}" data-ai="${ai}">移除</button>
      </div>`;
    }).join('');
    extra = `<div class="ed-assets">
      <div class="ed-assets-head">
        <span class="ed-assets-title">素材（${assets.length} 条）</span>
        <span class="muted">按顺序循环分配给各个广告组；图片填 image_hash、视频填 video_id，或直接填服务端文件路径</span>
        <button class="btn ghost tiny" type="button" data-ed-act="add-asset" data-ti="${i}">＋ 添加素材</button>
      </div>
      ${rows || '<div class="plan-more">还没有素材，点右上角「＋ 添加素材」。没有素材时也能预览结构，但真实投放前需要补上。</div>'}
    </div>`;
  }

  return `<article class="ed-task" data-task-card="${i}">
    <div class="ed-task-head">
      <span class="plan-idx">${i + 1}</span>
      <b data-task-title="${i}">${esc(name || '未命名任务')}</b>
      <span class="plan-chip ${rich ? 'info' : ''}">${rich ? '创建表单生成 · 富任务' : '批量任务'}</span>
      <span class="plan-chip" data-task-est="${i}">${esc(taskEstimate(task))}</span>
      <button class="btn ghost tiny ed-task-del" type="button" data-ed-act="del-task" data-ti="${i}">删除</button>
    </div>
    <div class="form ed-task-form">${fields.join('')}</div>
    ${extra}
  </article>`;
}

function renderTaskEditor() {
  const doc = state.editorDoc || {};
  const tasks = Array.isArray(doc.tasks) ? doc.tasks : [];
  if ($('editorDefaults')) $('editorDefaults').innerHTML = renderDefaultsForm(doc);
  if ($('editorTasks')) {
    $('editorTasks').innerHTML = tasks.length
      ? tasks.map((t, i) => renderTaskCard(t, i)).join('')
      : '<div class="plan-empty"><b>还没有任务</b><span>点右上角「＋ 添加任务」，每个任务代表一组素材与文案的投放配置。</span></div>';
  }
  refreshEditorSummary();
}

function refreshEditorSummary() {
  const doc = state.editorDoc || {};
  const tasks = Array.isArray(doc.tasks) ? doc.tasks : [];
  const d = (doc.defaults && typeof doc.defaults === 'object') ? doc.defaults : {};
  const assetCount = tasks.reduce((n, t) => n + (Array.isArray(t?.assets) ? t.assets.length : 0), 0);
  const richCount = tasks.filter(isRichTask).length;
  const pills = [`任务 ${tasks.length} 个`, `素材 ${assetCount} 条`, `默认设置 ${Object.keys(d).length} 项`];
  if (richCount) pills.push(`富任务 ${richCount} 个`);
  if ($('editorSummary')) $('editorSummary').innerHTML = pills.map(p => `<span class="plan-chip">${esc(p)}</span>`).join('');
  if ($('editorTaskCount')) $('editorTaskCount').textContent = tasks.length ? `共 ${tasks.length} 个任务` : '';
  document.querySelectorAll('[data-task-title]').forEach(el => {
    const t = tasks[Number(el.dataset.taskTitle)];
    if (t) el.textContent = String(t.name ?? '').trim() || '未命名任务';
  });
  document.querySelectorAll('[data-task-est]').forEach(el => {
    const t = tasks[Number(el.dataset.taskEst)];
    if (t) el.textContent = taskEstimate(t);
  });
}

function setJsonSync(text, bad) {
  const el = $('jsonSyncState');
  if (!el) return;
  el.textContent = text || '';
  el.classList.toggle('err', !!bad);
}

function normalizeEditorDoc(doc) {
  if (!doc || typeof doc !== 'object' || Array.isArray(doc)) return doc;
  if (doc.defaults == null || typeof doc.defaults !== 'object' || Array.isArray(doc.defaults)) doc.defaults = {};
  if (!Array.isArray(doc.tasks)) doc.tasks = [];
  return doc;
}
function cloneDoc(doc) { try { return JSON.parse(JSON.stringify(doc)); } catch { return {}; } }

function setEditorDoc(doc, { from = 'load' } = {}) {
  state.editorDoc = normalizeEditorDoc(cloneDoc(doc || {}));
  $('taskEditor').value = JSON.stringify(state.editorDoc, null, 2);
  if (from === 'json') setJsonSync('已从 JSON 同步到可视化表单');
  else if (from === 'visual') setJsonSync('已由可视化表单更新');
  else if (from === 'format') setJsonSync('校验通过，JSON 已格式化');
  else setJsonSync('');
  renderTaskEditor();
}

function commitEditorDoc() {
  if (!state.editorDoc) state.editorDoc = { defaults: {}, tasks: [] };
  $('taskEditor').value = JSON.stringify(state.editorDoc, null, 2);
  setJsonSync('已由可视化表单更新');
  refreshEditorSummary();
}

function edDefaults() {
  const doc = state.editorDoc || (state.editorDoc = { defaults: {}, tasks: [] });
  if (!doc.defaults || typeof doc.defaults !== 'object' || Array.isArray(doc.defaults)) doc.defaults = {};
  return doc.defaults;
}
function edTargeting() {
  const d = edDefaults();
  if (!d.targeting || typeof d.targeting !== 'object' || Array.isArray(d.targeting)) d.targeting = {};
  return d.targeting;
}
function pruneKey(obj, key) {
  if (obj && Object.prototype.hasOwnProperty.call(obj, key)) delete obj[key];
  return obj;
}
function cleanupDefaults(d) {
  if (d.targeting && typeof d.targeting === 'object' && Object.keys(d.targeting).length === 0) delete d.targeting;
}

function markInvalid(el, msg, inline) {
  el.classList.add('invalid');
  el.dataset.invalidMsg = msg || '格式不正确';
  if (inline) el.dataset.inlineBlock = '1'; else delete el.dataset.inlineBlock;
}
function clearInvalid(el) {
  el.classList.remove('invalid');
  delete el.dataset.invalidMsg;
  delete el.dataset.inlineBlock;
}
function firstInlineInvalid() {
  const el = document.querySelector('#view-editor .invalid[data-inline-block="1"]');
  if (!el) return null;
  return { el, msg: el.dataset.invalidMsg || '有字段格式不正确，请先修正' };
}
function scrollToField(el) {
  if (!el) return;
  const adv = el.closest('details');
  if (adv) adv.open = true;
  el.scrollIntoView({ block: 'center', behavior: 'smooth' });
}

const TASK_NUM_LABEL = { adset_count: '广告组数量', series_count: '系列条数', daily_budget: '日预算' };

function onDefaultInput(el) {
  clearInvalid(el);
  const key = el.dataset.ed;
  const v = String(el.value ?? '').trim();
  const d = edDefaults();
  if (key === 'link' || key === 'message') {
    if (v === '') pruneKey(d, key); else d[key] = v;
  } else if (key === 'daily_budget' || key === 'age_min' || key === 'age_max') {
    if (v === '') {
      pruneKey(d, key);
      if (key !== 'daily_budget') pruneKey(edTargeting(), key);
      cleanupDefaults(d);
    } else {
      const n = Number(v);
      const isAge = key === 'age_min' || key === 'age_max';
      if (!Number.isFinite(n) || !Number.isInteger(n) || n < (isAge ? 13 : 1) || (isAge && n > 65)) {
        markInvalid(el, key === 'daily_budget' ? '日预算必须是不小于 1 的整数' : '年龄必须是 13–65 的整数', true);
        return;
      }
      if (key === 'daily_budget') d[key] = n; else edTargeting()[key] = n;
    }
  }
  commitEditorDoc();
}

function onDefaultChange(el) {
  const d = edDefaults();
  if (el.dataset.edPub) {
    const tg = edTargeting();
    const list = metaOptions('publisher_platforms').map(p => String(p.value))
      .filter(v => { const cb = document.querySelector(`[data-ed-pub="${v}"]`); return cb && cb.checked; });
    if (list.length) tg.publisher_platforms = list; else pruneKey(tg, 'publisher_platforms');
    cleanupDefaults(d);
    commitEditorDoc();
    return;
  }
  if (el.dataset.ed) {
    const key = el.dataset.ed;
    const v = String(el.value ?? '');
    if (key === 'objective' || key === 'status' || key === 'billing_event' || key === 'optimization_goal' || key === 'bid_strategy') {
      if (v === '') pruneKey(d, key); else d[key] = v;
    } else if (key === 'device_platforms') {
      const tg = edTargeting();
      if (v === '') pruneKey(tg, 'device_platforms');
      else if (v === 'mobile,desktop') tg.device_platforms = ['mobile', 'desktop'];
      else tg.device_platforms = [v];
      cleanupDefaults(d);
    }
    commitEditorDoc();
  }
}

function onTaskInput(el) {
  clearInvalid(el);
  const i = Number(el.dataset.ti);
  const t = state.editorDoc?.tasks?.[i];
  if (!t) return;
  if (el.dataset.tasset === 'value') {
    const ai = Number(el.dataset.ai);
    const assets = Array.isArray(t.assets) ? t.assets : (t.assets = []);
    const a = assets[ai];
    if (!a) return;
    const raw = String(el.value ?? '').trim();
    const idKey = ASSET_ID_KEY[a.type || 'image'] || 'image_hash';
    ['path', 'image_hash', 'video_id', 'object_story_id'].forEach(k => pruneKey(a, k));
    if (raw) {
      const looksPath = /[\\/]/.test(raw) || /\.(jpe?g|png|gif|webp|mp4|mov|m4v|avi|mkv)$/i.test(raw);
      if (looksPath) a.path = raw; else a[idKey] = raw;
    }
    commitEditorDoc();
    return;
  }
  const key = el.dataset.tk;
  if (key === 'name') {
    const raw = String(el.value ?? '').trim();
    if (raw === '') pruneKey(t, 'name'); else t.name = raw;
  } else if (key === 'adset_count' || key === 'series_count' || key === 'daily_budget') {
    const raw = String(el.value ?? '').trim();
    if (raw === '') pruneKey(t, key);
    else {
      const n = Number(raw);
      if (!Number.isFinite(n) || !Number.isInteger(n) || n < 1) {
        markInvalid(el, `「${TASK_NUM_LABEL[key] || key}」必须是不小于 1 的整数`, true);
        return;
      }
      t[key] = n;
    }
  }
  commitEditorDoc();
}

function onTaskChange(el) {
  const i = Number(el.dataset.ti);
  const t = state.editorDoc?.tasks?.[i];
  if (!t) return;
  if (el.dataset.tasset === 'type') {
    const ai = Number(el.dataset.ai);
    const assets = Array.isArray(t.assets) ? t.assets : [];
    const a = assets[ai];
    if (!a) return;
    const oldVal = assetValue(a);
    const newKind = el.value || 'image';
    const rebuilt = { type: newKind };
    if (oldVal) {
      const looksPath = /[\\/]/.test(oldVal) || /\.(jpe?g|png|gif|webp|mp4|mov|m4v|avi|mkv)$/i.test(oldVal);
      if (looksPath) rebuilt.path = oldVal; else rebuilt[ASSET_ID_KEY[newKind] || 'image_hash'] = oldVal;
    }
    assets[ai] = rebuilt;
    state.editorDoc.tasks = state.editorDoc.tasks || [];
    renderTaskEditor();
    commitEditorDoc();
    return;
  }
  const key = el.dataset.tk;
  if (key === 'objective') {
    const v = String(el.value ?? '');
    const cam = (t.campaign && typeof t.campaign === 'object') ? t.campaign : null;
    if (v === '') {
      if (cam) { pruneKey(cam, 'objective'); if (!Object.keys(cam).length) pruneKey(t, 'campaign'); }
      pruneKey(t, 'objective');
    } else if (Object.prototype.hasOwnProperty.call(t, 'objective') && !cam) {
      t.objective = v;
    } else {
      if (!t.campaign || typeof t.campaign !== 'object') t.campaign = {};
      t.campaign.objective = v;
    }
  } else if (key === 'status') {
    const v = String(el.value ?? '');
    if (v === '') pruneKey(t, 'status'); else t.status = v;
  }
  commitEditorDoc();
}

function onCountryAdd(el) {
  const code = String(el.value || '');
  if (!code) return;
  const d = edDefaults();
  const tg = edTargeting();
  const list = Array.isArray(tg.countries) ? tg.countries.map(String) : [];
  if (!list.includes(code)) list.push(code);
  tg.countries = list;
  renderTaskEditor();
  commitEditorDoc();
  const sel = $('edCountryAdd');
  if (sel) sel.focus();
}

function handleEditorClick(e) {
  const btn = e.target.closest('[data-ed-act]');
  if (!btn) return;
  const act = btn.dataset.edAct;
  const doc = state.editorDoc || (state.editorDoc = { defaults: {}, tasks: [] });
  const tasks = Array.isArray(doc.tasks) ? doc.tasks : (doc.tasks = []);
  if (act === 'add-task') {
    const used = new Set(tasks.map(t => String(t?.name ?? '')));
    let n = tasks.length + 1;
    let name = `新任务-${n}`;
    while (used.has(name)) { n += 1; name = `新任务-${n}`; }
    tasks.push({ name, adset_count: 1 });
    renderTaskEditor();
    commitEditorDoc();
    const input = document.querySelector(`[data-ti="${tasks.length - 1}"][data-tk="name"]`);
    if (input) { input.scrollIntoView({ block: 'center', behavior: 'smooth' }); input.focus(); input.select(); }
    toast('已添加任务', 'success');
    return;
  }
  if (act === 'del-task') {
    const i = Number(btn.dataset.ti);
    if (!tasks[i]) return;
    const removed = tasks.splice(i, 1)[0];
    renderTaskEditor();
    commitEditorDoc();
    toast(`已删除任务「${removed?.name || '未命名'}」`);
    return;
  }
  if (act === 'add-asset') {
    const i = Number(btn.dataset.ti);
    const t = tasks[i];
    if (!t) return;
    if (!Array.isArray(t.assets)) t.assets = [];
    t.assets.push({ type: 'image', image_hash: '' });
    renderTaskEditor();
    commitEditorDoc();
    const input = document.querySelector(`[data-ti="${i}"][data-ai="${t.assets.length - 1}"][data-tasset="value"]`);
    if (input) { input.scrollIntoView({ block: 'center', behavior: 'smooth' }); input.focus(); }
    return;
  }
  if (act === 'del-asset') {
    const i = Number(btn.dataset.ti), ai = Number(btn.dataset.ai);
    const t = tasks[i];
    if (!t || !Array.isArray(t.assets)) return;
    t.assets.splice(ai, 1);
    renderTaskEditor();
    commitEditorDoc();
    return;
  }
  if (act === 'del-country') {
    const d = edDefaults();
    const tg = edTargeting();
    const code = String(btn.dataset.code || '');
    tg.countries = (Array.isArray(tg.countries) ? tg.countries : []).filter(c => String(c) !== code);
    if (!tg.countries.length) pruneKey(tg, 'countries');
    cleanupDefaults(d);
    renderTaskEditor();
    commitEditorDoc();
    const sel = $('edCountryAdd');
    if (sel) sel.focus();
  }
}

function onJsonEditorInput() {
  clearTimeout(editorJsonTimer);
  editorJsonTimer = setTimeout(() => {
    const raw = $('taskEditor').value;
    let doc;
    try { doc = JSON.parse(raw); }
    catch (e) { setJsonSync('JSON 暂不可解析：' + e.message, true); return; }
    if (!doc || typeof doc !== 'object' || Array.isArray(doc)) { setJsonSync('顶层必须是 { defaults, tasks } 对象', true); return; }
    state.editorDoc = normalizeEditorDoc(doc);
    renderTaskEditor();
    setJsonSync('已从 JSON 同步到可视化表单');
  }, 350);
}

function validateEditorDoc(doc) {
  const errs = [];
  if (!doc || typeof doc !== 'object' || Array.isArray(doc)) return [{ msg: '顶层必须是对象：{ "defaults": {…}, "tasks": [ … ] }' }];
  if (doc.defaults != null && (typeof doc.defaults !== 'object' || Array.isArray(doc.defaults))) errs.push({ msg: 'defaults 必须是对象' });
  if (!Array.isArray(doc.tasks)) return errs.concat([{ msg: '缺少 tasks 数组，至少需要放一个任务' }]);
  if (!doc.tasks.length) errs.push({ msg: '至少需要一个任务，点「＋ 添加任务」添加' });
  const seen = new Map();
  doc.tasks.forEach((t, i) => {
    if (!t || typeof t !== 'object' || Array.isArray(t)) { errs.push({ msg: `第 ${i + 1} 个任务必须是对象` }); return; }
    const name = String(t.name ?? '').trim();
    const nameSel = `[data-ti="${i}"][data-tk="name"]`;
    if (!name) errs.push({ msg: `第 ${i + 1} 个任务缺少名称`, sel: nameSel });
    else if (seen.has(name)) errs.push({ msg: `任务名称重复：「${name}」`, sel: nameSel, extraSel: `[data-ti="${seen.get(name)}"][data-tk="name"]` });
    if (name && !seen.has(name)) seen.set(name, i);
    [['adset_count', '广告组数量', 1], ['series_count', '系列条数', 1], ['daily_budget', '日预算', 1]].forEach(([k, label, min]) => {
      if (t[k] == null || t[k] === '') return;
      const n = Number(t[k]);
      if (!Number.isFinite(n) || !Number.isInteger(n) || n < min) errs.push({ msg: `第 ${i + 1} 个任务的「${label}」必须是不小于 ${min} 的整数`, sel: `[data-ti="${i}"][data-tk="${k}"]` });
    });
  });
  const d = (doc.defaults && typeof doc.defaults === 'object') ? doc.defaults : {};
  if (d.daily_budget != null && d.daily_budget !== '') {
    const n = Number(d.daily_budget);
    if (!Number.isFinite(n) || !Number.isInteger(n) || n < 1) errs.push({ msg: '默认日预算必须是不小于 1 的整数', sel: '[data-ed="daily_budget"]' });
  }
  const tg = (d.targeting && typeof d.targeting === 'object') ? d.targeting : {};
  [['age_min', '年龄下限'], ['age_max', '年龄上限']].forEach(([k, label]) => {
    if (tg[k] == null || tg[k] === '') return;
    const n = Number(tg[k]);
    if (!Number.isFinite(n) || !Number.isInteger(n) || n < 13 || n > 65) {
      errs.push({ msg: `默认${label}必须是 13–65 的整数`, sel: `[data-ed="${k}"]` });
    }
  });
  if (tg.age_min != null && tg.age_max != null && tg.age_min !== '' && tg.age_max !== '' && Number(tg.age_min) > Number(tg.age_max)) {
    errs.push({ msg: '默认年龄下限不能大于上限', sel: '[data-ed="age_min"]' });
  }
  return errs;
}

function readEditorJson() {
  try { return JSON.parse($('taskEditor').value); }
  catch (e) { throw new Error('JSON 格式错误：' + e.message); }
}

function runEditorValidation(doc) {
  document.querySelectorAll('#view-editor .invalid').forEach(el => clearInvalid(el));
  const errs = validateEditorDoc(doc);
  errs.forEach(err => {
    [err.sel, err.extraSel].forEach(sel => {
      if (!sel) return;
      const el = document.querySelector('#view-editor ' + sel);
      if (el) markInvalid(el, err.msg);
    });
  });
  if (errs.length && errs[0].sel) {
    scrollToField(document.querySelector('#view-editor ' + errs[0].sel));
  }
  return errs;
}

function bindTaskEditor() {
  const root = $('view-editor');
  if (!root) return;
  root.addEventListener('input', (e) => {
    const el = e.target;
    if (el.id === 'taskEditor') { onJsonEditorInput(); return; }
    if (el.tagName === 'SELECT') return;
    if (el.dataset.ed && !el.dataset.edPub) { onDefaultInput(el); return; }
    if (el.dataset.ti !== undefined && el.dataset.tasset !== 'type') onTaskInput(el);
  });
  root.addEventListener('change', (e) => {
    const el = e.target;
    if (el.id === 'taskEditor') return;
    if (el.dataset.edCountryAdd) { onCountryAdd(el); return; }
    if (el.dataset.edPub) { onDefaultChange(el); return; }
    if (el.tagName === 'SELECT' && el.dataset.ed) { onDefaultChange(el); return; }
    if (el.tagName === 'SELECT' && el.dataset.ti !== undefined) { onTaskChange(el); }
  });
  root.addEventListener('click', handleEditorClick);
}

/* ============================ appearance / theme ============================ */

const THEME_KEY = 'addesk.theme.v1';

function themeMode() {
  try {
    const v = localStorage.getItem(THEME_KEY);
    return (v === 'light' || v === 'dark') ? v : 'auto';
  } catch (e) { return 'auto'; }
}
function systemPrefersDark() {
  return !!(window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches);
}
function applyTheme(mode, opts) {
  const m = (mode === 'light' || mode === 'dark') ? mode : 'auto';
  const root = document.documentElement;
  if (m === 'auto') root.removeAttribute('data-theme');
  else root.setAttribute('data-theme', m);
  try {
    if (m === 'auto') localStorage.removeItem(THEME_KEY);
    else localStorage.setItem(THEME_KEY, m);
  } catch (e) { /* 隐私模式下仅本次生效 */ }
  state.theme = m;
  const resolved = m === 'auto' ? (systemPrefersDark() ? 'dark' : 'light') : m;
  document.querySelectorAll('[data-theme-opt]').forEach(btn => {
    const on = btn.dataset.themeOpt === m;
    btn.classList.toggle('active', on);
    btn.setAttribute('aria-pressed', on ? 'true' : 'false');
  });
  document.querySelectorAll('[data-theme-note]').forEach(el => {
    el.textContent = m === 'auto' ? `跟随系统（当前${resolved === 'dark' ? '深色' : '浅色'}）` : (m === 'dark' ? '深色模式' : '浅色模式');
  });
  // Canvas 图表用 CSS 变量取色，主题切换后需要重绘
  if (state.currentView === 'reports') {
    requestAnimationFrame(() => { try { drawReportChart(); } catch (e) {} });
  }
  if (opts && opts.toast) {
    toast(m === 'auto' ? '外观：跟随系统' : (m === 'dark' ? '已切换到深色模式' : '已切换到浅色模式'), 'success');
  }
}

function bindTheme() {
  document.addEventListener('click', (e) => {
    const btn = e.target.closest('[data-theme-opt]');
    if (!btn) return;
    applyTheme(btn.dataset.themeOpt, { toast: true });
  });
  if (window.matchMedia) {
    const mq = window.matchMedia('(prefers-color-scheme: dark)');
    const onChange = () => { if (state.theme === 'auto') applyTheme('auto'); };
    if (mq.addEventListener) mq.addEventListener('change', onChange);
    else if (mq.addListener) mq.addListener(onChange);
  }
}

/* ============================ platforms · multi-channel hub ============================ */

const PF_STATUS_TONE = { connected: 'ok', configured: 'info', partial: 'warn', unconfigured: 'muted' };

function pfFind(pid) { return (state.platforms || []).find(p => p.id === pid) || null; }

function pfAccountValue(p) {
  if (!p) return '';
  const accs = p.accounts || [];
  const d = accs.find(a => a.default) || accs[0];
  return d ? (d.primary || '') : '';
}
function pfAccountRowHtml(p, a) {
  const extra = (p.account_fields || []).slice(1)
    .map(f => (a.fields && a.fields[f.key]) ? `${String(f.label).split(' ')[0]} ${a.fields[f.key]}` : '')
    .filter(Boolean).join(' · ');
  return `<div class="pf-acc-row" data-pf-account="${esc(a.id)}">
    <span class="pf-acc-dot${a.default ? ' on' : ''}" aria-hidden="true"></span>
    <div class="pf-acc-info">
      <b>${esc(a.name)}${a.default ? ' <span class="pf-acc-default">默认</span>' : ''}</b>
      <span class="pf-acc-id">${esc(a.primary || '')}${extra ? ' · ' + esc(extra) : ''}</span>
    </div>
    <div class="pf-acc-ops">
      ${a.default ? '' : `<button type="button" class="pf-op" data-pf-acct-default="${esc(a.id)}" data-pf-pid="${esc(p.id)}" title="设为默认账户">设为默认</button>`}
      <button type="button" class="pf-op" data-pf-acct-edit="${esc(a.id)}" data-pf-pid="${esc(p.id)}">编辑</button>
      <button type="button" class="pf-op del" data-pf-acct-del="${esc(a.id)}" data-pf-pid="${esc(p.id)}" title="删除账户">×</button>
    </div>
  </div>`;
}
function pfFilledCount(p) { return (p.fields || []).filter(f => f.set).length; }
function pfCapHtml(p, withPending) {
  return (p.capabilities || []).map(c => {
    const ready = !!c.ready;
    return `<span class="pf-cap${ready ? ' ready' : ''}">${esc(c.name)}${(!ready && withPending !== false) ? '<i>待接入</i>' : ''}</span>`;
  }).join('');
}

async function loadPlatforms() {
  try {
    const d = await api('/api/platforms');
    state.platforms = d.platforms || [];
    state.platformSummary = d.summary || null;
    renderPlatformsHero();
    renderPlatformsGrid();
    renderSettingsChannelNote();
    renderMePlatforms();
    if (typeof applyPlatformEntitlements === 'function') applyPlatformEntitlements();
    renderCreateChannels();
    refreshCreatePlatformView();
    refreshCreateHeading();
    if (state.accountPoolReady) refreshAccountPoolUI();
    return d;
  } catch (e) {
    if ($('pfGrid')) $('pfGrid').innerHTML = `<div class="run-empty"><b>渠道状态读取失败</b><span>${esc(e.message)}</span></div>`;
    if ($('pfHeroPills')) $('pfHeroPills').innerHTML = '<span class="env-pill bad">读取失败</span>';
    return null;
  }
}

function renderPlatformsHero() {
  const s = state.platformSummary || {};
  const list = state.platforms || [];
  const title = $('pfHeroTitle'), pills = $('pfHeroPills');
  if (title) title.textContent = `渠道接入 · 共 ${s.total ?? list.length} 个海外投放平台`;
  if (pills) {
    pills.innerHTML = [
      `<span class="env-pill ok">可投放 ${s.adapter_ready ?? 0}</span>`,
      `<span class="env-pill info">已配置 ${s.configured ?? 0} / ${s.total ?? list.length}</span>`,
      (s.partial ? `<span class="env-pill warn">待完善 ${s.partial}</span>` : ''),
      `<span class="env-pill">投放账户 ${s.accounts_total ?? 0} 个</span>`,
      `<span class="env-pill">凭据仅存凭据保险库</span>`,
    ].filter(Boolean).join('');
  }
}

function platformCardHtml(p) {
  const tone = PF_STATUS_TONE[p.status] || 'muted';
  const credSet = Number(p.cred_set || 0), credTotal = Number(p.cred_total || (p.fields || []).length);
  const accts = p.accounts || [];
  const def = accts.find(a => a.default) || accts[0];
  return `<article class="pf-card${p.adapter_ready ? ' ready' : ''}" data-pf-card="${esc(p.id)}">
    <div class="pf-card-head">
      <span class="pf-mark" style="--pf-c:${esc(p.color)}" aria-hidden="true">${platformMarkInner(p)}</span>
      <div class="pf-card-title">
        <b>${esc(p.name)}</b>
        <span class="muted">${esc(p.vendor)} · ${esc(p.region)}</span>
      </div>
      <div class="pf-card-tags">
        <span class="pf-lvl${p.adapter_ready ? ' ready' : ''}">${esc(p.level_label)}</span>
        <span class="pf-status ${tone}">${esc(p.status_label)}</span>
      </div>
    </div>
    <p class="pf-card-sum">${esc(p.summary)}</p>
    <div class="pf-card-meta">
      <span class="pf-meta-k">默认账户</span>
      <span class="pf-meta-v${def ? '' : ' unset'}">${def ? esc(`${def.name} · ${def.primary}`) : '未添加'}</span>
      <span class="pf-meta-k">渠道凭据</span>
      <span class="pf-meta-v">${credSet} / ${credTotal} 项已保存${p.credentials_ok ? ' · 就绪' : ''}</span>
    </div>
    <div class="pf-accounts">
      <div class="pf-acc-head">
        <span class="pf-acc-title">投放账户 <em>${accts.length}</em></span>
        <button class="btn ghost tiny" type="button" data-pf-acct-add="${esc(p.id)}">＋ 添加账户</button>
      </div>
      ${accts.length ? accts.map(a => pfAccountRowHtml(p, a)).join('') : `<div class="pf-acc-empty">还没有账户：点「添加账户」录入${esc(p.account_label)}；同一渠道可添加多个，创建广告时可多选一起投放。</div>`}
    </div>
    <div class="pf-caps">${pfCapHtml(p)}</div>
    ${(p.missing || []).length ? `<div class="pf-missing">还缺：${esc(p.missing.slice(0, 3).join('、'))}${p.missing.length > 3 ? ' 等' : ''}</div>` : ''}
    <div class="pf-card-foot">
      <button class="btn ghost tiny" type="button" data-pf-test="${esc(p.id)}">校验配置</button>
      <button class="btn tiny" type="button" data-pf-open="${esc(p.id)}">配置凭据</button>
      <span class="muted pf-card-note">${p.adapter_ready ? 'API 已接入，可多账户干跑 / live' : '适配器待接入 · 仅保存与格式校验'}</span>
    </div>
  </article>`;
}

function renderPlatformsGrid() {
  const el = $('pfGrid');
  if (!el) return;
  const list = state.platforms || [];
  if (!list.length) {
    el.innerHTML = '<div class="run-empty"><b>正在读取渠道…</b><span>稍候片刻即可看到全部渠道状态。</span></div>';
    return;
  }
  el.innerHTML = list.map(platformCardHtml).join('');
}

function renderSettingsChannelNote() {
  const el = $('settingsChannelNote');
  const s = state.platformSummary;
  if (!el || !s) return;
  const others = Math.max(0, (s.total || 0) - 1);
  el.textContent = `Meta 已接入并可投放；其余 ${others} 个渠道（TikTok、Google Ads、Kwai 等）已预留凭据与格式校验。当前已配置 ${s.configured || 0} / ${s.total || 0}，投放账户 ${s.accounts_total || 0} 个，适配器就绪 ${s.adapter_ready || 0}。多账户在「渠道接入」中管理。`;
}

function pfStatusBanner(p) {
  const tone = p.status === 'connected' ? 'ok' : (p.status === 'configured' ? 'info' : (p.status === 'partial' ? 'warn' : 'muted'));
  const icons = { ok: '✓', info: 'i', warn: '!', muted: 'i' };
  const n = Number(p.accounts_count || 0);
  const credMissing = (p.missing || []).filter(x => x !== '投放账户');
  let detail = '';
  if (p.status === 'connected') detail = `渠道令牌与 ${n} 个投放账户已就绪，可多选账户干跑或显式 live 执行。`;
  else if (p.status === 'configured') detail = `渠道令牌与 ${n} 个投放账户已保存并通过格式校验；API 适配器接入后即可投放。`;
  else if (p.status === 'partial') {
    detail = !p.credentials_ok
      ? '还有必填凭据未完成：' + (credMissing.length ? credMissing.join('、') : '请补全凭据')
      : `渠道凭据已就绪，还缺投放账户：点下方「添加投放账户」录入至少一个${p.account_label}。`;
  } else detail = '尚未填写渠道凭据；保存凭据并添加投放账户后即可完成接入准备。';
  return `<div class="pf-banner ${tone}"><span class="pf-banner-ico">${icons[tone]}</span><div><b>${esc(p.status_label)}</b><span>${esc(detail)}</span></div></div>`;
}

function openPlatformModal(pid, opts) {
  const p = pfFind(pid);
  if (!p) { toast('未找到该渠道', 'error'); return; }
  const o = opts || {};
  state.pfModal = { id: pid };
  const mark = $('pfModalMark');
  if (mark) { mark.innerHTML = platformMarkInner(p); mark.style.setProperty('--pf-c', p.color); }
  if ($('pfModalName')) $('pfModalName').textContent = p.name;
  if ($('pfModalVendor')) $('pfModalVendor').textContent = `${p.vendor} · ${p.region}`;
  if ($('pfModalStatus')) $('pfModalStatus').innerHTML = pfStatusBanner(p);
  if ($('pfModalSummary')) $('pfModalSummary').textContent = p.summary;
  const meta = $('pfModalMeta');
  if (meta) {
    meta.innerHTML = [
      `<div class="pf-modal-line"><span class="pf-meta-k">适配器</span><span class="pf-meta-v">${esc(p.adapter_note)}</span></div>`,
      `<div class="pf-modal-line"><span class="pf-meta-k">投放账户</span><span class="pf-meta-v">${(p.accounts_count || 0) ? `${p.accounts_count} 个${(() => { const d = (p.accounts || []).find(a => a.default) || (p.accounts || [])[0]; return d ? ' · 默认 ' + esc(d.name) + '（' + esc(d.primary) + '）' : ''; })()}` : '未添加 · 点下方「添加投放账户」可录入多个'}</span></div>`,
      `<div class="pf-modal-line"><span class="pf-meta-k">能力</span><span class="pf-caps">${pfCapHtml(p)}</span></div>`,
      p.portal ? `<div class="pf-modal-line"><span class="pf-meta-k">官网 / 文档</span><a class="pf-link" href="${esc(p.portal.url)}" target="_blank" rel="noopener noreferrer">${esc(p.portal.label)} ↗</a></div>` : '',
      (p.env_overrides && p.env_overrides.length) ? `<div class="pf-env-note">环境变量优先生效：${esc(p.env_overrides.join('、'))}</div>` : '',
    ].filter(Boolean).join('');
  }
  if ($('pfModalGuide')) $('pfModalGuide').innerHTML = `<ol>${(p.guide || []).map(g => `<li>${esc(g)}</li>`).join('')}</ol>`;
  const form = $('pfModalForm');
  if (form) {
    form.innerHTML = (p.fields || []).map(f => {
      const flag = f.secret
        ? `<span class="pf-secret-flag${f.set ? ' ok' : ''}">${f.set ? '已保存' + (f.source === 'env' ? '（环境变量）' : '') + ' · 留空保持' : '未设置'}</span>`
        : '';
      const ph = (f.secret && f.set) ? '已保存，留空保持原值' : (f.placeholder || '');
      const val = f.secret ? '' : (f.value || '');
      return `<div class="field pf-field">
        <div class="pf-label-row"><label for="pf_${esc(f.key)}">${esc(f.label)}${f.required ? ' <span class="req">*</span>' : ''}</label>${flag}</div>
        <input id="pf_${esc(f.key)}" data-pf-field="${esc(f.key)}" data-pf-secret="${f.secret ? '1' : '0'}" type="${f.secret ? 'password' : 'text'}" autocomplete="off" spellcheck="false" value="${esc(val)}" placeholder="${esc(ph)}">
        <small class="cfg-hint">${esc(f.hint || '')}</small>
      </div>`;
    }).join('');
  }
  const canLive = p.id === 'facebook' && p.adapter_ready;
  if ($('pfLiveChkWrap')) $('pfLiveChkWrap').hidden = !canLive;
  if ($('pfLiveChk')) $('pfLiveChk').checked = false;
  if ($('pfTestBtn')) $('pfTestBtn').textContent = canLive ? '校验 / 探测' : '离线校验';
  if ($('pfModalResult')) $('pfModalResult').innerHTML = '';
  show('pfModalMsg', '');
  $('platformModal').hidden = false;
  if (o.test) runPlatformTest(pid);
}

async function savePlatformFromModal() {
  const modal = state.pfModal;
  if (!modal) return;
  const p = pfFind(modal.id);
  if (!p) return;
  const body = {};
  let bad = '';
  document.querySelectorAll('#pfModalForm [data-pf-field]').forEach(el => {
    const key = el.dataset.pfField;
    const secret = el.dataset.pfSecret === '1';
    const val = String(el.value ?? '').trim();
    el.classList.remove('invalid');
    if (secret) { if (val) body[key] = val; }
    else {
      body[key] = val;
      const f = (p.fields || []).find(x => x.key === key);
      if (f && f.required && !val) {
        el.classList.add('invalid');
        if (!bad) bad = `请填写「${f.label}」`;
      }
    }
  });
  if (bad) {
    show('pfModalMsg', bad, true);
    const first = document.querySelector('#pfModalForm .invalid');
    if (first) first.focus();
    return;
  }
  const pid = modal.id;
  const btn = $('pfSaveBtn');
  if (btn) btn.disabled = true;
  show('pfModalMsg', '正在保存…');
  try {
    const d = await post('/api/platforms/' + encodeURIComponent(pid), body);
    applyPlatformUpdate(d.platform, d.summary);
    openPlatformModal(pid);
    show('pfModalMsg', '配置已保存：非敏感字段写入服务配置，密钥只存入凭据保险库');
    toast(`${p.name} 配置已保存`, 'success');
    refreshStatus();
  } catch (e) {
    show('pfModalMsg', '保存失败：' + e.message, true);
  } finally {
    if (btn) btn.disabled = false;
  }
}

function applyPlatformUpdate(platform, summary) {
  if (platform) {
    const idx = (state.platforms || []).findIndex(x => x.id === platform.id);
    if (idx >= 0) state.platforms[idx] = platform; else (state.platforms = state.platforms || []).push(platform);
  }
  if (summary) state.platformSummary = summary;
  renderPlatformsHero();
  renderPlatformsGrid();
  renderSettingsChannelNote();
  renderMePlatforms();
  renderCreateChannels();
  refreshCreatePlatformView();
  refreshCreateHeading();
  if (state.accountPoolReady) refreshAccountPoolUI();
  if (state.currentView === 'me' && state.me) {
    state.me.platforms = state.platformSummary || state.me.platforms;
    renderMe(state.me);
  }
}

function openAccountModal(pid, aid) {
  const p = pfFind(pid);
  if (!p) { toast('未找到该渠道', 'error'); return; }
  const acc = aid ? (p.accounts || []).find(a => a.id === aid) : null;
  state.pfAcct = { pid, aid: aid || null, verify: null };
  const mark = $('pfAcctMark');
  if (mark) { mark.innerHTML = platformMarkInner(p); mark.style.setProperty('--pf-c', p.color); }
  if ($('pfAcctTitle')) $('pfAcctTitle').textContent = acc ? `编辑 ${p.name} 账户` : `添加 ${p.name} 账户`;
  if ($('pfAcctSub')) $('pfAcctSub').textContent = `${p.vendor} · ${p.account_label}`;
  if ($('pfAcctBannerTitle')) $('pfAcctBannerTitle').textContent = acc ? `编辑账户「${acc.name}」` : '录入投放账户';
  if ($('pfAcctBannerText')) {
    let t = `同一渠道可添加多个账户，创建广告时可勾选多个账户让同一素材一次投多个账号；当前渠道已有 ${p.accounts_count || 0} 个账户。`;
    if (!p.credentials_ok) {
      t += p.adapter_ready
        ? ' 渠道凭据尚未配置完整：Meta 账户保存前必须通过 Meta API 自检，请先在「配置凭据」保存访问令牌，否则无法添加账户。'
        : ' 渠道凭据尚未配置完整：该渠道适配器待接入，可先添加账户，保存前仅做离线格式自检。';
    }
    $('pfAcctBannerText').textContent = t;
  }
  const form = $('pfAcctForm');
  if (form) {
    const f = acc ? (acc.fields || {}) : {};
    let html = `<div class="field pf-field">
      <label for="pf_acct_name">账户昵称 <span class="req">*</span></label>
      <input id="pf_acct_name" data-pf-af="__name" value="${esc(acc ? acc.name : '')}" placeholder="例如：北美01" autocomplete="off" maxlength="64">
      <small class="cfg-hint">用于在创建页与任务名称里区分账户</small>
    </div>`;
    html += (p.account_fields || []).map(af => `<div class="field pf-field">
      <label for="pf_af_${esc(af.key)}">${esc(af.label)}${af.required ? ' <span class="req">*</span>' : ''}</label>
      <input id="pf_af_${esc(af.key)}" data-pf-af="${esc(af.key)}" value="${esc(f[af.key] || '')}" placeholder="${esc(af.placeholder || '')}" autocomplete="off" spellcheck="false">
      <small class="cfg-hint">${esc(af.hint || '')}</small>
    </div>`).join('');
    form.innerHTML = html;
  }
  if ($('pfAcctDefault')) $('pfAcctDefault').checked = acc ? !!acc.default : !(p.accounts_count || 0);
  if ($('pfAcctVerify')) { $('pfAcctVerify').hidden = true; $('pfAcctVerify').innerHTML = ''; }
  if ($('pfAcctCheck')) $('pfAcctCheck').disabled = false;
  if ($('pfAcctSave')) $('pfAcctSave').disabled = false;
  show('pfAcctMsg', '');
  if ($('pfAccountModal')) $('pfAccountModal').hidden = false;
  setTimeout(() => { const el = $('pf_acct_name'); if (el) el.focus(); }, 0);
  document.querySelectorAll('#pfAcctForm .invalid').forEach(el => el.classList.remove('invalid'));
}

function closeAccountModal() {
  const m = $('pfAccountModal');
  if (m) m.hidden = true;
  if ($('pfAcctVerify')) { $('pfAcctVerify').hidden = true; $('pfAcctVerify').innerHTML = ''; }
  state.pfAcct = null;
}

function collectAccountForm() {
  const cur = state.pfAcct;
  const p = cur ? pfFind(cur.pid) : null;
  const nameEl = $('pf_acct_name');
  const name = nameEl ? nameEl.value.trim() : '';
  const body = { name, default: !!($('pfAcctDefault') && $('pfAcctDefault').checked) };
  let bad = '';
  if (nameEl) nameEl.classList.toggle('invalid', !name);
  if (!name) bad = '请填写账户昵称（例如：北美01）';
  if (p) {
    document.querySelectorAll('#pfAcctForm [data-pf-af]').forEach(el => {
      const key = el.dataset.pfAf;
      if (key === '__name') return;
      el.classList.remove('invalid');
      const val = el.value.trim();
      body[key] = val;
      const af = (p.account_fields || []).find(x => x.key === key);
      if (af && af.required && !val) { el.classList.add('invalid'); if (!bad) bad = `请填写「${af.label}」`; }
    });
  }
  return { body, bad };
}

function renderAccountVerify(res) {
  const box = $('pfAcctVerify');
  if (!box) return;
  const checks = (res && res.checks) || [];
  if (!checks.length && !(res && res.message)) { box.hidden = true; box.innerHTML = ''; return; }
  const ok = !!(res && res.ok);
  const rows = checks.map(c => {
    const cls = c.skipped ? 'skip' : (c.ok ? 'ok' : 'bad');
    const ico = c.skipped ? '–' : (c.ok ? '✓' : '✗');
    return `<div class="pf-check ${cls}"><span class="pf-check-ico" aria-hidden="true">${ico}</span><div class="pf-check-text"><b>${esc(c.label)}</b><span>${esc(c.detail || '')}</span></div></div>`;
  }).join('');
  const summary = String((res && res.message) || '').replace(/^自检(?:未通过|通过)[：:]\s*/, '');
  box.hidden = false;
  box.innerHTML = `<div class="pf-result ${ok ? 'ok' : 'bad'}">
      <div class="pf-result-head"><b>${ok ? '自检通过' : '自检未通过'}</b><span>${esc(summary)}</span></div>
      ${rows ? `<div class="pf-checks">${rows}</div>` : ''}
      ${(!ok && res && res.need_credentials) ? '<div class="pf-result-foot"><button type="button" class="link-btn" data-acct-goto-cred>去配置 Meta 凭据 →</button></div>' : ''}
    </div>`;
}

async function runAccountCheck(announce) {
  const cur = state.pfAcct;
  if (!cur) return null;
  const p = pfFind(cur.pid);
  if (!p) return null;
  const { body, bad } = collectAccountForm();
  if (bad) {
    show('pfAcctMsg', bad, true);
    const f = document.querySelector('#pfAcctForm .invalid');
    if (f) f.focus();
    return null;
  }
  const btn = $('pfAcctCheck');
  if (btn) btn.disabled = true;
  show('pfAcctMsg', p.adapter_ready
    ? '正在自检：向 Meta 发起只读请求，核验令牌与账户（及主页）是否有效…'
    : `正在自检：${p.name} 适配器待接入，仅做离线格式校验…`);
  const payload = Object.assign({}, body, cur.aid ? { aid: cur.aid } : {});
  try {
    const res = await post(`/api/platforms/${encodeURIComponent(cur.pid)}/accounts/check`, payload);
    if (state.pfAcct !== cur) return res;
    cur.verify = res;
    renderAccountVerify(res);
    show('pfAcctMsg', res.ok ? '' : '账户未保存：请按上方自检结果修正后重试', !res.ok);
    if (announce) toast(res.ok ? '自检通过' : '自检未通过', res.ok ? 'success' : 'error');
    return res;
  } catch (e) {
    const res = { ok: false, checks: [], message: '自检请求失败：' + e.message };
    cur.verify = res;
    renderAccountVerify(res);
    show('pfAcctMsg', '自检失败：' + e.message, true);
    return res;
  } finally {
    if (btn) btn.disabled = false;
  }
}

async function saveAccountFromModal() {
  const cur = state.pfAcct;
  if (!cur) return;
  const p = pfFind(cur.pid);
  if (!p) return;
  const { body, bad } = collectAccountForm();
  if (bad) {
    show('pfAcctMsg', bad, true);
    const f = document.querySelector('#pfAcctForm .invalid');
    if (f) f.focus();
    return;
  }
  const btn = $('pfAcctSave');
  if (btn) btn.disabled = true;
  try {
    // 保存前强制自检：未通过绝不提交新增 / 修改
    const res = await runAccountCheck(false);
    if (!res || !res.ok) {
      show('pfAcctMsg', '账户未保存：请按上方自检结果修正后重试', true);
      return;
    }
    show('pfAcctMsg', '自检通过，正在保存…');
    body.verify = true;  // 后端会再核验一次，防止绕过界面直接写接口
    const url = cur.aid
      ? `/api/platforms/${encodeURIComponent(cur.pid)}/accounts/${encodeURIComponent(cur.aid)}`
      : `/api/platforms/${encodeURIComponent(cur.pid)}/accounts`;
    const d = await post(url, body);
    applyPlatformUpdate(d.platform, d.summary);
    const accName = (d.account && d.account.name) || body.name;
    closeAccountModal();
    toast(`${p.name} 账户「${accName}」已保存（自检通过）`, 'success');
    refreshStatus();
  } catch (e) {
    show('pfAcctMsg', '保存失败：' + e.message, true);
  } finally {
    if (btn) btn.disabled = false;
  }
}

async function accountOp(pid, aid, action) {
  const p = pfFind(pid);
  if (!p) return;
  const acc = (p.accounts || []).find(a => a.id === aid);
  if (!acc) return;
  if (action === 'delete') {
    if (!confirm(`确定删除 ${p.name} 账户「${acc.name}」（${acc.primary}）？`)) return;
    try {
      const d = await post(`/api/platforms/${encodeURIComponent(pid)}/accounts/${encodeURIComponent(aid)}/delete`, {});
      applyPlatformUpdate(d.platform, d.summary);
      toast(`已删除账户「${acc.name}」`, 'success');
    } catch (e) { toast('删除失败：' + e.message, 'error'); }
  } else if (action === 'default') {
    const oldDef = (p.accounts || []).find(a => a.default);
    try {
      const d = await post(`/api/platforms/${encodeURIComponent(pid)}/accounts/${encodeURIComponent(aid)}/default`, {});
      applyPlatformUpdate(d.platform, d.summary);
      // 如果创建页该平台当前只勾选了旧的默认账户（或还没勾选），跟随默认切换
      if (oldDef && oldDef.id !== aid) {
        const cur = accountSelFor(pid);
        if (!cur.length || (cur.length === 1 && cur[0] === oldDef.id)) {
          setAccountSel(pid, [aid]);
          refreshAccountPoolUI();
        }
      }
      toast(`「${acc.name}」已设为 ${p.name} 默认账户`, 'success');
    } catch (e) { toast('设置失败：' + e.message, 'error'); }
  }
}

async function runPlatformTest(pid) {
  const p = pfFind(pid);
  if (!p) return;
  const live = !!(p.id === 'facebook' && p.adapter_ready && $('pfLiveChk') && $('pfLiveChk').checked);
  const res = $('pfModalResult');
  show('pfModalMsg', live ? '正在向 Meta 发送真实探测…' : '正在离线校验…');
  if (res) res.innerHTML = '<div class="plan-loading"><span class="plan-spinner" aria-hidden="true"></span><span>校验中…</span></div>';
  try {
    const d = await post('/api/platforms/' + encodeURIComponent(pid) + '/test', { live });
    if (!state.pfModal || state.pfModal.id !== pid || !res) return;
    const tone = d.ok ? 'ok' : 'bad';
    const rows = (d.checks || []).map(c => {
      const icon = c.skipped ? '–' : (c.ok ? '✓' : '✗');
      const cls = c.skipped ? 'skip' : (c.ok ? 'ok' : 'bad');
      return `<div class="pf-check ${cls}"><span class="pf-check-ico" aria-hidden="true">${icon}</span><div class="pf-check-text"><b>${esc(c.label)}</b><span>${esc(c.detail || '')}</span></div></div>`;
    }).join('');
    const head = d.ok
      ? (d.live_called ? '真实探测通过' : '离线校验通过')
      : (d.live_called ? '真实探测失败' : '离线校验未通过');
    res.innerHTML = `<div class="pf-result ${tone}">
      <div class="pf-result-head"><b>${esc(head)}</b><span>${esc(d.message || '')}</span></div>
      <div class="pf-checks">${rows}</div>
      <div class="pf-result-foot muted">${d.live_called ? '已向 Meta Graph API 发送真实探测请求。' : (d.adapter_ready ? '本次未勾选 live，未发送网络请求。' : '该渠道适配器待接入，本次仅做离线校验，未发送任何网络请求。')}</div>
    </div>`;
    show('pfModalMsg', '');
    refreshStatus();
  } catch (e) {
    if (res) res.innerHTML = `<div class="plan-alert danger"><b>校验失败</b><span>${esc(e.message)}</span></div>`;
    show('pfModalMsg', e.message, true);
  }
}

async function goPlatforms(id) {
  if (!state.platforms || !state.platforms.length) await loadPlatforms();
  if (id && pfFind(id)) { openPlatformModal(id); return; }
  switchView('platforms');
}

/* ---- 我的页：真实数据 + 渠道速览 ---- */

function renderMePlatforms() {
  const grid = $('mePlatGrid');
  const list = state.platforms || [];
  const s = state.platformSummary || {};
  if ($('mePlatSummary')) {
    $('mePlatSummary').textContent = list.length
      ? `已配置 ${s.configured ?? 0} / ${s.total ?? list.length} · 可投放 ${s.adapter_ready ?? 0}`
      : '正在读取渠道状态…';
  }
  if (!grid) return;
  if (!list.length) { grid.innerHTML = '<div class="run-empty"><b>正在读取渠道…</b></div>'; return; }
  grid.innerHTML = list.map(p => {
    const tone = PF_STATUS_TONE[p.status] || 'muted';
    const acct = pfAccountValue(p);
    const n = Number(p.accounts_count || 0);
    const sub = p.status === 'connected' ? `${n} 个账户${acct ? ' · ' + acct : ''}`
      : (p.status === 'configured' ? `${n} 个账户 · 适配器待接入`
        : (p.status === 'partial' ? (p.credentials_ok ? `待添加账户（现有 ${n} 个）` : `待补全凭据 · ${n} 个账户`)
          : (p.adapter_ready ? '待配置凭据与账户' : '未配置 · 点击配置')));
    const shortStatus = String(p.status_label || '').split(' · ')[0];
    return `<button type="button" class="me-plat" data-pf-open="${esc(p.id)}" title="配置 ${esc(p.name)}">
      <span class="pf-mark sm" style="--pf-c:${esc(p.color)}" aria-hidden="true">${platformMarkInner(p)}</span>
      <span class="me-plat-body"><b>${esc(p.name)}</b><span class="me-plat-sub">${esc(sub)}</span></span>
      <span class="pf-status ${tone}">${esc(shortStatus)}</span>
    </button>`;
  }).join('');
}

function renderMe(me) {
  if (!me) return;
  state.me = me;
  const u = me.usage || {};
  const jobs = u.jobs || {};
  const s = state.platformSummary || me.platforms || {};
  if ($('meVersion')) $('meVersion').textContent = 'v' + (me.version || '-');
  if ($('meMode')) $('meMode').textContent = (s.connected || 0) > 0 ? '私有部署 · 干跑默认 · Meta 就绪' : '私有部署 · 干跑默认';
  if ($('meDataDir')) {
    const el = $('meDataDir');
    el.textContent = `data/ · 数据库 ${fmtBytes(me.db_bytes)}`;
    el.title = me.db_path || '';
  }
  if ($('meVault')) {
    const v = me.vault || {};
    const scheme = SCHEME_LABEL[v.scheme] || v.scheme || '未创建';
    $('meVault').textContent = v.configured ? `${scheme}${v.secrets ? ` · ${v.secrets} 项` : ''}` : '未创建';
  }
  if ($('meJobs')) $('meJobs').textContent = `${jobs.total || 0} 个${jobs.total ? `（成功 ${jobs.success || 0} / 失败 ${jobs.failed || 0}${jobs.running ? ` / 进行中 ${jobs.running}` : ''}）` : ''}`;
  if ($('meLedgers')) $('meLedgers').textContent = `${u.ledgers || 0} 份`;
  if ($('meAssets')) $('meAssets').textContent = `${u.assets || 0} 个${u.asset_bytes ? ` · ${fmtBytes(u.asset_bytes)}` : ''}`;
  if ($('meInsights')) $('meInsights').textContent = `${u.insights || 0} 行`;
  if ($('meRules')) $('meRules').textContent = `${(u.rules && u.rules.total) || 0} 条${(u.rules && u.rules.enabled) ? ` · 启用 ${u.rules.enabled}` : ''}`;
  if ($('meHeroPills')) {
    $('meHeroPills').innerHTML = [
      `<span class="env-pill${(s.connected || 0) > 0 ? ' ok' : ''}">渠道 ${s.configured || 0}/${s.total || 0} 已配置</span>`,
      `<span class="env-pill">任务 ${jobs.total || 0}</span>`,
      `<span class="env-pill">台账 ${u.ledgers || 0}</span>`,
    ].join('');
  }
  renderMePlatforms();
}

/* ---- create page · channel-aware creation ---- */

const CREATE_CHANNEL_SHORT = {
  facebook: 'Meta', tiktok: 'TikTok', google: 'Google Ads', kwai: 'Kwai',
  taboola: 'Taboola', outbrain: 'Outbrain', microsoft: 'Microsoft Ads', apple: 'Apple Search Ads',
};
const CREATE_BLUEPRINTS = {
  _default: [
    { title: '推广系列 Campaign', items: ['投放目标与预算', '投放地区与版位', '投放状态（默认暂停）'] },
    { title: '广告组 Ad Group', items: ['优化目标与计费方式', '受众定向', '出价与预算'] },
    { title: '创意与广告 Creative', items: ['素材上传（图片 / 视频）', '文案、落地页与 CTA', '发布身份 / 帖子'] },
  ],
  tiktok: [
    { title: '推广系列 Campaign', items: ['投放目标（应用推广 / 网站转化 / 线索等）', '日预算或总预算', '投放地区与版位'] },
    { title: '广告组 Ad Group', items: ['优化目标与计费（CPM / CPC / oCPM）', '受众定向（年龄 / 性别 / 兴趣 / 自定义受众）', '出价与投放节奏'] },
    { title: '创意与广告 Creative', items: ['视频素材与封面图', '文案、落地页与 CTA', 'TikTok 账号身份 / Spark Ads 帖子'] },
  ],
  google: [
    { title: '广告系列 Campaign', items: ['广告目标（搜索 / 效果最大化 / 展示 / 视频 / 应用）', '预算与出价策略', '投放网络与地理位置'] },
    { title: '广告组 Ad Group', items: ['关键词或受众信号', '语言、设备与时段', '匹配方式与出价'] },
    { title: '广告与素材 Ads', items: ['自适应搜索广告（标题 / 描述 / 路径）', '图片或 YouTube 视频素材', '最终到达网址与附加链接'] },
  ],
  kwai: [
    { title: '推广系列 Campaign', items: ['投放目标与预算', '投放国家 / 地区', '版位'] },
    { title: '广告组 Ad Group', items: ['优化目标与计费方式', '受众定向', '出价策略'] },
    { title: '创意与广告 Creative', items: ['短视频素材', '文案、落地页与 CTA', '发布身份'] },
  ],
  taboola: [
    { title: '广告系列 Campaign', items: ['营销目标与预算', '投放地区与网站版位', '排期与投放节奏'] },
    { title: '广告组 Ad Group', items: ['受众定向与排除', '出价与转化目标', '版位与设备'] },
    { title: '创意 Creative', items: ['标题与图片 / 视频', '落地页 URL', '品牌名称与 CTA'] },
  ],
  outbrain: [
    { title: '广告系列 Campaign', items: ['营销目标与预算', '投放国家与版位', '排期'] },
    { title: '广告组 Ad Group', items: ['受众与兴趣定向', '出价与优化目标', '设备与时段'] },
    { title: '创意 Creative', items: ['标题、描述与图片', '落地页 URL', '品牌与 CTA'] },
  ],
  microsoft: [
    { title: '广告系列 Campaign', items: ['广告目标（搜索 / 购物 / 受众）', '日预算与投放网络', '出价策略'] },
    { title: '广告组 Ad Group', items: ['关键词或受众', '地理位置与语言', '设备与时段'] },
    { title: '广告与素材 Ads', items: ['响应式搜索广告（标题 / 描述）', '图片或视频素材', '最终到达网址'] },
  ],
  apple: [
    { title: '广告系列 Campaign', items: ['投放目标（品牌 / 转化）', '日预算与投放时段', 'App Store 地区'] },
    { title: '广告组 Ad Group', items: ['关键词与匹配方式', '受众（新用户 / 重新触达）', '单次点击出价'] },
    { title: '创意与素材 Creative', items: ['App 图标与截图', '推广文案', 'Deep Link'] },
  ],
};

function createPlatformsList() {
  let list = (state.platforms && state.platforms.length) ? state.platforms : null;
  if (!list) {
    // 首次加载前：平台用户/未登录访客可看全部渠道；客户按已开通渠道过滤
    if (window.PLATFORM && window.PLATFORM._authed && !window.PLATFORM.isPlatform) {
      const allow0 = new Set(window.PLATFORM.allowedChannels || []);
      return [{ id: 'facebook', name: 'Meta Ads', short: 'Meta', mark: 'M', color: '#1877f2',
                adapter_ready: true, status: 'unconfigured', status_label: '未配置', live_ready: false }]
        .filter(p => allow0.has(p.id));
    }
    return [{ id: 'facebook', name: 'Meta Ads', short: 'Meta', mark: 'M', color: '#1877f2',
              adapter_ready: true, status: 'unconfigured', status_label: '未配置', live_ready: false }];
  }
  if (window.PLATFORM && window.PLATFORM._authed && !window.PLATFORM.isPlatform) {
    const allow = new Set(window.PLATFORM.allowedChannels || []);
    return list.filter(p => allow.has(p.id));
  }
  return list;
}
function createChannelTinyStatus(p) {
  if (p.id === 'facebook') return p.live_ready ? '可投放' : (p.status === 'partial' ? '待补凭据' : '待配置');
  if (p.status === 'connected') return p.live_ready ? '可投放' : '可干跑';
  if (p.status === 'partial') return '待补全';
  if (p.status === 'configured') return '已配置';
  return p.adapter_ready ? '待配置' : '待接入';
}

/* ---- 平台 Logo（内联 SVG，随主题适配；用于渠道条与平台卡片 / 弹窗） ---- */
const PLATFORM_LOGOS = {
  facebook: `<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg"><path fill="#0866FF" d="M6.915 4.03c-1.968 0-3.683 1.28-4.871 3.113C.704 9.208 0 11.883 0 14.449c0 .706.07 1.369.21 1.973a6.624 6.624 0 0 0 .265.86 5.297 5.297 0 0 0 .371.761c.696 1.159 1.818 1.927 3.593 1.927 1.497 0 2.633-.671 3.965-2.444.76-1.012 1.144-1.626 2.663-4.32l.756-1.339.186-.325c.061.1.121.196.183.3l2.152 3.595c.724 1.21 1.665 2.556 2.47 3.314 1.046.987 1.992 1.22 3.06 1.22 1.075 0 1.876-.355 2.455-.843a3.743 3.743 0 0 0 .81-.973c.542-.939.861-2.127.861-3.745 0-2.72-.681-5.357-2.084-7.45-1.282-1.912-2.957-2.93-4.716-2.93-1.047 0-2.088.467-3.053 1.308-.652.57-1.257 1.29-1.82 2.05-.69-.875-1.335-1.547-1.958-2.056-1.182-.966-2.315-1.303-3.454-1.303zm10.16 2.053c1.147 0 2.188.758 2.992 1.999 1.132 1.748 1.647 4.195 1.647 6.4 0 1.548-.368 2.9-1.839 2.9-.58 0-1.027-.23-1.664-1.004-.496-.601-1.343-1.878-2.832-4.358l-.617-1.028a44.908 44.908 0 0 0-1.255-1.98c.07-.109.141-.224.211-.327 1.12-1.667 2.118-2.602 3.358-2.602zm-10.201.553c1.265 0 2.058.791 2.675 1.446.307.327.737.871 1.234 1.579l-1.02 1.566c-.757 1.163-1.882 3.017-2.837 4.338-1.191 1.649-1.81 1.817-2.486 1.817-.524 0-1.038-.237-1.383-.794-.263-.426-.464-1.13-.464-2.046 0-2.221.63-4.535 1.66-6.088.454-.687.964-1.226 1.533-1.533a2.264 2.264 0 0 1 1.088-.285z"/></svg>`,
  tiktok: `<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg"><rect x="1.1" y="1.1" width="21.8" height="21.8" rx="5.6" fill="#010101" stroke="rgba(255,255,255,.22)" stroke-width="1"/><path d="M12.525.02c1.31-.02 2.61-.01 3.91-.02.08 1.53.63 3.09 1.75 4.17 1.12 1.11 2.7 1.62 4.24 1.79v4.03c-1.44-.05-2.89-.35-4.2-.97-.57-.26-1.1-.59-1.62-.93-.01 2.92.01 5.84-.02 8.75-.08 1.4-.54 2.79-1.35 3.94-1.31 1.92-3.58 3.17-5.91 3.21-1.43.08-2.86-.31-4.08-1.03-2.02-1.19-3.44-3.37-3.65-5.71-.02-.5-.03-1-.01-1.49.18-1.9 1.12-3.72 2.58-4.96 1.66-1.44 3.98-2.13 6.15-1.72.02 1.48-.04 2.96-.04 4.44-.99-.32-2.15-.23-3.02.37-.63.41-1.11 1.04-1.36 1.75-.21.51-.15 1.07-.14 1.61.24 1.64 1.82 3.02 3.5 2.87 1.12-.01 2.19-.66 2.77-1.61.19-.33.4-.67.41-1.06.1-1.79.06-3.57.07-5.36.01-4.03-.01-8.05.02-12.07z" fill="#25F4EE" transform="translate(4.05 5.62) scale(.55)"/><path d="M12.525.02c1.31-.02 2.61-.01 3.91-.02.08 1.53.63 3.09 1.75 4.17 1.12 1.11 2.7 1.62 4.24 1.79v4.03c-1.44-.05-2.89-.35-4.2-.97-.57-.26-1.1-.59-1.62-.93-.01 2.92.01 5.84-.02 8.75-.08 1.4-.54 2.79-1.35 3.94-1.31 1.92-3.58 3.17-5.91 3.21-1.43.08-2.86-.31-4.08-1.03-2.02-1.19-3.44-3.37-3.65-5.71-.02-.5-.03-1-.01-1.49.18-1.9 1.12-3.72 2.58-4.96 1.66-1.44 3.98-2.13 6.15-1.72.02 1.48-.04 2.96-.04 4.44-.99-.32-2.15-.23-3.02.37-.63.41-1.11 1.04-1.36 1.75-.21.51-.15 1.07-.14 1.61.24 1.64 1.82 3.02 3.5 2.87 1.12-.01 2.19-.66 2.77-1.61.19-.33.4-.67.41-1.06.1-1.79.06-3.57.07-5.36.01-4.03-.01-8.05.02-12.07z" fill="#FE2C55" transform="translate(4.62 5.55) scale(.55)"/><path d="M12.525.02c1.31-.02 2.61-.01 3.91-.02.08 1.53.63 3.09 1.75 4.17 1.12 1.11 2.7 1.62 4.24 1.79v4.03c-1.44-.05-2.89-.35-4.2-.97-.57-.26-1.1-.59-1.62-.93-.01 2.92.01 5.84-.02 8.75-.08 1.4-.54 2.79-1.35 3.94-1.31 1.92-3.58 3.17-5.91 3.21-1.43.08-2.86-.31-4.08-1.03-2.02-1.19-3.44-3.37-3.65-5.71-.02-.5-.03-1-.01-1.49.18-1.9 1.12-3.72 2.58-4.96 1.66-1.44 3.98-2.13 6.15-1.72.02 1.48-.04 2.96-.04 4.44-.99-.32-2.15-.23-3.02.37-.63.41-1.11 1.04-1.36 1.75-.21.51-.15 1.07-.14 1.61.24 1.64 1.82 3.02 3.5 2.87 1.12-.01 2.19-.66 2.77-1.61.19-.33.4-.67.41-1.06.1-1.79.06-3.57.07-5.36.01-4.03-.01-8.05.02-12.07z" fill="#fff" transform="translate(4.33 5.42) scale(.55)"/></svg>`,
  google: `<svg viewBox="0 0 256 230" xmlns="http://www.w3.org/2000/svg"><path fill="#fbbc04" d="M5.888 166.405L90.88 20.9c10.796 6.356 65.236 36.484 74.028 42.214L79.916 208.627c-9.295 12.28-85.804-23.587-74.028-42.23z"/><path fill="#4285f4" d="M250.084 166.402L165.092 20.906C153.21 1.132 127.62-6.054 106.601 5.625S79.182 42.462 91.064 63.119l84.992 145.514c11.882 19.765 37.473 26.95 58.492 15.272c20.1-11.68 27.418-37.73 15.536-57.486z"/><ellipse cx="42.664" cy="187.924" fill="#34a853" rx="42.664" ry="41.604"/></svg>`,
  kwai: `<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg"><path fill="#FF4906" d="M18.315 12.264c2.33 0 4.218 1.88 4.218 4.2V19.8c0 2.32-1.888 4.2-4.218 4.2h-6.202a4.218 4.218 0 0 1-4.023-2.938l-3.676 1.833a2.04 2.04 0 0 1-2.731-.903 2.015 2.015 0 0 1-.216-.907v-5.94a2.03 2.03 0 0 1 2.035-2.024 2.044 2.044 0 0 1 .919.218l3.673 1.85a4.218 4.218 0 0 1 4.02-2.925zm-.062 2.162h-6.078c-1.153 0-2.09.921-2.108 2.065v3.247c0 1.148.925 2.081 2.073 2.1h6.113c1.153 0 2.09-.922 2.109-2.065v-3.247a2.104 2.104 0 0 0-2.074-2.1zM4.18 15.72a.554.554 0 0 0-.555.542v3.734a.556.556 0 0 0 .798.496l.01-.004 3.463-1.756V17.51l-3.467-1.73a.557.557 0 0 0-.249-.06zM9.28 0a5.667 5.667 0 0 1 4.98 2.965 4.921 4.921 0 0 1 3.36-1.317c2.714 0 4.913 2.177 4.913 4.863 0 2.686-2.2 4.863-4.912 4.863a4.921 4.921 0 0 1-3.996-2.034 5.651 5.651 0 0 1-4.345 2.034c-3.131 0-5.67-2.546-5.67-5.687C3.61 2.546 6.149 0 9.28 0Zm8.34 3.926c-1.441 0-2.61 1.157-2.61 2.585s1.169 2.585 2.61 2.585c1.443 0 2.612-1.157 2.612-2.585s-1.169-2.585-2.611-2.585zM9.28 2.287a3.395 3.395 0 0 0-3.39 3.4c0 1.877 1.518 3.4 3.39 3.4a3.395 3.395 0 0 0 3.39-3.4c0-1.878-1.518-3.4-3.39-3.4z"/></svg>`,
  taboola: `<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg"><rect x="1" y="1" width="22" height="22" rx="6" fill="#0056F0"/><path fill="#fff" d="m42.27 38.82h-42.27v-38.58h130.94v38.58h-42.32l.02 113.06h-46.34l-.03-113.06z" transform="translate(6.53 5.62) scale(.084)"/></svg>`,
  outbrain: `<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg"><circle cx="12" cy="12" r="10.6" fill="#EE6513"/><path fill="#fff" d="M9.7 8.3c0-.95 1.03-1.54 1.85-1.05l6.1 3.7c.8.48.8 1.64 0 2.12l-6.1 3.7c-.82.5-1.85-.1-1.85-1.05V8.3z"/></svg>`,
  microsoft: `<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg"><rect x="1.5" y="1.5" width="9.6" height="9.6" fill="#F1511B"/><rect x="12.9" y="1.5" width="9.6" height="9.6" fill="#80CC28"/><rect x="1.5" y="12.9" width="9.6" height="9.6" fill="#00ADEF"/><rect x="12.9" y="12.9" width="9.6" height="9.6" fill="#FBBC09"/></svg>`,
  apple: `<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg"><path fill="var(--logo-apple, #1d1d1f)" d="M12.152 6.896c-.948 0-2.415-1.078-3.96-1.04-2.04.027-3.91 1.183-4.961 3.014-2.117 3.675-.546 9.103 1.519 12.09 1.013 1.454 2.208 3.09 3.792 3.039 1.52-.065 2.09-.987 3.935-.987 1.831 0 2.35.987 3.96.948 1.637-.026 2.676-1.48 3.676-2.948 1.156-1.688 1.636-3.325 1.662-3.415-.039-.013-3.182-1.221-3.22-4.857-.026-3.04 2.48-4.494 2.597-4.559-1.429-2.09-3.623-2.324-4.39-2.376-2-.156-3.675 1.09-4.61 1.09zM15.53 3.83c.843-1.012 1.4-2.427 1.245-3.83-1.207.052-2.662.805-3.532 1.818-.78.896-1.454 2.338-1.273 3.714 1.338.104 2.715-.688 3.559-1.701"/></svg>`,
};
const LOGO_PF_COLOR = '#007aff';

function platformLogoSvg(pid) { return PLATFORM_LOGOS[pid] || ''; }

function platformMarkInner(p) {
  const svg = platformLogoSvg(p.id);
  return svg ? `<span class="pf-logo" aria-hidden="true">${svg}</span>` : esc(p.mark || '');
}

function renderCreateChannels() {
  const listEl = $('createChannelList');
  if (!listEl) return;
  const list = createPlatformsList();
  const cur = state.createPlatform || 'facebook';
  listEl.innerHTML = list.map(p => {
    const active = p.id === cur;
    const pendingForm = !p.adapter_ready;
    const short = CREATE_CHANNEL_SHORT[p.id] || p.short || p.name;
    const logo = platformLogoSvg(p.id);
    const lead = logo ? `<span class="ch-logo" aria-hidden="true">${logo}</span>` : `<span class="ch-dot" style="--pf-c:${esc(p.color)}"></span>`;
    return `<button class="ch-pill${active ? ' active' : ''}${pendingForm ? ' pending' : ''}" type="button" data-create-channel="${esc(p.id)}" aria-pressed="${active ? 'true' : 'false'}" title="${esc(p.name + ' · ' + p.status_label)}">
      ${lead}${esc(short)}${active ? `<em>${esc(createChannelTinyStatus(p))}</em>` : ''}
    </button>`;
  }).join('');
}

function createPendingHtml(p, pid) {
  if (!p) return '';
  const bp = CREATE_BLUEPRINTS[pid] || CREATE_BLUEPRINTS._default;
  const tone = p.status === 'connected' ? 'ok' : (p.status === 'configured' ? 'info' : (p.status === 'partial' ? 'warn' : 'muted'));
  const n = Number(p.accounts_count || 0);
  const def = (p.accounts || []).find(a => a.default) || (p.accounts || [])[0];
  const credMissing = (p.missing || []).filter(x => x !== '投放账户');
  let summary;
  if (p.status === 'configured') summary = '渠道凭据与投放账户已保存；API 适配器接入后，本页会自动切换为该渠道的创建表单，届时可勾选多个账户一起投放。';
  else if (p.status === 'partial' && p.credentials_ok) summary = `渠道凭据已就绪，还缺投放账户：当前 ${n} 个，先添加至少一个${p.account_label}。`;
  else if (p.status === 'partial') summary = '渠道凭据还没填完，还缺：' + (credMissing.join('、') || '必填凭据') + `（当前 ${n} 个账户）。`;
  else summary = `还没配置该渠道凭据与账户。可以先保存凭据并添加多个${p.account_label}，等待适配器接入。`;
  const icon = tone === 'ok' ? '✓' : (tone === 'warn' ? '!' : 'i');
  return `<div class="cp-head">
      <span class="pf-mark" style="--pf-c:${esc(p.color)}" aria-hidden="true">${platformMarkInner(p)}</span>
      <div class="cp-head-text">
        <b>${esc(p.name)} · 创建表单待接入</b>
        <span>${esc(p.vendor)} · ${esc(p.region)}</span>
      </div>
      <span class="pf-status ${tone}">${esc(p.status_label)}</span>
    </div>
    <div class="pf-banner ${tone}"><span class="pf-banner-ico" aria-hidden="true">${icon}</span><div><b>${esc(p.level_label)} · API 适配器${p.adapter_ready ? '已就绪' : '待接入'}</b><span>${esc(p.adapter_note || '')}</span></div></div>
    <p class="cp-desc">${esc(summary)}</p>
    <div class="cp-meta">
      <span class="run-fact">渠道凭据 <b>${Number(p.cred_set || 0)} / ${Number(p.cred_total || 0)}</b> 项已保存</span>
      <span class="run-fact">投放账户 <b>${n}</b> 个${def ? ` · 默认 ${esc(def.name)}（${esc(def.primary)}）` : ''}</span>
      <span class="run-fact">能力 <b>${esc((p.capabilities || []).map(c => c.name).join(' / '))}</b></span>
    </div>
    <div class="cp-actions">
      <button class="btn" type="button" data-pf-open="${esc(pid)}">配置凭据</button>
      <button class="btn ghost" type="button" data-pf-acct-add="${esc(pid)}">＋ 添加投放账户</button>
      <button class="btn ghost" type="button" data-pf-test="${esc(pid)}">校验配置</button>
      <button class="btn ghost" type="button" data-create-switch="facebook">切回 Meta 创建</button>
      <button class="btn ghost" type="button" data-create-manage="all">渠道管理 →</button>
    </div>
    <div class="cp-blueprint-title">适配器接入后的创建表单结构（规划）</div>
    <div class="cp-blueprint">
      ${bp.map((sec, i) => `<div class="cp-stage"><span class="cp-stage-idx">${i + 1}</span><div><b>${esc(sec.title)}</b><ul>${sec.items.map(x => `<li>${esc(x)}</li>`).join('')}</ul></div></div>`).join('')}
    </div>
    <p class="cp-foot">同一套任务队列、运行台账、报表与规则会自动带上渠道标识（${esc(p.name)}）与投放账户；当前只有 Meta 适配器已接通，其他渠道不会伪造成功状态。</p>`;
}

function refreshCreatePlatformView() {
  const root = $('view-create');
  if (!root) return;
  const list = createPlatformsList();
  if (!list.length) {
    // 客户未开通任何渠道：隐藏全部创建表单，展示明确提示（不伪造可用渠道）
    state.createPlatform = '';
    root.classList.toggle('ch-pending', false);
    root.querySelectorAll('[data-create-meta]').forEach(el => { el.hidden = true; });
    const adapterEl0 = $('createAdapter'); if (adapterEl0) adapterEl0.hidden = true;
    const pending0 = $('createPending');
    if (pending0) {
      pending0.hidden = false;
      pending0.innerHTML = '<div class="panel-head"><h2>暂未开通投放渠道</h2></div>' +
        '<p class="muted">平台管理员尚未为当前客户开通任何广告渠道（Meta / TikTok / Google Ads 等）。请联系平台管理员在平台后台开通后再创建广告。</p>';
    }
    if ($('createChannelList')) $('createChannelList').innerHTML = '';
    return;
  }
  let pid = state.createPlatform || 'facebook';
  if (!list.some(x => x.id === pid)) pid = list.some(x => x.id === 'facebook') ? 'facebook' : list[0].id;
  state.createPlatform = pid;
  const isMeta = pid === 'facebook';
  root.classList.toggle('ch-pending', false);
  root.querySelectorAll('[data-create-meta]').forEach(el => { el.hidden = !isMeta; });
  const adapterEl = $('createAdapter');
  if (adapterEl) adapterEl.hidden = isMeta;
  const pending = $('createPending');
  if (pending) { pending.hidden = true; pending.innerHTML = ''; }
  if (!isMeta) {
    if (adapterSchema(pid)) renderAdapterForm(pid);
    else {
      const loading = $('caLoading');
      if (loading) { loading.hidden = false; loading.textContent = '正在读取平台参数定义…'; }
      if ($('caApiPanel')) $('caApiPanel').hidden = true;
      const groups = $('caGroups');
      if (groups) groups.hidden = true;
      if ($('caCreativeWrap')) $('caCreativeWrap').hidden = true;
      if ($('caActions')) $('caActions').hidden = true;
      loadAdapterSchema(pid);
    }
  } else {
    loadCreateResourceOptions();
    updateMetaReadiness();
  }
}

function refreshCreateHeading() {
  if (!createPlatformsList().length) {
    if ($('createHeading')) $('createHeading').textContent = '暂未开通投放渠道';
    if (state.currentView === 'create' && $('pcCrumb')) $('pcCrumb').textContent = '暂未开通投放渠道';
    return;
  }
  const pid = state.createPlatform || 'facebook';
  const p = createPlatformsList().find(x => x.id === pid);
  const short = CREATE_CHANNEL_SHORT[pid] || (p && p.short) || 'Meta';
  const title = `创建 ${short} 广告`;
  if ($('createHeading')) $('createHeading').textContent = title;
  if (state.currentView === 'create') {
    const sc = pid === 'facebook' ? null : adapterSchema(pid);
    const desc = pid === 'facebook'
      ? '按 Meta 渠道表单填写，默认干跑，加入后台任务队列'
      : (p && p.adapter_ready
        ? `${p.name} 已接入${sc ? '（' + sc.api.name + ' ' + sc.api.version + '）' : ''}：${sc ? sc.settings_count + ' 项创建参数' : '创建参数'}可调，干跑生成 API 请求载荷，不发送真实请求`
        : `${p ? p.name : pid} 适配器待接入：可先配置凭据并查看接入后的表单结构`);
    if ($('pcCrumb')) $('pcCrumb').textContent = title;
    if ($('viewTitle')) $('viewTitle').textContent = title;
    if ($('pcDesc')) $('pcDesc').textContent = desc;
    if ($('viewDesc')) $('viewDesc').textContent = desc;
  }
}

function setCreatePlatform(pid) {
  if (pid !== 'facebook' && !pfFind(pid)) pid = 'facebook';
  state.createPlatform = pid;
  ensurePlatformSelection(pid);
  persistSelectedTargets();
  if (pid === 'facebook') syncFormAccountFields(false);
  renderCreateChannels();
  refreshCreatePlatformView();
  renderCreateAccounts();
  refreshCreateHeading();
}

/* ---- 非 Meta 平台：schema 驱动的创建表单（字段来自 /api/platforms/<pid>/adapter） ---- */

const ADAPTER_SCHEMAS = {};
const ADAPTER_VALUES = {};

function adapterSchema(pid) { return ADAPTER_SCHEMAS[pid] || null; }

/* ---- 地区选择器：统一组件，兼容各平台编码体系 ----
   编码模式：
   - iso     : ISO 两位代码（Google countries / Apple countries_or_regions / Taboola multi）
   - tiktok  : TikTok 数字 location_id
   - generic : 自由文本 ID（Microsoft / Outbrain），提供常用地区模板快捷填入
   数据来源：state.meta.countries（99 个，来自 /api/meta）。
   常用 TikTok 地区 ID 为公开文档值，仅作快捷模板；仍可自由输入或从 /targeting/search 获取。 */
const REGION_FAVORITES = ['US', 'CA', 'GB', 'AU', 'NZ', 'DE', 'FR', 'JP', 'KR', 'SG', 'TH', 'VN', 'ID', 'PH', 'MY', 'BR', 'MX'];
// TikTok 公开地区 ID（常用），仅作为快捷模板，用户可自由修改
const TIKTOK_REGION_IDS = {
  US: '6252001', CA: '6251999', GB: '2635167', AU: '2077456', NZ: '2186224',
  DE: '2921044', FR: '3017382', JP: '1861060', KR: '1835841', SG: '1880251',
  TH: '1605651', VN: '1563272', ID: '1643084', PH: '1694008', MY: '1733045',
  BR: '3469034', MX: '3996065', IT: '3175395', ES: '2264397', NL: '2750405',
  TW: '1668284', HK: '1819730', IE: '2963597', SE: '2663716', TR: '223850',
};
function regionList() { return (state.meta && state.meta.countries) || []; }
function regionLabel(code) {
  const c = regionList().find(x => String(x.value) === String(code));
  return c ? c.label : code;
}
// 地区 code → 展示名（兼容 ISO 与 TikTok 数字 ID）
function regionDisplay(code, mode) {
  const s = String(code);
  if (mode === 'tiktok') {
    // code 可能是数字 ID 或 ISO（快捷 chip 传 ISO 时）
    const iso = Object.keys(TIKTOK_REGION_IDS).find(k => TIKTOK_REGION_IDS[k] === s) || s;
    const name = regionLabel(iso);
    return (name !== iso ? name : iso) + ' · ' + (TIKTOK_REGION_IDS[iso] || s);
  }
  return regionLabel(s);
}
function regionValueForMode(code, mode) {
  if (mode === 'tiktok') return TIKTOK_REGION_IDS[code] || code;
  return code; // iso / generic 快捷模板均用 ISO code 作为可插入值
}
// 判断某字段是否需要地区选择器，返回 { mode } 或 null
function fieldRegionMode(f) {
  if (f.region) return { mode: f.region }; // schema 显式声明优先
  const k = String(f.key || '').toLowerCase();
  if (k === 'countries' || k === 'countries_or_regions') return { mode: 'iso' };
  if (k === 'location_ids') return { mode: 'tiktok' };
  if (k === 'locations' || k === 'target_locations' || k === 'geoTargetConstants_extra') return { mode: 'generic' };
  if (f.type === 'countries') return { mode: 'iso' };
  return null;
}

function adapterDefaults(schema) {
  const out = {};
  const fill = (fields, target) => fields.forEach(f => {
    if (f.type === 'switch') target[f.key] = !!f.default;
    else if (f.type === 'multi' || f.type === 'countries') target[f.key] = Array.isArray(f.default) ? f.default.slice() : [];
    else if (f.type === 'select') target[f.key] = f.default !== undefined ? f.default : (((f.options || [])[0] || {}).value ?? '');
    else target[f.key] = f.default !== undefined ? f.default : '';
  });
  schema.sections.forEach(s => fill(s.fields, out));
  const c = {};
  fill(schema.creatives, c);
  out.creatives = [c];
  return out;
}

async function loadAdapterSchema(pid, force) {
  if (ADAPTER_SCHEMAS[pid] && !force) return ADAPTER_SCHEMAS[pid];
  try {
    const data = await api(`/api/platforms/${encodeURIComponent(pid)}/adapter`);
    ADAPTER_SCHEMAS[pid] = data;
    if ((state.createPlatform || 'facebook') === pid) { renderAdapterForm(pid); refreshCreateHeading(); }
    return data;
  } catch (e) {
    const el = $('caLoading');
    if (el) { el.hidden = false; el.textContent = '读取平台参数失败：' + e.message; }
    return null;
  }
}

function adapterFieldHtml(f, scope, val) {
  const id = `ca_${scope}_${f.key}`;
  const attrs = `data-ca-scope="${scope}" data-ca-key="${esc(f.key)}" data-ca-kind="${esc(f.type)}"`;
  const req = f.required ? ' <span class="req" title="必填">*</span>' : '';
  const region = fieldRegionMode(f);
  let control = '';
  if (f.type === 'select') {
    const cur = val === undefined || val === null ? '' : String(val);
    control = `<div class="sel-wrap"><select id="${id}" ${attrs}>${(f.options || []).map(o => `<option value="${esc(o.value)}"${String(o.value) === cur ? ' selected' : ''}>${esc(o.label)}</option>`).join('')}</select></div>`;
  } else if (f.type === 'switch') {
    control = `<label class="chk adapter-switch"><input type="checkbox" id="${id}" ${attrs}${val ? ' checked' : ''}> <span>${esc(f.label)}</span></label>`;
  } else if (f.type === 'multi' && region && region.mode === 'iso') {
    // 国家类 multi（Taboola）：用带搜索的地区多选替换一长串复选框
    const arr = Array.isArray(val) ? val.map(String) : [];
    control = regionPickerHtml(id, attrs, arr, 'iso', f.placeholder);
  } else if (f.type === 'multi') {
    const set = new Set((Array.isArray(val) ? val : []).map(String));
    control = `<div class="chk-chips" id="${id}" ${attrs}>${(f.options || []).map(o => `<label class="chk-chip"><input type="checkbox" data-ca-opt value="${esc(o.value)}"${set.has(String(o.value)) ? ' checked' : ''}><span>${esc(o.label)}</span></label>`).join('')}</div>`;
  } else if (region) {
    // 地区字段统一用地区选择器：iso / tiktok / generic
    const arr = Array.isArray(val) ? val.map(String) : (val ? String(val).split(/[\s,，;；]+/).filter(Boolean) : []);
    control = regionPickerHtml(id, attrs, arr, region.mode, f.placeholder);
  } else if (f.type === 'textarea') {
    control = `<textarea id="${id}" ${attrs} placeholder="${esc(f.placeholder || '')}">${esc(val ?? '')}</textarea>`;
  } else {
    const t = f.type === 'number' ? 'number' : 'text';
    control = `<input id="${id}" ${attrs} type="${t}" value="${esc(val ?? '')}" placeholder="${esc(f.placeholder || '')}"${f.min !== undefined ? ` min="${f.min}"` : ''}${f.max !== undefined ? ` max="${f.max}"` : ''}${f.step !== undefined ? ` step="${f.step}"` : ''} autocomplete="off">`;
  }
  const labelHtml = f.type === 'switch' ? '' : `<label for="${id}">${esc(f.label)}${req}</label>`;
  const help = f.help ? `<div class="field-help">${esc(f.help)}</div>` : '';
  const isWide = f.type === 'textarea' || f.type === 'multi' || !!region;
  const spanCls = isWide ? ' span-2' : '';
  return `<div class="field${spanCls}${region ? ' field-region' : ''}" data-ca-field="${esc(f.key)}">${labelHtml}${control}${help}</div>`;
}

/* 地区选择器 HTML：标签 + 搜索框 + 下拉（可搜索）+ 常用地区快捷。
   值通过隐藏的 data-ca-region-values 属性数组维护，输入控件用 data-ca-kind=region。 */
function regionPickerHtml(id, attrs, arr, mode, placeholder) {
  const ph = placeholder || (mode === 'tiktok' ? '搜索并添加投放地区，如 美国' : '搜索并添加国家 / 地区');
  const chips = arr.map(code => {
    const label = regionDisplay(code, mode);
    return `<span class="ms-tag region-tag" data-region-tag="${esc(code)}">${esc(label)} <button type="button" data-region-remove="${esc(code)}" aria-label="移除">×</button></span>`;
  }).join('');
  const favs = REGION_FAVORITES.map(code => {
    const active = arr.includes(code) || arr.includes(regionValueForMode(code, mode));
    return `<button type="button" class="region-fav${active ? ' active' : ''}" data-region-fav="${esc(code)}">${esc(regionLabel(code))}</button>`;
  }).join('');
  const modeLabel = mode === 'tiktok' ? 'TikTok 地区 ID' : (mode === 'generic' ? '平台地区 ID' : 'ISO 国家/地区');
  const regionAttrs = `data-ca-scope="${scopeOf(attrs)}" data-ca-key="${keyOf(attrs)}" data-ca-kind="region" data-ca-region-mode="${esc(mode)}"`;
  return `<div class="rp" id="${id}" ${regionAttrs} data-region-values="${esc(arr.join(','))}">
    <div class="rp-control">
      <div class="rp-tags">${chips}</div>
      <input class="rp-search" type="text" placeholder="${arr.length ? '' : esc(ph)}" autocomplete="off">
      <span class="rp-hint">${esc(modeLabel)}</span>
    </div>
    <div class="rp-dropdown" hidden></div>
    <div class="rp-favs"><span class="rp-favs-label">常用：</span>${favs}<button type="button" class="rp-favs-clear" data-region-clear>清空</button></div>
  </div>`;
}
function scopeOf(attrs) { const m = String(attrs).match(/data-ca-scope="([^"]*)"/); return m ? m[1] : 'main'; }
function keyOf(attrs) { const m = String(attrs).match(/data-ca-key="([^"]*)"/); return m ? m[1] : ''; }

function renderAdapterForm(pid) {
  const sc = adapterSchema(pid);
  if (!sc) return;
  const loading = $('caLoading');
  if (loading) loading.hidden = true;
  const apiPanel = $('caApiPanel');
  const groups = $('caGroups');
  const creativeWrap = $('caCreativeWrap');
  const actions = $('caActions');
  if (apiPanel) apiPanel.hidden = false;
  if (groups) groups.hidden = false;
  if (creativeWrap) creativeWrap.hidden = false;
  if (actions) actions.hidden = false;
  if ($('caTitle')) $('caTitle').textContent = `${sc.api.name} · 创建参数`;
  if ($('caMeta')) $('caMeta').textContent = `${sc.api.version} · 共 ${sc.settings_count} 项可操控参数 · 文档核对 ${sc.api.checked || ''}`;
  if ($('caDocs')) $('caDocs').href = sc.api.docs || '#';
  const banner = $('caBanner');
  if (banner) {
    banner.innerHTML = `<div class="adpb"><span class="adpb-ico" aria-hidden="true">i</span><div><span>${esc(sc.notes || '')}${sc.api.auth ? ` 认证：${esc(sc.api.auth)}` : ''}</span></div></div>`;
  }
  const values = ADAPTER_VALUES[pid] || (ADAPTER_VALUES[pid] = adapterDefaults(sc));
  if (!Array.isArray(values.creatives) || !values.creatives.length) values.creatives = adapterDefaults(sc).creatives;
  if (groups) {
    groups.innerHTML = sc.sections.map(s => {
      const reqCount = s.fields.filter(f => f.required).length;
      const filled = s.fields.filter(f => {
        const v = values[f.key];
        return !(v === '' || v === undefined || v === null || (Array.isArray(v) && !v.length));
      }).length;
      return `<section class="panel adapter-card" data-section="${esc(s.id)}">
        <div class="panel-head adapter-card-head">
          <h2>${esc(s.title)}</h2>
          ${s.desc ? `<span class="muted adapter-card-desc">${esc(s.desc)}</span>` : ''}
          <span class="adapter-card-count" data-card-progress="${esc(s.id)}">${filled}/${s.fields.length}${reqCount ? ` · 必填 ${reqCount}` : ''}</span>
        </div>
        <div class="form adapter-fields">${s.fields.map(f => adapterFieldHtml(f, 'main', values[f.key])).join('')}</div>
      </section>`;
    }).join('');
  }
  const c = values.creatives[0] || {};
  if ($('caCreative')) $('caCreative').innerHTML = sc.creatives.map(f => adapterFieldHtml(f, 'creative', c[f.key])).join('');
  if ($('caCreativeNote')) $('caCreativeNote').textContent = '当前生成 1 条创意（对应 1 个广告创建请求）；Google / Microsoft 为响应式搜索广告的标题与描述';
  bindRegionPickers(pid);
  updateAdapterProgress(pid);
  show('caMsg', '');
}

/* ---------- 地区选择器交互 ---------- */
function regionModeData(el) {
  return { mode: el.dataset.caRegionMode || 'iso', scope: el.dataset.caScope, key: el.dataset.caKey };
}
function setRegionValues(el, arr) {
  el.dataset.regionValues = arr.join(',');
  const tags = el.querySelector('.rp-tags');
  if (tags) tags.innerHTML = arr.map(code => {
    const { mode } = regionModeData(el);
    const label = regionDisplay(code, mode);
    return `<span class="ms-tag region-tag" data-region-tag="${esc(code)}">${esc(label)} <button type="button" data-region-remove="${esc(code)}" aria-label="移除">×</button></span>`;
  }).join('');
  const search = el.querySelector('.rp-search');
  if (search) { search.placeholder = arr.length ? '' : (el.dataset.ph || '搜索并添加国家 / 地区'); }
  el.querySelectorAll('.region-fav').forEach(b => {
    const code = b.dataset.regionFav;
    b.classList.toggle('active', arr.includes(code) || arr.includes(regionValueForMode(code, el.dataset.caRegionMode)));
  });
  el.classList.remove('invalid');
  updateAdapterProgress(el.dataset.caPid || '');
}
function addRegion(el, rawCode) {
  const code = String(rawCode || '').trim().toUpperCase();
  if (!code) return;
  const arr = (el.dataset.regionValues || '').split(',').filter(Boolean);
  if (!arr.includes(code)) arr.push(code);
  setRegionValues(el, arr);
}
function renderRegionOptions(el, keyword) {
  const { mode } = regionModeData(el);
  const dd = el.querySelector('.rp-dropdown');
  if (!dd) return;
  const q = String(keyword || '').trim().toLowerCase();
  const rows = regionList().filter(c =>
    !q || String(c.label).toLowerCase().includes(q) || String(c.value).toLowerCase().includes(q));
  const selected = new Set((el.dataset.regionValues || '').split(',').filter(Boolean));
  dd.innerHTML = rows.length ? rows.slice(0, 60).map(c => {
    const val = regionValueForMode(c.value, mode);
    const isSel = selected.has(String(c.value)) || selected.has(String(val).toUpperCase());
    return `<button type="button" class="ms-option${isSel ? ' selected' : ''}" data-region-opt="${esc(val)}">` +
      `<span>${isSel ? '✓ ' : ''}${esc(c.label)}</span><span class="code-key">${esc(val)}</span></button>`;
  }).join('') : '<div class="ms-empty">暂无匹配地区</div>';
  dd.hidden = false;
}
function bindRegionPickers(pid) {
  const host = $('createAdapter') || document;
  host.querySelectorAll('.rp[data-ca-kind="region"]').forEach(el => {
    el.dataset.caPid = pid;
    const search = el.querySelector('.rp-search');
    const dd = el.querySelector('.rp-dropdown');
    if (search && !el.dataset.rpBound) {
      el.dataset.rpBound = '1';
      search.addEventListener('focus', () => renderRegionOptions(el, search.value));
      search.addEventListener('input', () => renderRegionOptions(el, search.value));
      search.addEventListener('keydown', (e) => {
        if (e.key === 'Enter') { e.preventDefault(); const first = dd && dd.querySelector('[data-region-opt]'); if (first) first.click(); }
        if (e.key === 'Escape') { dd.hidden = true; search.blur(); }
      });
      el.addEventListener('click', (e) => {
        const opt = e.target.closest('[data-region-opt]');
        if (opt) { addRegion(el, opt.dataset.regionOpt); dd.hidden = true; search.value = ''; return; }
        const rm = e.target.closest('[data-region-remove]');
        if (rm) {
          const arr = (el.dataset.regionValues || '').split(',').filter(Boolean).filter(x => x !== rm.dataset.regionRemove);
          setRegionValues(el, arr); return;
        }
        const fav = e.target.closest('[data-region-fav]');
        if (fav) { addRegion(el, regionValueForMode(fav.dataset.regionFav, el.dataset.caRegionMode)); return; }
        if (e.target.closest('[data-region-clear]')) { setRegionValues(el, []); return; }
        if (e.target.closest('.rp-control') && !e.target.closest('.rp-tags')) renderRegionOptions(el, search.value);
      });
      document.addEventListener('click', (e) => { if (!el.contains(e.target) && dd) dd.hidden = true; });
    }
  });
}
function updateAdapterProgress(pid) {
  const host = $('createAdapter');
  if (!host || !pid || !ADAPTER_VALUES[pid]) return;
  const vals = collectAdapterValues(pid);
  const sc = ADAPTER_SCHEMAS[pid];
  host.querySelectorAll('[data-card-progress]').forEach(el => {
    const sec = sc && sc.sections.find(s => s.id === el.dataset.cardProgress);
    if (!sec) return;
    const filled = sec.fields.filter(f => {
      const v = vals[f.key];
      return !(v === undefined || v === null || v === '' || (Array.isArray(v) && !v.length));
    }).length;
    const req = sec.fields.filter(f => f.required).length;
    el.textContent = `${filled}/${sec.fields.length}${req ? ` · 必填 ${req}` : ''}`;
  });
  updateAdapterReadiness(sc, vals);
}

/* 发布设置里的「必填项」进度：让用户一眼看到还差哪些必填参数 */
function updateAdapterReadiness(sc, vals) {
  const ready = $('caReady');
  if (!ready || !sc) return;
  const reqFields = [];
  sc.sections.forEach(s => s.fields.forEach(f => { if (f.required) reqFields.push({ f, scope: 'main' }); }));
  (sc.creatives || []).forEach(f => { if (f.required) reqFields.push({ f, scope: 'creative' }); });
  const isEmpty = v => v === undefined || v === null || v === '' || (Array.isArray(v) && !v.length);
  const creative = (vals.creatives && vals.creatives[0]) || {};
  const missing = reqFields.filter(x => isEmpty((x.scope === 'creative' ? creative : vals)[x.f.key]));
  const total = reqFields.length;
  const done = total - missing.length;
  const pct = total ? Math.round(done / total * 100) : 100;
  const count = $('caReadyCount');
  if (count) count.textContent = `${done} / ${total}`;
  const bar = $('caReadyBar');
  if (bar) bar.style.width = pct + '%';
  ready.classList.toggle('ok', missing.length === 0);
  const miss = $('caReadyMiss');
  if (miss) {
    if (!missing.length) miss.textContent = '必填项已完整，可预览载荷或立即创建';
    else miss.innerHTML = '还差：<b>' + missing.slice(0, 4).map(x => esc(x.f.label)).join('、') + '</b>' + (missing.length > 4 ? ` 等 ${missing.length} 项` : '');
  }
}

function collectAdapterValues(pid) {
  const values = {};
  const creative = {};
  document.querySelectorAll('#createAdapter [data-ca-key]').forEach(el => {
    if (el.offsetParent === null) return;
    const kind = el.dataset.caKind, key = el.dataset.caKey, scope = el.dataset.caScope;
    let v;
    if (kind === 'switch') v = !!el.checked;
    else if (kind === 'multi') v = Array.from(el.querySelectorAll('input[data-ca-opt]:checked')).map(x => x.value);
    else if (kind === 'region') v = (el.dataset.regionValues || '').split(',').map(x => x.trim().toUpperCase()).filter(Boolean);
    else if (kind === 'number') v = el.value === '' ? undefined : Number(el.value);
    else if (kind === 'countries') v = el.value.split(/[\s,，;；]+/).map(x => x.trim().toUpperCase()).filter(Boolean);
    else v = el.value.trim();
    if (scope === 'creative') { if (v !== undefined && v !== '' && !(Array.isArray(v) && !v.length)) creative[key] = v; }
    else if (v !== undefined && v !== '' && !(Array.isArray(v) && !v.length)) values[key] = v;
  });
  values.creatives = [creative];
  return values;
}

function validateAdapterForm(pid) {
  const sc = adapterSchema(pid);
  if (!sc) return false;
  document.querySelectorAll('#createAdapter .invalid').forEach(el => el.classList.remove('invalid'));
  const values = collectAdapterValues(pid);
  const missing = [];
  const check = (fields, obj, scope) => fields.forEach(f => {
    if (!f.required) return;
    const v = obj[f.key];
    if (v === undefined || v === null || v === '' || (Array.isArray(v) && !v.length)) {
      missing.push(f.label);
      const el = document.getElementById(`ca_${scope}_${f.key}`);
      if (el) el.classList.add('invalid');
    }
  });
  sc.sections.forEach(s => check(s.fields, values, 'main'));
  check(sc.creatives, values.creatives[0] || {}, 'creative');
  if (missing.length) {
    show('caMsg', '请先补全：' + missing.join('、'), true);
    const first = document.querySelector('#createAdapter .invalid');
    if (first && first.scrollIntoView) first.scrollIntoView({ behavior: 'smooth', block: 'center' });
    return false;
  }
  return true;
}

function adapterTargets(pid) {
  const accs = selectedPlatformAccounts(pid);
  return accs.map(a => ({ account_id: a.primary || '', fields: a.fields || {}, name: accs.length > 1 ? a.name : '' }));
}

async function previewAdapterPlan(pid) {
  if (!validateAdapterForm(pid)) return;
  const sc = adapterSchema(pid);
  const values = collectAdapterValues(pid);
  const first = adapterTargets(pid)[0] || { account_id: '', fields: {} };
  try {
    const res = await post(`/api/platforms/${encodeURIComponent(pid)}/adapter/plan`, { values, target: first });
    const plan = res.plan || {};
    openInfoModal('API 请求载荷预览（干跑，不发送）',
      `<p class="muted">${esc((plan.api || {}).name || '')} · ${esc(plan.summary || '')} · 共 ${(plan.steps || []).length} 个请求${first.account_id ? ' · 账户 ' + esc(first.account_id) : ''}</p><pre class="payload-pre">${esc(JSON.stringify(plan.steps || [], null, 2))}</pre>`);
  } catch (e) { modalError('载荷预览失败', e.message); }
}

async function submitAdapterCreate(pid) {
  const sc = adapterSchema(pid);
  const shortName = CREATE_CHANNEL_SHORT[pid] || (sc && sc.api.name) || pid;
  const targets = adapterTargets(pid);
  if (!targets.length) {
    modalError('提示', `请先在上方勾选至少一个 ${shortName} 投放账户；若还没有账户，点「添加账户」录入并通过自检后再创建。`);
    return;
  }
  if (!validateAdapterForm(pid)) return;
  const values = collectAdapterValues(pid);
  const btn = $('caSubmitBtn');
  if (btn) btn.disabled = true;
  try {
    await post('/api/jobs/start', { platform: pid, values, targets });
    await refreshJobs();
    modalSuccess('提示', `已生成 ${targets.length} 条干跑任务：可到「运行」或「台账」查看按 ${shortName} 参数生成的 API 请求载荷（未发送真实请求）`);
  } catch (e) {
    show('caMsg', '创建失败：' + e.message, true);
    modalError('提示', '创建失败：' + e.message);
  } finally {
    if (btn) btn.disabled = false;
  }
}

function bindAdapterForm() {
  ['caPreviewBtn', 'caResetBtn', 'caSubmitBtn'].forEach(id => {
    const el = $(id);
    if (!el) return;
    el.addEventListener('click', () => {
      const pid = state.createPlatform || 'facebook';
      if (pid === 'facebook') return;
      if (id === 'caPreviewBtn') previewAdapterPlan(pid);
      else if (id === 'caResetBtn') {
        const sc = adapterSchema(pid);
        if (!sc) return;
        ADAPTER_VALUES[pid] = adapterDefaults(sc);
        renderAdapterForm(pid);
        show('caMsg', '已重置为默认值');
      } else submitAdapterCreate(pid);
    });
  });
  // 字段变更时刷新区块进度
  const host = $('createAdapter');
  if (host && !host.dataset.progressBound) {
    host.dataset.progressBound = '1';
    host.addEventListener('input', () => updateAdapterProgress(state.createPlatform));
    host.addEventListener('change', () => updateAdapterProgress(state.createPlatform));
  }
}

/* ============================ bind ============================ */

function bind() {
  $('nav').addEventListener('click', e => {
    const btn = e.target.closest('.nav-item'); if (btn) switchView(btn.dataset.view);
  });
  $('refreshBtn').addEventListener('click', refreshStatus);
  $('refreshRunsBtn').addEventListener('click', refreshRuns);
  $('runsFilter').addEventListener('click', (e) => {
    const b = e.target.closest('[data-runs-filter]');
    if (!b) return;
    state.runFilter = b.dataset.runsFilter || 'all';
    afterRunFilterChange();
  });
  let runsSearchTimer = null;
  $('runsSearch').addEventListener('input', (e) => {
    clearTimeout(runsSearchTimer);
    const val = e.target.value || '';
    runsSearchTimer = setTimeout(() => { state.runSearch = val; afterRunFilterChange(); }, 140);
  });
  $('runsList').addEventListener('click', (e) => {
    const item = e.target.closest('[data-run-name]');
    if (item) openRun(item.dataset.runName);
  });
  $('runDetail').addEventListener('click', (e) => {
    const btn = e.target.closest('[data-run-copy]');
    if (!btn) return;
    const raw = $('runLedgerRawJson') ? $('runLedgerRawJson').textContent : '';
    if (!raw) { toast('暂无可复制的记录', 'error'); return; }
    copyText(raw, '台账原始 JSON 已复制');
  });

  const checkEditorBeforeSubmit = () => {
    const inline = firstInlineInvalid();
    if (inline) {
      show('editorMsg', inline.msg, true);
      scrollToField(inline.el);
      return null;
    }
    let doc;
    try { doc = readEditorJson(); } catch (e) { show('editorMsg', e.message, true); setJsonSync(e.message, true); return null; }
    const errs = runEditorValidation(doc);
    if (errs.length) { show('editorMsg', errs[0].msg, true); return null; }
    return doc;
  };
  $('formatBtn').addEventListener('click', () => {
    const doc = checkEditorBeforeSubmit();
    if (!doc) return;
    setEditorDoc(doc, { from: 'format' });
    show('editorMsg', '配置校验通过，表单与 JSON 已同步');
    toast('配置校验通过', 'success');
  });
  $('saveTasksBtn').addEventListener('click', async () => {
    const doc = checkEditorBeforeSubmit();
    if (!doc) return;
    try {
      const d = await post('/api/tasks', { document: doc });
      setEditorDoc(doc, { from: 'format' });
      show('editorMsg', '已保存到 ' + d.path);
      $('taskPath').textContent = d.path;
      toast('任务配置已保存', 'success');
    } catch (e) { show('editorMsg', '保存失败：' + e.message, true); }
  });

  $('previewBtn').addEventListener('click', doPreview);
  $('dryRunBtn').addEventListener('click', () => doRun(false));
  $('liveToggle').addEventListener('change', e => {
    $('liveRunBtn').disabled = !e.target.checked;
    $('modeBadge').textContent = e.target.checked ? 'live 待确认' : 'dry-run';
    $('modeBadge').classList.toggle('live', e.target.checked);
  });
  $('liveRunBtn').addEventListener('click', () => doRun(true));

  $('saveConfigBtn').addEventListener('click', async () => {
    const body = {};
    let bad = '';
    document.querySelectorAll('#configForm [data-config-key]').forEach(el => {
      const key = el.dataset.configKey;
      const type = el.dataset.configType;
      const raw = String(el.value ?? '').trim();
      if (el.tagName === 'SELECT') { body[key] = raw; return; }
      if (raw === '') return;
      if (type === 'number') {
        const num = Number(raw);
        if (!Number.isFinite(num) || (el.min !== '' && num < Number(el.min))) {
          bad = bad || `「${key}」数值不合法（最小 ${el.min || 0}）`;
          return;
        }
        body[key] = num;
      } else {
        body[key] = raw;
      }
    });
    if (bad) { show('configMsg', bad, true); return; }
    try {
      await post('/api/config', body);
      ['f_access_token', 'f_app_secret'].forEach(id => { if ($(id)) $(id).value = ''; });
      show('configMsg', '配置已保存，凭据只写入服务端 config.json 与凭据保险库');
      await refreshStatus();
      toast('配置已保存', 'success');
    } catch (e) { show('configMsg', e.message, true); }
  });

  $('fieldChips').innerHTML = ['name', 'adset_count', 'assets', 'objective', 'status', 'daily_budget',
    'bid_strategy', 'optimization_goal', 'targeting', 'link', 'message', 'page_id', 'account_id',
    'creatives', 'series_count', 'budget', 'optimization', 'positions', 'call_to_action', 'url_tags']
    .map(x => `<span class="chip">${x}</span>`).join('');
  $('tabbar').addEventListener('click', (e) => {
    const btn = e.target.closest('.tab-item');
    if (btn) switchView(btn.dataset.tab);
  });
  $('pcNav').addEventListener('click', (e) => {
    const btn = e.target.closest('.pc-nav-item');
    if (!btn) return;
    if (btn.dataset.plTab && typeof window.openPlatformTab === 'function') { window.openPlatformTab(btn.dataset.plTab); return; }
    switchView(btn.dataset.nav);
  });
  $('pcRefreshBtn').addEventListener('click', refreshStatus);
  $('pcSettingsBtn').addEventListener('click', () => switchView('settings'));
  $('toolNav').addEventListener('click', (e) => {
    if (e.target.id === 'toolBackBtn') { switchView('me'); return; }
    const btn = e.target.closest('[data-tool]');
    if (btn) switchView(btn.dataset.tool);
  });
  $('meToolGrid').addEventListener('click', (e) => {
    const btn = e.target.closest('[data-tool]');
    if (btn) switchView(btn.dataset.tool);
  });
  $('meSettingsBtn').addEventListener('click', () => switchView('settings'));
  $('mePlatformsBtn').addEventListener('click', () => switchView('platforms'));
  $('mePlatformsBtn2').addEventListener('click', () => switchView('platforms'));
  $('settingsGoPlatformsBtn').addEventListener('click', () => switchView('platforms'));
  $('pfRefreshBtn').addEventListener('click', () => loadPlatforms());
  $('pfGrid').addEventListener('click', (e) => {
    const add = e.target.closest('[data-pf-acct-add]');
    if (add) { openAccountModal(add.dataset.pfAcctAdd); return; }
    const edit = e.target.closest('[data-pf-acct-edit]');
    if (edit) { openAccountModal(edit.dataset.pfPid, edit.dataset.pfAcctEdit); return; }
    const del = e.target.closest('[data-pf-acct-del]');
    if (del) { accountOp(del.dataset.pfPid, del.dataset.pfAcctDel, 'delete'); return; }
    const def = e.target.closest('[data-pf-acct-default]');
    if (def) { accountOp(def.dataset.pfPid, def.dataset.pfAcctDefault, 'default'); return; }
    const open = e.target.closest('[data-pf-open]');
    if (open) { openPlatformModal(open.dataset.pfOpen); return; }
    const test = e.target.closest('[data-pf-test]');
    if (test) openPlatformModal(test.dataset.pfTest, { test: true });
  });
  $('mePlatGrid').addEventListener('click', (e) => {
    const open = e.target.closest('[data-pf-open]');
    if (open) openPlatformModal(open.dataset.pfOpen);
  });
  $('view-create').addEventListener('click', (e) => {
    const ch = e.target.closest('[data-create-channel]');
    if (ch) { setCreatePlatform(ch.dataset.createChannel); return; }
    const sw = e.target.closest('[data-create-switch]');
    if (sw) { setCreatePlatform(sw.dataset.createSwitch); return; }
    const mg = e.target.closest('[data-create-manage]');
    if (mg) { switchView('platforms'); return; }
    const open = e.target.closest('#createPending [data-pf-open]');
    if (open) { openPlatformModal(open.dataset.pfOpen); return; }
    const acct = e.target.closest('#createPending [data-pf-acct-add]');
    if (acct) { openAccountModal(acct.dataset.pfAcctAdd); return; }
    const test = e.target.closest('#createPending [data-pf-test]');
    if (test) { openPlatformModal(test.dataset.pfTest, { test: true }); }
  });
  // Meta 创建表单：任何输入/点击后刷新「必填项」就绪度（点击后用一帧等待其他处理器更新状态）
  const metaReadyRefresh = () => { if (state.createPlatform === 'facebook') updateMetaReadiness(); };
  $('view-create').addEventListener('input', metaReadyRefresh);
  $('view-create').addEventListener('change', metaReadyRefresh);
  $('view-create').addEventListener('click', () => {
    if (state.createPlatform === 'facebook') setTimeout(updateMetaReadiness, 0);
  });
  $('pfModalClose').addEventListener('click', () => { $('platformModal').hidden = true; state.pfModal = null; });
  $('pfAcctOpenBtn').addEventListener('click', () => {
    const pid = state.pfModal && state.pfModal.id;
    if (!pid) return;
    $('platformModal').hidden = true;
    state.pfModal = null;
    openAccountModal(pid);
  });
  $('pfAcctClose').addEventListener('click', closeAccountModal);
  $('pfAcctCancel').addEventListener('click', closeAccountModal);
  $('pfAcctSave').addEventListener('click', saveAccountFromModal);
  $('pfAcctCheck').addEventListener('click', () => runAccountCheck(true));
  $('pfAcctForm').addEventListener('input', () => {
    if (state.pfAcct) state.pfAcct.verify = null;
    if ($('pfAcctVerify')) { $('pfAcctVerify').hidden = true; $('pfAcctVerify').innerHTML = ''; }
    const msg = $('pfAcctMsg');
    if (msg && msg.classList.contains('err')) show('pfAcctMsg', '');
  });
  $('pfAcctVerify').addEventListener('click', (e) => {
    if (!e.target.closest('[data-acct-goto-cred]')) return;
    const pid = state.pfAcct && state.pfAcct.pid;
    closeAccountModal();
    if (pid) openPlatformModal(pid);
  });
  $('pfAccountModal').addEventListener('click', (e) => { if (e.target.id === 'pfAccountModal') closeAccountModal(); });
  $('pfSaveBtn').addEventListener('click', savePlatformFromModal);
  $('pfTestBtn').addEventListener('click', () => { if (state.pfModal) runPlatformTest(state.pfModal.id); });
  $('platformModal').addEventListener('click', (e) => {
    if (e.target.id === 'platformModal') { $('platformModal').hidden = true; state.pfModal = null; }
  });
  bindTheme();

  // 概览 · 环境状态台（可视化 + 可操作）
  const onEnvClick = (e) => {
    const actBtn = e.target.closest('[data-act]');
    if (actBtn) {
      const act = actBtn.dataset.act;
      if (act === 'refresh') {
        refreshStatus().then(() => toast(state.doctorError ? '刷新失败：' + state.doctorError : '环境状态已刷新', state.doctorError ? 'error' : 'success'));
      } else if (act === 'check') {
        openEnvCheck();
      } else if (act === 'copy') {
        copyText(actBtn.dataset.copy || '', actBtn.dataset.copyMsg || '已复制');
      }
      return;
    }
    const navBtn = e.target.closest('[data-tool]');
    if (navBtn) goTo(navBtn.dataset.tool, navBtn.dataset.focus || '');
  };
  $('envHero').addEventListener('click', onEnvClick);
  $('envGrid').addEventListener('click', onEnvClick);
  $('envCheckBtn').addEventListener('click', openEnvCheck);
  $('envCopyBtn').addEventListener('click', () => {
    if (!state.doctor) { toast('暂无可复制的诊断信息', 'error'); return; }
    copyText(JSON.stringify(state.doctor, null, 2), '诊断信息已复制（已脱敏）');
  });
  $('infoBody').addEventListener('click', (e) => {
    const btn = e.target.closest('[data-tool]');
    if (btn) { closeInfoModal(false); goTo(btn.dataset.tool, btn.dataset.focus || ''); }
  });

  // 通用信息弹窗
  $('infoOk').addEventListener('click', () => closeInfoModal(true));
  $('infoClose').addEventListener('click', () => closeInfoModal(false));
  $('infoModal').addEventListener('click', (e) => { if (e.target.id === 'infoModal') closeInfoModal(false); });

  bindTaskEditor();
  bindCreateForm();
  bindJobs();
  bindAssets();
  bindReports();
  bindDashboard();
  bindRules();
  bindSignals();
  bindGuard();
  bindTemplates();
  bindNotifications();
  bindDramas();
  bindTemplatesLib();
  bindReportSchedules();
}

/* ============================ 通知中心 ============================ */

const notifState = { items: [], unread: 0, status: 'all', open: false, timer: null };
const NOTIF_KIND_LABEL = { job: '任务', rule: '规则', security: '安全', system: '系统' };

function notifTime(s) { return String(s || '').slice(5, 16); }

async function loadNotifications() {
  try {
    const d = await api('/api/notifications?limit=30&status=' + encodeURIComponent(notifState.status));
    notifState.items = d.notifications || [];
    notifState.unread = Number(d.unread || 0);
    renderNotifications();
  } catch (e) { /* 通知轮询失败静默，不打断主流程 */ }
}

function renderNotifications() {
  const badge = $('notifBadge');
  if (badge) {
    badge.hidden = !notifState.unread;
    badge.textContent = notifState.unread > 99 ? '99+' : String(notifState.unread);
  }
  const list = $('notifList');
  if (!list) return;
  const items = notifState.items || [];
  if (!items.length) {
    const emptyText = notifState.status === 'unread' ? '没有未读通知' : (notifState.status === 'read' ? '没有已读通知' : '暂无通知');
    list.innerHTML = '<div class="notif-empty">' + esc(emptyText) + '</div>';
    return;
  }
  list.innerHTML = items.map(n => {
    const unread = !n.read_at;
    return '<button type="button" class="notif-item' + (unread ? ' unread' : '') + '" data-notif-id="' + esc(n.id) + '" data-notif-link="' + esc(n.link || '') + '">' +
      '<span class="notif-dot" aria-hidden="true"></span>' +
      '<span class="notif-main"><b>' + esc(n.title) + '</b>' +
      (n.body ? '<em>' + esc(n.body) + '</em>' : '') +
      '<small><span class="notif-kind">' + esc(NOTIF_KIND_LABEL[n.kind] || n.kind || '通知') + '</span> · ' + esc(notifTime(n.created_at)) + '</small></span>' +
      '</button>';
  }).join('');
}

async function markNotifRead(ids) {
  try {
    const d = await post('/api/notifications', ids ? { action: 'read', ids } : { action: 'read_all' });
    notifState.unread = Number(d.unread || 0);
    await loadNotifications();
  } catch (e) { toast('操作失败：' + e.message, 'error'); }
}

function closeNotifPanel() {
  const panel = $('notifPanel'); const bell = $('notifBell');
  notifState.open = false;
  if (panel) panel.hidden = true;
  if (bell) bell.setAttribute('aria-expanded', 'false');
}

function bindNotifications() {
  const bell = $('notifBell');
  const panel = $('notifPanel');
  if (!bell || !panel) return;
  bell.addEventListener('click', (e) => {
    e.stopPropagation();
    notifState.open = !notifState.open;
    panel.hidden = !notifState.open;
    bell.setAttribute('aria-expanded', notifState.open ? 'true' : 'false');
    if (notifState.open) loadNotifications();
  });
  panel.addEventListener('click', (e) => e.stopPropagation());
  document.addEventListener('click', () => { if (notifState.open) closeNotifPanel(); });
  const tabs = $('notifTabs');
  if (tabs) tabs.addEventListener('click', (e) => {
    const b = e.target.closest('[data-notif-status]');
    if (!b) return;
    notifState.status = b.dataset.notifStatus || 'all';
    tabs.querySelectorAll('[data-notif-status]').forEach(x => x.classList.toggle('active', x === b));
    loadNotifications();
  });
  if ($('notifReadAll')) $('notifReadAll').addEventListener('click', () => { markNotifRead(null); });
  const list = $('notifList');
  if (list) list.addEventListener('click', async (e) => {
    const item = e.target.closest('[data-notif-id]');
    if (!item) return;
    const id = Number(item.dataset.notifId);
    const link = item.dataset.notifLink || '';
    if (item.classList.contains('unread')) await markNotifRead([id]);
    closeNotifPanel();
    if (link && link.charAt(0) === '#') {
      const view = link.slice(1).split('?')[0];
      if (VIEW_META[view]) switchView(view);
    }
  });
  if (notifState.timer) clearInterval(notifState.timer);
  notifState.timer = setInterval(() => { if (!document.hidden) loadNotifications(); }, 30000);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) loadNotifications(); });
}

/* ============================ 剧目（短剧档案） ============================ */

const DRAMA_STATUS_LABEL = { active: '投放中', paused: '已暂停', archived: '已归档' };
const dramaState = { items: [], unlinked: [], editingId: null };

async function loadDramas() {
  try {
    const d = await api('/api/dramas');
    dramaState.items = d.dramas || [];
    dramaState.unlinked = d.unlinked || [];
    renderDramas();
  } catch (e) {
    if ($('dramaBody')) $('dramaBody').innerHTML = '<tr><td colspan="10" class="muted">读取失败：' + esc(e.message) + '</td></tr>';
  }
}

function renderDramas() {
  const body = $('dramaBody');
  if (body) {
    body.innerHTML = dramaState.items.length ? dramaState.items.map(d => {
      const m = d.metrics;
      const metricCell = (key, fmt) => m ? fmt(m[key]) : '<span class="muted">暂无数据</span>';
      const pkg = [d.package_name, d.landing_page].filter(Boolean).map(x => esc(x)).join('<br>') || '<span class="muted">—</span>';
      const targets = [Number(d.target_cpa) ? 'CPA ' + esc(d.target_cpa) : '', Number(d.target_roas) ? 'ROAS ' + esc(d.target_roas) : ''].filter(Boolean).join(' · ') || '<span class="muted">—</span>';
      const st = DRAMA_STATUS_LABEL[d.status] || d.status || '—';
      const stCls = d.status === 'active' ? 'success' : (d.status === 'paused' ? 'waiting' : 'failed');
      return '<tr>' +
        '<td>' + esc(d.id) + '</td>' +
        '<td><b>' + esc(d.name) + '</b>' + (d.short_name ? '<br><span class="muted">' + esc(d.short_name) + '</span>' : '') + '</td>' +
        '<td>' + pkg + '</td>' +
        '<td>' + targets + '</td>' +
        '<td>' + (m ? fmtNum(m.spend) : '<span class="muted">暂无数据</span>') + '</td>' +
        '<td>' + metricCell('conversions', v => fmtNum(v, 0)) + '</td>' +
        '<td>' + metricCell('cpa', v => fmtNum(v, 2)) + '</td>' +
        '<td>' + metricCell('roas', v => fmtRatio(v)) + '</td>' +
        '<td><span class="status-badge ' + stCls + '">' + esc(st) + '</span></td>' +
        '<td><div class="row">' +
          '<button class="btn ghost tiny" type="button" data-drama-edit="' + esc(d.id) + '">编辑</button>' +
          '<button class="btn ghost tiny danger" type="button" data-drama-del="' + esc(d.id) + '">删除</button>' +
        '</div></td></tr>';
    }).join('') : '<tr><td colspan="10" class="muted">暂无剧目，先添加一个</td></tr>';
  }
  const ub = $('dramaUnlinkedBody');
  if (ub) {
    ub.innerHTML = dramaState.unlinked.length ? dramaState.unlinked.map(u => '<tr>' +
      '<td><b>#' + esc(u.key) + '</b></td>' +
      '<td>' + fmtNum(u.spend) + '</td>' +
      '<td>' + fmtNum(u.conversions, 0) + '</td>' +
      '<td>' + fmtNum(u.cpa, 2) + '</td>' +
      '<td>' + fmtRatio(u.roas) + '</td>' +
      '<td><button class="btn ghost tiny" type="button" data-drama-adopt="' + esc(u.key) + '">建为剧目</button></td>' +
    '</tr>').join('') : '<tr><td colspan="6" class="muted">暂无未建档标记</td></tr>';
  }
  syncDramaForm();
}

function syncDramaForm() {
  const ed = dramaState.editingId;
  if ($('dramaSaveBtn')) $('dramaSaveBtn').textContent = ed ? '保存修改' : '添加剧目';
  if ($('dramaCancelEdit')) $('dramaCancelEdit').hidden = !ed;
}

function fillDramaForm(d) {
  if (!d) return;
  dramaState.editingId = Number(d.id);
  if ($('dramaName')) $('dramaName').value = d.name || '';
  if ($('dramaShort')) $('dramaShort').value = d.short_name || '';
  if ($('dramaPackage')) $('dramaPackage').value = d.package_name || '';
  if ($('dramaLanding')) $('dramaLanding').value = d.landing_page || '';
  if ($('dramaCpa')) $('dramaCpa').value = Number(d.target_cpa) ? d.target_cpa : '';
  if ($('dramaRoas')) $('dramaRoas').value = Number(d.target_roas) ? d.target_roas : '';
  if ($('dramaStatus')) $('dramaStatus').value = d.status || 'active';
  if ($('dramaNote')) $('dramaNote').value = d.note || '';
  syncDramaForm();
}

function resetDramaForm() {
  dramaState.editingId = null;
  ['dramaName', 'dramaShort', 'dramaPackage', 'dramaLanding', 'dramaCpa', 'dramaRoas', 'dramaNote'].forEach(id => {
    const el = $(id); if (el) el.value = '';
  });
  if ($('dramaStatus')) $('dramaStatus').value = 'active';
  syncDramaForm();
}

async function submitDrama() {
  const name = (($('dramaName') && $('dramaName').value) || '').trim();
  if (!name) { show('dramaMsg', '剧名必填', true); return; }
  const body = {
    action: dramaState.editingId ? 'update' : 'create',
    id: dramaState.editingId || undefined,
    name,
    short_name: (($('dramaShort') && $('dramaShort').value) || '').trim(),
    package_name: (($('dramaPackage') && $('dramaPackage').value) || '').trim(),
    landing_page: (($('dramaLanding') && $('dramaLanding').value) || '').trim(),
    target_cpa: ($('dramaCpa') && $('dramaCpa').value) || 0,
    target_roas: ($('dramaRoas') && $('dramaRoas').value) || 0,
    status: ($('dramaStatus') && $('dramaStatus').value) || 'active',
    note: (($('dramaNote') && $('dramaNote').value) || '').trim(),
  };
  try {
    const wasEdit = !!dramaState.editingId;
    await post('/api/dramas', body);
    show('dramaMsg', wasEdit ? '剧目已更新' : '剧目已添加');
    resetDramaForm();
    await loadDramas();
  } catch (e) { show('dramaMsg', '保存失败：' + e.message, true); }
}

function bindDramas() {
  if ($('dramaSaveBtn')) $('dramaSaveBtn').addEventListener('click', submitDrama);
  if ($('dramaCancelEdit')) $('dramaCancelEdit').addEventListener('click', () => { resetDramaForm(); show('dramaMsg', ''); });
  if ($('dramaRefreshBtn')) $('dramaRefreshBtn').addEventListener('click', loadDramas);
  if ($('dramaForm')) $('dramaForm').addEventListener('submit', (e) => { e.preventDefault(); submitDrama(); });
  const bodyEl = $('dramaBody');
  if (bodyEl) bodyEl.addEventListener('click', async (e) => {
    const editBtn = e.target.closest('[data-drama-edit]');
    if (editBtn) {
      const d = dramaState.items.find(x => String(x.id) === String(editBtn.dataset.dramaEdit));
      if (d) { fillDramaForm(d); window.scrollTo({ top: 0, behavior: 'smooth' }); }
      return;
    }
    const delBtn = e.target.closest('[data-drama-del]');
    if (delBtn) {
      const d = dramaState.items.find(x => String(x.id) === String(delBtn.dataset.dramaDel));
      if (!confirm('删除剧目「' + ((d && d.name) || '') + '」？只删档案，不影响报表与已创建广告。')) return;
      try { await post('/api/dramas', { action: 'delete', id: Number(delBtn.dataset.dramaDel) }); show('dramaMsg', '剧目已删除'); await loadDramas(); }
      catch (err) { show('dramaMsg', '删除失败：' + err.message, true); }
    }
  });
  const unl = $('dramaUnlinkedBody');
  if (unl) unl.addEventListener('click', (e) => {
    const btn = e.target.closest('[data-drama-adopt]');
    if (!btn) return;
    resetDramaForm();
    if ($('dramaName')) $('dramaName').value = btn.dataset.dramaAdopt || '';
    if ($('dramaName')) $('dramaName').focus();
    show('dramaMsg', '已把 #' + btn.dataset.dramaAdopt + ' 填入剧名，补全后点「添加剧目」');
    window.scrollTo({ top: 0, behavior: 'smooth' });
  });
}

/* ============================ 模板库（独立视图） ============================ */

async function loadTemplatesView() {
  const body = $('tplLibBody');
  if (!body) return;
  try {
    const d = await api('/api/templates');
    const items = d.templates || [];
    templates = items;
    body.innerHTML = items.length ? items.map(t => {
      const cfg = (t.config && typeof t.config === 'object') ? t.config : {};
      const parts = [];
      if (cfg.name) parts.push('名称：' + cfg.name);
      if (Array.isArray(cfg.platforms)) parts.push('渠道：' + cfg.platforms.join('/'));
      if (cfg.daily_budget) parts.push('日预算：' + cfg.daily_budget);
      if (Array.isArray(cfg.creatives)) parts.push('创意 ' + cfg.creatives.length + ' 个');
      const keys = Object.keys(cfg).length;
      const summary = parts.length ? parts.join(' · ') : (keys ? keys + ' 个配置字段' : '空配置');
      return '<tr><td>' + esc(t.id) + '</td><td><b>' + esc(t.name) + '</b></td>' +
        '<td class="muted" title="' + esc(JSON.stringify(cfg).slice(0, 200)) + '">' + esc(summary) + '</td>' +
        '<td class="muted">' + esc(t.updated_at || '') + '</td>' +
        '<td><div class="row">' +
          '<button class="btn ghost tiny" type="button" data-tpl-load="' + esc(t.id) + '">载入到创建页</button>' +
          '<button class="btn ghost tiny danger" type="button" data-tpl-del="' + esc(t.id) + '">删除</button>' +
        '</div></td></tr>';
    }).join('') : '<tr><td colspan="5" class="muted">暂无模板：到「创建广告 / 任务编辑」保存一份配置（或 CSV 导入）后会出现</td></tr>';
  } catch (e) { body.innerHTML = '<tr><td colspan="5" class="muted">读取失败：' + esc(e.message) + '</td></tr>'; }
}

function bindTemplatesLib() {
  if ($('tplLibRefreshBtn')) $('tplLibRefreshBtn').addEventListener('click', loadTemplatesView);
  const body = $('tplLibBody');
  if (!body) return;
  body.addEventListener('click', async (e) => {
    const loadBtn = e.target.closest('[data-tpl-load]');
    if (loadBtn) {
      const tpl = (templates || []).find(t => String(t.id) === String(loadBtn.dataset.tplLoad));
      if (!tpl) return;
      try {
        switchView('create');
        applyFormConfig(tpl.config || {});
        await loadTemplates();
        if ($('cc_template_select')) $('cc_template_select').value = String(tpl.id);
        show('cc_template_msg', '已载入模板：' + tpl.name);
        toast('已载入模板：' + tpl.name, 'success');
      } catch (err) { toast('载入失败：' + err.message, 'error'); }
      return;
    }
    const delBtn = e.target.closest('[data-tpl-del]');
    if (delBtn) {
      if (!confirm('删除该模板？')) return;
      try { await post('/api/templates/' + delBtn.dataset.tplDel + '/delete', {}); toast('模板已删除', 'success'); await loadTemplatesView(); }
      catch (err) { toast('删除失败：' + err.message, 'error'); }
    }
  });
}

/* ============================ 定时报表（CSV 快照） ============================ */

const REP_SCHED_GROUP = { date: '按日期', campaign: '按系列', account: '按账户', project: '按项目', optimizer: '按优化师', department: '按部门' };
const REP_SCHED_CADENCE = { 30: '每 30 分钟', 60: '每小时', 180: '每 3 小时', 360: '每 6 小时', 720: '每 12 小时', 1440: '每天' };

async function loadReportSchedules() {
  if (!$('repSchedBody')) return;
  try {
    const d = await api('/api/reports/schedules');
    const sel = $('repSchedPlatform');
    if (sel && sel.options.length <= 1) {
      try {
        const f = await api('/api/reports/filters');
        const plats = (f && f.platforms) || [];
        sel.innerHTML = '<option value="">全部渠道</option>' + plats.map(p =>
          '<option value="' + esc(p.value) + '">' + esc(p.label || p.value) + '</option>').join('');
      } catch (e) { /* 渠道列表不可用时保持「全部渠道」 */ }
    }
    renderReportSchedules(d);
  } catch (e) {
    if ($('repSchedBody')) $('repSchedBody').innerHTML = '<tr><td colspan="9" class="muted">读取失败：' + esc(e.message) + '</td></tr>';
  }
}

function renderReportSchedules(d) {
  const list = d.schedules || [];
  const snaps = d.snapshots || [];
  const body = $('repSchedBody');
  if (body) {
    body.innerHTML = list.length ? list.map(s => {
      const opt = s.platform && $('repSchedPlatform')
        ? $('repSchedPlatform').querySelector('option[value="' + s.platform + '"]') : null;
      const platLabel = s.platform ? ((opt && opt.textContent) || s.platform) : '全部渠道';
      return '<tr><td>' + esc(s.id) + '</td><td><b>' + esc(s.name) + '</b></td>' +
        '<td>' + esc(REP_SCHED_GROUP[s.group_by] || s.group_by) + '</td>' +
        '<td>' + esc(s.days) + ' 天</td><td>' + esc(platLabel) + '</td>' +
        '<td>' + esc(REP_SCHED_CADENCE[s.cadence_minutes] || (s.cadence_minutes + ' 分钟')) + '</td>' +
        '<td class="muted">' + esc(s.last_run_at || '未生成') + '</td>' +
        '<td>' + (s.enabled ? '<span class="status-badge success">启用</span>' : '<span class="status-badge waiting">停用</span>') + '</td>' +
        '<td><div class="row">' +
          '<button class="btn ghost tiny" type="button" data-sched-run="' + esc(s.id) + '">立即生成</button>' +
          '<button class="btn ghost tiny" type="button" data-sched-toggle="' + esc(s.id) + '" data-sched-enabled="' + (s.enabled ? 0 : 1) + '">' + (s.enabled ? '停用' : '启用') + '</button>' +
          '<button class="btn ghost tiny danger" type="button" data-sched-del="' + esc(s.id) + '">删除</button>' +
        '</div></td></tr>';
    }).join('') : '<tr><td colspan="9" class="muted">暂无定时报表</td></tr>';
  }
  const snapBody = $('repSnapBody');
  if (snapBody) {
    snapBody.innerHTML = snaps.length ? snaps.map(f => '<tr>' +
      '<td class="muted">' + esc(f.file) + '</td><td>' + esc(f.created_at || '') + '</td>' +
      '<td>' + fmtBytes(f.size || 0) + '</td>' +
      '<td><button class="btn ghost tiny" type="button" data-snap-dl="' + esc(f.file) + '">下载 CSV</button></td>' +
    '</tr>').join('') : '<tr><td colspan="4" class="muted">暂无快照</td></tr>';
  }
}

async function downloadReportSnapshot(name) {
  try {
    const res = await fetch('/api/reports/schedules/download?file=' + encodeURIComponent(name), {
      headers: { 'X-Session': localStorage.getItem('addesk_session') || '' },
    });
    if (!res.ok) {
      const d = await res.json().catch(() => ({}));
      throw new Error(d.error || ('HTTP ' + res.status));
    }
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url; a.download = name;
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  } catch (e) { toast('下载失败：' + e.message, 'error'); }
}

function bindReportSchedules() {
  const form = $('repSchedForm');
  if (form) form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const name = (($('repSchedName') && $('repSchedName').value) || '').trim();
    if (!name) { show('repSchedMsg', '报表名称必填', true); return; }
    try {
      await post('/api/reports/schedules', {
        action: 'save', name,
        group_by: $('repSchedGroup').value,
        days: Number($('repSchedDays').value || 7),
        platform: $('repSchedPlatform').value || '',
        cadence_minutes: Number($('repSchedCadence').value || 1440),
      });
      show('repSchedMsg', '定时报表已保存：' + name);
      $('repSchedName').value = '';
      await loadReportSchedules();
    } catch (err) { show('repSchedMsg', '保存失败：' + err.message, true); }
  });
  if ($('repSchedRefreshBtn')) $('repSchedRefreshBtn').addEventListener('click', loadReportSchedules);
  const body = $('repSchedBody');
  if (body) body.addEventListener('click', async (e) => {
    const runBtn = e.target.closest('[data-sched-run]');
    if (runBtn) {
      try {
        const d = await post('/api/reports/schedules', { action: 'run', id: Number(runBtn.dataset.schedRun) });
        show('repSchedMsg', '已生成快照：' + d.file + '（' + d.rows + ' 行）');
        await loadReportSchedules();
        loadNotifications();
      } catch (err) { show('repSchedMsg', '生成失败：' + err.message, true); }
      return;
    }
    const toggle = e.target.closest('[data-sched-toggle]');
    if (toggle) {
      try {
        await post('/api/reports/schedules', { action: 'toggle', id: Number(toggle.dataset.schedToggle), enabled: toggle.dataset.schedEnabled === '1' });
        await loadReportSchedules();
      } catch (err) { show('repSchedMsg', err.message, true); }
      return;
    }
    const del = e.target.closest('[data-sched-del]');
    if (del) {
      if (!confirm('删除该定时报表？已生成的快照文件保留。')) return;
      try { await post('/api/reports/schedules', { action: 'delete', id: Number(del.dataset.schedDel) }); await loadReportSchedules(); }
      catch (err) { show('repSchedMsg', err.message, true); }
    }
  });
  const snapBody = $('repSnapBody');
  if (snapBody) snapBody.addEventListener('click', (e) => {
    const btn = e.target.closest('[data-snap-dl]');
    if (btn) downloadReportSnapshot(btn.dataset.snapDl || '');
  });
}

let _appStarted = false;

/* 登录成功（或启动校验已确认登录）后才显示后台并加载业务数据；未登录期间后台保持隐藏且不发业务请求 */
window.__startAuthedApp = async function () {
  if (_appStarted) return;
  _appStarted = true;
  window.__overdriveAppStarted = true;
  if (typeof window.hideAuthPreview === 'function') window.hideAuthPreview();
  const gate = $('bootGate'); if (gate) gate.hidden = true;
  const appRoot = $('appRoot'); if (appRoot) appRoot.hidden = false;

  try { await refreshStatus(); } catch (e) { /* 状态诊断失败不阻塞进入 */ }
  loadNotifications();
  const bootPlatform = !!(window.PLATFORM && window.PLATFORM.isPlatform);
  if (!bootPlatform) {
    try { await loadPlatforms(); } catch (e) { /* 渠道状态稍后可在页面刷新 */ }
    try {
      state.meta = await api('/api/meta');
      initCreateForm();
    } catch (e) { modalError('提示', '表单初始化失败：' + e.message); }
    try { await loadTasks(); } catch (e) { $('editorMsg').textContent = e.message; }
    await refreshJobs();
    startJobsPolling();
    await loadTemplates();
  }
  const landing = location.hash.slice(1);
  let target = (VIEW_META[landing] && landing !== 'create') ? landing : (bootPlatform ? 'platform' : 'dashboard');
  if (bootPlatform) target = 'platform';
  switchView(target);
  window.addEventListener('hashchange', () => {
    const view = location.hash.slice(1);
    if (VIEW_META[view] && view !== state.currentView) switchView(view);
  });
};

async function init() {
  applyTheme(themeMode());
  bind();
  bindAdapterForm();
  let bootIam = null;
  try {
    bootIam = await Promise.race([
      window.__iamReadyPromise || Promise.resolve(null),
      new Promise((resolve) => setTimeout(() => resolve(null), 10000)),
    ]);
  } catch (e) { bootIam = null; }
  if (bootIam && bootIam.authenticated) {
    await window.__startAuthedApp();
    return;
  }
  // 未登录 / 身份校验失败：后台保持隐藏，只呈现登录屏（不请求任何业务数据接口）
  const gate = $('bootGate'); if (gate) gate.hidden = true;
  const appRoot = $('appRoot'); if (appRoot) appRoot.hidden = true;
  if (bootIam === null && typeof window.showAuthPreview === 'function') {
    window.showAuthPreview('login');
    const err = $('authError');
    if (err) { err.textContent = '无法连接服务，请稍后重试'; err.classList.add('show'); }
  }
}
init();
