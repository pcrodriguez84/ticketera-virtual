const { test } = require('node:test');
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { resolve } = require('node:path');
const { runInContext } = require('node:vm');
const { setImmediate: tick } = require('node:timers/promises');
const { JSDOM } = require('jsdom');
const YAML = require('yaml');

const read = p => readFileSync(resolve(__dirname, p), 'utf8');
const examples = YAML.parse(read('../../../docs/api/assistant-tools/fixtures.yaml'), { merge: true });
const fixtures = Object.fromEntries(examples.tools.map(({ call, result }) => [call.name, result]));
const held = examples.bodies.find(item => item.value.status === 'HELD').value;
const purchase = fixtures.get_my_history.items[0];
const future = () => new Date(Date.now() + 300000).toISOString();
const draft = operation => ({ ...fixtures[operation === 'reserve' ? 'prepare_reservation' : 'prepare_purchase'], expiresAt: future() });
const card = (type, data) => ({ type, data });
const chat = (...cards) => ({ message: 'Respuesta de prueba', cards, warnings: [], correlationId: 'test' });
const answer = (data, status = 200) => ({ ok: status < 300, status, json: async () => data });
const later = () => Promise.withResolvers();

async function page(t, handle, roles = ['CUSTOMER']) {
  const dom = new JSDOM(read('../index.html'), { runScripts: 'outside-only', url: 'https://web.test/' });
  t.after(() => dom.window.close());
  const w = dom.window, doc = w.document;
  w.HTMLElement.prototype.scrollIntoView = () => {};
  w.sessionStorage.setItem('ticketera.token', 'test-token');
  // Even stale storage must never populate Mis entradas.
  w.localStorage.setItem(`ticketera.purchases.${purchase.customerId}`, '["stale-id"]');
  const calls = [];
  w.fetch = async (path, options) => {
    const call = { path, ...options, body: options.body ? JSON.parse(options.body) : null };
    calls.push(call);
    if (path.endsWith('/users/me')) return answer({ id: purchase.customerId, roles, displayName: 'Cliente', email: 'cliente@example.test' });
    if (path.startsWith('/api/event/v1/events?')) return answer(fixtures.list_events);
    const result = await handle(call);
    if (result !== undefined) return result;
    if (path === '/api/sales/v1/purchases?limit=20') return answer({ items: [], nextCursor: null });
    throw new Error(`Unexpected request: ${path}`);
  };
  for (const script of doc.scripts) {
    runInContext(script.src ? read('../' + script.getAttribute('src')) : script.textContent, dom.getInternalVMContext());
  }
  await tick();
  const by = id => doc.getElementById(id);
  const chatLog = by('chat-log');
  const button = label => [...chatLog.querySelectorAll('button')].find(b => b.textContent === label);
  const send = (message = 'Consulta') => {
    by('chat-tab').click();
    by('chat-form').elements.message.value = message;
    by('chat-form').requestSubmit();
  };
  return { by, chatLog, button, send, calls, doc };
}

test('tarjetas y avisos como texto, historial propio paginado y consulta por ID', async t => {
  const markup = '<em id="injected">Título</em>';
  const p = await page(t, ({ path }) => {
    if (path.endsWith('/chat')) return answer({ ...chat(card('event', { ...fixtures.get_event, title: markup }),
      card('availability', { ...fixtures.get_availability, zones: [{ code: 'N', kind: 'NUMBERED', available: 1, capacity: 1, availableSeats: ['A1'] }] }),
      card('recommendations', fixtures.get_recommendations), card('history', fixtures.get_my_history)), warnings: ['LLM_UNAVAILABLE'] });
    if (path.endsWith('?limit=20')) return answer({ items: [purchase], nextCursor: 'opaco+/' });
    if (path.endsWith('&cursor=opaco%2B%2F')) return answer({ items: [{ ...purchase, id: held.id }], nextCursor: null });
    if (path.endsWith('/' + purchase.id)) return answer(purchase);
  });
  p.send(markup);
  await tick();
  assert.equal(p.doc.querySelector('#injected'), null);
  for (const value of [markup, 'A1', 'Modo degradado', 'Entrada 1', fixtures.get_recommendations.items[0].reason]) assert.ok(p.chatLog.textContent.includes(value));
  assert.ok(!p.chatLog.textContent.includes(purchase.tickets[0].id));
  p.by('more-tickets').click();
  await tick();
  assert.equal(p.by('tickets').querySelectorAll('article').length, 2);
  assert.ok(p.by('more-tickets').hidden);
  p.by('purchase-lookup-form').elements.purchaseId.value = purchase.id;
  p.by('purchase-lookup-form').requestSubmit();
  await tick();
  assert.ok(p.by('purchase-detail').textContent.includes(purchase.tickets[0].id));
  assert.ok(p.calls.every(c => !c.path.includes('stale-id')));
});

