'use strict';

/* WareTrack — интерфейс, работающий с Django API /api/v1/. */

const API = '/api/v1';

const OPERATIONS = {
  receipt: {
    route: 'receive',
    title: 'Приёмка',
    description: 'Приём товара от поставщика и размещение по ячейкам',
    color: 'var(--green)',
  },
  issue: {
    route: 'ship',
    title: 'Отгрузка',
    description: 'Подбор товара по заказу и выдача получателю',
    color: 'var(--blue)',
  },
  transfer: {
    route: 'move',
    title: 'Перемещение',
    description: 'Перенос товара между ячейками, зонами и складами',
    color: 'var(--orange)',
  },
  inventory: {
    route: 'count',
    title: 'Инвентаризация',
    description: 'Сверка учётного и фактического остатков',
    color: 'var(--purple)',
  },
};

const ROUTE_TO_TYPE = Object.fromEntries(
  Object.entries(OPERATIONS).map(([type, operation]) => [operation.route, type]),
);

const PAGES = {
  home: 'Главная',
  receive: 'Приёмка',
  ship: 'Отгрузка',
  move: 'Перемещение',
  count: 'Инвентаризация',
  documents: 'Документы',
  catalog: 'Номенклатура',
  warehouse: 'Склады и ячейки',
  reference: 'Справочники',
  product: 'Карточка товара',
  document: 'Документ',
};

const FIELD_NAMES = {
  detail: '',
  non_field_errors: '',
  lines: 'Строки',
  doc_type: 'Тип документа',
  warehouse: 'Склад',
  destination_warehouse: 'Склад-получатель',
  counterparty: 'Контрагент',
  document_date: 'Дата документа',
  product: 'Товар',
  quantity: 'Количество',
  from_cell: 'Ячейка-источник',
  to_cell: 'Ячейка-получатель',
  cell: 'Ячейка',
};

const state = {
  units: [],
  products: [],
  counterparties: [],
  warehouses: [],
  documents: [],
  balances: [],
  movements: [],
  loaded: false,
  loading: true,
  error: null,
};

const ui = {
  catalogQuery: '',
  catalogUnit: 'all',
  docsQuery: '',
  docsType: 'all',
  builders: {},
};

for (const type of Object.keys(OPERATIONS)) {
  ui.builders[type] = { lines: [], counterpartyId: '' };
}

const view = document.querySelector('#view');
const dialog = document.querySelector('#dialog');
const statusBox = document.querySelector('#status');
let currentPage = 'home';
let announceTimer = null;
let busy = false;

const cellsById = new Map();
const productsById = new Map();
const balanceQty = new Map();
const productTotals = new Map();
let cellList = [];

const esc = (value) => String(value ?? '').replace(/[&<>"']/g, (char) => ({
  '&': '&amp;',
  '<': '&lt;',
  '>': '&gt;',
  '"': '&quot;',
  "'": '&#39;',
}[char]));

const button = (text, action, orange = false, extra = '') =>
  `<button type="button" ${orange ? 'class="orange" ' : ''}data-action="${action}" ${extra}>${text}</button>`;

const dot = (color) => `<span class="indicator" style="--accent:${color}">■</span>`;

const panel = (title, body, extra = '') =>
  `<section class="panel"><div class="panel-title label"><span>${title}</span>${extra}</div>${body}</section>`;

const table = (heads, rows) => `<div class="scroll"><table><thead><tr>${heads
  .map((head) => `<th scope="col">${head}</th>`)
  .join('')}</tr></thead><tbody>${rows.length
  ? rows.map((row) => `<tr>${row.map((cellValue) => `<td>${cellValue}</td>`).join('')}</tr>`).join('')
  : `<tr><td colspan="${heads.length}">Ничего не найдено</td></tr>`}</tbody></table></div>`;

const balanceKey = (productId, cellId) => `${productId}:${cellId}`;

function cap(value) {
  return value.charAt(0).toUpperCase() + value.slice(1);
}

function fmtQty(value) {
  const number = Number(value);
  if (!Number.isFinite(number)) return '0';
  return number.toLocaleString('ru-RU', { maximumFractionDigits: 3 });
}

function fmtSigned(value) {
  const number = Number(value);
  return `${number > 0 ? '+' : ''}${fmtQty(number)}`;
}

function fmtDate(value) {
  if (!value) return '—';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return '—';
  return `${date.toLocaleDateString('ru-RU')} ${date.toLocaleTimeString('ru-RU', {
    hour: '2-digit',
    minute: '2-digit',
  })}`;
}

function todayLabel() {
  return new Date().toLocaleDateString('ru-RU', {
    weekday: 'long',
    day: 'numeric',
    month: 'long',
  });
}

function readCookie(name) {
  const prefix = `${name}=`;
  const row = document.cookie.split('; ').find((item) => item.startsWith(prefix));
  return row ? decodeURIComponent(row.slice(prefix.length)) : '';
}

function explainError(data, statusCode) {
  if (typeof data === 'string') {
    if (!data || data.includes('<html') || data.includes('<!DOCTYPE')) {
      return `Ошибка сервера (${statusCode})`;
    }
    return data;
  }
  if (Array.isArray(data)) {
    return data.map((item) => explainError(item, statusCode)).join(' ');
  }
  if (data && typeof data === 'object') {
    if (data.detail) {
      return Array.isArray(data.detail)
        ? data.detail.map((item) => String(item)).join(' ')
        : String(data.detail);
    }
    const parts = Object.entries(data).map(([field, value]) => {
      const text = Array.isArray(value)
        ? value.map((item) => (typeof item === 'string' ? item : explainError(item, statusCode))).join(' ')
        : explainError(value, statusCode);
      const fieldName = Object.prototype.hasOwnProperty.call(FIELD_NAMES, field)
        ? FIELD_NAMES[field]
        : field;
      return fieldName ? `${fieldName}: ${text}` : text;
    });
    return parts.filter(Boolean).join('; ') || `Ошибка запроса (${statusCode})`;
  }
  return `Ошибка запроса (${statusCode})`;
}

async function api(path, { method = 'GET', data } = {}) {
  const headers = { Accept: 'application/json' };
  const options = { method, headers, cache: 'no-store' };
  if (data !== undefined) {
    headers['Content-Type'] = 'application/json';
    options.body = JSON.stringify(data);
  }
  if (!['GET', 'HEAD', 'OPTIONS'].includes(method)) {
    const token = readCookie('csrftoken');
    if (token) headers['X-CSRFToken'] = token;
  }
  const response = await fetch(`${API}${path}`, options);
  if (response.status === 204) return null;
  const text = await response.text();
  let payload = null;
  if (text) {
    try {
      payload = JSON.parse(text);
    } catch {
      payload = text;
    }
  }
  if (!response.ok) {
    throw new Error(explainError(payload, response.status));
  }
  return payload;
}

