(function () {
  window.nxToast = function (msg, kind) {
    var t = document.createElement('div');
    t.className = 'toast ' + (kind || '');
    t.textContent = msg;
    document.getElementById('toasts').appendChild(t);
    setTimeout(function () { t.classList.add('out'); setTimeout(function () { t.remove(); }, 300); }, 3500);
  };
  window.nxToggleTheme = function () {
    var next = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark';
    document.documentElement.dataset.theme = next;
    try { localStorage.setItem('nx-theme', next); } catch (e) {}
  };
  var calm = matchMedia('(prefers-reduced-motion: reduce)').matches;
  if (!calm && /\b(landing|auth)\b/.test(document.body.className)) {
    for (var i = 0; i < 22; i++) {
      var d = document.createElement('i'); d.className = 'pt';
      d.style.left = Math.random() * 100 + 'vw'; d.style.top = (60 + Math.random() * 40) + 'vh';
      d.style.animationDuration = (12 + Math.random() * 18) + 's'; d.style.animationDelay = (-Math.random() * 20) + 's';
      document.body.appendChild(d);
    }
  }
  if (!calm && 'IntersectionObserver' in window) {
    var io = new IntersectionObserver(function (es) { es.forEach(function (en) { if (en.isIntersecting) { en.target.classList.add('in'); io.unobserve(en.target); } }); }, { threshold: .12 });
    document.querySelectorAll('.section h2, .grid .card, .steps li, details.glass').forEach(function (el, n) {
      el.classList.add('reveal'); el.style.transitionDelay = (n % 3) * 80 + 'ms'; io.observe(el);
    });
  }
  document.addEventListener('click', function (e) {
    if (e.target.closest('[data-theme-toggle]')) nxToggleTheme();
  });
})();
