// Estado de apresentação carregado da API.
export const today = new Date();
export const dateString = d => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
export const monthString = d => dateString(d).slice(0, 7);
export const shiftMonth = (month, delta) => {
  const [y, m] = month.split('-').map(Number);
  return monthString(new Date(y, m - 1 + delta, 1));
};
export function dayInMonth(month, day) {
  const [y, m] = month.split('-').map(Number);
  return dateString(new Date(y, m - 1, Math.min(day, new Date(y, m, 0).getDate())));
}
export const money = cents => new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL' }).format(cents / 100);
export const monthLabel = (month, short = false) => new Intl.DateTimeFormat('pt-BR', { month: short ? 'short' : 'long', ...(short ? {} : { year: 'numeric' }) }).format(new Date(month + '-15T12:00:00')).replace('.', '');
export const dateLabel = date => date.split('-').reverse().join('/');
export const uid = () => globalThis.crypto?.randomUUID?.() || Math.random().toString(36).slice(2);
export function parseCents(value) {
  let s = String(value ?? '').trim().replace(/^R\$\s*/, '').replace(/\s/g, '');
  if (s.includes(',')) {
    if (!/^(?:\d+|\d{1,3}(?:\.\d{3})+),\d{1,2}$/.test(s)) return NaN;
    s = s.replace(/\./g, '').replace(',', '.');
  } else if (/^\d{1,3}(?:\.\d{3})+$/.test(s)) s = s.replace(/\./g, '');
  if (!/^\d+(?:\.\d{1,2})?$/.test(s)) return NaN;
  const [whole, fraction = ''] = s.split('.');
  const result = Number(whole) * 100 + Number(fraction.padEnd(2, '0'));
  return Number.isSafeInteger(result) ? result : NaN;
}
export function splitCents(total, count) {
  const base = Math.floor(total / count);
  return Array.from({ length: count }, (_, i) => base + (i < total % count ? 1 : 0));
}
export function makeExpense({ description, categoryId, cardId = '', date, total, count = 1 }) {
  const card = state.cards.find(c => c.id === cardId);
  let firstMonth = date.slice(0, 7);
  let dueDay = Number(date.slice(8));
  if (card) {
    let closing = dayInMonth(firstMonth, card.closing);
    if (date > closing) closing = dayInMonth(shiftMonth(firstMonth, 1), card.closing);
    firstMonth = closing.slice(0, 7);
    if (dayInMonth(firstMonth, card.due) <= closing) firstMonth = shiftMonth(firstMonth, 1);
    dueDay = card.due;
  }
  return {
    id: uid(), description, categoryId, cardId, date, total,
    installments: splitCents(total, count).map((amount, i) => ({
      number: i + 1, amount, paid: 0, due: dayInMonth(shiftMonth(firstMonth, i), dueDay)
    }))
  };
}
export const state = {
  categories: [], cards: [], contacts: [],
  expenses: [], incomes: [], splits: [], salary: [], metrics: null, user: null
};
export function installmentRows() {
  const shared = state.splits.filter(s => s.payer === 'self' && !s.expenseId).map(s => ({
    id: 'split-' + s.id, description: s.description, categoryId: 'shared', cardId: '', total: s.total,
    installments: [{ number: 1, amount: s.total, paid: s.total, due: s.date }]
  }));
  return [...state.expenses, ...shared].flatMap(expense => expense.installments
    .map(part => ({ ...part, expense, status: part.paid === part.amount ? 'Pago' : part.paid > 0 ? 'Parcial' : 'Pendente' })));
}
export function rowsForMonth(month) {
  return installmentRows().filter(part => part.due.startsWith(month));
}
export function competenceRowsForMonth(month) {
  return installmentRows().filter(part => {
    const purchaseMonth = (part.expense.date || part.due).slice(0, 7);
    return shiftMonth(purchaseMonth, part.number - 1) === month;
  });
}
export function purchasesForMonth(month) {
  const shared = state.splits.filter(s => s.payer === 'self' && !s.expenseId).map(s => ({
    id: 'split-' + s.id, description: s.description, categoryId: 'shared', cardId: '',
    date: s.date, total: s.total, installments: [{ number: 1, amount: s.total, paid: s.total, due: s.date }]
  }));
  return [...state.expenses, ...shared].filter(e => e.date.startsWith(month)).map(expense => {
    const paid = expense.installments.reduce((n, p) => n + p.paid, 0);
    const part = expense.installments.find(p => p.paid < p.amount) || expense.installments[0];
    return { expense, number: part.number, amount: expense.total, paid, due: part.due,
      purchase: true, status: paid === expense.total ? 'Pago' : paid ? 'Parcial' : 'Pendente' };
  }).sort((a, b) => b.expense.date.localeCompare(a.expense.date));
}
export function summary(month) {
  const rows = competenceRowsForMonth(month);
  const income = state.incomes.filter(i => i.date.startsWith(month)).reduce((n, i) => n + i.amount, 0);
  const spending = rows.reduce((n, r) => n + r.amount, 0);
  let receivable = 0, payable = 0;
  for (const split of state.splits) {
    for (const share of split.shares) {
      if (share.contact === split.payer) continue;
      const settled = split.settlements.filter(s => s.contact === share.contact && !s.reversed).reduce((n, s) => n + s.amount, 0);
      if (split.payer === 'self') receivable += share.amount - settled;
      else if (share.contact === 'self') payable += share.amount - settled;
    }
  }
  return { income, spending, balance: income - spending, receivable, payable };
}
