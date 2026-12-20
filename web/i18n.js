/* OVERDRIVE i18n runtime — 中文 / English / 日本語
 * 通过本地字典 + 动态模板，在渲染层翻译任意文本节点与可访问性属性；
 * 不依赖第三方库，不改动业务接口。
 */
(function () {
  'use strict';
  var LANGS = ['zh', 'en', 'ja'];
  var STORE_KEY = 'overdrive.lang';
  var DICT = window.OVERDRIVE_I18N_DICT || { en: {}, ja: {} };
  var ATTRS = ['placeholder', 'title', 'aria-label', 'alt'];
  var CJK = /[\u4e00-\u9fff]/;
  var SKIP_TAGS = { SCRIPT: 1, STYLE: 1, NOSCRIPT: 1, CODE: 1, PRE: 1 };

  var state = { lang: 'zh', ready: false, titleSrc: '' };
  var patterns = { en: [], ja: [] };
  var textState = new WeakMap();
  var attrState = new WeakMap();
  var pending = false;
  var pendingNodes = [];

  function normalizeLang(v) { return LANGS.indexOf(v) >= 0 ? v : 'zh'; }
  function storedLang() {
    try { return normalizeLang(localStorage.getItem(STORE_KEY) || 'zh'); }
    catch (e) { return 'zh'; }
  }
  function hasCJK(s) { return typeof s === 'string' && CJK.test(s); }
  function escapeRe(s) { return s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'); }

  function buildPatterns(lang) {
    var dict = DICT[lang] || {};
    var list = [];
    Object.keys(dict).forEach(function (src) {
      var out = dict[src];
      if (!out || !/\{\d+\}/.test(src)) return;
      var order = [];
      var pieces = src.split(/(\{\d+\})/);
      var reParts = [];
      var prevPh = false;
      for (var i = 0; i < pieces.length; i++) {
        var piece = pieces[i];
        if (!piece) continue;
        var mm = /^\{(\d+)\}$/.exec(piece);
        if (mm) {
          order.push(Number(mm[1]));
          var nextPh = (i + 2 < pieces.length && pieces[i + 1] === '' && /^\{\d+\}$/.test(pieces[i + 2]));
          reParts.push((nextPh || prevPh) ? '([\\s\\S]*)' : '([\\s\\S]+)');
          prevPh = true;
        } else {
          reParts.push(escapeRe(piece));
          prevPh = false;
        }
      }
      try {
        list.push({ re: new RegExp('^' + reParts.join('') + '$'), order: order, out: out, staticLen: src.replace(/\{\d+\}/g, '').length });
      } catch (e) { /* skip malformed pattern */ }
    });
    list.sort(function (a, b) { return b.staticLen - a.staticLen; });
    return list;
  }

  function translateFragment(text) {
    var s = String(text == null ? '' : text);
    if (!hasCJK(s)) return s;
    var m = s.match(/^(\s*)([\s\S]*?)(\s*)$/);
    if (!m) return s;
    var out = translateCore(m[2], state.lang, 1);
    return out === m[2] ? s : m[1] + out + m[3];
  }

  function fillPlaceholders(tpl, values) {
    return tpl.replace(/\{(\d+)\}/g, function (m, i) {
      var idx = Number(i);
      if (idx >= values.length || values[idx] === undefined || values[idx] === null) return m;
      return translateFragment(values[idx]);
    });
  }

  function translateCore(source, lang, depth) {
    depth = depth || 0;
    if (lang === 'zh' || depth > 3) return source;
    if (!hasCJK(source)) return source;
    var dict = DICT[lang] || {};
    if (Object.prototype.hasOwnProperty.call(dict, source)) return dict[source];
    var list = patterns[lang] || [];
    for (var i = 0; i < list.length; i++) {
      var p = list[i];
      var m = source.match(p.re);
      if (!m) continue;
      var values = [];
      for (var k = 0; k < p.order.length; k++) {
        var num = p.order[k];
        if (values[num] === undefined) values[num] = m[k + 1];
      }
      return fillPlaceholders(p.out, values);
    }
    // 组合文本（如「管理员，客户「X」」）按常见分隔符拆段翻译
    if (depth < 2 && /[，、/]/.test(source)) {
      var parts = source.split(/([，、/])/);
      var changed = false;
      for (var j = 0; j < parts.length; j++) {
        if (!hasCJK(parts[j])) continue;
        var seg = parts[j].match(/^(\s*)([\s\S]*?)(\s*)$/);
        if (!seg) continue;
        var tr = translateCore(seg[2], lang, depth + 1);
        if (tr !== seg[2]) {
          var resolved = seg[1] + tr + seg[3];
          if (lang === 'en') resolved = resolved.replace(/，/g, ', ');
          parts[j] = resolved; changed = true;
        }
      }
      if (changed) return parts.join('');
    }
    return source;
  }

  function translateText(source, lang) {
    if (lang === 'zh' || !hasCJK(source)) return source;
    var m = String(source).match(/^(\s*)([\s\S]*?)(\s*)$/);
    if (!m) return source;
    var lead = m[1], body = m[2], trail = m[3];
    if (!body) return source;
    var out = translateCore(body, lang);
    if (out === body && /\s{2,}/.test(body)) {
      out = translateCore(body.replace(/\s+/g, ' '), lang);
    }
    return out === body ? source : lead + out + trail;
  }

  function skipElement(el) {
    if (!el || el.nodeType !== 1) return false;
    if (SKIP_TAGS[el.tagName]) return true;
    if (el.isContentEditable) return true;
    try { if (el.closest && el.closest('[data-no-i18n]')) return true; } catch (e) { /* ignore */ }
    return false;
  }

  function applyTextNode(node) {
    if (!node || node.nodeType !== 3) return;
    var parent = node.parentElement;
    if (!parent || parent.tagName === 'TEXTAREA' || skipElement(parent)) return;
    var cur = node.nodeValue || '';
    var st = textState.get(node);
    if (st && st.lang === state.lang && cur === st.out) return;
    var src = (st && cur === st.out) ? st.src : cur;
    if (!hasCJK(src)) {
      textState.set(node, { src: src, out: cur, lang: state.lang });
      return;
    }
    var out = translateText(src, state.lang);
    textState.set(node, { src: src, out: out, lang: state.lang });
    if (out !== cur) node.nodeValue = out;
  }

  function applyAttr(el, name) {
    if (!el || el.nodeType !== 1) return;
    var val = el.getAttribute(name);
    if (val == null) return;
    var map = attrState.get(el);
    if (!map) { map = {}; attrState.set(el, map); }
    var st = map[name];
    if (st && st.lang === state.lang && val === st.out) return;
    var src = (st && val === st.out) ? st.src : val;
    if (!hasCJK(src)) return;
    var out = translateText(src, state.lang);
    map[name] = { src: src, out: out, lang: state.lang };
    if (out !== val) el.setAttribute(name, out);
  }

  function applyElement(el) {
    if (!el || el.nodeType !== 1) return;
    if (skipElement(el)) return;
    for (var i = 0; i < ATTRS.length; i++) {
      if (el.hasAttribute && el.hasAttribute(ATTRS[i])) applyAttr(el, ATTRS[i]);
    }
    var child = el.firstChild;
    while (child) {
      if (child.nodeType === 3) applyTextNode(child);
      else if (child.nodeType === 1 && !skipElement(child)) applyElement(child);
      child = child.nextSibling;
    }
  }

  function applyTree(root) {
    if (!root) return;
    if (root.nodeType === 3) { applyTextNode(root); return; }
    if (root.nodeType !== 1 && root.nodeType !== 9) return;
    if (root.nodeType === 1) {
      if (skipElement(root)) return;
      applyElementAttrsOnly(root);
    }
    var stack = root.nodeType === 1 ? [root] : Array.prototype.slice.call(root.children || []);
    while (stack.length) {
      var el = stack.pop();
      if (!el || el.nodeType !== 1 || skipElement(el)) continue;
      for (var j = 0; j < ATTRS.length; j++) {
        if (el.hasAttribute && el.hasAttribute(ATTRS[j])) applyAttr(el, ATTRS[j]);
      }
      var c = el.firstChild;
      while (c) {
        if (c.nodeType === 3) applyTextNode(c);
        else if (c.nodeType === 1) {
          if (!skipElement(c)) stack.push(c);
        }
        c = c.nextSibling;
      }
    }
  }

  function applyElementAttrsOnly(el) {
    for (var i = 0; i < ATTRS.length; i++) {
      if (el.hasAttribute && el.hasAttribute(ATTRS[i])) applyAttr(el, ATTRS[i]);
    }
  }

  function syncSwitchers(root) {
    var scope = root && root.querySelectorAll ? root : document;
    var buttons = scope.querySelectorAll ? scope.querySelectorAll('[data-lang-switch] [data-lang]') : [];
    Array.prototype.forEach.call(buttons, function (b) {
      var on = b.getAttribute('data-lang') === state.lang;
      b.classList.toggle('active', on);
      b.setAttribute('aria-pressed', on ? 'true' : 'false');
    });
  }

  function applyAll() {
    var root = document.body;
    if (root) applyTree(root);
    var title = state.titleSrc || document.title;
    state.titleSrc = title;
    var newTitle = translateText(title, state.lang);
    if (document.title !== newTitle) document.title = newTitle;
    syncSwitchers(document);
  }

  function flushPending() {
    pending = false;
    var nodes = pendingNodes.splice(0, pendingNodes.length);
    for (var i = 0; i < nodes.length; i++) {
      var n = nodes[i];
      if (n.nodeType === 3) applyTextNode(n);
      else if (n.nodeType === 1) {
        if (!skipElement(n)) applyTree(n);
        syncSwitchers(n);
      }
    }
  }

  function schedulePending() {
    if (pending) return;
    pending = true;
    if (typeof requestAnimationFrame === 'function') requestAnimationFrame(flushPending);
    else setTimeout(flushPending, 0);
  }

  function observe() {
    if (typeof MutationObserver === 'undefined') return;
    var mo = new MutationObserver(function (records) {
      if (!state.ready) return;
      for (var i = 0; i < records.length; i++) {
        var r = records[i];
        if (r.type === 'childList') {
          for (var j = 0; j < r.addedNodes.length; j++) pendingNodes.push(r.addedNodes[j]);
        } else if (r.type === 'characterData') {
          pendingNodes.push(r.target);
        } else if (r.type === 'attributes') {
          var map = attrState.get(r.target);
          var st = map && map[r.attributeName];
          var cur = r.target.getAttribute(r.attributeName);
          if (!st || !(st.lang === state.lang && cur === st.out)) applyAttr(r.target, r.attributeName);
        }
      }
      if (pendingNodes.length) schedulePending();
    });
    mo.observe(document.documentElement, {
      childList: true, subtree: true, characterData: true,
      attributes: true, attributeFilter: ATTRS
    });
  }

  function setLang(lang) {
    lang = normalizeLang(lang);
    if (lang === state.lang && state.ready) { syncSwitchers(document); return; }
    state.lang = lang;
    try { localStorage.setItem(STORE_KEY, lang); } catch (e) { /* ignore */ }
    document.documentElement.setAttribute('lang', lang === 'zh' ? 'zh-CN' : lang);
    if (lang !== 'zh' && !patterns[lang].length) patterns[lang] = buildPatterns(lang);
    applyAll();
    try { window.dispatchEvent(new CustomEvent('overdrive:lang', { detail: { lang: lang } })); } catch (e) { /* ignore */ }
  }

  function currentLang() { return state.lang; }

  function t(key, params) {
    var out = translateCore(String(key == null ? '' : key), state.lang);
    if (params) {
      if (Array.isArray(params)) out = fillPlaceholders(out, params);
      else if (typeof params === 'object') out = out.replace(/\{(\w+)\}/g, function (m, k) { return params[k] !== undefined ? params[k] : m; });
    }
    return out;
  }

  function init() {
    state.lang = storedLang();
    document.documentElement.setAttribute('lang', state.lang === 'zh' ? 'zh-CN' : state.lang);
    state.titleSrc = document.title;
    if (state.lang !== 'zh') patterns[state.lang] = buildPatterns(state.lang);
    state.ready = true;
    applyAll();
    observe();
  }

  document.addEventListener('click', function (e) {
    var btn = e.target && e.target.closest ? e.target.closest('[data-lang-switch] [data-lang]') : null;
    if (!btn) return;
    e.preventDefault();
    setLang(btn.getAttribute('data-lang'));
  });

  // 提供给平台/业务脚本（渐进增强）
  window.OVI18N = {
    get lang() { return state.lang; },
    setLang: setLang,
    currentLang: currentLang,
    t: t,
    translate: function (s) { return translateText(s, state.lang); },
    apply: applyAll,
    languages: LANGS.slice()
  };
  window.I18N = window.OVI18N;

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();