function rebuildIndexes() {
  cellsById.clear();
  productsById.clear();
  balanceQty.clear();
  productTotals.clear();
  cellList = [];

  for (const product of state.products) productsById.set(product.id, product);
  for (const warehouse of state.warehouses) {
    for (const zone of warehouse.zones) {
      for (const cell of zone.cells) {
        cellsById.set(cell.id, { cell, zone, warehouse });
        cellList.push({ cell, zone, warehouse });
      }
    }
  }
  const order = (entry) => `${entry.warehouse.code}/${entry.zone.code}/${entry.cell.code}`;
  cellList.sort((a, b) => order(a).localeCompare(order(b), 'ru'));

  for (const balance of state.balances) {
    balanceQty.set(balanceKey(balance.product.id, balance.cell.id), Number(balance.quantity));
    productTotals.set(
      balance.product.id,
      (productTotals.get(balance.product.id) || 0) + Number(balance.quantity),
    );
  }
}

async function reload({ showLoading = false } = {}) {
  if (showLoading) {
    state.loading = true;
    state.error = null;
    render();
  }
  try {
    const [units, products, counterparties, warehouses, documents, balances, movements] =
      await Promise.all([
        api('/units/'),
        api('/products/'),
        api('/counterparties/'),
        api('/warehouses/'),
        api('/documents/'),
        api('/balances/'),
        api('/movements/'),
      ]);
    Object.assign(state, {
      units,
      products,
      counterparties,
      warehouses,
      documents,
      balances,
      movements,
      loaded: true,
      error: null,
    });
    rebuildIndexes();
  } catch (error) {
    state.error = error instanceof Error ? error.message : String(error);
  } finally {
    state.loading = false;
  }
  render();
  return !state.error;
}

function currentRoute() {
  const [rawName = 'home', rawParam = ''] = window.location.hash.slice(1).split('/');
  const name = Object.prototype.hasOwnProperty.call(PAGES, rawName) ? rawName : 'home';
  let param = rawParam;
  try {
    param = decodeURIComponent(rawParam);
  } catch {
    param = rawParam;
  }
  return { name, param };
}

function pageCode(name) {
  return String(Object.keys(PAGES).indexOf(name)).padStart(2, '0');
}

function intro(title, subtitle, actions = '') {
  return `<div class="intro"><div><div class="label"><b>[${pageCode(currentPage)}]</b>　СКЛАД / ${esc(
    title.toUpperCase(),
  )}</div><h1>${esc(title)}</h1><p>${subtitle}</p></div><div class="actions">${actions}</div></div>`;
}

function goodsLink(product) {
  return `<a href="#product/${product.id}">▣　${esc(product.name)}</a>`;
}

function cellLabel(cell) {
  if (!cell) return '—';
  if (cell.warehouse && cell.zone) {
    return `${esc(cell.warehouse.code)} / ${esc(cell.zone.code)} / ${esc(cell.code)}`;
  }
  return esc(cell.code);
}

function cellLabelById(cellId) {
  const entry = cellsById.get(Number(cellId));
  return entry
    ? `${esc(entry.warehouse.code)} / ${esc(entry.zone.code)} / ${esc(entry.cell.code)}`
    : '—';
}

function cellInfo(cellId) {
  return cellsById.get(Number(cellId)) || null;
}

function quantityAt(productId, cellId) {
  return balanceQty.get(balanceKey(Number(productId), Number(cellId))) || 0;
}

function productLocations(productId) {
  return state.balances
    .filter((balance) => balance.product.id === productId && Number(balance.quantity) > 0)
    .map(
      (balance) =>
        `${balance.cell.warehouse.code} / ${balance.cell.zone.code} / ${balance.cell.code}`,
    );
}

function statusBadge(document) {
  const cls = document.status === 'posted' ? 'status' : 'warn';
  return `<span class="${cls}">■ ${esc(document.status_display)}</span>`;
}

function docsTable(items) {
  return table(
    ['ДАТА', 'НОМЕР', 'ТИП', 'СТАТУС'],
    items.map((document) => [
      fmtDate(document.document_date),
      `<a href="#document/${document.id}"><strong>${esc(document.number)}</strong></a>`,
      `<span style="color:${OPERATIONS[document.doc_type]?.color || 'var(--ink)'}">■</span> ${esc(
        document.doc_type_display,
      )}`,
      statusBadge(document),
    ]),
  );
}

function movementsTable(items) {
  if (!items.length) return '<div class="empty">Движений по этому товару пока нет.</div>';
  return table(
    ['ДАТА', 'ДОКУМЕНТ', 'ЯЧЕЙКА', 'ИЗМЕНЕНИЕ'],
    items.map((movement) => {
      const delta = Number(movement.quantity_delta);
      return [
        fmtDate(movement.created_at),
        `<a href="#document/${movement.document.id}"><strong>${esc(movement.document.number)}</strong></a><br><small>${esc(
          movement.document.doc_type_display,
        )}</small>`,
        cellLabel(movement.cell),
        `<strong class="${delta >= 0 ? 'status' : 'warn'}">${fmtSigned(delta)}</strong> ${esc(
          movement.product.unit.code,
        )}`,
      ];
    }),
  );
}

function homePage() {
  const stocksByUnit = new Map();
  for (const balance of state.balances) {
    const quantity = Number(balance.quantity);
    if (quantity <= 0) continue;
    const code = balance.product.unit.code;
    stocksByUnit.set(code, (stocksByUnit.get(code) || 0) + quantity);
  }
  const stocksText = [...stocksByUnit.entries()]
    .sort(([a], [b]) => a.localeCompare(b, 'ru'))
    .map(([code, quantity]) => `${fmtQty(quantity)} ${esc(code)}`)
    .join(' · ');
  const inStockPositions = new Set(
    state.balances
      .filter((balance) => Number(balance.quantity) > 0)
      .map((balance) => balance.product.id),
  ).size;
  const occupied = new Set(
    state.balances.filter((balance) => Number(balance.quantity) > 0).map((balance) => balance.cell.id),
  ).size;
  const drafts = state.documents.filter((document) => document.status === 'draft');
  const recent = state.documents.slice(0, 5);
  const quick = state.products.slice(0, 4);
  const stats = [
    ['ПОЗИЦИЙ С ОСТАТКОМ', String(inStockPositions), stocksText || 'ОСТАТКОВ НЕТ'],
    ['ЗАНЯТО ЯЧЕЕК', String(occupied), `ИЗ ${cellsById.size} ЯЧЕЕК`],
    ['ДОКУМЕНТОВ К ПРОВЕДЕНИЮ', String(drafts.length), 'ЧЕРНОВИКИ'],
    ['ДВИЖЕНИЙ В ЖУРНАЛЕ', String(state.movements.length), 'ПО ВСЕМ ДОКУМЕНТАМ'],
  ];
  const quickHtml = quick.length
    ? `<div class="tags"><small>БЫСТРЫЙ ПОИСК</small>${quick
        .map((product) => `<button type="button" data-lookup="${esc(product.name)}">${esc(product.name)}</button>`)
        .join('')}</div>`
    : '';
  const alertsHtml = drafts.length
    ? drafts
        .slice(0, 6)
        .map(
          (document) => `<div class="alert"><a href="#document/${document.id}"><strong>${esc(
            document.number,
          )}</strong></a> · ${esc(document.doc_type_display)}<br><small>Черновик · ${fmtDate(
            document.document_date,
          )}</small></div>`,
        )
        .join('')
    : '<div class="alert">Черновиков нет — все документы проведены.</div>';
  const tiles = Object.entries(OPERATIONS)
    .map(
      ([type, operation], index) => `<a href="#${operation.route}"><small>0${index + 1}</small>${dot(
        operation.color,
      )}<h2>${operation.title}</h2><p>${operation.description}</p><small>СОЗДАТЬ ДОКУМЕНТ →</small></a>`,
    )
    .join('');

  return (
    intro(
      'Сводка склада',
      `${cap(todayLabel())} · ${state.warehouses.length} склада · данные из PostgreSQL`,
      button('♧ ОТЧЁТ СМЕНЫ', 'print'),
    ) +
    `<div class="stats">${stats
      .map(
        ([name, value, note]) =>
          `<div><small>${name}</small><strong>${value}</strong><small>${note}</small></div>`,
      )
      .join('')}</div>` +
    `<div class="bar"><button type="button" class="search-trigger" data-action="search">❯　Найти товар, артикул, штрих-код, ячейку или документ</button>${button(
      '▧ СКАНИРОВАТЬ ШТРИХ-КОД',
      'scan',
      true,
    )}</div>` +
    quickHtml +
    `<div class="tiles">${tiles}</div>` +
    `<div class="columns">${panel(
      'ПОСЛЕДНИЕ ДОКУМЕНТЫ',
      recent.length ? docsTable(recent) : '<div class="empty">Документов пока нет.</div>',
      '<a href="#documents">ВСЕ ДОКУМЕНТЫ →</a>',
    )}${panel('ТРЕБУЕТ ВНИМАНИЯ', alertsHtml)}</div>`
  );
}

