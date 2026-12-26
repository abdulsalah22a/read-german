/* Deutsch lesen: Wort antippen -> Aussprache + Karte (Bedeutung, Grammatik),
   Text markieren -> arabische Wort-für-Wort-Übersetzung. */
(function () {
  var base = document.body.getAttribute('data-base') || '';
  var audioUrl = document.body.getAttribute('data-audio') || '';
  var dictUrl = base + 'assets/dict.json';

  var player = null;
  var currentEl = null;
  var stopAt = 0;
  var lastEntry = null;
  var suppressClick = false;

  window.__audioLog = [];
  window.__uiLog = [];

  /* ---------- Wörterbuch ---------- */
  var dictPromise = null;
  function loadDict() {
    if (!dictPromise) {
      dictPromise = fetch(dictUrl, { credentials: 'omit' })
        .then(function (r) { return r.json(); })
        .then(function (d) { return (d && d.w) || {}; })
        .catch(function () { return {}; });
    }
    return dictPromise;
  }
  function lookup(dict, word) {
    if (!word) return null;
    var keys = [word, word.replace(/^[A-ZÄÖÜ]/, function (c) { return c.toLowerCase(); })];
    for (var i = 0; i < keys.length; i++) {
      if (dict[keys[i]]) return dict[keys[i]];
    }
    return null;
  }

  /* ---------- Audio ---------- */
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
    if (!window.speechSynthesis) { return; }
    entry.mode = 'device-voice';
    var u = new SpeechSynthesisUtterance(word);
    u.lang = 'de-DE';
    u.rate = entry.rate || 0.92;
    var voices = window.speechSynthesis.getVoices() || [];
    for (var i = 0; i < voices.length; i++) {
      if (/^de([-_]DE)?/i.test(voices[i].lang)) { u.voice = voices[i]; break; }
    }
    u.onstart = function () { entry.ok = true; };
    u.onend = function () { if (currentEl === el) clearMark(); };
    window.speechSynthesis.cancel();
    window.speechSynthesis.speak(u);
  }

  function clearMark() {
    if (currentEl) currentEl.classList.remove('playing');
    currentEl = null;
  }

  function play(word, start, end, el, slow) {
    if (window.speechSynthesis) { try { window.speechSynthesis.cancel(); } catch (e) {} }
    if (player) player.pause();
    clearMark();
    if (el) { currentEl = el; el.classList.add('playing'); }

    var entry = { word: word, ok: false, mode: 'audio', start: start, end: end, slow: !!slow };
    window.__audioLog.push(entry);
    lastEntry = entry;
    entry.el = el;

    if (!audioUrl || isNaN(start)) { deviceVoice(word, el, entry); return; }

    var a = getPlayer();
    a.playbackRate = slow ? 0.7 : 1;
    stopAt = isNaN(end) ? 0 : end;
    var begin = function () {
      try { a.currentTime = start / 1000; } catch (err) {}
      var p = a.play();
      if (p && typeof p.then === 'function') {
        p.then(function () {
          entry.ok = true;
          entry.playedFrom = a.currentTime;
          entry.rate = a.playbackRate;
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

  /* ---------- Karte (ein Wort) ---------- */
  var card = null;
  function cardEl() {
    if (card) return card;
    card = document.createElement('div');
    card.className = 'card';
    card.setAttribute('role', 'dialog');
    card.setAttribute('aria-live', 'polite');
    card.innerHTML =
      '<button class="card-x" type="button" aria-label="schließen">&times;</button>' +
      '<div class="card-top"><span class="card-w"></span><span class="card-pos"></span></div>' +
      '<p class="card-ar" lang="ar" dir="rtl"></p>' +
      '<dl class="card-forms"></dl>' +
      '<div class="card-actions">' +
      '<button class="btn-play" type="button">&#128266; hören</button>' +
      '<button class="btn-slow" type="button">&#128034; langsamer</button>' +
      '</div>';
    card.querySelector('.card-x').addEventListener('click', hideCard);
    document.body.appendChild(card);
    return card;
  }

  var cardWord = null, cardStart = 0, cardEnd = 0, cardTarget = null;

  function showCard(el) {
    var word = el.getAttribute('data-w') || '';
    var start = parseFloat(el.getAttribute('data-s'));
    var end = parseFloat(el.getAttribute('data-e'));
    var c = cardEl();
    cardWord = word; cardStart = start; cardEnd = end; cardTarget = el;

    c.querySelector('.card-w').textContent = word;
    var ar = c.querySelector('.card-ar');
    var forms = c.querySelector('.card-forms');
    var posEl = c.querySelector('.card-pos');
    forms.innerHTML = '';
    posEl.textContent = '';
    ar.textContent = '';
    ar.hidden = true;

    loadDict().then(function (dict) {
      var e = lookup(dict, word);
      window.__uiLog.push({ card: word, entry: e || null });
      if (!e) {
        ar.textContent = 'لا يوجد معنى محفوظ لهذه الكلمة بعد.';
        ar.hidden = false;
        return;
      }
      if (e.l && e.l.toLowerCase() !== word.toLowerCase()) {
        addRow(forms, 'المصدر', e.l);
      }
      if (e.ar) { ar.textContent = e.ar; ar.hidden = false; }
      if (e.pos === 'v') {
        posEl.textContent = 'فعل';
        if (e.p) addRow(forms, 'الماضي (Präteritum)', e.p);
        if (e.pp) addRow(forms, 'اسم المفعول (Partizip II)', e.pp);
        if (e.aux) addRow(forms, 'المساعد', e.aux);
      } else if (e.pos === 'n') {
        posEl.textContent = 'اسم';
        if (e.g) addRow(forms, 'أداة التعريف', e.g);
        if (e.pl) addRow(forms, 'الجمع', e.pl);
      } else if (e.pos === 'a') {
        posEl.textContent = 'صفة / حال';
      }
    });

    c.classList.add('show');
  }

  function addRow(dl, label, value) {
    var dt = document.createElement('dt');
    dt.textContent = label;
    var dd = document.createElement('dd');
    dd.textContent = value;
    dl.appendChild(dt);
    dl.appendChild(dd);
  }

  function hideCard() {
    if (card) card.classList.remove('show');
  }

  /* ---------- Auswahl übersetzen ---------- */
  var selBox = null;
  function selEl() {
    if (selBox) return selBox;
    selBox = document.createElement('div');
    selBox.className = 'selpop';
    selBox.innerHTML = '<button class="sel-x" type="button" aria-label="schließen">&times;</button>' +
      '<div class="sel-body"></div>';
    selBox.querySelector('.sel-x').addEventListener('click', hideSel);
    document.body.appendChild(selBox);
    return selBox;
  }

  function hideSel() {
    if (selBox) selBox.classList.remove('show');
  }

  function selectedWords() {
    var sel = window.getSelection();
    if (!sel || sel.isCollapsed) return null;
    var text = sel.toString().replace(/\s+/g, ' ').trim();
    if (!text) return null;
    var node = sel.anchorNode;
    var host = node && (node.nodeType === 1 ? node : node.parentElement);
    if (!host || !host.closest || !host.closest('.text')) return null;
    var words = text.split(/[^A-Za-zÄÖÜäöüßÉéÀàÂâÊêÎîÔôÛûÇç'\-]+/).filter(Boolean);
    if (!words.length) return null;
    var rect = sel.getRangeAt(0).getBoundingClientRect();
    return { words: words, text: text, rect: rect };
  }

  function showSelection() {
    var info = selectedWords();
    if (!info) { hideSel(); return; }
    var box = selEl();
    var body = box.querySelector('.sel-body');
    body.innerHTML = '<p class="sel-hint">ترجمة الكلمات المحددة</p><ul class="sel-list"></ul>';
    var ul = body.querySelector('.sel-list');
    loadDict().then(function (dict) {
      var rows = info.words.slice(0, 40).map(function (w) {
        var e = lookup(dict, w);
        return { w: w, ar: e && e.ar ? e.ar : '' };
      });
      window.__uiLog.push({ selection: info.text, rows: rows });
      rows.forEach(function (r) {
        var li = document.createElement('li');
        var b = document.createElement('b');
        b.textContent = r.w;
        var s = document.createElement('span');
        s.textContent = r.ar || '—';
        s.setAttribute('dir', 'rtl');
        li.appendChild(b);
        li.appendChild(s);
        ul.appendChild(li);
      });
      placeSel(info.rect);
      box.classList.add('show');
    });
  }

  function placeSel(rect) {
    var box = selEl();
    var w = Math.min(340, window.innerWidth - 24);
    box.style.width = w + 'px';
    var top = rect.top - box.offsetHeight - 10;
    if (top < 8) top = Math.min(rect.bottom + 10, window.innerHeight - box.offsetHeight - 8);
    var left = rect.left + rect.width / 2 - w / 2;
    left = Math.max(12, Math.min(left, window.innerWidth - w - 12));
    box.style.top = Math.max(8, top) + 'px';
    box.style.left = left + 'px';
  }

  /* ---------- Ereignisse ---------- */
  document.addEventListener('click', function (e) {
    var el = e.target && e.target.closest ? e.target.closest('[data-a]') : null;
    if (!el) {
      if (e.target && e.target.closest && !e.target.closest('.card, .selpop')) { hideCard(); hideSel(); }
      return;
    }
    e.preventDefault();
    if (suppressClick) { suppressClick = false; return; }
    var sel = window.getSelection();
    if (sel && !sel.isCollapsed) return;
    play(el.getAttribute('data-w'), parseFloat(el.getAttribute('data-s')),
         parseFloat(el.getAttribute('data-e')), el, false);
    showCard(el);
  });

  document.addEventListener('keydown', function (e) {
    if (e.key === 'Escape') { hideCard(); hideSel(); }
    if (e.key !== 'Enter' && e.key !== ' ') return;
    var el = e.target && e.target.closest ? e.target.closest('.w[role="button"]') : null;
    if (!el) return;
    e.preventDefault();
    play(el.getAttribute('data-w'), parseFloat(el.getAttribute('data-s')),
         parseFloat(el.getAttribute('data-e')), el, false);
    showCard(el);
  });

  document.addEventListener('click', function (e) {
    if (!card || !card.classList.contains('show')) return;
    var t = e.target;
    if (t.classList.contains('btn-play')) { play(cardWord, cardStart, cardEnd, cardTarget, false); }
    if (t.classList.contains('btn-slow')) { play(cardWord, cardStart, cardEnd, cardTarget, true); }
  });

  var selTimer = null;
  function onSelect() {
    clearTimeout(selTimer);
    selTimer = setTimeout(function () {
      var info = selectedWords();
      if (info) { suppressClick = true; showSelection(); }
      else { hideSel(); }
    }, 220);
  }
  document.addEventListener('selectionchange', onSelect);
  document.addEventListener('mouseup', onSelect);
  document.addEventListener('touchend', onSelect);

  if (window.speechSynthesis) {
    window.speechSynthesis.getVoices();
    window.speechSynthesis.onvoiceschanged = function () { window.speechSynthesis.getVoices(); };
  }
})();
