#!/usr/bin/env node
/**
 * enhance-arch-html.mjs (v1.5.0)
 * 为 answer-me-with-html (template: doc) 生成的 HTML 一键注入：
 *   1. VS Code Dark+ C 语言语法高亮（仅当页面含 data-lang="c" 时注入）
 *   2. 淡黄悬停预览弹窗（0.75s 延迟 / 紧贴定位 / 标题栏拖动 / 窗内套娃下钻）
 *      - arch 模式（默认）：仅扫 code / pre.am-code .am-ln，适合源码精讲
 *      - review 模式：同时扫正文/列表/表格（跳过 <math>），支持中文与符号术语、考点标签与易错栏
 *   3. 自动计算并替换精确 CSP sha256 哈希白名单 + MathML 表格防折行 + <details class="self-quiz"> 自测样式
 *   4. 可选：--nav 自动注入书本式「← 上一章 / 回目录 / 下一章 →」底部翻页条（自动跳过 00- 与 99- 打印速查表）
 *   5. 可选：按 links.json 在指定 #panel-X 底部挂配套互动动画直达按钮
 */
import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';

function parseArgs(argv) {
  const args = {};
  for (let i = 2; i < argv.length; i++) {
    if (argv[i].startsWith('--') && i + 1 < argv.length) {
      args[argv[i].slice(2)] = argv[++i];
    }
  }
  return args;
}

const args = parseArgs(process.argv);
if (!args.dir) {
  console.error('用法: node enhance-arch-html.mjs --dir <输出目录> [--mode arch|review] [--symbols <symbols.json>] [--links <links.json>] [--nav] [--toc <00-目录.html>]');
  process.exit(1);
}

const mode = args.mode === 'review' ? 'review' : 'arch';
const enableNav = process.argv.includes('--nav');
const outDir = path.resolve(args.dir);
if (!fs.existsSync(outDir)) {
  console.error('目录不存在:', outDir);
  process.exit(1);
}

function readJson(p) {
  return JSON.parse(fs.readFileSync(p, 'utf8').replace(/^\uFEFF/, ''));
}

const symbolDb = args.symbols && fs.existsSync(args.symbols)
  ? readJson(args.symbols)
  : null;
const linksCfg = args.links && fs.existsSync(args.links)
  ? readJson(args.links)
  : null;

const VSC_CSS = `<style id="vsc-hl">
  pre.am-code { background: #1e1e1e !important; border: 1px solid #333333 !important; border-radius: 8px !important; }
  pre.am-code code { color: #d4d4d4 !important; }
  .vc-cmt   { color: #6a9955; font-style: italic; }
  .vc-str   { color: #ce9178; }
  .vc-num   { color: #b5cea8; }
  .vc-ctrl  { color: #c586c0; }
  .vc-kw    { color: #569cd6; }
  .vc-type  { color: #4ec9b0; }
  .vc-macro { color: #4fc1ff; }
  .vc-fn    { color: #dcdcaa; }
</style>`;