function catalogRows() {
  const query = ui.catalogQuery.trim().toLowerCase();
  const filtered = state.products.filter((product) => {
    if (ui.catalogUnit !== 'all' && product.unit.code !== ui.catalogUnit) return false;
    if (!query) return true;
    const haystack = [
      product.name,
      product.sku,
      product.description,
      ...product.barcodes.map((barcode) => barcode.code),
      ...state.balances
        .filter((balance) => balance.product.id === product.id && Number(balance.quantity) > 0)
        .map((balance) => balance.cell.code),
    ]
      .join(' ')
      .toLowerCase();
    return haystack.includes(query);
  });

  return table(
    ['ТОВАР', 'АРТИКУЛ', 'ШТРИХКОДЫ', 'ЕД.', 'ОСТАТОК', 'ЯЧЕЙКИ'],
    filtered.map((product) => {
      const total = productTotals.get(product.id) || 0;
      const locations = productLocations(product.id);
      return [
        goodsLink(product),
        esc(product.sku),
        product.barcodes.length
          ? product.barcodes.map((barcode) => `<span class="code">${esc(barcode.code)}</span>`).join(' ')
          : '—',
        esc(product.unit.code),
        `<strong class="${total > 0 ? 'status' : 'warn'}">${fmtQty(total)} ${esc(product.unit.code)}</strong>`,
        locations.length ? locations.map((code) => esc(code)).join(', ') : '—',
      ];
    }),
  );
}

function catalogPage() {
  const unitTabs = [['all', 'Все'], ...state.units.map((unit) => [unit.code, `${unit.code} — ${unit.name}`])];
  const tags = unitTabs
    .map(
      ([code, label]) =>
        `<button type="button" class="${ui.catalogUnit === code ? 'selected' : ''}" data-unit-filter="${esc(
          code,
        )}">${esc(label)}</button>`,
    )
    .join('');
  return (
    intro(
      'Номенклатура',
      'Каталог товаров, штрихкодов, адресов и остатков',
      button('⇩ ВЫГРУЗИТЬ CSV', 'export') +
        button('ДОБАВИТЬ ТОВАР В АДМИНКЕ', 'admin-product-add', true),
    ) +
    `<div class="inline panel"><input id="catalog-filter" type="search" aria-label="Фильтр номенклатуры" placeholder="Название, артикул, штрих-код или ячейка" value="${esc(
      ui.catalogQuery,
    )}"></div>` +
    `<div class="tags">${tags}</div>` +
    `<div class="panel" id="catalog-table">${catalogRows()}</div>`
  );
}

function productPage(id) {
  const product = productsById.get(Number(id));
  if (!product) return notFoundPage('Товар не найден.');
  const stock = state.balances
    .filter((balance) => balance.product.id === product.id)
    .sort((a, b) => Number(b.quantity) - Number(a.quantity));
  const total = productTotals.get(product.id) || 0;
  const moves = state.movements.filter((movement) => movement.product.id === product.id);
  const barcodes = product.barcodes.length
    ? product.barcodes.map((barcode) => `<span class="code">${esc(barcode.code)}</span>`).join(' ')
    : '—';
  const meta = `
    <div class="doc"><strong>${esc(product.name)}</strong><p>${barcodes}</p></div>
    <div class="doc-meta">
      <div><small>АРТИКУЛ</small>${esc(product.sku)}</div>
      <div><small>ЕДИНИЦА ИЗМЕРЕНИЯ</small>${esc(product.unit.name)} (${esc(product.unit.code)})</div>
      <div><small>ОБЩИЙ ОСТАТОК</small><strong>${fmtQty(total)} ${esc(product.unit.code)}</strong></div>
    </div>`;
  const stockTable = stock.length
    ? table(
        ['СКЛАД', 'ЗОНА', 'ЯЧЕЙКА', 'ОСТАТОК'],
        stock.map((balance) => [
          `${esc(balance.cell.warehouse.code)} — ${esc(balance.cell.warehouse.name)}`,
          `${esc(balance.cell.zone.code)} — ${esc(balance.cell.zone.name)}`,
          esc(balance.cell.code),
          `<strong>${fmtQty(balance.quantity)}</strong> ${esc(product.unit.code)}`,
        ]),
      )
    : '<div class="empty">Товара на складе пока нет.</div>';

  return (
    intro('Карточка товара', esc(product.name), '<a href="#catalog">← К НОМЕНКЛАТУРЕ</a>') +
    panel(esc(product.sku), meta) +
    (product.description ? `<div class="inline panel">${esc(product.description)}</div>` : '') +
    panel('ОСТАТКИ ПО ЯЧЕЙКАМ', stockTable) +
    panel('ИСТОРИЯ ДВИЖЕНИЯ', movementsTable(moves))
  );
}

function documentRows() {
  const query = ui.docsQuery.trim().toLowerCase();
  const filtered = state.documents.filter((document) => {
    if (ui.docsType !== 'all' && document.doc_type !== ui.docsType) return false;
    if (!query) return true;
    const haystack = [
      document.number,
      document.doc_type_display,
      document.status_display,
      document.note,
      document.warehouse?.name || '',
      document.warehouse?.code || '',
      document.counterparty?.name || '',
    ]
      .join(' ')
      .toLowerCase();
    return haystack.includes(query);
  });
  return filtered.length ? docsTable(filtered) : '<div class="empty">Документы не найдены.</div>';
}

