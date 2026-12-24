export async function request(path, body, key, method = body === undefined ? 'GET' : 'POST') {
  const headers = { Accept: 'application/json', 'X-MyCoins-Request': '1' };
  const multipart = body instanceof FormData;
  if (body !== undefined && !multipart) headers['Content-Type'] = 'application/json';
  if (key) headers['Idempotency-Key'] = key;
  let response;
  try {
    response = await fetch('/api/v1/' + path, {
      method, credentials: 'same-origin', headers,
      ...(body === undefined ? {} : { body: multipart ? body : JSON.stringify(body) })
    });
  } catch {
    throw new Error('Não foi possível conectar à API. Verifique se o backend está ativo.');
  }
  if (!response.ok) {
    let detail;
    try { detail = (await response.json()).detail; } catch {}
    const error = new Error(typeof detail === 'string' ? detail : 'A API não conseguiu concluir a operação.');
    error.status = response.status;
    throw error;
  }
  if (response.status === 204) return null;
  return response.json();
}
export async function loadExpenses(through) {
  await request('expenses/projection' + (through ? '?through=' + encodeURIComponent(through) : ''), {});
  const expenses = await request('expenses');
  return expenses.map(e => ({
    id: e.id, description: e.description, categoryId: e.category_id, cardId: e.card_id || '',
    date: e.purchase_date, total: e.total_cents, quantity: e.quantity ?? 1,
    unitAmount: e.unit_amount_cents ?? e.total_cents, isFixed: Boolean(e.is_fixed),
    installments: e.installments.map(p => ({ id: p.id, number: p.number, amount: p.amount_cents, paid: p.paid_cents, due: p.due_date }))
  }));
}
export async function loadState(through) {
  const [categories, cards, expenses, incomes, contacts, shared, salary] = await Promise.all(
    [request('categories'), request('cards'), loadExpenses(through), ...['incomes', 'contacts', 'shared-expenses', 'salary-history'].map(path => request(path))]
  );
  const cardList = cards.map(c => ({ id: c.id, name: c.name, issuer: c.issuer, lastFour: c.last_four, closing: c.closing_day, due: c.due_day, color: c.color, limit: c.limit_cents ?? null, archived_at: c.archived_at }));
  const incomeList = incomes.map(i => ({ id: i.id, description: i.description, amount: i.amount_cents, date: i.income_date, type: i.type }));
  const splits = shared.map(s => ({
    id: s.id, description: s.description, date: s.expense_date, total: s.total_cents,
    payer: s.payer_id || 'self', expenseId: s.expense_id,
    shares: s.shares.map(p => ({ contact: p.contact_id || 'self', amount: p.amount_cents })),
    settlements: s.shares.flatMap(p => p.settlements.map(t => ({ id: t.id, contact: p.contact_id || 'self', amount: t.amount_cents, date: t.settled_at, reversed: t.reversed_at })))
  }));
  return { categories, cards: cardList, expenses, incomes: incomeList, contacts, salary, splits };
}