test('recomendaciones directas con preferencias y carga; el fallo del chat no genera tarjetas', async t => {
  const waiting = later();
  const p = await page(t, ({ path }) => path.endsWith('/recommendations') ? waiting.promise : path.endsWith('/chat') ? answer(null, 503) : undefined);
  p.by('search-form').elements.message.value = 'Quiero salir';
  p.by('search-form').elements.preferences.value = 'jazz, teatro';
  p.by('recommend').click();
  assert.ok(p.by('recommend').disabled);
  assert.match(p.by('search-status').textContent, /Consultando/);
  assert.deepEqual(p.calls.at(-1).body, { query: 'Quiero salir', preferences: ['jazz', 'teatro'], limit: 3 });
  assert.equal(p.calls.at(-1).path, '/api/assistant/v1/assistant/recommendations');
  assert.ok(!p.calls.some(call => call.path.endsWith('/chat')));
  assert.equal(p.calls.at(-1).headers.Authorization, 'Bearer test-token');
  waiting.resolve(answer(fixtures.get_recommendations));
  await tick();
  const content = p.by('search-log').textContent;
  assert.ok(content.includes(fixtures.get_recommendations.items[0].title));
  p.send(); await tick();
  assert.equal(p.chatLog.textContent, '');
  assert.ok(p.by('search-panel').hidden);
  assert.match(p.by('chat-status').textContent, /no disponible/);
  p.by('search-tab').click();
  assert.equal(p.by('search-log').textContent, content);
  assert.ok(p.by('chat-panel').hidden);
});

test('descartar no escribe; una propuesta vencida no habilita confirmar', async t => {
  let n = 0;
  const p = await page(t, ({ path }) => path.endsWith('/chat') ? answer(chat(card('action', n++ ? { ...draft('purchase'), expiresAt: '2000-01-01T00:00:00Z' } : draft('reserve')))) : undefined);
  p.send(); await tick();
  assert.match(p.chatLog.textContent, /Compra simulada · precio no informado/);
  assert.match(p.chatLog.textContent, /Zona PISTA · cantidad 1/);
  p.button('Descartar propuesta').click();
  assert.equal(p.button('Confirmar reserva'), undefined);
  p.send(); await tick();
  assert.ok(p.button('Confirmar compra').disabled);
  assert.equal(p.calls.filter(c => c.method === 'POST' && !c.path.endsWith('/chat')).length, 0);
});

test('chat en curso no bloquea buscar; reintento y pestañas conservan ambas vistas', async t => {
  const delayed = later(); let chats = 0;
  const p = await page(t, ({ path }) => path.endsWith('/recommendations') ? answer(fixtures.get_recommendations) :
    path.endsWith('/chat') ? (++chats === 1 ? delayed.promise : answer({ ...chat(), warnings: ['LLM_UNAVAILABLE'] })) : undefined);
  p.send('jazz');
  assert.match(p.by('chat-status').textContent, /Consultando/);
  p.by('search-tab').click(); p.by('search-form').elements.message.value = 'jazz'; p.by('recommend').click(); await tick();
  assert.ok(p.by('search-log').textContent.includes(fixtures.get_recommendations.items[0].reason));
  delayed.resolve(answer(null, 503)); await tick();
  p.by('chat-tab').click(); p.by('chat-status').querySelector('button').click(); await tick();
  assert.deepEqual(p.calls.filter(c => c.path.endsWith('/chat')).map(c => c.body), [{message:'jazz'}, {message:'jazz'}]);
  p.by('search-tab').click(); p.by('chat-tab').click();
  assert.match(p.chatLog.textContent, /Modo degradado/);
  assert.equal(p.chatLog.querySelector('.chat-user').textContent, 'Vos: jazz');
  p.by('logout-button').click();
  assert.equal(p.by('search-log').textContent + p.chatLog.textContent, '');
});

test('dos consentimientos independientes; doble clic y recuperación del mismo actionId', async t => {
  const committed = later();
  let heldCount = 0, buyCount = 0, chats = 0;
  const reserve = draft('reserve'), buy = draft('purchase');
  const confirmPath = d => `/api/assistant/v1/assistant/actions/${d.actionId}/confirm`;
  const p = await page(t, c => {
    if (c.path.endsWith('/chat')) return answer(chat(card('action', chats++ ? buy : reserve)));
    if (c.path === confirmPath(reserve)) { heldCount++; return answer({ ...held, expiresAt: future() }); }
    if (c.path === confirmPath(buy)) return ++buyCount === 1 ? committed.promise : answer(purchase);
  });
  p.send(); await tick();
  assert.equal(heldCount, 0);
  p.button('Confirmar reserva').click(); await tick();
  assert.equal(heldCount, 1);
  assert.ok(!p.chatLog.textContent.includes(purchase.tickets[0].id));
  p.button('Solicitar propuesta de compra').click(); await tick();
  assert.equal(chats, 2);
  assert.equal(buyCount, 0);
  p.button('Confirmar compra').click(); p.button('Confirmar compra').click();
  assert.equal(buyCount, 1);
  committed.resolve(answer({ code: 'RESULT_UNKNOWN', message: 'Tiempo agotado' }, 504)); await tick();
  assert.match(p.chatLog.textContent, /Resultado desconocido/);
  assert.ok(!p.chatLog.textContent.includes(purchase.tickets[0].id));
  p.button('Recuperar la misma operación').click(); await tick();
  assert.match(p.chatLog.textContent, /Compra confirmada por Sales/);
  assert.ok(!p.chatLog.textContent.includes(purchase.tickets[0].id));
  const writes = p.calls.filter(c => c.path.endsWith('/confirm'));
  assert.deepEqual(writes.map(c => c.path), [confirmPath(reserve), confirmPath(buy), confirmPath(buy)]);
  for (const c of writes) assert.deepEqual(c.body, { confirmed: true });
});