function documentsPage() {
  const typeTabs = [['all', 'Все'], ...Object.entries(OPERATIONS).map(([type, op]) => [type, op.title])];
  const tags = typeTabs
    .map(
      ([type, label]) =>
        `<button type="button" class="${ui.docsType === type ? 'selected' : ''}" data-doc-type-filter="${esc(
          type,
        )}">${esc(label)}</button>`,
    )
    .join('');
  return (
    intro(
      'Документы',
      'Журнал складских операций: приход, расход, перемещение и инвентаризация',
      button('СОЗДАТЬ ДОКУМЕНТ ＋', 'new-doc', true),
    ) +
    `<div class="tags">${tags}</div>` +
    `<div class="inline panel"><input id="docs-filter" type="search" aria-label="Найти документ" placeholder="Номер, склад, контрагент или комментарий" value="${esc(
      ui.docsQuery,
    )}"></div>` +
    `<div class="panel" id="documents-table">${documentRows()}</div>`
  );
}

function documentLinesTable(document) {
  if (!document.lines.length) return '<div class="empty">В документе нет строк.</div>';
  if (document.doc_type === 'inventory') {
    return table(
      ['ТОВАР', 'ЯЧЕЙКА', 'УЧЁТ', 'ФАКТ', 'РАСХОЖДЕНИЕ'],
      document.lines.map((line) => {
        const discrepancy = line.discrepancy === null ? null : Number(line.discrepancy);
        const diffClass = discrepancy === null || discrepancy === 0 ? '' : discrepancy > 0 ? 'status' : 'warn';
        return [
          goodsLink(line.product),
          cellLabel(line.cell),
          line.expected_quantity === null ? '—' : `${fmtQty(line.expected_quantity)} ${esc(line.product.unit.code)}`,
          `<strong>${fmtQty(line.quantity)}</strong> ${esc(line.product.unit.code)}`,
          discrepancy === null ? '—' : `<strong class="${diffClass}">${fmtSigned(discrepancy)}</strong>`,
        ];
      }),
    );
  }
  return table(
    ['ТОВАР', 'КОЛИЧЕСТВО', 'ОТКУДА', 'КУДА'],
    document.lines.map((line) => [
      goodsLink(line.product),
      `<strong>${fmtQty(line.quantity)}</strong> ${esc(line.product.unit.code)}`,
      line.from_cell ? cellLabel(line.from_cell) : '—',
      line.to_cell ? cellLabel(line.to_cell) : '—',
    ]),
  );
}

function documentPage(id) {
  const document = state.documents.find((item) => item.id === Number(id));
  if (!document) return notFoundPage('Документ не найден.');
  const actions = [`<a href="#documents">← ВСЕ ДОКУМЕНТЫ</a>`, button('♧ ПЕЧАТЬ', 'print')];
  if (document.status === 'draft') {
    actions.push(button('ПРОВЕСТИ →', 'post-document', true, `data-id="${document.id}"`));
    actions.push(button('УДАЛИТЬ ЧЕРНОВИК', 'delete-document', false, `data-id="${document.id}"`));
  } else {
    actions.push(button('ОТМЕНИТЬ ПРОВЕДЕНИЕ', 'unpost-document', false, `data-id="${document.id}"`));
  }
  const metaItems = [
    ['СКЛАД', `${document.warehouse.code} — ${document.warehouse.name}`],
  ];
  if (document.destination_warehouse) {
    metaItems.push([
      'СКЛАД-ПОЛУЧАТЕЛЬ',
      `${document.destination_warehouse.code} — ${document.destination_warehouse.name}`,
    ]);
  }
  if (document.counterparty) metaItems.push(['КОНТРАГЕНТ', document.counterparty.name]);
  metaItems.push(
    ['ДАТА ДОКУМЕНТА', fmtDate(document.document_date)],
    ['СОЗДАН', fmtDate(document.created_at)],
    ['ПРОВЕДЁН', document.posted_at ? fmtDate(document.posted_at) : '—'],
    ['КОММЕНТАРИЙ', document.note || '—'],
  );
  const metaHtml = `<div class="doc-meta">${metaItems
    .map(([label, value]) => `<div><small>${label}</small>${esc(value)}</div>`)
    .join('')}</div>`;
  return (
    intro(
      document.doc_type_display,
      `${esc(document.number)} · ${statusBadge(document)}`,
      actions.join(''),
    ) +
    panel(
      `<span style="color:${OPERATIONS[document.doc_type]?.color || 'var(--ink)'}">■</span>　СКЛАДСКОЙ ДОКУМЕНТ`,
      `<div class="doc"><strong>${esc(document.number)}</strong></div>${metaHtml}`,
    ) +
    panel('СТРОКИ ДОКУМЕНТА', documentLinesTable(document), `<span>${document.lines.length} ПОЗ.</span>`)
  );
}

function builderLinesTable(type) {
  const builder = ui.builders[type];
  if (!builder.lines.length) {
    return '<div class="empty">Строк документа пока нет. Добавьте товар через форму выше.</div>';
  }
  if (type === 'inventory') {
    return table(
      ['ТОВАР', 'ЯЧЕЙКА', 'УЧЁТ', 'ФАКТ', ''],
      builder.lines.map((line, index) => {
        const product = productsById.get(Number(line.productId));
        return [
          goodsLink(product),
          cellLabelById(line.cellId),
          `${fmtQty(quantityAt(line.productId, line.cellId))} ${esc(product.unit.code)}`,
          `<strong>${fmtQty(line.quantity)}</strong> ${esc(product.unit.code)}`,
          button('×', 'remove-line', false, `data-remove-line="${index}" data-doc-type="${type}" aria-label="Удалить строку"`),
        ];
      }),
    );
  }
  return table(
    ['ТОВАР', 'КОЛИЧЕСТВО', 'ОТКУДА', 'КУДА', ''],
    builder.lines.map((line, index) => {
      const product = productsById.get(Number(line.productId));
      return [
        goodsLink(product),
        `<strong>${fmtQty(line.quantity)}</strong> ${esc(product.unit.code)}`,
        line.fromCellId ? cellLabelById(line.fromCellId) : '—',
        line.toCellId ? cellLabelById(line.toCellId) : '—',
        button('×', 'remove-line', false, `data-remove-line="${index}" data-doc-type="${type}" aria-label="Удалить строку"`),
      ];
    }),
  );
}

