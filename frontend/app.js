'use strict';

const $ = selector => document.querySelector(selector);
const tabs = ['catalog', 'history', 'admin', 'inventory', 'stats'];
const state = {user: null, tab: '', page: 1, version: 0, window: null, filters: {}, inventoryRows: []};
const dialog = $('#item-dialog');
const dialogBody = $('#dialog-body');
const statuses = ['RESERVED', 'BORROWED', 'RETURNED', 'CANCELLED'];
let dialogBusy = false;

const shanghai = new Intl.DateTimeFormat('en-GB', {
  timeZone: 'Asia/Shanghai', year: 'numeric', month: 'short', day: '2-digit',
  hour: '2-digit', minute: '2-digit', hourCycle: 'h23'
});
const displayTime = value => value ? shanghai.format(new Date(value)) : '—';
const localInput = ms => new Date(ms + 8 * 3600000).toISOString().slice(0, 16);
const isoTime = input => new Date(input + '+08:00').toISOString();
const query = values => new URLSearchParams(values).toString();
const titleCase = value => value[0] + value.slice(1).toLowerCase();
const html = value => String(value ?? '').replace(/[&<>"']/g, char =>
  ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'})[char]);
const badge = value => `<span class="badge ${html(value.toLowerCase())}">${html(titleCase(value))}</span>`;
const button = (action, id, label) =>
  `<button class="secondary small" type="button" data-${action}="${Number(id)}">${html(label)}</button>`;
const empty = message => `<p class="empty">${html(message)}</p>`;
const option = (value, label) => `<option value="${html(value)}">${html(label)}</option>`;

function notice(message = '', error = false) {
  const element = $('#notice');
  element.textContent = message;
  element.classList.toggle('error', error);
  element.hidden = !message;
}

function reset() {
  state.version++;
  Object.assign(state, {user: null, tab: '', window: null, filters: {}, inventoryRows: []});
  sessionStorage.removeItem('campus-equipment-token');
  dialog.close();
  $('#workspace').hidden = $('#profile').hidden = $('#workspace-loading').hidden = true;
  $('#login').hidden = false;
  $('#password').value = '';
  $('#catalog-location').value = '';
  $('#inventory-view').value = 'units';
  $('#history-status').value = $('#desk-status').value = '';
  for (const id of ['units', 'history-rows', 'admin-rows', 'inventory-rows', 'stats-results', 'identity']) {
    $('#' + id).replaceChildren();
  }
}

async function api(path, method = 'GET', body) {
  const headers = {};
  const token = sessionStorage.getItem('campus-equipment-token');
  if (token) headers.Authorization = 'Bearer ' + token;
  if (body) headers['Content-Type'] = 'application/json';

  const response = await fetch(path, {method, headers, body: body ? JSON.stringify(body) : undefined});
  const data = response.headers.get('content-type')?.includes('application/json') ? await response.json() : null;
  if (response.ok) return data;

  let message = (data?.code ? data.code + ' · ' : '') + (data?.message || response.statusText);
  if (response.status === 401 && token && token === sessionStorage.getItem('campus-equipment-token')) {
    reset();
    message = 'Your session expired. Sign in again.';
    $('#email').focus();
  }
  throw Object.assign(new Error(message), {status: response.status, code: data?.code, fields: data?.errors});
}

async function allItems(path) {
  const pageSize = 100;
  const first = await api(`${path}?page_size=${pageSize}`);
  const items = [...first.items];
  for (let page = 2; page <= Math.ceil(first.total / pageSize); page++) {
    items.push(...(await api(`${path}?page_size=${pageSize}&page=${page}`)).items);
  }
  return items;
}

function table(labels, rows) {
  return `<div class="table-wrap" tabindex="0"><table><thead><tr>${labels.map(label =>
    `<th scope="col">${html(label)}</th>`).join('')}</tr></thead><tbody>${rows.map(cells =>
    `<tr>${cells.map(cell => `<td>${cell}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;
}

function pager(id, response) {
  const pages = Math.max(1, Math.ceil(response.total / response.page_size));
  $('#' + id + '-pager').innerHTML = pages < 2 ? '' :
    (response.page > 1 ? button('page', response.page - 1, 'Previous') : '') +
    `<span>Page ${response.page} of ${pages}</span>` +
    (response.page < pages ? button('page', response.page + 1, 'Next') : '');
}

function defaultTimes() {
  const start = Math.ceil((Date.now() + 5 * 60000) / 60000) * 60000;
  $('#start-at').value = localInput(start);
  $('#end-at').value = localInput(start + 3600000);
  const year = localInput(Date.now()).slice(0, 4);
  $('#stats-from').value = year + '-01-01';
  $('#stats-to').value = year + '-12-31';
}

async function activate() {
  const user = await api('/auth/me');
  state.user = user;
  const admin = user.role === 'ADMIN';
  $('#identity').textContent = user.name + ' · ' + (admin ? 'Administrator' : 'Student');
  $('#workspace').hidden = $('#profile').hidden = false;
  $('#login').hidden = true;
  $('#history-tab').hidden = admin;
  $('#admin-tab').hidden = $('#inventory-tab').hidden = $('#stats-tab').hidden = !admin;
  defaultTimes();
  await switchTab(admin ? 'admin' : 'catalog');
}

async function switchTab(name) {
  state.tab = name;
  state.page = 1;
  notice();
  for (const tab of tabs) {
    $('#' + tab).hidden = tab !== name;
    const control = $('#' + tab + '-tab');
    if (tab === name) control.setAttribute('aria-current', 'page');
    else control.removeAttribute('aria-current');
  }
  await refresh({loadTypes: name === 'catalog'});
}

async function refresh({loadTypes = false} = {}) {
  const version = ++state.version;
  const {tab, page} = state;
  $('#workspace-loading').hidden = false;
  try {
    if (tab === 'stats') return await showStats(version);
    const params = {page, page_size: 12};
    let path = {catalog: '/units', history: '/reservations/me', admin: '/admin/reservations'}[tab];
    const typesView = $('#inventory-view').value === 'types';
    if (tab === 'inventory') {
      path = typesView ? '/equipment-types' : '/units';
      $('#add-inventory').textContent = typesView ? 'Add equipment type' : 'Add physical unit';
    }
    if (tab === 'catalog') Object.assign(params, state.filters, state.window);
    if (tab === 'admin' && $('#desk-status').value) params.status = $('#desk-status').value;
    if (tab === 'history' && $('#history-status').value) params.status = $('#history-status').value;

    const [rows, types] = await Promise.all([
      api(path + '?' + query(params)),
      loadTypes ? allItems('/equipment-types') : null
    ]);
    if (version !== state.version) return;
    if (types) {
      $('#catalog-type').innerHTML = option('', 'All types') + typeOptions(types);
      $('#catalog-type').value = state.filters.type_id || '';
    }
    if (!rows.items.length && page > 1) {
      state.page = Math.max(1, Math.ceil(rows.total / rows.page_size));
      return await refresh();
    }
    if (tab === 'catalog') renderCatalog(rows);
    else if (tab === 'inventory') renderInventory(rows, typesView);
    else renderRecords(tab, rows);
    pager(tab, rows);
  } catch (error) {
    if (version === state.version || error.status === 401) throw error;
  } finally {
    if (version === state.version) $('#workspace-loading').hidden = true;
  }
}

function typeOptions(types) {
  return types.map(type => option(type.type_id, `${type.name} · ${type.model}`)).join('');
}

function renderCatalog(page) {
  $('#catalog-title').textContent = state.window ? 'Available in this window' : 'Inventory';
  $('#catalog-count').textContent = page.total + ' physical unit' + (page.total === 1 ? '' : 's');
  $('#units').innerHTML = page.items.map(unit => {
    const book = state.user.role === 'STUDENT' && state.window
      ? button('book', unit.unit_id, 'Reserve') : '';
    return `<article class="unit-card"><p class="asset">${html(unit.asset_code)}</p>
      <h3>${html(unit.type_name)}</h3><p class="unit-meta">${html(unit.model)} · ${html(unit.location)}</p>
      <div class="unit-foot">${badge(unit.status)}<div class="actions">
      ${button('detail', unit.unit_id, 'Details')}${book}</div></div>
      ${unit.has_unreturned_loan ? '<small class="stack">Open loan on this unit</small>' : ''}</article>`;
  }).join('') || empty('No units match these filters.');
}

function renderRecords(tab, page) {
  const admin = tab === 'admin';
  const labels = ['Reservation', 'Equipment', ...(admin ? ['Borrower'] : []), 'Shanghai time', 'Status', 'Action'];
  const rows = page.items.map(row => {
    const now = Date.now();
    const id = row.reservation_id;
    let action = '—';
    let timing = '';
    if (row.status === 'RESERVED') {
      if (new Date(row.end_at).getTime() <= now) timing = 'Pickup window ended';
      else if (!admin) action = button('cancel', id, 'Cancel');
      else if (new Date(row.start_at).getTime() <= now) action = button('checkout', id, 'Check out');
      else timing = 'Awaiting start';
    }
    if (admin && row.status === 'BORROWED') action = button('return', id, 'Return');

    const status = badge(row.status) + (row.is_overdue ? '<span class="stack">Overdue</span>' : '') +
      (timing ? `<span class="stack">${timing}</span>` : '');
    const loan = row.loan;
    const actual = loan ? `<small class="stack">Picked up ${html(displayTime(loan.picked_up_at))}</small>` +
      (loan.returned_at ? `<small class="stack">Returned ${html(displayTime(loan.returned_at))}</small>` : '') : '';
    return [`#${Number(id)}`, `${html(row.asset_code)}<small class="stack">${html(row.type_name)}</small>`,
      ...(admin ? [html(row.borrower_name)] : []),
      `${html(displayTime(row.start_at))}<small class="stack">to ${html(displayTime(row.end_at))}</small>${actual}`,
      status, action];
  });
  $('#' + tab + '-rows').innerHTML = rows.length ? table(labels, rows) : empty('No reservations found.');
}

function renderInventory(page, typesView) {
  state.inventoryRows = page.items;
  const labels = typesView ? ['Type', 'Model', 'Category', 'Actions'] : ['Asset', 'Type', 'Location', 'Status', 'Actions'];
  const rows = page.items.map(item => {
    if (typesView) return [html(item.name), html(item.model), html(item.category_name),
      button('edit-type', item.type_id, 'Edit type')];
    const id = item.unit_id;
    const maintenance = item.status === 'MAINTENANCE'
      ? button('finish-maintenance', id, 'End maintenance') : '';
    const active = item.status === 'ACTIVE'
      ? button('start-maintenance', id, 'Start maintenance') + button('retire', id, 'Retire') : '';
    return [html(item.asset_code), html(item.type_name), html(item.location), badge(item.status),
      `<div class="actions">${button('edit-unit', id, 'Edit unit')}${maintenance}${active}</div>`];
  });
  $('#inventory-rows').innerHTML = rows.length ? table(labels, rows) : empty('No equipment records found.');
}

async function showStats(version) {
  const from = $('#stats-from').value;
  const through = $('#stats-to').value;
  if (!from || !through || from > through) throw new Error('Select a valid reporting date range.');
  const after = new Date(new Date(through + 'T00:00:00+08:00').getTime() + 86400000).toISOString();
  const range = query({from_ts: isoTime(from + 'T00:00'), to_ts: after});
  const [monthly, popular, late] = await Promise.all([
    api('/admin/stats/monthly?' + range), api('/admin/stats/popular?' + range + '&top_n=5'), api('/admin/overdue')
  ]);
  if (version !== state.version) return;

  function panel(title, headers, rows) {
    return `<article class="stats-panel"><h2>${html(title)}</h2>` +
      (rows.length ? table(headers, rows) : empty('No matching records.')) + '</article>';
  }
  $('#stats-results').innerHTML = '<div class="stats-grid">' +
    panel('Monthly reservations', ['Month', 'Reservations'], monthly.items.map(m => [html(m.month), html(m.reservation_count)])) +
    panel('Popular equipment', ['Equipment type', 'Pickups'], popular.items.map(t => [html(t.type_name), html(t.loan_count)])) +
    '</div>' + panel('Currently overdue · ' + late.total, ['Equipment', 'Borrower', 'Due in Shanghai', 'Hours late'],
      late.items.map(r => [html(r.asset_code), html(r.borrower_name), html(displayTime(r.end_at)), html(r.overdue_hours)]));
}

function clearFieldErrors(form) {
  form.querySelectorAll('[aria-invalid]').forEach(field => {
    field.removeAttribute('aria-invalid');
    field.removeAttribute('aria-describedby');
  });
  form.querySelectorAll('.field-error').forEach(error => error.remove());
}

function markField(form, field, message) {
  if (!form || !field || field.getAttribute('aria-invalid') === 'true') return;
  const error = document.createElement('span');
  error.className = 'field-error';
  error.id = `${form.id}-${field.name}-error`;
  error.textContent = message;
  field.setAttribute('aria-invalid', 'true');
  field.setAttribute('aria-describedby', error.id);
  field.after(error);
}

async function run(work, {control, form, inDialog = false} = {}) {
  if (control?.disabled || (inDialog && dialogBusy)) return;
  if (form) clearFieldErrors(form);
  if (control) control.disabled = true;
  if (inDialog) {
    dialogBusy = true;
    $('#dialog-close').disabled = true;
    showDialogError('');
  }
  try {
    await work();
  } catch (error) {
    for (const item of error.fields || []) {
      const field = form?.elements.namedItem(item.loc.at(-1));
      markField(form, field, item.message);
    }
    if (inDialog && dialog.open) showDialogError(error.message || 'The request failed.');
    else notice(error.message || 'The request failed.', true);
  } finally {
    if (control) control.disabled = false;
    if (inDialog) {
      dialogBusy = false;
      $('#dialog-close').disabled = false;
    }
  }
}

function readWindow() {
  const form = $('#time-window');
  if (!form.reportValidity()) return null;
  const span = {start_at: isoTime($('#start-at').value), end_at: isoTime($('#end-at').value)};
  if (span.start_at >= span.end_at) {
    const field = $('#end-at');
    const message = 'End time must be after start time.';
    markField(form, field, message);
    field.focus();
    throw new Error(message);
  }
  return span;
}

function openDialog(title, content) {
  $('#dialog-title').textContent = title;
  dialogBody.innerHTML = content;
  showDialogError('');
  if (!dialog.open) dialog.showModal();
}

function showDialogError(message) {
  $('#dialog-error').textContent = message;
  $('#dialog-error').hidden = !message;
}

async function showUnitDetail(id, span) {
  const [unit, availability] = await Promise.all([
    api(`/units/${id}`), api(`/units/${id}/availability?${query(span)}`)
  ]);
  const canBook = state.user.role === 'STUDENT' && availability.available && Date.parse(span.start_at) > Date.now();
  const occupied = availability.occupied.map(slot =>
    [html(displayTime(slot.start_at)), html(displayTime(slot.end_at)), badge(slot.status)]);
  const reasons = {
    UNIT_UNAVAILABLE: 'This unit is not accepting reservations.',
    SLOT_CONFLICT: 'An existing reservation overlaps the selected time.'
  };
  const result = availability.available ? 'Available in this window.' :
    (reasons[availability.reason_code] || 'Unavailable in this window.');
  openDialog(unit.asset_code, `<p><strong>${html(unit.type_name)}</strong> · ${html(unit.model)} · ${html(unit.location)}</p>
    <p class="quiet">Category · ${html(unit.category_name)}</p>
    <p>${badge(unit.status)} ${html(result)}</p>
    ${availability.has_unreturned_loan ? '<p class="quiet">This unit has an open loan. Staff must process its return before the next pickup.</p>' : ''}
    <p class="quiet">${html(displayTime(span.start_at))} – ${html(displayTime(span.end_at))} · Shanghai time</p>
    <h3>Occupied times</h3>
    ${occupied.length ? table(['Starts', 'Ends', 'Status'], occupied) : empty('No occupied times overlap this window.')}
    ${canBook ? '<button type="button" id="reserve-detail" class="primary">Reserve this unit</button>' : ''}`);

  $('#reserve-detail')?.addEventListener('click', event => {
    run(() => bookUnit(id, span, true), {control: event.currentTarget, inDialog: true});
  });
}

async function bookUnit(id, span, fromDetail) {
  if (Date.parse(span.start_at) <= Date.now()) throw new Error('Choose a start time in the future.');
  let result;
  try {
    result = await api('/reservations', 'POST', {unit_id: id, ...span});
  } catch (error) {
    if (error.status === 409) {
      const updates = state.tab === 'catalog' ? [refresh()] : [];
      if (fromDetail && dialog.open) updates.push(showUnitDetail(id, span));
      await Promise.allSettled(updates);
    }
    throw error;
  }
  if (fromDetail) dialog.close();
  if (!state.user) return;
  $('#history-status').value = '';
  notice(`Reservation #${result.reservation_id} confirmed · ${titleCase(result.status)} · ${displayTime(result.start_at)} – ${displayTime(result.end_at)}.`);
  try {
    if (state.tab === 'catalog') {
      const confirmation = $('#notice').textContent;
      await switchTab('history');
      notice(confirmation);
    } else if (state.tab === 'history') await refresh();
  } catch (error) {
    throw new Error(`Reservation #${result.reservation_id} was saved. ${error.message}`);
  }
}

function dialogForm(title, fields, label, save) {
  openDialog(title, `<form id="item-form">${fields}
    <button class="primary" type="submit">${html(label)}</button></form>`);
  const form = $('#item-form');
  form.addEventListener('submit', event => {
    event.preventDefault();
    run(async () => {
      const message = await save(Object.fromEntries(new FormData(form)));
      dialog.close();
      notice(message);
      try {
        await refresh();
      } catch (error) {
        throw new Error(`${message} ${error.message}`);
      }
    }, {control: event.submitter, form, inDialog: true});
  });
}

async function editType(item) {
  const categories = await allItems('/admin/equipment-categories');
  if (!categories.length) throw new Error('Add an equipment category in the database before creating a type.');
  const choices = option('', 'Select a category') + categories.map(category => option(category.category_id, category.name)).join('');
  dialogForm(item ? 'Edit equipment type' : 'Add equipment type', `
    <label>Category<select name="category_id" required>${choices}</select></label>
    <label>Type name<input name="name" value="${html(item?.name)}" required maxlength="120"></label>
    <label>Model<input name="model" value="${html(item?.model)}" required maxlength="120"></label>
    <label>Description<textarea name="description" rows="3" maxlength="10000">${html(item?.description)}</textarea></label>`,
  'Save type', async values => {
    await api(item ? `/admin/equipment-types/${item.type_id}` : '/admin/equipment-types', item ? 'PATCH' : 'POST', {
      category_id: Number(values.category_id), name: values.name.trim(), model: values.model.trim(),
      description: values.description.trim() || null
    });
    return item ? 'Equipment type updated.' : 'Equipment type added.';
  });
  if (item) $('#item-form').elements.category_id.value = item.category_id;
}

async function editUnit(item) {
  const types = await allItems('/equipment-types');
  if (!types.length) throw new Error('Add an equipment type before registering a physical unit.');
  dialogForm(item ? 'Edit physical unit' : 'Add physical unit', `
    <label>Equipment type<select name="type_id" required>${option('', 'Select a type')}${typeOptions(types)}</select></label>
    <label>Asset code<input name="asset_code" value="${html(item?.asset_code)}" required maxlength="64"></label>
    <label>Location<input name="location" value="${html(item?.location)}" required maxlength="120"></label>`,
  'Save unit', async values => {
    await api(item ? `/admin/units/${item.unit_id}` : '/admin/units', item ? 'PATCH' : 'POST', {
      type_id: Number(values.type_id), asset_code: values.asset_code.trim(), location: values.location.trim()
    });
    return item ? 'Physical unit updated.' : 'Physical unit added.';
  });
  if (item) $('#item-form').elements.type_id.value = item.type_id;
}

function startMaintenance(unit) {
  dialogForm(`Start maintenance · ${unit.asset_code}`,
    '<label>Maintenance reason<textarea name="reason" rows="3" required maxlength="2000"></textarea></label>',
    'Start maintenance', async values => {
      await api(`/admin/units/${unit.unit_id}/maintenance`, 'POST', {reason: values.reason.trim()});
      return `${unit.asset_code} is now in maintenance.`;
    });
}

async function endMaintenance(unit) {
  const record = await api(`/admin/units/${unit.unit_id}/maintenance/current`);
  if (!record) {
    await refresh();
    throw new Error(`There is no open maintenance record for ${unit.asset_code}.`);
  }
  dialogForm(`End maintenance · ${unit.asset_code}`,
    `<p>${html(record.reason)}</p><p class="quiet">Started ${html(displayTime(record.started_at))} · Shanghai time</p>`,
    'End maintenance', async () => {
      await api(`/admin/maintenance/${record.maintenance_id}/close`, 'POST');
      return `Maintenance ended. ${unit.asset_code} is active.`;
    });
}

function retireUnit(unit) {
  dialogForm(`Retire ${unit.asset_code}`, '<p>This unit will no longer be available for new reservations. Its lending history stays in the system.</p>',
    'Retire unit', async () => {
      await api(`/admin/units/${unit.unit_id}`, 'PATCH', {status: 'RETIRED'});
      return `${unit.asset_code} was retired.`;
    });
}

for (const id of ['history-status', 'desk-status']) {
  $('#' + id).innerHTML = option('', 'All statuses') + statuses.map(value => option(value, titleCase(value))).join('');
  $('#' + id).addEventListener('change', () => {
    state.page = 1;
    notice();
    run(refresh);
  });
}

$('#login-form').addEventListener('submit', event => {
  event.preventDefault();
  run(async () => {
    notice();
    const data = await api('/auth/login', 'POST', {email: $('#email').value, password: $('#password').value});
    sessionStorage.setItem('campus-equipment-token', data.access_token);
    $('#password').value = '';
    await activate();
  }, {control: event.submitter});
});
$('#logout').addEventListener('click', () => {
  reset();
  notice();
});
$('nav').addEventListener('click', event => {
  const tab = event.target.dataset.tab;
  if (tab) run(() => switchTab(tab));
});
$('#time-window').addEventListener('submit', event => {
  event.preventDefault();
  run(async () => {
    notice();
    const availabilitySearch = event.submitter?.id !== 'browse-units';
    const span = availabilitySearch ? readWindow() : null;
    if (availabilitySearch && !span) return;
    const type = $('#catalog-type').value;
    const location = $('#catalog-location').value.trim();
    state.filters = {...(type ? {type_id: type} : {}), ...(location ? {location} : {})};
    state.window = span;
    state.page = 1;
    await refresh();
  }, {control: event.submitter, form: event.currentTarget});
});
$('#time-window').addEventListener('input', event => {
  clearFieldErrors(event.currentTarget);
  if (state.window && ['start-at', 'end-at'].includes(event.target.id)) {
    state.window = null;
    state.page = 1;
    run(refresh);
  }
});
$('#stats-form').addEventListener('submit', event => {
  event.preventDefault();
  notice();
  run(refresh, {control: event.submitter});
});
$('#refresh-desk').addEventListener('click', event => {
  notice();
  run(refresh, {control: event.currentTarget});
});
$('#inventory-view').addEventListener('change', () => {
  state.page = 1;
  notice();
  state.inventoryRows = [];
  $('#inventory-rows').replaceChildren();
  $('#inventory-pager').replaceChildren();
  run(refresh);
});
$('#add-inventory').addEventListener('click', event => {
  const openForm = $('#inventory-view').value === 'types' ? editType : editUnit;
  run(() => openForm(), {control: event.currentTarget});
});
$('#dialog-close').addEventListener('click', () => dialog.close());
dialog.addEventListener('cancel', event => {
  if (dialogBusy) event.preventDefault();
});

$('#workspace').addEventListener('click', event => {
  const control = event.target.closest('button');
  if (!control) return;
  const actions = ['page', 'detail', 'book', 'cancel', 'checkout', 'return',
    'editType', 'editUnit', 'startMaintenance', 'finishMaintenance', 'retire'];
  const action = actions.find(name => name in control.dataset);
  if (!action) return;
  const id = Number(control.dataset[action]);
  run(async () => {
    notice();
    if (action === 'page') {
      state.page = id;
      return refresh();
    }
    if (action === 'detail') {
      const span = readWindow();
      if (span) {
        openDialog('Equipment details', '<p role="status">Loading…</p>');
        await run(async () => {
          try {
            await showUnitDetail(id, span);
          } catch (error) {
            dialogBody.replaceChildren();
            throw error;
          }
        }, {inDialog: true});
      }
      return;
    }
    if (action === 'book') {
      if (!state.window) throw new Error('Check availability for a time window first.');
      return bookUnit(id, state.window, false);
    }
    if (['cancel', 'checkout', 'return'].includes(action)) {
      const prefix = action === 'cancel' ? '/reservations/' : '/admin/reservations/';
      const result = await api(prefix + id + '/' + action, 'POST');
      if (!state.user) return;
      const message = `Reservation #${id} · ${titleCase(result.status)}.`;
      notice(message);
      try {
        await refresh();
      } catch (error) {
        throw new Error(`${message} ${error.message}`);
      }
      return;
    }
    if (action === 'editType') {
      const type = state.inventoryRows.find(row => row.type_id === id);
      if (type) await editType(type);
      return;
    }
    const unit = state.inventoryRows.find(row => row.unit_id === id);
    if (!unit) return;
    const manage = {editUnit, startMaintenance, finishMaintenance: endMaintenance, retire: retireUnit};
    await manage[action](unit);
  }, {control});
});

if (sessionStorage.getItem('campus-equipment-token')) run(activate);
