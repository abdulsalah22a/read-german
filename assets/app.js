/* Wort antippen -> deutsche Aussprache.
   Die Seite hat eine Audiodatei mit allen Wörtern des Textes; jedes Wort kennt
   seine Start- und Endzeit (data-s / data-e). Ohne Datei: Gerätestimme. */
(function () {
  var base = document.body.getAttribute('data-base') || '';
  var audioUrl = document.body.getAttribute('data-audio') || '';
  var toastEl = document.getElementById('toast');
  var toastTimer = null;
  var player = null;
  var currentEl = null;
  var stopAt = 0;
  var lastEntry = null;

  window.__audioLog = [];

  function toast(text) {
    if (!toastEl) return;
    toastEl.textContent = text;
    toastEl.classList.add('show');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { toastEl.classList.remove('show'); }, 1900);
  }

  function clearMark() {
    if (currentEl) currentEl.classList.remove('playing');
    currentEl = null;
  }

  function getPlayer() {
    if (!player && audioUrl) {
      player = new Audio();
      player.preload = 'auto';
      player.src = audioUrl;
      player.addEventListener('timeupdate', function () {
        if (stopAt && player.currentTime * 1000 >= stopAt) {
          player.pause();
          stopAt = 0;
          clearMark();
        }
      });
      player.addEventListener('ended', clearMark);
      player.addEventListener('error', function () {
        if (lastEntry && !lastEntry.ok) deviceVoice(lastEntry.word, lastEntry.el, lastEntry);
      });
    }
    return player;
  }

  function deviceVoice(word, el, entry) {
    if (!window.speechSynthesis) { toast('Kein Ton verfügbar'); return; }
    entry.mode = 'device-voice';
    var u = new SpeechSynthesisUtterance(word);
    u.lang = 'de-DE';
    u.rate = 0.92;
    var voices = window.speechSynthesis.getVoices() || [];
    for (var i = 0; i < voices.length; i++) {
      if (/^de([-_]DE)?/i.test(voices[i].lang)) { u.voice = voices[i]; break; }
    }
    u.onstart = function () { entry.ok = true; toast('🔊 ' + word); };
    u.onerror = function () { toast('Kein Ton verfügbar'); };
    u.onend = function () { if (currentEl === el) clearMark(); };
    window.speechSynthesis.cancel();
    window.speechSynthesis.speak(u);
  }

  function speak(el) {
    var word = el.getAttribute('data-w') || '';
    var key = el.getAttribute('data-a') || '';
    var start = parseFloat(el.getAttribute('data-s'));
    var end = parseFloat(el.getAttribute('data-e'));
    if (!word) return;

    if (currentEl === el && player && !player.paused) {
      player.pause();
      clearMark();
      return;
    }

    if (player) { player.pause(); }
    if (window.speechSynthesis) { try { window.speechSynthesis.cancel(); } catch (e) {} }
    clearMark();
    currentEl = el;
    el.classList.add('playing');

    var entry = { word: word, key: key, ok: false, mode: 'audio', start: start, end: end };
    window.__audioLog.push(entry);
    lastEntry = entry;
    entry.el = el;

    if (!audioUrl || isNaN(start)) { deviceVoice(word, el, entry); return; }

    var a = getPlayer();
    stopAt = isNaN(end) ? 0 : end;
    var begin = function () {
      try { a.currentTime = start / 1000; } catch (err) {}
      var p = a.play();
      if (p && typeof p.then === 'function') {
        p.then(function () {
          entry.ok = true;
          entry.playedFrom = a.currentTime;
          toast('🔊 ' + word);
        }).catch(function () {
          if (!entry.ok) deviceVoice(word, el, entry);
        });
      }
    };
    if (a.readyState >= 1) { begin(); }
    else {
      a.addEventListener('loadedmetadata', begin, { once: true });
      a.load();
    }
  }

  document.addEventListener('click', function (e) {
    var el = e.target && e.target.closest ? e.target.closest('[data-a]') : null;
    if (!el) return;
    e.preventDefault();
    speak(el);
  });

  document.addEventListener('keydown', function (e) {
    if (e.key !== 'Enter' && e.key !== ' ') return;
    var el = e.target && e.target.closest ? e.target.closest('.w[role="button"]') : null;
    if (!el) return;
    e.preventDefault();
    speak(el);
  });

  if (window.speechSynthesis) {
    window.speechSynthesis.getVoices();
    window.speechSynthesis.onvoiceschanged = function () { window.speechSynthesis.getVoices(); };
  }
})();
