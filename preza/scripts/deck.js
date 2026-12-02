(() => {
  'use strict';

  let revealInstance = null;
  let isDeckReady = false;
  let s3PulseTimer = null;
  let s3PulseCursor = 0;
  let chatTypingTimer = null;
  let chatSweepTimers = [];

  const CHAT_PROMPT = 'Какие дела у меня сегодня?';

  const CHAT_MODELS = {
    claude: {
      logo: 'assets/logo-claude.svg',
      label: 'Claude · Opus 5.5'
    },
    gigachat: {
      logo: 'assets/logo-gigachat.png',
      label: 'GigaChat · GigaChat 3'
    },
    gemini: {
      logo: 'assets/logo-gemini.svg',
      label: 'Gemini · Gemini 3.6 Flash'
    },
    chatgpt: {
      logo: 'assets/logo-openai.svg',
      label: 'ChatGPT · GPT‑6 Astra'
    }
  };

  function isPrintMode() {
    return (
      window.location.search.includes('print-pdf') ||
      document.documentElement.classList.contains('reveal-print')
    );
  }

  function prefersReducedMotion() {
    return (
      typeof window.matchMedia === 'function' &&
      window.matchMedia('(prefers-reduced-motion: reduce)').matches
    );
  }

  function toggleFullscreen() {
    const doc = document;
    const el = doc.documentElement;
    const isFull = Boolean(doc.fullscreenElement || doc.webkitFullscreenElement);
    if (!isFull) {
      const req = el.requestFullscreen || el.webkitRequestFullscreen;
      if (typeof req === 'function') {
        const res = req.call(el);
        if (res && typeof res.catch === 'function') res.catch(() => {});
      }
    } else {
      const exit = doc.exitFullscreen || doc.webkitExitFullscreen;
      if (typeof exit === 'function') {
        const res = exit.call(doc);
        if (res && typeof res.catch === 'function') res.catch(() => {});
      }
    }
  }

  function syncSlideTheme(slideEl) {
    const active =
      slideEl ||
      (revealInstance && typeof revealInstance.getCurrentSlide === 'function'
        ? revealInstance.getCurrentSlide()
        : document.querySelector('.reveal .slides section'));
    const theme = (active && active.getAttribute('data-slide-theme')) || 'light';
    document.body.dataset.slideTheme = theme;
  }

  function updateHudCounter() {
    const el = document.getElementById('hud-counter');
    if (!el) return;
    const total = document.querySelectorAll('.reveal .slides section').length || 1;
    const indexh =
      revealInstance && typeof revealInstance.getIndices === 'function'
        ? revealInstance.getIndices().h || 0
        : 0;
    el.textContent = `${indexh + 1} / ${total}`;
  }

  function animateHeroSlide() {
    const slide = document.getElementById('slide-hero');
    if (!slide) return;

    const discountEl = document.getElementById('hero-kpi-discount');
    const floatCards = slide.querySelectorAll('.hero-float-card');
    const copyItems = slide.querySelectorAll(
      '.hero-banner-h1, .hero-banner-sub, .hero-banner-ctas, .hero-banner-foot'
    );

    if (isPrintMode() || prefersReducedMotion() || typeof window.gsap === 'undefined') {
      if (discountEl) discountEl.textContent = '−30%';
      return;
    }

    const gsap = window.gsap;
    gsap.killTweensOf(floatCards);
    gsap.killTweensOf(copyItems);
    if (discountEl) gsap.killTweensOf(discountEl);

    gsap.fromTo(
      floatCards,
      { opacity: 0, scale: 0.92 },
      {
        opacity: 1,
        scale: 1,
        duration: 0.72,
        stagger: 0.09,
        ease: 'power3.out',
        clearProps: 'opacity,transform'
      }
    );

    gsap.fromTo(
      copyItems,
      { opacity: 0, y: 16 },
      {
        opacity: 1,
        y: 0,
        duration: 0.62,
        stagger: 0.08,
        delay: 0.06,
        ease: 'power3.out',
        clearProps: 'opacity,transform'
      }
    );

    if (discountEl) {
      const targetVal = Number(discountEl.getAttribute('data-countup')) || 30;
      const counter = { val: 0 };
      discountEl.textContent = '−0%';
      gsap.to(counter, {
        val: targetVal,
        duration: 0.9,
        delay: 0.16,
        ease: 'power3.out',
        onUpdate: () => {
          discountEl.textContent = `−${Math.round(counter.val)}%`;
        },
        onComplete: () => {
          discountEl.textContent = `−${targetVal}%`;
        }
      });
    }
  }

  function syncSlide2Spotlight(active, animate) {
    const stage = document.getElementById('s2-stage');
    if (!stage) return;
    stage.classList.toggle('is-spotlight', Boolean(active));

    if (
      active &&
      animate &&
      !isPrintMode() &&
      !prefersReducedMotion() &&
      typeof window.gsap !== 'undefined'
    ) {
      const checks = stage.querySelectorAll('.tbl-pillar-check');
      if (checks.length) {
        window.gsap.killTweensOf(checks);
        window.gsap.fromTo(
          checks,
          { scale: 0.8 },
          {
            scale: 1,
            duration: 0.36,
            stagger: 0.04,
            ease: 'back.out(2.2)',
            clearProps: 'transform'
          }
        );
      }
    }
  }

  function animateSlide2Entrance() {
    const slide = document.getElementById('slide-compare');
    if (!slide) return;

    if (isPrintMode()) {
      syncSlide2Spotlight(true, false);
      return;
    }

    const head = slide.querySelector('.s2-head');
    const rows = slide.querySelectorAll('.tbl-row');
    const pillar = slide.querySelector('.tbl-pillar');
    const targets = [];
    if (head) targets.push(head);
    rows.forEach((r) => targets.push(r));
    if (pillar) targets.push(pillar);

    if (prefersReducedMotion() || typeof window.gsap === 'undefined' || !targets.length) {
      return;
    }

    const gsap = window.gsap;
    gsap.killTweensOf(targets);
    gsap.fromTo(
      targets,
      { opacity: 0, y: 14 },
      {
        opacity: 1,
        y: 0,
        duration: 0.48,
        stagger: 0.045,
        ease: 'power3.out',
        clearProps: 'opacity,transform'
      }
    );
  }

  function syncSlide2FromFragments() {
    const slide = document.getElementById('slide-compare');
    if (!slide) return;
    const isSpotlight = Boolean(slide.querySelector('.clicker-step.fragment.visible'));
    syncSlide2Spotlight(isSpotlight, false);
  }

  function stopSlide3Pulse() {
    if (s3PulseTimer) {
      clearInterval(s3PulseTimer);
      s3PulseTimer = null;
    }
    document.querySelectorAll('#slide-mcp .mcp-chip.is-ping').forEach((el) => {
      el.classList.remove('is-ping');
    });
  }

  function startSlide3Pulse(customOnly) {
    stopSlide3Pulse();
    if (isPrintMode() || prefersReducedMotion()) return;

    const selector = customOnly
      ? '#slide-mcp .mcp-cluster[data-origin="custom"] .mcp-chip'
      : '#slide-mcp .mcp-chip';
    const chips = Array.from(document.querySelectorAll(selector));
    if (!chips.length) return;

    const tick = () => {
      chips.forEach((c) => c.classList.remove('is-ping'));
      const activeChip = chips[s3PulseCursor % chips.length];
      if (activeChip) activeChip.classList.add('is-ping');
      s3PulseCursor = (s3PulseCursor + 1) % chips.length;
    };
    tick();
    s3PulseTimer = setInterval(tick, 700);
  }

  function setSlide3Stage(stage, animate) {
    const stageEl = document.getElementById('s3-stage');
    if (!stageEl) return;

    const prevStage = stageEl.dataset.stage || 'schedule';
    stageEl.dataset.stage = stage;

    const pill = document.getElementById('s3-stage-pill');
    if (pill) {
      pill.classList.remove('is-all', 'is-custom');
      if (stage === 'all') {
        pill.textContent = 'Все 23 MCP‑инструмента';
        pill.classList.add('is-all');
      } else if (stage === 'custom') {
        pill.textContent = '19 самописных MCP';
        pill.classList.add('is-custom');
      } else {
        pill.textContent = 'Расписание · PG Cron';
      }
    }

    const badge = document.getElementById('s3-mcp-count-badge');
    if (badge) {
      badge.textContent =
        stage === 'custom' ? '19 самописных Вектора' : '23 / 23 инструментов';
    }

    const schedCards = stageEl.querySelectorAll('.s3-sched-card, .s3-marquee-card');
    const ribbon = stageEl.querySelector('.s3-ribbon');
    const clusters = stageEl.querySelectorAll('.mcp-cluster');
    const allChips = stageEl.querySelectorAll('.mcp-chip');
    const customChips = stageEl.querySelectorAll('.mcp-cluster[data-origin="custom"] .mcp-chip');

    if (typeof window.gsap !== 'undefined') {
      window.gsap.killTweensOf(schedCards);
      if (ribbon) window.gsap.killTweensOf(ribbon);
      window.gsap.killTweensOf(clusters);
      window.gsap.killTweensOf(allChips);
      window.gsap.set([schedCards, ribbon, clusters, allChips].filter(Boolean), {
        clearProps: 'opacity,transform'
      });
    }

    if (isPrintMode() || prefersReducedMotion() || typeof window.gsap === 'undefined') {
      stopSlide3Pulse();
      return;
    }

    const gsap = window.gsap;

    if (stage === 'schedule') {
      stopSlide3Pulse();
      if (animate) {
        gsap.fromTo(
          schedCards,
          { opacity: 0, y: 16 },
          {
            opacity: 1,
            y: 0,
            duration: 0.48,
            stagger: 0.08,
            ease: 'power3.out',
            clearProps: 'opacity,transform'
          }
        );
      }
      return;
    }

    if (stage === 'all') {
      if (animate && prevStage === 'schedule') {
        if (ribbon) {
          gsap.fromTo(
            ribbon,
            { opacity: 0, y: -10 },
            { opacity: 1, y: 0, duration: 0.36, ease: 'power2.out', clearProps: 'opacity,transform' }
          );
        }
        gsap.fromTo(
          clusters,
          { opacity: 0, scale: 0.86, y: 24 },
          {
            opacity: 1,
            scale: 1,
            y: 0,
            duration: 0.46,
            stagger: 0.055,
            ease: 'power3.out',
            clearProps: 'opacity,transform'
          }
        );
        gsap.fromTo(
          allChips,
          { opacity: 0, scale: 0.68, y: 18 },
          {
            opacity: 1,
            scale: 1,
            y: 0,
            duration: 0.45,
            stagger: { amount: 0.55, from: 'center' },
            ease: 'back.out(1.45)',
            clearProps: 'opacity,transform',
            onComplete: () => {
              if (stageEl.dataset.stage === 'all') startSlide3Pulse(false);
            }
          }
        );
      } else {
        startSlide3Pulse(false);
      }
      return;
    }

    if (stage === 'custom') {
      if (animate) {
        gsap.fromTo(
          customChips,
          { scale: 0.92 },
          {
            scale: 1,
            duration: 0.36,
            stagger: { amount: 0.32, from: 'start' },
            ease: 'back.out(1.8)',
            clearProps: 'transform'
          }
        );
      }
      startSlide3Pulse(true);
    }
  }

  function syncSlide3FromFragments(animate) {
    const slide = document.getElementById('slide-mcp');
    if (!slide) return;
    const visCount = slide.querySelectorAll('.clicker-step.fragment.visible').length;
    const stage = visCount >= 2 ? 'custom' : visCount === 1 ? 'all' : 'schedule';
    setSlide3Stage(stage, animate);
  }

  function animateSlide3Entrance() {
    const slide = document.getElementById('slide-mcp');
    if (!slide) return;

    if (isPrintMode()) {
      setSlide3Stage('custom', false);
      return;
    }

    const head = slide.querySelector('.s3-head');
    if (head && !prefersReducedMotion() && typeof window.gsap !== 'undefined') {
      window.gsap.killTweensOf(head);
      window.gsap.fromTo(
        head,
        { opacity: 0, y: 12 },
        { opacity: 1, y: 0, duration: 0.44, ease: 'power3.out', clearProps: 'opacity,transform' }
      );
    }
    syncSlide3FromFragments(true);
  }

  function stopChatTimers() {
    if (chatTypingTimer) {
      clearInterval(chatTypingTimer);
      chatTypingTimer = null;
    }
    if (chatSweepTimers.length) {
      chatSweepTimers.forEach((tid) => clearTimeout(tid));
      chatSweepTimers = [];
    }
  }

  function setChatModel(modelKey) {
    const meta = CHAT_MODELS[modelKey] || CHAT_MODELS.claude;
    const slide = document.getElementById('slide-chat');
    if (!slide) return;

    slide.querySelectorAll('.chat-model').forEach((btn) => {
      btn.classList.toggle('is-active', btn.dataset.model === modelKey);
    });

    const headLogo = document.getElementById('chat-head-logo');
    const headName = document.getElementById('chat-head-name');
    const compLogo = document.getElementById('chat-comp-logo');
    const compModel = document.getElementById('chat-comp-model');

    if (headLogo) headLogo.setAttribute('src', meta.logo);
    if (headName) headName.textContent = meta.label;
    if (compLogo) compLogo.setAttribute('src', meta.logo);
    if (compModel) compModel.textContent = meta.label;
  }

  function startChatTyping() {
    stopChatTimers();
    const typedEl = document.getElementById('chat-typed-text');
    const inputLine = document.getElementById('chat-input-line');
    const sendBtn = document.getElementById('chat-send-btn');
    if (!typedEl || !inputLine) return;

    inputLine.classList.remove('is-placeholder');
    if (sendBtn) sendBtn.classList.remove('is-ready');

    if (isPrintMode() || prefersReducedMotion()) {
      typedEl.textContent = CHAT_PROMPT;
      if (sendBtn) sendBtn.classList.add('is-ready');
      return;
    }

    let idx = 0;
    typedEl.textContent = '';
    chatTypingTimer = setInterval(() => {
      idx += 1;
      typedEl.textContent = CHAT_PROMPT.slice(0, idx);
      if (idx >= CHAT_PROMPT.length) {
        clearInterval(chatTypingTimer);
        chatTypingTimer = null;
        if (sendBtn) sendBtn.classList.add('is-ready');
      }
    }, 32);
  }

  function setChatStage(stage, animate) {
    const app = document.getElementById('chat-app');
    if (!app) return;

    stopChatTimers();
    app.dataset.stage = stage;

    const typedEl = document.getElementById('chat-typed-text');
    const inputLine = document.getElementById('chat-input-line');
    const sendBtn = document.getElementById('chat-send-btn');
    const userRow = app.querySelector('.chat-user-row');
    const reply1 = document.getElementById('chat-reply-1');
    const reply2 = document.getElementById('chat-reply-2');

    if (typeof window.gsap !== 'undefined') {
      window.gsap.killTweensOf([userRow, reply1, reply2].filter(Boolean));
      window.gsap.set([userRow, reply1, reply2].filter(Boolean), {
        clearProps: 'opacity,transform'
      });
    }

    if (stage === 'typing') {
      setChatModel('gigachat');
      startChatTyping();
      return;
    }

    if (inputLine) inputLine.classList.add('is-placeholder');
    if (typedEl) typedEl.textContent = 'Спросите ещё или смените модель...';
    if (sendBtn) sendBtn.classList.remove('is-ready');

    if (stage === 'sent') {
      setChatModel('gigachat');
      if (animate && !isPrintMode() && !prefersReducedMotion() && typeof window.gsap !== 'undefined') {
        const items = [userRow, reply1].filter(Boolean);
        window.gsap.fromTo(
          items,
          { opacity: 0, y: 12 },
          {
            opacity: 1,
            y: 0,
            duration: 0.42,
            stagger: 0.12,
            ease: 'power2.out',
            clearProps: 'opacity,transform'
          }
        );
      }
      return;
    }

    if (stage === 'switched') {
      if (animate && !isPrintMode() && !prefersReducedMotion()) {
        const order = ['gigachat', 'gemini', 'chatgpt', 'claude'];
        order.forEach((mk, i) => {
          const tid = setTimeout(() => {
            if (app.dataset.stage === 'switched') setChatModel(mk);
          }, i * 110);
          chatSweepTimers.push(tid);
        });
        if (reply2 && typeof window.gsap !== 'undefined') {
          const items = Array.from(reply2.children);
          window.gsap.killTweensOf(items);
          window.gsap.fromTo(
            items,
            { opacity: 0, y: 10 },
            {
              opacity: 1,
              y: 0,
              duration: 0.36,
              delay: 0.16,
              stagger: 0.12,
              ease: 'power2.out',
              clearProps: 'opacity,transform'
            }
          );
        }
      } else {
        setChatModel('claude');
      }
    }
  }

  function syncChatFromFragments(animate) {
    const slide = document.getElementById('slide-chat');
    if (!slide) return;
    const visCount = slide.querySelectorAll('.clicker-step.fragment.visible').length;
    const stage = visCount >= 2 ? 'switched' : visCount === 1 ? 'sent' : 'typing';
    setChatStage(stage, animate);
  }

  function animateSlideChatEntrance() {
    const slide = document.getElementById('slide-chat');
    if (!slide) return;

    if (isPrintMode()) {
      setChatStage('switched', false);
      return;
    }

    const head = slide.querySelector('.sc-head');
    const app = document.getElementById('chat-app');
    const targets = [head, app].filter(Boolean);

    if (!prefersReducedMotion() && typeof window.gsap !== 'undefined' && targets.length) {
      window.gsap.killTweensOf(targets);
      window.gsap.fromTo(
        targets,
        { opacity: 0, y: 14 },
        {
          opacity: 1,
          y: 0,
          duration: 0.48,
          stagger: 0.08,
          ease: 'power3.out',
          clearProps: 'opacity,transform'
        }
      );
    }

    syncChatFromFragments(false);
  }

  function setWorkStage(stage, animate) {
    const app = document.getElementById('wk-app');
    if (!app) return;

    app.dataset.stage = stage;

    const turn2 = document.getElementById('wk-turn2');
    const inputLine = document.getElementById('wk-input-line');
    const composerText = document.getElementById('wk-composer-text');
    const sendBtn = document.getElementById('wk-send-btn');
    const doneFoot = app.querySelector('.wk-swarm-foot-done');
    const bars = Array.from(app.querySelectorAll('.wk-bar-fill'));
    const turn2Children = turn2 ? Array.from(turn2.children) : [];
    const activeTools =
      stage === 'subagents'
        ? new Set(['office', 'skills', 'subagents', 'team', 'pipelines'])
        : new Set(['office', 'skills']);

    app.querySelectorAll('.wk-stage-pill').forEach((pill) => {
      pill.classList.toggle('is-active', pill.dataset.wkPill === stage);
    });

    app.querySelectorAll('.wk-tool-pill').forEach((tool) => {
      tool.classList.toggle('is-on', activeTools.has(tool.dataset.tool));
    });

    if (inputLine && composerText) {
      if (stage === 'docs') {
        inputLine.classList.remove('is-placeholder');
        composerText.textContent = 'Теперь проверь 15 .sql сдач из GitHub через субагентов';
        if (sendBtn) sendBtn.classList.add('is-ready');
      } else {
        inputLine.classList.add('is-placeholder');
        composerText.textContent = 'Опишите задачу или прикрепите файлы проекта...';
        if (sendBtn) sendBtn.classList.remove('is-ready');
      }
    }

    if (typeof window.gsap !== 'undefined') {
      const clearNodes = [...turn2Children, doneFoot].filter(Boolean);
      window.gsap.killTweensOf([...clearNodes, ...bars]);
      window.gsap.set(clearNodes, { clearProps: 'opacity,transform' });
    }

    if (stage === 'subagents') {
      if (animate && !isPrintMode() && !prefersReducedMotion() && typeof window.gsap !== 'undefined') {
        if (turn2Children.length) {
          window.gsap.fromTo(
            turn2Children,
            { opacity: 0, y: 10 },
            {
              opacity: 1,
              y: 0,
              duration: 0.34,
              stagger: 0.12,
              ease: 'power2.out',
              clearProps: 'opacity,transform'
            }
          );
        }
        window.gsap.fromTo(
          bars,
          { width: '0%' },
          {
            width: '100%',
            duration: 0.50,
            delay: 0.22,
            stagger: 0.08,
            ease: 'power2.out'
          }
        );
        if (doneFoot) {
          window.gsap.fromTo(
            doneFoot,
            { opacity: 0, y: 5 },
            {
              opacity: 1,
              y: 0,
              duration: 0.28,
              delay: 0.45,
              ease: 'power2.out',
              clearProps: 'opacity,transform'
            }
          );
        }
      } else {
        bars.forEach((bar) => {
          bar.style.width = '100%';
        });
      }
    } else {
      bars.forEach((bar) => {
        bar.style.width = '0%';
      });
    }
  }

  function syncWorkFromFragments(animate) {
    const slide = document.getElementById('slide-work');
    if (!slide) return;
    const visCount = slide.querySelectorAll('.clicker-step.fragment.visible').length;
    setWorkStage(visCount >= 1 ? 'subagents' : 'docs', animate);
  }

  function animateSlideWorkEntrance() {
    const slide = document.getElementById('slide-work');
    if (!slide) return;

    if (isPrintMode()) {
      setWorkStage('subagents', false);
      return;
    }

    const head = slide.querySelector('.wk-head');
    const app = document.getElementById('wk-app');
    const targets = [head, app].filter(Boolean);

    if (!prefersReducedMotion() && typeof window.gsap !== 'undefined' && targets.length) {
      window.gsap.killTweensOf(targets);
      window.gsap.fromTo(
        targets,
        { opacity: 0, y: 14 },
        {
          opacity: 1,
          y: 0,
          duration: 0.48,
          stagger: 0.08,
          ease: 'power3.out',
          clearProps: 'opacity,transform'
        }
      );
    }

    syncWorkFromFragments(false);
  }

  function setChallengesStage(stage, animate) {
    const stageEl = document.getElementById('ch-stage');
    if (!stageEl) return;

    stageEl.dataset.stage = stage;

    const sols = Array.from(stageEl.querySelectorAll('.ch-solution'));
    const evoSteps = Array.from(stageEl.querySelectorAll('.ch-evo-step'));
    const fastBars = Array.from(stageEl.querySelectorAll('.ch-bench-bar.is-fast'));
    const summary = document.getElementById('ch-summary');
    const clearNodes = [...sols, ...evoSteps, summary].filter(Boolean);

    if (typeof window.gsap !== 'undefined') {
      window.gsap.killTweensOf([...clearNodes, ...fastBars]);
      if (clearNodes.length) window.gsap.set(clearNodes, { clearProps: 'opacity,transform' });
      if (fastBars.length) window.gsap.set(fastBars, { clearProps: 'width' });
    }

    if (stage === 'solved' && animate && !isPrintMode() && !prefersReducedMotion() && typeof window.gsap !== 'undefined') {
      if (sols.length) {
        window.gsap.fromTo(
          sols,
          { opacity: 0, y: 10 },
          {
            opacity: 1,
            y: 0,
            duration: 0.36,
            stagger: 0.08,
            ease: 'power2.out',
            clearProps: 'opacity,transform'
          }
        );
      }
      if (evoSteps.length) {
        window.gsap.fromTo(
          evoSteps,
          { opacity: 0, y: 8 },
          {
            opacity: 1,
            y: 0,
            duration: 0.30,
            delay: 0.08,
            stagger: 0.10,
            ease: 'power2.out',
            clearProps: 'opacity,transform'
          }
        );
      }
      if (fastBars.length) {
        window.gsap.fromTo(
          fastBars,
          { width: '100%' },
          {
            width: '20%',
            duration: 0.55,
            delay: 0.20,
            ease: 'power2.out',
            clearProps: 'width'
          }
        );
      }
      if (summary) {
        window.gsap.fromTo(
          summary,
          { opacity: 0, y: 8 },
          {
            opacity: 1,
            y: 0,
            duration: 0.34,
            delay: 0.28,
            ease: 'power2.out',
            clearProps: 'opacity,transform'
          }
        );
      }
    }
  }

  function syncChallengesFromFragments(animate) {
    const slide = document.getElementById('slide-challenges');
    if (!slide) return;
    const visCount = slide.querySelectorAll('.clicker-step.fragment.visible').length;
    setChallengesStage(visCount >= 1 ? 'solved' : 'problems', animate);
  }

  function animateSlideChallengesEntrance() {
    const slide = document.getElementById('slide-challenges');
    if (!slide) return;

    if (isPrintMode()) {
      setChallengesStage('solved', false);
      return;
    }

    const head = slide.querySelector('.ch-head');
    const cards = Array.from(slide.querySelectorAll('.ch-card'));
    const targets = [head, ...cards].filter(Boolean);

    if (!prefersReducedMotion() && typeof window.gsap !== 'undefined' && targets.length) {
      window.gsap.killTweensOf(targets);
      window.gsap.fromTo(
        targets,
        { opacity: 0, y: 14 },
        {
          opacity: 1,
          y: 0,
          duration: 0.44,
          stagger: 0.07,
          ease: 'power3.out',
          clearProps: 'opacity,transform'
        }
      );
    }

    syncChallengesFromFragments(false);
  }

  const ROUTING_MODES = {
    uptime: {
      decision: 'Проблемы у провайдера?',
      activeBranch: 'bot',
      top: {
        label: 'основной',
        title: 'DeepSeek V4 Pro',
        sub: 'DeepSeek',
        badge: 'Сбой'
      },
      bot: {
        label: 'резерв',
        title: 'DeepSeek V4 Pro',
        sub: 'Baidu Cloud',
        badge: 'Обслуживает'
      }
    },
    cost: {
      decision: 'Есть дешевле?',
      activeBranch: 'top',
      top: {
        label: 'Да',
        title: 'Claude Opus 5.5',
        sub: 'Пул Вектора · без VPN',
        badge: '−5% дешевле'
      },
      bot: {
        label: 'Нет',
        title: 'Claude Opus 5.5',
        sub: 'Офиц. подписка + VPN',
        badge: 'Офиц. цена'
      }
    },
    latency: {
      decision: 'Где первый токен быстрее?',
      activeBranch: 'bot',
      top: {
        label: 'Нет',
        title: 'GLM‑5.3 Flash',
        sub: 'Z.AI',
        badge: 'TTFT 15.2 с'
      },
      bot: {
        label: 'Да',
        title: 'GLM‑5.3 Flash',
        sub: 'Volcengine',
        badge: 'TTFT 3.6 с'
      }
    }
  };

  function setRoutingMode(mode, animate) {
    const shell = document.getElementById('rt-shell');
    if (!shell) return;

    const cfg = ROUTING_MODES[mode] || ROUTING_MODES.uptime;
    const resolvedMode = ROUTING_MODES[mode] ? mode : 'uptime';
    shell.dataset.mode = resolvedMode;

    shell.querySelectorAll('.rt-tab').forEach((btn) => {
      btn.classList.toggle('is-active', btn.dataset.rtTab === resolvedMode);
    });

    shell.querySelectorAll('.rt-foot-item').forEach((item) => {
      item.classList.toggle('is-active', item.dataset.rtFoot === resolvedMode);
    });

    const isTop = cfg.activeBranch === 'top';
    const decisionEl = document.getElementById('rt-decision');
    const decisionTextEl = document.getElementById('rt-decision-text');
    const labelTop = document.getElementById('rt-label-top');
    const labelBot = document.getElementById('rt-label-bot');
    const pathTop = document.getElementById('rt-path-top');
    const pathBot = document.getElementById('rt-path-bot');
    const pulseStem = document.getElementById('rt-pulse-stem');
    const pulseTop = document.getElementById('rt-pulse-top');
    const pulseBot = document.getElementById('rt-pulse-bot');
    const nodeTop = document.getElementById('rt-node-top');
    const nodeBot = document.getElementById('rt-node-bot');

    if (decisionTextEl) decisionTextEl.textContent = cfg.decision;
    if (labelTop) {
      labelTop.textContent = cfg.top.label;
      labelTop.classList.toggle('is-active', isTop);
    }
    if (labelBot) {
      labelBot.textContent = cfg.bot.label;
      labelBot.classList.toggle('is-active', !isTop);
    }

    const titleTop = document.getElementById('rt-title-top');
    const subTop = document.getElementById('rt-sub-top');
    const badgeTop = document.getElementById('rt-badge-top');
    const titleBot = document.getElementById('rt-title-bot');
    const subBot = document.getElementById('rt-sub-bot');
    const badgeBot = document.getElementById('rt-badge-bot');

    if (titleTop) titleTop.textContent = cfg.top.title;
    if (subTop) subTop.textContent = cfg.top.sub;
    if (badgeTop) badgeTop.textContent = cfg.top.badge;
    if (titleBot) titleBot.textContent = cfg.bot.title;
    if (subBot) subBot.textContent = cfg.bot.sub;
    if (badgeBot) badgeBot.textContent = cfg.bot.badge;

    if (nodeTop) nodeTop.classList.toggle('is-active', isTop);
    if (nodeBot) nodeBot.classList.toggle('is-active', !isTop);

    if (pathTop) {
      pathTop.classList.toggle('is-active', isTop);
      pathTop.classList.toggle('is-dashed', !isTop);
    }
    if (pathBot) {
      pathBot.classList.toggle('is-active', !isTop);
      pathBot.classList.toggle('is-dashed', isTop);
    }

    const showPulse = !isPrintMode() && !prefersReducedMotion();
    if (pulseStem) pulseStem.classList.toggle('is-on', showPulse);
    if (pulseTop) pulseTop.classList.toggle('is-on', showPulse && isTop);
    if (pulseBot) pulseBot.classList.toggle('is-on', showPulse && !isTop);

    const activeNode = isTop ? nodeTop : nodeBot;
    const animTargets = [decisionEl, activeNode].filter(Boolean);
    if (typeof window.gsap !== 'undefined' && animTargets.length) {
      window.gsap.killTweensOf(animTargets);
      window.gsap.set(animTargets, { clearProps: 'transform' });
      if (animate && showPulse) {
        window.gsap.fromTo(
          animTargets,
          { y: 6, scale: 0.985 },
          {
            y: 0,
            scale: 1,
            duration: 0.34,
            stagger: 0.06,
            ease: 'power2.out',
            clearProps: 'transform'
          }
        );
      }
    }
  }

  function syncRoutingFromFragments(animate) {
    const slide = document.getElementById('slide-routing');
    if (!slide) return;
    const visCount = slide.querySelectorAll('.clicker-step.fragment.visible').length;
    const mode = visCount >= 2 ? 'latency' : visCount === 1 ? 'cost' : 'uptime';
    setRoutingMode(mode, animate);
  }

  function animateSlideRoutingEntrance() {
    const slide = document.getElementById('slide-routing');
    if (!slide) return;

    if (isPrintMode()) {
      setRoutingMode('cost', false);
      return;
    }

    const head = slide.querySelector('.rt-head');
    const shell = document.getElementById('rt-shell');
    const targets = [head, shell].filter(Boolean);

    if (!prefersReducedMotion() && typeof window.gsap !== 'undefined' && targets.length) {
      window.gsap.killTweensOf(targets);
      window.gsap.fromTo(
        targets,
        { opacity: 0, y: 14 },
        {
          opacity: 1,
          y: 0,
          duration: 0.46,
          stagger: 0.08,
          ease: 'power3.out',
          clearProps: 'opacity,transform'
        }
      );
    }

    syncRoutingFromFragments(false);
  }

  function renderFinalQr() {
    const box = document.getElementById('fin-qr-box');
    if (!box || box.querySelector('svg') || typeof window.qrcode !== 'function') return;
    const qr = window.qrcode(0, 'M');
    qr.addData('https://vektorpro.tech');
    qr.make();
    box.innerHTML = qr.createSvgTag({ cellSize: 5, margin: 0, scalable: true });
  }

  function animateSlideFinalEntrance() {
    renderFinalQr();
    const slide = document.getElementById('slide-final');
    if (!slide || isPrintMode() || prefersReducedMotion() || typeof window.gsap === 'undefined') return;

    const copyItems = Array.from(
      slide.querySelectorAll('.fin-title, .fin-sub, .fin-plans, .fin-actions, .fin-foot')
    );
    const qrHalo = document.getElementById('fin-qr-halo');

    window.gsap.killTweensOf([...copyItems, qrHalo].filter(Boolean));
    if (copyItems.length) {
      window.gsap.fromTo(
        copyItems,
        { opacity: 0, y: 14 },
        {
          opacity: 1,
          y: 0,
          duration: 0.46,
          stagger: 0.06,
          ease: 'power3.out',
          clearProps: 'opacity,transform'
        }
      );
    }
    if (qrHalo) {
      window.gsap.fromTo(
        qrHalo,
        { opacity: 0, y: 16, scale: 0.94 },
        {
          opacity: 1,
          y: 0,
          scale: 1,
          duration: 0.54,
          delay: 0.10,
          ease: 'power3.out',
          clearProps: 'opacity,transform'
        }
      );
    }
  }

  function runSlideAnimations(slideEl) {
    if (!slideEl) return;
    if (slideEl.id !== 'slide-mcp') {
      stopSlide3Pulse();
    }
    if (slideEl.id !== 'slide-chat') {
      stopChatTimers();
    }
    if (slideEl.id === 'slide-hero') {
      animateHeroSlide();
    } else if (slideEl.id === 'slide-chat') {
      animateSlideChatEntrance();
    } else if (slideEl.id === 'slide-compare') {
      syncSlide2FromFragments();
      animateSlide2Entrance();
    } else if (slideEl.id === 'slide-mcp') {
      animateSlide3Entrance();
    } else if (slideEl.id === 'slide-work') {
      animateSlideWorkEntrance();
    } else if (slideEl.id === 'slide-challenges') {
      animateSlideChallengesEntrance();
    } else if (slideEl.id === 'slide-routing') {
      animateSlideRoutingEntrance();
    } else if (slideEl.id === 'slide-final') {
      animateSlideFinalEntrance();
    }
  }

  function bindUiEvents() {
    const fsBtn = document.getElementById('btn-fullscreen');
    if (fsBtn) {
      fsBtn.addEventListener('click', toggleFullscreen);
    }

    document.querySelectorAll('#slide-chat .chat-model').forEach((btn) => {
      btn.addEventListener('click', () => {
        stopChatTimers();
        if (btn.dataset.model) setChatModel(btn.dataset.model);
      });
    });

    document.querySelectorAll('#slide-routing .rt-tab').forEach((btn) => {
      btn.addEventListener('click', () => {
        if (btn.dataset.rtTab) setRoutingMode(btn.dataset.rtTab, true);
      });
    });

    document.querySelectorAll('#slide-routing .rt-foot-item').forEach((item) => {
      item.addEventListener('click', () => {
        if (item.dataset.rtFoot) setRoutingMode(item.dataset.rtFoot, true);
      });
    });
  }

  function init() {
    renderFinalQr();

    if (isPrintMode()) {
      document.documentElement.classList.add('print-pdf');
      setChatStage('switched', false);
      syncSlide2Spotlight(true, false);
      setSlide3Stage('custom', false);
      setWorkStage('subagents', false);
      setChallengesStage('solved', false);
      setRoutingMode('cost', false);
    }

    bindUiEvents();
    syncSlideTheme(document.querySelector('.reveal .slides section'));
    updateHudCounter();

    if (typeof window.Reveal === 'undefined') {
      runSlideAnimations(document.getElementById('slide-hero'));
      return;
    }

    revealInstance = new window.Reveal({
      width: 1280,
      height: 720,
      margin: 0,
      minScale: 0.2,
      maxScale: 2.5,
      center: false,
      hash: true,
      controls: true,
      progress: true,
      slideNumber: false,
      navigationMode: 'linear',
      pdfSeparateFragments: false,
      transition: 'fade',
      transitionSpeed: 'fast',
      keyboard: {
        39: 'next',
        40: 'next',
        34: 'next',
        32: 'next',
        13: 'next',
        37: 'prev',
        38: 'prev',
        33: 'prev',
        8: 'prev',
        70: toggleFullscreen
      }
    });

    revealInstance.on('ready', (event) => {
      isDeckReady = true;
      renderFinalQr();
      const current = event && event.currentSlide ? event.currentSlide : revealInstance.getCurrentSlide();
      syncSlideTheme(current);
      updateHudCounter();
      if (isPrintMode()) {
        setChatStage('switched', false);
        syncSlide2Spotlight(true, false);
        setSlide3Stage('custom', false);
        setWorkStage('subagents', false);
        setChallengesStage('solved', false);
        setRoutingMode('cost', false);
      } else {
        syncChatFromFragments(false);
        syncSlide2FromFragments();
        syncSlide3FromFragments(false);
        syncWorkFromFragments(false);
        syncChallengesFromFragments(false);
        syncRoutingFromFragments(false);
      }
      requestAnimationFrame(() => {
        runSlideAnimations(current);
      });
    });

    revealInstance.on('fragmentshown', () => {
      if (!isDeckReady) return;
      const current = revealInstance.getCurrentSlide();
      if (!current) return;
      if (current.id === 'slide-chat') {
        syncChatFromFragments(true);
      } else if (current.id === 'slide-compare') {
        syncSlide2Spotlight(Boolean(current.querySelector('.clicker-step.fragment.visible')), true);
      } else if (current.id === 'slide-mcp') {
        syncSlide3FromFragments(true);
      } else if (current.id === 'slide-work') {
        syncWorkFromFragments(true);
      } else if (current.id === 'slide-challenges') {
        syncChallengesFromFragments(true);
      } else if (current.id === 'slide-routing') {
        syncRoutingFromFragments(true);
      }
    });

    revealInstance.on('fragmenthidden', () => {
      if (!isDeckReady) return;
      const current = revealInstance.getCurrentSlide();
      if (!current) return;
      if (current.id === 'slide-chat') {
        syncChatFromFragments(true);
      } else if (current.id === 'slide-compare') {
        syncSlide2Spotlight(Boolean(current.querySelector('.clicker-step.fragment.visible')), true);
      } else if (current.id === 'slide-mcp') {
        syncSlide3FromFragments(true);
      } else if (current.id === 'slide-work') {
        syncWorkFromFragments(true);
      } else if (current.id === 'slide-challenges') {
        syncChallengesFromFragments(true);
      } else if (current.id === 'slide-routing') {
        syncRoutingFromFragments(true);
      }
    });

    revealInstance.on('slidechanged', (event) => {
      const current = event && event.currentSlide ? event.currentSlide : revealInstance.getCurrentSlide();
      syncSlideTheme(current);
      updateHudCounter();
      if (current && current.id === 'slide-chat') {
        syncChatFromFragments(false);
      } else if (current && current.id === 'slide-compare') {
        syncSlide2FromFragments();
      } else if (current && current.id === 'slide-mcp') {
        syncSlide3FromFragments(false);
      } else if (current && current.id === 'slide-work') {
        syncWorkFromFragments(false);
      } else if (current && current.id === 'slide-challenges') {
        syncChallengesFromFragments(false);
      } else if (current && current.id === 'slide-routing') {
        syncRoutingFromFragments(false);
      }
      requestAnimationFrame(() => {
        runSlideAnimations(current);
      });
    });

    revealInstance.on('pdf-ready', () => {
      renderFinalQr();
      syncSlideTheme(document.querySelector('.reveal .slides section'));
      const discountEl = document.getElementById('hero-kpi-discount');
      if (discountEl) discountEl.textContent = '−30%';
      setChatStage('switched', false);
      syncSlide2Spotlight(true, false);
      setSlide3Stage('custom', false);
      setWorkStage('subagents', false);
      setChallengesStage('solved', false);
      setRoutingMode('cost', false);
    });

    revealInstance.initialize();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
