// FRIDAY — Holographic Personal AI HUD Logic
(() => {
  'use strict';

  const $ = (id) => document.getElementById(id);
  const hud = () => window.FridayHUD || { setState() {}, replayBoot() {}, triggerTaskBurst() {} };

  const state = {
    sessionId: localStorage.getItem('friday_session') || 'main',
    apiKey: localStorage.getItem('friday_api_key') || '',
    status: null,
    sending: false,
    voiceReply: localStorage.getItem('friday_voice_reply') === 'true',
    recognition: null,
    listening: false,
  };

  function headers() {
    const h = { 'Content-Type': 'application/json' };
    if (state.apiKey) h['X-Friday-Key'] = state.apiKey;
    return h;
  }

  async function api(path, opts = {}) {
    const res = await fetch(path, { ...opts, headers: { ...(opts.headers || {}), ...headers() } });
    const text = await res.text();
    let data;
    try { data = JSON.parse(text); } catch { data = { raw: text }; }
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
    automations: { title: 'AUTOMATED PROTOCOLS', sub: 'Schedule recurring briefings, checks, and reminders.' },
    files:       { title: 'WORKSPACE FILES',     sub: 'Browse files inside Friday’s sandboxed workspace directory.' },
    activity:    { title: 'TELEMETRY LOG',       sub: 'Real-time local log of actions executed by Friday.' },
    settings:    { title: 'SYSTEM CONFIG',       sub: 'Runtime diagnostics, uplink authentication, and voice controls.' },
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
    if (name === 'files') loadFiles();
    if (name === 'activity') loadActivity();
    if (name === 'settings') refreshStatus();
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
    wrap.innerHTML = `${assistantAvatarHTML()}<div class="msg-bubble"><div class="msg-name">${esc(state.status?.name || 'Friday')}</div><div class="msg-text"><span class="typing"><span></span><span></span><span></span></span></div></div>`;
    $('messages').appendChild(wrap);
    $('messages').scrollTop = $('messages').scrollHeight;
  }

  function removeTyping() {
    const el = $('typingMsg');
    if (el) el.remove();
  }

  async function loadHistory() {
    try {
      const data = await api(`/api/messages?session_id=${encodeURIComponent(state.sessionId)}&limit=200`);
      const msgs = data.messages || [];
      if (!msgs.length) return;
      $('messages').innerHTML = '';
      for (const m of msgs) {
        if (m.role !== 'user' && m.role !== 'assistant') continue;
        addMessage(m.role, m.content, m.created_at ? fmtTime(m.created_at) : '');
      }
    } catch { /* ignore */ }
  }

  function setGaugeBusy(busy) {
    const tag = $('gaugeSubTag');
    const lbl = $('gaugeLbl');
    if (busy) {
      if (tag) tag.textContent = 'PROCESSING';
      if (lbl) lbl.textContent = 'Thinking...';
    } else {
      if (tag) tag.textContent = 'STANDBY';
      if (lbl) lbl.textContent = 'Complete';
    }
  }

  async function sendMessage(text) {
    const msg = (text ?? $('promptInput').value).trim();
    if (!msg || state.sending) return;
    $('promptInput').value = '';
    autosizePrompt();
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
      if (state.voiceReply && window.speechSynthesis) {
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

  // Voice
  function initVoice() {
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (SR) {
      const rec = new SR();
      rec.lang = navigator.language || 'en-US';
      rec.interimResults = true;
      rec.continuous = false;
      rec.onstart = () => {
        state.listening = true;
        $('micBtn').classList.add('listening');
        $('micStatus').textContent = 'Listening...';
        hud().setState('listening');
      };
      rec.onend = () => {
        state.listening = false;
        $('micBtn').classList.remove('listening');
        $('micStatus').textContent = 'Mic ready';
        if (!state.sending) hud().setState('idle');
      };
      rec.onerror = (e) => {
        state.listening = false;
        $('micBtn').classList.remove('listening');
        $('micStatus').textContent = 'Mic: ' + (e.error || 'error');
        if (!state.sending) hud().setState('idle');
      };
      rec.onresult = (e) => {
        let final = '', interim = '';
        for (let i = 0; i < e.results.length; i++) {
          const t = e.results[i][0].transcript;
          if (e.results[i].isFinal) final += t;
          else interim += t;
        }
        $('promptInput').value = final || interim;
        autosizePrompt();
        if (final) sendMessage(final);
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
    function syncVoice(val) {
      state.voiceReply = val;
      localStorage.setItem('friday_voice_reply', String(val));
      v1.checked = val;
      v2.checked = val;
    }
    v1.addEventListener('change', () => syncVoice(v1.checked));
    v2.addEventListener('change', () => syncVoice(v2.checked));
    loadVoices();
    if (window.speechSynthesis) window.speechSynthesis.onvoiceschanged = loadVoices;
  }

  function toggleMic() {
    if (!state.recognition) return;
    if (state.listening) {
      try { state.recognition.stop(); } catch { /* ignore */ }
      return;
    }
    try { state.recognition.start(); } catch (e) { $('micStatus').textContent = 'Mic: ' + e.message; }
  }

  function loadVoices() {
    const sel = $('voiceSelect');
    if (!window.speechSynthesis) { sel.innerHTML = '<option>Not supported</option>'; return; }
    const voices = window.speechSynthesis.getVoices();
    const saved = localStorage.getItem('friday_voice_name') || '';
    sel.innerHTML = '<option value="">System default</option>';
    voices.forEach(v => {
      const opt = document.createElement('option');
      opt.value = v.name;
      opt.textContent = `${v.name} (${v.lang})`;
      if (v.name === saved) opt.selected = true;
      sel.appendChild(opt);
    });
  }

  function speak(text) {
    if (!state.voiceReply || !window.speechSynthesis) return;
    const t = (text || '')
      .replace(/```[\s\S]*?```/g, ' code omitted ')
      .replace(/`[^`]+`/g, ' ')
      .replace(/https?:\/\/\S+/g, ' link ')
      .replace(/[*#_>-]/g, ' ')
      .trim();
    if (!t) return;
    window.speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(t.slice(0, 800));
    const voiceName = localStorage.getItem('friday_voice_name') || '';
    const voices = window.speechSynthesis.getVoices();
    const v = voices.find(x => x.name === voiceName) || voices.find(x => /en/i.test(x.lang)) || voices[0];
    if (v) u.voice = v;
    u.onstart = () => hud().setState('speaking');
    u.onend = () => { if (!state.sending && !state.listening) hud().setState('idle'); };
    u.onerror = () => { if (!state.sending && !state.listening) hud().setState('idle'); };
    window.speechSynthesis.speak(u);
  }

  // Telemetry Gauge & Badges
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
    } catch { /* ignore when offline */ }
  }

  // Tasks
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
    } catch (e) {
      alert(e.message);
    } finally {
      $('addTaskBtn').disabled = false;
    }
  }

  async function toggleTask(id, currentStatus, title) {
    const next = currentStatus === 'done' ? 'open' : 'done';
    try {
      await api(`/api/tasks/${id}`, { method: 'PATCH', body: JSON.stringify({ status: next }) });
      await loadTasks();
      if (next === 'done') hud().triggerTaskBurst(title || `Task #${id}`);
    } catch (e) {
      alert(e.message);
    }
  }

  async function cancelTask(id) {
    try {
      await api(`/api/tasks/${id}`, { method: 'PATCH', body: JSON.stringify({ status: 'cancelled' }) });
      await loadTasks();
    } catch (e) {
      alert(e.message);
    }
  }

  // Automations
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
    } catch (e) {
      alert(e.message);
    } finally {
      $('createAutoBtn').disabled = false;
    }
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

  // Workspace Files (uses existing /api/command list_files / read_file)
  function fmtBytes(n) {
    if (!Number.isFinite(n)) return '';
    if (n < 1024) return `${n} B`;
    if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
    return `${(n / (1024 * 1024)).toFixed(1)} MB`;
  }

  async function loadFiles() {
    const el = $('fileList');
    try {
      const res = await api('/api/command', {
        method: 'POST',
        body: JSON.stringify({ tool: 'list_files', args: {} }),
      });
      const items = Array.isArray(res.data) ? res.data : [];
      if (!items.length) {
        el.innerHTML = '<div class="empty">Workspace is empty. Ask Friday to take a note or create a file.</div>';
        return;
      }
      el.innerHTML = items.map(item => {
        const icon = item.kind === 'dir' ? '▸' : '▤';
        const meta = item.kind === 'dir' ? 'dir' : fmtBytes(item.size);
        return `<button class="file-item" data-file="${esc(item.name)}" data-kind="${esc(item.kind)}"><span>${icon}</span><span style="flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis">${esc(item.name)}</span><span class="mono-dim">${esc(meta)}</span></button>`;
      }).join('');
    } catch (e) {
      el.innerHTML = `<div class="empty">Could not read workspace: ${esc(e.message)}</div>`;
    }
  }

  async function previewFile(path, kind = 'file') {
    $('previewFileName').textContent = path;
    document.querySelectorAll('.file-item').forEach(b => b.classList.toggle('active', b.dataset.file === path));
    if (kind === 'dir') {
      $('filePreview').textContent = `(Directory: ${path})\nNested folder browsing is coming in the next update.`;
      return;
    }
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

  // Activity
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

  // Status / Settings
  async function refreshStatus() {
    try {
      const s = await api('/api/status');
      state.status = s;
      setStatus('online', 'Online', `${s.provider} · ${s.model}`);
      const pill = $('providerPill');
      if (pill) pill.innerHTML = `<span class="pill-dot"></span><span>${esc(s.provider.toUpperCase())} / ${esc(s.model)}</span>`;
      if ($('heroGreeting')) $('heroGreeting').textContent = `Hello ${s.user || 'Boss'}!`;
      if ($('sName')) $('sName').textContent = s.name;
      if ($('sUser')) $('sUser').textContent = s.user || 'Boss';
      if ($('sProvider')) $('sProvider').textContent = s.provider;
      if ($('sModel')) $('sModel').textContent = s.model;
      if ($('sWorkspace')) $('sWorkspace').textContent = s.workspace;
      if ($('sNtfy')) $('sNtfy').textContent = s.ntfy_configured ? 'Configured' : 'Not configured';
      if ($('sysStateText')) $('sysStateText').textContent = 'ONLINE';
      if ($('ledSystem')) $('ledSystem').className = 'led green';
      if ($('sysLlmText')) $('sysLlmText').textContent = s.provider.toUpperCase();
      if ($('ledLlm')) $('ledLlm').className = 'led violet';
      if ($('sysNtfyText')) $('sysNtfyText').textContent = s.ntfy_configured ? 'ON' : 'OFF';
      if ($('ledNtfy')) $('ledNtfy').className = s.ntfy_configured ? 'led blue' : 'led off';
      if ($('globeModel')) $('globeModel').textContent = `model: ${s.model}`;
      if ($('globeTag')) $('globeTag').textContent = window.location.hostname || '127.0.0.1';
    } catch (e) {
      setStatus('error', 'Offline', e.message);
      if ($('sysStateText')) $('sysStateText').textContent = 'OFFLINE';
      if ($('ledSystem')) $('ledSystem').className = 'led off';
      if ($('providerPill')) $('providerPill').innerHTML = `<span class="pill-dot" style="background:var(--danger);box-shadow:none"></span><span>LLM: offline</span>`;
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

    // Clickable HUD core state preview pills
    document.querySelectorAll('[data-hud-mode]').forEach(btn => {
      btn.addEventListener('click', () => hud().setState(btn.dataset.hudMode));
    });

    $('sendBtn').addEventListener('click', () => sendMessage());
    $('promptInput').addEventListener('input', autosizePrompt);
    $('promptInput').addEventListener('keydown', (e) => {
      if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); sendMessage(); }
    });
    $('newSessionBtn').addEventListener('click', () => {
      state.sessionId = 'main-' + Math.random().toString(36).slice(2, 8);
      localStorage.setItem('friday_session', state.sessionId);
      $('messages').innerHTML = '';
      addMessage('assistant', 'New neural link session initialized. How can I assist?', fmtTime(Date.now() / 1000));
      toast('New session');
    });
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

    $('createAutoBtn').addEventListener('click', createAutomation);
    $('autoTrigger').addEventListener('change', () => {
      $('autoScheduleLabel').textContent = $('autoTrigger').value === 'once' ? 'Date & time (YYYY-MM-DD HH:MM)' : 'Interval (minutes)';
      $('autoSchedule').placeholder = $('autoTrigger').value === 'once' ? '2026-12-28 09:00' : '60';
    });
    $('autoList').addEventListener('click', (e) => {
      const btn = e.target.closest('[data-auto-action]');
      if (!btn) return;
      const id = Number(btn.dataset.id);
      if (btn.dataset.autoAction === 'toggle') toggleAutomation(id, btn.dataset.enabled === '1');
      if (btn.dataset.autoAction === 'delete') deleteAutomation(id);
    });

    $('refreshFilesBtn').addEventListener('click', loadFiles);
    $('fileList').addEventListener('click', (e) => {
      const btn = e.target.closest('[data-file]');
      if (btn) previewFile(btn.dataset.file, btn.dataset.kind || 'file');
    });

    $('refreshActivityBtn').addEventListener('click', loadActivity);
    $('saveKeyBtn').addEventListener('click', () => {
      state.apiKey = $('apiKeyInput').value.trim();
      localStorage.setItem('friday_api_key', state.apiKey);
      toast('API key saved');
      refreshStatus().then(() => { loadHistory(); refreshTelemetry(); });
    });
    $('clearKeyBtn').addEventListener('click', () => {
      state.apiKey = '';
      localStorage.removeItem('friday_api_key');
      $('apiKeyInput').value = '';
      toast('API key cleared');
      refreshStatus();
    });
    $('testVoiceBtn').addEventListener('click', () => {
      const prev = state.voiceReply;
      state.voiceReply = true;
      speak(`Systems online. Hello ${state.status?.user || 'Boss'}. I am Friday.`);
      state.voiceReply = prev;
    });
    $('voiceSelect').addEventListener('change', () => {
      localStorage.setItem('friday_voice_name', $('voiceSelect').value);
    });
    $('replayBootBtn').addEventListener('click', () => hud().replayBoot());
    if ($('replayBootBtn2')) $('replayBootBtn2').addEventListener('click', () => hud().replayBoot());
    if ($('previewBurstBtn')) $('previewBurstBtn').addEventListener('click', () => hud().triggerTaskBurst('HUD Burst Test'));
  }

  async function init() {
    bindEvents();
    initVoice();
    $('apiKeyInput').value = state.apiKey;
    $('clock').textContent = fmtClock();
    setInterval(() => { $('clock').textContent = fmtClock(); }, 10000);
    await refreshStatus();
    await Promise.all([loadHistory(), refreshTelemetry()]);
    setInterval(() => { refreshStatus(); refreshTelemetry(); }, 30000);
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();
