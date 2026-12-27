// FRIDAY — Holographic Personal AI HUD Logic
(() => {
  'use strict';

  const $ = (id) => document.getElementById(id);
  const hud = () => window.FridayHUD || {
    setState() {}, replayBoot() {}, dismissBoot() {}, setBootLocked() {}, playChime() {}, triggerTaskBurst() {},
  };

  const state = {
    sessionId: localStorage.getItem('friday_session') || 'main',
    apiKey: localStorage.getItem('friday_api_key') || '',
    unlockToken: '', // In-memory only so every fresh app launch asks for passcode + plays welcome!
    lockEnabled: false,
    locked: false,
    unlockedOnce: false,
    status: null,
    sending: false,
    voiceReply: localStorage.getItem('friday_voice_reply') !== 'false', // On by default for Jarvis/Friday vibe
    handsFree: localStorage.getItem('friday_hands_free') === 'true',
    ttsEngine: localStorage.getItem('friday_tts_engine') || 'edge',
    ttsVoice: localStorage.getItem('friday_tts_voice') || 'en-GB-SoniaNeural',
    ttsRate: localStorage.getItem('friday_tts_rate') || '+0%',
    availableVoices: [],
    currentAudio: null,
    audioPaused: false,
    audioUrl: null,
    isSpeaking: false,
    recognition: null,
    unlockRecognition: null,
    listening: false,
    eventSource: null,
    pendingConfirms: [],
    activeConfirmId: null,
    currentFilesPath: '',
    sessions: [],
    welcomeShown: false,
  };

  function headers() {
    const h = { 'Content-Type': 'application/json' };
    if (state.apiKey) h['X-Friday-Key'] = state.apiKey;
    if (state.unlockToken) h['X-Friday-Token'] = state.unlockToken;
    return h;
  }

  async function api(path, opts = {}) {
    const res = await fetch(path, { ...opts, headers: { ...(opts.headers || {}), ...headers() } });
    const text = await res.text();
    let data;
    try { data = JSON.parse(text); } catch { data = { raw: text }; }
    if (res.status === 423) {
      showLockGate();
      throw new Error(data.error || 'HUD is locked');
    }
    if (!res.ok) throw new Error(data.error || data.message || `Request failed (${res.status})`);
    return data;
  }

  function esc(s) {
    return (s ?? '').toString()
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  function fmtTime(ts) {
    if (!ts) return '-';
    return new Date(ts * 1000).toLocaleString();
  }

  function fmtClock(d = new Date()) {
    return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', hour12: false });
  }

  function setStatus(kind, text, meta) {
    const dot = $('statusDot');
    if (dot) dot.className = 'dot ' + (kind || '');
    if ($('statusText')) $('statusText').textContent = text;
    if (meta !== undefined && $('statusMeta')) $('statusMeta').textContent = meta;
  }

  function toast(msg) {
    const el = $('statusMeta');
    if (!el) return;
    const prev = el.textContent;
    el.textContent = msg;
    setTimeout(() => { if (el.textContent === msg) el.textContent = prev; }, 2400);
  }

  const viewMeta = {
    chat:        { title: 'COMMAND HUD',         sub: 'Always Here. Always On.' },
    tasks:       { title: 'MISSION TASKS',       sub: 'Track objectives. Check them off to sync your core gauge.' },
    automations: { title: 'AUTOMATED PROTOCOLS', sub: 'Schedule recurring briefings, cron jobs, and reminders.' },
    files:       { title: 'WORKSPACE FILES',     sub: 'Browse files inside Friday’s sandboxed workspace directory.' },
    activity:    { title: 'TELEMETRY LOG',       sub: 'Real-time local log of actions executed by Friday.' },
    settings:    { title: 'SYSTEM CONFIG',       sub: 'MongoDB diagnostics, passcode security, and British neural voices.' },
  };

  function showView(name) {
    document.querySelectorAll('.nav-item').forEach(btn => btn.classList.toggle('active', btn.dataset.view === name));
    document.querySelectorAll('.view').forEach(v => v.classList.toggle('active', v.id === `view-${name}`));
    const meta = viewMeta[name] || viewMeta.chat;
    $('pageTitle').textContent = meta.title;
    $('pageSub').textContent = meta.sub;
    $('sidebar').classList.remove('open');
    if (name === 'tasks') loadTasks();
    if (name === 'automations') loadAutomations();
    if (name === 'files') loadFiles(state.currentFilesPath || '');
    if (name === 'activity') loadActivity();
    if (name === 'settings') { refreshStatus(); loadDbInfo(); loadVoiceConfig(); }
  }

  function renderMarkdown(text) {
    if (!text) return '';
    let s = esc(text);
    s = s.replace(/```([\s\S]*?)```/g, (_, code) => `<pre><code>${code.trim()}</code></pre>`);
    s = s.replace(/`([^`]+)`/g, '<code>$1</code>');
    s = s.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
    s = s.replace(/\*([^*\n]+)\*/g, '<em>$1</em>');
    s = s.replace(/(https?:\/\/[^\s<]+)/g, '<a href="$1" target="_blank" rel="noopener">$1</a>');
    s = s.replace(/^(?:- |\* )(.*)$/gm, '<li>$1</li>');
    s = s.replace(/(<li>.*<\/li>\n?)+/g, (block) => `<ul style="margin:8px 0 8px 18px;padding:0">${block}</ul>`);
    s = s.replace(/\n/g, '<br>');
    s = s.replace(/<br><ul/g, '<ul').replace(/<\/ul><br>/g, '</ul>').replace(/<br><pre>/g, '<pre>').replace(/<\/pre><br>/g, '</pre>');
    return s;
  }

  function assistantAvatarHTML() {
    return `<div class="msg-avatar"><img src="/assets/friday-avatar-icon.jpg" alt="F" onerror="this.remove();" /><span>F</span></div>`;
  }

  function addMessage(role, text, meta) {
    const wrap = document.createElement('div');
    wrap.className = `msg msg-${role}`;
    const avatarHtml = role === 'user'
      ? `<div class="msg-avatar">U</div>`
      : assistantAvatarHTML();
    wrap.innerHTML = `${avatarHtml}<div class="msg-bubble"><div class="msg-name">${esc(role === 'user' ? (state.status?.user || 'You') : (state.status?.name || 'Friday'))}</div><div class="msg-text">${renderMarkdown(text)}</div>${meta ? `<div class="msg-meta">${esc(meta)}</div>` : ''}</div>`;
    $('messages').appendChild(wrap);
    $('messages').scrollTop = $('messages').scrollHeight;
    return wrap;
  }

  function addTyping() {
    const wrap = document.createElement('div');
    wrap.className = 'msg msg-assistant';
    wrap.id = 'typingMsg';
    wrap.innerHTML = `${assistantAvatarHTML()}<div class="msg-bubble"><div class="msg-name">${esc(state.status?.name || 'Friday')}</div><div class="msg-text"><span class="typing"><span></span><span></span><span></span></span></div><div class="live-tools" id="liveToolLog"></div></div>`;
    $('messages').appendChild(wrap);
    $('messages').scrollTop = $('messages').scrollHeight;
  }

  function removeTyping() {
    const el = $('typingMsg');
    if (el) el.remove();
  }

  function updateLiveTool(toolName, status, durationMs) {
    const log = $('liveToolLog');
    if (!log) return;
    let pill = log.querySelector(`[data-live-tool="${CSS.escape(toolName)}"]`);
    if (!pill) {
      pill = document.createElement('span');
      pill.className = 'tool-pill';
      pill.dataset.liveTool = toolName;
      log.appendChild(pill);
    }
    if (status === 'start') {
      pill.className = 'tool-pill';
      pill.textContent = `⚡ ${toolName}...`;
    } else if (status === 'ok') {
      pill.className = 'tool-pill done';
      pill.textContent = `✓ ${toolName}${durationMs != null ? ` (${Math.round(durationMs)}ms)` : ''}`;
    } else {
      pill.className = 'tool-pill error';
      pill.textContent = `✕ ${toolName}`;
    }
  }

  // --- Boot / Single-User Passcode & Voice Unlock ---
  function setUnlockStatus(msg, isError = false) {
    const el = $('unlockStatus');
    if (!el) return;
    el.textContent = msg || '';
    el.classList.toggle('error', isError);
  }

  function showLockGate() {
    state.locked = true;
    state.unlockToken = '';
    stopSpeaking();
    const gate = $('unlockGate');
    const hint = $('bootHint');
    if (hint) hint.hidden = true;
    if (gate) gate.hidden = false;
    setUnlockStatus('Speak your code word or type your passcode.');
    hud().setBootLocked(true, () => {
      if (hint) hint.hidden = true;
      if (gate) gate.hidden = false;
      setTimeout(() => { try { $('unlockInput').focus(); } catch {} }, 60);
    });
    hud().replayBoot();
  }

  async function tryUnlock(passcode, source = 'text') {
    const cleaned = (passcode || '').trim();
    if (!cleaned) {
      setUnlockStatus('Please enter or speak your passcode.', true);
      return;
    }
    setUnlockStatus(source === 'voice' ? `Verifying "${cleaned}"...` : 'Verifying...');
    try {
      const res = await fetch('/api/auth/unlock', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', ...(state.apiKey ? { 'X-Friday-Key': state.apiKey } : {}) },
        body: JSON.stringify({ passcode: cleaned, source }),
      });
      const data = await res.json();
      if (!res.ok || !data.ok) {
        hud().playChime('error');
        const gate = $('unlockGate');
        if (gate) { gate.classList.remove('shake'); void gate.offsetWidth; gate.classList.add('shake'); }
        setUnlockStatus(data.error || 'Access denied. Try again.', true);
        if ($('unlockInput')) $('unlockInput').value = '';
        return;
      }
      stopUnlockMic();
      state.unlockToken = data.token;
      state.locked = false;
      state.unlockedOnce = true;
      if ($('unlockInput')) $('unlockInput').value = '';
      if ($('unlockGate')) $('unlockGate').hidden = true;
      hud().setBootLocked(false, null);
      hud().playChime('unlock');
      hud().dismissBoot();
      await onEnterHUD(data.welcome || null);
    } catch (e) {
      setUnlockStatus(`Connection error: ${e.message}`, true);
    }
  }

  function startUnlockMic() {
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SR) {
      setUnlockStatus('Voice unlock unavailable in this browser — type passcode.', true);
      return;
    }
    if (state.unlockRecognition) {
      stopUnlockMic();
      return;
    }
    const rec = new SR();
    rec.lang = 'en-US';
    rec.interimResults = false;
    rec.continuous = false;
    rec.onstart = () => {
      if ($('unlockMicBtn')) $('unlockMicBtn').classList.add('listening');
      setUnlockStatus('Listening for passcode...');
    };
    rec.onend = () => {
      state.unlockRecognition = null;
      if ($('unlockMicBtn')) $('unlockMicBtn').classList.remove('listening');
    };
    rec.onerror = (e) => {
      state.unlockRecognition = null;
      if ($('unlockMicBtn')) $('unlockMicBtn').classList.remove('listening');
      setUnlockStatus(`Mic: ${e.error || 'error'} — try again or type passcode.`, true);
    };
    rec.onresult = (e) => {
      const spoken = e.results?.[0]?.[0]?.transcript || '';
      if (spoken) tryUnlock(spoken, 'voice');
    };
    state.unlockRecognition = rec;
    try { rec.start(); } catch (e) { setUnlockStatus(`Mic: ${e.message}`, true); }
  }

  function stopUnlockMic() {
    if (state.unlockRecognition) {
      try { state.unlockRecognition.stop(); } catch {}
      state.unlockRecognition = null;
    }
    if ($('unlockMicBtn')) $('unlockMicBtn').classList.remove('listening');
  }

  async function lockHud() {
    try { await api('/api/auth/lock', { method: 'POST' }); } catch {}
    if (state.eventSource) { try { state.eventSource.close(); } catch {} state.eventSource = null; }
    state.welcomeShown = false;
    showLockGate();
  }

  async function showWelcomeGreeting(welcomeObj = null) {
    try {
      const w = welcomeObj || await api('/api/welcome');
      if (!w || !w.text) return;
      addMessage('assistant', w.text, 'Live welcome · say "Friday pause" to pause');
      if (state.voiceReply) {
        speak(w.spoken || w.text, true);
      }
    } catch { /* ignore */ }
  }

  async function onEnterHUD(welcomeObj = null) {
    await refreshStatus();
    connectEvents();
    await Promise.all([loadSessions(), loadHistory(), refreshTelemetry(), loadDbInfo(), loadVoiceConfig()]);
    if (!state.welcomeShown) {
      state.welcomeShown = true;
      await showWelcomeGreeting(welcomeObj);
    }
    if (state.handsFree && state.recognition && !state.listening) {
      try { state.recognition.start(); } catch {}
    }
  }

  // --- Real-time Server-Sent Events (SSE) ---
  function connectEvents() {
    if (state.eventSource) {
      try { state.eventSource.close(); } catch {}
      state.eventSource = null;
    }
    const params = new URLSearchParams();
    if (state.apiKey) params.set('key', state.apiKey);
    if (state.unlockToken) params.set('token', state.unlockToken);
    const qs = params.toString() ? `?${params.toString()}` : '';
    const es = new EventSource(`/api/events${qs}`);
    state.eventSource = es;

    es.onmessage = (ev) => {
      let evt;
      try { evt = JSON.parse(ev.data); } catch { return; }
      const d = evt.data || {};
      switch (evt.type) {
        case 'connected':
          if (Array.isArray(d.pending_confirms) && d.pending_confirms.length) {
            state.pendingConfirms = d.pending_confirms;
            showNextConfirm();
          }
          break;
        case 'hud_state':
          if (d.mode && !state.listening && !state.isSpeaking) hud().setState(d.mode);
          break;
        case 'tool_start':
          updateLiveTool(d.tool, 'start');
          setStatus('busy', `Running ${d.tool}...`, d.risk === 'confirm' ? 'awaiting approval' : 'executing tool');
          break;
        case 'tool_end':
          updateLiveTool(d.tool, d.ok ? 'ok' : 'error', d.duration_ms);
          break;
        case 'confirm_request':
          if (!state.pendingConfirms.some(c => c.id === d.id)) {
            state.pendingConfirms.push(d);
            showNextConfirm();
          }
          break;
        case 'confirm_resolved':
          state.pendingConfirms = state.pendingConfirms.filter(c => c.id !== d.id);
          if (state.activeConfirmId === d.id) {
            state.activeConfirmId = null;
            $('confirmOverlay').hidden = true;
            showNextConfirm();
          }
          break;
        case 'automation_event':
          if (d.phase === 'start') toast(`Running: ${d.name}`);
          if (d.phase === 'done') { toast(`Finished: ${d.name}`); refreshTelemetry(); }
          break;
      }
    };
  }

  function showNextConfirm() {
    if (state.activeConfirmId || !state.pendingConfirms.length) return;
    const req = state.pendingConfirms[0];
    state.activeConfirmId = req.id;
    $('confirmSummary').textContent = req.summary || `Allow Friday to run ${req.tool}?`;
    $('confirmArgs').textContent = JSON.stringify({ tool: req.tool, args: req.args || {} }, null, 2);
    $('confirmOverlay').hidden = false;
  }

  async function resolveActiveConfirm(approved) {
    const cid = state.activeConfirmId;
    if (!cid) return;
    $('confirmApproveBtn').disabled = true;
    $('confirmDenyBtn').disabled = true;
    try {
      await api(`/api/confirm/${encodeURIComponent(cid)}`, {
        method: 'POST',
        body: JSON.stringify({ approved }),
      });
    } catch {}
    state.pendingConfirms = state.pendingConfirms.filter(c => c.id !== cid);
    state.activeConfirmId = null;
    $('confirmOverlay').hidden = true;
    $('confirmApproveBtn').disabled = false;
    $('confirmDenyBtn').disabled = false;
    showNextConfirm();
  }

  // --- Sessions ---
  async function loadSessions() {
    try {
      const data = await api('/api/sessions');
      state.sessions = data.sessions || [];
      if (!state.sessions.some(s => s.session_id === state.sessionId)) {
        state.sessions.unshift({
          session_id: state.sessionId,
          title: state.sessionId === 'main' ? 'Main Session' : `Session ${state.sessionId.slice(-6)}`,
        });
      }
      renderSessionSelect();
    } catch {}
  }

  function renderSessionSelect() {
    const sel = $('sessionSelect');
    if (!sel) return;
    sel.innerHTML = state.sessions.map(s => {
      const label = s.title || s.session_id;
      const count = s.message_count ? ` (${s.message_count})` : '';
      return `<option value="${esc(s.session_id)}" ${s.session_id === state.sessionId ? 'selected' : ''}>${esc(label)}${esc(count)}</option>`;
    }).join('');
  }

  async function switchSession(sid) {
    if (!sid || sid === state.sessionId) return;
    state.sessionId = sid;
    localStorage.setItem('friday_session', sid);
    await loadHistory();
    toast('Session loaded');
  }

  async function createNewSession() {
    const sid = 'main-' + Math.random().toString(36).slice(2, 8);
    try {
      await api('/api/sessions', {
        method: 'POST',
        body: JSON.stringify({ session_id: sid, title: 'New Session' }),
      });
    } catch {}
    state.sessionId = sid;
    localStorage.setItem('friday_session', sid);
    $('messages').innerHTML = '';
    addMessage('assistant', 'New neural link session initialized. How can I assist?', fmtTime(Date.now() / 1000));
    await loadSessions();
    toast('New session');
  }

  async function renameCurrentSession() {
    const cur = state.sessions.find(s => s.session_id === state.sessionId);
    const next = prompt('Rename session:', cur?.title || state.sessionId);
    if (!next || !next.trim()) return;
    try {
      await api(`/api/sessions/${encodeURIComponent(state.sessionId)}`, {
        method: 'PATCH',
        body: JSON.stringify({ title: next.trim() }),
      });
      await loadSessions();
      toast('Session renamed');
    } catch (e) { alert(e.message); }
  }

  async function deleteCurrentSession() {
    if (!confirm('Delete this session and all its messages?')) return;
    try {
      await api(`/api/sessions/${encodeURIComponent(state.sessionId)}`, { method: 'DELETE' });
      state.sessionId = 'main';
      localStorage.setItem('friday_session', 'main');
      await loadSessions();
      await loadHistory();
      toast('Session deleted');
    } catch (e) { alert(e.message); }
  }

  // --- Chat ---
  async function loadHistory() {
    try {
      const data = await api(`/api/messages?session_id=${encodeURIComponent(state.sessionId)}&limit=200`);
      const msgs = data.messages || [];
      $('messages').innerHTML = '';
      if (!msgs.length) {
        addMessage('assistant', 'Neural link standing by. What’s the mission?', fmtTime(Date.now() / 1000));
        return;
      }
      for (const m of msgs) {
        if (m.role !== 'user' && m.role !== 'assistant') continue;
        const tools = m.meta?.tool_calls?.length ? `tools: ${m.meta.tool_calls.map(t => t.tool).join(', ')} · ` : '';
        addMessage(m.role, m.content, `${tools}${m.created_at ? fmtTime(m.created_at) : ''}`);
      }
    } catch {}
  }

  function setGaugeBusy(busy) {
    const tag = $('gaugeSubTag');
    const lbl = $('gaugeLbl');
    if (tag) tag.textContent = busy ? 'PROCESSING' : 'STANDBY';
    if (lbl) lbl.textContent = busy ? 'Thinking...' : 'Complete';
  }

  // Voice interrupt phrase check ("Friday pause", "stop", "hold on", "resume", etc.)
  function handleVoiceCommand(text) {
    const low = (text || '').toLowerCase().replace(/[^a-z0-9\s]/g, ' ').replace(/\s+/g, ' ').trim();
    if (!low) return false;

    const pausePhrases = [
      'friday pause', 'pause', 'pause friday', 'hold on', 'wait a second', 'wait',
      'friday stop', 'stop friday', 'stop talking', 'stop speaking', 'quiet',
      'be quiet', 'shut up', 'shh', 'hush', 'silence', 'mute', 'stop',
    ];
    const resumePhrases = [
      'friday resume', 'resume', 'resume friday', 'continue', 'keep talking',
      'unpause', 'go on', 'friday continue',
    ];

    if (pausePhrases.includes(low) || /\bfriday\s+(pause|stop|quiet|hold on|mute)\b/.test(low)) {
      if (state.isSpeaking || state.currentAudio || (window.speechSynthesis && window.speechSynthesis.speaking)) {
        pauseSpeaking();
        hud().playChime('pause');
        toast('Voice paused — say "Friday resume"');
        return true;
      }
      return false;
    }
    if (resumePhrases.includes(low) || /\bfriday\s+(resume|continue|unpause)\b/.test(low)) {
      if (state.audioPaused) {
        resumeSpeaking();
        toast('Resuming...');
        return true;
      }
      return false;
    }
    return false;
  }

  async function sendMessage(text) {
    const msg = (text ?? $('promptInput').value).trim();
    if (!msg) return;
    $('promptInput').value = '';
    autosizePrompt();

    // Instant local voice-control commands never wait on the LLM
    if (handleVoiceCommand(msg)) return;
    if (state.sending) return;

    addMessage('user', msg, fmtTime(Date.now() / 1000));
    state.sending = true;
    $('sendBtn').disabled = true;
    setStatus('busy', 'Neural Processing...', 'synthesizing response');
    hud().setState('thinking');
    setGaugeBusy(true);
    addTyping();

    try {
      const data = await api('/api/chat', {
        method: 'POST',
        body: JSON.stringify({ message: msg, session_id: state.sessionId }),
      });
      removeTyping();
      const reply = data.reply || '(no reply)';
      const metaParts = [];
      if (data.tool_calls && data.tool_calls.length) {
        metaParts.push(`tools: ${data.tool_calls.map(t => t.tool).join(', ')}`);
      }
      metaParts.push(fmtTime(Date.now() / 1000));
      addMessage('assistant', reply, metaParts.join(' · '));
      setStatus('online', 'Online', `${state.status?.provider || 'llm'} ready`);
      refreshTelemetry();
      loadSessions();
      if (state.voiceReply) {
        speak(reply);
      } else {
        hud().setState('idle');
      }
    } catch (e) {
      removeTyping();
      addMessage('assistant', `Error: ${e.message}`, fmtTime(Date.now() / 1000));
      setStatus('error', 'Uplink Error', e.message);
      hud().setState('idle');
    } finally {
      state.sending = false;
      $('sendBtn').disabled = false;
      setGaugeBusy(false);
      $('promptInput').focus();
    }
  }

  function autosizePrompt() {
    const el = $('promptInput');
    el.style.height = 'auto';
    el.style.height = Math.min(el.scrollHeight, 150) + 'px';
  }

  // --- Voice Controls (Neural Edge TTS + Browser Fallback + Pause/Resume/Stop) ---
  function updateVoiceButtons() {
    const pauseBtn = $('voicePauseBtn');
    const stopBtn = $('voiceStopBtn');
    const pauseIcon = $('voicePauseIcon');
    const pauseLabel = $('voicePauseLabel');
    const active = state.isSpeaking || state.audioPaused;
    if (pauseBtn) pauseBtn.hidden = !active;
    if (stopBtn) stopBtn.hidden = !active;
    if (pauseIcon) pauseIcon.textContent = state.audioPaused ? '▶' : '❚❚';
    if (pauseLabel) pauseLabel.textContent = state.audioPaused ? 'Resume' : 'Pause';
  }

  function pauseSpeaking() {
    if (state.currentAudio) {
      if (!state.currentAudio.paused) {
        state.currentAudio.pause();
        state.audioPaused = true;
        state.isSpeaking = false;
        hud().setState('idle');
      }
    } else if (window.speechSynthesis && window.speechSynthesis.speaking) {
      window.speechSynthesis.pause();
      state.audioPaused = true;
      state.isSpeaking = false;
      hud().setState('idle');
    }
    updateVoiceButtons();
  }

  function resumeSpeaking() {
    if (state.currentAudio && state.audioPaused) {
      state.currentAudio.play().catch(() => {});
      state.audioPaused = false;
      state.isSpeaking = true;
      hud().setState('speaking');
    } else if (window.speechSynthesis && state.audioPaused) {
      window.speechSynthesis.resume();
      state.audioPaused = false;
      state.isSpeaking = true;
      hud().setState('speaking');
    }
    updateVoiceButtons();
  }

  function stopSpeaking() {
    if (state.currentAudio) {
      try { state.currentAudio.pause(); state.currentAudio.currentTime = 0; } catch {}
      state.currentAudio = null;
    }
    if (state.audioUrl) {
      try { URL.revokeObjectURL(state.audioUrl); } catch {}
      state.audioUrl = null;
    }
    if (window.speechSynthesis) {
      try { window.speechSynthesis.cancel(); } catch {}
    }
    state.isSpeaking = false;
    state.audioPaused = false;
    updateVoiceButtons();
    if (!state.sending && !state.listening) hud().setState('idle');
  }

  async function speak(text, force = false, overrideVoice = null) {
    if (!force && !state.voiceReply) return;
    stopSpeaking();
    const cleaned = (text || '').trim();
    if (!cleaned) return;

    if (state.ttsEngine === 'edge') {
      try {
        hud().setState('speaking');
        state.isSpeaking = true;
        updateVoiceButtons();
        const res = await fetch('/api/voice/speak', {
          method: 'POST',
          headers: headers(),
          body: JSON.stringify({
            text: cleaned,
            voice: overrideVoice || state.ttsVoice,
            rate: state.ttsRate,
          }),
        });
        if (!res.ok) throw new Error(`TTS HTTP ${res.status}`);
        const blob = await res.blob();
        const url = URL.createObjectURL(blob);
        state.audioUrl = url;
        const audio = new Audio(url);
        state.currentAudio = audio;
        audio.onplay = () => { state.isSpeaking = true; state.audioPaused = false; hud().setState('speaking'); updateVoiceButtons(); };
        audio.onpause = () => { if (audio.ended) return; state.isSpeaking = false; updateVoiceButtons(); };
        audio.onended = () => { stopSpeaking(); };
        audio.onerror = () => { stopSpeaking(); speakBrowserFallback(cleaned); };
        await audio.play();
        return;
      } catch {
        stopSpeaking();
      }
    }
    speakBrowserFallback(cleaned);
  }

  function speakBrowserFallback(text) {
    if (!window.speechSynthesis) return;
    const t = (text || '')
      .replace(/```[\s\S]*?```/g, ' code omitted ')
      .replace(/`[^`]+`/g, ' ')
      .replace(/https?:\/\/\S+/g, ' link ')
      .replace(/[*#_>-]/g, ' ')
      .trim();
    if (!t) return;
    window.speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(t.slice(0, 900));
    const voiceName = localStorage.getItem('friday_voice_name') || '';
    const voices = window.speechSynthesis.getVoices();
    const picked =
      voices.find(x => x.name === voiceName) ||
      voices.find(x => /en-GB/i.test(x.lang) && /female|sonia|libby|serena|martha|hazel|susan|kate/i.test(x.name)) ||
      voices.find(x => /en-GB/i.test(x.lang)) ||
      voices.find(x => /en/i.test(x.lang)) ||
      voices[0];
    if (picked) u.voice = picked;
    u.onstart = () => { state.isSpeaking = true; state.audioPaused = false; hud().setState('speaking'); updateVoiceButtons(); };
    u.onend = () => stopSpeaking();
    u.onerror = () => stopSpeaking();
    window.speechSynthesis.speak(u);
  }

  function initVoice() {
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (SR) {
      const rec = new SR();
      rec.lang = 'en-GB';
      rec.interimResults = true;
      rec.continuous = state.handsFree;
      rec.onstart = () => {
        state.listening = true;
        $('micBtn').classList.add('listening');
        $('micStatus').textContent = state.handsFree ? 'Hands-free active · say "Friday pause" to pause' : 'Listening...';
        if (!state.isSpeaking) hud().setState('listening');
      };
      rec.onend = () => {
        state.listening = false;
        $('micBtn').classList.remove('listening');
        $('micStatus').textContent = 'Mic ready · say "Friday pause" to pause';
        if (!state.sending && !state.isSpeaking) hud().setState('idle');
        if (state.handsFree && !state.locked && !state.sending) {
          setTimeout(() => { try { if (state.handsFree && !state.listening && !state.locked) rec.start(); } catch {} }, 350);
        }
      };
      rec.onerror = (e) => {
        state.listening = false;
        $('micBtn').classList.remove('listening');
        if (e.error !== 'no-speech' && e.error !== 'aborted') {
          $('micStatus').textContent = 'Mic: ' + (e.error || 'error');
        }
        if (!state.sending && !state.isSpeaking) hud().setState('idle');
      };
      rec.onresult = (e) => {
        let final = '', interim = '';
        for (let i = e.resultIndex; i < e.results.length; i++) {
          const t = e.results[i][0].transcript;
          if (e.results[i].isFinal) final += t;
          else interim += t;
        }
        const liveText = (final || interim).trim();
        // Allow instant pause/stop even mid-utterance!
        if (state.isSpeaking && /\b(friday pause|friday stop|pause|stop|hold on|quiet|shut up|mute)\b/i.test(liveText)) {
          handleVoiceCommand(liveText);
          $('promptInput').value = '';
          return;
        }
        // Ignore mic self-echo while Friday is speaking non-command text
        if (state.isSpeaking) return;
        $('promptInput').value = liveText;
        autosizePrompt();
        if (final) {
          const handled = handleVoiceCommand(final);
          if (handled) { $('promptInput').value = ''; autosizePrompt(); return; }
          sendMessage(final);
        }
      };
      state.recognition = rec;
      if ($('sysVoiceText')) $('sysVoiceText').textContent = 'READY';
      if ($('ledVoice')) $('ledVoice').className = 'led cyan';
    } else {
      $('micBtn').style.display = 'none';
      $('micStatus').textContent = 'Voice input unavailable in this browser';
      if ($('sysVoiceText')) $('sysVoiceText').textContent = 'N/A';
      if ($('ledVoice')) $('ledVoice').className = 'led off';
    }

    const v1 = $('voiceReplyToggle');
    const v2 = $('voiceReplyToggle2');
    v1.checked = state.voiceReply;
    v2.checked = state.voiceReply;
    const syncVoice = (val) => {
      state.voiceReply = val;
      localStorage.setItem('friday_voice_reply', String(val));
      v1.checked = val;
      v2.checked = val;
      if (!val) stopSpeaking();
    };
    v1.addEventListener('change', () => syncVoice(v1.checked));
    v2.addEventListener('change', () => syncVoice(v2.checked));

    const hf = $('handsFreeToggle');
    if (hf) {
      hf.checked = state.handsFree;
      hf.addEventListener('change', () => {
        state.handsFree = hf.checked;
        localStorage.setItem('friday_hands_free', String(state.handsFree));
        if (state.recognition) {
          state.recognition.continuous = state.handsFree;
          if (state.handsFree && !state.listening) {
            try { state.recognition.start(); } catch {}
          } else if (!state.handsFree && state.listening) {
            try { state.recognition.stop(); } catch {}
          }
        }
      });
    }

    loadBrowserVoices();
    if (window.speechSynthesis) window.speechSynthesis.onvoiceschanged = loadBrowserVoices;
  }

  function toggleMic() {
    if (!state.recognition) return;
    if (state.listening) {
      try { state.recognition.stop(); } catch {}
      return;
    }
    try { state.recognition.start(); } catch (e) { $('micStatus').textContent = 'Mic: ' + e.message; }
  }

  function loadBrowserVoices() {
    const sel = $('voiceSelect');
    if (!sel) return;
    if (!window.speechSynthesis) { sel.innerHTML = '<option>Not supported</option>'; return; }
    const voices = window.speechSynthesis.getVoices();
    const saved = localStorage.getItem('friday_voice_name') || '';
    sel.innerHTML = '<option value="">Auto (British female preferred)</option>';
    voices.forEach(v => {
      const opt = document.createElement('option');
      opt.value = v.name;
      opt.textContent = `${v.name} (${v.lang})`;
      if (v.name === saved) opt.selected = true;
      sel.appendChild(opt);
    });
  }

  async function loadVoiceConfig() {
    try {
      const cfg = await api('/api/voice/config');
      state.ttsEngine = cfg.engine || 'edge';
      state.ttsVoice = cfg.voice || 'en-GB-SoniaNeural';
      state.ttsRate = cfg.rate || '+0%';
      state.availableVoices = cfg.voices || [];
      localStorage.setItem('friday_tts_engine', state.ttsEngine);
      localStorage.setItem('friday_tts_voice', state.ttsVoice);
      localStorage.setItem('friday_tts_rate', state.ttsRate);
      if ($('ttsEngineSelect')) $('ttsEngineSelect').value = state.ttsEngine;
      if ($('ttsRateSelect')) $('ttsRateSelect').value = state.ttsRate;
      renderVoiceGrid();
    } catch {}
  }

  function renderVoiceGrid() {
    const grid = $('neuralVoiceGrid');
    if (!grid) return;
    grid.innerHTML = (state.availableVoices || []).map(v => {
      const selected = v.id === state.ttsVoice;
      return `<div class="voice-option ${selected ? 'selected' : ''}" data-voice-card="${esc(v.id)}">
        <div class="voice-option-head">
          <div class="voice-option-name">${esc(v.label)}</div>
          <span class="voice-option-tag">${esc(v.accent)}</span>
        </div>
        <div class="voice-option-actions">
          <button type="button" class="btn ghost small" data-preview-voice="${esc(v.id)}" data-sample="${esc(v.sample)}">▶ Audition</button>
          <button type="button" class="btn ${selected ? 'primary' : 'ghost'} small" data-select-voice="${esc(v.id)}">${selected ? '✓ Active' : 'Select'}</button>
        </div>
      </div>`;
    }).join('');
  }

  async function saveVoiceConfig(patch) {
    try {
      const cfg = await api('/api/voice/config', { method: 'POST', body: JSON.stringify(patch) });
      state.ttsEngine = cfg.engine;
      state.ttsVoice = cfg.voice;
      state.ttsRate = cfg.rate;
      localStorage.setItem('friday_tts_engine', state.ttsEngine);
      localStorage.setItem('friday_tts_voice', state.ttsVoice);
      localStorage.setItem('friday_tts_rate', state.ttsRate);
      renderVoiceGrid();
      toast(`Voice: ${state.ttsVoice}`);
    } catch (e) { alert(e.message); }
  }

  // --- Database Info (MongoDB Compass / SQLite) ---
  async function loadDbInfo() {
    try {
      const info = await api('/api/db/info');
      if ($('sDbBackend')) $('sDbBackend').textContent = (info.backend || '-').toUpperCase();
      if ($('sDbStatus')) $('sDbStatus').textContent = info.connected ? 'CONNECTED' : 'DISCONNECTED';
      if ($('sDbTarget')) $('sDbTarget').textContent = info.backend === 'mongodb' ? `${info.uri} / ${info.database}` : (info.path || 'SQLite');
      if ($('sDbCounts')) {
        const c = info.counts || {};
        $('sDbCounts').textContent = Object.entries(c).map(([k, v]) => `${k}:${v}`).join(' · ') || '-';
      }
      if ($('sDbHint')) {
        $('sDbHint').textContent = info.fallback_reason
          ? info.fallback_reason
          : (info.backend === 'mongodb'
            ? `Inspect live in MongoDB Compass → ${info.uri} → DB "${info.database}"`
            : 'Using SQLite fallback. Set FRIDAY_DB_BACKEND=mongodb in .env to connect MongoDB Compass.');
      }
    } catch {}
  }

  // --- Telemetry Gauge & Badges ---
  async function refreshTelemetry() {
    try {
      const [taskData, autoData] = await Promise.all([
        api('/api/tasks'),
        api('/api/automations'),
      ]);
      const tasks = taskData.tasks || [];
      const open = tasks.filter(t => t.status === 'open').length;
      const done = tasks.filter(t => t.status === 'done').length;
      const total = open + done;
      const pct = total ? Math.round((done / total) * 100) : 0;
      const autos = (autoData.automations || []).filter(a => a.enabled).length;

      if ($('navTaskBadge')) $('navTaskBadge').textContent = String(open);
      if ($('navAutoBadge')) $('navAutoBadge').textContent = String(autos);
      if ($('statOpenTasks')) $('statOpenTasks').textContent = String(open);
      if ($('statDoneTasks')) $('statDoneTasks').textContent = String(done);
      if ($('statActiveAutos')) $('statActiveAutos').textContent = String(autos);
      if ($('gaugeVal')) $('gaugeVal').textContent = `${pct}%`;

      const arc = $('gaugeArc');
      if (arc) {
        const circ = 339.29;
        arc.style.strokeDashoffset = String(circ - (circ * pct) / 100);
      }
    } catch {}
  }

  // --- Tasks ---
  async function loadTasks() {
    const status = $('taskFilter').value;
    const q = status ? `?status=${encodeURIComponent(status)}` : '';
    try {
      const data = await api('/api/tasks' + q);
      renderTasks(data.tasks || []);
      refreshTelemetry();
    } catch (e) {
      $('taskList').innerHTML = `<div class="empty">Could not load tasks: ${esc(e.message)}</div>`;
    }
  }

  function renderTasks(tasks) {
    const el = $('taskList');
    if (!tasks.length) {
      el.innerHTML = '<div class="empty">No tasks in this view. Add one above or ask Friday to create some.</div>';
      return;
    }
    el.innerHTML = tasks.map(t => `
      <div class="task-item">
        <button class="task-check ${t.status === 'done' ? 'done' : ''}" data-action="toggle" data-id="${t.id}" data-status="${t.status}" data-title="${esc(t.title)}" title="Toggle">${t.status === 'done' ? '✓' : ''}</button>
        <div class="task-body">
          <div class="task-title ${t.status === 'done' ? 'done' : ''}">${esc(t.title)}</div>
          <div class="task-meta">#${t.id} · ${esc(t.status)}${t.due_at ? ' · due ' + esc(fmtTime(t.due_at)) : ''} · ${esc(fmtTime(t.created_at))}</div>
        </div>
        <div class="task-actions">
          <button class="icon-action" data-action="cancel" data-id="${t.id}" title="Cancel">✕</button>
        </div>
      </div>`).join('');
  }

  async function addTask() {
    const title = $('taskTitleInput').value.trim();
    if (!title) return;
    $('addTaskBtn').disabled = true;
    try {
      await api('/api/tasks', { method: 'POST', body: JSON.stringify({ title }) });
      $('taskTitleInput').value = '';
      await loadTasks();
      toast('Task initialized');
    } catch (e) { alert(e.message); }
    finally { $('addTaskBtn').disabled = false; }
  }

  async function toggleTask(id, currentStatus, title) {
    const next = currentStatus === 'done' ? 'open' : 'done';
    try {
      await api(`/api/tasks/${id}`, { method: 'PATCH', body: JSON.stringify({ status: next }) });
      await loadTasks();
      if (next === 'done') hud().triggerTaskBurst(title || `Task #${id}`);
    } catch (e) { alert(e.message); }
  }

  async function cancelTask(id) {
    try {
      await api(`/api/tasks/${id}`, { method: 'PATCH', body: JSON.stringify({ status: 'cancelled' }) });
      await loadTasks();
    } catch (e) { alert(e.message); }
  }

  // --- Automations ---
  async function loadAutomations() {
    try {
      const data = await api('/api/automations');
      renderAutomations(data.automations || []);
      refreshTelemetry();
    } catch (e) {
      $('autoList').innerHTML = `<div class="empty">Could not load automations: ${esc(e.message)}</div>`;
    }
  }

  function renderAutomations(items) {
    const el = $('autoList');
    if (!items.length) {
      el.innerHTML = '<div class="empty">No automated protocols yet. Deploy one above.</div>';
      return;
    }
    el.innerHTML = items.map(a => {
      const prompt = (a.action_payload || {}).prompt || a.description || '';
      const next = a.next_run_at ? fmtTime(a.next_run_at) : '—';
      const last = a.last_run_at ? fmtTime(a.last_run_at) : 'never';
      const on = !!a.enabled;
      return `<div class="auto-item">
        <div class="auto-main">
          <div class="auto-name">${esc(a.name)} <span class="auto-badge ${on ? '' : 'off'}">${on ? 'active' : 'paused'}</span></div>
          <div class="auto-desc">${esc(prompt)}</div>
          <div class="auto-meta"><span>${esc(a.trigger)}: ${esc(a.schedule)}</span><span>next: ${esc(next)}</span><span>last: ${esc(last)}</span></div>
        </div>
        <div class="auto-actions">
          <button class="btn small ghost" data-auto-action="toggle" data-id="${a.id}" data-enabled="${on ? '1' : '0'}">${on ? 'Pause' : 'Resume'}</button>
          <button class="btn small danger" data-auto-action="delete" data-id="${a.id}">Delete</button>
        </div>
      </div>`;
    }).join('');
  }

  async function createAutomation() {
    const name = $('autoName').value.trim();
    const trigger = $('autoTrigger').value;
    let schedule = $('autoSchedule').value.trim();
    const prompt = $('autoPrompt').value.trim();
    if (!name || !schedule || !prompt) { alert('Name, schedule, and directive are required.'); return; }
    if (trigger === 'interval') {
      const mins = Number(schedule);
      if (!Number.isFinite(mins) || mins <= 0) { alert('Interval must be minutes.'); return; }
      schedule = String(Math.round(mins * 60));
    }
    $('createAutoBtn').disabled = true;
    try {
      await api('/api/automations', { method: 'POST', body: JSON.stringify({ name, trigger, schedule, prompt, enabled: true }) });
      $('autoName').value = ''; $('autoSchedule').value = ''; $('autoPrompt').value = '';
      await loadAutomations();
      toast('Protocol deployed');
    } catch (e) { alert(e.message); }
    finally { $('createAutoBtn').disabled = false; }
  }

  async function toggleAutomation(id, enabled) {
    try {
      await api(`/api/automations/${id}`, { method: 'PATCH', body: JSON.stringify({ enabled: !enabled }) });
      await loadAutomations();
    } catch (e) { alert(e.message); }
  }

  async function deleteAutomation(id) {
    if (!confirm('Delete this protocol?')) return;
    try {
      await api(`/api/automations/${id}`, { method: 'DELETE' });
      await loadAutomations();
    } catch (e) { alert(e.message); }
  }

  // --- Workspace Files (with nested folder navigation!) ---
  function fmtBytes(n) {
    if (!Number.isFinite(n)) return '';
    if (n < 1024) return `${n} B`;
    if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
    return `${(n / (1024 * 1024)).toFixed(1)} MB`;
  }

  async function loadFiles(relPath = '') {
    state.currentFilesPath = relPath;
    const el = $('fileList');
    try {
      const res = await api('/api/command', {
        method: 'POST',
        body: JSON.stringify({ tool: 'list_files', args: { path: relPath || '.' } }),
      });
      const items = Array.isArray(res.data) ? res.data : [];
      const backBtn = relPath
        ? `<button class="file-item" data-nav-up="1"><span>↩</span><span style="flex:1">.. (parent folder)</span></button>`
        : '';
      if (!items.length && !backBtn) {
        el.innerHTML = '<div class="empty">Workspace is empty. Ask Friday to take a note or create a file.</div>';
        return;
      }
      el.innerHTML = backBtn + items.map(item => {
        const full = relPath ? `${relPath}/${item.name}` : item.name;
        const icon = item.kind === 'dir' ? '▸' : '▤';
        const meta = item.kind === 'dir' ? 'dir' : fmtBytes(item.size);
        return `<button class="file-item" data-file="${esc(full)}" data-kind="${esc(item.kind)}"><span>${icon}</span><span style="flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis">${esc(item.name)}</span><span class="mono-dim">${esc(meta)}</span></button>`;
      }).join('');
    } catch (e) {
      el.innerHTML = `<div class="empty">Could not read workspace: ${esc(e.message)}</div>`;
    }
  }

  async function previewFile(path, kind = 'file') {
    if (kind === 'dir') {
      await loadFiles(path);
      return;
    }
    $('previewFileName').textContent = path;
    document.querySelectorAll('.file-item').forEach(b => b.classList.toggle('active', b.dataset.file === path));
    $('filePreview').textContent = 'Reading file...';
    try {
      const res = await api('/api/command', {
        method: 'POST',
        body: JSON.stringify({ tool: 'read_file', args: { path } }),
      });
      $('filePreview').textContent = res.output || '(empty file)';
    } catch (e) {
      $('filePreview').textContent = `Error: ${e.message}`;
    }
  }

  // --- Activity ---
  async function loadActivity() {
    try {
      const data = await api('/api/activity?limit=150');
      renderActivity(data.activity || []);
    } catch (e) {
      $('activityList').innerHTML = `<div class="empty">Could not load telemetry: ${esc(e.message)}</div>`;
    }
  }

  function renderActivity(items) {
    const el = $('activityList');
    if (!items.length) { el.innerHTML = '<div class="empty">No telemetry events yet.</div>'; return; }
    el.innerHTML = items.map(a => `
      <div class="activity-item">
        <div class="activity-time">${esc(fmtTime(a.created_at))}</div>
        <div class="activity-kind ${esc(a.kind || '')}">${esc(a.kind || 'info')}</div>
        <div class="activity-msg">${esc(a.message || '')}</div>
      </div>`).join('');
  }

  // --- Status / Settings ---
  async function refreshStatus() {
    try {
      const s = await api('/api/status');
      state.status = s;
      setStatus('online', 'Online', `${s.provider} · ${s.model} · ${(s.db_backend || '').toUpperCase()}`);
      const pill = $('providerPill');
      if (pill) pill.innerHTML = `<span class="pill-dot"></span><span>${esc(s.provider.toUpperCase())} / ${esc(s.model)}</span>`;
      if ($('heroGreeting')) $('heroGreeting').textContent = `Welcome back, ${s.user || 'Boss'}!`;
      if ($('sName')) $('sName').textContent = s.name;
      if ($('sUser')) $('sUser').textContent = s.user || 'Boss';
      if ($('sProvider')) $('sProvider').textContent = s.provider;
      if ($('sModel')) $('sModel').textContent = s.model;
      if ($('sWorkspace')) $('sWorkspace').textContent = s.workspace;
      if ($('sNtfy')) $('sNtfy').textContent = s.ntfy_configured ? 'Configured' : 'Not configured';
      if ($('lockHudBtn')) $('lockHudBtn').hidden = !s.lock_enabled;
      if ($('sysStateText')) $('sysStateText').textContent = 'ONLINE';
      if ($('ledSystem')) $('ledSystem').className = 'led green';
      if ($('sysLlmText')) $('sysLlmText').textContent = s.provider.toUpperCase();
      if ($('ledLlm')) $('ledLlm').className = 'led violet';
      if ($('sysNtfyText')) $('sysNtfyText').textContent = s.ntfy_configured ? 'ON' : 'OFF';
      if ($('ledNtfy')) $('ledNtfy').className = s.ntfy_configured ? 'led blue' : 'led off';
      if ($('globeModel')) $('globeModel').textContent = `model: ${s.model}`;
      if ($('globeTag')) $('globeTag').textContent = (s.db_backend || 'local').toUpperCase();
    } catch (e) {
      setStatus('error', 'Offline', e.message);
      if ($('sysStateText')) $('sysStateText').textContent = 'OFFLINE';
      if ($('ledSystem')) $('ledSystem').className = 'led off';
    }
  }

  async function savePasscode() {
    const cur = $('curPassInput').value;
    const nxt = $('newPassInput').value.trim();
    const st = $('passStatus');
    if (!nxt || nxt.length < 2) {
      if (st) st.textContent = 'Min 2 chars';
      return;
    }
    try {
      await api('/api/auth/passcode', {
        method: 'POST',
        body: JSON.stringify({ current_passcode: cur, new_passcode: nxt }),
      });
      $('curPassInput').value = '';
      $('newPassInput').value = '';
      if (st) st.textContent = 'Updated!';
      toast('Passcode updated');
      refreshStatus();
    } catch (e) {
      if (st) st.textContent = e.message;
    }
  }

  function bindEvents() {
    document.querySelectorAll('.nav-item[data-view]').forEach(btn => btn.addEventListener('click', () => showView(btn.dataset.view)));
    $('mobileMenu').addEventListener('click', () => $('sidebar').classList.toggle('open'));
    document.addEventListener('click', (e) => {
      const sb = $('sidebar');
      const mm = $('mobileMenu');
      if (window.innerWidth <= 960 && sb.classList.contains('open') && !sb.contains(e.target) && e.target !== mm) {
        sb.classList.remove('open');
      }
    });

    // Unlock gate
    if ($('unlockSubmitBtn')) $('unlockSubmitBtn').addEventListener('click', () => tryUnlock($('unlockInput').value, 'text'));
    if ($('unlockInput')) $('unlockInput').addEventListener('keydown', (e) => { if (e.key === 'Enter') tryUnlock($('unlockInput').value, 'text'); });
    if ($('unlockMicBtn')) $('unlockMicBtn').addEventListener('click', startUnlockMic);
    if ($('lockHudBtn')) $('lockHudBtn').addEventListener('click', lockHud);

    // Voice pause / resume / stop controls
    if ($('voicePauseBtn')) $('voicePauseBtn').addEventListener('click', () => {
      if (state.audioPaused) resumeSpeaking(); else pauseSpeaking();
    });
    if ($('voiceStopBtn')) $('voiceStopBtn').addEventListener('click', () => stopSpeaking());

    // HUD core state preview pills
    document.querySelectorAll('[data-hud-mode]').forEach(btn => {
      btn.addEventListener('click', () => hud().setState(btn.dataset.hudMode));
    });

    // Chat & Sessions
    $('sendBtn').addEventListener('click', () => sendMessage());
    $('promptInput').addEventListener('input', autosizePrompt);
    $('promptInput').addEventListener('keydown', (e) => {
      if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); sendMessage(); }
    });
    $('newSessionBtn').addEventListener('click', createNewSession);
    if ($('sessionSelect')) $('sessionSelect').addEventListener('change', (e) => switchSession(e.target.value));
    if ($('renameSessionBtn')) $('renameSessionBtn').addEventListener('click', renameCurrentSession);
    if ($('deleteSessionBtn')) $('deleteSessionBtn').addEventListener('click', deleteCurrentSession);

    $('micBtn').addEventListener('click', toggleMic);
    document.querySelectorAll('.quick-btn[data-prompt]').forEach(btn => {
      btn.addEventListener('click', () => {
        const p = btn.dataset.prompt;
        $('promptInput').value = p;
        autosizePrompt();
        $('promptInput').focus();
        if (!/[:\s]$/.test(p)) sendMessage(p);
      });
    });

    // Tasks
    $('addTaskBtn').addEventListener('click', addTask);
    $('taskTitleInput').addEventListener('keydown', (e) => { if (e.key === 'Enter') addTask(); });
    $('taskFilter').addEventListener('change', loadTasks);
    $('taskList').addEventListener('click', (e) => {
      const btn = e.target.closest('[data-action]');
      if (!btn) return;
      const id = Number(btn.dataset.id);
      if (btn.dataset.action === 'toggle') toggleTask(id, btn.dataset.status, btn.dataset.title);
      if (btn.dataset.action === 'cancel') cancelTask(id);
    });

    // Automations
    $('createAutoBtn').addEventListener('click', createAutomation);
    $('autoTrigger').addEventListener('change', () => {
      const trig = $('autoTrigger').value;
      if (trig === 'once') {
        $('autoScheduleLabel').textContent = 'Date & time (YYYY-MM-DD HH:MM)';
        $('autoSchedule').placeholder = '2026-12-28 09:00';
      } else if (trig === 'cron') {
        $('autoScheduleLabel').textContent = 'Cron (min hour dom mon dow)';
        $('autoSchedule').placeholder = '0 9 * * 1-5';
      } else {
        $('autoScheduleLabel').textContent = 'Interval (minutes)';
        $('autoSchedule').placeholder = '60';
      }
    });
    if ($('confirmApproveBtn')) $('confirmApproveBtn').addEventListener('click', () => resolveActiveConfirm(true));
    if ($('confirmDenyBtn')) $('confirmDenyBtn').addEventListener('click', () => resolveActiveConfirm(false));
    $('autoList').addEventListener('click', (e) => {
      const btn = e.target.closest('[data-auto-action]');
      if (!btn) return;
      const id = Number(btn.dataset.id);
      if (btn.dataset.autoAction === 'toggle') toggleAutomation(id, btn.dataset.enabled === '1');
      if (btn.dataset.autoAction === 'delete') deleteAutomation(id);
    });

    // Files
    $('refreshFilesBtn').addEventListener('click', () => loadFiles(state.currentFilesPath || ''));
    $('fileList').addEventListener('click', (e) => {
      const up = e.target.closest('[data-nav-up]');
      if (up) {
        const parts = (state.currentFilesPath || '').split('/').filter(Boolean);
        parts.pop();
        loadFiles(parts.join('/'));
        return;
      }
      const btn = e.target.closest('[data-file]');
      if (btn) previewFile(btn.dataset.file, btn.dataset.kind || 'file');
    });

    // Activity & Settings
    $('refreshActivityBtn').addEventListener('click', loadActivity);
    $('saveKeyBtn').addEventListener('click', () => {
      state.apiKey = $('apiKeyInput').value.trim();
      localStorage.setItem('friday_api_key', state.apiKey);
      toast('API key saved');
      refreshStatus().then(() => { loadHistory(); refreshTelemetry(); connectEvents(); });
    });
    $('clearKeyBtn').addEventListener('click', () => {
      state.apiKey = '';
      localStorage.removeItem('friday_api_key');
      $('apiKeyInput').value = '';
      toast('API key cleared');
      refreshStatus();
    });
    if ($('savePassBtn')) $('savePassBtn').addEventListener('click', savePasscode);
    if ($('ttsEngineSelect')) $('ttsEngineSelect').addEventListener('change', () => saveVoiceConfig({ engine: $('ttsEngineSelect').value }));
    if ($('ttsRateSelect')) $('ttsRateSelect').addEventListener('change', () => saveVoiceConfig({ rate: $('ttsRateSelect').value }));
    if ($('neuralVoiceGrid')) $('neuralVoiceGrid').addEventListener('click', (e) => {
      const prev = e.target.closest('[data-preview-voice]');
      if (prev) {
        speak(prev.dataset.sample || 'Hello Boss. Voice profile ready.', true, prev.dataset.previewVoice);
        return;
      }
      const sel = e.target.closest('[data-select-voice]');
      if (sel) saveVoiceConfig({ voice: sel.dataset.selectVoice });
    });
    $('testVoiceBtn').addEventListener('click', () => {
      const found = state.availableVoices.find(v => v.id === state.ttsVoice);
      speak(found?.sample || `Welcome back, ${state.status?.user || 'Boss'}. I am Friday.`, true);
    });
    $('voiceSelect').addEventListener('change', () => {
      localStorage.setItem('friday_voice_name', $('voiceSelect').value);
    });

    const replayAndGreet = () => {
      state.welcomeShown = false;
      if (state.lockEnabled) {
        lockHud();
      } else {
        hud().setBootLocked(false, () => {
          hud().dismissBoot();
          showWelcomeGreeting();
        });
        hud().replayBoot();
      }
    };
    $('replayBootBtn').addEventListener('click', replayAndGreet);
    if ($('replayBootBtn2')) $('replayBootBtn2').addEventListener('click', replayAndGreet);
    if ($('previewBurstBtn')) $('previewBurstBtn').addEventListener('click', () => hud().triggerTaskBurst('HUD Burst Test'));
  }

  async function init() {
    bindEvents();
    initVoice();
    $('apiKeyInput').value = state.apiKey;
    $('clock').textContent = fmtClock();
    setInterval(() => { $('clock').textContent = fmtClock(); }, 10000);

    try {
      const res = await fetch('/api/auth/status', { headers: headers() });
      const st = await res.json();
      state.lockEnabled = !!st.lock_enabled;
      state.locked = !!st.locked;
      if (state.locked) {
        hud().setBootLocked(true, () => {
          const hint = $('bootHint');
          const gate = $('unlockGate');
          if (hint) hint.hidden = true;
          if (gate) gate.hidden = false;
          setUnlockStatus('Speak your code word or type your passcode.');
          setTimeout(() => { try { $('unlockInput').focus(); } catch {} }, 60);
        });
      } else {
        hud().setBootLocked(false, () => {
          hud().dismissBoot();
          onEnterHUD();
        });
      }
    } catch {
      hud().setBootLocked(false, () => {
        hud().dismissBoot();
        onEnterHUD();
      });
    }

    setInterval(() => { if (!state.locked) { refreshStatus(); refreshTelemetry(); } }, 30000);
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();