function operationPage(type) {
  const operation = OPERATIONS[type];
  const builder = ui.builders[type];
  const productOptions = state.products
    .map((product) => `<option value="${product.id}">${esc(product.name)} · ${esc(product.sku)}</option>`)
    .join('');
  const cellOptions = cellList
    .map(
      (entry) =>
        `<option value="${entry.cell.id}">${esc(entry.warehouse.code)} / ${esc(entry.zone.code)} / ${esc(
          entry.cell.code,
        )}</option>`,
    )
    .join('');
  const quantityLabel = type === 'inventory' ? 'ФАКТИЧЕСКОЕ КОЛИЧЕСТВО' : 'КОЛИЧЕСТВО';
  let fields = `<label>ТОВАР<select name="product" required><option value="">Выберите товар</option>${productOptions}</select></label>
    <label>${quantityLabel}<input name="quantity" type="number" min="0" step="0.001" inputmode="decimal" required placeholder="0"></label>`;
  if (type === 'receipt') {
    fields += `<label>ЯЧЕЙКА-ПОЛУЧАТЕЛЬ<select name="to_cell" required><option value="">Выберите ячейку</option>${cellOptions}</select></label>`;
  } else if (type === 'issue') {
    fields += `<label>ЯЧЕЙКА-ИСТОЧНИК<select name="from_cell" required><option value="">Выберите ячейку</option>${cellOptions}</select></label>`;
  } else if (type === 'transfer') {
    fields += `<label>ОТКУДА<select name="from_cell" required><option value="">Выберите ячейку</option>${cellOptions}</select></label>
      <label>КУДА<select name="to_cell" required><option value="">Выберите ячейку</option>${cellOptions}</select></label>`;
  } else {
    fields += `<label>ЯЧЕЙКА<select name="cell" required><option value="">Выберите ячейку</option>${cellOptions}</select></label>`;
  }

  let counterpartyField = '';
  let hint = '';
  if (type === 'receipt' || type === 'issue') {
    const kinds = type === 'receipt' ? ['supplier', 'both'] : ['customer', 'both'];
    const options = state.counterparties
      .filter((item) => kinds.includes(item.kind))
      .map((item) => {
        const selected = String(builder.counterpartyId) === String(item.id) ? 'selected' : '';
        return `<option value="${item.id}" ${selected}>${esc(item.name)} · ${esc(item.kind_display)}</option>`;
      })
      .join('');
    counterpartyField = `<div class="inline panel"><label>${type === 'receipt' ? 'ПОСТАВЩИК' : 'ПОЛУЧАТЕЛЬ'}<select id="counterparty-select" data-doc-type="${type}"><option value="">Без контрагента</option>${options}</select></label></div>`;
    hint = 'Склад определяется по выбранной ячейке. Все строки должны относиться к одному складу.';
  } else if (type === 'transfer') {
    hint = 'Склады-источник и получатель определяются по выбранным ячейкам.';
  } else {
    hint = 'Фактическое количество сравнивается с текущим учётным остатком при проведении.';
  }

  const quantitiesByUnit = new Map();
  for (const line of builder.lines) {
    const product = productsById.get(Number(line.productId));
    if (!product) continue;
    const code = product.unit.code;
    quantitiesByUnit.set(code, (quantitiesByUnit.get(code) || 0) + Number(line.quantity));
  }
  const quantitiesText = [...quantitiesByUnit.entries()]
    .map(([code, quantity]) => `${fmtQty(quantity)} ${esc(code)}`)
    .join(' · ') || '0';
  const disabled = builder.lines.length ? '' : 'disabled';
  const footer = `<div class="panel"><div class="foot" style="padding:13px"><div><small>СТРОК / КОЛИЧЕСТВО ПО ЕДИНИЦАМ</small><br><strong>${builder.lines.length} / ${quantitiesText}</strong></div><div class="actions">${button(
    'ОЧИСТИТЬ',
    'clear-builder',
    false,
    `data-type="${type}" ${disabled}`,
  )}${button(
    'СОХРАНИТЬ ЧЕРНОВИК',
    'save-document',
    false,
    `data-type="${type}" ${disabled}`,
  )}${button('ПРОВЕСТИ →', 'post-new-document', true, `data-type="${type}" ${disabled}`)}</div></div></div>`;

  return (
    intro(operation.title, operation.description, '<a href="#documents">← ДОКУМЕНТЫ</a>') +
    counterpartyField +
    `<p class="muted">${hint}</p>` +
    `<form id="line-form" class="panel builder" data-doc-type="${type}">${fields}<button type="submit">＋ ДОБАВИТЬ СТРОКУ</button></form>` +
    panel('СТРОКИ ДОКУМЕНТА', builderLinesTable(type), `<span>${builder.lines.length} ПОЗ.</span>`) +
    footer
  );
}

function warehousePage() {
  const blocks = state.warehouses
    .map((warehouse) => {
      const zoneLinks = warehouse.zones
        .map(
          (zone) =>
            `<div class="alert"><a href="#warehouse" data-scroll-zone="zone-${zone.id}">▪ ${esc(zone.name)}</a></div>`,
        )
        .join('');
      const zonesHtml = warehouse.zones
        .map((zone) => {
          const cellsHtml = zone.cells
            .map((cell) => {
              const occupied = state.balances.some(
                (balance) => balance.cell.id === cell.id && Number(balance.quantity) > 0,
              );
              return `<button type="button" class="cell" data-action="show-cell" data-cell-id="${cell.id}" data-level="${
                occupied ? 2 : 0
              }">${esc(cell.code)}<br>${occupied ? 'ЗАНЯТА' : 'СВОБОДНА'}</button>`;
            })
            .join('');
          return `<div id="zone-${zone.id}">${panel(
            `${esc(zone.name)} <span class="muted">· ${esc(zone.code)}</span>`,
            `<div class="cells">${cellsHtml || '<span class="empty">В зоне нет ячеек.</span>'}</div>`,
            `<small>${zone.cells.length} ЯЧЕЕК</small>`,
          )}</div>`;
        })
        .join('');
      return `<section class="warehouse-block"><h2>${esc(warehouse.code)} — ${esc(
        warehouse.name,
      )}</h2><div class="zones"><div>${panel('ЗОНЫ ХРАНЕНИЯ', zoneLinks || '<div class="empty">Зон нет.</div>')}</div><div>${zonesHtml}</div></div></section>`;
    })
    .join('');

  return (
    intro(
      'Склады и ячейки',
      `Адресная карта: ${state.warehouses.length} склада, ${cellsById.size} ячеек`,
      button('ДОБАВИТЬ ЯЧЕЙКУ В АДМИНКЕ', 'admin-cell-add', true),
    ) + (blocks || '<div class="empty">Склады не найдены.</div>')
  );
}

function referencePage() {
  const units = state.units.map((unit) => [esc(unit.code), esc(unit.name)]);
  const counterparties = state.counterparties.map((item) => [
    esc(item.code),
    esc(item.name),
    esc(item.kind_display),
  ]);
  return (
    intro(
      'Справочники',
      'Основные данные складского учёта',
      button('ОТКРЫТЬ АДМИНКУ', 'open-admin'),
    ) +
    panel('ЕДИНИЦЫ ИЗМЕРЕНИЯ', table(['КОД', 'НАИМЕНОВАНИЕ'], units), `<span>${units.length} ПОЗ.</span>`) +
    panel(
      'КОНТРАГЕНТЫ',
      table(['КОД', 'НАИМЕНОВАНИЕ', 'ТИП'], counterparties),
      `<span>${counterparties.length} ПОЗ.</span>`,
    )
  );
}

function notFoundPage(message) {
  return `<div class="error-view"><h2>Не найдено</h2><p>${esc(
    message,
  )}</p><p><a href="#home">← На главную</a></p></div>`;
}

function renderNav(active) {
  const link = (name, index) => {
    const operation = Object.values(OPERATIONS).find((item) => item.route === name);
    return `<a href="#${name}" ${name === active ? 'class="active" aria-current="page"' : ''}><em>${String(
      index,
    ).padStart(2, '0')}</em><span>${PAGES[name]}</span>${
      operation ? dot(operation.color) : '<span></span>'
    }</a>`;
  };
  document.querySelector('#nav').innerHTML =
    '<small>— РАБОТА</small>' +
    ['home', 'receive', 'ship', 'move', 'count'].map((name, index) => link(name, index + 1)).join('') +
    '<small>— УЧЁТ</small>' +
    ['documents', 'catalog', 'warehouse', 'reference']
      .map((name, index) => link(name, index + 6))
      .join('');
}

