/* Dialnytics styled dialogs — replaces ugly native alert()/confirm()/prompt()
   with themed modals. Exposes window.dnConfirm / dnAlert / dnPrompt (Promise-based)
   and auto-rewires inline onsubmit/onclick="return confirm('...')" across the app. */
(function () {
  if (window.__dnDialogs) return; window.__dnDialogs = true;

  function esc(s) { return String(s == null ? '' : s).replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); }

  // inject styles once
  var css = '\
.dnx-ov{position:fixed;inset:0;z-index:99999;display:flex;align-items:center;justify-content:center;padding:18px;\
  background:rgba(6,10,26,.55);-webkit-backdrop-filter:blur(5px);backdrop-filter:blur(5px);opacity:0;transition:opacity .16s ease}\
.dnx-ov.show{opacity:1}\
.dnx-box{width:100%;max-width:420px;background:var(--bg-card,var(--bg-secondary,#161f38));color:var(--text-primary,#e8edf7);\
  border:1px solid var(--border,#2a3550);border-radius:18px;box-shadow:0 24px 70px rgba(5,10,30,.5);\
  padding:22px 22px 18px;transform:translateY(8px) scale(.98);transition:transform .18s cubic-bezier(.2,.8,.2,1);font-size:14px}\
.dnx-ov.show .dnx-box{transform:none}\
.dnx-icon{width:44px;height:44px;border-radius:12px;display:flex;align-items:center;justify-content:center;font-size:22px;margin-bottom:12px;\
  background:color-mix(in srgb,var(--accent,#6366f1) 16%,transparent);color:var(--accent,#8ea8ff)}\
.dnx-box.danger .dnx-icon{background:rgba(239,68,68,.15);color:#f87171}\
.dnx-title{font-size:16px;font-weight:700;margin:0 0 6px;letter-spacing:.2px}\
.dnx-msg{color:var(--text-secondary,#92a3cc);line-height:1.55;white-space:pre-wrap;word-break:break-word}\
.dnx-input{width:100%;margin-top:14px;background:var(--bg-primary,#0e1526);color:var(--text-primary,#e8edf7);\
  border:1px solid var(--border,#394155);border-radius:11px;padding:12px 13px;font-size:14px;outline:none;box-sizing:border-box;transition:border-color .12s}\
.dnx-input:focus{border-color:var(--accent,#6366f1);box-shadow:0 0 0 3px color-mix(in srgb,var(--accent,#6366f1) 22%,transparent)}\
.dnx-btns{display:flex;gap:10px;justify-content:flex-end;margin-top:20px;flex-wrap:wrap}\
.dnx-btn{appearance:none;border:1px solid var(--border,#394155);background:var(--bg-hover,#1e2740);color:var(--text-primary,#e8edf7);\
  border-radius:11px;padding:10px 18px;font-size:14px;font-weight:600;cursor:pointer;transition:filter .12s,border-color .12s,background .12s}\
.dnx-btn:hover{filter:brightness(1.12)}\
.dnx-btn.dnx-ok{background:var(--accent,#6366f1);border-color:transparent;color:#fff}\
.dnx-btn.dnx-ok.dnx-danger{background:#ef4444}\
@media(max-width:460px){.dnx-btns{justify-content:stretch}.dnx-btn{flex:1}}';
  var st = document.createElement('style'); st.textContent = css; (document.head || document.documentElement).appendChild(st);

  function openModal(o) {
    return new Promise(function (resolve) {
      var ov = document.createElement('div'); ov.className = 'dnx-ov';
      var danger = o.danger ? ' danger' : '';
      ov.innerHTML = '<div class="dnx-box' + danger + '" role="dialog" aria-modal="true">' +
        (o.icon !== false ? '<div class="dnx-icon">' + (o.icon || (o.danger ? '⚠' : (o.input ? '✎' : 'ⓘ'))) + '</div>' : '') +
        (o.title ? '<div class="dnx-title">' + esc(o.title) + '</div>' : '') +
        (o.message ? '<div class="dnx-msg">' + esc(o.message) + '</div>' : '') +
        (o.input ? '<input class="dnx-input" type="' + (o.inputType || 'text') + '" value="' + esc(o.inputValue || '') + '" placeholder="' + esc(o.placeholder || '') + '">' : '') +
        '<div class="dnx-btns">' +
        (o.cancel === false ? '' : '<button type="button" class="dnx-btn dnx-cancel">' + esc(o.cancelText || 'Cancel') + '</button>') +
        '<button type="button" class="dnx-btn dnx-ok' + (o.danger ? ' dnx-danger' : '') + '">' + esc(o.okText || 'OK') + '</button>' +
        '</div></div>';
      document.body.appendChild(ov);
      requestAnimationFrame(function () { ov.classList.add('show'); });
      var box = ov.firstChild, inp = box.querySelector('.dnx-input');
      if (inp) { setTimeout(function () { inp.focus(); inp.select(); }, 30); }
      var closed = false;
      function done(v) { if (closed) return; closed = true; ov.classList.remove('show'); setTimeout(function () { try { ov.remove(); } catch (e) {} }, 170); document.removeEventListener('keydown', onKey, true); resolve(v); }
      function cancelVal() { return o.input ? null : false; }
      box.querySelector('.dnx-ok').addEventListener('click', function () { done(o.input ? (inp ? inp.value : '') : true); });
      var cb = box.querySelector('.dnx-cancel'); if (cb) cb.addEventListener('click', function () { done(cancelVal()); });
      ov.addEventListener('mousedown', function (e) { if (e.target === ov) done(cancelVal()); });
      function onKey(e) {
        if (e.key === 'Escape') { e.preventDefault(); done(cancelVal()); }
        else if (e.key === 'Enter') { e.preventDefault(); done(o.input ? (inp ? inp.value : '') : true); }
      }
      document.addEventListener('keydown', onKey, true);
    });
  }

  window.dnConfirm = function (message, opts) {
    // Backward compatible with the old signature dnConfirm(text, okLabel, title).
    if (typeof opts === 'string' || arguments.length >= 3) { opts = { okText: arguments[1], title: arguments[2] }; }
    opts = opts || {};
    return openModal({ title: opts.title || 'Please confirm', message: message, okText: opts.okText || 'Yes', cancelText: opts.cancelText || 'Cancel', danger: opts.danger !== false, icon: opts.icon });
  };
  window.dnConfirmShared = window.dnConfirm;
  window.dnAlert = function (message, opts) { opts = opts || {}; return openModal({ title: opts.title || 'Notice', message: message, okText: opts.okText || 'OK', cancel: false, danger: !!opts.danger, icon: opts.icon }); };
  window.dnPrompt = function (message, def, opts) { opts = opts || {}; return openModal({ title: opts.title || message, message: opts.title ? message : '', input: true, inputValue: def || '', placeholder: opts.placeholder || '', okText: opts.okText || 'Save', cancelText: opts.cancelText || 'Cancel' }); };

  // styled, non-blocking replacement for native alert() everywhere
  try { window.alert = function (m) { window.dnAlert(m == null ? '' : String(m)); }; } catch (e) {}

  // ---- auto-rewire inline confirm() handlers so every delete/confirm form is themed ----
  var RX = /confirm\(\s*(['"`])([\s\S]*?)\1\s*\)/;
  function go(form) { form.__dnxGo = true; if (form.requestSubmit) { try { form.requestSubmit(); return; } catch (e) {} } form.submit(); }
  function rewire(root) {
    (root || document).querySelectorAll('form[onsubmit*="confirm("]').forEach(function (f) {
      if (f.__dnx) return; var m = (f.getAttribute('onsubmit') || '').match(RX); if (!m) return;
      f.__dnx = 1; var msg = m[2]; f.removeAttribute('onsubmit');
      f.addEventListener('submit', function (e) {
        if (f.__dnxGo) { f.__dnxGo = false; return; }
        e.preventDefault();
        window.dnConfirm(msg).then(function (ok) { if (ok) go(f); });
      });
    });
    (root || document).querySelectorAll('a[onclick*="confirm("],button[onclick*="confirm("]').forEach(function (b) {
      if (b.__dnx) return; var m = (b.getAttribute('onclick') || '').match(RX); if (!m) return;
      b.__dnx = 1; var msg = m[2]; b.removeAttribute('onclick');
      b.addEventListener('click', function (e) {
        e.preventDefault(); e.stopImmediatePropagation();
        window.dnConfirm(msg).then(function (ok) {
          if (!ok) return;
          if (b.tagName === 'A' && b.getAttribute('href')) { window.location.href = b.href; return; }
          var f = b.closest('form'); if (f) go(f);
        });
      }, true);
    });
  }
  if (document.readyState !== 'loading') rewire(); else document.addEventListener('DOMContentLoaded', function () { rewire(); });
  // re-scan when new content is added dynamically
  try { new MutationObserver(function () { rewire(); }).observe(document.documentElement, { childList: true, subtree: true }); } catch (e) {}
})();
