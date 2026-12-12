"use strict";

function createAssistantUI({ api, byId, formatDate, user, refreshHistory }) {
  const notice = "Compra simulada · precio no informado";
  const base = "/v1/assistant";
  const form = byId("chat-form"), log = byId("chat-log"), status = byId("chat-status");
  const actions = new Set();
  let context = [], busy = false, generation = 0;

  function node(tag, text, className) {
    const element = document.createElement(tag);
    if (text !== undefined) element.textContent = text;
    if (className) element.className = className;
    return element;
  }
  function check(condition) {
    if (!condition) throw new Error("Respuesta no verificable del servicio.");
  }
  const uuid = value => typeof value === "string" && /^[\da-f]{8}(?:-[\da-f]{4}){3}-[\da-f]{12}$/i.test(value);
  const date = value => typeof value === "string" && Number.isFinite(Date.parse(value));
  const text = value => typeof value === "string";
  const count = n => Number.isSafeInteger(n) && n >= 0;
  function button(label, fn, secondary = false) {
    const b = node("button", label, secondary ? "secondary" : "");
    b.type = "button";
    b.addEventListener("click", fn);
    return b;
  }
  function card(title) {
    const article = node("article", undefined, "purchase-card");
    article.append(node("h3", title));
    return article;
  }
  function lines(values) {
    const list = node("ul");
    for (const value of values) list.append(node("li", value));
    return list;
  }
  function purchase(p) {
    check(p?.status === "CONFIRMED" && uuid(p.id) && uuid(p.customerId) && uuid(p.reservationId) && date(p.createdAt));
    check(Array.isArray(p.tickets) && p.tickets.length && p.tickets.every(t =>
      uuid(t.id) && uuid(t.eventId) && text(t.zoneCode) && (t.seatCode === undefined || text(t.seatCode))));
    const article = card(`Compra ${p.id}`);
    article.append(node("p", `${p.status} — ${formatDate(p.createdAt)}`), node("p", notice),
      lines(p.tickets.map(t => `Entrada ${t.id} · evento ${t.eventId} · zona ${t.zoneCode}${t.seatCode ? ` · butaca ${t.seatCode}` : ""}`)));
    return article;
  }
  function history(page) {
    check(Array.isArray(page?.items) && (page.nextCursor === null || (text(page.nextCursor) && page.nextCursor.length > 0)));
    const fragment = document.createDocumentFragment();
    for (const p of page.items) {
      check(p.customerId === user()?.id);
      fragment.append(purchase(p));
    }
    if (!page.items.length) fragment.append(node("p", "No hay compras confirmadas.", "muted"));
    return fragment;
  }
  function warnings(values) {
    check(Array.isArray(values) && values.every(text));
    return node("p", values.length ? `Avisos: ${values.join(" · ")}` : "", "muted");
  }
  function recommendations(data) {
    check(Array.isArray(data?.items) && Array.isArray(data.signals) && data.signals.every(text) && text(data.correlationId));
    const article = card("Recomendaciones");
    for (const r of data.items) {
      check(uuid(r.eventId) && text(r.title) && text(r.reason));
      article.append(node("h4", r.title), node("p", `${r.reason} · Evento ${r.eventId}`));
    }
    if (!data.items.length) article.append(node("p", "Sin recomendaciones para esta consulta."));
    if (data.signals.length) article.append(node("p", `Señales utilizadas: ${data.signals.join(", ")}`));
    article.append(warnings(data.warnings));
    return article;
  }
  function selections(items) {
    check(Array.isArray(items) && items.length);
    return items.map(s => {
      check(text(s.zoneCode));
      if (s.seatCodes === undefined) {
        check(Number.isSafeInteger(s.quantity) && s.quantity > 0);
        return `Zona ${s.zoneCode} · cantidad ${s.quantity}`;
      }
      check(s.quantity === undefined && Array.isArray(s.seatCodes) && s.seatCodes.length && s.seatCodes.every(text));
      return `Zona ${s.zoneCode} · asientos ${s.seatCodes.join(", ")}`;
    });
  }
  function quantities(items) {
    const totals = new Map();
    const add = (zone, seat, n) => {
      const key = JSON.stringify([zone, seat]);
      totals.set(key, (totals.get(key) || 0) + n);
    };
    for (const item of items) {
      if (item.seatCodes) item.seatCodes.forEach(s => add(item.zoneCode, s, 1));
      else add(item.zoneCode, null, item.quantity);
    }
    return totals;
  }
  function sameSelection(expected, actual) {
    const a = quantities(expected), b = quantities(actual);
    return a.size === b.size && [...a].every(([key, count]) => b.get(key) === count);
  }
  function post(path, body) {
    return api("assistant", base + path, { method: "POST", body, signal: AbortSignal.timeout(20000) });
  }
  function proposal(d) {
    const buying = d?.operation === "purchase";
    check((buying ? uuid(d.reservationId) : d?.operation === "reserve" && d.reservationId === undefined) &&
      uuid(d.actionId) && uuid(d.eventId) && text(d.title) && date(d.expiresAt) && d.notice === notice);
    const selection = selections(d.selections);
    const op = buying ? "compra" : "reserva";
    const article = card(`Propuesta de ${op}`), message = node("p");
    message.setAttribute("role", "status");
    article.append(node("p", `${d.title} · Evento ${d.eventId}`), lines(selection), node("p", `Vence: ${formatDate(d.expiresAt)}`));
    if (buying) article.append(node("p", `Reserva ${d.reservationId}`));
    article.append(node("p", notice), message);
    if (actions.has(d.actionId)) {
      message.textContent = "Propuesta ya mostrada en la conversación.";
      return article;
    }
    let uncertain = false, done = false, sending = false;
    const controls = node("div", undefined, "actions");
    const expired = () => Date.now() >= Date.parse(d.expiresAt);
    const confirm = button(`Confirmar ${op}`, async () => {
      if (done || sending || !article.isConnected) return;
      if (!uncertain && expired()) {
        confirm.disabled = true;
        message.textContent = "Propuesta vencida. Solicitá otra.";
        return;
      }
      const session = generation;
      sending = confirm.disabled = discard.disabled = true;
      message.textContent = uncertain ? "Recuperando la operación…" : `Confirmando ${op}…`;
      try {
        const r = await post(`/actions/${encodeURIComponent(d.actionId)}/confirm`, { confirmed: true });
        if (generation !== session) return;
        check(r?.customerId === user()?.id && uuid(r.id));
        if (buying) {
          const receipt = purchase(r);
          check(r.reservationId === d.reservationId && r.tickets.every(t => t.eventId === d.eventId) &&
            new Set(r.tickets.map(t => t.id)).size === r.tickets.length && sameSelection(d.selections,
              r.tickets.map(t => t.seatCode === undefined ? { zoneCode: t.zoneCode, quantity: 1 } : { zoneCode: t.zoneCode, seatCodes: [t.seatCode] })));
          article.append(receipt);
          message.textContent = "Compra confirmada por Sales.";
          refreshHistory();
        } else {
          check(r.status === "HELD" && r.eventId === d.eventId && date(r.expiresAt));
          const held = selections(r.selections);
          check(sameSelection(d.selections, r.selections));
          article.append(node("p", `Reserva ${r.id} · vence ${formatDate(r.expiresAt)}`), lines(held));
          message.textContent = "Reserva confirmada por Sales. La compra requiere otra propuesta.";
          if (Date.parse(r.expiresAt) > Date.now()) article.append(button("Solicitar propuesta de compra", () =>
            query("chat", `Prepará una propuesta de compra para la reserva ${r.id}.`), true));
        }
        done = true;
        controls.remove();
      } catch (error) {
        if (generation !== session) return;
        if (!error.status || (error.status >= 500 && error.status !== 503) || error.code === "RESULT_UNKNOWN") {
          uncertain = true;
          confirm.textContent = "Recuperar la misma operación";
          message.textContent = "Resultado desconocido. Recuperá esta operación antes de iniciar otra.";
        } else {
          message.textContent = error.message;
          if ([403, 404, 409, 410, 422].includes(error.status)) { done = true; controls.remove(); }
        }
      } finally {
        sending = false;
        confirm.disabled = done;
        discard.disabled = uncertain || done;
      }
    });
    const discard = button("Descartar propuesta", () => {
      if (sending || done || uncertain) return;
      done = true;
      controls.remove();
      message.textContent = "Propuesta descartada.";
    }, true);
    if (expired()) { confirm.disabled = true; message.textContent = "Propuesta vencida."; }
    controls.append(confirm, discard);
    article.append(controls);
    return article;
  }

  function renderCard({ type, data }) {
    switch (type) {
      case "action": return proposal(data);
      case "recommendations": return recommendations(data);
      case "history": {
        const article = card("Historial de compras");
        article.append(history(data));
        if (data.nextCursor) article.append(node("p", "Historial parcial. Consultá las demás páginas en Mis entradas."));
        return article;
      }
      case "event": {
        check(data?.status === "PUBLISHED" && uuid(data.id) && text(data.title) && text(data.venue?.name) && text(data.venue.city) && date(data.startsAt));
        const article = card(data.title);
        article.append(node("p", `${data.venue.name}, ${data.venue.city} · ${formatDate(data.startsAt)}`), node("p", `Evento ${data.id}`));
        if (data.description) article.append(node("p", data.description));
        return article;
      }
      case "availability": {
        check(uuid(data?.eventId) && Array.isArray(data.zones));
        const article = card("Disponibilidad");
        article.append(node("p", `Evento ${data.eventId}`), lines(data.zones.map(z => {
          check(text(z.code) && ["NUMBERED", "GENERAL"].includes(z.kind) && count(z.available) && count(z.capacity));
          return `${z.code} (${z.kind}): ${z.available}/${z.capacity}${z.availableSeats?.length ? ` · asientos ${z.availableSeats.join(", ")}` : ""}`;
        })));
        return article;
      }
      default: throw new Error("Tipo de tarjeta no compatible.");
    }
  }

  function lock(value) {
    busy = value;
    for (const control of form.querySelectorAll("button, textarea, input")) control.disabled = value;
  }
  async function query(mode, message) {
    if (busy || !user()?.roles.includes("CUSTOMER")) return;
    const session = generation, direct = mode === "recommendations";
    lock(true);
    status.textContent = "Consultando al asistente…";
    try {
      if (!message || message.length > (direct ? 500 : 2000)) throw new Error(`Ingresá una consulta de hasta ${direct ? 500 : 2000} caracteres.`);
      const preferences = form.elements.preferences.value.split(",").map(s => s.trim()).filter(Boolean);
      if (direct && (preferences.length > 10 || preferences.some(s => s.length > 120))) throw new Error("Indicá hasta diez preferencias de hasta 120 caracteres.");
      const result = await post(`/${mode}`, direct ? { query: message, preferences, limit: 3 } : { message, context });
      if (session !== generation) return;
      const reply = document.createDocumentFragment();
      reply.append(node("p", `Vos: ${message}`));
      if (direct) reply.append(recommendations(result));
      else {
        check(text(result?.message) && Array.isArray(result.cards) && text(result.correlationId));
        reply.append(node("p", `Asistente: ${result.message}`), warnings(result.warnings));
        const added = [];
        try {
          for (const item of result.cards) {
            reply.append(renderCard(item));
            if (item.type === "action" && !actions.has(item.data.actionId)) {
              actions.add(item.data.actionId);
              added.push(item.data.actionId);
            }
          }
        } catch (error) {
          added.forEach(id => actions.delete(id));
          throw error;
        }
        // Cards, receipts and account history are never copied into chat context.
        context = [...context, { role: "user", text: message }].slice(-8);
      }
      log.append(reply);
      form.elements.message.value = "";
      status.textContent = "";
    } catch (error) {
      if (generation === session) status.textContent = `Consulta no disponible: ${error.message}`;
    } finally { if (generation === session) lock(false); }
  }
  form.addEventListener("submit", e => { e.preventDefault(); query("chat", form.elements.message.value.trim()); });
  byId("recommend").addEventListener("click", () => query("recommendations", form.elements.message.value.trim()));
  return { history, purchase, reset() {
    generation++;
    context = [];
    actions.clear();
    lock(false);
    form.reset();
    log.replaceChildren();
    status.textContent = "";
    byId("chatbot-etapa-2").hidden = !user()?.roles.includes("CUSTOMER");
  } };
}