const PEEK_CSS = `<style id="fn-peek-style">
  math { font-size: 1.06em; }
  math[display="block"] { margin: 10px 0; padding: 8px 12px; border-radius: 8px; background: rgba(180,83,9,0.06); overflow-x: auto; }
  table td math, table th math { white-space: nowrap; font-size: 1.04em; }
  table td, table th { vertical-align: middle; }
  details.self-quiz { margin: 10px 0; padding: 10px 14px; border-radius: 10px; border: 1px dashed rgba(180,83,9,0.52); background: rgba(180,83,9,0.06); }
  details.self-quiz summary { cursor: pointer; font-weight: 700; color: #f59e0b; list-style-position: inside; }
  details.self-quiz[open] summary { margin-bottom: 8px; }
  .fn-peek { border-bottom: 1.5px dashed rgba(220,220,170,0.72); cursor: pointer; border-radius: 3px; transition: background 0.12s; }
  code .fn-peek:hover, pre.am-code .fn-peek:hover { background: rgba(220,220,170,0.18); }
  .fn-peek.pk-prose { border-bottom-color: rgba(180,83,9,0.58); color: inherit; }
  .fn-peek.pk-prose:hover { background: rgba(245,158,11,0.16); }
  .fn-peek.pk-tag-must { border-bottom-color: rgba(220,38,38,0.82); border-bottom-style: solid; border-bottom-width: 1.5px; }
  .fn-peek.pk-tag-high { border-bottom-color: rgba(217,119,6,0.85); }
  .fn-peek.pk-tag-trap { border-bottom-color: rgba(124,58,237,0.82); border-bottom-style: wavy; }
  #fn-peek-pop {
    position: fixed; z-index: 9999; display: none;
    width: min(560px, 92vw); max-height: 72vh; overflow: auto;
    background: #ffffe1; color: #1f2328;
    border: 1px solid #9e9b6e; border-radius: 8px;
    box-shadow: 0 10px 30px rgba(0,0,0,0.42);
    font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
    font-size: 12.2px; line-height: 1.5;
  }
  #fn-peek-pop .fp-head {
    background: #f3f0c8; border-bottom: 1px solid #d5d09c;
    padding: 6px 10px; display: flex; justify-content: space-between; align-items: center; gap: 8px;
    font-family: "PingFang SC", "Microsoft YaHei", system-ui, sans-serif;
    cursor: move; user-select: none;
  }
  #fn-peek-pop .fp-title-wrap { display: flex; align-items: center; gap: 6px; min-width: 0; flex-wrap: wrap; }
  #fn-peek-pop .fp-title { font-weight: 700; font-size: 13px; color: #7c2d12; }
  #fn-peek-pop .fp-tag {
    font-size: 10.5px; font-weight: 700; padding: 1px 6px; border-radius: 999px;
    background: #e7e2b8; color: #57534e; line-height: 1.4;
  }
  #fn-peek-pop .fp-tag.tag-must { background: #fee2e2; color: #b91c1c; border: 1px solid #fca5a5; }
  #fn-peek-pop .fp-tag.tag-high { background: #fef3c7; color: #b45309; border: 1px solid #fcd34d; }
  #fn-peek-pop .fp-tag.tag-trap { background: #ede9fe; color: #6d28d9; border: 1px solid #c4b5fd; }
  #fn-peek-pop .fp-meta { display: flex; align-items: center; gap: 6px; flex-shrink: 0; }
  #fn-peek-pop .fp-loc { font-size: 11px; color: #57534e; font-family: monospace; }
  #fn-peek-pop .fp-close { cursor: pointer; border: none; background: transparent; color: #57534e; font-size: 15px; line-height: 1; padding: 0 4px; }
  #fn-peek-pop .fp-desc { padding: 8px 10px; font-size: 12.6px; color: #2b2926; border-bottom: 1px dashed #dcd7a8; font-family: "PingFang SC", "Microsoft YaHei", system-ui, sans-serif; line-height: 1.6; }
  #fn-peek-pop .fp-trap { padding: 7px 10px; font-size: 12.2px; color: #5b21b6; background: #f8f5ff; border-bottom: 1px dashed #ddd6fe; font-family: "PingFang SC", "Microsoft YaHei", system-ui, sans-serif; line-height: 1.55; }
  #fn-peek-pop pre { margin: 0; padding: 10px 12px; overflow-x: auto; white-space: pre; background: #ffffe1; color: #1e1e1e; font-size: 12px; line-height: 1.55; }
  #fn-peek-pop .fp-foot { padding: 4px 10px; background: #f3f0c8; border-top: 1px solid #d5d09c; font-size: 11px; color: #6e6961; display: flex; justify-content: space-between; font-family: "PingFang SC", "Microsoft YaHei", system-ui, sans-serif; }
  #fn-peek-pop .fn-peek { border-bottom-color: #b45309; color: #7c2d12; font-weight: 600; }
  #fn-peek-pop .fn-peek:hover { background: rgba(180,83,9,0.12); }
</style>`;

const ANIM_CSS = `<style id="anim-btn-css">
.anim-bar { display:flex; flex-wrap:wrap; gap:8px; margin-top:12px; padding-top:10px; border-top:1px dashed rgba(245,158,11,0.45); align-items:center; }
.anim-bar .ab-lbl { font-size:12px; opacity:0.82; margin-right:2px; }
.anim-btn { display:inline-flex; align-items:center; gap:6px; padding:6px 12px; border-radius:8px; font-size:12.5px; font-weight:600; text-decoration:none !important; background:rgba(245,158,11,0.14); border:1px solid rgba(245,158,11,0.52); color:#b45309 !important; transition:all 0.15s; }
.anim-btn:hover { background:rgba(245,158,11,0.26); transform:translateY(-1px); }
</style>`;

