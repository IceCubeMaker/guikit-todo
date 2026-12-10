/* guikit web: live theme reload, tiny helpers and the motion layer (the animation tokens of ui-studio: open style, page changes,
   entrances, click ripples, toast / banner motion). Include with <script src="/guikit.js"></script> after the stylesheet link. */
(function(){
  var link = document.getElementById('gk-css') || document.querySelector('link[rel=stylesheet][href*="guikit.css"]'), stamp = null;
  async function tick(){
    try{
      var r = await fetch('/guikit/stamp', {cache:'no-store'}); if(!r.ok) return; var s = (await r.text()).trim();
      if(stamp !== null && s !== stamp && link){ link.href = link.href.split('?')[0] + '?v=' + encodeURIComponent(s); }
      stamp = s;
    }catch(e){}
  }
  tick(); setInterval(function(){ if(!document.hidden) tick(); }, 2000);
  window.gk = {
    toast: function(msg, ms){ var t = document.createElement('div'); t.className = 'gk-toast'; t.textContent = msg; document.body.appendChild(t);
      setTimeout(function(){ t.remove(); }, ms || 2600); },
    esc: function(s){ return String(s).replace(/[&<>"']/g, function(c){ return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]; }); }
  };

  /* ── motion layer: reads --gk-n-<token> / --gk-ease-* from the stylesheet on every use, so edits in ui-studio apply live ── */
  var root = document.documentElement;
  var BTN = '.gk-btn,.btn,.icon-btn,.label-btn,.small-btn', TAB = '.tab', CHIP = '.chip,.gk-chip',
      CARD = '.gk-card,.card', ROW = '.gk-row,.setting-row,.def-row,.file-row,.job-row,.answer-row',
      NOTE = '.toast,.gk-toast,.gk-banner,.banner';
  function css(k){ return getComputedStyle(root).getPropertyValue(k).trim(); }
  function n(k, d){ var v = parseFloat(css('--gk-n-' + k)); return isNaN(v) ? d : v; }
  function anim(){ var a = parseFloat(css('--gk-anim')); return isNaN(a) ? 1 : a; }
  function ms(x){ var a = anim(); return a > 0 ? x / a : 0; }
  function ease(name){ return css('--gk-ease-' + name) || 'ease-out'; }
  // Heavy motion backs off when the page struggles: motionBudget Auto samples frame times when an animation starts, Never always
  var liteUntil = 0, probing = false, probedAt = 0;
  function lite(){ var m = n('motionBudget', 0) | 0; return m === 2 || (m === 0 && performance.now() < liteUntil); }
  function probe(){
    var now = performance.now(); if(probing || now - probedAt < 2000 || n('motionBudget', 0) !== 0) return;
    probing = true; probedAt = now; var last = now, cnt = 0, sum = 0;
    (function f(t){ if(cnt++ > 0) sum += t - last; last = t;
      if(cnt < 9) requestAnimationFrame(f); else { probing = false; if(sum / 8 > 40) liteUntil = performance.now() + 4000; } })(now);
  }
  function go(el, frames, o){
    if(!el || !el.animate || anim() <= 0 || ms(o.ms) <= 0) return null;
    probe();
    if(lite()){   // fades only: no movement, glows or rings
      if(!frames.every(function(f){ return 'opacity' in f; })) return null;
      frames = frames.map(function(f){ return {opacity: f.opacity}; });
    }
    return el.animate(frames, {duration: ms(o.ms), delay: o.delay || 0, easing: o.ease || ease('out'), fill: o.fill || 'backwards'});
  }
  // `translate` and `scale` are separate CSS properties, so these never fight the transforms the page already uses (e.g. the toast's -50%)
  var OPEN = [  // openStyle: from-pose of the whole page
    function(r){ return {translate: '0 ' + r + 'px'}; }, function(){ return {}; }, function(){ return {scale: '.92'}; },
    function(r){ return {translate: (r * 2) + 'px 0'}; }, function(){ return {scale: '1 .9', transformOrigin: 'top'}; },
    function(r){ return {translate: r + 'px ' + r + 'px'}; }, function(){ return {scale: '1.1 .9'}; }, function(){ return {scale: '.8'}; },
    function(r){ return {translate: (-r) + 'px ' + r + 'px'}; }
  ];
  function open(el, factor){
    if(!n('openAnim', 1)) return;
    var from = Object.assign({opacity: 0}, OPEN[(n('openStyle', 0) | 0) % 9](n('openRise', 22) * (factor || 1)));
    var to = {opacity: 1, translate: 'none', scale: 'none'};
    go(el, [from, to], {ms: n('openMs', 420) * (factor ? 0.7 : 1), ease: ease('open')});
  }
  var PAGE = [  // pageTransition: 0 none, 1 crossfade, 2 slide sideways, 3 slide vertical, 4-7 cover, 8-11 uncover, 12-15 slide
    null, {}, {translate: '34px 0'}, {translate: '0 28px'}, {translate: '0 44px'}, {translate: '0 -44px'}, {translate: '-44px 0'}, {translate: '44px 0'},
    {scale: '.97'}, {scale: '.97'}, {scale: '.97'}, {scale: '.97'}, {translate: '-34px 0'}, {translate: '34px 0'}, {translate: '0 28px'}, {translate: '0 -28px'}
  ];
  function page(el){
    var f = PAGE[(n('pageTransition', 1) | 0) % 16];
    if(f) go(el, [Object.assign({opacity: 0}, f), {opacity: 1, translate: 'none', scale: 'none'}], {ms: n('pageMs', 160), ease: ease('out')});
  }
  var ENTER = [null,
    function(){ return {}; }, function(){ return {translate: '-16px 0'}; }, function(){ return {translate: '0 -16px'}; },
    function(){ return {translate: '-16px 0'}; }, function(){ return {scale: '.9 1'}; }, function(){ return {translate: '-16px -16px'}; }];
  var burst = 0, burstTimer = 0;
  function enter(el, style, msKey){
    style = n(style, 0) | 0; if(!style || !el.animate) return;
    var i = burst++; clearTimeout(burstTimer); burstTimer = setTimeout(function(){ burst = 0; }, 120);
    if(i >= (lite() ? 8 : 24)) return;
    var wave = style === 4 || style === 6;
    go(el, [Object.assign({opacity: 0}, ENTER[style]()), {opacity: 1, translate: 'none', scale: 'none'}],
       {ms: n(msKey, 260), delay: i * ms(n('staggerMs', 60)), ease: wave ? ease('elastic') : ease('out')});
  }
  function rgba(a){
    var h = (css('--gk-accent') || '#cba6f7').replace('#', ''); if(h.length === 3) h = h.replace(/./g, '$&$&');
    var r = parseInt(h.slice(0, 2), 16), g = parseInt(h.slice(2, 4), 16), b = parseInt(h.slice(4, 6), 16);
    return 'rgba(' + r + ',' + g + ',' + b + ',' + Math.max(0, a).toFixed(3) + ')';
  }
  function ripple(el, key){
    var k = n(key, 0) / 100; if(!k) return; var style = n('btnRippleStyle', 0) | 0, base = Math.max(n('popMs', 150), 60) * 3;
    var f;
    if(style === 1) f = [{boxShadow: 'inset 0 0 0 999px ' + rgba(k * .55)}, {boxShadow: 'inset 0 0 0 999px ' + rgba(0)}];
    else if(style === 2) f = [{boxShadow: '0 0 0 0 ' + rgba(k * .45) + ', 0 0 0 0 ' + rgba(k * .3)},
                              {boxShadow: '0 0 0 12px ' + rgba(0) + ', 0 0 0 24px ' + rgba(0)}];
    else if(style === 3) f = [{boxShadow: '0 0 0 0 ' + rgba(k * .7)}, {boxShadow: '0 0 26px 6px ' + rgba(0)}];
    else f = [{boxShadow: '0 0 0 0 ' + rgba(k * .5)}, {boxShadow: '0 0 0 14px ' + rgba(0)}];
    go(el, f, {ms: base, ease: ease('out'), fill: 'none'});
  }
  function note(el){
    var style = (n('bannerAnim', 0) | 0), bad = /\b(bad|err|error|danger)\b/.test(el.className), warn = /\b(warn|warning)\b/.test(el.className);
    var from = [null, {}, {translate: '0 -14px'}, {translate: '0 -14px'}, {translate: '0 -24px'}, {scale: '.9 1'}][style];
    if(from) go(el, [Object.assign({opacity: 0}, from), {opacity: 1, translate: 'none', scale: 'none'}],
                {ms: style === 1 || style === 5 ? n('fadeMs', 220) : n('slideMs', 300), ease: style === 3 ? ease('elastic') : style === 4 ? ease('bounce') : ease('out')});
    if(bad && n('bannerShake', 0)) go(el, [{translate: '0 0'}, {translate: '-9px 0'}, {translate: '8px 0'}, {translate: '-6px 0'}, {translate: '4px 0'}, {translate: '0 0'}],
                                      {ms: 520, ease: 'linear', fill: 'none'});
    if((bad || warn) && n('bannerPulse', 0)){
      var c = rgba(.75);
      go(el, [{boxShadow: '0 0 0 0 transparent'}, {boxShadow: '0 0 16px 2px ' + c}, {boxShadow: '0 0 0 0 transparent'}, {boxShadow: '0 0 16px 2px ' + c},
              {boxShadow: '0 0 0 0 transparent'}, {boxShadow: '0 0 16px 2px ' + c}, {boxShadow: '0 0 0 0 transparent'}], {ms: 1300, ease: 'linear', fill: 'none'});
    }
  }

  var navAt = 0, started = Date.now();
  document.addEventListener('click', function(e){
    var t = e.target.closest ? e.target : e.target.parentElement; if(!t) return;
    var b = t.closest(BTN + ',' + TAB + ',' + CHIP + ',input[type=checkbox],.switch');
    if(b) ripple(b, b.matches(TAB) ? 'tabRipple' : b.matches('input[type=checkbox],.switch') ? 'toggleRipple' : 'btnRipple');
    if(t.closest('#tabs,nav,[data-gk-nav]')) navAt = Date.now();
  }, true);

  // Entrances play once per *thing*, not once per DOM node: pages that redraw with innerHTML (live data) would otherwise
  // replay every row, card and banner animation on each update. A thing is its data-gk-key, else its link / id, else its
  // title text (digits ignored, so "3 min ago" ticking over does not count as new). Inside [data-gk-static] nothing enters.
  var seen = new Map();
  function motionKey(el){
    var k = el.getAttribute('data-gk-key') || el.getAttribute('href') || el.id;
    if(!k){ var t = el.querySelector('b, h1, h2, h3, summary, .gk-li-main > b') || el; k = (t.textContent || '').replace(/\d+/g, '#').replace(/\s+/g, ' ').trim().slice(0, 90); }
    return el.tagName + '.' + (el.className.baseVal === undefined ? el.className : '') .split(' ')[0] + ':' + k;
  }
  function first(el){
    if(el.__gkIn) return false; el.__gkIn = 1;
    if(el.closest('[data-gk-static]')) return false;
    var k = motionKey(el), was = seen.has(k); seen.set(k, Date.now());
    if(seen.size > 3000){ var cut = Date.now() - 600000; seen.forEach(function(v, key){ if(v < cut) seen.delete(key); }); }
    return !was;
  }
  function sweep(node){
    if(node.nodeType !== 1) return;
    var rows = node.matches && node.matches(ROW) ? [node] : [];
    var cards = node.matches && node.matches(CARD) ? [node] : [];
    if(node.querySelectorAll){ rows = rows.concat([].slice.call(node.querySelectorAll(ROW))); cards = cards.concat([].slice.call(node.querySelectorAll(CARD))); }
    rows.forEach(function(r){ if(first(r)) enter(r, 'rowEnter', 'rowEnterMs'); });
    cards.forEach(function(c){ if(first(c)) enter(c, 'cardEnter', 'cardEnterMs'); });
    var notes = node.matches && node.matches(NOTE) ? [node] : [];
    if(node.querySelectorAll) notes = notes.concat([].slice.call(node.querySelectorAll(NOTE)));
    notes.forEach(function(x){ attrWatch(x); if(!x.classList.contains('hidden') && first(x)) note(x); });
  }
  window.gk.motionKey = motionKey;
  var queue = [], queued = false;
  function flush(){ queued = false; var batch = queue.splice(0, 60); queue.length = 0; batch.forEach(sweep); }
  function attrWatch(el){   // a toast / banner / modal that is shown by taking the `hidden` class off
    if(el.__gkW) return; el.__gkW = 1;
    new MutationObserver(function(muts){
      muts.forEach(function(m){
        var was = (m.oldValue || '').split(/\s+/).indexOf('hidden') >= 0, now = el.classList.contains('hidden');
        if(was && !now){
          if(el.matches(NOTE)) note(el);
          if(el.classList.contains('modal')) open(el.querySelector('.modal-card') || el, 1);
        }
      });
    }).observe(el, {attributes: true, attributeFilter: ['class'], attributeOldValue: true});
  }
  function watch(){
    var view = document.getElementById('view');
    [].slice.call(document.querySelectorAll(NOTE + ',.modal')).forEach(attrWatch);
    new MutationObserver(function(muts){      // new rows / cards / toasts: handled once per frame, at most 60 nodes
      muts.forEach(function(m){ m.addedNodes.forEach(function(nd){ if(nd.nodeType === 1) queue.push(nd); }); });
      if(queue.length && !queued){ queued = true; requestAnimationFrame(flush); }
    }).observe(document.body, {childList: true, subtree: true});
    if(view) new MutationObserver(function(){ if(Date.now() - navAt < 500 && Date.now() - started > 800) page(view); })
      .observe(view, {childList: true});
    sweep(document.body);
    var wrap = document.querySelector('.wrap') || document.body;
    open(wrap, 0);
  }
  if(document.readyState === 'loading') document.addEventListener('DOMContentLoaded', watch); else watch();
})();

/* ── twins of GTK kit widgets: gk.md, gk.picker, gk.graph, gk.diffstat, gk.avatar, gk.status (README rule 12) ── */
(function(){
  var gk = window.gk, esc = gk.esc;
  var AV = ['accent', 'accent2', 'ok', 'warn', 'info', 'peach', 'teal', 'link'];
  gk.avatar = function(text, role, cls){ text = String(text || '?'); var r = role || AV[[].reduce.call(text, function(a, c){ return a + c.charCodeAt(0); }, 0) % AV.length];
    return '<span class="gk-avatar r-' + r + (cls ? ' ' + cls : '') + '">' + esc(text.trim().charAt(0).toUpperCase() || '?') + '</span>'; };
  gk.status = function(state){ return '<span class="gk-status ' + esc(state || 'idle') + '"></span>'; };
  gk.diffstat = function(a, d, blocks){ a = +a || 0; d = +d || 0; blocks = blocks || 5; var t = a + d, na = t ? Math.round(blocks * a / t) : 0, nd = t ? Math.min(blocks - na, Math.round(blocks * d / t)) : 0, s = '';
    if(t && a && !na) na = 1; for(var i = 0; i < blocks; i++) s += '<s class="' + (i < na ? 'a' : i < na + nd ? 'd' : '') + '"></s>';
    return '<span class="gk-diffstat"><b class="a">+' + a + '</b><b class="d">−' + d + '</b><i>' + s + '</i></span>'; };

  /* markdown -> safe HTML (everything escaped first; links only http(s)) */
  function inline(t){
    var codes = [];
    t = t.replace(/`([^`\n]+)`/g, function(_, c){ codes.push(c); return '\u0000' + (codes.length - 1) + '\u0000'; });
    t = esc(t)
      .replace(/\[([^\]\n]+)\]\((https?:\/\/[^\s)]+)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>')
      .replace(/(^|[\s(])(https?:\/\/[^\s<)]+)/g, '$1<a href="$2" target="_blank" rel="noopener">$2</a>')
      .replace(/\*\*([^*\n]+)\*\*/g, '<b>$1</b>').replace(/__([^_\n]+)__/g, '<b>$1</b>')
      .replace(/(^|[^*\w])\*([^*\s][^*\n]*?)\*(?!\w)/g, '$1<i>$2</i>').replace(/~~([^~\n]+)~~/g, '<s>$1</s>');
    return t.replace(/\u0000(\d+)\u0000/g, function(_, i){ return '<code>' + esc(codes[+i]) + '</code>'; });
  }
  gk.md = function(src){
    var lines = String(src || '').replace(/\r\n?/g, '\n').split('\n'), out = [], i = 0, para = [];
    function flush(){ if(para.length){ out.push('<p>' + para.map(inline).join('<br>') + '</p>'); para = []; } }
    while(i < lines.length){
      var l = lines[i], m;
      if((m = l.match(/^\s*(```|~~~)\s*([\w+-]*)/))){ flush(); var fence = m[1], code = []; i++;
        while(i < lines.length && lines[i].trim().indexOf(fence) !== 0){ code.push(lines[i]); i++; } i++;
        out.push('<pre><button type="button" data-gk-copy>Copy</button><code>' + esc(code.join('\n')) + '</code></pre>'); continue; }
      if(!l.trim()){ flush(); i++; continue; }
      if((m = l.match(/^(#{1,4})\s+(.*)$/))){ flush(); out.push('<h' + m[1].length + '>' + inline(m[2]) + '</h' + m[1].length + '>'); i++; continue; }
      if(/^\s*([-*_])(?:\s*\1){2,}\s*$/.test(l)){ flush(); out.push('<hr>'); i++; continue; }
      if(/^\s*>/.test(l)){ flush(); var q = []; while(i < lines.length && /^\s*>/.test(lines[i])){ q.push(lines[i].replace(/^\s*>\s?/, '')); i++; } out.push('<blockquote>' + gk.md(q.join('\n')).replace(/^<div class="gk-md">|<\/div>$/g, '') + '</blockquote>'); continue; }
      if(/^\s*\|.*\|\s*$/.test(l) && i + 1 < lines.length && /^\s*\|?\s*:?-{2,}/.test(lines[i + 1])){ flush();
        var row = function(s){ return s.trim().replace(/^\||\|$/g, '').split('|').map(function(c){ return inline(c.trim()); }); };
        var h = row(l), body = []; i += 2; while(i < lines.length && /^\s*\|.*\|\s*$/.test(lines[i])){ body.push(row(lines[i])); i++; }
        out.push('<table><tr>' + h.map(function(c){ return '<th>' + c + '</th>'; }).join('') + '</tr>' + body.map(function(r){ return '<tr>' + r.map(function(c){ return '<td>' + c + '</td>'; }).join('') + '</tr>'; }).join('') + '</table>'); continue; }
      if((m = l.match(/^(\s*)([-*+]|\d+[.)])\s+(.*)$/))){ flush(); var ordered = /\d/.test(m[2]), items = [];
        while(i < lines.length && (m = lines[i].match(/^(\s*)([-*+]|\d+[.)])\s+(.*)$/))){ var it = m[3]; i++;
          while(i < lines.length && /^\s{2,}\S/.test(lines[i]) && !/^\s*([-*+]|\d+[.)])\s+/.test(lines[i])){ it += ' ' + lines[i].trim(); i++; }
          items.push('<li>' + inline(it.replace(/^\[( |x)\]\s*/i, function(_, x){ return x.trim() ? '☑ ' : '☐ '; })) + '</li>'); }
        out.push((ordered ? '<ol>' : '<ul>') + items.join('') + (ordered ? '</ol>' : '</ul>')); continue; }
      para.push(l); i++;
    }
    flush();
    return '<div class="gk-md">' + out.join('') + '</div>';
  };
  gk.copy = function(text){ return navigator.clipboard ? navigator.clipboard.writeText(text).then(function(){ gk.toast('Copied'); }, function(){ gk.toast('Could not copy'); }) : null; };
  document.addEventListener('click', function(e){ var b = e.target.closest && e.target.closest('[data-gk-copy]'); if(!b) return;
    var c = b.parentElement.querySelector('code'); if(c) gk.copy(c.textContent); });

  /* searchable choice sheet: gk.picker({title, items:[{value,label,sub,badge,badgeKind,group}], value, placeholder, onPick}) */
  gk.picker = function(o){
    var wrap = document.createElement('div'); wrap.className = 'gk-sheet-wrap';
    wrap.innerHTML = '<div class="gk-sheet gk-pick" role="dialog" aria-label="' + esc(o.title || 'Choose') + '"><div class="gk-pick-head">' + (o.title ? '<div class="gk-sheet-title">' + esc(o.title) + '</div>' : '') +
      '<label class="gk-search">' + (gk.icon ? gk.icon('search') : '<span>⌕</span>') + '<input placeholder="' + esc(o.placeholder || 'Search') + '" autocomplete="off" autocapitalize="off" enterkeyhint="go"><button type="button" aria-label="Clear">✕</button></label></div><div class="gk-pick-list" role="listbox"></div></div>';
    document.body.appendChild(wrap);
    var input = wrap.querySelector('input'), list = wrap.querySelector('.gk-pick-list'), shown = [];
    function close(){ wrap.remove(); document.removeEventListener('keydown', key); }
    function draw(){
      var words = input.value.toLowerCase().split(/\s+/).filter(Boolean), g = null, h = '', n = 0; shown = [];
      (o.items || []).forEach(function(it){
        var hay = (it.label + ' ' + (it.sub || '') + ' ' + (it.group || '')).toLowerCase();
        if(!words.every(function(w){ return hay.indexOf(w) >= 0; }) || n >= 400) return;
        if(it.group && it.group !== g){ g = it.group; h += '<div class="gk-group-title">' + esc(g) + '</div>'; }
        shown.push(it); n++;
        h += '<button class="gk-menu-item" role="option" data-i="' + (shown.length - 1) + '" aria-selected="' + (it.value === o.value) + '"><span>' + (it.value === o.value ? '✓' : '') + '</span><div>' + esc(it.label) +
          (it.sub ? '<small>' + esc(it.sub) + '</small>' : '') + '</div>' + (it.badge ? '<span class="gk-chip ' + esc(it.badgeKind || '') + '">' + esc(it.badge) + '</span>' : '') + '</button>';
      });
      list.innerHTML = h || '<div class="gk-empty"><span>⌕</span><b>No match</b></div>';
    }
    function pick(it){ close(); if(o.onPick) o.onPick(it.value, it); }
    function key(e){ if(e.key === 'Escape') close(); if(e.key === 'Enter' && shown[0] && document.activeElement === input){ e.preventDefault(); pick(shown[0]); } }
    list.onclick = function(e){ var b = e.target.closest('[data-i]'); if(b) pick(shown[+b.dataset.i]); };
    wrap.onclick = function(e){ if(e.target === wrap) close(); };
    wrap.querySelector('.gk-search button').onclick = function(){ input.value = ''; draw(); input.focus(); };
    input.oninput = draw; document.addEventListener('keydown', key);
    draw();
    var sel = list.querySelector('[aria-selected="true"]'); if(sel) sel.scrollIntoView({block: 'center'});
    if(!('ontouchstart' in window) || (o.items || []).length > 12) setTimeout(function(){ input.focus({preventScroll: true}); }, 60);
    return close;
  };
  /* the button that shows a picker's value: gk.pickerButton(label, sub) -> HTML */
  gk.pickerButton = function(label, sub, attrs){ return '<button type="button" class="gk-picker" ' + (attrs || '') + '><span><b>' + esc(label || '—') + '</b>' + (sub ? '<small>' + esc(sub) + '</small>' : '') + '</span></button>'; };

  /* node graph in columns: gk.graph(el, {cols:[title], nodes:[{id,label,sub,col,cls,state,href}], edges:[{from,to,cls}], onPick}) */
  gk.graph = function(el, g){
    var cols = g.cols || [], byId = {};
    el.className = 'gk-graph'; el.style.setProperty('--cols', cols.length);
    el.innerHTML = '<svg aria-hidden="true"></svg>' + cols.map(function(c, ci){ return '<div class="col"><small>' + esc(c) + '</small>' +
      g.nodes.filter(function(n){ return n.col === ci; }).map(function(n){ return '<button class="gk-gnode ' + esc(n.cls || '') + '" data-id="' + esc(n.id) + '">' +
        (n.state ? gk.status(n.state) : '') + '<b>' + esc(n.label) + '</b>' + (n.sub ? '<small>' + esc(n.sub) + '</small>' : '') + '</button>'; }).join('') + '</div>'; }).join('');
    el.querySelectorAll('.gk-gnode').forEach(function(b){ byId[b.dataset.id] = b; });
    var svg = el.querySelector('svg'), focus = null;
    function draw(){
      var box = el.getBoundingClientRect(), h = '';
      (g.edges || []).forEach(function(e, i){
        var a = byId[e.from], b = byId[e.to]; if(!a || !b) return;
        var ra = a.getBoundingClientRect(), rb = b.getBoundingClientRect(), L = box.left, T = box.top;
        var y1 = ra.top + ra.height / 2 - T, y2 = rb.top + rb.height / 2 - T, x1, x2, c1, c2;
        if(Math.abs(rb.left - ra.left) < 4){ x1 = ra.right - L; x2 = rb.right - L; c1 = x1 + 26; c2 = x2 + 26; }          // same column: a loop on the right
        else if(rb.left > ra.left){ x1 = ra.right - L; x2 = rb.left - L; c1 = x1 + (x2 - x1) / 2; c2 = x2 - (x2 - x1) / 2; } // forward
        else { x1 = ra.left - L; x2 = rb.right - L; c1 = x1 - (x1 - x2) / 2; c2 = x2 + (x1 - x2) / 2; }                     // backward
        var on = focus && (e.from === focus || e.to === focus);
        h += '<path class="' + esc(e.cls || '') + (on ? ' on' : '') + '" d="M' + x1 + ',' + y1 + ' C' + c1 + ',' + y1 + ' ' + c2 + ',' + y2 + ' ' + x2 + ',' + y2 + '"/>';
      });
      svg.innerHTML = h;
    }
    function setFocus(id){
      focus = focus === id ? null : id; el.classList.toggle('focus', !!focus);
      var near = {}; (g.edges || []).forEach(function(e){ if(e.from === focus) near[e.to] = 1; if(e.to === focus) near[e.from] = 1; });
      Object.keys(byId).forEach(function(k){ byId[k].classList.toggle('on', k === focus); byId[k].classList.toggle('near', !!near[k]); });
      draw();
    }
    el.onclick = function(e){ var b = e.target.closest('.gk-gnode'); if(!b) return; var id = b.dataset.id;
      if(focus === id){ if(g.onPick) return g.onPick(id); var nd = g.nodes.filter(function(n){ return String(n.id) === id; })[0]; if(nd && nd.href){ location.href = nd.href; return; } } setFocus(id); };
    requestAnimationFrame(draw);
    // one observer per element: a graph redrawn with live data would otherwise stack one more on every call
    if(el.__gkRO) el.__gkRO.disconnect();
    if(window.ResizeObserver){ el.__gkRO = new ResizeObserver(function(){ draw(); }); el.__gkRO.observe(el); }
    return { redraw: draw, focus: setFocus };
  };
})();

