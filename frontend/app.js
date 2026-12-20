const products = [
  ['Коробка картонная 400×300×200 мм','KRK-403020','1250','А-01-02'],
  ['Ящик пластиковый 600×400×320 мм','YAS-604032','420','А-02-02'],
  ['Дюбель-гвоздь 6×40 мм','DUB-064','43','В-02-11'],
  ['Стрейч-плёнка 500 мм × 300 м','STR-500300','312','А-03-01'],
  ['Бумага офисная А4, 80 г/м², 500 л.','PAP-A4-80','150','В-01-01'],
  ['Нож канцелярский 9 мм','NOJ-009','35','В-02-11'],
  ['Скотч упаковочный 48 мм × 66 м','SCT-048','640','А-03-02'],
  ['Пакет полиэтиленовый 300×400','PAK-3040','1780','С-05-01'],
  ['Перчатки рабочие х/б','PER-001','45','В-03-01'],
  ['Шуруповёрт аккумуляторный 18 В','SHU-18V','95','А-01-01'],
  ['Папка архивная 75 мм','PAP-075','140','С-01-02'],
  ['Жилет сигнальный оранжевый','JIL-001','0','С-02-01']
];
const operations = {
  receive:['Приёмка','ПРИХ-000130','Приём товара от поставщика и размещение по ячейкам','#23874b',['Поставщик и склад','Сканирование','Размещение','Проведение']],
  ship:['Отгрузка','ОТГР-000101','Подбор товара по заказу и выдача получателю','#2556cb',['Получатель и склад','Комплектация','Отгрузка','Проведение']],
  move:['Перемещение','ПЕРМ-000058','Перенос товара между ячейками, зонами и складами','#f54a08',['Откуда','Куда','Товары','Проведение']],
  count:['Инвентаризация','ИНВ-000048','Сверка учётного и фактического остатков','#793bd0',['Зона и склад','Пересчёт','Расхождения','Проведение']]
};
const pages = {home:'Главная',receive:'Приёмка',ship:'Отгрузка',move:'Перемещение',count:'Инвентаризация',documents:'Документы',catalog:'Номенклатура',warehouse:'Склады и ячейки',reference:'Справочники',product:'Карточка товара'};
const docs = Object.entries(operations).map(([route,[type,id,,color]],i)=>({route,type,id,color,date:'19.10.2026 '+['13:04','09:11','16:56','11:12'][i],status:['Проведён','В работе','Черновик','Проведён'][i]}));
const view=document.querySelector('#view'), dialog=document.querySelector('#dialog'), statusBox=document.querySelector('#status');
const drafts={};
let tab='Все', query='', stage=1, timer;
const esc = value => String(value).replace(/[&<>"']/g,char=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'})[char]);
const dot=(color)=>`<span class="indicator" style="--accent:${color}">■</span>`;
const button=(text,action,orange=false)=>`<button ${orange?'class="orange"':''} data-action="${action}">${text}</button>`;
const panel=(title,body,extra='')=>`<section class="panel"><div class="panel-title label"><span>${title}</span>${extra}</div>${body}</section>`;
const table=(heads,rows)=>`<div class="scroll"><table><thead><tr>${heads.map(x=>`<th scope="col">${x}</th>`).join('')}</tr></thead><tbody>${rows.length?rows.map(row=>`<tr>${row.map(x=>`<td>${x}</td>`).join('')}</tr>`).join(''):`<tr><td colspan="${heads.length}">Ничего не найдено</td></tr>`}</tbody></table></div>`;
const intro=(title,subtitle,actions='')=>`<div class="intro"><div><div class="label"><b>[${String(Object.keys(pages).indexOf(route())).padStart(2,'0')}]</b>　СКЛАД / ${title.toUpperCase()}</div><h1>${title}</h1><p>${subtitle}</p></div><div class="actions">${actions}</div></div>`;
const goods=(p)=>`<a href="#product/${p[1]}">▣　${esc(p[0])}</a>`;
const barcode=(p)=>`<span class="barcode" aria-hidden="true"></span><small>46000${p[1].replace(/\D/g,'').padStart(8,'0').slice(-8)}</small>`;
const tags=(items)=>`<div class="tags">${items.map(x=>`<button class="${x===tab?'selected':''}" data-tab="${x}">${x}</button>`).join('')}</div>`;
const route=()=>{const name=location.hash.slice(1).split('/')[0];return Object.hasOwn(pages,name)?name:'home'};
const productMatch=(p,text)=>[...p,'46000'+p[1].replace(/\D/g,'').padStart(8,'0').slice(-8)].join(' ').toLowerCase().includes(text.toLowerCase().trim());
function docsTable(items){
  return table(['ДАТА','НОМЕР','ТИП','СТАТУС'],items.map(d=>[d.date,`<a href="#${d.route}"><strong>${d.id}</strong></a>`,`<span style="color:${d.color}">■</span> ${d.type}`,`<span class="${d.status==='Проведён'?'status':'warn'}">■ ${d.status}</span>`]));
}
function alerts(){
  return [['Дюбель-гвоздь 6×40 мм','43 шт.','ниже мин.'],['Нож канцелярский 9 мм','35 шт.','ниже мин.'],['Перчатки рабочие х/б','45 пар.','ниже мин.'],['Жилет сигнальный оранжевый','0 шт.','нет']].map(([n,q,s])=>`<div class="alert"><strong>${n}</strong><br><small>Остаток ${q}</small> <span class="warn">▪ ${s}</span></div>`).join('');
}
function home(){
  return intro('Сводка смены','Понедельник, 19 октября · Основной склад · Смена 2',button('♧ ОТЧЁТ СМЕНЫ','print'))
    +`<div class="stats">${[['ЕДИНИЦ НА СКЛАДЕ','6 789','↑ К НАЧАЛУ СМЕНЫ'],['ЗАНЯТО ЯЧЕЕК','44','ИЗ 60 ЯЧЕЕК'],['ДОКУМЕНТОВ К ПРОВЕДЕНИЮ','3','ЖДУТ ДЕЙСТВИЯ'],['НИЖЕ МИНИМУМА','4','НУЖНО ПОПОЛНИТЬ']].map(([name,value,note])=>`<div><small>${name}</small><strong>${value}</strong><small>${note}</small></div>`).join('')}</div>`
    +`<div class="bar"><button class="search-trigger" data-action="search">❯　Найти товар, артикул, штрих-код, ячейку или документ</button>${button('▧ СКАНИРОВАТЬ ШТРИХ-КОД','scan',true)}</div>`
    +`<div class="tags"><small>ЧАСТО ИЩУТ</small>${['Стрейч-плёнка','А-01-02','ОТГР-000101','ТоргСнаб'].map(x=>`<button data-lookup="${x}">${x}</button>`).join('')}</div>`
    +`<div class="tiles">${Object.entries(operations).map(([key,[name,,desc,color]],i)=>`<a href="#${key}"><small>0${i+1}</small>${dot(color)}<h2>${name}</h2><p>${desc}</p><small>СОЗДАТЬ ДОКУМЕНТ →</small></a>`).join('')}</div>`
    +`<div class="columns">${panel('ПОСЛЕДНИЕ ДОКУМЕНТЫ',docsTable(docs),'<a href="#documents">ВСЕ ДОКУМЕНТЫ →</a>')}${panel('⚠ ТРЕБУЕТ ВНИМАНИЯ',alerts())}</div>`;
}
const catalogTabs=['Все','Тара и упаковка','Упаковочные материалы','Крепёж','Инструменты','Канцелярия'];
const categories=[1,1,3,2,5,4,2,2,4,4,5,4];
function catalog(){
  return intro('Номенклатура','Каталог товаров, штрих-кодов, адресов и остатков',button('⇩ ВЫГРУЗИТЬ CSV','export')+button('ДОБАВИТЬ ТОВАР ＋','new-product',true))
    +`<div class="inline panel"><input id="filter" type="search" aria-label="Фильтр номенклатуры" placeholder="Название, артикул, штрих-код или ячейка" value="${esc(query)}"></div>`
    +tags(catalogTabs)+`<div class="panel" id="filtered">${catalogRows()}</div>`;
}
function catalogRows(){
  const data=products.filter((p,i)=>productMatch(p,query)&&(tab==='Все'||catalogTabs[categories[i]]===tab));
  return table(['ТОВАР','АРТИКУЛ','ШТРИХ-КОД','ЕД.','ГДЕ ЛЕЖИТ','ОСТАТОК'],data.map(p=>[goods(p),p[1],barcode(p),'шт.',`<a href="#warehouse">${esc(p[3])}</a>`,`<strong>${p[2]} шт.</strong>　<span class="${Number(p[2])<50?'warn':'status'}">●</span>`]));
}
function product(){
  const p=products.find(x=>x[1]===location.hash.split('/')[1])||products[0];
  return intro('Карточка товара','Номенклатура / данные товара', '<a href="#catalog">← К НОМЕНКЛАТУРЕ</a>')
    +panel(p[1],`<div class="doc"><strong>${esc(p[0])}</strong><p>${barcode(p)}</p></div><div class="form-grid"><label>ОСТАТОК <strong>${p[2]} шт.</strong></label><label>АРТИКУЛ <strong>${p[1]}</strong></label><label>ЯЧЕЙКА <a href="#warehouse">${p[3]}</a></label></div>`)
    +panel('ИСТОРИЯ ДВИЖЕНИЯ',docsTable(docs));
}
function documents(){
  const types=['Все',...new Set(docs.map(x=>x.type))];
  return intro('Документы','Журнал складских операций',button('СОЗДАТЬ ДОКУМЕНТ ＋','new-doc',true))+tags(types)
    +`<div class="inline panel"><input id="filter" type="search" aria-label="Найти документ" placeholder="Номер, дата или тип документа" value="${esc(query)}"></div><div class="panel" id="filtered">${docRows()}</div>`;
}
function docRows(){return docsTable(docs.filter(d=>(tab==='Все'||d.type===tab)&&Object.values(d).join(' ').toLowerCase().includes(query.toLowerCase().trim())));}
function warehouse(){
  const zones=['Зона приёмки','Зона хранения А','Зона хранения В','Зона мелкого товара С','Зона отгрузки'];
  return intro('Склады и ячейки','Адресная карта основного склада',button('ДОБАВИТЬ ЯЧЕЙКУ ＋','new-cell',true))
    +`<div class="zones">${panel('⌂ ОСНОВНОЙ СКЛАД',zones.map((x,i)=>`<div class="alert"><a href="#warehouse" data-zone="${i}">▪ ${x}</a></div>`).join(''))}<div>${zones.map((z,i)=>`<div id="zone-${i}">${panel(z.toUpperCase(),`<div class="cells">${Array.from({length:i===1?20:8},(_,j)=>{const label=`${['П','А','В','С','О'][i]}-${String(1+Math.floor(j/5)).padStart(2,'0')}-${String(j%5+1).padStart(2,'0')}`;return `<button class="cell" data-level="${(j+i)%4}" data-cell="${label}">${label}<br>${['СВОБОДНА','ЧАСТИЧНО','ЗАНЯТА','ЗАПОЛНЕНА'][(j+i)%4]}</button>`;}).join('')}</div>`)}</div>`).join('')}</div></div>`;
}
function operation(key){
  const [name,id,desc,color,steps]=operations[key], list=drafts[key]??=[{p:products[4],qty:46,cell:'В-01-01'},{p:products[0],qty:291,cell:'А-01-02'},{p:products[6],qty:123,cell:'А-03-02'}];
  return intro(name,desc,button('♧ ПЕЧАТЬ','print'))
    +`<div class="steps">${steps.map((x,i)=>`<button class="${i===stage?'selected':i<stage?'done':''}" data-stage="${i}">0${i+1}<br>${x}</button>`).join('')}</div>`
    +panel(`<span style="color:${color}">■</span>　СКЛАДСКОЙ ДОКУМЕНТ`,`<div class="doc"><strong>${id}</strong></div><div class="form-grid"><label>ДАТА <input type="datetime-local" value="2026-10-19T10:30"></label><label>${key==='receive'?'ПОСТАВЩИК':key==='ship'?'ПОЛУЧАТЕЛЬ':'ЗОНА'} <input value="${key==='receive'?'ООО «ТоргСнаб»':key==='ship'?'ООО «СкладСервис»':'Зона хранения А'}"></label><label>СКЛАД <select><option>Основной склад</option><option>Резервный склад</option></select></label><label>ОТВЕТСТВЕННЫЙ <input value="Иванов И. П."></label></div>`,`<span class="warn">${docs.find(x=>x.route===key).status.toUpperCase()}</span>`)
    +panel('ТОВАРЫ В ДОКУМЕНТЕ',`<form id="scan-line" class="bar"><input name="code" aria-label="Артикул или штрих-код" placeholder="▧　Сканируйте штрих-код или введите артикул и нажмите Enter"><button type="submit">${'ДОБАВИТЬ'}</button></form>`
      +table(['ТОВАР','АРТИКУЛ','ШТРИХ-КОД',key==='count'?'ФАКТИЧЕСКИ':'КОЛИЧЕСТВО','ЯЧЕЙКА',''],list.map(({p,qty,cell},i)=>[goods(p),p[1],barcode(p),`<input type="number" min="0" aria-label="Количество: ${esc(p[0])}" value="${qty}" data-qty="${i}">`,`<input aria-label="Ячейка: ${esc(p[0])}" value="${esc(cell)}" data-location="${i}">`,`<button data-remove="${i}" aria-label="Удалить ${esc(p[0])}">×</button>`])),`<span>${list.length} ПОЗ.</span>`)
    +`<div class="foot"><div><small>ПОЗИЦИЙ / ВСЕГО ЕДИНИЦ</small><br><strong id="total">${list.length} / ${list.reduce((a,x)=>a+x.qty,0)}</strong></div><div class="actions">${button('СОХРАНИТЬ ЧЕРНОВИК','draft')}${button('ПРОВЕСТИ →','post',true)}</div></div>`;
}
function reference(){
  const names=['Товары','Склады','Зоны хранения','Ячейки'];
  return intro('Справочники','Основные данные складского учёта')
    +`<div class="tiles">${names.map((n,i)=>`<a href="#${i===0?'catalog':'warehouse'}"><small>0${i+1}</small>${dot(['#2556cb','#23874b','#f54a08','#793bd0'][i])}<h2>${n}</h2><small>ОТКРЫТЬ →</small></a>`).join('')}</div>`
    +panel('ЕДИНИЦЫ ИЗМЕРЕНИЯ',table(['КОД','НАЗВАНИЕ','СОКРАЩЕНИЕ','СТАТУС'],[['796','Штука','шт.','Активна'],['778','Упаковка','упак.','Активна'],['166','Килограмм','кг','Активна'],['006','Метр','м','Активна']]));
}
function render(){
  const id=route();
  document.querySelector('#crumb').textContent='СКЛАД / ОСНОВНОЙ / '+pages[id].toUpperCase();
  const link=(key,i)=>`<a href="#${key}" ${key===id?'class="active" aria-current="page"':''}><em>0${i+1}</em><span>${pages[key]}</span>${operations[key]?dot(operations[key][3]):'<span></span>'}</a>`;
  document.querySelector('#nav').innerHTML='<small>— РАБОТА</small>'+['home','receive','ship','move','count'].map(link).join('')+'<small>— УЧЁТ</small>'+['documents','catalog','warehouse','reference'].map((key,i)=>link(key,i+5)).join('');
  view.innerHTML=Object.hasOwn(operations,id)?operation(id):({home,catalog,documents,warehouse,product,reference}[id]||home)();
}
function announce(message){statusBox.textContent=message;clearTimeout(timer);timer=setTimeout(()=>{statusBox.textContent=''},4000);}
function modal(title,body){if(dialog.open)dialog.close();dialog.innerHTML=`<div class="foot"><h2>${title}</h2><button data-action="close" aria-label="Закрыть">×</button></div>${body}`;dialog.showModal();}
function globalSearch(initial='',scan=false){
  modal(scan?'Сканирование штрих-кода':'Поиск по складу','<input id="global" type="search" aria-label="Поиск по складу" placeholder="Товар, артикул, штрих-код, ячейка, документ"><div class="results" id="results"></div><small>ESC — ЗАКРЫТЬ</small>');
  const input=document.querySelector('#global');
  function update(){
    const text=input.value.trim().toLowerCase();
    const matches=products.filter(p=>productMatch(p,text)).slice(0,6).map(p=>`<a href="#product/${p[1]}">▣　${esc(p[0])}<br><small>${p[1]} · ${esc(p[3])}</small></a>`);
    const found=docs.filter(d=>[d.id,d.type].join(' ').toLowerCase().includes(text)).slice(0,4).map(d=>`<a href="#${d.route}">▤　${d.id} · ${d.type}</a>`);
    document.querySelector('#results').innerHTML=[...matches,...found].join('')||'Ничего не найдено';
  }
  input.value=initial;input.addEventListener('input',update);input.focus();update();
}
document.addEventListener('click',event=>{
  const target=event.target.closest('button,a');
  if(!target)return;
  const {action,lookup,zone,cell,stage:step,tab:filter,remove}=target.dataset;
  if(lookup!==undefined)globalSearch(lookup);
  if(zone!==undefined){event.preventDefault();document.querySelector('#zone-'+zone).scrollIntoView();}
  if(cell)modal('Ячейка '+cell,`<p>Основной склад</p><p>${products.filter(p=>p[3]===cell).map(goods).join('<br>')||'В демонстрационных данных товаров нет.'}</p>`);
  if(step!==undefined){stage=Number(step);render();}
  if(filter!==undefined){tab=filter;render();}
  if(remove!==undefined){drafts[route()].splice(Number(remove),1);render();}
  if(action==='search'||action==='scan')globalSearch('',action==='scan');
  if(action==='alerts')modal('Требует внимания',alerts());
  if(action==='close'||(target.closest('dialog')&&target.matches('a[href]')))dialog.close();
  if(action==='print')window.print();
  if(action==='new-doc')modal('Создать документ',`<div class="results">${Object.entries(operations).map(([k,v])=>`<a href="#${k}">${v[0]} →</a>`).join('')}</div>`);
  if(action==='draft'||action==='post'){
    docs.find(d=>d.route===route()).status=action==='draft'?'Черновик':'Проведён';
    render();announce(action==='draft'?'Черновик сохранён в текущей сессии':'Документ проведён в демонстрационном режиме');
  }
  if(action==='new-product'||action==='new-cell'){
    modal(action==='new-product'?'Добавить товар':'Добавить ячейку',`<form id="add-form" data-kind="${action}" class="results"><label>${action==='new-product'?'Наименование':'Адрес'} <input name="name" required></label>${action==='new-product'?'<label>Артикул <input name="sku" required pattern="[A-Za-z0-9-]+"></label>':''}<button type="submit">ДОБАВИТЬ</button></form>`);
  }
  if(action==='export'){
    const content='\uFEFFТовар;Артикул;Остаток;Ячейка\n'+products.map(p=>p.map(x=>'"'+x.replaceAll('"','""')+'"').join(';')).join('\n');
    const url=URL.createObjectURL(new Blob([content],{type:'text/csv;charset=utf-8'}));
    const a=Object.assign(document.createElement('a'),{href:url,download:'warehouse.csv'});a.click();setTimeout(()=>URL.revokeObjectURL(url),500);
  }
});
document.addEventListener('submit',event=>{
  if(event.target.id==='scan-line'){
    event.preventDefault();
    const code=new FormData(event.target).get('code').trim();
    const p=code&&products.find(x=>productMatch(x,code));
    if(!p){announce('Товар не найден');return;}
    const list=drafts[route()], existing=list.find(x=>x.p===p);
    if(existing)existing.qty++;else list.push({p,qty:1,cell:p[3]});
    render();document.querySelector('#scan-line input').focus();
  }
  if(event.target.id==='add-form'){
    event.preventDefault();
    const fields=new FormData(event.target), name=fields.get('name').trim();
    if(!name)return;
    if(event.target.dataset.kind==='new-product'){
      const sku=fields.get('sku').trim().toUpperCase();
      if(products.some(p=>p[1]===sku)){announce('Артикул уже существует');return;}
      products.push([name,sku,'0','—']);categories.push(1);tab='Все';query='';render();
    }else{
      const item=document.createElement('button');item.className='cell';item.dataset.cell=name;item.textContent=name;document.querySelector('.cells').append(item);
    }
    dialog.close();announce('Добавлено в текущей сессии');
  }
});
document.addEventListener('input',event=>{
  const input=event.target;
  if(input.id==='filter'){
    query=input.value;
    document.querySelector('#filtered').innerHTML=route()==='catalog'?catalogRows():docRows();
  }
  if(input.dataset.qty!==undefined){
    const list=drafts[route()];list[Number(input.dataset.qty)].qty=Math.max(0,Number(input.value)||0);
    document.querySelector('#total').textContent=list.length+' / '+list.reduce((sum,x)=>sum+x.qty,0);
  }
  if(input.dataset.location!==undefined)drafts[route()][Number(input.dataset.location)].cell=input.value;
});
document.addEventListener('keydown',event=>{
  const slash=event.key==='/'&&!event.target.matches('input,textarea,select,[contenteditable]');
  if((event.ctrlKey&&event.key.toLowerCase()==='k')||slash){event.preventDefault();globalSearch();}
});
window.addEventListener('hashchange',()=>{tab='Все';query='';stage=1;render();window.scrollTo(0,0);});
render();
