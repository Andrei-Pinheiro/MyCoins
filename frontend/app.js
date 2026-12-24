import { state, today, dateString, monthString, shiftMonth, monthLabel, dateLabel, money, uid, splitCents, rowsForMonth, competenceRowsForMonth, installmentRows, purchasesForMonth, summary, makeExpense, parseCents as cents } from './finance.js';
import { icon } from './icons.js';
import { loadState, loadExpenses, request } from './api.js';

const $ = selector => document.querySelector(selector);
const escape = value => String(value ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
const pages = [
  ['/', 'Visão geral', 'grid'], ['/gastos', 'Gastos', 'wallet'], ['/cartoes', 'Cartões', 'card'],
  ['/divisoes', 'Divisões', 'users'], ['/receitas', 'Receitas', 'income'],
  ['/indicadores', 'Indicadores', 'chart'], ['/configuracoes', 'Configurações', 'settings']
];
let route = location.pathname.replace(/\/$/, '') || '/';
if (!pages.some(p => p[0] === route)) route = '/';
function savedMonth() {
  try {
    const value = sessionStorage.getItem('mycoins-selected-month');
    return /^\d{4}-(0[1-9]|1[0-2])$/.test(value || '') ? value : monthString(today);
  } catch { return monthString(today); }
}
let month = savedMonth();
let expenseScope = 'month';
let filters = { search: '', category: '', card: '', status: '' };
let modalKind = '';
let authMode = 'login';
let metricsSequence = 0;
let pendingMonth = null;
let refreshSequence = 0;
let saving = false;
let selectedDeckCard = '';
const previousCounts = new Map();
const main = $('#main-content');
const dialog = $('#modal');
dialog.addEventListener?.('cancel', event => { if (saving) event.preventDefault(); });
const category = id => state.categories.find(c => c.id === id) || { name: 'Outros', color: '#84928b', icon: 'tag' };
const cardName = id => state.cards.find(c => c.id === id)?.name || 'Sem cartão';
const contactName = id => id === 'self' ? 'Você' : state.contacts.find(c => c.id === id)?.name || 'Contato';
const option = (value, label, selected = '') => `<option value="${escape(value)}" ${value === selected ? 'selected' : ''}>${escape(label)}</option>`;
const button = (label, action, glyph = 'plus', extra = '') => `<button class="button primary" data-action="${action}" ${extra}>${icon(glyph, 18)} ${label}</button>`;
const link = (path, label) => `<a class="text-link" href="${path}" data-route="${path}">${label} ${icon('right', 15)}</a>`;
const monthControl = () => `<div class="month-control">
  <button data-action="prev-month" aria-label="Mês anterior">${icon('left', 17)}</button>
  <label class="month-input">${icon('calendar', 17)} <span>${monthLabel(month)}</span>
    <input type="month" id="month-picker" value="${month}" aria-label="Selecionar mês">
  </label>
  <button data-action="next-month" aria-label="Próximo mês">${icon('right', 17)}</button>
</div>`;
const heading = (title, description, actions = '') => `<div class="page-heading">
  <div><div class="eyebrow"><span></span> ÁREA FINANCEIRA</div><h1>${title}</h1><p>${description}</p></div>
  <div class="heading-actions">${actions}</div></div>`;
function navigation() {
  const nav = (items) => items.map(([path, label, glyph]) => `<a href="${path}" data-route="${path}" class="nav-item ${route === path ? 'active' : ''}" ${route === path ? 'aria-current="page"' : ''}>${icon(glyph)}<span>${label}</span></a>`).join('');
  $('#navigation').innerHTML = nav(pages) + '<button class="quiet mobile-logout" data-action="logout">Sair</button>';
  $('#breadcrumb').innerHTML = `<span>MyCoins</span> ${icon('right', 14)} <strong>${pages.find(p => p[0] === route)[1]}</strong>`;
  $('#sidebar').classList.remove('open');
  $('#menu-toggle').setAttribute('aria-expanded', 'false');
}
function kpi(label, value, glyph, tone, detail, featured = false) {
  return `<article class="kpi ${featured ? 'featured' : ''}" tabindex="0" data-tooltip="${escape(detail)}" aria-label="${escape(label + ': ' + money(value) + '. ' + detail)}">
    <div class="kpi-top"><span class="kpi-icon ${tone}">${icon(glyph, 21)}</span>${featured ? '<span class="feature-tag">PREVISÃO</span>' : ''}</div>
    <div class="kpi-label">${label}</div><div class="kpi-value" data-count="${value}" data-count-key="${escape(label)}">${money(value)}</div><div class="kpi-detail">${detail}</div>
  </article>`;
}
function kpis() {
  const s = { ...summary(month), ...(state.metrics?.month === month ? state.metrics : {}) };
  return `<div class="kpi-grid">
    ${kpi('Saldo projetado', s.projected_balance ?? s.balance, 'wallet', 'mint', s.salary_forecast ? 'Inclui salário estimado pela média' : 'Receitas menos gastos previstos', true)}
    ${kpi('Receitas do mês', s.income, 'down', 'green', 'Entradas registradas')}
    ${kpi('Gastos previstos', s.spending, 'up', 'orange', 'Parcelas no mês')}
    ${kpi('A receber', s.receivable, 'users', 'purple', `Acertos · ${money(s.payable)} a pagar`)}
  </div>`;
}
function insightCards() {
  const m = state.metrics?.month === month ? state.metrics : null;
  if (!m) return '';
  const percent = value => value === null ? 'Sem base' : value.toLocaleString('pt-BR') + '%';
  const items = [
    ['Média salarial', m.salary_average === null ? 'Sem dados' : money(m.salary_average), 'Média dos meses com salário ou folha registrada. Outras receitas são excluídas.'],
    ['Salário estimado', m.salary_forecast ? money(m.salary_forecast) : '—', 'Para meses futuros sem salário registrado, usa a média salarial. A estimativa não cria uma receita.'],
    ['Média de gastos', money(m.spending_average), 'Média dos gastos previstos nos seis meses até o período selecionado. Meses sem gastos contam como zero.'],
    ['Comprometimento', percent(m.salary_commitment), 'Gastos previstos no mês divididos pela média salarial.'],
    ['Taxa de saldo', percent(m.savings_rate), 'Saldo projetado dividido pelas receitas do mês. Pode ser negativo.'],
    ['Em aberto', money(m.unpaid), 'Valor das parcelas do mês ainda não pago.']
  ];
  return `<section class="panel insight-panel"><div class="panel-heading"><div><h2>Indicadores de acompanhamento</h2>
    <p>Passe o mouse ou use Tab para conhecer cada cálculo.</p></div></div>
    <div class="insight-grid">${items.map(([label, value, help]) => `<div class="insight" tabindex="0" data-tooltip="${escape(help)}" title="${escape(help)}">
      <span>${label} ⓘ</span><strong>${value}</strong></div>`).join('')}</div></section>`;
}
function observations() {
  const m = state.metrics?.month === month ? state.metrics : null;
  if (!m) return '';
  const notes = [];
  if (m.categories?.length && m.spending) {
    const c = m.categories[0];
    notes.push(`${c.name} concentra ${Math.round(c.amount / m.spending * 100)}% dos gastos previstos no mês.`);
  }
  if (m.salary_commitment !== null) notes.push(`Os gastos previstos equivalem a ${m.salary_commitment.toLocaleString('pt-BR')}% da média salarial.`);
  if (m.spending_average) notes.push(`Neste mês, os gastos estão ${Math.abs(Math.round((m.spending - m.spending_average) / m.spending_average * 100))}% ${m.spending >= m.spending_average ? 'acima ou na média' : 'abaixo da média'} dos seis meses.`);
  return notes.length ? `<section class="panel"><h2>Observações do período</h2><div class="item-list">${notes.map(n => `<div class="list-item">${escape(n)}</div>`).join('')}</div></section>` : '';
}
function cashChart() {
  const points = state.metrics?.month === month ? state.metrics.series : Array.from({ length: 6 }, (_, i) => {
    const m = shiftMonth(month, i - 5), s = summary(m);
    return { month: m, income: s.income, spending: s.spending };
  });
  const max = Math.max(100, ...points.flatMap(p => [p.income, p.spending]));
  const step = Math.ceil(max / 4 / 10000) * 10000;
  const ceiling = step * 4;
  const axis = Array.from({ length: 5 }, (_, i) => `<span>${i === 4 ? '0' : 'R$ ' + ((4 - i) * step / 100).toLocaleString('pt-BR')}</span>`).join('');
  const bars = points.map(p => `<div class="bar-group">
    <div class="bar-pair">
      <span class="bar income" tabindex="0" data-tooltip="Receitas: ${money(p.income)}" aria-label="${escape(monthLabel(p.month))}, receitas ${money(p.income)}" style="height:${p.income / ceiling * 100}%"></span>
      <span class="bar spending" tabindex="0" data-tooltip="Gastos previstos: ${money(p.spending)}" aria-label="${escape(monthLabel(p.month))}, gastos ${money(p.spending)}" style="height:${p.spending / ceiling * 100}%"></span>
    </div><span class="bar-label">${monthLabel(p.month, true)}</span>
  </div>`).join('');
  return `<section class="panel chart-panel"><div class="panel-heading"><div><h2>Fluxo mensal</h2><p>Receitas e gastos nos últimos 6 meses</p></div></div>
    <div class="legend"><span><i class="dot income"></i> Receitas</span><span><i class="dot spending"></i> Gastos</span></div>
    <div class="chart" role="img" aria-label="Fluxo mensal. ${points.map(p => escape(monthLabel(p.month) + ': receitas ' + money(p.income) + ', gastos ' + money(p.spending))).join('; ')}">
      <div class="chart-axis">${axis}</div><div class="chart-plot"><div class="gridlines"></div><div class="bars">${bars}</div></div>
    </div></section>`;
}
function categoryChart() {
  const rows = competenceRowsForMonth(month), totals = state.metrics?.month === month ? state.metrics.categories :
    state.categories.map(c => ({ ...c, amount: rows.filter(r => r.expense.categoryId === c.id).reduce((n, r) => n + r.amount, 0) })).filter(c => c.amount > 0).sort((a, b) => b.amount - a.amount);
  const total = totals.reduce((n, c) => n + c.amount, 0);
  let angle = 0;
  const gradient = totals.map(c => { const start = angle; angle += c.amount / total * 360; return `${c.color} ${start}deg ${angle}deg`; }).join(', ');
  return `<section class="panel category-panel"><div class="panel-heading"><div><h2>Por categoria</h2><p>Distribuição dos gastos no mês</p></div></div>
    <div class="donut-wrap"><div class="donut" style="background:${total ? 'conic-gradient(' + gradient + ')' : '#e3e9e5'}"><div><small>Total</small><strong>${money(total)}</strong></div></div></div>
    <div class="category-legend">${totals.length ? totals.map(c => `<div tabindex="0" data-tooltip="${escape(c.name)} · ${money(c.amount)}"><span><i class="dot" style="background:${c.color}"></i>${escape(c.name)}</span><strong>${Math.round(c.amount / total * 100)}%</strong></div>`).join('') : '<p class="muted">Sem gastos neste mês.</p>'}</div>
  </section>`;
}
function expenseTable(rows, recent = false) {
  if (!rows.length) return '<div class="empty">Nenhum gasto encontrado neste período.</div>';
  return `<div class="table-scroll"><table><thead><tr><th>Descrição</th><th>Categoria</th><th>${rows[0].competence ? 'Competência' : rows[0].purchase ? 'Compra' : 'Vencimento'}</th><th>Valor</th><th>Status</th><th><span class="sr-only">Ações</span></th></tr></thead>
    <tbody>${rows.map(r => {
      const c = category(r.expense.categoryId);
      const editableQuantity = !r.expense.id.startsWith('split-') &&
        !r.expense.installments.some(part => part.paid > 0) &&
        !state.splits.some(split => split.expenseId === r.expense.id);
      return `<tr><td><div class="description-cell"><span class="category-icon" style="--category-color:${c.color}">${icon(c.icon, 19)}</span>
        <span class="expense-description"><strong>${escape(r.expense.description)}${r.expense.isFixed ? ' <span class="fixed-badge">Fixo</span>' : ''}</strong>
        <small>${escape(cardName(r.expense.cardId))}${r.expense.installments.length > 1 ? ' · ' + (r.purchase ? r.expense.installments.length : r.number + '/' + r.expense.installments.length) + ' parcelas' : ''}</small>
        <small>${r.expense.quantity || 1} × ${money(r.expense.unitAmount || r.expense.total)} = ${money(r.expense.total)}</small>
        <span class="quantity-control" aria-label="Multiplicador de ${escape(r.expense.description)}">
          <button type="button" data-action="quantity-step" data-step="-1" data-id="${escape(r.expense.id)}" aria-label="Diminuir quantidade" ${!editableQuantity || (r.expense.quantity || 1) <= 1 ? 'disabled' : ''}>−</button>
          <input type="number" min="1" max="1000" step="1" value="${r.expense.quantity || 1}" data-quantity-for="${escape(r.expense.id)}" aria-label="Quantidade de ${escape(r.expense.description)}" ${editableQuantity ? '' : 'disabled'}>
          <button type="button" data-action="quantity-step" data-step="1" data-id="${escape(r.expense.id)}" aria-label="Aumentar quantidade" ${editableQuantity ? '' : 'disabled'}>+</button>
          <button type="button" data-action="quantity-save" data-id="${escape(r.expense.id)}" ${editableQuantity ? '' : 'disabled'}>Aplicar</button>
        </span></span></div></td>
        <td data-label="Categoria">${escape(c.name)}</td><td data-label="${r.competence ? 'Competência' : r.purchase ? 'Compra' : 'Vencimento'}">${r.competence ? monthLabel(month) : dateLabel(r.purchase ? r.expense.date : r.due)}</td><td class="amount" data-label="Valor">${money(r.amount)}</td>
        <td data-label="Status"><span class="status ${r.status.toLowerCase()}">${r.status}</span></td>
        <td><button class="icon-button" data-action="${r.expense.id.startsWith('split-') ? 'split-detail' : 'expense-detail'}" data-id="${escape(r.expense.id.startsWith('split-') ? r.expense.id.slice(6) : r.expense.id)}" data-number="${r.number}" aria-label="Detalhes de ${escape(r.expense.description)}">${icon('right', 17)}</button></td></tr>`;
    }).join('')}</tbody></table></div>`;
}
function sortedRows() { return rowsForMonth(month).sort((a, b) => b.due.localeCompare(a.due)); }
function cardDeck() {
  const cards = state.cards.filter(c => !c.archived_at);
  if (!cards.length) return '';
  const entries = cards.map((c, i) => {
    const rows = competenceRowsForMonth(month).filter(r => r.expense.cardId === c.id);
    const total = rows.reduce((n, r) => n + r.amount, 0);
    const open = rows.reduce((n, r) => n + r.amount - r.paid, 0);
    const consumed = state.expenses.filter(e => e.cardId === c.id)
      .reduce((n, e) => n + e.installments.reduce((sum, p) => sum + p.amount - p.paid, 0), 0);
    const limitInfo = c.limit == null ? 'Limite não informado' :
      `Disponível ${money(c.limit - consumed)} · Comprometido ${money(consumed)}`;
    const active = c.id === (cards.some(card => card.id === selectedDeckCard) ? selectedDeckCard : cards[0].id);
    return { c, i, total, open, limitInfo, active };
  });
  return `<section class="panel deck-panel">
    <div class="panel-heading"><h2>Carteira de cartões</h2>${link('/cartoes', 'Ver cartões')}</div>
    <div class="deck" aria-label="Cartões da carteira" style="--deck-count:${cards.length}">
      <div class="deck-stack">${entries.map(({ c, i, active }) => `
        <article class="deck-card ${active ? 'active' : ''}" data-deck-card="${escape(c.id)}" style="--deck-index:${i};--card-color:${escape(c.color || '#166b50')}">
          <button type="button" class="deck-card-head" data-action="select-deck-card" aria-expanded="${active}" aria-controls="deck-details-${escape(c.id)}">${icon('card', 22)} <strong>${escape(c.name)}</strong><span>${escape(c.issuer)}</span></button>
        </article>`).join('')}</div>
      ${entries.map(({ c, total, open, limitInfo, active }) => `
          <div class="deck-card-details" data-deck-detail="${escape(c.id)}" id="deck-details-${escape(c.id)}" style="--card-color:${escape(c.color || '#166b50')}" ${active ? '' : 'hidden'}><strong class="deck-feature-title">${escape(c.name)}</strong><span>Fatura de ${monthLabel(month)}</span>
            <strong class="deck-money" data-count="${total}" data-count-key="deck-${escape(c.id)}">${money(total)}</strong>
            <small>Fatura em aberto ${money(open)} · Fecha ${c.closing} · Vence ${c.due}</small>
            <small>${limitInfo}</small>
            <button class="deck-link" data-action="card-detail" data-id="${escape(c.id)}">Ver fatura →</button>
          </div>`).join('')}
    </div>
  </section>`;
}
function showDeckCard(card) {
  const deck = card?.closest('.deck');
  if (!deck) return;
  deck.querySelectorAll('.deck-card').forEach(item => {
    const active = item === card;
    item.classList.toggle('active', active);
    item.querySelector('.deck-card-head').setAttribute('aria-expanded', String(active));
  });
  deck.querySelectorAll('.deck-card-details').forEach(detail => { detail.hidden = detail.dataset.deckDetail !== card.dataset.deckCard; });
}
function restoreDeckCard(deck) {
  const cards = Array.from(deck.querySelectorAll('.deck-card'));
  showDeckCard(cards.find(card => card.dataset.deckCard === selectedDeckCard) || cards[0]);
}
function dashboard() {
  return heading('Visão geral', 'Acompanhe sua saúde financeira em um só lugar.', monthControl() + button('Novo gasto', 'new-expense')) +
    `<div class="dashboard-summary">${kpis()}${cardDeck()}</div>` + alertsPanel() + insightCards() + `<div class="chart-grid">${cashChart()}${categoryChart()}</div>
    <section class="panel recent"><div class="panel-heading"><div><h2>Compras do mês</h2><p>Gastos pela data da compra</p></div>${link('/gastos', 'Ver todos')}</div>
    ${expenseTable(purchasesForMonth(month).slice(0, 5), true)}</section>`;
}
function futureCardPanel() {
  const rows = futureCardRows().slice(0, 5);
  if (!rows.length) return '';
  return `<section class="panel"><div class="panel-heading"><div><h2>Próximas parcelas de cartões</h2>
    <p>Compras com vencimento após o mês selecionado.</p></div>${link('/cartoes', 'Ver cartões')}</div>
    ${expenseTable(rows)}</section>`;
}
function futureCardRows() {
  return state.expenses.filter(e => e.cardId).flatMap(e => e.installments
    .filter(p => p.due.slice(0, 7) > month)
    .map(p => ({ ...p, expense: e, status: p.paid === p.amount ? 'Pago' : p.paid ? 'Parcial' : 'Pendente' })))
    .sort((a, b) => a.due.localeCompare(b.due));
}
function alertsPanel() {
  if (!state.alerts?.length) return '';
  const labels = { closing: 'Fechamento de fatura', due: 'Vencimento de fatura', installment: 'Parcela em aberto' };
  return `<section class="panel"><div class="panel-heading"><div><h2>Alertas próximos</h2>
    <p>Próximos três dias e parcelas vencidas.</p></div></div><div class="item-list">
    ${state.alerts.map(a => `<div class="list-item"><span><strong>${escape(a.name)}</strong>
      <small>${labels[a.type]} · ${dateLabel(a.date)}</small></span>
      ${a.expense_id ? `<button class="quiet" data-action="expense-detail" data-id="${escape(a.expense_id)}" data-number="${a.number}">Ver parcela</button>` : ''}</div>`).join('')}
    </div></section>`;
}
function filteredRows() {
  const rows = expenseScope === 'all' ? installmentRows().sort((a, b) => b.due.localeCompare(a.due)) :
    competenceRowsForMonth(month).map(r => ({ ...r, competence: true }));
  return rows.filter(r => (!filters.search || r.expense.description.toLowerCase().includes(filters.search.toLowerCase())) &&
    (!filters.category || r.expense.categoryId === filters.category) && (!filters.card || r.expense.cardId === filters.card) &&
    (!filters.status || r.status === filters.status));
}
function expenseResults() {
  const rows = filteredRows();
  const total = rows.reduce((n, r) => n + r.amount, 0);
  return `<div class="result-count">${rows.length} lançamento(s) · <strong>${money(total)}</strong></div>${expenseTable(rows)}`;
}
function setExpenseScope(scope) {
  expenseScope = scope;
  document.querySelectorAll?.('[data-action="scope-month"], [data-action="scope-all"]').forEach(el =>
    el.setAttribute('aria-pressed', String(el.dataset.action === 'scope-' + scope)));
  const results = $('#expense-results');
  if (results) results.innerHTML = expenseResults();
  animateCounts();
}
function expenses() {
  return heading('Gastos', 'Consulte compras pela data da compra.', monthControl() + button('Novo gasto', 'new-expense')) +
    `<section class="panel filters"><h2>Filtrar lançamentos</h2>
      <div class="scope-control"><button class="quiet" data-action="scope-month" aria-pressed="${expenseScope === 'month'}">Competência do mês</button>
      <button class="quiet" data-action="scope-all" aria-pressed="${expenseScope === 'all'}">Todas as parcelas por vencimento</button></div><div class="filter-grid">
      <label>Buscar<input id="search-filter" placeholder="Descrição do gasto" value="${escape(filters.search)}"></label>
      <label>Categoria<select id="category-filter">${option('', 'Todas', filters.category)}${state.categories.map(c => option(c.id, c.name, filters.category)).join('')}</select></label>
      <label>Cartão<select id="card-filter">${option('', 'Todos', filters.card)}${state.cards.map(c => option(c.id, c.name, filters.card)).join('')}</select></label>
      <label>Status<select id="status-filter">${['', 'Pendente', 'Parcial', 'Pago'].map(s => option(s, s || 'Todos', filters.status)).join('')}</select></label>
    </div><button class="quiet" data-action="clear-filters">Limpar filtros</button></section>
    <section class="panel" id="expense-results">${expenseResults()}</section>`;
}
function cards() {
  return heading('Cartões', 'Acompanhe cartões e compromissos por ciclo.', monthControl() + button('Novo cartão', 'new-card')) +
    `<div class="card-grid">${state.cards.map(c => {
      const purchases = competenceRowsForMonth(month).filter(r => r.expense.cardId === c.id);
      const amount = purchases.reduce((n, r) => n + r.amount, 0);
      const paid = purchases.reduce((n, r) => n + r.paid, 0);
      return `<article class="panel card-tile"><div class="card-visual" style="--card-color:${escape(c.color || '#166b50')}">${icon('card', 27)}<span>${escape(c.issuer)}</span><strong>${escape(c.name)}</strong><small>•••• ${escape(c.lastFour || '----')}</small></div>
        <div class="card-info"><span>Fatura de ${monthLabel(month)}</span><strong>${money(amount)}</strong><p>Em aberto ${money(amount - paid)} · Fecha dia ${c.closing} · Vence dia ${c.due}</p>
        <button class="quiet" data-action="card-detail" data-id="${escape(c.id)}">Ver fatura ${icon('right', 15)}</button>
        <button class="quiet" data-action="edit-card" data-id="${escape(c.id)}">Personalizar</button>
        <button class="quiet" data-action="delete-card" data-id="${escape(c.id)}">Excluir</button>
        ${c.archived_at ? `<button class="quiet" data-action="restore-card" data-id="${escape(c.id)}">Restaurar</button>` : ''}
        ${c.archived_at ? '<span>Arquivado</span>' : ''}</div></article>`;
    }).join('') || '<div class="panel empty">Nenhum cartão cadastrado.</div>'}</div>`;
}
function divisions() {
  const s = summary(month);
  return heading('Divisões', 'Controle cotas e acertos com outras pessoas.', button('Nova divisão', 'new-split')) +
    `<div class="two-grid">${kpi('A receber', s.receivable, 'income', 'green', 'Saldo aberto')}
      ${kpi('A pagar', s.payable, 'up', 'orange', 'Saldo aberto')}</div>
    <section class="panel"><div class="panel-heading"><div><h2>Despesas compartilhadas</h2><p>Cotas e histórico de acertos</p></div></div>
    <div class="item-list">${state.splits.map(d => `<button class="list-item" data-action="split-detail" data-id="${escape(d.id)}">
      <span class="category-icon" style="--category-color:#5866b3">${icon('users')}</span>
      <span><strong>${escape(d.description)}</strong><small>${dateLabel(d.date)} · Pago por ${escape(contactName(d.payer))}</small></span>
      <b>${money(d.total)}</b>${icon('right', 16)}</button>`).join('') || '<div class="empty">Nenhuma divisão registrada.</div>'}</div></section>
    <section class="panel"><div class="panel-heading"><div><h2>Participantes</h2><p>Contatos locais para os rateios</p></div>
      ${button('Novo contato', 'new-contact')}</div><div class="chips">${state.contacts.map(c => `<span class="chip">${escape(c.name)}${c.archived_at ? ' · Arquivado' : ''}
      <button class="quiet" data-action="edit-contact" data-id="${escape(c.id)}">Editar</button>
      <button class="quiet" data-action="${c.archived_at ? 'restore-contact' : 'archive-contact'}" data-id="${escape(c.id)}">${c.archived_at ? 'Restaurar' : 'Arquivar'}</button></span>`).join('') || 'Nenhum contato.'}</div></section>`;
}
function incomes() {
  const items = state.incomes.filter(i => i.date.startsWith(month)).sort((a, b) => b.date.localeCompare(a.date));
  const metrics = state.metrics?.month === month ? state.metrics : null;
  const average = metrics?.salary_average ?? 0, months = metrics?.salary_months ?? 0;
  return heading('Receitas', 'Registre ganhos e acompanhe a média salarial.', monthControl() + button('Nova receita', 'new-income')) +
    `<div class="two-grid">${kpi('Receitas do mês', summary(month).income, 'income', 'green', 'Entradas registradas')}
    ${kpi('Média salarial', average, 'chart', 'purple', `Somente salários · ${months} mês(es) com dados`)}</div>
    <section class="panel"><div class="panel-heading"><div><h2>Receitas do mês</h2><p>Valores recebidos no período</p></div></div>
    <div class="item-list">${items.map(i => `<div class="list-item"><span class="category-icon" style="--category-color:#16856d">${icon('income')}</span>
      <span><strong>${escape(i.description)}</strong><small>${dateLabel(i.date)} · ${i.type === 'salary' ? 'Salário' : 'Outra receita'}</small></span><b>${money(i.amount)}</b>
      <button class="quiet" data-action="edit-income" data-id="${escape(i.id)}">Editar</button>
      <button class="quiet" data-action="cancel-income" data-id="${escape(i.id)}">Cancelar</button></div>`).join('') || '<div class="empty">Nenhuma receita neste mês.</div>'}</div></section>
    <section class="panel"><h2>Simular limite de gastos</h2><p class="muted">Percentual sobre a média salarial acumulada.</p>
    <label class="simulation">Percentual (%) <input id="limit-percent" type="number" min="0" max="100" value="30" data-average="${average}" data-spending="${metrics?.spending || 0}" data-months="${months}"></label>
    <div id="limit-result" class="result-count">${months ? limitText(30, average, metrics.spending) : 'Sem salários registrados.'}</div></section>
    <section class="panel"><div class="panel-heading"><div><h2>Histórico de folhas salariais</h2>
      <p>Usado apenas na média salarial. Não cria receitas no mês.</p></div>${button('Adicionar folha', 'new-salary')}</div>
      <div class="item-list">${state.salary.map(s => `<div class="list-item"><span><strong>${monthLabel(s.month)}</strong>
        <small>${s.has_document ? 'PDF disponível' : 'Sem PDF'}</small></span><b>${money(s.amount_cents)}</b>
        ${s.has_document ? `<a class="quiet" href="/api/v1/salary-history/${escape(s.id)}/document">Abrir PDF</a>` : ''}
        <button class="quiet" data-action="edit-salary" data-id="${escape(s.id)}">Editar</button>
        <button class="quiet" data-action="delete-salary" data-id="${escape(s.id)}">Excluir</button></div>`).join('') || '<div class="empty">Nenhuma folha histórica cadastrada.</div>'}</div></section>`;
}
function limitText(percent, average, spending) {
  const limit = Math.round(average * percent / 100);
  return 'Limite estimado: ' + money(limit) + ' · Diferença para os gastos previstos: ' + money(limit - spending);
}
function indicators() {
  const rows = competenceRowsForMonth(month);
  const totals = state.cards.map(c => ({ name: c.name, amount: rows.filter(r => r.expense.cardId === c.id).reduce((n, r) => n + r.amount, 0) }));
  totals.push({ name: 'Sem cartão', amount: rows.filter(r => !r.expense.cardId).reduce((n, r) => n + r.amount, 0) });
  return heading('Indicadores', 'Explore a evolução e a distribuição dos seus gastos.', monthControl()) +
    insightCards() + `<div class="chart-grid">${cashChart()}${categoryChart()}</div>
    ${averageChart()}${observations()}${averageDistribution()}
    <section class="panel"><div class="panel-heading"><div><h2>Gastos por cartão</h2><p>Valores previstos no mês selecionado</p></div></div>
    <div class="item-list">${totals.sort((a, b) => b.amount - a.amount).map(t => `<div class="list-item"><span class="category-icon" style="--category-color:#5866b3">${icon('card')}</span><span><strong>${escape(t.name)}</strong>
      <span class="horizontal-track"><i style="width:${t.amount / Math.max(1, ...totals.map(x => x.amount)) * 100}%"></i></span></span><b>${money(t.amount)}</b></div>`).join('')}</div></section>`;
}
function averageDistribution() {
  const m = state.metrics?.month === month ? state.metrics : null;
  if (!m) return '';
  const panel = (title, items) => `<section class="panel"><h2>${title}</h2><p class="muted">Média mensal dos seis meses até o período selecionado.</p>
    <div class="item-list">${items.map(i => `<div class="list-item"><span><strong>${escape(i.name)}</strong></span><b>${money(i.amount)}</b></div>`).join('') || '<div class="empty">Sem gastos no período.</div>'}</div></section>`;
  return `<div class="chart-grid average-charts">${panel('Média por categoria', m.category_averages || [])}${panel('Média por cartão', m.card_averages || [])}</div>`;
}
function averageChart() {
  const points = state.metrics?.month === month ? state.metrics.series : [];
  if (!points.length) return '';
  const ceiling = Math.max(1, ...points.flatMap(p => [p.salary, p.salary_average, p.spending, state.metrics.spending_average]));
  const chart = (title, description, first, second, labels) => `<section class="panel"><h2>${title}</h2><p class="muted">${description}</p>
    <div class="legend"><span><i class="dot income"></i> ${labels[0]}</span><span><i class="dot spending"></i> ${labels[1]}</span></div>
    <div class="mini-chart">${points.map(p => {
      const a = p[first] || 0, b = second === 'spending_average' ? state.metrics.spending_average : p[second] || 0;
      return `<div class="mini-column"><div class="mini-pair">
        <i class="bar income" tabindex="0" data-tooltip="${labels[0]}: ${money(a)}" style="height:${a / ceiling * 100}%"></i>
        <i class="bar spending" tabindex="0" data-tooltip="${labels[1]}: ${money(b)}" style="height:${b / ceiling * 100}%"></i></div>
        <small>${monthLabel(p.month, true)}</small></div>`;
    }).join('')}</div></section>`;
  return `<div class="chart-grid average-charts">
    ${chart('Evolução salarial', 'Salário mensal e média acumulada até cada mês.', 'salary', 'salary_average', ['Salário', 'Média'])}
    ${chart('Gastos e média', 'Gastos previstos e média dos seis meses exibidos.', 'spending', 'spending_average', ['Gastos', 'Média'])}
    </div>`;
}
function settings() {
  return heading('Configurações', 'Organize categorias e acompanhe o histórico de alterações.') +
    `<section class="panel"><div class="panel-heading"><div><h2>Categorias</h2><p>Classifique seus gastos</p></div>${button('Nova categoria', 'new-category')}</div>
    <div class="chips">${state.categories.map(c => `<span class="chip"><i class="dot" style="background:${c.color}"></i>${escape(c.name)}${c.archived_at ? ' · Arquivada' : ''}
      <button class="quiet" data-action="edit-category" data-id="${escape(c.id)}">Editar</button>
      <button class="quiet" data-action="${c.archived_at ? 'restore-category' : 'archive-category'}" data-id="${escape(c.id)}">${c.archived_at ? 'Restaurar' : 'Arquivar'}</button></span>`).join('')}</div></section>
    <section class="panel"><div class="panel-heading"><div><h2>Exportação local</h2><p>A exportação contém os dados carregados nesta sessão.</p></div>
    ${button('Exportar JSON', 'export', 'download')}</div><p class="muted">Os dados são salvos no banco local.</p></section>
    <section class="panel"><div class="panel-heading"><div><h2>Histórico de alterações</h2><p>Últimos 200 eventos da sua conta</p></div></div>
    <div id="audit-list" class="muted">Carregando histórico…</div></section>
    <section class="panel"><div class="panel-heading"><div><h2>Preferências</h2>
      <p>Fuso usado nos alertas · ${escape(state.user.timezone || 'America/Sao_Paulo')}</p></div>
      <button class="quiet" data-action="preferences">Alterar fuso</button></div></section>`;
}
function render() {
  if (!state.user) return;
  try { sessionStorage.setItem('mycoins-selected-month', month); } catch {}
  navigation();
  const now = new Date();
  const todayEl = $('#today-indicator');
  if (todayEl) {
    const parts = new Intl.DateTimeFormat('pt-BR', { day: '2-digit', month: 'long', year: '2-digit' }).formatToParts(now);
    const part = type => parts.find(item => item.type === type)?.value || '';
    todayEl.dateTime = dateString(now);
    todayEl.textContent = `${part('day')}/${part('month').toLowerCase()}/${part('year')}`;
    todayEl.title = new Intl.DateTimeFormat('pt-BR', { dateStyle: 'full' }).format(now);
  }
  const views = { '/': dashboard, '/gastos': expenses, '/cartoes': cards, '/divisoes': divisions, '/receitas': incomes, '/indicadores': indicators, '/configuracoes': settings };
  main.innerHTML = views[route]();
  animateCounts();
  document.title = `${pages.find(p => p[0] === route)[1]} · MyCoins`;
  if (route === '/configuracoes') loadAudit();
}
async function loadAudit() {
  try {
    const events = await request('audit'), list = $('#audit-list');
    if (list) list.innerHTML = events.map(e => `<div class="list-item"><span><strong>${escape(e.action)} · ${escape(e.entity_type)}</strong><small>${escape(new Date(e.occurred_at).toLocaleString('pt-BR'))}</small></span></div>`).join('') || 'Nenhuma alteração registrada.';
  } catch (error) { if ($('#audit-list')) $('#audit-list').textContent = error.message; }
}
function navigate(path) {
  route = path;
  history.pushState({}, '', path);
  render();
  window.scrollTo(0, 0);
}

const field = (label, name, type = 'text', value = '', attrs = '') => `<label>${label}
  <input name="${name}" type="${type}" value="${escape(value)}" ${attrs}></label>`;
const moneyField = (label, value = '') => field(label, 'amount', 'text', value,
  'required inputmode="decimal" autocomplete="off" placeholder="0,00"');
const selectField = (label, name, options) => `<label>${label}<select name="${name}">${options}</select></label>`;
function openModal(title, body, kind = '') {
  modalKind = kind;
  dialog.innerHTML = `<div class="modal-heading"><h2 id="modal-title">${title}</h2>
    <button class="icon-button" data-action="close-modal" aria-label="Fechar">${icon('close')}</button></div>${body}`;
  if (!dialog.open) dialog.showModal();
  animateCounts();
}
function formModal(title, kind, fields, submitLabel = 'Salvar') {
  openModal(title, `<form class="modal-form" id="modal-form" method="post">${fields}
    <p class="form-error" role="alert" hidden></p>
    <div class="modal-actions"><button type="button" class="quiet" data-action="close-modal">Cancelar</button>
    <button class="button primary" type="submit">${icon('check', 17)} ${submitLabel}</button></div></form>`, kind);
}
function expenseForm(e = null) {
  const quantity = e?.quantity || 1;
  formModal(e ? 'Editar gasto' : 'Novo gasto', e ? 'expense-edit' : 'expense',
    (e ? `<input type="hidden" name="id" value="${escape(e.id)}">` : '') +
    field('Descrição', 'description', 'text', e?.description || '', 'required maxlength="100" placeholder="Ex. Supermercado"') +
    moneyField(quantity > 1 ? 'Valor por unidade (R$)' : 'Valor do gasto (R$)', e ? ((e.unitAmount || e.total) / 100).toFixed(2).replace('.', ',') : '') +
    field('Data da compra', 'date', 'date', e?.date || dateString(today), 'required') +
    selectField('Categoria', 'category', state.categories.filter(c => !c.archived_at).map(c => option(c.id, c.name, e?.categoryId)).join('')) +
    selectField('Cartão', 'card', option('', 'Sem cartão', e?.cardId) + state.cards.filter(c => !c.archived_at).map(c => option(c.id, c.name, e?.cardId)).join('')) +
    `<div class="purchase-options">` +
    field('Parcelas', 'count', 'number', e?.installments.length || 1, 'required min="1" max="360" step="1"') +
    `<input type="hidden" name="quantity" value="${quantity}">` +
    `<label class="check-line fixed-expense-option"><input type="checkbox" name="isFixed" ${e?.isFixed ? 'checked' : ''}> Gasto fixo mensal</label>` +
    (!e ? `<label class="check-line fixed-expense-option"><input type="checkbox" name="withDivision"> Dividir este gasto</label>` : '') +
    `</div>` +
    '<div class="preview" id="expense-preview">Informe o valor para ver a prévia.</div>' +
    (!e ? inlineDivisionFields() : ''));
}
function inlineDivisionFields() {
  const people = [{ id: 'self', name: 'Você' }, ...state.contacts.filter(c => !c.archived_at)];
  return `<div id="inline-division" hidden>
      <p class="muted">Você é o pagador. Selecione os participantes da divisão.</p>
      ${selectField('Tipo de divisão', 'mode', option('equal', 'Igualitária') + option('fixed', 'Valor fixo') + option('percent', 'Percentual'))}
      <div id="inline-people">${people.map(p => inlinePerson(p.id, p.name, p.id === 'self')).join('')}</div>
      <button type="button" class="quiet" data-action="add-inline-person">+ Novo participante</button>
      <div class="preview" id="split-preview">Selecione pelo menos duas pessoas.</div>
    </div>`;
}
function inlinePerson(id, name, checked = false, isNew = false) {
  return `<div class="participant-field">
    <label class="check-line"><input type="checkbox" name="people" value="${escape(id)}" ${checked ? 'checked' : ''}> ${isNew ? 'Novo participante' : escape(name)}</label>
    ${isNew ? field('Nome', 'person-name-' + id, 'text', '', 'required maxlength="60"') : ''}
    <input class="share-input" type="text" inputmode="decimal" name="share-${escape(id)}" aria-label="Cota" hidden disabled>
  </div>`;
}
function cardForm(c = null) {
  formModal(c ? 'Personalizar cartão' : 'Novo cartão', c ? 'card-edit' : 'card',
    (c ? `<input type="hidden" name="id" value="${escape(c.id)}">` : '') +
    field('Nome', 'name', 'text', c?.name || '', 'required maxlength="60"') +
    field('Emissor', 'issuer', 'text', c?.issuer || '', 'maxlength="30"') +
    field('Últimos quatro dígitos', 'lastFour', 'text', c?.lastFour || '', 'pattern="[0-9]{4}" maxlength="4"') +
    field('Cor do cartão', 'color', 'color', c?.color || '#166b50') +
    field('Limite total (R$) · opcional', 'limit', 'text', c?.limit == null ? '' : (c.limit / 100).toFixed(2).replace('.', ','), 'inputmode="decimal" placeholder="Ex.: 5.000,00"') +
    `<div class="color-swatches" aria-label="Cores rápidas">${['#ff6600', '#d71920', '#166b50', '#172554', '#7c3aed', '#222222'].map(color =>
      `<button type="button" class="color-swatch" data-action="card-swatch" data-color="${color}" style="background-color:${color}" aria-label="Cor ${color}"></button>`).join('')}</div>` +
    `<div id="card-color-preview" class="color-preview" style="background-color:${escape(c?.color || '#166b50')}">Prévia da cor</div>` +
    field('Dia de fechamento', 'closing', 'number', c?.closing || 25, 'required min="1" max="31" step="1"') +
    field('Dia de vencimento', 'due', 'number', c?.due || 5, 'required min="1" max="31" step="1"'));
}
function salaryForm(s = null) {
  formModal(s ? 'Editar folha salarial' : 'Adicionar folha salarial', 'salary',
    (s ? `<input type="hidden" name="id" value="${escape(s.id)}">` : '') +
    field('Mês da folha', 'month', 'month', s?.month || month, 'required') +
    field('Salário líquido (R$)', 'amount', 'number', s ? (s.amount_cents / 100).toFixed(2) : '', 'required min="0.01" step="0.01"') +
    field('PDF opcional (até 5 MB)', 'document', 'file', '', 'accept="application/pdf,.pdf"') +
    (s?.has_document ? '<p class="muted">Sem novo arquivo, o PDF atual será mantido.</p>' : ''));
}
function incomeForm(i = null) {
  formModal(i ? 'Editar receita' : 'Nova receita', i ? 'income-edit' : 'income',
    (i ? `<input type="hidden" name="id" value="${escape(i.id)}">` : '') +
    field('Descrição', 'description', 'text', i?.description || '', 'required maxlength="100"') +
    field('Valor (R$)', 'amount', 'number', i ? (i.amount / 100).toFixed(2) : '', 'required min="0.01" step="0.01"') +
    field('Data de recebimento', 'date', 'date', i?.date || dateString(today), 'required') +
    selectField('Tipo', 'type', option('salary', 'Salário', i?.type) + option('other', 'Outra receita', i?.type)));
}
function nameForm(kind, item) {
  formModal('Editar ' + (kind === 'category' ? 'categoria' : 'contato'), kind + '-edit',
    `<input type="hidden" name="id" value="${escape(item.id)}">` +
    field('Nome', 'name', 'text', item.name, 'required maxlength="60"'));
}
function splitForm() {
  const people = [{ id: 'self', name: 'Você' }, ...state.contacts.filter(c => !c.archived_at)];
  formModal('Nova divisão', 'split',
    field('Descrição', 'description', 'text', '', 'required maxlength="100"') +
    field('Valor total (R$)', 'amount', 'number', '', 'required min="0.01" step="0.01"') +
    field('Data', 'date', 'date', dateString(today), 'required') +
    selectField('Quem pagou?', 'payer', people.map(p => option(p.id, p.name)).join('')) +
    selectField('Vincular a gasto existente (opcional)', 'expense', option('', 'Sem vínculo') + state.expenses.map(e => option(e.id, e.description)).join('')) +
    selectField('Divisão', 'mode', option('equal', 'Igualitária') + option('fixed', 'Valor fixo') + option('percent', 'Percentual')) +
    `<div><label>Participantes</label>${people.map(p => `<div class="participant-field">
      <label class="check-line"><input type="checkbox" name="people" value="${escape(p.id)}" checked> ${escape(p.name)}</label>
      <input class="share-input" type="number" min="0" step="0.01" name="share-${escape(p.id)}" aria-label="Cota de ${escape(p.name)}" hidden disabled>
    </div>`).join('')}</div>` + '<div class="preview" id="split-preview">Informe o valor total.</div>');
}
function formData() { return new FormData($('#modal-form')); }
function splitPreview(data) {
  const unit = cents(data.get('amount')), quantity = Number(data.get('quantity') || 1);
  const total = unit * quantity, people = data.getAll('people'), mode = data.get('mode');
  if (!Number.isSafeInteger(total) || total <= 0 || !people.length) return null;
  let amounts;
  if (mode === 'equal') amounts = splitCents(total, people.length);
  else if (mode === 'fixed') {
    amounts = people.map(p => cents(data.get('share-' + p)));
    if (amounts.some(v => !Number.isSafeInteger(v) || v <= 0) || amounts.reduce((a, b) => a + b, 0) !== total) return null;
  } else {
    const bps = people.map(p => cents(data.get('share-' + p)));
    if (bps.some(v => !Number.isSafeInteger(v) || v <= 0) || bps.reduce((a, b) => a + b, 0) !== 10000) return null;
    amounts = bps.map(v => Math.floor(total * v / 10000));
    let remainder = total - amounts.reduce((a, b) => a + b, 0);
    const order = bps.map((v, i) => ({ i, fraction: total * v % 10000 })).sort((a, b) => b.fraction - a.fraction || a.i - b.i);
    for (const { i } of order) if (remainder-- > 0) amounts[i]++;
  }
  return people.map((contact, i) => ({ contact, amount: amounts[i] }));
}
function updatePreview() {
  if (!dialog.open || !$('#modal-form')) return;
  const data = formData();
  if (modalKind === 'expense' || modalKind === 'expense-edit') {
    const unit = cents(data.get('amount')), quantity = Number(data.get('quantity') || 1);
    const total = unit * quantity, count = Number(data.get('count'));
    $('#expense-preview').textContent = Number.isSafeInteger(unit) && unit > 0 && Number.isInteger(quantity) && quantity > 0 && quantity <= 1000 && Number.isSafeInteger(total) && total <= 1_000_000_000_000 && data.get('date') && Number.isInteger(count) && count > 0 && count <= 360 && total >= count
      ? `${quantity > 1 ? quantity + ' × ' + money(unit) + ' = ' + money(total) + ' · ' : ''}${count} parcela(s) · ${splitCents(total, count).map(money).slice(0, 3).join(' / ')}${count > 3 ? ' …' : ''} · Primeiro vencimento: ${dateLabel(makeExpense({date: data.get('date'), cardId: data.get('card'), total, count}).installments[0].due)}`
      : 'Informe um valor válido para a quantidade de parcelas.';
  }
  if (modalKind === 'card' || modalKind === 'card-edit') {
    $('#card-color-preview').style.backgroundColor = data.get('color');
  }
  if (modalKind === 'payment') {
    const part = state.expenses.find(e => e.id === data.get('id'))?.installments.find(p => p.number === Number(data.get('number')));
    const amount = cents(data.get('amount'));
    $('#payment-preview').textContent = part && Number.isSafeInteger(amount) && amount > 0 && amount <= part.amount - part.paid
      ? 'Após o pagamento, restará ' + money(part.amount - part.paid - amount) + '.'
      : 'Informe um valor entre R$ 0,01 e o saldo da parcela.';
  }
  const inline = modalKind === 'expense' && data.get('withDivision') === 'on';
  if (modalKind === 'expense') {
    const section = $('#inline-division');
    section.hidden = !inline;
    section.querySelectorAll('input, select').forEach(input => { input.disabled = !inline; });
  }
  if (modalKind === 'split' || inline) {
    const mode = formData().get('mode');
    dialog.querySelectorAll('.share-input').forEach(input => {
      const active = mode !== 'equal' && dialog.querySelector(`input[name="people"][value="${input.name.slice(6)}"]`).checked;
      input.hidden = !active;
      input.disabled = !active;
      input.placeholder = mode === 'percent' ? '%' : 'R$';
    });
    if (inline) dialog.querySelectorAll('[name^="person-name-"]').forEach(input => {
      const checked = dialog.querySelector(`input[name="people"][value="${input.name.slice(12)}"]`).checked;
      input.disabled = !checked;
      input.closest('label').hidden = !checked;
    });
    const shares = splitPreview(formData());
    $('#split-preview').textContent = shares && (!inline || shares.length >= 2) ? shares.map(s => {
      const name = s.contact.startsWith('new-') ? formData().get('person-name-' + s.contact) || 'Novo participante' : contactName(s.contact);
      return name + ': ' + money(s.amount);
    }).join(' · ')
      : 'Selecione participantes e confira os valores ou a soma de 100%.';
  }
  animateCounts();
}
function expenseDetail(id, number) {
  const expense = state.expenses.find(e => e.id === id);
  if (!expense) return;
  const part = expense.installments.find(p => p.number === number);
  if (!part) return;
  openModal(escape(expense.description), `<div class="modal-form">
    <p class="muted">${escape(category(expense.categoryId).name)} · ${escape(cardName(expense.cardId))}</p>
    <p>Total da compra <strong>${money(expense.total)}</strong></p>
    <p>Parcela ${number}/${expense.installments.length} · Vencimento ${dateLabel(part.due)}</p>
    <p>Saldo da parcela <strong>${money(part.amount - part.paid)}</strong></p>
    <label class="check-line"><input type="checkbox" data-fixed-expense="${escape(id)}" data-number="${number}" ${expense.isFixed ? 'checked' : ''}> Gasto fixo mensal</label>
    <div class="item-list">${expense.installments.map(p => `<button class="list-item" data-action="expense-detail" data-id="${escape(id)}" data-number="${p.number}"><span><strong>Parcela ${p.number}</strong><small>${dateLabel(p.due)} · Pago ${money(p.paid)}</small></span><b>${money(p.amount)}</b></button>`).join('')}</div>
    <h3>Pagamentos da parcela</h3><div id="payment-history" data-part="${escape(part.id)}" class="muted">Carregando…</div>
    <div class="modal-actions">${!expense.installments.some(p => p.paid) ? `<button class="quiet" data-action="edit-expense" data-id="${escape(id)}">Editar</button><button class="quiet" data-action="cancel-expense" data-id="${escape(id)}">Cancelar gasto</button>` : ''}
    ${part.paid < part.amount ? button('Registrar pagamento', 'pay', 'check', `data-id="${escape(id)}" data-number="${number}"`) : '<span class="status pago">Pago</span>'}</div>
    </div>`, 'detail');
  request('installments/' + part.id + '/payments').then(payments => {
    const el = $('#payment-history');
    if (!el || el.dataset.part !== part.id) return;
    el.innerHTML = payments.map(p => `<div class="list-item"><span>${dateLabel(p.paid_at)} · ${money(p.amount_cents)} ${p.reversed_at ? '(estornado)' : ''}</span>
      ${p.reversed_at ? '' : `<button class="quiet" data-action="reverse-payment" data-id="${escape(p.id)}" data-expense="${escape(id)}" data-number="${number}">Estornar</button>`}</div>`).join('') || 'Nenhum pagamento registrado.';
  }).catch(error => { if ($('#payment-history')?.dataset.part === part.id) $('#payment-history').textContent = error.message; });
}
function paymentForm(id, number) {
  const part = state.expenses.find(e => e.id === id)?.installments.find(p => p.number === number);
  if (!part) return;
  formModal('Registrar pagamento', 'payment',
    `<input type="hidden" name="id" value="${escape(id)}"><input type="hidden" name="number" value="${number}">` +
    `<p class="muted">Saldo atual: <strong>${money(part.amount - part.paid)}</strong></p>` +
    moneyField('Valor pago (R$)', ((part.amount - part.paid) / 100).toFixed(2).replace('.', ',')) +
    '<div class="preview" id="payment-preview"></div>' +
    field('Data do pagamento', 'date', 'date', dateString(today), 'required'));
}
function cardDetail(id) {
  const c = state.cards.find(card => card.id === id);
  if (!c) return;
  const purchases = competenceRowsForMonth(month).filter(r => r.expense.cardId === id);
  const purchaseTotal = purchases.reduce((n, r) => n + r.amount, 0);
  const rows = rowsForMonth(month).filter(r => r.expense.cardId === id);
  const open = rows.reduce((n, r) => n + r.amount - r.paid, 0);
  const selected = month;
  openModal(escape(c.name), `<section class="invoice-section">
    <h3>Fatura de ${monthLabel(selected)}</h3>
    <p class="muted">Competência pela data da compra · Total <strong>${money(purchaseTotal)}</strong></p>
    <div class="item-list">${purchases.map(r => `<button class="list-item" data-action="expense-detail" data-id="${escape(r.expense.id)}" data-number="${r.number}">
      <span><strong>${escape(r.expense.description)}</strong><small>Compra em ${dateLabel(r.expense.date)}${r.expense.installments.length > 1 ? ' · Parcela ' + r.number + '/' + r.expense.installments.length : ''} · ${r.status}</small></span><b>${money(r.amount)}</b>${icon('right', 16)}</button>`).join('') || '<div class="empty">Sem compras neste mês.</div>'}</div>
    </section>
    ${open ? `<div class="modal-actions">${button('Pagar vencimentos de ' + monthLabel(selected), 'pay-invoice', 'check', `data-id="${escape(id)}"`)}</div>` : ''}
    <h3>Histórico de pagamentos do ciclo</h3><div id="invoice-history" data-card="${escape(id)}" data-month="${selected}" class="muted">Carregando…</div>`, 'detail');
  request('cards/' + id + '/invoice/payments?month=' + selected).then(payments => {
    const el = $('#invoice-history');
    if (!el || el.dataset.card !== id || el.dataset.month !== selected) return;
    el.innerHTML = payments.map(p => `<div class="list-item"><span>${dateLabel(p.paid_at)} · ${money(p.amount_cents)}</span>
      ${p.has_receipt ? `<a class="quiet" href="/api/v1/cards/${escape(id)}/invoice/payments/${escape(p.id)}/receipt">Comprovante</a>` : ''}</div>`).join('') || 'Nenhum pagamento de fatura registrado.';
  }).catch(error => { if ($('#invoice-history')?.dataset.card === id) $('#invoice-history').textContent = error.message; });
}
function invoiceForm(id) {
  const c = state.cards.find(card => card.id === id);
  if (!c) return;
  const open = rowsForMonth(month).filter(r => r.expense.cardId === id).reduce((n, r) => n + r.amount - r.paid, 0);
  if (!open) { toast('Esta fatura não possui saldo em aberto.'); return; }
  formModal('Registrar pagamento dos vencimentos', 'invoice-pay',
    `<input type="hidden" name="id" value="${escape(id)}"><input type="hidden" name="month" value="${month}">
      <input type="hidden" name="expected" value="${open}">
      <p>Cartão <strong>${escape(c.name)}</strong> · ${monthLabel(month)}</p>
      <div class="preview">Quitação do saldo de <strong>${money(open)}</strong>. Todas as parcelas em aberto deste mês serão marcadas como pagas.</div>` +
    field('Data do pagamento', 'paid_at', 'date', dateString(today), 'required') +
    field('Comprovante opcional (PDF, PNG ou JPEG até 5 MB)', 'receipt', 'file', '', 'accept="application/pdf,image/png,image/jpeg,.pdf,.png,.jpg,.jpeg"'),
    'Revisar e confirmar');
}
function splitDetail(id) {
  const split = state.splits.find(s => s.id === id);
  if (!split) return;
  openModal(escape(split.description), `<p class="muted">Pago por ${escape(contactName(split.payer))} · ${money(split.total)}</p>
    <div class="item-list">${split.shares.map(s => {
      const settled = split.settlements.filter(x => x.contact === s.contact && !x.reversed).reduce((n, x) => n + x.amount, 0);
      const canSettle = s.contact !== split.payer && (split.payer === 'self' || s.contact === 'self') && s.amount > settled;
      return `<div class="list-item"><span><strong>${escape(contactName(s.contact))}</strong><small>${s.contact === split.payer ? 'Pagador' : 'Em aberto: ' + money(s.amount - settled)}</small></span>
        <b>${money(s.amount)}</b>${canSettle ? `<button class="quiet" data-action="settle" data-id="${escape(id)}" data-contact="${escape(s.contact)}">Acertar</button>` : ''}</div>`;
    }).join('')}</div><h3>Histórico de acertos</h3>
    ${split.settlements.map(s => `<div class="list-item"><span>${escape(contactName(s.contact))} · ${money(s.amount)} · ${dateLabel(s.date)} ${s.reversed ? '(estornado)' : ''}</span>
      ${s.reversed ? '' : `<button class="quiet" data-action="reverse-settlement" data-id="${escape(s.id)}" data-split="${escape(id)}">Estornar</button>`}</div>`).join('') || '<p class="muted">Nenhum acerto registrado.</p>'}`, 'detail');
}
function settlementForm(id, contact) {
  const split = state.splits.find(s => s.id === id);
  const share = split?.shares.find(s => s.contact === contact);
  if (!share) return;
  const open = share.amount - split.settlements.filter(s => s.contact === contact && !s.reversed).reduce((n, s) => n + s.amount, 0);
  formModal('Registrar acerto', 'settlement',
    `<input type="hidden" name="id" value="${escape(id)}"><input type="hidden" name="contact" value="${escape(contact)}">` +
    field('Valor do acerto (R$)', 'amount', 'number', (open / 100).toFixed(2), `required min="0.01" max="${(open / 100).toFixed(2)}" step="0.01"`));
}
function animateCounts() {
  if (typeof document.querySelectorAll !== 'function') return;
  const reduced = globalThis.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
  document.querySelectorAll('[data-count]').forEach(el => {
    const key = route + ':' + el.dataset.countKey, value = Number(el.dataset.count);
    const previous = previousCounts.get(key);
    previousCounts.set(key, value);
    if (previous === undefined || previous === value || reduced || !globalThis.requestAnimationFrame) return;
    const start = performance.now();
    function frame(now) {
      if (!el.isConnected) return;
      const progress = Math.min(1, (now - start) / 420);
      const eased = 1 - Math.pow(1 - progress, 3);
      el.textContent = money(Math.round(previous + (value - previous) * eased));
      if (progress < 1) requestAnimationFrame(frame);
    }
    requestAnimationFrame(frame);
  });
  if (!document.createTreeWalker || !document.createElement) return;
  const token = /-?R\$\s*[\d.]+,\d{2}|-?\d+(?:,\d+)?%/g;
  const roots = [main, ...(dialog.open ? [dialog] : [])];
  const seenKeys = new Map();
  for (const root of roots) {
    const walker = document.createTreeWalker(root, 4);
    const textNodes = [];
    while (walker.nextNode()) textNodes.push(walker.currentNode);
    for (const node of textNodes) {
    if (!node.parentElement || node.parentElement.closest('[data-count],script,style')) continue;
    const original = node.nodeValue;
    token.lastIndex = 0;
    const matches = [...original.matchAll(token)];
    if (!matches.length) continue;
    const anchor = node.parentElement.closest('.kpi,.deck-card,.insight,tr,.list-item,.card-info,.panel') || node.parentElement;
    const context = (anchor.className?.baseVal || anchor.className || anchor.tagName) + ':' +
      String(anchor.textContent || '').replace(/-?R\$\s*[\d.]+,\d{2}|-?\d+(?:,\d+)?%/g, '').replace(/\s+/g, ' ').trim().slice(0, 100);
    const occurrence = seenKeys.get(context) || 0;
    seenKeys.set(context, occurrence + 1);
    const key = 'money:' + route + ':' + context + ':' + occurrence;
    const fragment = document.createDocumentFragment();
    let cursor = 0;
    matches.forEach((match, index) => {
      fragment.append(document.createTextNode(original.slice(cursor, match.index)));
      const span = document.createElement('span');
      const raw = match[0], isPercent = raw.endsWith('%');
      const isNegative = raw.startsWith('-');
      const value = isPercent ? Number(raw.slice(0, -1).replace(',', '.')) :
        cents(raw.replace(/^-/, '')) * (isNegative ? -1 : 1);
      const animationKey = key + ':' + index;
      const previous = previousCounts.get(animationKey);
      previousCounts.set(animationKey, value);
      span.textContent = raw;
      if (previous !== undefined && previous !== value && !reduced && globalThis.requestAnimationFrame && Number.isFinite(value)) {
        const start = performance.now();
        const draw = now => {
          if (!span.isConnected) return;
          const progress = Math.min(1, (now - start) / 420);
          const eased = 1 - Math.pow(1 - progress, 3);
          const current = previous + (value - previous) * eased;
          span.textContent = isPercent ?
            Math.round(current * 10).toLocaleString('pt-BR') + '%' : money(Math.round(current));
          if (progress < 1) requestAnimationFrame(draw);
        };
        requestAnimationFrame(draw);
      }
      fragment.append(span);
      cursor = match.index + raw.length;
    });
    fragment.append(document.createTextNode(original.slice(cursor)));
    node.replaceWith(fragment);
    }
  }
}
function toggleTheme(event) {
  const root = document.documentElement;
  if (!root) return;
  const theme = root.dataset.theme === 'dark' ? 'light' : 'dark';
  const apply = () => {
    root.dataset.theme = theme;
    try { localStorage.setItem('mycoins-theme', theme); } catch {}
  };
  if (!document.startViewTransition || globalThis.matchMedia?.('(prefers-reduced-motion: reduce)').matches) {
    apply(); return;
  }
  const rect = event.currentTarget?.getBoundingClientRect?.() || event.target.closest('button').getBoundingClientRect();
  const x = rect.left + rect.width / 2, y = rect.top + rect.height / 2;
  const radius = Math.hypot(Math.max(x, innerWidth - x), Math.max(y, innerHeight - y));
  const transition = document.startViewTransition(apply);
  transition.ready.then(() => {
    root.animate({ clipPath: [`circle(0px at ${x}px ${y}px)`, `circle(${radius}px at ${x}px ${y}px)`] },
      { duration: 420, easing: 'cubic-bezier(.2,.7,.2,1)', pseudoElement: '::view-transition-new(root)' });
  }).catch(() => {});
}
let toastTimer;
function formError(message) {
  const error = $('#modal-form .form-error');
  if (error) { error.textContent = message; error.hidden = false; }
  else toast(message);
}
function toast(message) {
  const el = $('#toast');
  const success = /salv|registrad|exportad|atualizad|criad|vinculad|exclu|pagamento.*efetuad/i.test(message);
  el.innerHTML = `<svg class="toast-symbol" viewBox="0 0 32 32" width="30" height="30" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
    <circle cx="16" cy="16" r="13"/><path d="${success ? 'm9 16 5 5 9-10' : 'M16 9v9m0 5h.01'}"/></svg>
    <span>${escape(message)}</span><button class="toast-close" data-action="dismiss-toast" aria-label="Dispensar aviso">${icon('close', 16)}</button>`;
  animateCounts();
  el.classList.add('visible');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => $('#toast').classList.remove('visible'), 2600);
}
function exportData() {
  if (!confirm('O JSON contém dados financeiros sem criptografia. Salve em um local protegido. Continuar?')) return;
  const { categories, cards, expenses, incomes, contacts, salary, splits } = state;
  const data = { categories, cards, expenses, incomes, contacts, salary, splits };
  const blob = new Blob([JSON.stringify({ schema_version: 1, exported_at: new Date().toISOString(), data }, null, 2)], { type: 'application/json' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = 'mycoins-exportacao-local.json';
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
  toast('Dados locais exportados.');
}
async function changeMonth(value) {
  if (!/^\d{4}-(0[1-9]|1[0-2])$/.test(value) || value === (pendingMonth || month)) return;
  pendingMonth = value;
  const sequence = ++metricsSequence;
  try {
    const expenses = await loadExpenses(value);
    if (sequence !== metricsSequence || !state.user) return;
    const metrics = await request('metrics?month=' + value);
    if (sequence !== metricsSequence || !state.user) return;
    month = value;
    state.metrics = metrics;
    state.expenses = expenses;
    pendingMonth = null;
    render();
  } catch (error) {
    if (sequence !== metricsSequence) return;
    pendingMonth = null;
    const picker = $('#month-picker');
    if (picker) picker.value = month;
    if (error.status === 401) showAuth();
    else toast(error.message);
  }
}
async function saveExpenseQuantity(id, quantity) {
  const expense = state.expenses.find(item => item.id === id);
  if (!expense || !Number.isInteger(quantity) || quantity < 1 || quantity > 1000) {
    toast('Informe uma quantidade entre 1 e 1.000.');
    return;
  }
  if (expense.installments.some(part => part.paid > 0) || state.splits.some(split => split.expenseId === id)) {
    toast('A quantidade de um gasto pago ou dividido não pode ser alterada.');
    return;
  }
  if (quantity === (expense.quantity || 1)) return;
  const total = expense.unitAmount * quantity;
  if (!Number.isSafeInteger(total) || total > 1_000_000_000_000 || total < expense.installments.length) {
    toast('O novo total excede o limite permitido ou é menor que as parcelas.');
    return;
  }
  const message = `Confirmar alteração de quantidade?\n\n${expense.description}\n${expense.quantity || 1} → ${quantity} unidades\nNovo total: ${money(total)}`;
  if (!confirm(message)) return;
  try {
    await request('expenses/' + id, {
      description: expense.description, category_id: expense.categoryId, card_id: expense.cardId || null,
      purchase_date: expense.date, total_cents: total, quantity, unit_amount_cents: expense.unitAmount,
      is_fixed: Boolean(expense.isFixed), installment_count: expense.installments.length
    }, undefined, 'PUT');
    const updated = await refresh();
    toast(updated ? 'Quantidade e total atualizados.' : 'Quantidade salva. Atualize os dados para confirmar.');
  } catch (error) { toast(error.message); }
}
async function changeFixedExpense(input) {
  const id = input.dataset.fixedExpense, enabled = input.checked, number = Number(input.dataset.number);
  input.disabled = true;
  try {
    await request('expenses/' + id + '/fixed', { is_fixed: enabled }, undefined, 'PATCH');
    const updated = await refresh();
    if (updated && dialog.open) expenseDetail(id, number);
    toast(updated ? (enabled ? 'Gasto fixo ativado.' : 'Gasto fixo desativado nos meses futuros.') : 'Alteração salva. Atualize a página.');
  } catch (error) {
    input.checked = !enabled;
    toast(error.message);
  } finally { input.disabled = false; }
}
async function perform(path, body = {}, after = null, method = 'POST') {
  try {
    await request(path, body, undefined, method);
    const updated = await refresh();
    if (updated) after?.();
    toast(updated ? 'Alteração salva no banco.' : 'Alteração salva. Atualize a página para consultar os dados.');
  } catch (error) { toast(error.message); }
}
document.addEventListener('click', event => {
  const routeLink = event.target.closest('[data-route]');
  if (routeLink && !event.ctrlKey && !event.metaKey && !event.shiftKey && !event.altKey) {
    event.preventDefault();
    navigate(routeLink.dataset.route);
    return;
  }
  if (event.target.closest('#menu-toggle')) {
    const open = $('#sidebar').classList.toggle('open');
    $('#menu-toggle').setAttribute('aria-expanded', String(open));
    return;
  }
  if (!event.target.closest('#sidebar') && $('#sidebar').classList.contains('open')) {
    $('#sidebar').classList.remove('open');
    $('#menu-toggle').setAttribute('aria-expanded', 'false');
  }
  const target = event.target.closest('[data-action]');
  if (!target) return;
  const { action, id, number, contact } = target.dataset;
  switch (action) {
    case 'quantity-step': {
      const control = target.closest('.quantity-control');
      const input = control?.querySelector('[data-quantity-for]');
      if (input) {
        input.value = String(Math.max(1, Math.min(1000, Number(input.value || 1) + Number(target.dataset.step))));
        control.querySelector('[data-step="-1"]').disabled = Number(input.value) <= 1;
      }
      break;
    }
    case 'quantity-save': {
      const control = target.closest('.quantity-control');
      const input = control?.querySelector('[data-quantity-for]');
      if (input) saveExpenseQuantity(id, Number(input.value));
      break;
    }
    case 'toggle-theme': toggleTheme(event); break;
    case 'select-deck-card': {
      const card = target.closest('.deck-card');
      selectedDeckCard = card.dataset.deckCard;
      showDeckCard(card);
      break;
    }
    case 'dismiss-toast': $('#toast').classList.remove('visible'); break;
    case 'card-swatch': {
      const input = $('#modal-form [name="color"]');
      if (input) { input.value = target.dataset.color; updatePreview(); }
      break;
    }
    case 'scope-month': setExpenseScope('month'); break;
    case 'scope-all': setExpenseScope('all'); break;
    case 'next-invoice': changeMonth(target.dataset.month); break;
    case 'retry': state.user ? refresh() : bootstrap(); break;
    case 'prev-month': changeMonth(shiftMonth(pendingMonth || month, -1)); break;
    case 'next-month': changeMonth(shiftMonth(pendingMonth || month, 1)); break;
    case 'clear-filters': filters = { search: '', category: '', card: '', status: '' }; render(); break;
    case 'close-modal': if (!saving) dialog.close(); break;
    case 'new-expense': expenseForm(); updatePreview(); break;
    case 'new-income': incomeForm(); break;
    case 'edit-income': incomeForm(state.incomes.find(i => i.id === id)); break;
    case 'cancel-income':
      if (confirm('Cancelar esta receita?')) perform('incomes/' + id, undefined, null, 'DELETE');
      break;
    case 'edit-category': nameForm('category', state.categories.find(c => c.id === id)); break;
    case 'edit-contact': nameForm('contact', state.contacts.find(c => c.id === id)); break;
    case 'archive-card': case 'archive-category': case 'archive-contact': {
      const collection = { card: 'cards', category: 'categories', contact: 'contacts' }[action.slice(8)];
      if (confirm('Arquivar este item? O histórico será preservado.')) perform(collection + '/' + id, undefined, null, 'DELETE');
      break;
    }
    case 'restore-card': case 'restore-category': case 'restore-contact': {
      const collection = { card: 'cards', category: 'categories', contact: 'contacts' }[action.slice(8)];
      perform(collection + '/' + id + '/restore'); break;
    }
    case 'new-card': cardForm(); break;
    case 'edit-card': cardForm(state.cards.find(c => c.id === id)); break;
    case 'delete-card':
      if (confirm('Excluir este cartão? Só é possível se não houver gastos vinculados, inclusive antigos.')) perform('cards/' + id, undefined, null, 'DELETE');
      break;
    case 'pay-invoice': invoiceForm(id); break;
    case 'add-inline-person':
      $('#inline-people').insertAdjacentHTML('beforeend', inlinePerson('new-' + uid(), '', true, true));
      updatePreview(); break;
    case 'edit-expense': expenseForm(state.expenses.find(e => e.id === id)); updatePreview(); break;
    case 'cancel-expense':
      if (confirm('Cancelar este gasto? O histórico de auditoria será mantido.')) perform('expenses/' + id, undefined, () => dialog.close(), 'DELETE');
      break;
    case 'reverse-payment':
      if (confirm('Estornar este pagamento?')) perform('payments/' + id + '/reversal', {}, () => expenseDetail(target.dataset.expense, Number(number)));
      break;
    case 'reverse-settlement':
      if (confirm('Estornar este acerto?')) perform('settlements/' + id + '/reversal', {}, () => splitDetail(target.dataset.split));
      break;
    case 'new-salary': salaryForm(); break;
    case 'edit-salary': salaryForm(state.salary.find(s => s.id === id)); break;
    case 'delete-salary':
      if (confirm('Excluir esta folha e seu PDF?')) perform('salary-history/' + id, undefined, null, 'DELETE');
      break;
    case 'logout': performLogout(); break;
    case 'preferences': formModal('Preferências', 'preferences',
      field('Fuso horário IANA', 'timezone', 'text', state.user.timezone || 'America/Sao_Paulo', 'required maxlength="60"')); break;
    case 'auth-mode': showAuth(authMode === 'login' ? 'register' : 'login'); break;
    case 'new-contact': formModal('Novo contato', 'contact', field('Nome', 'name', 'text', '', 'required maxlength="60"')); break;
    case 'new-category': formModal('Nova categoria', 'category', field('Nome', 'name', 'text', '', 'required maxlength="60"')); break;
    case 'new-split': splitForm(); updatePreview(); break;
    case 'expense-detail': expenseDetail(id, Number(number)); break;
    case 'pay': paymentForm(id, Number(number)); updatePreview(); break;
    case 'card-detail': cardDetail(id); break;
    case 'split-detail': splitDetail(id); break;
    case 'settle': settlementForm(id, contact); break;
    case 'export': exportData(); break;
  }
});
document.addEventListener('keydown', event => {
  if (event.key === 'Escape' && $('#sidebar').classList.contains('open')) {
    $('#sidebar').classList.remove('open');
    $('#menu-toggle').setAttribute('aria-expanded', 'false');
    $('#menu-toggle').focus();
  }
});
document.addEventListener('pointerover', event => {
  if (event.pointerType === 'mouse' || event.pointerType === 'pen') showDeckCard(event.target.closest('.deck-card'));
});
document.addEventListener('pointerout', event => {
  const deck = event.target.closest('.deck');
  if (deck && !deck.contains(event.relatedTarget)) restoreDeckCard(deck);
});
document.addEventListener('focusin', event => showDeckCard(event.target.closest('.deck-card')));
document.addEventListener('focusout', event => {
  const deck = event.target.closest('.deck');
  if (deck && !deck.contains(event.relatedTarget)) restoreDeckCard(deck);
});
document.addEventListener('input', event => {
  const target = event.target;
  if (target.id === 'search-filter') {
    filters.search = target.value;
    $('#expense-results').innerHTML = expenseResults();
  }
  if (target.id === 'limit-percent') {
    const percent = Number(target.value), average = Number(target.dataset.average);
    $('#limit-result').textContent = !Number(target.dataset.months) ? 'Sem salários registrados.' : percent >= 0 && percent <= 100 && target.value !== ''
      ? limitText(percent, average, Number(target.dataset.spending)) : 'Informe um percentual de 0 a 100.';
  }
  if (dialog.contains(target)) updatePreview();
});
document.addEventListener('invalid', event => {
  if (event.target.closest('#modal-form')) {
    const error = $('#modal-form .form-error');
    if (error) { error.textContent = 'Confira os campos destacados antes de salvar.'; error.hidden = false; }
  }
}, true);
document.addEventListener('change', event => {
  const target = event.target;
  if (target.dataset.fixedExpense) { changeFixedExpense(target); return; }
  if (target.id === 'month-picker' && /^\d{4}-\d{2}$/.test(target.value)) changeMonth(target.value);
  if (modalKind === 'split' && target.name === 'expense' && target.value) {
    const expense = state.expenses.find(e => e.id === target.value);
    if (expense) {
      $('#modal-form').querySelector('[name="amount"]').value = (expense.total / 100).toFixed(2);
      $('#modal-form').querySelector('[name="payer"]').value = 'self';
      $('#modal-form').querySelector('[name="date"]').value = expense.date;
    }
  }
  if (modalKind === 'split' && target.name === 'payer' && target.value !== 'self') {
    $('#modal-form').querySelector('[name="expense"]').value = '';
  }
  const filterKeys = { 'category-filter': 'category', 'card-filter': 'card', 'status-filter': 'status' };
  if (filterKeys[target.id]) {
    filters[filterKeys[target.id]] = target.value;
    $('#expense-results').innerHTML = expenseResults();
  }
  if (dialog.contains(target)) updatePreview();
});
document.addEventListener('submit', async event => {
  // Campos com name="id" ocultam a propriedade id do HTMLFormElement.
  const formId = event.target.getAttribute('id');
  if (formId === 'auth-form') {
    event.preventDefault();
    const data = new FormData(event.target), error = event.target.querySelector('.form-error'), submit = event.target.querySelector('[type="submit"]');
    submit.disabled = true;
    try {
      state.user = await request('auth/' + authMode, { email: data.get('email'), password: data.get('password'), setup_token: data.get('token') || '' });
      document.body.classList.remove('auth-locked');
      await refresh();
    } catch (failure) { error.textContent = failure.message; error.hidden = false; submit.disabled = false; }
    return;
  }
  if (formId !== 'modal-form') return;
  event.preventDefault();
  if (saving) return;
  const data = formData(), amount = cents(data.get('amount'));
  const clean = name => String(data.get(name) || '').trim();
  if (data.has('description') && !clean('description') || data.has('name') && !clean('name')) {
    formError('Preencha o nome ou a descrição.'); return;
  }
  if (['expense', 'expense-edit', 'income', 'income-edit', 'split', 'payment', 'settlement', 'salary'].includes(modalKind) && (!Number.isSafeInteger(amount) || amount <= 0)) {
    formError('Informe um valor válido.'); return;
  }
  let path, payload, key, method = 'POST';
  switch (modalKind) {
    case 'expense':
    case 'expense-edit': {
      const count = Number(data.get('count')), quantity = Number(data.get('quantity') || 1);
      const total = amount * quantity;
      if (!Number.isInteger(count) || count < 1 || count > 360 || !Number.isInteger(quantity) || quantity < 1 || quantity > 1000 || !Number.isSafeInteger(total) || total > 1_000_000_000_000 || total < count) { formError('Confira o valor, a quantidade e as parcelas.'); return; }
      path = modalKind === 'expense-edit' ? 'expenses/' + data.get('id') : 'expenses';
      if (modalKind === 'expense-edit') method = 'PUT';
      payload = { description: clean('description'), category_id: data.get('category'), card_id: data.get('card') || null,
        purchase_date: data.get('date'), total_cents: total, quantity, unit_amount_cents: amount,
        is_fixed: data.get('isFixed') === 'on', installment_count: count };
      if (modalKind === 'expense' && data.get('withDivision') === 'on') {
        const shares = splitPreview(data), mode = data.get('mode');
        if (!shares || shares.length < 2 || !shares.some(s => s.contact === 'self')) {
          formError('Inclua você e pelo menos mais uma pessoa, com cotas válidas.'); return;
        }
        const participants = shares.map(s => {
          const isNew = s.contact.startsWith('new-');
          return { ...(isNew ? { new_contact_name: clean('person-name-' + s.contact) } :
            { contact_id: s.contact === 'self' ? null : s.contact }),
            ...(mode === 'fixed' ? { amount_cents: s.amount } :
              mode === 'percent' ? { percentage_bps: cents(data.get('share-' + s.contact)) } : {}) };
        });
        if (participants.some(p => p.new_contact_name === '')) { formError('Informe o nome de cada novo participante.'); return; }
        payload.division = { mode, participants };
      }
      if (method === 'POST') key = event.target.dataset.requestKey ||= uid();
      break;
    }
    case 'income': case 'income-edit':
      path = modalKind === 'income-edit' ? 'incomes/' + data.get('id') : 'incomes';
      if (modalKind === 'income-edit') method = 'PUT';
      payload = { description: clean('description'), amount_cents: amount, income_date: data.get('date'), type: data.get('type') }; break;
    case 'card':
    case 'card-edit':
      path = modalKind === 'card-edit' ? 'cards/' + data.get('id') : 'cards';
      if (modalKind === 'card-edit') method = 'PUT';
      if (clean('limit') && (!Number.isSafeInteger(cents(clean('limit'))) || cents(clean('limit')) > 9000000000000)) {
        formError('Informe um limite válido.'); return;
      }
      payload = { name: clean('name'), issuer: clean('issuer'), last_four: clean('lastFour'), color: data.get('color'),
        closing_day: Number(data.get('closing')), due_day: Number(data.get('due')),
        limit_cents: clean('limit') ? cents(clean('limit')) : null }; break;
    case 'category': path = 'categories'; payload = { name: clean('name') }; break;
    case 'contact': path = 'contacts'; payload = { name: clean('name') }; break;
    case 'category-edit': case 'contact-edit':
      path = (modalKind === 'category-edit' ? 'categories/' : 'contacts/') + data.get('id');
      method = 'PUT'; payload = { name: clean('name') }; break;
    case 'preferences': path = 'auth/preferences'; method = 'PUT'; payload = { timezone: clean('timezone') }; break;
    case 'split': {
      const shares = splitPreview(data);
      if (!shares) { formError('Confira as cotas da divisão.'); return; }
      const mode = data.get('mode');
      path = 'shared-expenses';
      payload = { description: clean('description'), expense_date: data.get('date'), total_cents: amount,
        payer_id: data.get('payer') === 'self' ? null : data.get('payer'), expense_id: data.get('expense') || null, mode,
        participants: shares.map(s => ({ contact_id: s.contact === 'self' ? null : s.contact,
          ...(mode === 'fixed' ? { amount_cents: s.amount } : mode === 'percent' ? { percentage_bps: cents(data.get('share-' + s.contact)) } : {}) })) };
      break;
    }
    case 'settlement':
      path = 'shared-expenses/' + data.get('id') + '/settlements';
      payload = { contact_id: data.get('contact') === 'self' ? null : data.get('contact'), amount_cents: amount, settled_at: dateString(today) }; break;
    case 'salary': {
      const file = data.get('document');
      if (file?.size > 5 * 1024 * 1024) { toast('O PDF deve ter até 5 MB.'); return; }
      path = 'salary-history' + (data.get('id') ? '/' + data.get('id') : '');
      if (data.get('id')) method = 'PUT';
      payload = new FormData();
      payload.set('month', data.get('month')); payload.set('amount_cents', String(amount));
      if (file?.size) payload.set('document', file);
      break;
    }
    case 'payment': {
      const part = state.expenses.find(e => e.id === data.get('id'))?.installments.find(p => p.number === Number(data.get('number')));
      if (!part || amount > part.amount - part.paid) { formError('Valor acima do saldo da parcela.'); return; }
      path = 'installments/' + part.id + '/payments'; payload = { amount_cents: amount, paid_at: data.get('date') };
      key = event.target.dataset.requestKey ||= uid(); break;
    }
    case 'invoice-pay': {
      const receipt = data.get('receipt'), expected = Number(data.get('expected'));
      if (receipt?.size > 5 * 1024 * 1024) { formError('O comprovante deve ter até 5 MB.'); return; }
      if (!confirm('Confirmar o registro de ' + money(expected) + ' para a fatura de ' + monthLabel(data.get('month')) + '?')) return;
      path = 'cards/' + data.get('id') + '/invoice/payments';
      payload = new FormData();
      payload.set('month', data.get('month')); payload.set('paid_at', data.get('paid_at')); payload.set('expected_cents', String(expected));
      if (receipt?.size) payload.set('receipt', receipt);
      key = event.target.dataset.requestKey ||= uid();
      break;
    }
    default: return;
  }
  const submit = event.target.querySelector('[type="submit"]');
  const error = event.target.querySelector('.form-error');
  const savedKind = modalKind;
  submit.disabled = true;
  submit.setAttribute?.('aria-busy', 'true');
  saving = true;
  error.hidden = true;
  let result;
  try {
    result = await request(path, payload, key, method);
  } catch (failure) {
    error.textContent = failure.message;
    error.hidden = false;
    submit.disabled = false;
    submit.removeAttribute?.('aria-busy');
    saving = false;
    return;
  }
  saving = false;
  if (savedKind === 'preferences') state.user = result;
  if (savedKind === 'card-edit') {
    const index = state.cards.findIndex(c => c.id === result.id);
    if (index >= 0) state.cards[index] = { id: result.id, name: result.name, issuer: result.issuer,
      lastFour: result.last_four, closing: result.closing_day, due: result.due_day, color: result.color, limit: result.limit_cents ?? null, archived_at: result.archived_at };
  }
  if (savedKind === 'payment') {
    const part = state.expenses.find(e => e.id === data.get('id'))?.installments.find(p => p.number === Number(data.get('number')));
    if (part) part.paid = result.paid_cents;
  }
  if (savedKind === 'settlement') {
    const split = state.splits.find(s => s.id === data.get('id'));
    if (split) split.settlements.push({ id: result.id, contact: data.get('contact'), amount: result.amount_cents, date: dateString(today) });
  }
  if (savedKind === 'invoice-pay') {
    for (const expense of state.expenses.filter(e => e.cardId === data.get('id'))) {
      for (const part of expense.installments.filter(p => p.due.startsWith(data.get('month')))) part.paid = part.amount;
    }
  }
  if (savedKind === 'expense' || savedKind === 'expense-edit') { month = result.purchase_date.slice(0, 7); expenseScope = 'month'; }
  else if ((savedKind === 'income' || savedKind === 'income-edit') && data.has('date')) month = data.get('date').slice(0, 7);
  state.metrics = null;
  dialog.close();
  const updated = await refresh();
  if (!updated) { toast('Alteração salva. Atualize a página para consultar os dados.'); return; }
  if (savedKind === 'payment') expenseDetail(data.get('id'), Number(data.get('number')));
  if (savedKind === 'invoice-pay') cardDetail(data.get('id'));
  if (savedKind === 'settlement') splitDetail(data.get('id'));
  toast(savedKind === 'card-edit' ? 'Cartão atualizado e salvo.'
    : savedKind === 'invoice-pay' ? 'Fatura quitada. Parcelas do mês marcadas como pagas.'
    : savedKind === 'settlement' ? 'Acerto registrado.'
    : savedKind === 'payment' ? 'Pagamento registrado. Saldo da parcela: ' + money(result.amount_cents - result.paid_cents)
    : savedKind === 'expense' && result.card_id ? 'Gasto vinculado à fatura de ' + monthLabel(month) + '.' : 'Alteração salva no banco.');
});
window.addEventListener('popstate', () => {
  route = pages.some(p => p[0] === location.pathname) ? location.pathname : '/';
  render();
});
$('#menu-toggle').innerHTML = icon('menu', 23);
function clearState() {
  for (const key of ['categories', 'cards', 'expenses', 'incomes', 'contacts', 'splits', 'salary', 'alerts']) state[key] = [];
  state.metrics = null;
  state.user = null;
  pendingMonth = null;
  metricsSequence++;
  refreshSequence++;
}
function showAuth(mode = 'login') {
  clearState();
  authMode = mode;
  document.body.classList.add('auth-locked');
  if (dialog.open) dialog.close();
  main.innerHTML = `<section class="panel auth-panel"><div class="eyebrow"><span></span> MYCOINS</div>
    <h1>${mode === 'login' ? 'Entrar na conta' : 'Criar conta'}</h1>
    <p class="muted">Acesse seus dados financeiros com segurança.</p>
    <form id="auth-form" class="modal-form" method="post">
      ${field('E-mail', 'email', 'email', '', 'required autocomplete="username"')}
      ${field('Senha (mínimo de 12 caracteres)', 'password', 'password', '', `required minlength="12" maxlength="128" autocomplete="${mode === 'login' ? 'current-password' : 'new-password'}"`)}
      ${mode === 'register' ? field('Código de configuração', 'token', 'password', '', 'autocomplete="off"') + '<p class="muted">Para criar uma conta, solicite o código ao responsável pela instalação.</p>' : ''}
      <p class="form-error" role="alert" hidden></p><button class="button primary" type="submit">${mode === 'login' ? 'Entrar' : 'Criar conta'}</button>
    </form><button class="quiet" data-action="auth-mode">${mode === 'login' ? 'Criar uma conta' : 'Já tenho conta'}</button></section>`;
}
async function performLogout() {
  try { await request('auth/logout', {}); showAuth(); }
  catch (error) { toast(error.message); }
}
async function fetchMetrics() {
  if (pendingMonth) return;
  const sequence = ++metricsSequence, selected = month;
  try {
    const metrics = await request('metrics?month=' + selected);
    if (sequence !== metricsSequence || selected !== month || !state.user) return;
    state.metrics = metrics;
    render();
  } catch (error) {
    if (sequence !== metricsSequence) return;
    if (error.status === 401) showAuth();
    else toast(error.message);
  }
}
async function refresh() {
  const status = $('#connection-status'), banner = $('#connection-error');
  const sequence = ++refreshSequence, userId = state.user?.id;
  if (!userId) return false;
  try {
    const snapshot = await loadState(month);
    if (sequence !== refreshSequence || state.user?.id !== userId) return false;
    Object.assign(state, snapshot);
    state.metrics = null;
    if (status) status.textContent = 'Banco conectado';
    if (banner) banner.hidden = true;
    render();
    await Promise.all([fetchMetrics(), request('alerts').then(alerts => {
      if (sequence === refreshSequence && state.user?.id === userId) { state.alerts = alerts; render(); }
    }).catch(error => {
      if (sequence !== refreshSequence || state.user?.id !== userId) return;
      if (error.status === 401) showAuth(); else toast(error.message);
    })]);
    return sequence === refreshSequence && state.user?.id === userId;
  } catch (error) {
    if (sequence !== refreshSequence || state.user?.id !== userId) return false;
    if (error.status === 401) { showAuth(); return; }
    if (status) status.textContent = 'Sem conexão';
    if (banner) {
      banner.hidden = false;
      banner.innerHTML = '<span></span> <button class="quiet" data-action="retry">Tentar novamente</button>';
      banner.querySelector('span').textContent = error.message;
    }
    return false;
  }
}
main.innerHTML = '<p class="muted">Carregando dados do banco…</p>';
async function bootstrap() {
  try {
    state.user = await request('auth/me');
    await refresh();
  } catch (error) {
    if (error.status === 401) showAuth();
    else {
      main.innerHTML = '<p class="form-error" role="alert"></p><button class="quiet" data-action="retry">Tentar novamente</button>';
      main.querySelector('p').textContent = error.message;
    }
  }
}
bootstrap();