/* line icons: gk.icon(name, cls?) -> inline SVG (24 grid, stroke = text colour). Names follow the symbolic icons GTK uses. */
(function(){
  var P = {
    list: '<path d="M8 6h12M8 12h12M8 18h12"/><path d="M4 6h.01M4 12h.01M4 18h.01"/>',
    add: '<path d="M12 5v14M5 12h14"/>',
    check: '<path d="M20 6 9 17l-5-5"/>',
    agents: '<circle cx="6" cy="6" r="2.5"/><circle cx="18" cy="6" r="2.5"/><circle cx="12" cy="18" r="2.5"/><path d="M7.5 8.2 10.8 15.8M16.5 8.2 13.2 15.8M8.5 6h7"/>',
    chart: '<path d="M5 20V11M12 20V4M19 20v-6M3 20h18"/>',
    back: '<path d="M15 18l-6-6 6-6"/>',
    forward: '<path d="M9 18l6-6-6-6"/>',
    search: '<circle cx="11" cy="11" r="7"/><path d="M20 20l-3.6-3.6"/>',
    stop: '<rect x="6" y="6" width="12" height="12" rx="2"/>',
    play: '<path d="M7 5l12 7-12 7z"/>',
    bolt: '<path d="M13 3 4 14h7l-1 7 9-11h-7z"/>',
    folder: '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
    terminal: '<path d="M5 7l5 5-5 5M12 18h7"/>',
    chat: '<path d="M21 12a8 8 0 0 1-11.6 7.1L4 20l1.1-4.4A8 8 0 1 1 21 12z"/>',
    close: '<path d="M6 6l12 12M18 6 6 18"/>',
    edit: '<path d="M4 20h4L19 9l-4-4L4 16z"/><path d="M13.5 6.5l4 4"/>',
    undo: '<path d="M9 14 4 9l5-5"/><path d="M4 9h10a6 6 0 0 1 0 12h-3"/>',
    clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    alert: '<path d="M12 3 2 20h20z"/><path d="M12 10v4M12 17h.01"/>',
    apps: '<rect x="4" y="4" width="6" height="6" rx="1.5"/><rect x="14" y="4" width="6" height="6" rx="1.5"/><rect x="4" y="14" width="6" height="6" rx="1.5"/><rect x="14" y="14" width="6" height="6" rx="1.5"/>',
    mail: '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="m3 7 9 6 9-6"/>',
    calendar: '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4M16 3v4"/>',
    note: '<path d="M5 3h10l4 4v14H5z"/><path d="M15 3v4h4M8 12h8M8 16h5"/>',
    doc: '<path d="M6 3h8l5 5v13H6z"/><path d="M14 3v5h5M9 13h7M9 17h7M9 9h2"/>',
    image: '<rect x="3" y="4" width="18" height="16" rx="2"/><circle cx="9" cy="10" r="2"/><path d="m21 16-5-5-9 9"/>',
    cpu: '<rect x="6" y="6" width="12" height="12" rx="2"/><path d="M10 10h4v4h-4zM9 3v3M15 3v3M9 18v3M15 18v3M3 9h3M3 15h3M18 9h3M18 15h3"/>'
  };
  window.gk.icon = function(name, cls){ return '<svg class="gk-icon' + (cls ? ' ' + cls : '') + '" viewBox="0 0 24 24" aria-hidden="true">' + (P[name] || P.list) + '</svg>'; };
  window.gk.icons = Object.keys(P);
})();