const BOOK_NAV_CSS = `<style id="book-nav-css">
.book-nav { max-width:980px; margin:26px auto 34px; padding:14px 18px; border-radius:12px; border:1px solid rgba(180,83,9,0.35); background:rgba(180,83,9,0.06); display:flex; flex-wrap:wrap; justify-content:space-between; align-items:center; gap:10px; font-family:"PingFang SC","Microsoft YaHei",system-ui,sans-serif; }
.book-nav a { text-decoration:none; font-weight:700; font-size:13.5px; padding:7px 14px; border-radius:8px; border:1px solid rgba(180,83,9,0.45); color:#f59e0b; background:rgba(180,83,9,0.08); transition:all 0.14s; }
.book-nav a:hover { background:rgba(180,83,9,0.22); transform:translateY(-1px); }
.book-nav .bn-toc { background:rgba(185,28,28,0.12); border-color:rgba(185,28,28,0.48); color:#f87171; }
.book-nav .bn-end { font-size:13px; opacity:0.72; }
</style>`;

const tokenRe = /(?<cmt>\/\/.*|\/\*.*?\*\/)|(?<str>&quot;(?:\\.|[^&]|&amp;|&lt;|&gt;)*?&quot;)|(?<num>\b0x[0-9a-fA-F]+[uUlLfF]*\b|\b\d+(?:\.\d+)?[fFuUlL]*\b)|(?<ctrl>\b(?:if|else|for|while|do|switch|case|default|return|break|continue|goto)\b)|(?<kw>\b(?:typedef|struct|enum|union|static|const|extern|volatile|register|sizeof|NULL|true|false)\b)|(?<type>\b(?:void|int|char|short|long|float|double|unsigned|signed|uint8_t|uint16_t|uint32_t|int8_t|int16_t|int32_t|BaseType_t|EventBits_t|TickType_t|UBaseType_t|GPIO_PinState|[A-Z][a-zA-Z0-9]*_(?:HandleTypeDef|InitTypeDef|TypeDef|t))\b)|(?<macro>\b(?:pdTRUE|pdFALSE|pdPASS|pdFAIL|portMAX_DELAY|GPIO_PIN_SET|GPIO_PIN_RESET|[A-Z][A-Z0-9_]{3,})\b)|(?<fn>\b[a-zA-Z_][a-zA-Z0-9_]*(?=\s*\())/g;

function highlightC(html) {
  return html.replace(/(<pre class="am-code"><code data-lang="c">)([\s\S]*?)(<\/code><\/pre>)/g, (_, open, body, close) => {
    const inner = body.replace(/(<span class="am-ln">)([\s\S]*?)(<\/span>)/g, (__, lOpen, line, lClose) => {
      if (line.includes('class="vc-')) return lOpen + line + lClose;
      const colored = line.replace(tokenRe, (...m) => {
        const g = m[m.length - 1];
        const val = m[0];
        if (g.cmt)   return `<span class="vc-cmt">${val}</span>`;
        if (g.str)   return `<span class="vc-str">${val}</span>`;
        if (g.num)   return `<span class="vc-num">${val}</span>`;
        if (g.ctrl)  return `<span class="vc-ctrl">${val}</span>`;
        if (g.kw)    return `<span class="vc-kw">${val}</span>`;
        if (g.type)  return `<span class="vc-type">${val}</span>`;
        if (g.macro) return `<span class="vc-macro">${val}</span>`;
        if (g.fn)    return `<span class="vc-fn">${val}</span>`;
        return val;
      });
      return lOpen + colored + lClose;
    });
    return open + inner + close;
  });
}

function buildPeekJs(db, runMode) {
  return `(function(){
  var DB = ${JSON.stringify(db)};
  var MODE = ${JSON.stringify(runMode)};
  var KEYS = Object.keys(DB).sort(function(a,b){ return b.length - a.length; });
  if (!KEYS.length) return;
  function escReStr(s){ return s.replace(/[.*+?^$\{}()|[\\]\\\\]/g, '\\\\$&'); }
  function isAsciiWord(s){ return /^[A-Za-z0-9_]+$/.test(s); }
  var parts = KEYS.map(function(k){
    var e = escReStr(k);
    return isAsciiWord(k) ? ('\\\\b' + e + '\\\\b') : e;
  });
  var matchRe = new RegExp('(' + parts.join('|') + ')', 'g');
  var pop = document.createElement('div');
  pop.id = 'fn-peek-pop';
  pop.innerHTML = '<div class="fp-head"><div class="fp-title-wrap"><span class="fp-title"></span><span class="fp-tag"></span></div><div class="fp-meta"><span class="fp-loc"></span><button class="fp-close" title="关闭">×</button></div></div><div class="fp-desc"></div><div class="fp-trap"></div><pre></pre><div class="fp-foot"><span>点击弹窗内虚线词可继续下钻查看</span><span class="fp-pin"></span></div>';
  document.body.appendChild(pop);
  var titleEl = pop.querySelector('.fp-title'), tagEl = pop.querySelector('.fp-tag'), locEl = pop.querySelector('.fp-loc');
  var descEl = pop.querySelector('.fp-desc'), trapEl = pop.querySelector('.fp-trap'), preEl = pop.querySelector('pre'), pinEl = pop.querySelector('.fp-pin');
  var pinned = false, showTimer = null, hideTimer = null, pendingEl = null;

  function escHtml(s){ return String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;'); }
  function tagKind(tag){
    if (!tag) return '';
    if (/必考|核心|重点|must|core/i.test(tag)) return 'tag-must';
    if (/高频|常考|high/i.test(tag)) return 'tag-high';
    if (/易错|坑|trap|warn/i.test(tag)) return 'tag-trap';
    return '';
  }
  function makeSpan(m, extraCls){
    var info = DB[m] || {};
    var tk = tagKind(info.tag);
    var cls = 'fn-peek' + (extraCls ? ' ' + extraCls : '') + (tk ? ' pk-' + tk : '');
    return '<span class="' + cls + '" data-fn="' + escHtml(m) + '">' + escHtml(m) + '</span>';
  }
  function linkifyText(text, selfName){
    return escHtml(text).replace(matchRe, function(m){ return m === selfName ? escHtml(m) : makeSpan(m, ''); });
  }
  function isSkippedNode(n){
    var p = n.parentElement;
    while (p && p !== document.body) {
      var tn = p.tagName;
      if (p.classList && (p.classList.contains('fn-peek') || p.classList.contains('anim-bar') || p.classList.contains('fp-head'))) return true;
      if (p.id === 'fn-peek-pop') return true;
      if (tn === 'SCRIPT' || tn === 'STYLE' || tn === 'BUTTON' || tn === 'TEXTAREA' || tn === 'MATH' || tn === 'math') return true;
      if (MODE === 'review' && (tn === 'A' || tn === 'H1' || tn === 'H2' || tn === 'H3' || tn === 'H4')) return true;
      p = p.parentElement;
    }
    return false;
  }
  function decorate(root){
    var sel = MODE === 'review' ? 'code, pre.am-code .am-ln, p, li, td, th, blockquote' : 'code, pre.am-code .am-ln';
    var seen = new Set();
    root.querySelectorAll(sel).forEach(function(el){
      var inCode = el.tagName === 'CODE' || (el.classList && el.classList.contains('am-ln')) || !!el.closest('pre.am-code');
      var extraCls = (MODE === 'review' && !inCode) ? 'pk-prose' : '';
      var walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT), texts = [], n;
      while ((n = walker.nextNode())) {
        if (seen.has(n)) continue;
        if (isSkippedNode(n)) continue;
        matchRe.lastIndex = 0;
        if (matchRe.test(n.nodeValue)) { matchRe.lastIndex = 0; seen.add(n); texts.push(n); }
      }
      texts.forEach(function(tn){
        var span = document.createElement('span');
        var raw = tn.nodeValue;
        var out = '', last = 0, m;
        matchRe.lastIndex = 0;
        while ((m = matchRe.exec(raw)) !== null) {
          if (m.index > last) out += escHtml(raw.slice(last, m.index));
          out += makeSpan(m[1], extraCls);
          last = matchRe.lastIndex;
          if (m[0].length === 0) matchRe.lastIndex++;
        }
        if (last < raw.length) out += escHtml(raw.slice(last));
        span.innerHTML = out;
        tn.parentNode.replaceChild(span, tn);
      });
    });
  }
  function placePop(target){
    var r = target.getBoundingClientRect();
    var pw = pop.offsetWidth || Math.min(560, window.innerWidth * 0.92), ph = pop.offsetHeight || 220;
    var left = Math.min(Math.max(8, r.left), window.innerWidth - pw - 8);
    var below = window.innerHeight - r.bottom - 10, above = r.top - 10;
    var top = (below >= ph || below >= above) ? Math.min(r.bottom + 6, Math.max(8, window.innerHeight - ph - 8)) : Math.max(8, r.top - ph - 6);
    pop.style.left = Math.round(left) + 'px'; pop.style.top = Math.round(top) + 'px';
  }
  function show(name, target, pin){
    var item = DB[name]; if (!item) return;
    clearTimeout(hideTimer); clearTimeout(showTimer);
    if (pin) pinned = true;
    titleEl.textContent = name;
    if (item.tag) {
      tagEl.textContent = item.tag;
      tagEl.className = 'fp-tag ' + tagKind(item.tag);
      tagEl.style.display = 'inline-block';
    } else {
      tagEl.style.display = 'none';
    }
    locEl.textContent = item.loc || '';
    if (item.desc) {
      descEl.innerHTML = linkifyText(item.desc, name);
      descEl.style.display = 'block';
    } else {
      descEl.style.display = 'none';
    }
    if (item.trap) {
      trapEl.innerHTML = '<strong>易错/考法：</strong>' + linkifyText(item.trap, name);
      trapEl.style.display = 'block';
    } else {
      trapEl.style.display = 'none';
    }
    if (item.code) {
      preEl.innerHTML = linkifyText(item.code, name);
      preEl.style.display = 'block';
    } else {
      preEl.style.display = 'none';
    }
    pinEl.textContent = pinned ? '已固定 · 拖动标题栏可移动 · Esc 关闭' : '悬停 0.75s 预览 · 单击固定';
    pop.style.visibility = 'hidden'; pop.style.display = 'block';
    if (target && !pop.contains(target)) placePop(target);
    pop.style.visibility = 'visible';
  }
  function hide(){ pinned = false; pendingEl = null; clearTimeout(showTimer); clearTimeout(hideTimer); pop.style.display = 'none'; }
  decorate(document.body);
  document.addEventListener('mouseover', function(e){
    if (pop.contains(e.target)) { clearTimeout(hideTimer); return; }
    var t = e.target.closest('.fn-peek');
    if (t && !pinned) {
      clearTimeout(hideTimer);
      if (pendingEl === t && pop.style.display === 'block') return;
      clearTimeout(showTimer); pendingEl = t;
      showTimer = setTimeout(function(){ if (!pinned && pendingEl === t) show(t.getAttribute('data-fn'), t, false); }, 750);
    }
  });
  document.addEventListener('mouseout', function(e){
    if (pinned) return;
    if (e.target.closest('.fn-peek') || pop.contains(e.target)) {
      clearTimeout(showTimer); pendingEl = null; clearTimeout(hideTimer);
      hideTimer = setTimeout(function(){ if (!pinned) pop.style.display = 'none'; }, 240);
    }
  });
  document.addEventListener('click', function(e){
    var t = e.target.closest('.fn-peek');
    if (t) { e.preventDefault(); show(t.getAttribute('data-fn'), t, true); return; }
    if (pinned && !pop.contains(e.target)) hide();
  });
  pop.querySelector('.fp-close').addEventListener('click', hide);
  document.addEventListener('keydown', function(e){ if (e.key === 'Escape') hide(); });
  var dragging = false, ox = 0, oy = 0;
  pop.querySelector('.fp-head').addEventListener('mousedown', function(e){
    if (e.target.closest('.fp-close')) return;
    dragging = true; pinned = true; pinEl.textContent = '已固定 · 拖动标题栏可移动 · Esc 关闭';
    var r = pop.getBoundingClientRect(); ox = e.clientX - r.left; oy = e.clientY - r.top; e.preventDefault();
  });
  document.addEventListener('mousemove', function(e){
    if (!dragging) return;
    var nx = Math.min(Math.max(4, e.clientX - ox), window.innerWidth - Math.min(pop.offsetWidth, 80));
    var ny = Math.min(Math.max(4, e.clientY - oy), window.innerHeight - Math.min(pop.offsetHeight, 40));
    pop.style.left = Math.round(nx) + 'px'; pop.style.top = Math.round(ny) + 'px';
  });
  document.addEventListener('mouseup', function(){ dragging = false; });
})();`;
}

const files = fs.readdirSync(outDir).filter(f => /^(?!00-|99-)\d{2}.*\.html$/.test(f)).sort();
let peekJs = null, peekHash = null;
if (symbolDb) {
  peekJs = buildPeekJs(symbolDb, mode);
  peekHash = 'sha256-' + crypto.createHash('sha256').update(peekJs, 'utf8').digest('base64');
}

const tocFile = args.toc || fs.readdirSync(outDir).find(f => /^00-.*\.html$/.test(f)) || '00-全书目录与考点地图.html';
function chapterLabel(f) {
  return f.replace(/\.html$/, '').replace(/^\d{2}-/, '').replace(/-/g, ' ');
}

for (let i = 0; i < files.length; i++) {
  const f = files[i];
  const full = path.join(outDir, f);
  let html = fs.readFileSync(full, 'utf8');

  // 1. VS Code Dark+ C 语言高亮（按需注入）
  html = html.replace(/<style id="vsc-hl">[\s\S]*?<\/style>\s*/g, '');
  if (html.includes('<code data-lang="c">')) {
    html = html.replace('</head>', () => VSC_CSS + '\n</head>');
    html = highlightC(html);
  }

  // 2. 悬停预览弹窗 + CSP 哈希
  if (peekJs) {
    html = html.replace(/<style id="fn-peek-style">[\s\S]*?<\/style>\s*/g, '');
    html = html.replace(/<script id="fn-peek-script">[\s\S]*?<\/script>\s*/g, '');
    html = html.replace('</head>', () => PEEK_CSS + '\n</head>');
    html = html.replace(/(script-src\s+[^;]+);/, (m, p1) => p1.includes(peekHash) ? m : `${p1} '${peekHash}';`);
    html = html.replace('</body>', () => `<script id="fn-peek-script">${peekJs}</script>\n</body>`);
  }

  // 3. 配套互动动画直达按钮
  if (linksCfg) {
    html = html.replace(/<style id="anim-btn-css">[\s\S]*?<\/style>\s*/g, '');
    html = html.replace(/<div class="anim-bar">[\s\S]*?<\/div>\s*/g, '');
    const items = linksCfg[f];
    if (items && items.length) {
      html = html.replace('</head>', () => ANIM_CSS + '\n</head>');
      for (const it of items) {
        const barHtml = '<div class="anim-bar"><span class="ab-lbl">配套互动动画：</span>' +
          it.links.map(([label, target]) => `<a class="anim-btn" target="_blank" href="./配套动画与图解/${target}">${label} ↗</a>`).join('') +
          '</div>';
        const re = new RegExp('(<section[^>]*id="' + it.panel + '"[\\s\\S]*?)(</section>)');
        html = html.replace(re, (_, p1, p2) => p1 + barHtml + '\n' + p2);
      }
    }
  }

  // 4. 书本式底部翻页条（可选 --nav）
  if (enableNav) {
    html = html.replace(/<style id="book-nav-css">[\s\S]*?<\/style>\s*/g, '');
    html = html.replace(/<nav class="book-nav">[\s\S]*?<\/nav>\s*/g, '');
    const prevHtml = i > 0 ? `<a href="./${files[i - 1]}">← 上一章：${chapterLabel(files[i - 1])}</a>` : `<span class="bn-end">已是第一章</span>`;
    const tocHtml = `<a class="bn-toc" href="./${tocFile}">📚 回全书目录</a>`;
    const nextHtml = i < files.length - 1 ? `<a href="./${files[i + 1]}">下一章：${chapterLabel(files[i + 1])} →</a>` : `<a href="./${tocFile}">🎉 全书读完，回目录复习 →</a>`;
    const navBlock = `<nav class="book-nav">${prevHtml}${tocHtml}${nextHtml}</nav>`;
    html = html.replace('</head>', () => BOOK_NAV_CSS + '\n</head>');
    html = html.replace('</body>', () => navBlock + '\n</body>');
  }

  fs.writeFileSync(full, html, 'utf8');
  const corrupt = html.includes('class=<span');
  const hasDel = html.includes('<del');
  console.log(`${f}: OK MODE=${mode} CORRUPT=${corrupt} DEL=${hasDel}`);
}
console.log(`ENHANCE_DONE MODE=${mode} FILES=${files.length}` + (peekHash ? ` SYMBOLS=${Object.keys(symbolDb).length}` : ''));
