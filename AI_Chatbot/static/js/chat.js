(function () {
  'use strict';
  var $ = function (s, r) { return (r || document).querySelector(s); };
  var shell = $('#shell'), thread = $('#thread'), scroller = $('#scroller'), input = $('#input');
  var state = { convs: [], current: null, busy: false, controller: null, search: '', archived: false, mock: false };

  var ICON = {
    copy: '<path d="M9 9h10v10H9zM5 15V5h10" />', retry: '<path d="M3 12a9 9 0 1 0 3-6.7M3 4v5h5"/>',
    up: '<path d="M7 11v9H4v-9zM7 11l4-8a2 2 0 0 1 2 2v4h6a2 2 0 0 1 2 2l-1 6a2 2 0 0 1-2 2H7"/>',
    down: '<path d="M17 13V4h3v9zM17 13l-4 8a2 2 0 0 1-2-2v-4H5a2 2 0 0 1-2-2l1-6a2 2 0 0 1 2-2h11"/>',
    pin: '<path d="M12 17v5M9 3h6l-1 6 3 3H7l3-3z"/>', edit: '<path d="M4 20h4L19 9l-4-4L4 16zM14 6l4 4"/>',
    archive: '<path d="M3 4h18v4H3zM5 8v12h14V8M10 12h4"/>', trash: '<path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13"/>',
    check: '<path d="M5 12l5 5 9-10"/>'
  };
  function icon(name, size) {
    return '<svg viewBox="0 0 24 24" width="' + (size || 15) + '" height="' + (size || 15) + '" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">' + ICON[name] + '</svg>';
  }
  function csrf() { var m = document.cookie.match(/csrftoken=([^;]+)/); return m ? m[1] : ''; }
  function esc(s) { return s.replace(/[&<>"']/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]; }); }

  function api(path, opts) {
    opts = opts || {};
    var headers = { 'X-CSRFToken': csrf() };
    if (opts.body) headers['Content-Type'] = 'application/json';
    return fetch(path, { method: opts.method || 'GET', headers: headers, credentials: 'same-origin',
      body: opts.body ? JSON.stringify(opts.body) : undefined, signal: opts.signal }).then(function (r) {
      if (r.status === 204) return null;
      return r.json().catch(function () { return {}; }).then(function (d) {
        if (!r.ok) { var e = new Error((d.error && d.error.message) || ('Request failed (' + r.status + ')')); e.status = r.status; e.data = d; throw e; }
        return d;
      });
    });
  }

  /* ---------- safe markdown ---------- */
  if (window.DOMPurify) {
    DOMPurify.addHook('afterSanitizeAttributes', function (n) {
      if (n.tagName === 'A') { n.setAttribute('target', '_blank'); n.setAttribute('rel', 'noopener noreferrer nofollow'); }
    });
  }
  function renderMd(text) {
    if (!(window.marked && window.DOMPurify)) return '<p>' + esc(text).replace(/\n/g, '<br>') + '</p>';
    return DOMPurify.sanitize(marked.parse(text, { gfm: true, breaks: true }),
      { FORBID_TAGS: ['style', 'form', 'input', 'textarea', 'button', 'iframe'], FORBID_ATTR: ['style'] });
  }
  function decorate(el) {
    el.querySelectorAll('table').forEach(function (t) {
      if (t.parentNode.classList.contains('tbl')) return;
      var w = document.createElement('div'); w.className = 'tbl'; t.parentNode.insertBefore(w, t); w.appendChild(t);
    });
    el.querySelectorAll('pre').forEach(function (pre) {
      if (pre.dataset.done) return; pre.dataset.done = 1;
      var code = pre.querySelector('code');
      if (code && window.hljs) { try { hljs.highlightElement(code); } catch (e) {} }
      var lang = code ? ((code.className.match(/language-([\w+-]+)/) || [])[1] || 'code') : 'code';
      var bar = document.createElement('div'); bar.className = 'code-bar';
      bar.innerHTML = '<span>' + esc(lang) + '</span><button type="button" class="code-copy">' + icon('copy', 13) + ' Copy</button>';
      pre.insertBefore(bar, pre.firstChild);
    });
  }
  document.addEventListener('click', function (e) {
    var b = e.target.closest('.code-copy');
    if (!b) return;
    var code = b.closest('pre').querySelector('code');
    copyText(code ? code.innerText : '', b);
  });
  function copyText(text, btn) {
    var done = function () { nxToast('Copied to clipboard'); };
    if (navigator.clipboard) navigator.clipboard.writeText(text).then(done, function () { nxToast('Copy failed', 'err'); });
    else { var t = document.createElement('textarea'); t.value = text; document.body.appendChild(t); t.select(); try { document.execCommand('copy'); done(); } catch (x) { nxToast('Copy failed', 'err'); } t.remove(); }
  }

  /* ---------- dialog ---------- */
  function ask(o) {
    var d = $('#dlg'), inp = $('#dlgInput');
    $('#dlgTitle').textContent = o.title; $('#dlgText').textContent = o.text || '';
    inp.hidden = !o.input; inp.value = o.value || ''; $('#dlgOk').textContent = o.ok || 'OK';
    $('#dlgOk').classList.toggle('danger', !!o.danger);
    return new Promise(function (resolve) {
      d.addEventListener('close', function h() { d.removeEventListener('close', h); resolve(d.returnValue === 'ok' ? (o.input ? inp.value.trim() : true) : null); });
      d.showModal(); if (o.input) { inp.focus(); inp.select(); }
    });
  }

  /* ---------- sidebar ---------- */
  function loadConvs() {
    var q = '/api/conversations/?archived=' + state.archived + (state.search ? '&q=' + encodeURIComponent(state.search) : '');
    return api(q).then(function (d) { state.convs = d.results; renderSidebar(); }).catch(function (e) { nxToast(e.message, 'err'); });
  }
  function convItem(c) {
    var a = document.createElement('div');
    a.className = 'conv' + (state.current && state.current.id === c.id ? ' active' : '');
    var t = document.createElement('button'); t.className = 'conv-title-btn'; t.type = 'button';
    t.textContent = (c.is_pinned ? '📌 ' : '') + c.title; t.title = c.title;
    t.onclick = function () { openConv(c.id, true); closeDrawer(); };
    var acts = document.createElement('span'); acts.className = 'conv-actions';
    [['pin', c.is_pinned ? 'Unpin' : 'Pin'], ['edit', 'Rename'], ['archive', c.is_archived ? 'Unarchive' : 'Archive'], ['trash', 'Delete']].forEach(function (x) {
      var b = document.createElement('button'); b.type = 'button'; b.className = 'icon-btn tiny'; b.title = x[1]; b.setAttribute('aria-label', x[1] + ' conversation');
      b.innerHTML = icon(x[0], 14); b.onclick = function (ev) { ev.stopPropagation(); convAction(x[0], c); }; acts.appendChild(b);
    });
    a.appendChild(t); a.appendChild(acts); return a;
  }
  function renderSidebar() {
    var list = $('#convList'); list.innerHTML = '';
    if (!state.convs.length) { list.innerHTML = '<p class="muted pad">' + (state.search ? 'No matches.' : 'No conversations yet.') + '</p>'; return; }
    var pinned = state.convs.filter(function (c) { return c.is_pinned; }), rest = state.convs.filter(function (c) { return !c.is_pinned; });
    function group(label, items) {
      if (!items.length) return; var h = document.createElement('div'); h.className = 'group'; h.textContent = label; list.appendChild(h);
      items.forEach(function (c) { list.appendChild(convItem(c)); });
    }
    group('Pinned', pinned); group(state.archived ? 'Archived' : 'Recent', rest);
  }
  function convAction(kind, c) {
    var patch = function (body) { return api('/api/conversations/' + c.id + '/', { method: 'PATCH', body: body }).then(function (u) { if (state.current && state.current.id === c.id) { state.current = Object.assign(state.current, u); setTitle(); } return loadConvs(); }).catch(function (e) { nxToast(e.message, 'err'); }); };
    if (kind === 'pin') return patch({ is_pinned: !c.is_pinned });
    if (kind === 'archive') return patch({ is_archived: !c.is_archived }).then(function () { if (state.current && state.current.id === c.id && !state.archived) newChat(); });
    if (kind === 'edit') return ask({ title: 'Rename conversation', input: true, value: c.title, ok: 'Save' }).then(function (v) { if (v) patch({ title: v }); });
    if (kind === 'trash') return ask({ title: 'Delete conversation?', text: 'This permanently deletes the conversation and its messages.', ok: 'Delete', danger: true }).then(function (ok) {
      if (!ok) return;
      api('/api/conversations/' + c.id + '/', { method: 'DELETE' }).then(function () { if (state.current && state.current.id === c.id) newChat(); loadConvs(); nxToast('Conversation deleted'); }).catch(function (e) { nxToast(e.message, 'err'); });
    });
  }

  /* ---------- drawer / collapse ---------- */
  function closeDrawer() { shell.classList.remove('drawer-open'); }
  $('#menuBtn').onclick = function () { shell.classList.add('drawer-open'); };
  $('#scrim').onclick = closeDrawer;
  $('#collapseBtn').onclick = function () { shell.classList.toggle('collapsed'); try { localStorage.setItem('nx-collapsed', shell.classList.contains('collapsed') ? '1' : ''); } catch (e) {} };
  try { if (localStorage.getItem('nx-collapsed')) shell.classList.add('collapsed'); } catch (e) {}
  if (shell.classList.contains('collapsed')) { /* collapsed state shows a reopen button via topbar menu */ }
  $('#menuBtn').addEventListener('click', function () { shell.classList.remove('collapsed'); });

  /* ---------- messages ---------- */
  function setEmpty(on) { $('#empty').hidden = !on; thread.hidden = on; }
  function setTitle() { $('#convTitle').textContent = state.current ? state.current.title : 'New chat'; document.title = (state.current ? state.current.title + ' · ' : '') + 'NEXORA AI'; }
  function nearBottom() { return scroller.scrollHeight - scroller.scrollTop - scroller.clientHeight < 120; }
  function toBottom(smooth) { scroller.scrollTo({ top: scroller.scrollHeight, behavior: smooth ? 'smooth' : 'auto' }); }
  scroller.addEventListener('scroll', function () { $('#toBottom').hidden = nearBottom(); });
  $('#toBottom').onclick = function () { toBottom(true); };

  function actionBtn(name, label, fn, cls) {
    var b = document.createElement('button'); b.type = 'button'; b.className = 'act ' + (cls || ''); b.title = label; b.setAttribute('aria-label', label);
    b.innerHTML = icon(name, 15); b.onclick = fn; return b;
  }
  function makeMsg(msg) {
    var el = document.createElement('article'); el.className = 'msg ' + msg.role; el.dataset.id = msg.id || '';
    el.dataset.raw = msg.content || '';
    var who = document.createElement('div'); who.className = 'who'; who.textContent = msg.role === 'user' ? 'You' : 'NEXORA';
    var body = document.createElement('div'); body.className = 'bubble md';
    var acts = document.createElement('div'); acts.className = 'acts';
    if (msg.role === 'assistant') { var av = document.createElement('span'); av.className = 'av'; av.setAttribute('aria-hidden', 'true'); el.appendChild(av); }
    el.appendChild(who); el.appendChild(body); el.appendChild(acts);
    paint(el, msg); return el;
  }
  function paint(el, msg) {
    var body = $('.bubble', el), acts = $('.acts', el); el.dataset.raw = msg.content || ''; el.dataset.status = msg.status || 'complete';
    if (msg.role === 'user') { body.textContent = msg.content; }
    else { body.innerHTML = renderMd(msg.content || ''); decorate(body); }
    var old = $('.err', el); if (old) old.remove();
    if (msg.status === 'stopped') { var s = document.createElement('div'); s.className = 'err soft'; s.textContent = 'Generation stopped.'; el.insertBefore(s, acts); }
    if (msg.status === 'error') {
      var e = document.createElement('div'); e.className = 'err'; e.textContent = msg.error_message || 'Something went wrong.';
      el.insertBefore(e, acts);
    }
    acts.innerHTML = '';
    if (msg.status === 'streaming') return;
    if (msg.content) acts.appendChild(actionBtn('copy', 'Copy', function () { copyText(el.dataset.raw); }));
    if (msg.role === 'assistant') {
      if (msg.status === 'error' || msg.status === 'stopped') acts.appendChild(actionBtn('retry', 'Retry', function () { regenerate(el); }, 'retry'));
      else if (msg.id) {
        acts.appendChild(actionBtn('retry', 'Regenerate', function () { regenerate(el); }, 'regen'));
        acts.appendChild(actionBtn('up', 'Helpful', function () { feedback(el, 1); }));
        acts.appendChild(actionBtn('down', 'Not helpful', function () { feedback(el, -1); }));
      }
    }
    refreshRegenVisibility();
  }
  function refreshRegenVisibility() {
    var all = thread.querySelectorAll('.msg.assistant');
    all.forEach(function (m, i) { var r = $('.regen', m); if (r) r.hidden = i !== all.length - 1; });
  }
  function feedback(el, rating) {
    api('/api/messages/' + el.dataset.id + '/feedback/', { method: 'POST', body: { rating: rating } })
      .then(function () { nxToast('Thanks for the feedback'); }).catch(function (e) { nxToast(e.message, 'err'); });
  }

  function openConv(id, push) {
    if (state.busy) return;
    return api('/api/conversations/' + id + '/').then(function (c) {
      state.current = c; thread.innerHTML = '';
      c.messages.forEach(function (m) { thread.appendChild(makeMsg(m)); });
      $('#modeSelect').value = c.mode; if (c.model_name) $('#modelSelect').value = c.model_name;
      setEmpty(!c.messages.length); setTitle(); renderSidebar(); toBottom(); refreshRegenVisibility();
      if (push) history.pushState({}, '', '/chat/' + id + '/');
    }).catch(function (e) { nxToast(e.message, 'err'); if (e.status === 404) newChat(); });
  }
  function newChat() {
    if (state.busy) return;
    state.current = null; thread.innerHTML = ''; setEmpty(true); setTitle(); renderSidebar();
    history.pushState({}, '', '/chat/'); input.focus();
  }
  $('#newChatBtn').onclick = function () { newChat(); closeDrawer(); };
  window.addEventListener('popstate', function () {
    var m = location.pathname.match(/\/chat\/(\d+)\//); if (m) openConv(+m[1], false); else newChat();
  });

  /* ---------- streaming ---------- */
  function setBusy(b) {
    state.busy = b; $('#sendBtn').hidden = b; $('#stopBtn').hidden = !b; input.disabled = false;
    $('#modeSelect').disabled = b; $('#modelSelect').disabled = b; updateSend();
  }
  function updateSend() { $('#sendBtn').disabled = state.busy || !input.value.trim(); }

  function readSSE(resp, onEvent) {
    var reader = resp.body.getReader(), dec = new TextDecoder(), buf = '';
    function pump() {
      return reader.read().then(function (r) {
        if (r.done) return;
        buf += dec.decode(r.value, { stream: true });
        var parts = buf.split('\n\n'); buf = parts.pop();
        parts.forEach(function (p) {
          var ev = (p.match(/^event: (.*)$/m) || [])[1], data = (p.match(/^data: (.*)$/m) || [])[1];
          if (ev && data) { try { onEvent(ev, JSON.parse(data)); } catch (x) { /* ignore malformed event */ } }
        });
        return pump();
      });
    }
    return pump();
  }

  function runStream(url, body, userEl, asstEl) {
    state.controller = new AbortController(); setBusy(true);
    var raw = '', pending = false, finished = false, asst = asstEl, sawError = null;
    function flush() { pending = false; if (finished) return; $('.bubble', asst).innerHTML = renderMd(raw) + '<span class="caret"></span>'; if (nearBottom()) toBottom(); }
    return fetch(url, { method: 'POST', credentials: 'same-origin', signal: state.controller.signal,
      headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf() }, body: JSON.stringify(body) })
      .then(function (resp) {
        if (!resp.ok) return resp.json().catch(function () { return {}; }).then(function (d) {
          var err = new Error((d.error && d.error.message) || ('Request failed (' + resp.status + ')')); err.status = resp.status; throw err; });
        return readSSE(resp, function (ev, d) {
          if (ev === 'user_message' && userEl) { userEl.dataset.id = d.id; }
          else if (ev === 'start') { asst.dataset.id = d.message_id; if (d.mock_mode) showMock(true); }
          else if (ev === 'delta') { raw += d.text; if (!pending) { pending = true; requestAnimationFrame(flush); } }
          else if (ev === 'error') { sawError = d; }
        });
      })
      .then(function () {
        finished = true;
        paint(asst, { role: 'assistant', id: asst.dataset.id, content: raw, status: sawError ? 'error' : 'complete', error_message: sawError ? sawError.message : '' });
      })
      .catch(function (e) {
        finished = true;
        if (e.name === 'AbortError') paint(asst, { role: 'assistant', id: asst.dataset.id, content: raw, status: 'stopped' });
        else paint(asst, { role: 'assistant', id: asst.dataset.id, content: raw, status: 'error', error_message: e.message || 'Connection lost.' });
      })
      .then(function () { setBusy(false); state.controller = null; loadConvs(); if (state.current) api('/api/conversations/' + state.current.id + '/').then(function (c) { state.current.title = c.title; setTitle(); }); });
  }

  function send(text) {
    text = (text || '').trim(); if (!text || state.busy) return;
    var ensure = state.current ? Promise.resolve(state.current) :
      api('/api/conversations/', { method: 'POST', body: { mode: $('#modeSelect').value, model_name: $('#modelSelect').value } }).then(function (c) {
        state.current = c; history.pushState({}, '', '/chat/' + c.id + '/'); return c; });
    ensure.then(function (c) {
      setEmpty(false);
      var u = makeMsg({ role: 'user', content: text, status: 'complete' }); thread.appendChild(u);
      var a = makeMsg({ role: 'assistant', content: '', status: 'streaming' }); thread.appendChild(a);
      $('.bubble', a).innerHTML = '<span class="typing"><i></i><i></i><i></i></span>';
      input.value = ''; autosize(); toBottom(true);
      return runStream('/api/conversations/' + c.id + '/messages/', { content: text, stream: true }, u, a);
    }).catch(function (e) { nxToast(e.message, 'err'); setBusy(false); });
  }
  function regenerate(asstEl) {
    if (state.busy || !asstEl.dataset.id) return;
    $('.bubble', asstEl).innerHTML = '<span class="typing"><i></i><i></i><i></i></span>';
    var er = $('.err', asstEl); if (er) er.remove(); $('.acts', asstEl).innerHTML = '';
    runStream('/api/messages/' + asstEl.dataset.id + '/regenerate/', { stream: true }, null, asstEl);
  }
  $('#stopBtn').onclick = function () { if (state.controller) state.controller.abort(); };
  $('#sendBtn').onclick = function () { send(input.value); };

  /* ---------- composer ---------- */
  function autosize() { input.style.height = 'auto'; input.style.height = Math.min(input.scrollHeight, 200) + 'px'; updateSend(); }
  input.addEventListener('input', autosize);
  input.addEventListener('keydown', function (e) {
    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); send(input.value); }
  });
  $('#quick').addEventListener('click', function (e) {
    var b = e.target.closest('[data-prompt]'); if (!b) return;
    if (b.dataset.mode) $('#modeSelect').value = b.dataset.mode;
    input.value = b.dataset.prompt.replace(/\\n/g, '\n'); autosize(); input.focus();
  });
  $('#modeSelect').onchange = function () { if (state.current) api('/api/conversations/' + state.current.id + '/', { method: 'PATCH', body: { mode: this.value } }).catch(function (e) { nxToast(e.message, 'err'); }); };
  $('#modelSelect').onchange = function () { if (state.current) api('/api/conversations/' + state.current.id + '/', { method: 'PATCH', body: { model_name: this.value } }).catch(function (e) { nxToast(e.message, 'err'); }); };

  var t; $('#searchInput').addEventListener('input', function () { clearTimeout(t); var v = this.value.trim(); t = setTimeout(function () { state.search = v; loadConvs(); }, 250); });
  $('#showArchived').onchange = function () { state.archived = this.checked; loadConvs(); };

  function showMock(on) {
    var b = $('#mockBanner'); b.hidden = !on; if (on) b.innerHTML = '<b>Mock mode:</b> no AI API key is configured, so replies are placeholders, <u>not real AI output</u>. Add <code>AI_API_KEY</code> to <code>.env</code> to enable Groq.';
  }

  /* ---------- init ---------- */
  api('/api/models/').then(function (d) {
    var sel = $('#modelSelect'); d.models.forEach(function (m) { var o = document.createElement('option'); o.value = m; o.textContent = m; sel.appendChild(o); });
    sel.value = d.default; showMock(d.provider.mock_mode);
    var id = shell.dataset.conversationId; if (id) return openConv(+id, false);
  }).catch(function (e) { nxToast(e.message, 'err'); });
  setEmpty(!shell.dataset.conversationId);
  $('#convList').innerHTML = '<div class="skel"></div><div class="skel"></div><div class="skel"></div>';
  loadConvs(); updateSend();
})();