/* gk.calgrid(el, o): a month as a 7-column grid (Monday first), twin of kit.calgrid.
   o = { month: 'YYYY-MM', today: 'YYYY-MM-DD', selected: 'YYYY-MM-DD', marks: { 'YYYY-MM-DD': [{ label, role }] }, onPick(date) }
   role is a palette role (accent, teal, peach, ok, ...). Each day shows up to 3 marks (dots on narrow screens). */
(function(){
  var esc = window.gk.esc;
  function iso(d){ return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0'); }
  window.gk.calgrid = function(el, o){
    var p = String(o.month).split('-'), first = new Date(+p[0], +p[1] - 1, 1), start = new Date(first);
    start.setDate(1 - ((first.getDay() + 6) % 7));
    var names = [], h = '';
    for(var i = 0; i < 7; i++){ var w = new Date(2024, 0, 1 + i); names.push(w.toLocaleDateString(undefined, { weekday: 'short' })); }
    h += names.map(function(n){ return '<span class="wd">' + esc(n) + '</span>'; }).join('');
    for(var k = 0; k < 42; k++){
      var d = new Date(start); d.setDate(start.getDate() + k);
      if(k === 35 && d.getMonth() !== first.getMonth()) break;
      var key = iso(d), marks = (o.marks && o.marks[key]) || [];
      h += '<button type="button" data-day="' + key + '" class="' + (d.getMonth() !== first.getMonth() ? 'out ' : '') + (key === o.today ? 'today' : '') + '" aria-selected="' + (key === o.selected) + '">' +
        '<b>' + d.getDate() + '</b>' + marks.slice(0, 3).map(function(m){ return '<i class="r-' + esc(m.role || 'accent') + '">' + esc(m.label || '') + '</i>'; }).join('') +
        (marks.length > 3 ? '<small>+' + (marks.length - 3) + '</small>' : '') + '</button>';
    }
    el.classList.add('gk-calgrid'); el.innerHTML = h;
    el.onclick = function(e){ var b = e.target.closest('[data-day]'); if(b && o.onPick) o.onPick(b.dataset.day); };
  };
})();

/* gk.imagegrid(el, o): photos as a justified-ish square grid, twin of kit.imagegrid.
   o = { items: [{ src, thumb?, key, label?, badge?, selected? }], onOpen(i), onSelect?(i) (long-press / ctrl+click) } */
(function(){
  var esc = window.gk.esc;
  window.gk.imagegrid = function(el, o){
    var items = o.items || [];
    el.classList.add('gk-imagegrid');
    el.innerHTML = items.map(function(it, i){
      return '<button type="button" data-i="' + i + '" data-gk-key="img-' + esc(it.key || i) + '"' + (it.selected ? ' aria-pressed="true"' : '') + ' aria-label="' + esc(it.label || 'Photo') + '">' +
        '<img loading="lazy" decoding="async" alt="" src="' + esc(it.thumb || it.src) + '">' + (it.badge ? '<span class="gk-imagegrid-badge">' + esc(it.badge) + '</span>' : '') + '</button>';
    }).join('');
    var timer = null, longed = false;
    el.onpointerdown = function(e){ var b = e.target.closest('[data-i]'); if(!b || !o.onSelect) return; longed = false; timer = setTimeout(function(){ longed = true; o.onSelect(+b.dataset.i); }, 480); };
    el.onpointerup = el.onpointerleave = function(){ clearTimeout(timer); };
    el.onclick = function(e){ var b = e.target.closest('[data-i]'); if(!b) return; if(longed){ longed = false; return; }
      if((e.ctrlKey || e.metaKey) && o.onSelect) o.onSelect(+b.dataset.i); else if(o.onOpen) o.onOpen(+b.dataset.i); };
  };
  /* gk.lightbox(items, i, o): one photo at a time over everything; swipe / arrow keys, Esc closes.
     o = { actions: [{ label, icon?, kind?, run(i, close) }], caption(i) -> text } */
  window.gk.lightbox = function(items, i, o){
    o = o || {};
    var wrap = document.createElement('div'); wrap.className = 'gk-lightbox'; wrap.setAttribute('role', 'dialog');
    document.body.appendChild(wrap);
    function close(){ wrap.remove(); document.removeEventListener('keydown', key); }
    function draw(){
      var it = items[i] || {};
      wrap.innerHTML = '<img alt="" src="' + esc(it.src) + '"><div class="gk-lightbox-bar"><button type="button" class="gk-btn ghost icon" data-x="close" aria-label="Close">' + (gk.icon ? gk.icon('close') : '✕') + '</button>' +
        '<small class="gk-grow">' + esc(o.caption ? o.caption(i) : (i + 1) + ' / ' + items.length) + '</small>' +
        (o.actions || []).map(function(a, k){ return '<button type="button" class="gk-btn sm ' + esc(a.kind || 'tonal') + '" data-a="' + k + '">' + (a.icon && gk.icon ? gk.icon(a.icon) + ' ' : '') + esc(a.label) + '</button>'; }).join('') + '</div>' +
        (i > 0 ? '<button type="button" class="gk-lightbox-nav prev" data-x="prev" aria-label="Previous">' + (gk.icon ? gk.icon('back') : '‹') + '</button>' : '') +
        (i < items.length - 1 ? '<button type="button" class="gk-lightbox-nav next" data-x="next" aria-label="Next">' + (gk.icon ? gk.icon('forward') : '›') + '</button>' : '');
    }
    function go(d){ var n = i + d; if(n >= 0 && n < items.length){ i = n; draw(); } }
    function key(e){ if(e.key === 'Escape') close(); else if(e.key === 'ArrowLeft') go(-1); else if(e.key === 'ArrowRight') go(1); }
    wrap.onclick = function(e){ var b = e.target.closest('[data-x],[data-a]'); if(!b){ if(e.target === wrap) close(); return; }
      if(b.dataset.x === 'close') close(); else if(b.dataset.x === 'prev') go(-1); else if(b.dataset.x === 'next') go(1);
      else { var a = o.actions[+b.dataset.a]; if(a && a.run) a.run(i, close, draw); } };
    var x0 = null;
    wrap.ontouchstart = function(e){ x0 = e.touches[0].clientX; };
    wrap.ontouchend = function(e){ if(x0 === null) return; var dx = e.changedTouches[0].clientX - x0; x0 = null; if(Math.abs(dx) > 50) go(dx < 0 ? 1 : -1); };
    document.addEventListener('keydown', key); draw();
    return { close: close, redraw: draw };
  };
})();

