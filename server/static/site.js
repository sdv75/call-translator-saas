'use strict';
(() => {
  const base = document.documentElement.dataset.base || '';
  const locale = {uk: 'uk-UA', ru: 'ru-RU', en: 'en-US'}[document.documentElement.lang];
  const el = id => document.getElementById(id);
  const copy = JSON.parse(el('site-messages').content.textContent);
  const t = (key, values = {}) => copy[key].replace(/\{(\w+)\}/g, (_, name) => values[name]);
  const status = el('account-status');
  let csrf = '', codeExpiryTimer;
  const buyStatus = el('buy-status') || el('pricing-status');
  document.querySelectorAll('.buy-package').forEach(button => button.addEventListener('click', async () => {
    const buttons = [...document.querySelectorAll('.buy-package')];
    buttons.forEach(item => { item.disabled = true; });
    if (buyStatus) buyStatus.textContent = '';
    try {
      if (!csrf) {
        const acc = await fetch(base + '/api/account', {credentials: 'same-origin'});
        if (acc.status === 401) { location.assign(base + '/auth/google'); return; }
        if (!acc.ok) throw new Error(t('request_error'));
        csrf = (await acc.json()).csrf_token;
      }
      const response = await fetch(base + '/api/payments/checkout', {
        method: 'POST', credentials: 'same-origin',
        headers: {'Content-Type': 'application/json', 'X-CSRF-Token': csrf},
        body: JSON.stringify({package: button.dataset.package}),
      });
      if (response.status === 401) { location.assign(base + '/auth/google'); return; }
      if (response.status === 503) throw new Error(t('sales_closed'));
      if (!response.ok) throw new Error(t('request_error'));
      const data = await response.json();
      location.assign(data.checkout_url);
    } catch (error) {
      if (buyStatus) buyStatus.textContent = error.message;
      buttons.forEach(item => { item.disabled = false; });
    }
  }));
  if (!status) return;
  const duration = ms => {
    if (ms == null) return t('not_recorded');
    const seconds = Math.floor(ms / 1000);
    return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`;
  };
  const money = (minor, currency) => minor == null || !currency ? t('not_recorded') :
    new Intl.NumberFormat(locale, {style: 'currency', currency}).format(minor / 100);
  const moneyTotals = items => items.length ? items.map(item => money(item.amount_minor, item.currency)).join(' · ') : '—';
  const date = (timestamp, timeOnly = false) => timestamp == null ? t('not_recorded') :
    new Date(timestamp).toLocaleString(locale, timeOnly ? {hour: '2-digit', minute: '2-digit'} :
      {day: '2-digit', month: '2-digit', year: 'numeric'});
  const cell = (row, value, className) => {
    const td = document.createElement('td'); td.textContent = value;
    if (className) td.className = className;
    row.append(td); return td;
  };
  async function api(path, method = 'GET') {
    const response = await fetch(base + path, {method, credentials: 'same-origin',
      headers: method === 'GET' ? {} : {'X-CSRF-Token': csrf}});
    if (response.status === 401) throw new Error(t('auth_error'));
    if (!response.ok) throw new Error(t('request_error'));
    return response.json();
  }

  // Each table has independent pagination. Generations prevent older responses
  // from replacing another selected user's details.
  function pagedTable(id, read, renderRow, emptyKey) {
    let page = 1, retryPage = 1, generation = 0;
    const previous = el(id + '-prev'), next = el(id + '-next'), state = el(id + '-status'), retry = el(id + '-retry');
    function clear() {
      generation++; page = retryPage = 1;
      el(id).replaceChildren(); el(id + '-page').textContent = '';
      previous.disabled = next.disabled = true; retry.hidden = true;
      state.hidden = false; state.textContent = t('loading');
    }
    async function load(target = 1) {
      const current = ++generation;
      previous.disabled = next.disabled = true; retry.hidden = true;
      state.hidden = false; state.textContent = t('loading');
      try {
        const data = await read(target);
        if (current !== generation) return;
        page = data.page;
        const rows = data.rows;
        el(id).replaceChildren(...rows.map(renderRow));
        state.hidden = rows.length > 0; state.textContent = t(emptyKey);
        const pages = Math.max(1, Math.ceil(data.total / data.page_size));
        el(id + '-page').textContent = t('page_label', {page, pages, total: data.total});
        previous.disabled = page <= 1; next.disabled = page >= pages;
      } catch (error) {
        if (current !== generation) return;
        state.hidden = false; state.textContent = error.message;
        retryPage = target; retry.hidden = false;
      }
    }
    previous.addEventListener('click', () => load(Math.max(1, page - 1)));
    next.addEventListener('click', () => load(page + 1));
    retry.addEventListener('click', () => load(retryPage));
    return {load, clear};
  }

  function historyTable(id, path, isOwner = false) {
    const isCalls = id.endsWith('calls');
    return pagedTable(id, async page => {
      const url = typeof path === 'function' ? path() : path;
      const data = await api(`${url}?page=${page}`);
      return {...data, rows: data[isCalls ? 'calls' : 'topups']};
    }, item => {
      const row = document.createElement('tr');
      if (isOwner) cell(row, item.email || item.account_id, 'client-cell');
      if (isCalls) {
        cell(row, date(item.started_at));
        const time = cell(row, date(item.started_at, true));
        if (item.state === 'active') { const label = document.createElement('small'); label.textContent = t('in_progress'); time.append(label); }
        cell(row, duration(item.duration_ms)); cell(row, duration(item.speech_ms));
        cell(row, money(item.charged_minor, item.currency));
      } else {
        cell(row, date(item.created_at == null ? null : item.created_at * 1000));
        cell(row, t(item.kind + '_kind')); cell(row, duration(item.credited_ms));
        cell(row, money(item.amount_minor, item.currency));
        const badge = document.createElement('span'); badge.className = 'status-pill ' + item.status;
        badge.textContent = t(item.status === 'paid' && item.kind !== 'payment' ? 'credited_status' : item.status);
        cell(row, '').append(badge);
      }
      return row;
    }, isCalls ? 'empty_calls' : 'empty_topups');
  }

  const tabs = [...document.querySelectorAll('[role="tab"]')];
  function selectTab(tab, focus = false) {
    for (const button of tabs) {
      const active = button === tab;
      button.setAttribute('aria-selected', String(active)); button.tabIndex = active ? 0 : -1;
      el(button.getAttribute('aria-controls')).hidden = !active;
    }
    if (focus) tab.focus();
  }
  for (const tab of tabs) {
    tab.addEventListener('click', () => selectTab(tab));
    tab.addEventListener('keydown', event => {
      const visible = tabs.filter(button => !button.hidden);
      let index = visible.indexOf(tab);
      if (event.key === 'ArrowRight') index = (index + 1) % visible.length;
      else if (event.key === 'ArrowLeft') index = (index - 1 + visible.length) % visible.length;
      else if (event.key === 'Home') index = 0;
      else if (event.key === 'End') index = visible.length - 1;
      else return;
      event.preventDefault(); selectTab(visible[index], true);
    });
  }

  async function loadDevices() {
    const data = await api('/api/devices'); const list = el('devices'); list.replaceChildren();
    if (!data.devices.length) { list.textContent = t('no_devices'); return; }
    for (const device of data.devices) {
      const row = document.createElement('li'), label = document.createElement('span'), button = document.createElement('button');
      label.textContent = t(device.label ? 'device_named_label' : 'device_label', {name: device.label, id: device.id.slice(0, 8), date: date(device.expires_at * 1000)});
      button.className = 'secondary'; button.textContent = t('disconnect');
      button.addEventListener('click', async () => {
        button.disabled = true;
        try { await api('/api/devices/' + encodeURIComponent(device.id), 'DELETE'); await loadDevices(); }
        catch (error) { status.textContent = error.message; button.disabled = false; }
      });
      row.append(label, button); list.append(row);
    }
  }

  function setupOwner() {
    el('owner-link').hidden = false;
    let selectedUser = '', selection = 0;
    const userCalls = historyTable('user-calls', () => '/api/owner/users/' + encodeURIComponent(selectedUser) + '/calls');
    const userTopups = historyTable('user-topups', () => '/api/owner/users/' + encodeURIComponent(selectedUser) + '/topups');
    async function openUser(id) {
      selectedUser = id; const current = ++selection;
      userCalls.clear(); userTopups.clear();
      el('owner-users-list').hidden = true; el('owner-user-detail').hidden = false;
      el('owner-user-title').textContent = t('user_details'); el('owner-user-status').textContent = t('loading');
      for (const field of ['balance', 'calls-count', 'duration', 'speech', 'spent', 'paid']) el('user-' + field).textContent = '—';
      el('user-unknown').textContent = '';
      try {
        const data = await api('/api/owner/users/' + encodeURIComponent(id));
        if (current !== selection) return;
        el('owner-user-title').textContent = data.email || data.account_id;
        el('owner-user-status').textContent = '';
        el('user-balance').textContent = duration(data.balance_ms);
        el('user-calls-count').textContent = data.calls;
        el('user-duration').textContent = duration(data.duration_ms);
        el('user-speech').textContent = duration(data.speech_ms);
        el('user-spent').textContent = moneyTotals(data.spent);
        el('user-paid').textContent = moneyTotals(data.paid);
        el('user-unknown').textContent = [data.unknown_amounts ? t('totals_unknown', {count: data.unknown_amounts}) : '',
          data.unknown_durations ? t('durations_unknown', {count: data.unknown_durations}) : ''].filter(Boolean).join(' · ');
        el('owner-user-title').focus({preventScroll: true});
        await Promise.all([userCalls.load(), userTopups.load()]);
      } catch (error) { if (current === selection) el('owner-user-status').textContent = error.message; }
    }
    el('owner-user-back').addEventListener('click', () => {
      selection++; userCalls.clear(); userTopups.clear();
      el('owner-user-detail').hidden = true; el('owner-users-list').hidden = false;
    });
    const users = pagedTable('owner-users', async page => {
      const data = await api('/api/owner/users?page=' + page); return {...data, rows: data.users};
    }, item => {
      const row = document.createElement('tr');
      const button = document.createElement('button'); button.className = 'user-name'; button.textContent = item.email || item.account_id;
      button.addEventListener('click', () => openUser(item.account_id)); cell(row, '', 'client-cell').append(button);
      cell(row, duration(item.balance_ms)); cell(row, item.calls); cell(row, duration(item.duration_ms));
      cell(row, duration(item.speech_ms)); cell(row, item.topups_count); const spent = cell(row, moneyTotals(item.spent));
      if (item.unknown_amounts) { const note = document.createElement('small'); note.textContent = t('totals_unknown', {count: item.unknown_amounts}); spent.append(note); }
      return row;
    }, 'empty_users');
    return [users.load(), historyTable('owner-calls', '/api/owner/calls', true).load(),
      historyTable('owner-topups', '/api/owner/topups', true).load(),
      api('/api/owner/summary').then(summary => {
        el('owner-clients').textContent = summary.clients; el('owner-count').textContent = summary.calls;
        el('owner-speech').textContent = duration(summary.speech_ms); el('owner-active').textContent = summary.active_calls;
      })];
  }

  el('pair-device').addEventListener('click', async () => {
    const button = el('pair-device'); button.disabled = true;
    try {
      const data = await api('/api/devices/pair', 'POST'); clearTimeout(codeExpiryTimer);
      el('pair-code').textContent = data.code; el('pair-code').hidden = false; el('copy-code').hidden = false;
      status.textContent = t('code_notice');
      codeExpiryTimer = setTimeout(() => { el('pair-code').textContent = ''; el('pair-code').hidden = true; el('copy-code').hidden = true; }, data.expires_in * 1000);
    } catch (error) { status.textContent = error.message; }
    finally { button.disabled = false; }
  });
  el('copy-code').addEventListener('click', async () => {
    try { await navigator.clipboard.writeText(el('pair-code').textContent); status.textContent = t('copied'); }
    catch { status.textContent = t('copy_manually'); }
  });
  el('logout').addEventListener('click', async () => {
    try { await api('/auth/logout', 'POST'); location.assign(base + '/account?lang=' + document.documentElement.lang); }
    catch (error) { status.textContent = error.message; }
  });
  (async () => {
    try {
      const health = await api('/health');
      if (!health.google_login_configured) { status.textContent = t('google_unconfigured'); return; }
      const response = await fetch(base + '/api/account', {credentials: 'same-origin'});
      if (response.status === 401) { status.textContent = ''; el('signed-out').hidden = false; return; }
      if (!response.ok) throw new Error(t('account_unavailable'));
      const data = await response.json(); csrf = data.csrf_token;
      el('installer-download').hidden = !health.installer_available;
      el('installer-status').textContent = t(health.installer_available ? 'installer_ready' : 'installer_unavailable');
      if (el('buy-packages')) el('buy-packages').hidden = !health.sales_enabled;
      el('balance').textContent = duration(data.balance_ms); el('account-email').textContent = data.email || t('google_connected');
      el('active-call').textContent = t(data.active_call ? 'has_active' : 'no_active');
      el('signed-in').hidden = false; status.textContent = '';
      const tasks = [loadDevices(), historyTable('calls', '/api/calls').load(), historyTable('topups', '/api/topups').load()];
      if (data.is_owner) tasks.push(...setupOwner());
      await Promise.all(tasks);
    } catch (error) { status.textContent = error.message; }
  })();
})();