function render() {
  const route = currentRoute();
  currentPage = route.name;
  const timeNode = document.querySelector('header time');
  if (timeNode) {
    timeNode.textContent = new Date().toLocaleTimeString('ru-RU', {
      hour: '2-digit',
      minute: '2-digit',
    });
  }
  const drafts = state.documents.filter((document) => document.status === 'draft').length;
  const draftCount = document.querySelector('#draft-count');
  if (draftCount) draftCount.textContent = String(drafts);

  if (!state.loaded && state.loading) {
    document.querySelector('#nav').innerHTML = '';
    view.innerHTML = '<div class="panel inline"><p>Загрузка данных…</p></div>';
    return;
  }
  if (!state.loaded && state.error) {
    document.querySelector('#nav').innerHTML = '';
    view.innerHTML = `<div class="error-view"><h2>Не удалось загрузить данные</h2><p>${esc(
      state.error,
    )}</p><p>Проверьте, что Django запущен командой <code>python manage.py runserver</code>.</p>${button(
      'ПОВТОРИТЬ',
      'retry',
      true,
    )}</div>`;
    return;
  }

  const navActive =
    route.name === 'product' ? 'catalog' : route.name === 'document' ? 'documents' : route.name;
  renderNav(navActive);
  document.querySelector('#crumb').textContent = `СКЛАД / ОСНОВНОЙ / ${PAGES[route.name].toUpperCase()}`;

  let content;
  if (ROUTE_TO_TYPE[route.name]) content = operationPage(ROUTE_TO_TYPE[route.name]);
  else if (route.name === 'catalog') content = catalogPage();
  else if (route.name === 'warehouse') content = warehousePage();
  else if (route.name === 'documents') content = documentsPage();
  else if (route.name === 'reference') content = referencePage();
  else if (route.name === 'product') content = productPage(route.param);
  else if (route.name === 'document') content = documentPage(route.param);
  else content = homePage();

  const banner =
    state.error && state.loaded
      ? `<div class="panel inline">Не удалось обновить данные: ${esc(state.error)} ${button(
          'ПОВТОРИТЬ',
          'retry',
        )}</div>`
      : '';
  view.innerHTML = banner + content;
}

function announce(message, isError = false) {
  statusBox.textContent = message;
  statusBox.classList.toggle('error', Boolean(isError));
  clearTimeout(announceTimer);
  announceTimer = setTimeout(
    () => {
      statusBox.textContent = '';
      statusBox.classList.remove('error');
    },
    isError ? 9000 : 4000,
  );
}

async function withBusy(buttonNode, callback) {
  if (busy) return;
  busy = true;
  if (buttonNode) buttonNode.disabled = true;
  try {
    await callback();
  } catch (error) {
    announce(error instanceof Error ? error.message : String(error), true);
  } finally {
    busy = false;
    if (buttonNode && buttonNode.isConnected) buttonNode.disabled = false;
  }
}

function modal(title, body) {
  if (dialog.open) dialog.close();
  dialog.innerHTML = `<div class="foot"><h2>${title}</h2><button type="button" data-action="close" aria-label="Закрыть">×</button></div>${body}`;
  dialog.showModal();
}

function openNewDocumentModal() {
  const links = Object.entries(OPERATIONS)
    .map(
      ([type, operation]) =>
        `<a href="#${operation.route}">${operation.title} →<br><small>${operation.description}</small></a>`,
    )
    .join('');
  modal('Создать документ', `<div class="results">${links}</div>`);
}

function openAlerts() {
  const drafts = state.documents.filter((document) => document.status === 'draft');
  const body = drafts.length
    ? `<div class="results">${drafts
        .map(
          (document) =>
            `<a href="#document/${document.id}"><strong>${esc(document.number)}</strong> · ${esc(
              document.doc_type_display,
            )}<br><small>${esc(document.warehouse.code)} · ${fmtDate(document.document_date)}</small></a>`,
        )
        .join('')}</div>`
    : '<p>Черновиков нет — все документы проведены.</p>';
  modal('Черновики документов', body);
}

function showCellModal(cellId) {
  const entry = cellsById.get(Number(cellId));
  if (!entry) return;
  const stocks = state.balances
    .filter((balance) => balance.cell.id === entry.cell.id && Number(balance.quantity) > 0)
    .sort((a, b) => a.product.name.localeCompare(b.product.name, 'ru'));
  const body = stocks.length
    ? table(
        ['ТОВАР', 'КОЛИЧЕСТВО'],
        stocks.map((balance) => [
          goodsLink(balance.product),
          `<strong>${fmtQty(balance.quantity)}</strong> ${esc(balance.product.unit.code)}`,
        ]),
      )
    : '<p>Ячейка свободна.</p>';
  modal(
    `Ячейка ${esc(entry.cell.code)}`,
    `<p><strong>${esc(entry.warehouse.code)} — ${esc(entry.warehouse.name)}</strong><br><small>${esc(
      entry.zone.code,
    )} · ${esc(entry.zone.name)}</small></p>${body}`,
  );
}

function openSearch(initial = '', scan = false) {
  modal(
    scan ? 'Поиск по штрих-коду' : 'Поиск по складу',
    `<input id="global-search" type="search" aria-label="Поиск по складу" placeholder="${
      scan ? 'Введите штрихкод или артикул' : 'Товар, артикул, штрихкод, ячейка, документ'
    }" value="${esc(initial)}"><div class="results" id="search-results"></div><small>ESC — ЗАКРЫТЬ</small>`,
  );
  const input = document.querySelector('#global-search');
  const results = document.querySelector('#search-results');

  function update() {
    const query = input.value.trim().toLowerCase();
    if (!query) {
      results.innerHTML =
        '<div class="alert">Начните вводить название товара, артикул, штрихкод, код ячейки или номер документа.</div>';
      return;
    }
    const found = [];
    for (const product of state.products) {
      const haystack = [
        product.name,
        product.sku,
        ...product.barcodes.map((barcode) => barcode.code),
      ]
        .join(' ')
        .toLowerCase();
      if (haystack.includes(query)) {
        found.push(
          `<a href="#product/${product.id}">▣　${esc(product.name)}<br><small>${esc(
            product.sku,
          )} · ${product.barcodes.map((barcode) => esc(barcode.code)).join(', ') || 'без штрихкода'}</small></a>`,
        );
      }
    }
    for (const entry of cellList) {
      const label = `${entry.warehouse.code} / ${entry.zone.code} / ${entry.cell.code}`;
      if (label.toLowerCase().includes(query)) {
        found.push(
          `<a href="#warehouse" data-action="show-cell" data-cell-id="${entry.cell.id}">▦　${esc(
            label,
          )}<br><small>${esc(entry.zone.name)} · ${esc(entry.warehouse.name)}</small></a>`,
        );
      }
    }
    for (const document of state.documents) {
      const haystack = [
        document.number,
        document.doc_type_display,
        document.status_display,
        document.note,
        document.counterparty?.name || '',
      ]
        .join(' ')
        .toLowerCase();
      if (haystack.includes(query)) {
        found.push(
          `<a href="#document/${document.id}">▤　${esc(document.number)} · ${esc(
            document.doc_type_display,
          )}<br><small>${esc(document.status_display)} · ${fmtDate(document.document_date)}</small></a>`,
        );
      }
    }
    results.innerHTML = found.length
      ? found.slice(0, 12).join('')
      : '<div class="alert">Ничего не найдено.</div>';
  }

  input.addEventListener('input', update);
  input.focus();
  update();
}