test('recibo ajeno no muestra éxito y conflicto terminal desactiva la operación', async t => {
  let n = 0;
  const p = await page(t, ({ path }) => {
    if (path.endsWith('/chat')) return answer(chat(card('action', draft('purchase'))));
    if (path.endsWith('/confirm')) return n++ ? answer({ message: 'Condiciones modificadas' }, 409) : answer({ ...purchase, customerId: purchase.id });
  });
  p.send(); await tick(); p.button('Confirmar compra').click(); await tick();
  assert.match(p.chatLog.textContent, /Resultado desconocido/);
  p.button('Recuperar la misma operación').click(); await tick();
  assert.match(p.chatLog.textContent, /Condiciones modificadas/);
  assert.ok(!p.chatLog.textContent.includes(purchase.tickets[0].id));
  assert.equal(p.button('Confirmar compra'), undefined);
});

test('salir borra conversación y descarta respuestas tardías', async t => {
  const waiting = later();
  const p = await page(t, ({ path }) => path.endsWith('/chat') ? waiting.promise : undefined);
  p.send(); p.by('logout-button').click();
  waiting.resolve(answer(chat(card('history', fixtures.get_my_history)))); await tick();
  assert.ok(p.by('chatbot-etapa-2').hidden);
  assert.equal(p.chatLog.textContent, '');
  assert.equal(p.by('tickets').textContent, '');
});

test('A9: foco público entre turnos y limpieza cuando el referente es ambiguo', async t => {
  const focus = { eventId: fixtures.get_event.id, title: fixtures.get_event.title };
  let n = 0;
  const p = await page(t, c => c.path.endsWith('/chat') ? answer(++n === 1 ?
    { ...chat(), message: `${focus.title} [${focus.eventId}]`, focus } : chat()) : undefined);
  p.send('¿Hay entradas?'); await tick();
  assert.ok(!p.chatLog.textContent.includes(focus.eventId));
  p.send('Dos para ese evento'); await tick();
  assert.deepEqual(p.calls.at(-1).body, { message: 'Dos para ese evento', focus });
  p.send(); await tick();
  assert.deepEqual(p.calls.at(-1).body, { message: 'Consulta' });
  assert.equal(p.doc.defaultView.sessionStorage.length, 1); // solo la sesión preexistente
});

test('organizador conserva gestión y consulta por ID sin invocar historial CUSTOMER', async t => {
  const p = await page(t, () => undefined, ['EVENT_OWNER']);
  assert.ok(!p.by('organizer-section').hidden && !p.by('tickets-section').hidden);
  assert.ok(p.by('chatbot-etapa-2').hidden);
  assert.ok(!p.calls.some(c => c.path.includes('/purchases')));
});

test('el recorrido original de catálogo, reserva y compra sigue usando Sales', async t => {
  let completed = false;
  const p = await page(t, ({ path }) => {
    if (path.endsWith('/availability')) return answer(fixtures.get_availability);
    if (path.endsWith('/reservations')) return answer({ ...held, expiresAt: future() }, 201);
    if (path === '/api/sales/v1/purchases') { completed = true; return answer(purchase, 201); }
    if (completed && path.endsWith('?limit=20')) return answer(fixtures.get_my_history);
  });
  p.doc.querySelector('#events [data-action="reserve"]').click(); await tick();
  assert.equal(p.by('checkout').hidden, false);
  assert.equal(completed, false);
  p.by('purchase-button').click(); await tick();
  assert.equal(p.by('checkout').hidden, true);
  assert.ok(p.by('tickets').textContent.includes(purchase.tickets[0].id));
  const writes = p.calls.filter(c => c.method === 'POST');
  assert.deepEqual(writes.map(c => c.path), ['/api/sales/v1/reservations', '/api/sales/v1/purchases']);
  assert.ok(writes.every(c => c.headers['Idempotency-Key']));
});
