/* learn-assets-version: 1.3.15 */
/*
 * learn.js — Precision Field Manual interaction kit
 * Zero dependencies. Works over file://, with no network calls.
 *
 * Public surface:
 *   window.LearnKit.init(root?)   idempotent, safe to call more than once
 *   window.LearnKit.version
 *
 * Optional data: window.LEARN_TOPIC (from ../topic-data.js). Every hydration
 * step is a no-op when it is absent, so a hand-written chapter keeps working.
 */
(function () {
  'use strict';

  var doc = document;
  var THEME_KEY = 'learn-theme';
  var HTML_NS = 'http://www.w3.org/2000/svg';
  var docBound = false;

  /* ---------------------------------------------------------------- */
  /* Tiny helpers                                                      */
  /* ---------------------------------------------------------------- */

  function all(selector, root) {
    var scope = root && root.querySelectorAll ? root : doc;
    return Array.prototype.slice.call(scope.querySelectorAll(selector));
  }

  function one(selector, root) {
    var scope = root && root.querySelector ? root : doc;
    return scope.querySelector(selector);
  }

  function el(tag, className, text) {
    var node = doc.createElement(tag);
    if (className) node.className = className;
    if (text != null) node.textContent = String(text);
    return node;
  }

  function clamp(value, min, max) {
    var n = Number(value);
    if (!isFinite(n)) n = min;
    return Math.min(max, Math.max(min, n));
  }

  function pad2(value) {
    var n = String(value == null ? '' : value);
    return n.length < 2 ? '0' + n : n;
  }

  function ready(node) {
    if (!node || node.dataset.learnReady) return false;
    node.dataset.learnReady = 'true';
    return true;
  }

  function isTyping(node) {
    if (!node || !node.tagName) return false;
    var tag = node.tagName.toLowerCase();
    if (tag === 'input' || tag === 'textarea' || tag === 'select') return true;
    return node.isContentEditable === true;
  }

  function nextFrame(fn) {
    if (typeof window.requestAnimationFrame === 'function') return window.requestAnimationFrame(fn);
    return window.setTimeout(fn, 16);
  }

  function motionBehavior() {
    return window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth';
  }

  /* ---------------------------------------------------------------- */
  /* Icons: one stroke, one weight, drawn on a 16x16 grid              */
  /* ---------------------------------------------------------------- */

  var ICONS = {
    'chevron-left': [['path', { d: 'M10 3.5 5.5 8 10 12.5' }]],
    'chevron-right': [['path', { d: 'M6 3.5 10.5 8 6 12.5' }]],
    'chevron-down': [['path', { d: 'M4 6.5 8 10.5 12 6.5' }]],
    prev: [['path', { d: 'M10 3.5 5.5 8 10 12.5' }]],
    next: [['path', { d: 'M6 3.5 10.5 8 6 12.5' }]],
    'chevron-down': [['path', { d: 'M3.5 6 8 10.5 12.5 6' }]],
    check: [['path', { d: 'M3 8.5 6.5 12 13 4.5' }]],
    x: [['path', { d: 'M4 4l8 8M12 4l-8 8' }]],
    copy: [
      ['rect', { x: '5.5', y: '5.5', width: '7.5', height: '7.5', rx: '1' }],
      ['path', { d: 'M10.5 5.5v-2.2a.8.8 0 0 0-.8-.8H3.2a.8.8 0 0 0-.8.8v6.5a.8.8 0 0 0 .8.8H5.5' }],
    ],
    sun: [
      ['circle', { cx: '8', cy: '8', r: '3' }],
      ['path', { d: 'M8 1.5v1.5M8 13v1.5M1.5 8H3M13 8h1.5M3.4 3.4l1.1 1.1M11.5 11.5l1.1 1.1M12.6 3.4l-1.1 1.1M4.5 11.5l-1.1 1.1' }],
    ],
    moon: [['path', { d: 'M13 9.6A5.4 5.4 0 0 1 6.4 3a5.4 5.4 0 1 0 6.6 6.6z' }]],
    search: [
      ['circle', { cx: '7', cy: '7', r: '4.2' }],
      ['path', { d: 'M10.2 10.2 13.5 13.5' }],
    ],
    target: [
      ['circle', { cx: '8', cy: '8', r: '5.2' }],
      ['circle', { cx: '8', cy: '8', r: '1.6' }],
    ],
    bulb: [
      ['path', { d: 'M8 2.4a3.6 3.6 0 0 0-2.1 6.5v1.6h4.2V8.9A3.6 3.6 0 0 0 8 2.4z' }],
      ['path', { d: 'M6.5 13.2h3' }],
    ],
    alert: [
      ['path', { d: 'M8 2.8 13.4 12.8H2.6z' }],
      ['path', { d: 'M8 6.6v2.8M8 11.4v.4' }],
    ],
    book: [
      ['path', { d: 'M2.8 4.2c1.8-.8 3.5-.8 5.2 0v8.2c-1.7-.8-3.4-.8-5.2 0z' }],
      ['path', { d: 'M13.2 4.2c-1.8-.8-3.5-.8-5.2 0v8.2c1.7-.8 3.4-.8 5.2 0z' }],
    ],
    layers: [
      ['path', { d: 'M8 2.8 13.3 6 8 9.2 2.7 6z' }],
      ['path', { d: 'M2.7 9.2 8 12.4l5.3-3.2' }],
    ],
    sliders: [
      ['path', { d: 'M2.5 5h11M2.5 11h11' }],
      ['circle', { cx: '6', cy: '5', r: '1.6' }],
      ['circle', { cx: '10.5', cy: '11', r: '1.6' }],
    ],
    'arrow-right': [['path', { d: 'M2.5 8h10M9 4.5 12.5 8 9 11.5' }]],
    clock: [
      ['circle', { cx: '8', cy: '8', r: '5.2' }],
      ['path', { d: 'M8 4.8V8l2.2 1.5' }],
    ],
    flag: [['path', { d: 'M4 13.5V3.2c2.6-1.1 5.4-.4 8-1v7.2c-2.6.6-5.4-.1-8 1' }]],
    'sidebar-left': [
      ['rect', { x: '2', y: '2.8', width: '12', height: '10.4', rx: '1.2' }],
      ['path', { d: 'M6.2 2.8v10.4' }],
    ],
    'sidebar-right': [
      ['rect', { x: '2', y: '2.8', width: '12', height: '10.4', rx: '1.2' }],
      ['path', { d: 'M9.8 2.8v10.4' }],
    ],
    dot: [['circle', { cx: '8', cy: '8', r: '1.4', fill: 'currentColor', stroke: 'none' }]],
  };

  function icon(name, size) {
    var svg = doc.createElementNS(HTML_NS, 'svg');
    var spec = ICONS[name] || ICONS.dot;
    svg.setAttribute('class', 'icon icon-' + name);
    svg.setAttribute('viewBox', '0 0 16 16');
    svg.setAttribute('width', String(size || 16));
    svg.setAttribute('height', String(size || 16));
    svg.setAttribute('fill', 'none');
    svg.setAttribute('stroke', 'currentColor');
    svg.setAttribute('stroke-width', '1.5');
    svg.setAttribute('stroke-linecap', 'round');
    svg.setAttribute('stroke-linejoin', 'round');
    svg.setAttribute('aria-hidden', 'true');
    svg.setAttribute('focusable', 'false');
    spec.forEach(function (pair) {
      var node = doc.createElementNS(HTML_NS, pair[0]);
      Object.keys(pair[1]).forEach(function (key) {
        node.setAttribute(key, pair[1][key]);
      });
      svg.appendChild(node);
    });
    return svg;
  }

  /* ---------------------------------------------------------------- */
  /* Clipboard                                                         */
  /* ---------------------------------------------------------------- */

  function fallbackCopy(text) {
    return new Promise(function (resolve) {
      var area = doc.createElement('textarea');
      area.value = text;
      area.setAttribute('readonly', '');
      area.setAttribute('aria-hidden', 'true');
      area.style.position = 'fixed';
      area.style.top = '-1000px';
      area.style.opacity = '0';
      doc.body.appendChild(area);
      area.select();
      var copied = false;
      try {
        copied = doc.execCommand('copy') === true;
      } catch (err) {
        copied = false;
      }
      doc.body.removeChild(area);
      resolve(copied);
    });
  }

  function copyText(text) {
    var attempt = null;
    try {
      if (navigator.clipboard && typeof navigator.clipboard.writeText === 'function') {
        attempt = navigator.clipboard.writeText(String(text));
      }
    } catch (err) {
      attempt = null;
    }
    if (attempt && typeof attempt.then === 'function') {
      return attempt.then(function () { return true; }, function () { return fallbackCopy(text); });
    }
    return fallbackCopy(text);
  }

  function selectNodeText(node) {
    if (!node || !window.getSelection || !doc.createRange) return false;
    try {
      var range = doc.createRange();
      range.selectNodeContents(node);
      var selection = window.getSelection();
      selection.removeAllRanges();
      selection.addRange(range);
      return true;
    } catch (err) {
      return false;
    }
  }

  function flashLabel(node, label, doneLabel) {
    if (!node) return;
    var target = node.querySelector('[data-copy-label]') || node;
    var original = target.textContent;
    node.classList.add('is-copied');
    node.setAttribute('data-state', 'copied');
    target.textContent = label;
    window.setTimeout(function () {
      target.textContent = doneLabel != null ? doneLabel : original;
      node.classList.remove('is-copied');
      node.setAttribute('data-state', 'idle');
    }, 1400);
  }

  /* ---------------------------------------------------------------- */
  /* Theme                                                             */
  /* ---------------------------------------------------------------- */

  function storedTheme() {
    try {
      var value = window.localStorage.getItem(THEME_KEY);
      return value === 'dark' || value === 'light' ? value : null;
    } catch (err) {
      return null;
    }
  }

  function systemTheme() {
    try {
      if (window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches) return 'dark';
    } catch (err) {
      /* no media queries: fall through */
    }
    return 'light';
  }

  function currentTheme() {
    return doc.documentElement.getAttribute('data-theme') || storedTheme() || systemTheme();
  }

  function applyTheme(theme, announce) {
    var next = theme === 'dark' ? 'dark' : 'light';
    doc.documentElement.setAttribute('data-theme', next);
    doc.documentElement.style.colorScheme = next;
    all('[data-theme-toggle]').forEach(function (button) {
      button.setAttribute('aria-pressed', String(next === 'dark'));
      button.setAttribute('aria-label', next === 'dark' ? 'Switch to light theme' : 'Switch to dark theme');
      button.setAttribute('title', next === 'dark' ? 'Switch to light theme' : 'Switch to dark theme');
      var label = button.querySelector('[data-theme-label]');
      if (label) label.textContent = next === 'dark' ? 'Light' : 'Dark';
      var slot = button.querySelector('[data-theme-icon]');
      if (slot) {
        slot.textContent = '';
        slot.appendChild(icon(next === 'dark' ? 'sun' : 'moon', 16));
      }
    });
    if (announce) {
      doc.dispatchEvent(new CustomEvent('learn:themechange', { detail: { theme: next }, bubbles: true }));
    }
  }

  function setTheme(theme) {
    try {
      window.localStorage.setItem(THEME_KEY, theme === 'dark' ? 'dark' : 'light');
    } catch (err) {
      /* private mode: the visual change still applies */
    }
    applyTheme(theme, true);
  }

  function initTheme() {
    applyTheme(storedTheme() || systemTheme(), false);
    if (doc.documentElement.dataset.learnThemeBound) return;
    doc.documentElement.dataset.learnThemeBound = 'true';

    doc.addEventListener('click', function (event) {
      var button = event.target && event.target.closest ? event.target.closest('[data-theme-toggle]') : null;
      if (!button) return;
      event.preventDefault();
      setTheme(currentTheme() === 'dark' ? 'light' : 'dark');
    });

    try {
      var media = window.matchMedia ? window.matchMedia('(prefers-color-scheme: dark)') : null;
      if (media && typeof media.addEventListener === 'function') {
        media.addEventListener('change', function () {
          if (!storedTheme()) applyTheme(systemTheme(), true);
        });
      }
    } catch (err) {
      /* older engines without a media listener still get the initial theme */
    }
  }

  /* ---------------------------------------------------------------- */
  /* Hydration from window.LEARN_TOPIC                                 */
  /* ---------------------------------------------------------------- */

  function topic() {
    var data = window.LEARN_TOPIC;
    return data && typeof data === 'object' ? data : null;
  }

  function normKey(value) {
    return String(value == null ? '' : value)
      .toLowerCase()
      .trim()
      .replace(/[-_\s]+/g, ' ');
  }

  function findGloss(topicData, name) {
    if (!topicData || !Array.isArray(topicData.glossary) || !name) return '';
    var key = normKey(name);
    for (var i = 0; i < topicData.glossary.length; i += 1) {
      var entry = topicData.glossary[i] || {};
      if (normKey(entry.term) === key) return String(entry.definition || '');
    }
    return '';
  }

  function hydrateTerms(root, topicData) {
    all('.term[data-term]', root).forEach(function (term) {
      if (!term.hasAttribute('data-definition')) {
        var definition = findGloss(topicData, term.getAttribute('data-term'));
        if (definition) term.setAttribute('data-definition', definition);
      }
      var isButton = term.tagName && term.tagName.toLowerCase() === 'button';
      if (!isButton && !term.hasAttribute('role')) term.setAttribute('role', 'button');
      if (!term.hasAttribute('tabindex')) term.setAttribute('tabindex', '0');
      if (!term.hasAttribute('aria-expanded')) term.setAttribute('aria-expanded', 'false');
    });
  }

  function chapterHref(chapter) {
    var num = chapter.num != null ? chapter.num : '';
    var file = String(chapter.file || '').trim().replace(/\\/g, '/');
    if (!file) file = 'lessons/' + (num ? pad2(num) + '-' : '') + (chapter.slug || '') + '.html';
    file = file.replace(/^\.\//, '').replace(/^\/+/, '');
    if (file.indexOf('../') !== 0 && file.indexOf('lessons/') !== 0) file = 'lessons/' + file;
    return '../' + file;
  }

  function renderChapters(host, topicData) {
    var chapters = Array.isArray(topicData.chapters) ? topicData.chapters : null;
    if (!chapters || !chapters.length) return;
    var current = String((doc.body && doc.body.dataset && doc.body.dataset.chapterNum) || topicData.current_chapter || '');
    var currentNumber = parseInt(current, 10);
    var list = el('ol', 'chapter-list');
    chapters.forEach(function (chapter) {
      if (!chapter) return;
      var num = chapter.num != null ? chapter.num : '';
      var chapterNumber = parseInt(num, 10);
      var active = String(num) === current ||
        (isFinite(currentNumber) && isFinite(chapterNumber) && currentNumber === chapterNumber);
      var item = el('li', 'chapter-item' + (active ? ' is-current' : ''));
      var label = chapter.title || chapter.slug || 'Chapter';
      if (chapter.status === 'planned') {
        var planned = el('span', 'chapter-link is-planned');
        planned.setAttribute('data-chapter-status', 'planned');
        planned.appendChild(el('span', 'chapter-num', num !== '' ? pad2(num) : ''));
        planned.appendChild(el('span', 'chapter-title', label));
        planned.appendChild(el('span', 'chapter-state', 'Planned'));
        item.appendChild(planned);
        list.appendChild(item);
        return;
      }
      var link = doc.createElement('a');
      link.className = 'chapter-link' + (active ? ' is-active' : '');
      link.setAttribute('href', chapterHref(chapter));
      if (active) link.setAttribute('aria-current', 'page');
      var index = el('span', 'chapter-num', num !== '' ? pad2(num) : '');
      var title = el('span', 'chapter-title', label);
      link.appendChild(index);
      link.appendChild(title);
      if (chapter.status === 'read' || chapter.status === 'completed') {
        var mark = el('span', 'chapter-state');
        mark.setAttribute('aria-hidden', 'true');
        mark.appendChild(icon('check', 14));
        link.appendChild(mark);
        link.appendChild(el('span', 'sr-only', ' (Completed)'));
      }
      link.addEventListener('click', function () {
        if (railState.tier === 'compact' && !railState.leftCollapsed) {
          setRailState('left', true, { restoreFocus: false });
        }
      });
      item.appendChild(link);
      list.appendChild(item);
    });
    host.textContent = '';
    host.appendChild(list);
  }

  function buildNavSlot(chapter, dir) {
    if (!chapter) return el('div', 'chapter-nav-spacer');
    var labelText = (chapter.num != null ? pad2(chapter.num) + ' · ' : '') +
      (chapter.title || chapter.slug || 'Chapter');
    if (chapter.status === 'planned') {
      var planned = el('div', 'chapter-nav-link is-planned');
      planned.setAttribute('data-nav', dir);
      planned.appendChild(el('span', 'chapter-nav-dir', dir === 'prev' ? 'Previous (planned)' : 'Up next (after checkpoint)'));
      planned.appendChild(el('span', 'chapter-nav-title', labelText));
      return planned;
    }
    var link = doc.createElement('a');
    link.className = 'chapter-nav-link';
    link.setAttribute('data-nav', dir);
    link.setAttribute('href', chapterHref(chapter));
    var dirSpan = el('span', 'chapter-nav-dir');
    if (dir === 'prev') {
      dirSpan.appendChild(icon('prev', 14));
      dirSpan.appendChild(el('span', null, 'Previous chapter'));
    } else {
      dirSpan.appendChild(el('span', null, 'Next chapter'));
      dirSpan.appendChild(icon('next', 14));
    }
    link.appendChild(dirSpan);
    link.appendChild(el('span', 'chapter-nav-title', labelText));
    return link;
  }

  function renderChapterNav(host, topicData) {
    if (!host) return;
    if (!topicData || !Array.isArray(topicData.chapters) || !topicData.chapters.length) return;
    var chapters = topicData.chapters;
    var current = String((doc.body && doc.body.dataset && doc.body.dataset.chapterNum) || topicData.current_chapter || '');
    if (!current) return;
    var currentNumber = parseInt(current, 10);
    var idx = -1;
    for (var i = 0; i < chapters.length; i += 1) {
      var chapter = chapters[i];
      if (!chapter) continue;
      var chapterNumber = parseInt(chapter.num, 10);
      if (String(chapter.num) === current ||
          (isFinite(currentNumber) && isFinite(chapterNumber) && currentNumber === chapterNumber)) {
        idx = i;
        break;
      }
    }
    if (idx < 0) return;
    var pager = el('nav', 'chapter-pager');
    pager.setAttribute('aria-label', 'Chapter pagination');
    pager.appendChild(buildNavSlot(chapters[idx - 1], 'prev'));
    pager.appendChild(buildNavSlot(chapters[idx + 1], 'next'));
    var footLinks = el('div', 'chapter-foot-links');
    var refLink = doc.createElement('a');
    refLink.setAttribute('href', '../reference/index.html');
    refLink.textContent = 'Reference manual';
    var allLink = doc.createElement('a');
    allLink.setAttribute('href', '../../index.html');
    allLink.textContent = 'All topics';
    footLinks.appendChild(refLink);
    footLinks.appendChild(allLink);
    host.textContent = '';
    host.appendChild(pager);
    host.appendChild(footLinks);
  }

  function renderSubskills(host, topicData) {
    var skills = Array.isArray(topicData.subskills) ? topicData.subskills : null;
    if (!skills || !skills.length) return;
    var list = el('ul', 'skill-list');
    skills.forEach(function (skill) {
      if (!skill) return;
      var level = clamp(skill.level, 0, 5);
      var target = clamp(skill.target_level != null ? skill.target_level : 4, 1, 5);
      var item = el('li', 'skill' + (skill.rusty ? ' is-rusty' : ''));
      item.setAttribute('data-subskill', String(skill.id || skill.name || 'skill'));
      item.setAttribute('data-level', String(level));
      item.setAttribute('data-target', String(target));

      var head = el('div', 'skill-head');
      head.appendChild(el('span', 'skill-name', skill.name || skill.id || 'Subskill'));
      if (skill.rusty) {
        var badge = el('span', 'badge badge-rusty');
        badge.setAttribute('data-rusty-badge', '');
        badge.appendChild(icon('alert', 12));
        badge.appendChild(el('span', null, 'Rusty'));
        head.appendChild(badge);
      }
      head.appendChild(el('span', 'skill-level', level + '/5'));
      item.appendChild(head);

      var meter = el('div', 'meter-bar');
      meter.setAttribute('role', 'meter');
      meter.setAttribute('aria-valuemin', '0');
      meter.setAttribute('aria-valuemax', '5');
      meter.setAttribute('aria-valuenow', String(level));
      meter.setAttribute('aria-label', (skill.name || 'Subskill') + ' mastery');
      var fill = el('div', 'meter-fill' + (skill.rusty ? ' is-rusty' : ''));
      fill.setAttribute('data-meter-fill', '');
      fill.style.width = level * 20 + '%';
      meter.appendChild(fill);
      item.appendChild(meter);

      if (skill.notes) item.appendChild(el('p', 'skill-note', skill.notes));
      list.appendChild(item);
    });
    host.textContent = '';
    host.appendChild(list);
  }

  function activeChapter(topicData) {
    var chapters = topicData && Array.isArray(topicData.chapters) ? topicData.chapters : null;
    if (!chapters || !chapters.length) return null;
    var i;
    for (i = 0; i < chapters.length; i += 1) {
      if (chapters[i] && String(chapters[i].status || '') === 'in_progress') return chapters[i];
    }
    for (i = 0; i < chapters.length; i += 1) {
      var chapter = chapters[i];
      if (!chapter) continue;
      var status = String(chapter.status || '');
      if (status !== 'completed' && status !== 'read' && status !== 'planned') return chapter;
    }
    var fallback = null;
    for (i = 0; i < chapters.length; i += 1) {
      var candidate = chapters[i];
      if (!candidate) continue;
      if (String(candidate.status || '') !== 'planned') fallback = candidate;
    }
    return fallback || chapters[0];
  }

  function pathSlug() {
    try {
      var path = String(window.location.pathname || '').replace(/\\/g, '/');
      var parts = path.split('/').filter(Boolean);
      var file = parts.length ? parts[parts.length - 1] : '';
      var slug = file.replace(/\.html?$/i, '');
      var parent = parts.length > 1 ? parts[parts.length - 2] : '';
      if (parent === 'reference' || parent === 'lessons' || parent === 'hub') {
        return parts.length > 2 ? String(parts[parts.length - 3]) : parent;
      }
      if (slug === 'index' || slug === '') return parent;
      return slug.replace(/^\d+[-_]/, '');
    } catch (e) {
      return '';
    }
  }

  function originKey(topicData) {
    var slug = topicData && topicData.slug ? String(topicData.slug) : pathSlug();
    return 'learn-ref-origin:' + slug;
  }

  function lessonOrigin(topicData) {
    if (!one('[data-surface="lesson"]')) return null;
    var filename = '';
    try {
      var path = decodeURIComponent(String(window.location.pathname || '').replace(/\\/g, '/'));
      var parts = path.split('/');
      filename = parts[parts.length - 1] || '';
    } catch (e) {
      filename = '';
    }
    if (!filename || /^index\.html?$/i.test(filename)) return null;

    var numRaw = doc.body && doc.body.dataset && doc.body.dataset.chapterNum != null && doc.body.dataset.chapterNum !== ''
      ? doc.body.dataset.chapterNum
      : (topicData && topicData.current_chapter != null ? topicData.current_chapter : '');

    var chapters = topicData && Array.isArray(topicData.chapters) ? topicData.chapters : null;
    if (numRaw === '' && chapters) {
      for (var i = 0; i < chapters.length; i += 1) {
        var match = chapters[i];
        if (!match) continue;
        var matchFile = chapterHref(match).split(/[?#]/)[0].slice('../lessons/'.length);
        if (matchFile === filename) { numRaw = match.num; break; }
      }
    }
    if (numRaw === '' || numRaw == null) {
      var digits = filename.match(/^(\d+)/);
      if (digits) numRaw = digits[1];
    }
    var num = parseInt(numRaw, 10);

    var chapter = null;
    if (chapters) {
      for (var j = 0; j < chapters.length; j += 1) {
        var candidate = chapters[j];
        if (!candidate) continue;
        var candidateNum = parseInt(candidate.num, 10);
        var candidateFile = chapterHref(candidate).split(/[?#]/)[0].slice('../lessons/'.length);
        if ((isFinite(num) && isFinite(candidateNum) && num === candidateNum) || candidateFile === filename) {
          chapter = candidate;
          break;
        }
      }
    }

    var title = chapter ? String(chapter.title || chapter.slug || '') : '';
    if (!title) title = filename.replace(/\.html?$/i, '').replace(/^\d+[-_]/, '').replace(/[-_]+/g, ' ');
    if (!title) title = 'Chapter';

    var activeLink = one('[data-outline-link].is-active');
    var activeHash = activeLink ? (activeLink.getAttribute('href') || '') : '';
    if (activeHash.charAt(0) !== '#') activeHash = '';
    var label = isFinite(num) && num >= 0
      ? 'Back to Ch ' + pad2(num) + ': ' + title
      : 'Back to ' + title;
    return { href: '../lessons/' + filename + activeHash, label: label };
  }

  function saveLessonOrigin(topicData) {
    var origin = lessonOrigin(topicData);
    if (!origin) return;
    writeSession(originKey(topicData), JSON.stringify(origin));
  }

  function parseStoredOrigin(raw) {
    if (!raw) return null;
    try {
      var parsed = JSON.parse(raw);
      return parsed && typeof parsed === 'object' ? parsed : null;
    } catch (e) {
      return null;
    }
  }

  function validOrigin(parsed, topicData) {
    if (!parsed || typeof parsed !== 'object') return null;
    var href = String(parsed.href || '').trim();
    var label = String(parsed.label || '').trim();
    if (href.indexOf('../lessons/') !== 0) return null;
    var base = href.slice('../lessons/'.length).split(/[?#]/)[0];
    if (!base || base.indexOf('/') !== -1 || base.indexOf('\\') !== -1 || base.indexOf('..') !== -1) return null;
    var chapters = topicData && Array.isArray(topicData.chapters) ? topicData.chapters : null;
    if (chapters && chapters.length) {
      var matched = false;
      for (var i = 0; i < chapters.length; i += 1) {
        var chapter = chapters[i];
        if (!chapter || chapter.status === 'planned') continue;
        if (chapterHref(chapter).split(/[?#]/)[0] === '../lessons/' + base) {
          matched = true;
          break;
        }
      }
      if (!matched) return null;
    }
    return { href: href, label: label || 'Back to lessons' };
  }

  function readSavedOrigin(topicData) {
    var key = originKey(topicData);
    var origin = validOrigin(parseStoredOrigin(readSession(key)), topicData);
    if (origin) return origin;
    if (topicData && topicData.slug) return null;
    try {
      for (var i = 0; i < window.sessionStorage.length; i += 1) {
        var candidateKey = window.sessionStorage.key(i);
        if (!candidateKey || candidateKey.indexOf('learn-ref-origin:') !== 0) continue;
        var candidate = validOrigin(parseStoredOrigin(readSession(candidateKey)), topicData);
        if (candidate) return candidate;
      }
    } catch (e) {}
    return null;
  }

  function initRefOrigin(scope, topicData) {
    if (!one('[data-surface="lesson"]', scope)) return;
    saveLessonOrigin(topicData);
    if (doc.documentElement.dataset.learnOriginClickBound === 'true') return;
    doc.documentElement.dataset.learnOriginClickBound = 'true';
    doc.addEventListener('click', function (event) {
      if (!one('[data-surface="lesson"]')) return;
      var target = event.target;
      var link = target && target.closest ? target.closest('a[href]') : null;
      if (!link) return;
      var href = link.getAttribute('href') || '';
      if (href.indexOf('reference/index.html') === -1) return;
      saveLessonOrigin(topic());
    }, true);
  }

  function hydrateBackToLesson(scope, topicData) {
    var origin = readSavedOrigin(topicData);
    var href;
    var label;
    if (origin) {
      href = origin.href;
      label = origin.label;
    } else {
      var chapter = activeChapter(topicData);
      if (!chapter) return;
      href = chapterHref(chapter);
      var num = chapter.num != null && String(chapter.num) !== '' ? 'Ch ' + pad2(chapter.num) + ': ' : '';
      label = 'Back to ' + num + (chapter.title || chapter.slug || 'Chapter');
    }

    all('[data-hydrate="back-to-lesson"]', scope).forEach(function (host) {
      var link = host.tagName && host.tagName.toLowerCase() === 'a' ? host : one('a', host);
      if (!link) {
        link = doc.createElement('a');
        host.textContent = '';
        host.appendChild(link);
      }
      link.setAttribute('href', href);
      var slot = one('[data-back-label]', link);
      if (slot) {
        slot.textContent = label;
      } else {
        var last = link.lastChild;
        if (last && last.nodeType === 3) {
          last.textContent = label;
        } else {
          var fallback = el('span', 'back-label', label);
          fallback.setAttribute('data-back-label', '');
          link.appendChild(fallback);
        }
      }
    });

    all('[data-surface="reference"] .crumb-topic, [data-hydrate="back-to-lesson-crumb"]', scope).forEach(function (crumb) {
      if (crumb.tagName && crumb.tagName.toLowerCase() === 'a') {
        crumb.setAttribute('href', href);
        crumb.setAttribute('title', label);
        return;
      }
      var anchor = doc.createElement('a');
      anchor.className = crumb.className || 'crumb-topic';
      anchor.setAttribute('href', href);
      anchor.setAttribute('title', label);
      if (crumb.hasAttribute('data-hydrate')) anchor.setAttribute('data-hydrate', crumb.getAttribute('data-hydrate'));
      anchor.textContent = crumb.textContent;
      if (crumb.parentNode) crumb.parentNode.replaceChild(anchor, crumb);
    });
  }

  function hydrateTopic(root, topicData) {
    if (!topicData) return;
    var scope = root && root.querySelectorAll ? root : doc;
    var chapters = one('[data-hydrate="chapters"]', scope);
    if (chapters) renderChapters(chapters, topicData);
    var skills = one('[data-hydrate="subskills"]', scope);
    if (skills) renderSubskills(skills, topicData);
    all('[data-hydrate="chapter-nav"]', scope).forEach(function (host) {
      renderChapterNav(host, topicData);
    });

    var title = one('[data-hydrate="title"]', scope);
    if (title && topicData.title) title.textContent = String(topicData.title);
    var horizon = one('[data-hydrate="horizon"]', scope);
    if (horizon && topicData.horizon) horizon.textContent = String(topicData.horizon);
    var mission = one('[data-hydrate="mission"]', scope);
    if (mission && topicData.mission) mission.textContent = String(topicData.mission);

    var count = one('[data-hydrate="chapter-count"]', scope) || one('.topbar-count', scope);
    if (count && Array.isArray(topicData.chapters) && topicData.chapters.length) {
      var currentRaw = String((doc.body && doc.body.dataset && doc.body.dataset.chapterNum) || topicData.current_chapter || '');
      var currentNum = parseInt(currentRaw, 10);
      if (!isFinite(currentNum) || currentNum < 0) currentNum = 0;
      count.textContent = (count.classList && count.classList.contains('crumb-now') ? 'Chapter ' : '') +
        pad2(currentNum) + ' / ' + pad2(topicData.chapters.length);
    }

    var masteryAvg = one('[data-mastery-avg]', scope);
    var masteryDot = one('[data-mastery-rusty]', scope);
    if (masteryAvg && Array.isArray(topicData.subskills)) {
      var subs = topicData.subskills;
      var total = 0;
      var anyRusty = false;
      subs.forEach(function (s) {
        if (!s) return;
        total += clamp(s.level, 0, 5);
        if (s.rusty) anyRusty = true;
      });
      var avg = subs.length ? (total / subs.length).toFixed(1) : '0.0';
      masteryAvg.textContent = avg + ' / 5';
      if (masteryDot) masteryDot.hidden = !anyRusty;
    }

    var track = one('[data-hydrate="track-meta"]', scope);
    if (track) {
      var horizonLabel = topicData.horizon_label || topicData.horizon || '';
      if (horizonLabel) track.textContent = String(horizonLabel) + ' track';
    }

    hydrateBackToLesson(scope, topicData);
  }

  /* ---------------------------------------------------------------- */
  /* Stepper                                                           */
  /* ---------------------------------------------------------------- */

  function initSteppers(root) {
    all('.learn-stepper', root).forEach(function (stepper) {
      if (!ready(stepper)) return;
      var steps = all('[data-step]', stepper);
      if (!steps.length) return;
      var status = one('[data-stepper-status]', stepper);
      var prev = one('[data-stepper-prev]', stepper);
      var next = one('[data-stepper-next]', stepper);
      var index = 0;
      var autoLabel = !stepper.hasAttribute('aria-label');
      stepper.setAttribute('tabindex', stepper.getAttribute('tabindex') || '0');
      if (status && !status.getAttribute('aria-live')) status.setAttribute('aria-live', 'polite');

      function focusNav(node) {
        if (!node || node.disabled === true || typeof node.focus !== 'function') return;
        node.focus();
      }

      function render() {
        steps.forEach(function (step, i) {
          var active = i === index;
          step.hidden = !active;
          step.classList.toggle('is-active', active);
        });
        if (status) status.textContent = 'STEP ' + pad2(index + 1) + ' / ' + pad2(steps.length);
        var atStart = index <= 0;
        var atEnd = index >= steps.length - 1;
        if (prev) {
          if (atStart && doc.activeElement === prev) focusNav(next || stepper);
          prev.disabled = atStart;
        }
        if (next) {
          if (atEnd && doc.activeElement === next) focusNav(prev || stepper);
          next.disabled = atEnd;
        }
        if (autoLabel) stepper.setAttribute('aria-label', 'Step ' + (index + 1) + ' of ' + steps.length);
      }

      function go(delta) {
        var nextIndex = clamp(index + delta, 0, steps.length - 1);
        if (nextIndex === index) return;
        index = nextIndex;
        stepper.dataset.stepperInteracted = 'true';
        render();
        stepper.dispatchEvent(new CustomEvent('learn:step', { detail: { index: index, total: steps.length }, bubbles: true }));
      }

      if (prev) prev.addEventListener('click', function (event) { event.preventDefault(); go(-1); });
      if (next) next.addEventListener('click', function (event) { event.preventDefault(); go(1); });
      stepper.addEventListener('keydown', function (event) {
        if (isTyping(event.target)) return;
        if (event.key === 'ArrowLeft') { event.preventDefault(); go(-1); }
        if (event.key === 'ArrowRight') { event.preventDefault(); go(1); }
      });
      render();
    });
  }

  /* ---------------------------------------------------------------- */
  /* Predict before reveal                                             */
  /* ---------------------------------------------------------------- */

  function initPredicts(root) {
    all('.learn-predict', root).forEach(function (widget) {
      if (!ready(widget)) return;
      var input = one('[data-predict-input]', widget);
      var submit = one('[data-predict-submit]', widget);
      var echo = one('[data-predict-echo]', widget);
      var answer = one('[data-predict-answer]', widget);
      if (input && !input.getAttribute('aria-label') && !input.getAttribute('aria-labelledby')) {
        input.setAttribute('aria-label', 'Your prediction');
      }
      if (answer) answer.hidden = true;
      if (echo) {
        echo.hidden = true;
        if (!echo.getAttribute('aria-live')) echo.setAttribute('aria-live', 'polite');
      }
      if (answer && !answer.getAttribute('aria-live')) answer.setAttribute('aria-live', 'polite');
      var submitLabel = submit ? (submit.querySelector('[data-predict-label]') || submit) : null;
      var submitLabelText = submitLabel ? submitLabel.textContent : '';
      var revise = null;

      function warnEmpty() {
        var warn = one('[data-predict-warn]', widget);
        if (!warn) {
          warn = el('p', 'predict-warn', 'Write a brief prediction first—or click again to reveal without one.');
          warn.setAttribute('data-predict-warn', '');
          warn.setAttribute('role', 'status');
          if (input && input.parentNode) input.parentNode.insertBefore(warn, input.nextSibling);
          else widget.appendChild(warn);
        }
        warn.hidden = false;
        if (input && typeof input.focus === 'function') input.focus();
      }

      function unlock() {
        widget.removeAttribute('data-locked');
        delete widget.dataset.locked;
        widget.removeAttribute('data-empty-confirmed');
        delete widget.dataset.emptyConfirmed;
        if (input) {
          input.readOnly = false;
          input.removeAttribute('aria-readonly');
          if (typeof input.focus === 'function') input.focus();
        }
        if (submit) {
          submit.disabled = false;
          if (submitLabel) submitLabel.textContent = submitLabelText;
        }
        if (echo) echo.hidden = true;
        if (answer) answer.hidden = true;
        if (revise) revise.hidden = true;
        var warn = one('[data-predict-warn]', widget);
        if (warn) warn.hidden = true;
      }

      function addRevise() {
        if (revise) {
          revise.hidden = false;
          return;
        }
        revise = el('button', 'btn-ghost predict-revise', 'Revise prediction');
        revise.setAttribute('type', 'button');
        revise.setAttribute('data-predict-revise', '');
        revise.addEventListener('click', function (event) {
          event.preventDefault();
          unlock();
        });
        (one('.predict-body', widget) || widget).appendChild(revise);
      }

      function reveal() {
        if (widget.dataset.locked === 'true') return;
        var text = input ? String(input.value || '').trim() : '';
        if (input && !text && widget.dataset.emptyConfirmed !== 'true') {
          widget.dataset.emptyConfirmed = 'true';
          warnEmpty();
          return;
        }
        widget.setAttribute('data-locked', 'true');
        var warn = one('[data-predict-warn]', widget);
        if (warn) warn.hidden = true;
        if (input) {
          input.readOnly = true;
          input.setAttribute('aria-readonly', 'true');
        }
        if (echo) {
          echo.textContent = '';
          echo.appendChild(el('span', 'predict-echo-label', 'Your prediction'));
          echo.appendChild(el('p', 'predict-echo-text', text || '(no prediction written)'));
          echo.hidden = false;
        }
        if (answer) answer.hidden = false;
        if (submit) {
          submit.disabled = true;
          if (submitLabel) submitLabel.textContent = 'Prediction locked';
        }
        addRevise();
        widget.dispatchEvent(new CustomEvent('learn:prediction', { detail: { prediction: text }, bubbles: true }));
      }

      if (submit) submit.addEventListener('click', function (event) { event.preventDefault(); reveal(); });
      widget.addEventListener('keydown', function (event) {
        if (event.key !== 'Enter') return;
        if (!(event.metaKey || event.ctrlKey)) return;
        if (!isTyping(event.target) && event.target !== input) return;
        event.preventDefault();
        reveal();
      });
    });
  }

  /* ---------------------------------------------------------------- */
  /* Quiz: Fisher-Yates, keys bound to the shuffled positions          */
  /* ---------------------------------------------------------------- */

  function shuffle(list) {
    for (var i = list.length - 1; i > 0; i -= 1) {
      var j = Math.floor(Math.random() * (i + 1));
      var swap = list[i];
      list[i] = list[j];
      list[j] = swap;
    }
    return list;
  }

  function decorateOption(option, index) {
    option.setAttribute('data-quiz-key', String(index + 1));
    var keycap = option.querySelector('[data-quiz-key]');
    if (!keycap) {
      keycap = el('span', 'quiz-key');
      keycap.setAttribute('data-quiz-key', '');
      option.appendChild(keycap);
    }
    keycap.setAttribute('aria-hidden', 'true');
    keycap.textContent = String(index + 1);
    if (!option.querySelector('.quiz-state')) {
      var state = el('span', 'quiz-state');
      state.setAttribute('aria-hidden', 'true');
      state.appendChild(icon('check', 16));
      state.appendChild(icon('x', 16));
      option.appendChild(state);
    }
    option.setAttribute('type', 'button');
  }

  function feedbackLead(text, isRight) {
    var raw = String(text == null ? '' : text);
    var pattern = isRight
      ? /^\s*(?:yes\s*[.,;:!\u2014\u2013-]+|correct\s*[\u2014\u2013:-])\s*/i
      : /^\s*(?:no\s*[.,;:!\u2014\u2013-]+|not\s+quite\s*[\u2014\u2013:-])\s*/i;
    return raw.replace(pattern, '');
  }

  function clearQuizMarks(quiz) {
    all('[data-quiz-sr]', quiz).forEach(function (node) {
      if (node.parentNode) node.parentNode.removeChild(node);
    });
    all('[data-quiz-retry]', quiz).forEach(function (node) { node.hidden = true; });
  }

  function resetQuiz(quiz) {
    quiz.removeAttribute('data-answered');
    delete quiz.dataset.answered;
    all('[data-quiz-option]', quiz).forEach(function (option) {
      option.disabled = false;
      option.removeAttribute('aria-disabled');
      option.classList.remove('is-wrong', 'is-correct');
      var aria = option.getAttribute('aria-label');
      if (aria) {
        option.setAttribute('aria-label', aria.replace(/, correct$/, '').replace(/ \((?:Correct answer|Selected — incorrect)\)/g, ''));
      }
    });
    clearQuizMarks(quiz);
    var feedback = one('[data-option-feedback]', quiz);
    if (feedback) {
      feedback.hidden = true;
      feedback.removeAttribute('data-state');
      feedback.textContent = '';
    }
  }

  function ensureRetry(quiz) {
    var retry = one('[data-quiz-retry]', quiz);
    if (retry) return retry;
    retry = el('button', 'btn-ghost quiz-retry', 'Try again');
    retry.setAttribute('type', 'button');
    retry.setAttribute('data-quiz-retry', '');
    retry.hidden = true;
    retry.addEventListener('click', function (event) {
      event.preventDefault();
      resetQuiz(quiz);
    });
    var feedback = one('[data-option-feedback]', quiz);
    if (feedback && feedback.parentNode) feedback.parentNode.insertBefore(retry, feedback.nextSibling);
    else quiz.appendChild(retry);
    return retry;
  }

  function srMark(option, text) {
    var mark = el('span', 'sr-only', text);
    mark.setAttribute('data-quiz-sr', '');
    option.appendChild(mark);
    return mark;
  }

  function answerQuiz(quiz, chosen) {
    if (!quiz || !chosen || quiz.dataset.answered === 'true') return;
    quiz.dataset.answered = 'true';
    var options = all('[data-quiz-option]', quiz);
    var correct = null;
    options.forEach(function (option) {
      if (option.dataset.correct === 'true') correct = option;
      option.disabled = true;
      option.setAttribute('aria-disabled', 'true');
    });
    var isRight = chosen.dataset.correct === 'true';
    var baseLabel = chosen.getAttribute('aria-label') || chosen.textContent;
    chosen.classList.add(isRight ? 'is-correct' : 'is-wrong');
    if (correct && correct !== chosen) correct.classList.add('is-correct');
    if (!isRight) srMark(chosen, ' (Selected — incorrect)');
    if (correct) srMark(correct, ' (Correct answer)');

    var feedback = one('[data-option-feedback]', quiz);
    if (feedback) {
      feedback.hidden = false;
      feedback.setAttribute('data-state', isRight ? 'correct' : 'wrong');
      feedback.textContent = '';
      feedback.appendChild(el('strong', 'feedback-verdict', isRight ? 'Correct' : 'Not quite'));
      var template = one('template[data-feedback-html]', chosen);
      if (template && template.content) {
        var body = el('span', 'feedback-body', ' ');
        body.appendChild(template.content.cloneNode(true));
        var walker = doc.createTreeWalker(body, 4, null);
        var first = walker.nextNode();
        while (first && !String(first.nodeValue || '').trim()) first = walker.nextNode();
        if (first) first.nodeValue = feedbackLead(first.nodeValue, isRight);
        feedback.appendChild(body);
      } else {
        var message = feedbackLead(chosen.getAttribute('data-feedback') || (isRight ? 'That is the right diagnosis.' : 'Not quite — re-check the worked example above and compare how each option handles the constraint.'), isRight);
        feedback.appendChild(el('span', 'feedback-body', ' ' + message));
      }
    }
    var retry = ensureRetry(quiz);
    if (retry) retry.hidden = isRight;
    if (isRight) chosen.setAttribute('aria-label', baseLabel + ', correct');
    quiz.dispatchEvent(new CustomEvent('learn:quizanswered', { detail: { correct: isRight }, bubbles: true }));
  }

  function unansweredQuizzes() {
    return all('.learn-quiz').filter(function (quiz) {
      return quiz.dataset.answered !== 'true' && all('[data-quiz-option]', quiz).length > 0;
    });
  }

  function firstUnansweredQuiz() {
    var quizzes = unansweredQuizzes();
    if (!quizzes.length) return null;
    var viewportH = window.innerHeight || 768;
    for (var i = 0; i < quizzes.length; i += 1) {
      var rect = null;
      try { rect = quizzes[i].getBoundingClientRect(); } catch (err) { rect = null; }
      if (!rect) return quizzes[i];
      if (!(rect.width > 0) && !(rect.height > 0)) continue;
      if (rect.bottom >= -viewportH * 0.5 && rect.top <= viewportH * 1.5) return quizzes[i];
    }
    return quizzes[0];
  }

  function initQuizzes(root) {
    all('.learn-quiz', root).forEach(function (quiz) {
      if (!ready(quiz)) return;
      var options = all('[data-quiz-option]', quiz);
      if (!options.length) return;
      var container = options[0].parentNode || quiz;
      var shuffled = shuffle(options.slice());
      shuffled.forEach(function (option) {
        container.appendChild(option);
      });
      shuffled.forEach(decorateOption);
      quiz.setAttribute('data-quiz-ready', 'true');
      quiz.addEventListener('click', function (event) {
        var option = event.target && event.target.closest ? event.target.closest('[data-quiz-option]') : null;
        if (!option || !quiz.contains(option)) return;
        event.preventDefault();
        answerQuiz(quiz, option);
      });
    });
  }

  /* ---------------------------------------------------------------- */
  /* Compare switcher                                                  */
  /* ---------------------------------------------------------------- */

  function initCompares(root) {
    all('.learn-compare', root).forEach(function (compare) {
      if (!ready(compare)) return;
      var tabs = all('[data-compare-tab]', compare);
      var panels = all('[data-compare-panel]', compare);
      if (tabs.length < 2) return;
      var tablist = one('[role="tablist"]', compare);
      if (tablist && !tablist.getAttribute('aria-label')) tablist.setAttribute('aria-label', 'Compare views');
      tabs.forEach(function (tab, i) {
        var panel = panels[i];
        var label = (tab.textContent || '').replace(/\s+/g, ' ').trim();
        if (panel && label) panel.setAttribute('data-panel-label', label);
      });

      function activate(index, focus) {
        tabs.forEach(function (tab, i) {
          var active = i === index;
          tab.setAttribute('aria-selected', String(active));
          tab.classList.toggle('is-active', active);
          tab.tabIndex = active ? 0 : -1;
          if (focus && active && typeof tab.focus === 'function') tab.focus();
        });
        panels.forEach(function (panel, i) {
          panel.hidden = i !== index;
          panel.classList.toggle('is-active', i === index);
        });
      }

      var start = 0;
      tabs.forEach(function (tab, i) {
        if (tab.getAttribute('aria-selected') === 'true') start = i;
      });
      activate(start, false);

      tabs.forEach(function (tab, i) {
        tab.addEventListener('click', function (event) { event.preventDefault(); activate(i, false); });
        tab.addEventListener('keydown', function (event) {
          if (event.key === 'ArrowRight') {
            event.preventDefault();
            activate((i + 1) % tabs.length, true);
          } else if (event.key === 'ArrowLeft') {
            event.preventDefault();
            activate((i - 1 + tabs.length) % tabs.length, true);
          } else if (event.key === 'Home') {
            event.preventDefault();
            activate(0, true);
          } else if (event.key === 'End') {
            event.preventDefault();
            activate(tabs.length - 1, true);
          }
        });
      });
    });
  }

  /* ---------------------------------------------------------------- */
  /* Glossary terms and synced sidenotes                               */
  /* ---------------------------------------------------------------- */

  var openTerms = [];
  var hasOpenTip = false;
  var tipTimers = {};

  function termKey(term) {
    return (term && (term.getAttribute('data-tip-id') || term.getAttribute('data-term'))) || 'term';
  }

  function clearTipTimer(key) {
    var timer = tipTimers[key];
    if (timer) {
      window.clearTimeout(timer);
      delete tipTimers[key];
    }
  }

  function closeTip(term) {
    var id = term && term.getAttribute('data-tip-id');
    var tip = id ? doc.getElementById(id) : null;
    if (tip) {
      tip.hidden = true;
      tip.setAttribute('data-open', 'false');
    }
    if (term) {
      term.setAttribute('aria-expanded', 'false');
      term.removeAttribute('data-pinned');
    }
    all('[data-sidenote-term]').forEach(function (note) {
      note.classList.remove('is-highlighted');
    });
    clearTipTimer(termKey(term));
    openTerms = openTerms.filter(function (entry) { return entry !== term; });
    hasOpenTip = openTerms.length > 0;
  }

  function closeAllTips() {
    openTerms.slice().forEach(closeTip);
    all('.learn-term-tip').forEach(function (tip) {
      tip.hidden = true;
      tip.setAttribute('data-open', 'false');
    });
    all('[data-sidenote-term]').forEach(function (note) { note.classList.remove('is-highlighted'); });
    openTerms = [];
    hasOpenTip = false;
  }

  function closePinnedTips() {
    all('.term[data-term][data-pinned="true"]').forEach(closeTip);
  }

  function termTip(term) {
    var id = term.getAttribute('data-tip-id');
    var tip = id ? doc.getElementById(id) : null;
    if (tip) return tip;
    var definition = term.getAttribute('data-definition') || findGloss(topic(), term.getAttribute('data-term'));
    if (!definition) return null;
    id = 'learn-tip-' + (term.getAttribute('data-term') || 'term').replace(/[^a-z0-9]+/gi, '-').toLowerCase() + '-' + Math.floor(Math.random() * 1e6).toString(36);
    tip = el('div', 'learn-term-tip');
    tip.id = id;
    tip.hidden = true;
    tip.setAttribute('role', 'tooltip');
    tip.setAttribute('data-open', 'false');
    tip.style.position = 'fixed';
    tip.style.zIndex = '90';
    var rawTerm = String(term.getAttribute('data-term') || 'Term');
    var label = String(term.textContent || '').replace(/\s+/g, ' ').trim();
    if (!label || label === rawTerm) label = rawTerm;
    var head = el('span', 'tip-term', label);
    var body = el('span', 'tip-definition', definition);
    tip.appendChild(head);
    tip.appendChild(body);
    doc.body.appendChild(tip);
    term.setAttribute('data-tip-id', id);
    term.setAttribute('aria-describedby', id);
    bindTipBridge(term, tip);
    return tip;
  }

  function placeTip(term, tip) {
    var gap = 10;
    var margin = 12;
    var viewportW = window.innerWidth || 1024;
    var viewportH = window.innerHeight || 768;
    var rect = { left: 0, top: 0, bottom: 0, width: 0 };
    try {
      var measured = term.getBoundingClientRect();
      rect = { left: measured.left || 0, top: measured.top || 0, bottom: measured.bottom || 0, width: measured.width || 0 };
    } catch (err) {
      /* detached node: fall back to the safe corner */
    }
    var tipW = tip.offsetWidth || Math.min(340, viewportW - margin * 2);
    var tipH = tip.offsetHeight || 120;
    var left = clamp(rect.left + rect.width / 2 - tipW / 2, margin, Math.max(margin, viewportW - tipW - margin));
    var top = rect.bottom + gap;
    if (top + tipH > viewportH - margin) {
      top = Math.max(margin, rect.top - tipH - gap);
    }
    tip.style.left = Math.round(left) + 'px';
    tip.style.top = Math.round(top) + 'px';
    tip.style.maxWidth = Math.min(340, viewportW - margin * 2) + 'px';
  }

  function scheduleTipClose(term) {
    var key = termKey(term);
    clearTipTimer(key);
    tipTimers[key] = window.setTimeout(function () {
      delete tipTimers[key];
      if (term.getAttribute('data-pinned') === 'true') return;
      closeTip(term);
    }, 120);
  }

  function bindTipBridge(term, tip) {
    if (!tip || tip.dataset.learnBridge === 'true') return;
    tip.dataset.learnBridge = 'true';
    tip.addEventListener('mouseenter', function () {
      clearTipTimer(termKey(term));
    });
    tip.addEventListener('mouseleave', function () {
      if (term.getAttribute('data-pinned') === 'true') return;
      scheduleTipClose(term);
    });
  }

  function openTip(term) {
    var tip = termTip(term);
    if (!tip) return;
    closeAllTips();
    tip.hidden = false;
    tip.setAttribute('data-open', 'true');
    term.setAttribute('aria-expanded', 'true');
    placeTip(term, tip);
    openTerms.push(term);
    hasOpenTip = true;
    var name = normKey(term.getAttribute('data-term'));
    all('[data-sidenote-term]').forEach(function (note) {
      note.classList.toggle('is-highlighted', normKey(note.getAttribute('data-sidenote-term')) === name);
    });
  }

  function initTerms(root) {
    all('.term[data-term]', root).forEach(function (term) {
      if (!ready(term)) return;
      if (term.tagName && term.tagName.toLowerCase() !== 'button' && !term.hasAttribute('role')) {
        term.setAttribute('role', 'button');
      }
      if (!term.hasAttribute('tabindex')) term.setAttribute('tabindex', '0');
      if (!term.hasAttribute('aria-expanded')) term.setAttribute('aria-expanded', 'false');
      var existingTip = doc.getElementById(term.getAttribute('data-tip-id') || '');
      if (existingTip) bindTipBridge(term, existingTip);

      function togglePin(event) {
        if (event) event.preventDefault();
        if (term.getAttribute('data-pinned') === 'true') {
          closeTip(term);
          return;
        }
        clearTipTimer(termKey(term));
        openTip(term);
        term.setAttribute('data-pinned', 'true');
      }

      term.addEventListener('mouseenter', function () {
        clearTipTimer(termKey(term));
        openTip(term);
      });
      term.addEventListener('mouseleave', function () {
        if (term.getAttribute('data-pinned') === 'true') return;
        scheduleTipClose(term);
      });
      term.addEventListener('focus', function () { openTip(term); });
      term.addEventListener('blur', function () {
        if (term.getAttribute('data-pinned') === 'true') return;
        closeTip(term);
      });
      term.addEventListener('click', togglePin);
      term.addEventListener('keydown', function (event) {
        if (event.key === 'Enter' || event.key === ' ' || event.key === 'Spacebar') {
          togglePin(event);
          return;
        }
        if (event.key === 'Escape') {
          event.preventDefault();
          closeTip(term);
        }
      });
    });
  }

  /* ---------------------------------------------------------------- */
  /* Terminal checkpoint                                               */
  /* ---------------------------------------------------------------- */

  function initCheckpoints(root) {
    all('[data-copy-prompt]', root).forEach(function (button) {
      if (!ready(button)) return;
      var checkpoint = button.closest ? button.closest('.learn-checkpoint') : null;
      var state = one('.copy-state', checkpoint || button.parentNode || doc);
      if (state && !state.getAttribute('aria-live')) state.setAttribute('aria-live', 'polite');
      button.addEventListener('click', function (event) {
        event.preventDefault();
        var holder = button.closest('[data-prompt-text]');
        var text = button.getAttribute('data-prompt-text') || (holder && holder.getAttribute('data-prompt-text')) || '';
        var originalState = state ? state.textContent : '';
        if (checkpoint) {
          checkpoint.dataset.copied = 'true';
          checkpoint.dispatchEvent(new CustomEvent('learn:checkpointcopied', { bubbles: true }));
        }
        copyText(text).then(function (copied) {
          flashLabel(button, copied ? 'Copied' : 'Press Cmd/Ctrl+C to copy');
          if (!copied) selectNodeText(one('.checkpoint-prompt', checkpoint || doc));
          if (state) {
            state.textContent = copied ? 'Copied' : 'Press Cmd/Ctrl+C to copy';
            window.setTimeout(function () {
              if (state.textContent !== originalState) state.textContent = originalState;
            }, 1800);
          }
        });
      });
    });
  }

  /* ---------------------------------------------------------------- */
  /* Practice landmarks: stable IDs, jumps, honest local status        */
  /* ---------------------------------------------------------------- */

  function ensureLandmarkIds(scope) {
    var traceIndex = 0;
    all('.learn-stepper', scope).forEach(function (stepper) {
      traceIndex += 1;
      var figure = stepper.closest ? stepper.closest('figure.breakout') : null;
      if ((figure && figure.id) || stepper.id) return;
      var host = figure || stepper;
      host.id = 'trace-' + traceIndex;
    });
    var predictIndex = 0;
    all('.learn-predict', scope).forEach(function (widget) {
      predictIndex += 1;
      if (!widget.id) widget.id = 'predict-' + predictIndex;
    });
    var quizIndex = 0;
    all('.learn-quiz', scope).forEach(function (quiz) {
      quizIndex += 1;
      if (!quiz.id) quiz.id = 'quiz-' + quizIndex;
    });
    var checkpointIndex = 0;
    all('.learn-checkpoint', scope).forEach(function (checkpoint) {
      checkpointIndex += 1;
      if (!checkpoint.id) checkpoint.id = checkpointIndex === 1 ? 'checkpoint' : 'checkpoint-' + checkpointIndex;
    });
  }

  function stepperForLandmark(node) {
    if (!node) return null;
    if (node.classList && node.classList.contains('learn-stepper')) return node;
    return one('.learn-stepper', node);
  }

  function updateLandmarkStates(root) {
    var scope = root && root.querySelectorAll ? root : doc;
    function byId(id) {
      return (scope.getElementById && scope.getElementById(id)) || doc.getElementById(id);
    }
    all('[data-landmark-link]', scope).forEach(function (link) {
      var kind = String(link.getAttribute('data-landmark-kind') || '').toLowerCase();
      var id = link.getAttribute('data-landmark-target') || String(link.getAttribute('href') || '').replace(/^#/, '');
      var target = id ? byId(id) : null;
      link.classList.remove('is-attempted', 'is-done');
      if (!target) return;
      if (kind === 'trace') {
        var stepper = stepperForLandmark(target);
        if (stepper && stepper.dataset.stepperInteracted === 'true') link.classList.add('is-attempted');
      } else if (kind === 'predict') {
        if (target.dataset && target.dataset.locked === 'true') link.classList.add('is-attempted');
      } else if (kind === 'quiz') {
        if (target.dataset && target.dataset.answered === 'true') {
          var hasWrong = Boolean(target.querySelector('[data-quiz-option].is-wrong'));
          var hasCorrect = Boolean(target.querySelector('[data-quiz-option].is-correct'));
          if (!hasWrong && hasCorrect) link.classList.add('is-done');
          else link.classList.add('is-attempted');
        }
      } else if (kind === 'checkpoint') {
        if (target.dataset && target.dataset.copied === 'true') link.classList.add('is-attempted');
      }
    });
  }

  function bindLandmarkEvents(root) {
    var host = root && root.addEventListener ? root : doc;
    var marker = host === doc ? doc.documentElement : host;
    if (marker.dataset.landmarksBound === 'true') return;
    marker.dataset.landmarksBound = 'true';
    ['learn:step', 'learn:prediction', 'learn:quizanswered', 'learn:checkpointcopied'].forEach(function (name) {
      host.addEventListener(name, function () { updateLandmarkStates(root); });
    });
    host.addEventListener('click', function (event) {
      var target = event.target;
      if (!target || !target.closest) return;
      if (!target.closest('[data-predict-revise]') && !target.closest('[data-quiz-retry]')) return;
      updateLandmarkStates(root);
    });
  }

  function initLandmarks(root) {
    var scope = root && root.querySelectorAll ? root : doc;
    ensureLandmarkIds(scope);
    all('[data-landmark-link]', scope).forEach(function (link) {
      if (!ready(link)) return;
      link.addEventListener('click', function (event) {
        var id = link.getAttribute('data-landmark-target') || String(link.getAttribute('href') || '').replace(/^#/, '');
        var target = id ? ((scope.getElementById && scope.getElementById(id)) || doc.getElementById(id)) : null;
        if (!target) return;
        event.preventDefault();
        if (railState.tier === 'compact' && !railState.leftCollapsed) {
          setRailState('left', true, { restoreFocus: false });
        }
        if (typeof target.scrollIntoView === 'function') {
          target.scrollIntoView({ behavior: motionBehavior(), block: 'start' });
        }
        if (!target.hasAttribute('tabindex')) target.setAttribute('tabindex', '-1');
        if (typeof target.focus === 'function') {
          try { target.focus({ preventScroll: true }); } catch (e) { target.focus(); }
        }
        try { window.history.replaceState(null, '', '#' + id); } catch (e) {}
      });
    });
    updateLandmarkStates(scope);
    bindLandmarkEvents(root);
  }

  /* ---------------------------------------------------------------- */
  /* Code blocks: automatic copy buttons                               */
  /* ---------------------------------------------------------------- */

  function initCodeBlocks(root) {
    all('pre', root).forEach(function (pre) {
      var code = pre.querySelector('code');
      if (!code) return;
      if (pre.querySelector('[data-copy-code]')) return;
      var button = el('button', 'code-copy');
      button.setAttribute('type', 'button');
      button.setAttribute('data-copy-code', '');
      button.setAttribute('aria-label', 'Copy code');
      button.appendChild(icon('copy', 16));
      var label = el('span', 'code-copy-label', 'Copy');
      label.setAttribute('data-copy-label', '');
      button.appendChild(label);
      pre.classList.add('has-copy');
      pre.appendChild(button);
      button.addEventListener('click', function (event) {
        event.preventDefault();
        copyText(code.textContent).then(function (copied) {
          if (copied) {
            flashLabel(button, 'Copied', 'Copy');
            return;
          }
          selectNodeText(code);
          flashLabel(button, 'Press Cmd/Ctrl+C to copy', 'Copy');
        });
      });
    });
  }

  /* ---------------------------------------------------------------- */
  /* Reference filter + "/" shortcut                                   */
  /* ---------------------------------------------------------------- */

  function initRefFilters(root) {
    all('[data-ref-filter]', root).forEach(function (input) {
      if (!ready(input)) return;
      if (!input.getAttribute('aria-label')) input.setAttribute('aria-label', 'Filter this reference manual');
      var scope = root && root.querySelectorAll ? root : doc;
      var empty = one('[data-ref-empty]', scope);

      function targetHidden(link) {
        var href = link.getAttribute('href') || '';
        if (href.charAt(0) !== '#' || href.length < 2) return false;
        var target = doc.getElementById(href.slice(1));
        if (!target) return false;
        var node = target;
        while (node && node.nodeType === 1) {
          if (node.hidden === true) return true;
          node = node.parentNode;
        }
        return false;
      }

      function apply() {
        var query = String(input.value || '').trim().toLowerCase();
        all('[data-ref-item]', scope).forEach(function (item) {
          var table = item.querySelector ? item.querySelector('table') : null;
          if (table) {
            var rows = all('tbody tr', item);
            if (!rows.length) rows = all('tr', item);
            var rowMatches = 0;
            rows.forEach(function (row) {
              var ok = query.length === 0 || row.textContent.toLowerCase().indexOf(query) !== -1;
              row.hidden = !ok;
              if (ok) rowMatches += 1;
            });
            item.hidden = query.length > 0 && rowMatches === 0;
            return;
          }
          item.hidden = query.length > 0 && item.textContent.toLowerCase().indexOf(query) === -1;
        });
        all('[data-ref-section]', scope).forEach(function (section) {
          var items = all('[data-ref-item]', section);
          section.hidden = items.length > 0 && items.every(function (item) { return item.hidden; });
        });
        all('.ref-index a[href^="#"]', scope).forEach(function (link) {
          var isHidden = targetHidden(link);
          link.hidden = isHidden;
          link.classList.toggle('is-dimmed', isHidden);
        });
        var glossaryDrawer = one('[data-ref-glossary-drawer]', scope);
        if (glossaryDrawer) {
          if (query.length > 0) {
            if (!glossaryDrawer.open) {
              var hasVisibleGlossary = all('a[href^="#"]', glossaryDrawer).some(function (link) { return !link.hidden; });
              if (hasVisibleGlossary) {
                glossaryDrawer.dataset.filterOpened = 'true';
                glossaryDrawer.open = true;
              }
            }
          } else if (glossaryDrawer.dataset.filterOpened === 'true') {
            glossaryDrawer.open = false;
            delete glossaryDrawer.dataset.filterOpened;
          }
        }
        if (empty) {
          var total = all('[data-ref-item]', scope).filter(function (item) { return !item.hidden; }).length;
          empty.hidden = query.length === 0 || total > 0;
        }
        input.setAttribute('data-filter-query', query);
      }

      if (empty) {
        if (!empty.getAttribute('role')) empty.setAttribute('role', 'status');
        if (!empty.getAttribute('aria-live')) empty.setAttribute('aria-live', 'polite');
        if (!one('[data-ref-clear]', empty)) {
          empty.appendChild(doc.createTextNode(' '));
          var clear = el('button', 'btn-ghost', 'Clear filter');
          clear.setAttribute('type', 'button');
          clear.setAttribute('data-ref-clear', '');
          clear.addEventListener('click', function (event) {
            event.preventDefault();
            input.value = '';
            apply();
            if (typeof input.focus === 'function') input.focus();
          });
          empty.appendChild(clear);
        }
      }

      input.addEventListener('input', apply);
      input.addEventListener('search', apply);
      input.addEventListener('keydown', function (event) {
        if (event.key !== 'Escape') return;
        event.preventDefault();
        input.value = '';
        apply();
      });
      if (input.value) apply();
    });
  }

  /* ---------------------------------------------------------------- */
  /* Hub: search, filters, empty state                                 */
  /* ---------------------------------------------------------------- */

  function matchesFilter(row, filter) {
    var key = String(filter || 'all').toLowerCase();
    if (!key || key === 'all') return true;
    if (key === 'rusty') return row.getAttribute('data-rusty') === 'true' || row.getAttribute('data-status') === 'rusty';
    if (key === 'in-progress' || key === 'in_progress') return row.getAttribute('data-status') === 'in_progress';
    if (key === 'completed') return row.getAttribute('data-status') === 'completed';
    if (key === 'sprint' || key === 'intensive' || key === 'course') return row.getAttribute('data-horizon') === key;
    return row.getAttribute('data-horizon') === key || row.getAttribute('data-status') === key;
  }

  function initHubs(root) {
    var candidates = all('[data-surface="hub"], .hub-shell', root);
    var hubs = candidates.filter(function (hub) {
      return !candidates.some(function (other) { return other !== hub && other.contains(hub); });
    });
    hubs.forEach(function (hub) {
      if (!ready(hub)) return;
      var search = one('[data-hub-search]', hub);
      var rows = all('.topic-row', hub);
      var buttons = all('[data-hub-filter], .filter-btn', hub);
      var ledger = one('[data-hub-ledger]', hub) || one('.hub-ledger', hub);
      var empty = one('.hub-empty', hub);
      var counter = one('[data-hub-count]', hub);
      var filter = 'all';

      function setFilter(value) {
        filter = value || 'all';
        buttons.forEach(function (button) {
          var buttonValue = button.getAttribute('data-hub-filter') || button.getAttribute('data-filter') || 'all';
          var active = buttonValue === filter;
          button.classList.toggle('is-active', active);
          button.setAttribute('aria-pressed', String(active));
        });
      }

      function emptyState() {
        if (empty && empty.parentNode) return empty;
        if (!ledger) return null;
        empty = el('div', 'hub-empty');
        empty.appendChild(el('p', null, 'No topics match this filter.'));
        empty.hidden = true;
        ledger.appendChild(empty);
        return empty;
      }

      function decorateEmpty(node) {
        if (!node) return;
        if (!node.getAttribute('role')) node.setAttribute('role', 'status');
        if (!node.getAttribute('aria-live')) node.setAttribute('aria-live', 'polite');
        if (one('[data-hub-reset]', node)) return;
        if (!node.textContent.trim()) node.appendChild(el('p', null, 'No topics match this filter.'));
        var reset = el('button', 'btn-ghost', 'Reset search & filter');
        reset.setAttribute('type', 'button');
        reset.setAttribute('data-hub-reset', '');
        reset.addEventListener('click', function (event) {
          event.preventDefault();
          if (search) search.value = '';
          setFilter('all');
          apply();
          if (search && typeof search.focus === 'function') search.focus();
        });
        node.appendChild(reset);
      }

      function apply() {
        var query = search ? String(search.value || '').trim().toLowerCase() : '';
        var shown = 0;
        rows.forEach(function (row) {
          var haystack = (row.getAttribute('data-search-text') || row.textContent || '').toLowerCase();
          var okQuery = !query || haystack.indexOf(query) !== -1;
          var okFilter = matchesFilter(row, filter);
          row.hidden = !(okQuery && okFilter);
          if (!row.hidden) shown += 1;
        });
        var node = shown === 0 ? emptyState() : empty;
        if (node) {
          decorateEmpty(node);
          node.hidden = shown !== 0;
        }
        if (counter) {
          if (!counter.getAttribute('aria-live')) counter.setAttribute('aria-live', 'polite');
          counter.textContent = 'Showing ' + shown + ' of ' + rows.length + ' topics';
        }
      }

      buttons.forEach(function (button) {
        var value = button.getAttribute('data-hub-filter') || button.getAttribute('data-filter') || 'all';
        button.setAttribute('type', 'button');
        button.setAttribute('aria-pressed', String(button.classList.contains('is-active')));
        button.addEventListener('click', function (event) {
          event.preventDefault();
          setFilter(value);
          apply();
        });
      });

      all('[data-hub-tag]', hub).forEach(function (tag) {
        tag.setAttribute('type', 'button');
        tag.addEventListener('click', function (event) {
          event.preventDefault();
          event.stopPropagation();
          if (!search) return;
          search.value = tag.getAttribute('data-hub-tag') || tag.textContent || '';
          apply();
        });
      });

      if (search) {
        search.addEventListener('input', apply);
        search.addEventListener('search', apply);
        search.addEventListener('keydown', function (event) {
          if (event.key === 'Escape') {
            search.value = '';
            apply();
          }
        });
      }
      apply();
    });
  }

  /* ---------------------------------------------------------------- */
  /* Smart reactive sidepanels                                         */
  /* ---------------------------------------------------------------- */

  var RAIL_KEY_LEFT = 'learn-rail-left';
  var RAIL_KEY_RIGHT = 'learn-rail-right';
  var RAIL_W_KEY = 'learn-rail-w';
  var NOTES_W_KEY = 'learn-notes-w';
  var railState = {
    bound: false,
    tier: 'wide',
    leftEl: null,
    rightEl: null,
    notesEmpty: false,
    notes: [],
    leftCollapsed: false,
    rightCollapsed: false,
    leftHovered: false,
    rightHovered: false,
    lastTrigger: { left: null, right: null },
    mediaQueries: []
  };

  function readStorage(key) {
    try { return window.localStorage.getItem(key); } catch (e) { return null; }
  }

  function writeStorage(key, value) {
    try { window.localStorage.setItem(key, value); } catch (e) {}
  }

  function removeStorage(key) {
    try { window.localStorage.removeItem(key); } catch (e) {}
  }

  function readSession(key) {
    try { return window.sessionStorage.getItem(key); } catch (e) { return null; }
  }

  function writeSession(key, value) {
    try { window.sessionStorage.setItem(key, value); } catch (e) {}
  }

  function computeTier() {
    var width = window.innerWidth || doc.documentElement.clientWidth || 1280;
    if (width >= 1380) return 'wide';
    if (width >= 961) return 'medium';
    return 'compact';
  }

  function isOverlaySide(side, tier) {
    var current = tier || railState.tier;
    if (side === 'left') return current === 'compact';
    return current === 'medium' || current === 'compact';
  }

  function isDockedSide(side, tier) {
    return !isOverlaySide(side, tier);
  }

  function setInert(node, value) {
    if (!node) return;
    if (value) {
      node.inert = true;
      node.setAttribute('inert', '');
    } else {
      node.inert = false;
      node.removeAttribute('inert');
    }
  }

  function railNode(side) {
    return side === 'left' ? railState.leftEl : railState.rightEl;
  }

  function focusableNodes(rail) {
    if (!rail) return [];
    return all('a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])', rail).filter(function (node) {
      if (node.getAttribute('aria-hidden') === 'true') return false;
      if (node.hidden) return false;
      return node.getClientRects().length > 0;
    });
  }

  function getOpenOverlaySide() {
    var tier = railState.tier;
    if (isOverlaySide('left', tier) && !railState.leftCollapsed) return 'left';
    if (isOverlaySide('right', tier) && !railState.rightCollapsed) return 'right';
    return '';
  }

  function trapOverlayTab(event) {
    var side = getOpenOverlaySide();
    if (!side) return false;
    var rail = railNode(side);
    if (!rail) return false;
    var nodes = focusableNodes(rail);
    if (!nodes.length) {
      event.preventDefault();
      return true;
    }
    var first = nodes[0];
    var last = nodes[nodes.length - 1];
    var active = doc.activeElement;
    var inside = active && rail.contains(active);
    if (event.shiftKey) {
      if (active === first || !inside) {
        event.preventDefault();
        if (typeof last.focus === 'function') last.focus();
        return true;
      }
    } else if (active === last || !inside) {
      event.preventDefault();
      if (typeof first.focus === 'function') first.focus();
      return true;
    }
    return false;
  }

  function restoreFocusForSide(side) {
    var trigger = railState.lastTrigger[side];
    var candidates = [];
    if (trigger) candidates.push(trigger);
    var edge = one('.rail-edge-' + side);
    if (edge) candidates.push(edge);
    all('[data-rail-toggle="' + side + '"]').forEach(function (btn) { candidates.push(btn); });
    if (side === 'left') {
      all('[data-toc-toggle]').forEach(function (btn) { candidates.push(btn); });
    }
    for (var i = 0; i < candidates.length; i += 1) {
      var node = candidates[i];
      if (!node || typeof node.focus !== 'function') continue;
      if (!doc.contains(node)) continue;
      if (node.hidden) continue;
      if (node.getClientRects().length === 0) continue;
      if (node.getAttribute('aria-hidden') === 'true') continue;
      try { node.focus({ preventScroll: true }); } catch (e) { node.focus(); }
      return;
    }
  }

  function focusRail(side) {
    var rail = railNode(side);
    if (!rail) return;
    var nodes = focusableNodes(rail);
    var target = nodes[0];
    if (!target) {
      if (!rail.hasAttribute('tabindex')) rail.setAttribute('tabindex', '-1');
      target = rail;
    }
    if (typeof target.focus === 'function') {
      try { target.focus({ preventScroll: true }); } catch (e) { target.focus(); }
    }
  }

  function updateRailControls() {
    ['left', 'right'].forEach(function (side) {
      var collapsed = side === 'left' ? railState.leftCollapsed : railState.rightCollapsed;
      var open = !collapsed;
      var disabled = side === 'right' && railState.notesEmpty;
      var label = side === 'right'
        ? (collapsed ? 'Show sources and notes (])' : 'Hide sources and notes (])')
        : (collapsed ? 'Show contents ([)' : 'Hide contents ([)');
      all('[data-rail-toggle="' + side + '"]').forEach(function (btn) {
        btn.setAttribute('aria-pressed', String(open));
        btn.setAttribute('title', label);
        btn.setAttribute('aria-label', label);
        btn.hidden = disabled;
      });
      if (side === 'left') {
        all('[data-toc-toggle]').forEach(function (btn) {
          btn.setAttribute('aria-expanded', String(open));
        });
      }
      all('[data-rail-collapse="' + side + '"]').forEach(function (btn) {
        btn.setAttribute('aria-expanded', String(open));
        btn.setAttribute('aria-controls', side === 'left' ? (railState.leftEl ? railState.leftEl.id : '') : (railState.rightEl ? railState.rightEl.id : ''));
        btn.setAttribute('aria-label', side === 'left' ? 'Collapse contents panel ([)' : 'Collapse sources panel (])');
        btn.setAttribute('title', side === 'left' ? 'Collapse contents ([)' : 'Collapse sources (])');
      });
      var edge = one('.rail-edge-' + side);
      if (edge) {
        edge.setAttribute('aria-expanded', String(open));
        edge.setAttribute('aria-hidden', String(open || disabled));
        edge.tabIndex = (open || disabled) ? -1 : 0;
        edge.hidden = disabled;
      }
    });
  }

  function applyOverlayAccessibility() {
    var tier = railState.tier;
    var leftOverlay = isOverlaySide('left', tier) && !railState.leftCollapsed;
    var rightOverlay = isOverlaySide('right', tier) && !railState.rightCollapsed;
    var anyOverlay = leftOverlay || rightOverlay;
    var scrim = one('[data-toc-scrim]');
    if (scrim) scrim.hidden = !anyOverlay;
    var main = one('.main-col') || one('.ref-main');
    if (main) setInert(main, anyOverlay);
    if (railState.leftEl) setInert(railState.leftEl, rightOverlay || (anyOverlay && !leftOverlay));
    if (railState.rightEl) setInert(railState.rightEl, leftOverlay || (anyOverlay && !rightOverlay));
    if (railState.leftEl) railState.leftEl.classList.toggle('is-open', !railState.leftCollapsed);
    if (railState.rightEl) railState.rightEl.classList.toggle('is-open', !railState.rightCollapsed);
  }

  function applyRailAttrs() {
    var rootEl = doc.documentElement;
    rootEl.setAttribute('data-rails-ready', 'true');
    rootEl.setAttribute('data-rail-tier', railState.tier);
    rootEl.setAttribute('data-rail-left', railState.leftCollapsed ? 'collapsed' : 'open');
    rootEl.setAttribute('data-rail-right', railState.rightCollapsed ? 'collapsed' : 'open');
    rootEl.setAttribute('data-toc-open', String(!railState.leftCollapsed));
    if (railState.notesEmpty) rootEl.setAttribute('data-notes-empty', 'true');
    else rootEl.removeAttribute('data-notes-empty');
    updateRailControls();
    applyOverlayAccessibility();
  }

  function setRailState(side, collapsed, opts) {
    if (side === 'right' && railState.notesEmpty && !collapsed) return;
    var o = opts || {};
    var tier = railState.tier;
    var wasCollapsed = side === 'left' ? railState.leftCollapsed : railState.rightCollapsed;

    if (!collapsed && tier === 'compact') {
      var other = side === 'left' ? 'right' : 'left';
      if (!(other === 'left' ? railState.leftCollapsed : railState.rightCollapsed)) {
        if (other === 'left') railState.leftCollapsed = true;
        else railState.rightCollapsed = true;
      }
    }

    if (side === 'left') railState.leftCollapsed = collapsed;
    else railState.rightCollapsed = collapsed;

    if (o.trigger) railState.lastTrigger[side] = o.trigger;
    else if (!collapsed && !railState.lastTrigger[side]) railState.lastTrigger[side] = doc.activeElement;

    if (o.persist !== false && isDockedSide(side, tier)) {
      writeStorage(side === 'left' ? RAIL_KEY_LEFT : RAIL_KEY_RIGHT, collapsed ? 'collapsed' : 'open');
    }

    applyRailAttrs();

    if (!wasCollapsed && collapsed) {
      if (o.restoreFocus) restoreFocusForSide(side);
    } else if (wasCollapsed && !collapsed && isOverlaySide(side, tier) && o.manageFocus !== false) {
      focusRail(side);
    }
  }

  function toggleRail(side, trigger) {
    if (side === 'right' && railState.notesEmpty) return;
    var collapsed = side === 'left' ? railState.leftCollapsed : railState.rightCollapsed;
    setRailState(side, !collapsed, { trigger: trigger || doc.activeElement });
  }

  function closeOverlays(restoreFocus) {
    var side = getOpenOverlaySide();
    if (!side) return false;
    if (side === 'left') setRailState('left', true, { restoreFocus: false });
    else setRailState('right', true, { restoreFocus: false });
    if (restoreFocus) restoreFocusForSide(side);
    return true;
  }

  function applyTierDefaults() {
    var tier = computeTier();
    railState.tier = tier;
    var savedLeft = readStorage(RAIL_KEY_LEFT);
    var savedRight = readStorage(RAIL_KEY_RIGHT);
    if (tier === 'wide') {
      railState.leftCollapsed = savedLeft === 'collapsed';
      railState.rightCollapsed = railState.notesEmpty || savedRight !== 'open';
    } else if (tier === 'medium') {
      railState.leftCollapsed = savedLeft === 'collapsed';
      railState.rightCollapsed = true;
    } else {
      railState.leftCollapsed = true;
      railState.rightCollapsed = true;
    }
    applyRailAttrs();
  }

  function scrollRailToChild(rail, child, force) {
    if (!rail || !child || !rail.contains(child)) return;
    var hovered = rail === railState.leftEl ? railState.leftHovered : railState.rightHovered;
    if (hovered && !force) return;
    if (rail.scrollHeight <= rail.clientHeight + 1) return;
    var railRect, childRect;
    try {
      railRect = rail.getBoundingClientRect();
      childRect = child.getBoundingClientRect();
    } catch (e) { return; }
    var relTop = childRect.top - railRect.top;
    var relBottom = childRect.bottom - railRect.top;
    var bar = one('.rail-panel-bar', rail);
    var topPad = bar ? (bar.offsetHeight || 44) + 12 : 24;
    if (!force && relTop >= topPad && relBottom <= rail.clientHeight - 24) return;
    var maxTop = Math.max(0, rail.scrollHeight - rail.clientHeight);
    var targetTop = rail.scrollTop + relTop - Math.max(topPad, (rail.clientHeight - childRect.height) * 0.35);
    targetTop = Math.max(0, Math.min(maxTop, targetTop));
    try {
      rail.scrollTo({ top: targetTop, behavior: motionBehavior() });
    } catch (e) {
      rail.scrollTop = targetTop;
    }
  }

  function railNumFromLink(link) {
    if (!link) return '';
    var attr = link.getAttribute('data-outline-number') || link.getAttribute('data-num');
    if (attr) {
      var digits = String(attr).replace(/[^0-9]/g, '');
      if (digits) return pad2(digits);
    }
    var numEl = one('.index-num, .toc-num, .ref-num', link);
    if (numEl) {
      var numDigits = (numEl.textContent || '').replace(/[^0-9]/g, '');
      if (numDigits) return pad2(numDigits);
    }
    var match = (link.textContent || '').trim().match(/^(\d{1,3})/);
    if (match) return pad2(match[1]);
    return '';
  }

  function updateLeftBadge(link) {
    var badge = one('[data-rail-left-badge]');
    if (!badge) return;
    var num = railNumFromLink(link);
    badge.textContent = num;
  }

  function updateRightBadge(text) {
    var badge = one('[data-rail-right-badge]');
    if (badge) badge.textContent = text;
  }

  function ensurePanelBar(rail, side) {
    if (!rail) return null;
    var existing = one('.rail-panel-bar', rail);
    if (existing) return existing;
    var bar = el('div', 'rail-panel-bar');
    var title = el('span', 'rail-panel-title', side === 'left' ? 'Contents' : 'Sources');
    var btn = el('button', 'icon-btn rail-collapse-btn');
    btn.setAttribute('type', 'button');
    btn.setAttribute('data-rail-collapse', side);
    btn.appendChild(icon(side === 'left' ? 'chevron-left' : 'chevron-right', 16));
    btn.addEventListener('click', function (event) {
      event.preventDefault();
      setRailState(side, true, { restoreFocus: true, trigger: btn });
    });
    if (side === 'left') {
      bar.appendChild(title);
      bar.appendChild(btn);
    } else {
      bar.appendChild(btn);
      bar.appendChild(title);
    }
    rail.insertBefore(bar, rail.firstChild);
    return bar;
  }

  function ensureEdgeTab(side) {
    var existing = one('.rail-edge-' + side);
    if (existing) return existing;
    var btn = el('button', 'rail-edge-tab rail-edge-' + side);
    btn.setAttribute('type', 'button');
    btn.setAttribute('data-rail-expand', side);
    var railForControls = railNode(side);
    if (railForControls && railForControls.id) btn.setAttribute('aria-controls', railForControls.id);
    var badge = el('span', 'rail-edge-badge');
    badge.setAttribute('data-rail-' + side + '-badge', '');
    var label = el('span', 'rail-edge-label', side === 'left' ? 'Contents' : 'Sources');
    if (side === 'left') {
      btn.appendChild(icon('chevron-right', 14));
      btn.appendChild(label);
      btn.appendChild(badge);
    } else {
      btn.appendChild(badge);
      btn.appendChild(label);
      btn.appendChild(icon('chevron-left', 14));
    }
    btn.addEventListener('click', function (event) {
      event.preventDefault();
      setRailState(side, false, { trigger: btn });
    });
    doc.body.appendChild(btn);
    return btn;
  }

  function ensureResizer(rail, side) {
    if (!rail) return null;
    var existing = one('.rail-resizer-' + side, rail);
    if (existing) return existing;
    var minW = side === 'left' ? 200 : 210;
    var maxW = side === 'left' ? 420 : 440;
    var defaultW = side === 'left' ? 260 : 276;
    var cssProp = side === 'left' ? '--rail-w-custom' : '--notes-w-custom';
    var storeKey = side === 'left' ? RAIL_W_KEY : NOTES_W_KEY;

    function currentWidth() {
      var custom = doc.documentElement.style.getPropertyValue(cssProp);
      if (custom) {
        var parsed = parseInt(custom, 10);
        if (isFinite(parsed)) return clamp(parsed, minW, maxW);
      }
      var stored = readStorage(storeKey);
      if (stored != null && /^\d+(px)?$/.test(stored)) {
        return clamp(parseInt(stored, 10), minW, maxW);
      }
      try {
        var rectW = Math.round(rail.getBoundingClientRect().width || 0);
        if (rectW >= minW && rectW <= maxW) return rectW;
      } catch (e) {}
      return defaultW;
    }

    var resizer = el('div', 'rail-resizer rail-resizer-' + side);
    resizer.setAttribute('data-rail-resizer', side);
    resizer.setAttribute('role', 'separator');
    resizer.setAttribute('aria-orientation', 'vertical');
    resizer.setAttribute('tabindex', '0');
    resizer.setAttribute('aria-label', side === 'left' ? 'Resize contents panel' : 'Resize sources panel');
    if (rail.id) resizer.setAttribute('aria-controls', rail.id);
    resizer.setAttribute('aria-valuemin', String(minW));
    resizer.setAttribute('aria-valuemax', String(maxW));
    resizer.setAttribute('aria-valuenow', String(currentWidth()));

    var drag = null;

    function applyWidth(width, persist) {
      var rounded = Math.round(clamp(width, minW, maxW));
      doc.documentElement.style.setProperty(cssProp, rounded + 'px');
      resizer.setAttribute('aria-valuenow', String(rounded));
      if (persist) writeStorage(storeKey, String(rounded));
      return rounded;
    }

    function resetWidth() {
      doc.documentElement.style.removeProperty(cssProp);
      removeStorage(storeKey);
      resizer.setAttribute('aria-valuenow', String(currentWidth()));
    }

    function finishDrag() {
      if (!drag) return;
      if (drag.width) writeStorage(storeKey, String(Math.round(drag.width)));
      doc.documentElement.removeAttribute('data-rail-dragging');
      resizer.classList.remove('is-dragging');
      window.removeEventListener('pointermove', onMove);
      window.removeEventListener('pointerup', onUp);
      window.removeEventListener('pointercancel', onUp);
      drag = null;
    }

    function onMove(event) {
      if (!drag) return;
      if (drag.pointerId != null && event.pointerId !== drag.pointerId) return;
      var width = side === 'left' ? event.clientX : (window.innerWidth || doc.documentElement.clientWidth) - event.clientX;
      if (width < 135) {
        drag.width = 0;
        finishDrag();
        setRailState(side, true, { restoreFocus: false });
        return;
      }
      drag.width = applyWidth(width, false);
    }

    function onUp(event) {
      if (!drag) return;
      if (event && event.type === 'pointerup' && drag.pointerId != null && event.pointerId !== drag.pointerId) return;
      finishDrag();
    }

    resizer.addEventListener('pointerdown', function (event) {
      if (event.button != null && event.button !== 0) return;
      event.preventDefault();
      drag = { pointerId: event.pointerId, width: 0 };
      doc.documentElement.setAttribute('data-rail-dragging', 'true');
      resizer.classList.add('is-dragging');
      try { resizer.setPointerCapture(event.pointerId); } catch (e) {}
      window.addEventListener('pointermove', onMove);
      window.addEventListener('pointerup', onUp);
      window.addEventListener('pointercancel', onUp);
    });
    resizer.addEventListener('lostpointercapture', function (event) {
      if (!drag) return;
      if (drag.pointerId != null && event.pointerId !== drag.pointerId) return;
      finishDrag();
    });
    resizer.addEventListener('dblclick', function (event) {
      event.preventDefault();
      resetWidth();
    });
    resizer.addEventListener('keydown', function (event) {
      var step = event.shiftKey ? 48 : 16;
      if (event.key === 'ArrowLeft') {
        event.preventDefault();
        applyWidth(currentWidth() + (side === 'left' ? -step : step), true);
      } else if (event.key === 'ArrowRight') {
        event.preventDefault();
        applyWidth(currentWidth() + (side === 'left' ? step : -step), true);
      } else if (event.key === 'Home') {
        event.preventDefault();
        applyWidth(minW, true);
      } else if (event.key === 'End') {
        event.preventDefault();
        applyWidth(maxW, true);
      } else if (event.key === 'Enter' || event.key === 'Backspace' || event.key === 'Delete') {
        event.preventDefault();
        resetWidth();
      }
    });

    rail.appendChild(resizer);
    return resizer;
  }

  function initContextSync(root) {
    if (doc.documentElement.dataset.learnContextBound) return;
    doc.documentElement.dataset.learnContextBound = 'true';
    var rightRail = railState.rightEl;
    if (!rightRail || railState.notesEmpty) {
      updateRightBadge(String(railState.notes.length));
      return;
    }
    updateRightBadge(String(railState.notes.length));
    if (typeof window.IntersectionObserver !== 'function') return;

    var targets = all('.prose a.cite-ref, .prose .term[data-term]', root || doc);
    if (!targets.length) return;
    var active = [];
    var lastSignature = '';
    var notes = railState.notes;

    function refresh() {
      var matched = [];
      var citeNum = null;
      active.forEach(function (node) {
        if (node.classList && node.classList.contains('term')) {
          var key = normKey(node.getAttribute('data-term'));
          notes.forEach(function (note) {
            if (!note.getAttribute('data-sidenote-term')) return;
            if (normKey(note.getAttribute('data-sidenote-term')) === key && matched.indexOf(note) === -1) matched.push(note);
          });
          return;
        }
        var cid = node.getAttribute('data-cite') || '';
        if (!cid) {
          var href = node.getAttribute('href') || '';
          if (href.indexOf('#source-') === 0) cid = href.slice('#source-'.length);
        }
        if (!cid) return;
        if (citeNum == null) {
          var m = (node.textContent || '').match(/(\d+)/);
          citeNum = m ? m[1] : cid;
        }
        var note = doc.getElementById('source-' + cid);
        if (note && note.classList.contains('sidenote') && matched.indexOf(note) === -1) matched.push(note);
      });
      notes.forEach(function (note) {
        note.classList.toggle('is-context-active', matched.indexOf(note) !== -1);
      });
      updateRightBadge(citeNum != null ? '[' + citeNum + ']' : String(notes.length));
      var signature = matched.map(function (note) {
        return note.id || note.getAttribute('data-sidenote-term') || '';
      }).join('|');
      if (signature !== lastSignature) {
        lastSignature = signature;
        if (matched.length && railState.tier === 'wide' && !railState.rightCollapsed) {
          scrollRailToChild(rightRail, matched[0]);
        }
      }
    }

    var observer = new window.IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        var idx = active.indexOf(entry.target);
        if (entry.isIntersecting) {
          if (idx === -1) active.push(entry.target);
        } else if (idx !== -1) {
          active.splice(idx, 1);
        }
      });
      refresh();
    }, { rootMargin: '-12% 0px -48% 0px' });

    targets.forEach(function (node) { observer.observe(node); });
  }

  function initToc(root) {
    all('[data-toc-toggle]', root).forEach(function (button) {
      if (!ready(button)) return;
      if (railState.leftEl && railState.leftEl.id) button.setAttribute('aria-controls', railState.leftEl.id);
      button.setAttribute('aria-expanded', String(!railState.leftCollapsed));
      button.addEventListener('click', function (event) {
        event.preventDefault();
        toggleRail('left', button);
      });
    });
    all('[data-toc-scrim]', root).forEach(function (scrim) {
      if (!ready(scrim)) return;
      scrim.addEventListener('click', function () { closeOverlays(true); });
    });
    var leftRail = railState.leftEl;
    if (leftRail) {
      all('a[href^="#"]', leftRail).forEach(function (link) {
        if (!ready(link)) return;
        link.addEventListener('click', function () {
          if (railState.tier === 'compact' && !railState.leftCollapsed) {
            setRailState('left', true, { restoreFocus: false });
          }
        });
      });
    }
  }

  function initRails(root) {
    if (railState.bound) return;
    railState.bound = true;

    var docEl = doc.documentElement;
    var leftEl = one('.rail-left', root) || one('.ref-index', root) || one('.rail-left') || one('.ref-index');
    var rightEl = one('.rail-right', root) || one('.rail-right');
    if (!leftEl && !rightEl) {
      railState.bound = false;
      return;
    }
    railState.leftEl = leftEl;
    railState.rightEl = rightEl;

    if (leftEl && !leftEl.id) leftEl.id = 'learn-left-rail';
    if (rightEl && !rightEl.id) rightEl.id = 'learn-right-rail';

    railState.notes = rightEl ? all('.sidenote', rightEl) : [];
    railState.notesEmpty = Boolean(rightEl) && railState.notes.length === 0;

    var storedLeftW = readStorage(RAIL_W_KEY);
    if (storedLeftW != null && storedLeftW !== '') {
      var lw = parseFloat(storedLeftW);
      if (isFinite(lw)) docEl.style.setProperty('--rail-w-custom', clamp(lw, 200, 420) + 'px');
    }
    var storedRightW = readStorage(NOTES_W_KEY);
    if (storedRightW != null && storedRightW !== '') {
      var rw = parseFloat(storedRightW);
      if (isFinite(rw)) docEl.style.setProperty('--notes-w-custom', clamp(rw, 210, 440) + 'px');
    }

    var host = one('.topbar-right', root) || one('.ref-topbar', root) || one('.topbar-right') || one('.ref-topbar');
    var anchor = host ? one('[data-theme-toggle]', host) : null;

    function ensureMobileRightButton() {
      if (!rightEl) return;
      var existing = host ? one('[data-rail-toggle="right"]', host) : null;
      if (existing) return existing;
      if (!host) return null;
      var btn = el('button', 'icon-btn');
      btn.setAttribute('type', 'button');
      btn.setAttribute('data-rail-toggle', 'right');
      btn.setAttribute('aria-controls', rightEl.id);
      btn.appendChild(icon('sidebar-right', 16));
      btn.addEventListener('click', function (event) {
        event.preventDefault();
        toggleRail('right', btn);
      });
      if (anchor && anchor.parentNode === host) host.insertBefore(btn, anchor);
      else host.appendChild(btn);
      return btn;
    }

    if (leftEl) {
      ensurePanelBar(leftEl, 'left');
      ensureResizer(leftEl, 'left');
      ensureEdgeTab('left');
      leftEl.addEventListener('mouseenter', function () { railState.leftHovered = true; });
      leftEl.addEventListener('mouseleave', function () { railState.leftHovered = false; });
    }
    if (rightEl) {
      ensurePanelBar(rightEl, 'right');
      ensureResizer(rightEl, 'right');
      ensureMobileRightButton();
      if (!railState.notesEmpty) {
        ensureEdgeTab('right');
        rightEl.addEventListener('mouseenter', function () { railState.rightHovered = true; });
        rightEl.addEventListener('mouseleave', function () { railState.rightHovered = false; });
      }
    }

    ['wide', 'medium', 'compact'].forEach(function (name) {
      if (typeof window.matchMedia !== 'function') return;
      var query = name === 'wide'
        ? '(min-width: 1380px)'
        : (name === 'medium' ? '(min-width: 961px) and (max-width: 1379px)' : '(max-width: 960px)');
      var mql = window.matchMedia(query);
      var handler = function () { applyTierDefaults(); };
      if (typeof mql.addEventListener === 'function') mql.addEventListener('change', handler);
      else if (typeof mql.addListener === 'function') mql.addListener(handler);
      railState.mediaQueries.push({ mql: mql, handler: handler });
    });
    window.addEventListener('resize', function () {
      var next = computeTier();
      if (next !== railState.tier) applyTierDefaults();
    });

    applyTierDefaults();
    initContextSync(root);
  }

  /* ---------------------------------------------------------------- */
  /* Scroll spy + reading progress                                     */
  /* ---------------------------------------------------------------- */

  function buildSpyTargets(links) {
    var targets = [];
    links.forEach(function (link) {
      var href = link.getAttribute('href') || '';
      if (href.charAt(0) !== '#' || href.length < 2) return;
      var section = doc.getElementById(href.slice(1));
      if (section) targets.push({ link: link, section: section });
    });
    return targets;
  }

  function spyUpdate(targets) {
    if (!targets.length) return;
    var best = null;
    var bestTop = -Infinity;
    var offset = (window.innerHeight || 768) * 0.28;
    targets.forEach(function (entry) {
      var top = 0;
      try { top = entry.section.getBoundingClientRect().top || 0; } catch (err) { top = 0; }
      if (top - offset <= 0 && top > bestTop) {
        best = entry;
        bestTop = top;
      }
    });
    if (!best) best = targets[0];
    targets.forEach(function (entry) {
      entry.link.classList.toggle('is-active', entry === best);
      if (entry === best) entry.link.setAttribute('aria-current', 'true');
      else entry.link.removeAttribute('aria-current');
    });
    if (targets._activeLink !== best.link) {
      targets._activeLink = best.link;
      updateLeftBadge(best.link);
      saveLessonOrigin(topic());
      var leftRail = railState.leftEl;
      if (leftRail && isDockedSide('left', railState.tier) && !railState.leftCollapsed) {
        scrollRailToChild(leftRail, best.link);
      }
    }
  }

  function bindSpy(links, flagName) {
    if (!links.length || doc.documentElement.dataset[flagName]) return;
    doc.documentElement.dataset[flagName] = 'true';
    var targets = buildSpyTargets(links);
    if (!targets.length) return;
    if (!links.some(function (link) { return link.classList.contains('is-active'); })) {
      targets[0].link.classList.add('is-active');
    }
    var ticking = false;
    var onScroll = function () {
      if (ticking) return;
      ticking = true;
      nextFrame(function () {
        ticking = false;
        spyUpdate(targets);
      });
    };
    window.addEventListener('scroll', onScroll, { passive: true });
    window.addEventListener('resize', onScroll);
    spyUpdate(targets);
  }

  function closeTopbarMenus(restoreFocus) {
    all('[data-chapter-menu], [data-mastery-menu]', doc).forEach(function (menu) {
      var trigger = one('[data-chapter-trigger], [data-mastery-trigger]', menu);
      var popover = one('[data-chapter-popover], [data-mastery-popover]', menu);
      if (!trigger || !popover || popover.hidden) return;
      popover.hidden = true;
      trigger.setAttribute('aria-expanded', 'false');
      if (restoreFocus && typeof trigger.focus === 'function') {
        try { trigger.focus({ preventScroll: true }); } catch (e) { trigger.focus(); }
      }
    });
  }

  function initChapterMenu(root) {
    all('[data-chapter-menu], [data-mastery-menu]', root).forEach(function (menu) {
      if (!ready(menu)) return;
      var trigger = one('[data-chapter-trigger], [data-mastery-trigger]', menu);
      var popover = one('[data-chapter-popover], [data-mastery-popover]', menu);
      if (!trigger || !popover) return;
      trigger.addEventListener('click', function (event) {
        event.preventDefault();
        var willOpen = Boolean(popover.hidden);
        closeTopbarMenus(false);
        popover.hidden = !willOpen;
        trigger.setAttribute('aria-expanded', String(willOpen));
        if (willOpen) {
          var active = one('.chapter-link.is-active', popover) || one('a.chapter-link', popover);
          if (active && typeof active.focus === 'function') {
            try { active.focus({ preventScroll: true }); } catch (e) { active.focus(); }
          }
        }
      });
      popover.addEventListener('click', function (event) {
        var link = event.target && event.target.closest ? event.target.closest('a.chapter-link') : null;
        if (link) closeTopbarMenus(false);
      });
      menu.addEventListener('keydown', function (event) {
        if (event.key === 'Escape' && !popover.hidden) {
          event.preventDefault();
          event.stopPropagation();
          closeTopbarMenus(true);
          return;
        }
        if (popover.hidden) {
          if (event.key === 'ArrowDown' && doc.activeElement === trigger) {
            event.preventDefault();
            trigger.click();
          }
          return;
        }
        var links = all('a.chapter-link', popover);
        if (!links.length) return;
        var idx = links.indexOf(doc.activeElement);
        if (event.key === 'ArrowDown') {
          event.preventDefault();
          links[(idx + 1) % links.length].focus();
        } else if (event.key === 'ArrowUp') {
          event.preventDefault();
          links[(idx <= 0 ? links.length : idx) - 1].focus();
        }
      });
    });
  }

  function initScroll(root) {
    var rail = one('.rail-left', root);
    var links = all('[data-outline-link]', root);
    if (links.length && rail) bindSpy(links, 'learnSpyBound');
    var refLinks = all('.ref-index a[href^="#"]', root);
    if (refLinks.length && one('[data-surface="reference"]')) bindSpy(refLinks, 'learnRefSpyBound');

    var bars = all('[data-reading-progress]');
    if (bars.length && !doc.documentElement.dataset.learnProgressBound) {
      doc.documentElement.dataset.learnProgressBound = 'true';
      var ticking = false;
      var maxScroll = 0;
      var measure = function () {
        maxScroll = (doc.documentElement.scrollHeight || 0) - (window.innerHeight || 0);
        if (maxScroll < 0) maxScroll = 0;
      };
      var paint = function () {
        ticking = false;
        var ratio = maxScroll > 0 ? Math.min(1, Math.max(0, (window.scrollY || 0) / maxScroll)) : 0;
        bars.forEach(function (bar) { bar.style.width = Math.round(ratio * 100) + '%'; });
      };
      var schedule = function () {
        if (ticking) return;
        ticking = true;
        nextFrame(paint);
      };
      measure();
      paint();
      window.addEventListener('scroll', schedule, { passive: true });
      window.addEventListener('resize', function () { measure(); schedule(); });
      window.addEventListener('load', function () { measure(); schedule(); });
    }
  }

  /* ---------------------------------------------------------------- */
  /* Global keyboard                                                   */
  /* ---------------------------------------------------------------- */

  function bindDocumentOnce() {
    if (docBound) return;
    docBound = true;
    doc.addEventListener('keydown', function (event) {
      if (event.key === 'Tab' && trapOverlayTab(event)) return;
      if (event.defaultPrevented) return;
      if (event.key === 'Escape') {
        closeAllTips();
        closeTopbarMenus(true);
        closeOverlays(true);
        return;
      }
      if (event.key === '/') {
        if (isTyping(event.target) || event.metaKey || event.ctrlKey || event.altKey) return;
        var field = one('[data-ref-filter]') || one('[data-hub-search]');
        if (!field) return;
        event.preventDefault();
        field.focus();
        if (typeof field.select === 'function') field.select();
        return;
      }
      if (event.metaKey || event.ctrlKey || event.altKey) return;
      if (isTyping(event.target)) return;
      if (event.key === '[' && railState.leftEl) {
        event.preventDefault();
        toggleRail('left');
        return;
      }
      if (event.key === ']' && railState.rightEl && !railState.notesEmpty) {
        event.preventDefault();
        toggleRail('right');
        return;
      }
      if (!/^[1-9]$/.test(event.key)) return;
      var quiz = event.target && event.target.closest ? event.target.closest('.learn-quiz') : null;
      if (!quiz || quiz.dataset.answered === 'true') quiz = firstUnansweredQuiz();
      if (!quiz) return;
      var options = all('[data-quiz-option]', quiz);
      var option = options[Number(event.key) - 1];
      if (!option) return;
      event.preventDefault();
      answerQuiz(quiz, option);
    }, true);
    doc.addEventListener('click', function (event) {
      var target = event.target;
      if (!target || typeof target.closest !== 'function') return;
      if (!target.closest('[data-chapter-menu]') && !target.closest('[data-mastery-menu]')) closeTopbarMenus(false);
      if (target.closest('.learn-term-tip') || target.closest('.term[data-term]')) return;
      closePinnedTips();
    }, true);
    window.addEventListener('scroll', function () {
      if (!hasOpenTip) return;
      closePinnedTips();
    }, { passive: true });
  }

  /* ---------------------------------------------------------------- */
  /* Init                                                              */
  /* ---------------------------------------------------------------- */

  function init(root) {
    var scope = root && root.querySelectorAll ? root : doc;
    initTheme();
    var data = topic();
    hydrateTopic(scope, data);
    hydrateBackToLesson(scope, data);
    hydrateTerms(scope, data);
    initSteppers(scope);
    initPredicts(scope);
    initQuizzes(scope);
    initCompares(scope);
    initTerms(scope);
    initCitations(scope);
    initCheckpoints(scope);
    initLandmarks(scope);
    initCodeBlocks(scope);
    initRefFilters(scope);
    initHubs(scope);
    initChapterMenu(scope);
    initRails(scope);
    initToc(scope);
    initScroll(scope);
    initRefOrigin(scope, data);
    bindDocumentOnce();
    return scope;
  }

  function initCitations(root) {
    var prose = root.querySelector('.prose') || root;
    var inlineByKey = Object.create(null);
    var lastOrigin = Object.create(null);
    var cursorByKey = Object.create(null);

    function keyFromSourceHref(href) {
      if (!href || href.indexOf('#source-') !== 0) return '';
      return href.slice('#source-'.length);
    }

    function clearCiteHighlights() {
      all('.sidenote.is-highlighted, .prose .cite-ref.is-highlighted', root).forEach(function (el) {
        el.classList.remove('is-highlighted');
      });
    }

    all('.prose a.cite-ref[href^="#source-"]', root).forEach(function (link) {
      if (link.closest('.rail-right')) return;
      var cid = link.getAttribute('data-cite') || keyFromSourceHref(link.getAttribute('href'));
      if (!cid) return;
      if (!inlineByKey[cid]) inlineByKey[cid] = [];
      inlineByKey[cid].push(link);
      if (!link.id) {
        link.id = 'cite-' + cid.replace(/[^a-zA-Z0-9_-]+/g, '-') + '-' + inlineByKey[cid].length;
      }
      if (link.dataset.citeBound === 'true') return;
      link.dataset.citeBound = 'true';
      link.addEventListener('click', function (event) {
        var note = doc.getElementById('source-' + cid);
        if (!note) return;
        event.preventDefault();
        if (railState.rightCollapsed) {
          setRailState('right', false, { trigger: link, manageFocus: false });
        }
        lastOrigin[cid] = link;
        cursorByKey[cid] = inlineByKey[cid].indexOf(link);
        clearCiteHighlights();
        note.classList.add('is-highlighted');
        if (isOverlaySide('right', railState.tier) && railState.rightEl) {
          scrollRailToChild(railState.rightEl, note, true);
        } else if (typeof note.scrollIntoView === 'function') {
          note.scrollIntoView({ behavior: motionBehavior(), block: 'nearest' });
        }
        try { window.history.replaceState(null, '', '#source-' + cid); } catch (e) {}
      });
    });

    all('.rail-right .sidenote a.cite-ref', root).forEach(function (backLink) {
      var note = backLink.closest('.sidenote');
      var cid = backLink.getAttribute('data-cite-backref') ||
        keyFromSourceHref(backLink.getAttribute('href')) ||
        (note && note.id && note.id.indexOf('source-') === 0 ? note.id.slice('source-'.length) : '');
      var targets = cid ? (inlineByKey[cid] || []) : [];
      if (!targets.length) {
        var span = doc.createElement('span');
        span.className = 'sidenote-num';
        span.textContent = backLink.textContent;
        backLink.replaceWith(span);
        return;
      }
      backLink.setAttribute('href', '#' + targets[0].id);
      if (targets.length > 1) {
        backLink.setAttribute('title', 'Jump to citation in chapter (click again to cycle ' + targets.length + ' occurrences)');
      } else if (!backLink.getAttribute('title')) {
        backLink.setAttribute('title', 'Jump to citation in chapter');
      }
      if (backLink.dataset.citeBound === 'true') return;
      backLink.dataset.citeBound = 'true';
      backLink.addEventListener('click', function (event) {
        event.preventDefault();
        if (isOverlaySide('right', railState.tier) && !railState.rightCollapsed) {
          setRailState('right', true, { restoreFocus: false });
        }
        var target;
        if (lastOrigin[cid]) {
          target = lastOrigin[cid];
          var idx = targets.indexOf(target);
          cursorByKey[cid] = (idx + 1) % targets.length;
          lastOrigin[cid] = null;
        } else {
          var cur = typeof cursorByKey[cid] === 'number' ? cursorByKey[cid] : 0;
          target = targets[cur % targets.length];
          cursorByKey[cid] = (cur + 1) % targets.length;
        }
        clearCiteHighlights();
        target.classList.add('is-highlighted');
        if (typeof target.scrollIntoView === 'function') {
          target.scrollIntoView({ behavior: motionBehavior(), block: 'center' });
        }
        if (typeof target.focus === 'function') {
          try { target.focus({ preventScroll: true }); } catch (e) { target.focus(); }
        }
        try { window.history.replaceState(null, '', '#' + target.id); } catch (e) {}
      });
    });
  }

  /* learn-assets-version: 1.3.12 */
  window.LearnKit = { version: '1.3.12', init: init };

  if (doc.readyState === 'loading') {
    doc.addEventListener('DOMContentLoaded', function () { init(doc); }, { once: true });
  } else {
    init(doc);
  }
}());