function exportCsv() {
  const rows = [['Товар', 'Артикул', 'Штрихкоды', 'Единица', 'Остаток', 'Ячейки']];
  for (const product of state.products) {
    rows.push([
      product.name,
      product.sku,
      product.barcodes.map((barcode) => barcode.code).join(', '),
      product.unit.name,
      String(productTotals.get(product.id) || 0),
      productLocations(product.id).join(', '),
    ]);
  }
  const csv =
    '\uFEFF' +
    rows
      .map((row) => row.map(csvValue).join(';'))
      .join('\r\n');
  const url = URL.createObjectURL(new Blob([csv], { type: 'text/csv;charset=utf-8' }));
  const anchor = Object.assign(document.createElement('a'), {
    href: url,
    download: 'weartrack-stock.csv',
  });
  anchor.click();
  setTimeout(() => URL.revokeObjectURL(url), 500);
}

function csvValue(value) {
  let text = String(value ?? '');
  if (/^[=+\-@\t\r]/.test(text)) text = `'${text}`;
  return `"${text.replaceAll('"', '""')}"`;
}

function addBuilderLine(form) {
  if (busy) {
    announce('Дождитесь завершения операции с документом.', true);
    return;
  }
  const type = form.dataset.docType;
  const formData = new FormData(form);
  const productId = Number(formData.get('product'));
  const quantity = String(form.elements.quantity.value || '').trim().replace(',', '.');
  const quantityNumber = Number(quantity);
  if (!productId || !quantity) {
    announce('Выберите товар и укажите количество.', true);
    return;
  }
  if (!Number.isFinite(quantityNumber) || (type === 'inventory' ? quantityNumber < 0 : quantityNumber <= 0)) {
    announce(
      type === 'inventory'
        ? 'Фактическое количество должно быть неотрицательным числом.'
        : 'Количество должно быть больше нуля.',
      true,
    );
    return;
  }
  const line = { productId, quantity: String(quantityNumber) };
  if (type === 'receipt') {
    line.toCellId = Number(formData.get('to_cell'));
    if (!line.toCellId) {
      announce('Выберите ячейку-получатель.', true);
      return;
    }
  } else if (type === 'issue') {
    line.fromCellId = Number(formData.get('from_cell'));
    if (!line.fromCellId) {
      announce('Выберите ячейку-источник.', true);
      return;
    }
  } else if (type === 'transfer') {
    line.fromCellId = Number(formData.get('from_cell'));
    line.toCellId = Number(formData.get('to_cell'));
    if (!line.fromCellId || !line.toCellId) {
      announce('Выберите ячейки «откуда» и «куда».', true);
      return;
    }
    if (line.fromCellId === line.toCellId) {
      announce('Ячейка-источник и ячейка-получатель должны различаться.', true);
      return;
    }
  } else {
    line.cellId = Number(formData.get('cell'));
    if (!line.cellId) {
      announce('Выберите ячейку.', true);
      return;
    }
    const duplicate = ui.builders.inventory.lines.some(
      (item) => item.productId === line.productId && item.cellId === line.cellId,
    );
    if (duplicate) {
      announce('Этот товар в данной ячейке уже добавлен в инвентаризацию.', true);
      return;
    }
  }
  ui.builders[type].lines.push(line);
  render();
  announce('Строка добавлена в документ.');
}

function buildPayload(type) {
  const builder = ui.builders[type];
  if (!builder.lines.length) throw new Error('Добавьте хотя бы одну строку документа.');
  const lines = [];
  let warehouseId = null;
  let destinationId = null;

  for (const line of builder.lines) {
    const product = productsById.get(Number(line.productId));
    if (!product) throw new Error('В строке указан неизвестный товар.');
    const quantity = Number(line.quantity);
    if (!Number.isFinite(quantity) || (type === 'inventory' ? quantity < 0 : quantity <= 0)) {
      throw new Error('Количество в строке указано неверно.');
    }
    const payloadLine = { product: product.id, quantity: String(quantity) };

    if (type === 'receipt') {
      const target = cellInfo(line.toCellId);
      if (!target) throw new Error('В строке указана неизвестная ячейка.');
      if (warehouseId === null) warehouseId = target.warehouse.id;
      else if (warehouseId !== target.warehouse.id) {
        throw new Error('Все ячейки прихода должны относиться к одному складу.');
      }
      payloadLine.to_cell = target.cell.id;
    } else if (type === 'issue') {
      const source = cellInfo(line.fromCellId);
      if (!source) throw new Error('В строке указана неизвестная ячейка.');
      if (warehouseId === null) warehouseId = source.warehouse.id;
      else if (warehouseId !== source.warehouse.id) {
        throw new Error('Все ячейки расхода должны относиться к одному складу.');
      }
      payloadLine.from_cell = source.cell.id;
    } else if (type === 'transfer') {
      const source = cellInfo(line.fromCellId);
      const target = cellInfo(line.toCellId);
      if (!source || !target) throw new Error('В строке указана неизвестная ячейка.');
      if (source.cell.id === target.cell.id) {
        throw new Error('Ячейка-источник и ячейка-получатель должны различаться.');
      }
      if (warehouseId === null) warehouseId = source.warehouse.id;
      else if (warehouseId !== source.warehouse.id) {
        throw new Error('Все исходные ячейки должны относиться к одному складу.');
      }
      if (destinationId === null) destinationId = target.warehouse.id;
      else if (destinationId !== target.warehouse.id) {
        throw new Error('Все целевые ячейки должны относиться к одному складу.');
      }
      payloadLine.from_cell = source.cell.id;
      payloadLine.to_cell = target.cell.id;
    } else {
      const target = cellInfo(line.cellId);
      if (!target) throw new Error('В строке указана неизвестная ячейка.');
      if (warehouseId === null) warehouseId = target.warehouse.id;
      else if (warehouseId !== target.warehouse.id) {
        throw new Error('Все ячейки инвентаризации должны относиться к одному складу.');
      }
      payloadLine.cell = target.cell.id;
    }
    lines.push(payloadLine);
  }

  const payload = { doc_type: type, lines };
  if (type === 'transfer') {
    payload.warehouse = warehouseId;
    payload.destination_warehouse = destinationId;
  } else {
    payload.warehouse = warehouseId;
    if (type === 'receipt' || type === 'issue') {
      if (builder.counterpartyId) payload.counterparty = Number(builder.counterpartyId);
    }
  }
  return payload;
}

