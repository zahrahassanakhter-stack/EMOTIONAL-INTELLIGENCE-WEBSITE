/* ai-lessons.js - "Get AI Lessons" section for AIcontent.html
 * Talks only to ai-lessons.php (same folder). The Gemini API key is never in the browser.
 * All text from the server is inserted with textContent (no innerHTML) to avoid XSS.
 */
(function () {
  'use strict';

  var API = 'ai-lessons.php';
  var btn = document.getElementById('getAiLessonsBtn');
  var statusEl = document.getElementById('aiLessonsStatus');
  var listEl = document.getElementById('aiLessonsList');
  if (!btn || !statusEl || !listEl) { return; }

  var hasLessons = false;
  var busy = false;

  function el(tag, className, text) {
    var n = document.createElement(tag);
    if (className) { n.className = className; }
    if (text !== undefined && text !== null) { n.textContent = text; }
    return n;
  }

  function setStatus(message, kind) {
    statusEl.textContent = message || '';
    statusEl.className = 'ai-status' + (kind ? ' ai-status-' + kind : '');
  }

  function setBusy(isBusy) {
    busy = isBusy;
    btn.disabled = isBusy;
    if (isBusy) {
      btn.textContent = 'Generating your lessons…';
    } else {
      btn.textContent = hasLessons ? 'Generate New Lessons' : 'Get AI Lessons';
    }
  }

  function request(method, body, timeoutMs) {
    var controller = new AbortController();
    var timer = setTimeout(function () { controller.abort(); }, timeoutMs || 30000);
    var opts = {
      method: method,
      credentials: 'same-origin',
      headers: { 'X-Requested-With': 'XMLHttpRequest' },
      signal: controller.signal
    };
    var url = API;
    if (method === 'GET') {
      url += '?action=list';
    } else {
      opts.headers['Content-Type'] = 'application/json';
      opts.body = JSON.stringify(body || {});
    }
    return fetch(url, opts).then(function (res) {
      clearTimeout(timer);
      return res.json().catch(function () { return { ok: false, error: 'Unexpected server response.' }; })
        .then(function (data) { data._status = res.status; return data; });
    }).catch(function (err) {
      clearTimeout(timer);
      var msg = err && err.name === 'AbortError'
        ? 'This is taking too long. Please try again in a moment.'
        : 'Could not reach the server. Is XAMPP (Apache) running?';
      return { ok: false, error: msg, _status: 0 };
    });
  }

  function renderLesson(lesson) {
    var c = lesson.content || {};
    var card = el('article', 'ai-card');

    var meta = el('div', 'ai-meta');
    meta.appendChild(el('span', 'ai-chip', lesson.domain_label || ''));
    meta.appendChild(el('span', 'ai-chip ai-chip-level', lesson.difficulty || ''));
    if (c.estimated_minutes) { meta.appendChild(el('span', 'ai-chip ai-chip-time', c.estimated_minutes + ' min')); }
    card.appendChild(meta);

    card.appendChild(el('h3', 'ai-title', lesson.title));
    if (c.introduction) { card.appendChild(el('p', '', c.introduction)); }

    if (Array.isArray(c.key_insights) && c.key_insights.length) {
      card.appendChild(el('h4', '', 'Key Insights'));
      var ul = el('ul');
      c.key_insights.forEach(function (t) { ul.appendChild(el('li', '', t)); });
      card.appendChild(ul);
    }
    if (c.try_this) {
      card.appendChild(el('h4', '', 'Try This'));
      card.appendChild(el('p', '', c.try_this));
    }
    if (c.reflection_question) {
      card.appendChild(el('h4', '', 'Reflect'));
      card.appendChild(el('p', 'ai-reflect', c.reflection_question));
    }

    var done = el('button', 'lp-btn ai-done', lesson.completed ? 'Completed ✔' : 'Mark as Completed ✔');
    done.type = 'button';
    done.disabled = !!lesson.completed;
    done.addEventListener('click', function () {
      done.disabled = true;
      request('POST', { action: 'complete', lesson_id: lesson.lesson_id }).then(function (data) {
        if (data.ok) {
          done.textContent = 'Completed ✔';
        } else {
          done.disabled = false;
          setStatus(data.error || 'Could not save your progress.', 'error');
        }
      });
    });
    card.appendChild(done);
    return card;
  }

  function renderLessons(lessons) {
    listEl.textContent = '';
    hasLessons = Array.isArray(lessons) && lessons.length > 0;
    if (hasLessons) {
      lessons.forEach(function (l) { listEl.appendChild(renderLesson(l)); });
    }
  }

  function loadExisting() {
    setBusy(false);
    request('GET').then(function (data) {
      if (!data.ok) {
        setStatus(data._status === 401 ? 'Please log in to see your personalised lessons.' : (data.error || ''), data._status === 401 ? 'info' : 'error');
        return;
      }
      if (!data.has_assessment) {
        setStatus('Complete the EQ assessment first to unlock lessons personalised to your results.', 'info');
        return;
      }
      renderLessons(data.lessons);
      setBusy(false);
      if (!hasLessons) { setStatus('No lessons yet. Press "Get AI Lessons" to create some for your latest results.', 'info'); }
    });
  }

  btn.addEventListener('click', function () {
    if (busy) { return; }
    setBusy(true);
    setStatus('Reading your latest results and writing your lessons. This can take up to a minute…', 'info');
    request('POST', { action: 'generate', regenerate: hasLessons }, 90000).then(function (data) {
      if (data.ok) {
        renderLessons(data.lessons);
        setBusy(false);
        setStatus(data.cached ? 'Showing the lessons already created for your latest results.' : 'Your new lessons are ready.', 'ok');
      } else {
        setBusy(false);
        setStatus(data.error || 'Something went wrong. Please try again.', 'error');
      }
    });
  });

  loadExisting();
})();
