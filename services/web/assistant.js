"use strict";

function createAssistantUI({ api, byId, formatDate, user, refreshHistory }) {
  const notice = "Compra simulada · precio no informado";
  const base = "/v1/assistant";
  const channels = Object.fromEntries([["recommendations", "search"], ["chat", "chat"]].map(([mode, id]) =>
    [mode, { form: byId(`${id}-form`), log: byId(`${id}-log`), status: byId(`${id}-status`), busy: false }]));
  const actions = new Set();
  let generation = 0;
  let focus = null;
  function select(id) {
    for (const name of ["search", "chat"]) {
      const active = id === name, tab = byId(`${name}-tab`);
      tab.setAttribute("aria-selected", String(active));
      tab.tabIndex = active ? 0 : -1;
      byId(`${name}-panel`).hidden = !active;
    }
  }
  for (const id of ["search", "chat"]) {
    byId(`${id}-tab`).addEventListener("click", () => select(id));
    byId(`${id}-tab`).addEventListener("keydown", e => {
      if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(e.key)) return;
      e.preventDefault();
      const next = e.key === "Home" ? "search" : e.key === "End" ? "chat" : id === "chat" ? "search" : "chat";
      select(next); byId(`${next}-tab`).focus();
    });
  }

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
  function purchase(p, conversational = false) {
    check(p?.status === "CONFIRMED" && uuid(p.id) && uuid(p.customerId) && uuid(p.reservationId) && date(p.createdAt));
    check(Array.isArray(p.tickets) && p.tickets.length && p.tickets.every(t =>
      uuid(t.id) && uuid(t.eventId) && text(t.zoneCode) && (t.seatCode === undefined || text(t.seatCode))));
    const article = card(conversational ? "Compra confirmada" : `Compra ${p.id}`);
    article.append(node("p", conversational ? formatDate(p.createdAt) : `${p.status} — ${formatDate(p.createdAt)}`), node("p", notice),
      lines(p.tickets.map((t, i) => `${conversational ? `Entrada ${i + 1}` : `Entrada ${t.id} · evento ${t.eventId}`} · zona ${t.zoneCode}${t.seatCode ? ` · butaca ${t.seatCode}` : ""}`)));
    return article;
  }
  function history(page, conversational = false) {
    check(Array.isArray(page?.items) && (page.nextCursor === null || (text(page.nextCursor) && page.nextCursor.length > 0)));
    const fragment = document.createDocumentFragment();
    for (const p of page.items) {
      check(p.customerId === user()?.id);
      fragment.append(purchase(p, conversational));
    }
    if (!page.items.length) fragment.append(node("p", "No hay compras confirmadas.", "muted"));
    return fragment;
  }
  function warnings(values) {
    check(Array.isArray(values) && values.every(text));
    return node("p", values.length ? `Avisos: ${values.join(" · ")}` : "", "muted");
  }
  function recommendations(data, conversational = false) {
    check(Array.isArray(data?.items) && Array.isArray(data.signals) && data.signals.every(text) && text(data.correlationId));
    const article = card("Recomendaciones");
    for (const r of data.items) {
      check(uuid(r.eventId) && text(r.title) && text(r.reason));
      article.append(node("h4", r.title), node("p", conversational ? r.reason : `${r.reason} · Evento ${r.eventId}`));
    }
    if (!data.items.length) article.append(node("p", "Sin recomendaciones para esta consulta."));
    if (data.signals.length) article.append(node("p", `Señales utilizadas: ${data.signals.join(", ")}`));
    if (!conversational) article.append(warnings(data.warnings));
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
    article.append(node("p", d.title), lines(selection), node("p", `Vence: ${formatDate(d.expiresAt)}`));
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
          const receipt = purchase(r, true);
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
          article.append(node("p", `Reserva vigente hasta ${formatDate(r.expiresAt)}`), lines(held));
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
      case "recommendations": return recommendations(data, true);
      case "history": {
        const article = card("Historial de compras");
        article.append(history(data, true));
        if (data.nextCursor) article.append(node("p", "Historial parcial. Consultá las demás páginas en Mis entradas."));
        return article;
      }
      case "event": {
        check(data?.status === "PUBLISHED" && uuid(data.id) && text(data.title) && text(data.venue?.name) && text(data.venue.city) && date(data.startsAt));
        const article = card(data.title);
        article.append(node("p", `${data.venue.name}, ${data.venue.city} · ${formatDate(data.startsAt)}`));
        if (data.description) article.append(node("p", data.description));
        return article;
      }
      case "availability": {
        check(uuid(data?.eventId) && Array.isArray(data.zones));
        const article = card("Disponibilidad");
        article.append(lines(data.zones.map(z => {
          check(text(z.code) && ["NUMBERED", "GENERAL"].includes(z.kind) && count(z.available) && count(z.capacity));
          return `${z.code} (${z.kind === "NUMBERED" ? "numerada" : "general"}): ${z.available}/${z.capacity}${z.availableSeats?.length ? ` · asientos ${z.availableSeats.join(", ")}` : ""}`;
        })));
        return article;
      }
      default: throw new Error("Tipo de tarjeta no compatible.");
    }
  }

  function lock(channel, value) {
    channel.busy = value;
    for (const control of channel.form.querySelectorAll("button, textarea, input")) control.disabled = value;
  }
  async function query(mode, message) {
    const channel = channels[mode], { form, status, log } = channel;
    if (channel.busy || !user()?.roles.includes("CUSTOMER")) return;
    const session = generation, direct = mode === "recommendations";
    lock(channel, true);
    status.textContent = direct ? "Consultando recomendaciones…" : "Consultando al asistente…";
    try {
      if (!message || message.length > (direct ? 500 : 2000)) throw new Error(`Ingresá una consulta de hasta ${direct ? 500 : 2000} caracteres.`);
      const preferences = direct ? form.elements.preferences.value.split(",").map(s => s.trim()).filter(Boolean) : [];
      if (direct && (preferences.length > 10 || preferences.some(s => s.length > 120))) throw new Error("Indicá hasta diez preferencias de hasta 120 caracteres.");
      const result = await post(`/${mode}`, direct ? { query: message, preferences, limit: 3 } : { message, ...(focus ? { focus } : {}) });
      if (session !== generation) return;
      const reply = document.createDocumentFragment();
      const visible = s => s.replace(/\s*\[[a-f\d]{8}-(?:[a-f\d]{4}-){3}[a-f\d]{12}\]/gi, "").replace(/\b[a-f\d]{8}-(?:[a-f\d]{4}-){3}[a-f\d]{12}\b/gi, "(selección)");
      reply.append(node("p", direct ? `Consulta: ${message}` : `Vos: ${visible(message)}`, direct ? "" : "chat-user"));
      if (direct) reply.append(recommendations(result));
      else {
        check(text(result?.message) && Array.isArray(result.cards) && text(result.correlationId));
        if (result.focus !== undefined) check(uuid(result.focus?.eventId) && text(result.focus.title) && result.focus.title.length > 0 && result.focus.title.length <= 200);
        reply.append(node("p", `Asistente: ${visible(result.message)}`, "chat-answer"));
        const notices = result.warnings.filter(w => w !== "LLM_UNAVAILABLE");
        if (notices.length) reply.append(node("p", "Parte de la información no pudo verificarse.", "muted"));
        if (result.warnings.includes("LLM_UNAVAILABLE")) reply.append(node("p", "Modo degradado: generación no disponible para esta respuesta."));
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
        focus = result.focus ? { eventId: result.focus.eventId, title: result.focus.title } : null;
      }
      if (direct) log.replaceChildren(reply); else log.append(reply);
      form.elements.message.value = "";
      status.textContent = "";
    } catch (error) {
      if (generation === session) {
        status.textContent = `Consulta no disponible: ${error.message} `;
        status.append(button("Reintentar consulta", () => query(mode, message), true));
      }
    } finally { if (generation === session) lock(channel, false); }
  }
  for (const [mode, { form }] of Object.entries(channels)) form.addEventListener("submit", e => {
    e.preventDefault(); query(mode, form.elements.message.value.trim());
  });
  return { history, purchase, reset() {
    generation++;
    focus = null;
    actions.clear();
    for (const ch of Object.values(channels)) {
      lock(ch, false); ch.form.reset(); ch.log.replaceChildren(); ch.status.textContent = "";
    }
    select("search");
    byId("chatbot-etapa-2").hidden = !user()?.roles.includes("CUSTOMER");
  } };
}