async function submitBuilder(type, postAfter) {
  let payload;
  try {
    payload = buildPayload(type);
  } catch (error) {
    announce(error.message, true);
    return;
  }
  let created;
  try {
    created = await api('/documents/', { method: 'POST', data: payload });
  } catch (error) {
    announce(error.message, true);
    return;
  }
  let message = `Черновик ${created.number} создан.`;
  if (postAfter) {
    try {
      const posted = await api(`/documents/${created.id}/post/`, { method: 'POST', data: {} });
      message = `Документ ${posted.number} проведён.`;
    } catch (error) {
      ui.builders[type] = { lines: [], counterpartyId: '' };
      const refreshed = await reload();
      if (refreshed && state.documents.some((document) => document.id === created.id)) {
        window.location.hash = `#document/${created.id}`;
      }
      announce(
        `Черновик ${created.number} создан, но не проведён: ${error.message}${
          refreshed ? '' : ' Не удалось обновить данные — нажмите «ПОВТОРИТЬ».'
        }`,
        true,
      );
      return;
    }
  }
  ui.builders[type] = { lines: [], counterpartyId: '' };
  const refreshed = await reload();
  if (refreshed && state.documents.some((document) => document.id === created.id)) {
    window.location.hash = `#document/${created.id}`;
    announce(message);
  } else {
    announce(`${message} Не удалось обновить данные — нажмите «ПОВТОРИТЬ».`, true);
  }
}

async function postExistingDocument(documentId) {
  const posted = await api(`/documents/${documentId}/post/`, { method: 'POST', data: {} });
  const refreshed = await reload();
  announce(
    refreshed
      ? `Документ ${posted.number} проведён.`
      : `Документ ${posted.number} проведён, но обновить данные не удалось — нажмите «ПОВТОРИТЬ».`,
    !refreshed,
  );
}

async function unpostExistingDocument(documentId) {
  if (!window.confirm('Отменить проведение документа? Остатки будут пересчитаны.')) return;
  const draft = await api(`/documents/${documentId}/unpost/`, { method: 'POST', data: {} });
  const refreshed = await reload();
  announce(
    refreshed
      ? `Проведение документа ${draft.number} отменено, он снова черновик.`
      : `Проведение документа ${draft.number} отменено, но обновить данные не удалось — нажмите «ПОВТОРИТЬ».`,
    !refreshed,
  );
}

async function deleteExistingDocument(documentId) {
  if (!window.confirm('Удалить черновик документа? Это действие нельзя отменить.')) return;
  await api(`/documents/${documentId}/`, { method: 'DELETE' });
  const refreshed = await reload();
  if (refreshed) window.location.hash = '#documents';
  announce(
    refreshed
      ? 'Черновик удалён.'
      : 'Черновик удалён, но обновить журнал не удалось — нажмите «ПОВТОРИТЬ».',
    !refreshed,
  );
}

async function handleClick(event) {
  const target = event.target.closest('button, a');
  if (!target) return;
  const action = target.dataset.action;

  if (target.dataset.lookup !== undefined) {
    openSearch(target.dataset.lookup);
    return;
  }
  if (target.dataset.unitFilter !== undefined) {
    ui.catalogUnit = target.dataset.unitFilter;
    render();
    return;
  }
  if (target.dataset.docTypeFilter !== undefined) {
    ui.docsType = target.dataset.docTypeFilter;
    render();
    return;
  }
  if (target.dataset.scrollZone !== undefined) {
    event.preventDefault();
    document.getElementById(target.dataset.scrollZone)?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    return;
  }
  if (target.dataset.removeLine !== undefined) {
    if (busy) {
      announce('Дождитесь завершения операции с документом.', true);
      return;
    }
    ui.builders[target.dataset.docType].lines.splice(Number(target.dataset.removeLine), 1);
    render();
    return;
  }
  if (action) event.preventDefault();
  if (target.closest('dialog') && target.matches('a[href]') && !action) {
    dialog.close();
    return;
  }

  switch (action) {
    case 'search':
      openSearch();
      break;
    case 'scan':
      openSearch('', true);
      break;
    case 'alerts':
      openAlerts();
      break;
    case 'retry':
      await reload({ showLoading: true });
      break;
    case 'print':
      window.print();
      break;
    case 'new-doc':
      openNewDocumentModal();
      break;
    case 'close':
      if (dialog.open) dialog.close();
      break;
    case 'admin-product-add':
      window.open('/admin/catalog/product/add/', '_blank', 'noopener');
      break;
    case 'admin-cell-add':
      window.open('/admin/warehouse/storagecell/add/', '_blank', 'noopener');
      break;
    case 'open-admin':
      window.open('/admin/', '_blank', 'noopener');
      break;
    case 'show-cell':
      showCellModal(Number(target.dataset.cellId));
      break;
    case 'export':
      exportCsv();
      break;
    case 'clear-builder':
      if (busy) {
        announce('Дождитесь завершения операции с документом.', true);
        break;
      }
      ui.builders[target.dataset.type] = { lines: [], counterpartyId: '' };
      render();
      break;
    case 'save-document':
      await withBusy(target, () => submitBuilder(target.dataset.type, false));
      break;
    case 'post-new-document':
      await withBusy(target, () => submitBuilder(target.dataset.type, true));
      break;
    case 'post-document':
      await withBusy(target, () => postExistingDocument(Number(target.dataset.id)));
      break;
    case 'unpost-document':
      await withBusy(target, () => unpostExistingDocument(Number(target.dataset.id)));
      break;
    case 'delete-document':
      await withBusy(target, () => deleteExistingDocument(Number(target.dataset.id)));
      break;
    default:
      break;
  }
}

document.addEventListener('click', (event) => {
  handleClick(event).catch((error) => {
    announce(error instanceof Error ? error.message : String(error), true);
  });
});

document.addEventListener('submit', (event) => {
  if (event.target.id === 'line-form') {
    event.preventDefault();
    addBuilderLine(event.target);
  }
});

document.addEventListener('change', (event) => {
  if (event.target.id === 'counterparty-select') {
    const type = event.target.dataset.docType;
    if (busy) {
      event.target.value = ui.builders[type].counterpartyId
        ? String(ui.builders[type].counterpartyId)
        : '';
      announce('Дождитесь завершения операции с документом.', true);
      return;
    }
    ui.builders[type].counterpartyId = event.target.value ? Number(event.target.value) : '';
  }
});

document.addEventListener('input', (event) => {
  if (event.target.id === 'catalog-filter') {
    ui.catalogQuery = event.target.value;
    const box = document.querySelector('#catalog-table');
    if (box) box.innerHTML = catalogRows();
  }
  if (event.target.id === 'docs-filter') {
    ui.docsQuery = event.target.value;
    const box = document.querySelector('#documents-table');
    if (box) box.innerHTML = documentRows();
  }
});

document.addEventListener('keydown', (event) => {
  const typing = event.target.matches('input, textarea, select, [contenteditable]');
  const slash = event.key === '/' && !typing;
  if (dialog.open) return;
  if ((event.ctrlKey && event.key.toLowerCase() === 'k') || slash) {
    event.preventDefault();
    openSearch();
  }
});

window.addEventListener('hashchange', () => {
  if (dialog.open) dialog.close();
  ui.catalogQuery = '';
  ui.catalogUnit = 'all';
  ui.docsQuery = '';
  ui.docsType = 'all';
  render();
  window.scrollTo(0, 0);
});

reload({ showLoading: true });
