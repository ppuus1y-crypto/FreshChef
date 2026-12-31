import './weekly_history.css';
import {ratingWidget,updateRating,type Rated,type RatingResult} from './ratings';
/** UI-016/017：保存報價快照；W2 先預覽再確認。 */
import {api as request,ApiError,token} from './api';
import {escape as E,errorBlock,errorText,value,type ViewContext} from './common';
import {quantity,safeSource,type PriceOffer} from './market_rules';

import type {ShoppingDraft} from './shopping';
import {weekDates,taipeiDate} from './dashboard';
// Keep diagnostic IDs out of M6 messages without changing shared error handling.
async function api<T>(...args:Parameters<typeof request>):Promise<T>{
  try{return await request<T>(...args);}
  catch(error){
    if(error instanceof ApiError)throw new Error(error.message);
    throw error;
  }
}

export interface PlanDay extends Rated {freeze?:{name:string;days:number}[];storage_hint?:{name:string;days:number;method:string;inferred:boolean};courses?:(PlanDay & {role:string})[];main_group?:string;catalog_id?:number;recipe_id?:number;source_url?:string;license?:string;demo_portions?:boolean;fresh?:string[];missing_groups?:string[];day:number;title:string;tool:string;ingredients:(Omit<ShoppingDraft,"checked">&{checked?:boolean})[];steps:string[]}
type WeeklyOffer=Omit<PriceOffer,'source_type'> & {source_type:PriceOffer['source_type']|'live'|'wholesale'|'reference';product_title?:string};
export interface PlanPurchase {name:string;quantity:number;unit:string;offer:WeeklyOffer;packs:number;total:number}
export interface MealPlan {id:number;plan_number?:number;budget:number|null;people:number;scope:'dinner';estimated_total:number|null;days:PlanDay[];purchases:PlanPurchase[];created_at:string}
export function planPayload(f:FormData){
  // 採買數量上限 999999 不等於預算上限 1000000，單獨驗證兩位小數。
  const raw=value(f,'budget').trim(),p=value(f,'people').trim();
  if(!/^\d+(?:\.\d{1,2})?$/.test(raw)||!/^\d+$/.test(p))throw Error('預算最多兩位小數，人數必須整數');
  const [a,b='']=raw.split('.');
  if(a.length>20)throw Error('預算超出上限');
  const cents=BigInt(a)*100n+BigInt(b.padEnd(2,'0')),people=Number(p);
  if(cents<100n||cents>100000000n||!Number.isInteger(people)||people<1||people>12)throw Error('預算 1～1000000 元、人數 1～12');
  return {budget:Number(cents)/100,people};
}
export function displayWeek(v:string){
  if(!/^\d{4}-\d{2}-\d{2}$/.test(v)||v<'0001-01-01')throw Error('請選擇有效日期');
  const d=new Date(v+'T00:00:00Z');
  if(!Number.isFinite(+d)||d.toISOString().slice(0,10)!==v)throw Error('日期不合法');
  const dates=weekDates(0,v);if(dates.some(x=>!/^\d{4}-\d{2}-\d{2}$/.test(x)||x<'0001-01-01'))throw Error('顯示週超出日期範圍');
  return dates[0];
}
export function planID(v:unknown){
  const raw=String(v??''),n=Number(raw);if(!/^[1-9]\d*$/.test(raw)||!Number.isSafeInteger(n))throw Error('計畫編號須為正整數');return n;
}
export function planShoppingPayload(p:MealPlan,f:FormData){
  const indices=[...new Set(f.getAll('purchase').map(String))];
  if(indices.length<1||indices.length>100)throw Error('請勾選 1～100 項採買需求');
  return {items:indices.map(v=>{
    const x=p.purchases[Number(v)];if(!/^\d+$/.test(v)||!x)throw Error('項目不在此計畫');
    return {name:x.name,unit:x.unit,quantity:quantity(value(f,'quantity-'+v)),checked:false};
  })};
}
export const money=(n:number|null)=>n===null?'不估價':'NT$ '+n.toLocaleString('zh-TW',{maximumFractionDigits:0});
export const difference=(p:MealPlan)=>p.budget===null||p.estimated_total===null?null:Math.round((p.budget-p.estimated_total)*100)/100;
export const hasDemo=(p:MealPlan)=>p.purchases.some(x=>x.offer.source_type==='demo');
const disclaimer='<p class="notice">七天七餐晚餐的採買預算估算，非全日飲食、健康或減重計畫。依預算、廚具與選用條件排列，不為湊預算縮減份量，按完整食材用量估價，不讀取冰箱庫存。請核對食材與調味料成分、交叉接觸，報價及供貨不代表現況。估價不含運費、促銷或其他餐次。</p>';
const link=(p:string|number,label:string)=>'<a class="action" href="#'+E(p)+'">'+E(label)+'</a>';
function summary(p:MealPlan){
  if(p.budget===null)return '<p>不估價 · '+E(p.people)+' 人 · 未產生採買報價</p>';
  return '<div class="summary-grid plan-metrics">'+[['七餐預算',money(p.budget)],['採買估價',money(p.estimated_total)],['預估預算差額',money(difference(p))],['晚餐人數',p.people+' 人']].map(([k,v])=>'<div class="metric"><span>'+k+'</span><strong>'+E(v)+'</strong></div>').join('')+'</div><p class="notice">'+(hasDemo(p)?'此計畫包含合成展示報價，總額與差額僅為展示估算，不能視為實際省下的金額。':'賣場商品按整包計價。'+(p.purchases.some(x=>x.offer.source_type==='wholesale')?'本計畫含農糧署批發均價，依重量估算，零售價可能較高。':'')+'賣場與批發行情每小時嘗試更新，快取最長 24 小時。')+'</p>';
}
function priceDetails(p:MealPlan){
  const rows=p.purchases.map(item=>{
    const o=item.offer;
    if(o.source_type==='wholesale')return '<li><strong>'+E(item.name)+' · '+E(money(item.total))+'</strong> '+E(o.store)+' · '+E(o.product_title)+' · '+E(item.quantity)+' 克 × 每公斤約 '+E(money(o.price))+source(o)+'</li>';
    return '<li><strong>'+E(item.name)+' · '+E(money(item.total))+'</strong> '+E(o.store)+
      '<p>'+E(o.product_title??item.name)+' · 需買 '+E(item.quantity)+' '+E(item.unit)+' · 每包 '+E(o.package_quantity)+' '+E(item.unit)+' · '+item.packs+' 包 × '+E(money(o.price))+'</p>'+source(o)+'</li>';
  });
  return rows.length?'<details class="card m6-quotes"><summary>賣場報價與更新時間（'+rows.length+' 項）</summary><p class="muted">顯示排程當時採用的報價。儲存後保留原價，不隨行情變動。</p><ul>'+rows.join('')+'</ul></details>':'';
}
function source(o:WeeklyOffer){
  if(o.source_type==='demo')return '<p class="muted">合成展示價・無實際來源</p>';
  const href=safeSource(o.source_url);
  if(o.source_type==='reference')return '<p>酒廠公告參考價，非即時售價。'+(href?'<a href="'+E(href)+'" target="_blank" rel="noopener noreferrer">查看官方公告</a>':'')+'</p>';
  if(o.source_type==='wholesale')return '<p>交易日 '+E(o.observed_at?.slice(0,10))+(href?' · <a href="'+E(href)+'" target="_blank" rel="noopener noreferrer">農糧署行情</a>':'')+'</p>';
  return '<p class="muted">報價更新時間（台灣） '+E(o.observed_at?new Date(o.observed_at).toLocaleString('zh-TW',{timeZone:'Asia/Taipei'}):'未提供')+' '+(href?'<a href="'+E(href)+'" target="_blank" rel="noopener noreferrer">查看來源</a>':'')+'</p>';
}
export interface PlanCalendar {
  loadWeek:(week:string)=>Promise<MealPlan|null>;
  selectWeek:(week:string)=>void;
  getWeek:()=>string;
}
export function createMealPlans({root,heading,go,active,toast,bindForm}:ViewContext){
  const weekKey='freshchef.m6.week';
  let week=weekDates()[0],plans=new Map<string,MealPlan>(),generation=0,pending=false;
  root.addEventListener('recipe-rating-saved',e=>{
    const out=(e as CustomEvent<RatingResult>).detail;
    for(const plan of plans.values())for(const day of plan.days)for(const dish of day.courses??[day])updateRating(dish,out);
  });
  const lastWeek=sessionStorage.getItem(weekKey);
  if(lastWeek){
    try{week=displayWeek(lastWeek);}catch{sessionStorage.removeItem(weekKey);}
  }
  const reset=()=>{sessionStorage.removeItem(weekKey);week=weekDates()[0];plans.clear();pendingSelection=undefined;generation++;pending=false;};
  const selectWeek=(w:string)=>{week=displayWeek(w);sessionStorage.setItem(weekKey,week);};
  const getPlan=(w:string)=>plans.get(w)??null;
  async function loadWeek(start:string){
    const version=generation;
    const {id}=await api<{id:number|null}>('member','/meal-plans/week/'+start);
    const plan=id?await api<MealPlan>('member','/meal-plans/'+id):null;
    if(version===generation){
      if(plan)plans.set(start,plan);
      else plans.delete(start);
    }
    return plan;
  }
  const getWeek=()=>week;
  function failure(page:number,n:number,e:unknown){
    if(!active(n))return;root.innerHTML=heading(page,'讀取失敗')+'<div class="card">'+errorBlock+'<div class="bar">'+link(16,'回一週規劃')+link(3,'回首頁')+'</div></div>';
    root.querySelector<HTMLElement>('[data-error]')!.textContent=errorText(e);
  }
  function dinnerCard(day:PlanDay,draft=false,rate=!draft){
    const rows=day.courses!.map((item,i)=>{
      const swap=draft?'<button type="button" class="m6-one" data-swap="'+day.day+'" data-course="'+i+'" aria-label="替換'+E(item.title)+'">'+(i?'換這道':'換主食')+'</button>':'';
      return '<details><summary>'+swap+'<span>'+E(i?'菜 '+i:'主食')+'</span>'+E(item.title)+'</summary>'+
        '<p>廚具：'+E(item.tool)+'</p><ul>'+item.ingredients.map(x=>'<li>'+E(x.name)+' '+E(x.quantity??'')+' '+E(x.unit)+'</li>').join('')+
        '</ul><ol>'+item.steps.map(step=>'<li>'+E(step)+'</li>').join('')+'</ol>'+
        (rate&&item.catalog_id?ratingWidget(item,'/recipe-catalog/'+item.catalog_id+'/rating'):'')+'</details>';
    });
    const frozen=day.freeze?.length?'<p class="muted">週一分裝冷凍 · '+day.freeze.map(x=>E(x.name)+'（冷凍參考 '+E(x.days)+' 天）').join('、')+'。用餐前預留解凍時間。</p>':'';
    const h=day.storage_hint;
    const hint=h?'<p class="muted">優先食材 · '+E(h.name)+'（'+E(h.method)+'約 '+E(h.days)+' 天'+(h.inferred?'，同類推估':'')+'）'+
      (day.day-1>h.days?'，建議分批採買':'')+'</p>':'';
    const weekday='週'+'一二三四五六日'[day.day-1];
    return '<article class="card m6-dinner"><div class="bar"><h3>'+weekday+'</h3>'+
      (draft?'<button type="button" data-swap="'+E(day.day)+'">換'+weekday+'的菜</button>':'')+'</div>'+hint+frozen+rows.join('')+'</article>';
  }
  function weekRange(start:string){
    return start+' ～ '+weekDates(0,start)[6];
  }
  function setupDays(container:HTMLElement,day?:number){
    const buttons=container.querySelectorAll<HTMLButtonElement>('[data-weekday]');
    const cards=container.querySelectorAll<HTMLElement>('.m6-days > article');
    function show(index:number){
      buttons.forEach((button,i)=>button.setAttribute('aria-pressed',String(i===index)));
      cards.forEach((card,i)=>card.classList.toggle('m6-current',i===index));
    }
    buttons.forEach((button,i)=>button.onclick=()=>show(i));
    const today=Array.from(buttons).findIndex(b=>b.dataset.weekday===taipeiDate());
    show(day===undefined?Math.max(today,0):day-1);
  }
  function displayPlan(p:MealPlan,draft=false,shownWeek:string|null=week,preview=false){
    const title=preview?'預覽食譜計畫':draft?'草稿 · 尚未儲存':'本週食譜計畫';
    const number=draft?'':'　·　計畫 #'+E(p.plan_number??p.id);
    const dates=shownWeek?weekDates(0,shownWeek):[];
    const tabs=p.days.map(d=>{
      const date=dates[d.day-1]??'';
      return '<button type="button" data-weekday="'+E(date)+'" aria-label="週'+'一二三四五六日'[d.day-1]+' '+E(date)+'">'+'一二三四五六日'[d.day-1]+'<small>'+E(date.slice(-2))+'</small></button>';
    }).join('');
    return '<section class="card m6-plan"><h2>'+title+'</h2><p>'+(preview?'原始週次 ':'顯示週 ')+E(shownWeek?weekRange(shownWeek):'舊版未指定週次')+number+'</p>'+summary(p)+(p.budget===null?'':priceDetails(p))+
       (preview||draft||p.budget===null?'':p.purchases.length?link('17/'+p.id,'確認一週食材採買'):'<p>無需採買。</p>')+
       '<div class="m6-tabs" role="group" aria-label="選擇星期">'+tabs+'</div>'+
       '<div class="grid market-grid m6-days">'+p.days.map(d=>d.courses?dinnerCard(d,draft,!preview&&(!draft||p.budget===null)):'<article class="card"><h3>第 '+E(d.day)+' 天 · '+E(d.title)+'</h3>'+
       (d.demo_portions?'<p>份量含估算換算，水不計價</p>':'')+
       (draft?'<button type="button" data-swap="'+E(d.day)+'">換週'+'一二三四五六日'[d.day-1]+'的菜</button>':'')+
       (d.main_group?'<p>主要食材類別 · '+E(d.main_group)+'</p>':'')+
       (d.fresh?.length?'<strong>優先使用 '+E(d.fresh.join('、'))+'</strong>':'')+
       (d.missing_groups?'<p>'+E(d.missing_groups.length?'建議補充 '+d.missing_groups.join('、'):'含主食、蔬菜及蛋白質')+'</p>':'')+
       '<p>廚具：'+E(d.tool)+'</p><ul>'+d.ingredients.map(x=>'<li>'+E(x.name)+' '+E(x.quantity)+' '+E(x.unit)+'</li>').join('')+'</ul><ol>'+d.steps.map(s=>'<li>'+E(s)+'</li>').join('')+'</ol>'+(draft||preview?'':ratingWidget(d,'/meal-plans/'+p.id+'/days/'+d.day+'/rating'))+'</article>').join('')+'</div></section>';
  }
  type SavedPlan=Pick<MealPlan,'id'|'plan_number'|'created_at'|'people'|'budget'> & {week_start:string|null};
  function historyForm(history:SavedPlan[]){
    const title=panelTitle('已保存計畫（'+history.length+' / 30）',true);
    if(!history.length)return '<section class="card">'+title+'<p>尚無已保存計畫，確認草稿後即可在這裡取回。</p></section>';
    const options=history.map(plan=>{
      const saved=new Date(plan.created_at).toLocaleString('zh-TW',{timeZone:'Asia/Taipei',hour12:false});
      const start=plan.week_start?'週起日 '+plan.week_start:'舊版計畫';
      const label=['#'+(plan.plan_number??plan.id),money(plan.budget),plan.people+' 人',start,saved+' 儲存'].join(' · ');
      return '<option value="'+E(plan.id)+'">'+E(label)+'</option>';
    }).join('');
    return '<form id="restore-plan" class="card form">'+title+
      '<div class="m6-restore"><label>選擇計畫（最新在前）<span class="plan-picker"><span aria-hidden="true" class="plan-selection"></span><select name="id" required>'+options+'</select></span></label>'+
      '<button type="submit">預覽計畫</button><button type="button" id="apply-plan" class="primary">套用計畫</button><button type="button" class="m6-delete" id="delete-plan">刪除計畫</button></div>'+errorBlock+
      '<p class="muted">套用會沿用原菜單與原報價，不新增保存筆數。最多保存 30 筆。額滿時先移除最早保存且未套用的計畫，再考慮僅用於過去週次的計畫。本週與未來計畫受保護，編號不重複使用。</p></form>';
  }
  function setupCalendar(history:SavedPlan[],target:string){
    const calendar=root.querySelector<HTMLElement>('.m6-calendar')!;
    const body=calendar.querySelector<HTMLElement>('#m6-month')!;
    const today=taipeiDate();
    let month=(weekDates(0,today)[0]===target?today:target).slice(0,7);
    const lookups=new Map<string,Promise<number|null>>();
    function changeWeek(monday:string){
      if(monday===target||root.querySelector('#apply-plan:disabled, #confirm-plan button:disabled'))return;
      if(root.querySelector('#confirm-plan')&&!confirm('切換週次會清除尚未儲存的草稿，確定切換？'))return;
      const picker=root.querySelector<HTMLSelectElement>('#restore-plan select');
      pendingSelection=picker?Number(picker.value):undefined;
      selectWeek(monday);
      go(16);
    }
    for(const button of calendar.querySelectorAll<HTMLButtonElement>('[data-shift]')){
      const offset=Number(button.dataset.shift);
      button.onclick=()=>changeWeek(offset?weekDates(offset,target)[0]:weekDates()[0]);
    }
    function draw(){
      const first=month+'-01';
      const weeks=Array.from({length:6},(_,i)=>weekDates(i,first))
        .filter(dates=>dates.some(d=>d.startsWith(month)));
      calendar.querySelector('h2')!.textContent=month.slice(0,4)+' 年 '+Number(month.slice(5))+' 月';
      body.innerHTML='<div class="m6-month-row m6-weekdays">'+
        [...'一二三四五六日','計畫'].map(day=>'<span>'+day+'</span>').join('')+'</div>'+
        weeks.map(dates=>'<button type="button" class="m6-month-row" data-week="'+dates[0]+'"'+
          (dates[0]===target?' aria-current="true"':'')+'>'+
          dates.map(d=>'<span class="'+(d.startsWith(month)?'':'outside')+(d===today?' today':'')+'">'+Number(d.slice(-2))+'</span>').join('')+
          '<strong>…</strong></button>').join('');
      for(const row of body.querySelectorAll<HTMLButtonElement>('button[data-week]')){
        const monday=row.dataset.week!;
        row.onclick=()=>changeWeek(monday);
        if(!lookups.has(monday)){
          lookups.set(monday,api<{id:number|null}>('member','/meal-plans/week/'+monday).then(r=>r.id));
        }
        const badge=row.querySelector('strong')!;
        lookups.get(monday)!.then(id=>{
          const plan=history.find(h=>h.id===id);
          badge.textContent=plan?'#'+(plan.plan_number??id):id===null?'—':'?';
          row.setAttribute('aria-label',monday+' 當週，'+(plan?'計畫 '+badge.textContent:id===null?'未設定':'請重新整理'));
        }).catch(()=>{lookups.delete(monday);badge.textContent='?';badge.title='讀取失敗';});
      }
    }
    for(const button of calendar.querySelectorAll<HTMLButtonElement>('[data-month]')){
      button.onclick=()=>{
        const delta=Number(button.dataset.month);
        const date=new Date(month+'-01T00:00:00Z');
        date.setUTCMonth(date.getUTCMonth()+delta);
        if(date.getUTCFullYear()<1||date.getUTCFullYear()>9999)return;
        month=delta?date.toISOString().slice(0,7):today.slice(0,7);
        draw();
      };
    }
    draw();
    return ()=>{lookups.clear();draw();};
  }
  function panelTitle(label:string,collapsed:boolean){
    return '<h2 class="m6-heading"><span>'+label+'</span><button type="button" aria-expanded="'+!collapsed+'">'+label+'</button></h2>';
  }
  let pendingSelection:number|undefined;
  async function planning(n:number,ident?:string){
    root.innerHTML=heading(16,'依預算規劃七天晚餐')+'<p>讀取中…</p>';
    try{
      const target=week;
      const history=await api<SavedPlan[]>('member','/meal-plans');
      if(!active(n))return;
      const existing=await loadWeek(target);
      if(!active(n))return;
      const weekStatus=(plan:MealPlan|null)=>plan?'本週計畫 #'+(plan.plan_number??plan.id):'本週無計畫';
      root.innerHTML=heading(16,'一週晚餐規劃')+
        `<div class="weekly-forms"><div class="m6-column">
        <form id="plan-form" class="card form">
          <div class="m6-settings">
          ${panelTitle('建立新計畫',!!existing)}
          <div class="m6-fields">
            <label id="m6-budget">七餐採買預算（TWD）<input name="budget" type="number" min="1" max="1000000" step="1" required placeholder="例如 2000"></label>
            <label>用餐人數<input name="people" type="number" min="1" max="12" step="1" required value="2"></label>
            <label>每晚餐點<select name="dish_count">${[1,2,3,4,5].map(i=>'<option value="'+i+'">'+i+' 道菜 ＋ 1 道主食</option>').join('')}</select></label>
          </div>
          <div class="m6-options"><label><input type="checkbox" name="estimate" checked>估算採買費用</label>
          <label><input type="checkbox" name="allow_freezing" checked>允許冷凍保存肉類與魚蝦</label>
          <label><input type="checkbox" name="preferences">套用偏好</label>
          <label><input type="checkbox" name="exclude">另排除不喜歡的食材</label></div>
          <div class="m6-guide"><strong>排程規則說明</strong><button type="button" aria-expanded="false">排程規則說明</button><p class="muted">假設週一一次買齊，先為週末保留耐放食材。依已知保存天數選菜，未收錄的食材請自行核對包裝與保存方式。<br>自動排除過敏原、忌口與 1～2 星料理。勾選「套用偏好」會依<a href="#21">料理日記</a>的星等，優先安排 4～5 星料理及相似食材、菜系。</p></div>
          ${errorBlock}</div>
          <div class="m6-actions"><div class="m6-footer"><button type="submit" class="primary">產生一週草稿</button>
          <a href="#7">設定廚具</a><a href="#19">家庭限制</a></div>
          <small id="m6-help">依七餐完整用量估價，不扣除冰箱庫存。</small></div>
        </form></div>
        <div class="m6-column"><section class="card m6-calendar" aria-label="每週計畫月曆">
          <div><div class="m6-month-head"><h2 aria-live="polite"></h2>
            <button type="button" data-month="-1" aria-label="上個月">‹</button>
            <button type="button" data-month="0">本月</button>
            <button type="button" data-month="1" aria-label="下個月">›</button>
          </div><div id="m6-month"></div></div>
          <div><div class="m6-navigation">
            <button type="button" data-shift="-1">‹ 上週</button>
            <button type="button" data-shift="0">本週</button>
            <button type="button" data-shift="1">下週 ›</button>
          </div>
          <div class="m6-range">${E(weekRange(target))}<strong id="m6-week-status" role="status">${E(weekStatus(existing))}</strong></div></div>
        </section></div></div>
        <div class="m6-history">${historyForm(history)}</div>
        <dialog class="m6-modal" aria-label="預覽食譜計畫"></dialog>`+
        '<div id="preview" aria-live="polite"></div>'+
        '<div id="saved-plan"></div>'+
        '<dialog class="m6-remove-dialog" aria-labelledby="m6-remove-title"></dialog>';
      const saved=root.querySelector<HTMLElement>('#saved-plan')!;
      const removeDialog=root.querySelector<HTMLDialogElement>('.m6-remove-dialog')!;
      let changing=false;
      function renderSaved(plan:MealPlan|null){
        root.querySelector('#m6-week-status')!.textContent=weekStatus(plan);
        saved.innerHTML=plan?displayPlan(plan,false,target):
          '<div class="card"><h2>本週食譜計畫</h2><p>顯示週 '+E(weekRange(target))+'　·　此週尚無已確認計畫。</p></div>';
        if(!plan)return;
        setupDays(saved);
        const cancel=document.createElement('button');
        cancel.type='button';
        cancel.textContent='取消套用';
        cancel.className='m6-unassign';
        saved.querySelector('h2')!.before(cancel);
        cancel.onclick=async()=>{
          if(changing||!confirm('取消 '+weekRange(target)+' 的計畫 #'+(plan.plan_number??plan.id)+'？保留已保存計畫及其他週次。'))return;
          changing=true;
          cancel.disabled=true;
          try{
            await api('member','/meal-plans/'+plan.id+'/apply/'+target,{method:'DELETE'});
            if(!active(n))return;
            plans.delete(target);
            renderSaved(null);
            refreshCalendar();
            toast('已取消本週套用，保存的菜單仍可使用');
          }catch(e){if(active(n))toast(errorText(e));}
          finally{changing=false;cancel.disabled=false;}
        };
      }
      renderSaved(existing);
      function bindToggles(){
        for(const toggle of root.querySelectorAll<HTMLButtonElement>('.m6-heading button, .m6-guide button')){
          toggle.onclick=()=>toggle.setAttribute('aria-expanded',String(toggle.getAttribute('aria-expanded')!=='true'));
        }
      }
      bindToggles();
      const refreshCalendar=setupCalendar(history,target);
      const form=root.querySelector<HTMLFormElement>('#plan-form')!;
      const estimate=form.querySelector<HTMLInputElement>('[name=estimate]')!;
      const budget=form.querySelector<HTMLInputElement>('[name=budget]')!;
      const syncEstimate=()=>{
        budget.disabled=!estimate.checked;
        budget.required=estimate.checked;
        form.querySelector<HTMLElement>('#m6-budget')!.hidden=!estimate.checked;
        form.querySelector('button[type=submit]')!.textContent=estimate.checked?'產生一週草稿':'產生不估價草稿';
        form.querySelector('#m6-help')!.textContent=estimate.checked?'依七餐完整用量估價，不扣除冰箱庫存。':'不查價、不讀取冰箱，可換菜、評分及儲存計畫。';
      };
      estimate.addEventListener('change',syncEstimate);
      syncEstimate();
      const picker=root.querySelector<HTMLSelectElement>('#restore-plan select');
      if(picker){
        const display=root.querySelector<HTMLElement>('#restore-plan .plan-selection')!;
        const sync=()=>{display.textContent=picker.selectedOptions[0]?.text??'';};
        const selection=ident?planID(ident):pendingSelection??existing?.id;
        pendingSelection=undefined;
        const chosen=history.find(h=>h.id===selection);
        if(chosen)picker.value=String(chosen.id);
        sync();
        picker.addEventListener('change',sync);
        const apply=root.querySelector<HTMLButtonElement>('#apply-plan')!;
        const dialog=root.querySelector<HTMLDialogElement>('.m6-modal')!;
        const previewButton=root.querySelector<HTMLButtonElement>('#restore-plan button[type=submit]')!;
        const applyPlan=async(selected:number)=>{
          const previous=getPlan(target);
          const next=history.find(h=>h.id===selected);
          if(changing||!next||apply.disabled||root.querySelector('#confirm-plan button:disabled'))return;
          if(previous?.id===selected){dialog.close();toast('本週已套用此計畫');return;}
          if(previous&&!confirm(weekRange(target)+'，將本週計畫 #'+(previous.plan_number??previous.id)+' 改為 #'+(next.plan_number??next.id)+'？原計畫仍會保留在已保存計畫中。'))return;
          dialog.close();
          changing=true;
          apply.disabled=previewButton.disabled=picker.disabled=true;
          try{
            const plan=await api<MealPlan>('member','/meal-plans/'+selected);
            if(!active(n))return;
            await api('member','/meal-plans/'+selected+'/apply/'+target,{method:'POST',data:{}});
            if(!active(n))return;
            plans.set(target,plan);
            refreshCalendar();
            renderSaved(plan);
            toast('已套用計畫 #'+(plan.plan_number??plan.id)+' 至 '+target+' 當週');
            saved.scrollIntoView({block:'start'});
          }catch(e){if(active(n))toast(errorText(e));}
          finally{changing=false;apply.disabled=previewButton.disabled=picker.disabled=false;}
        };
        apply.onclick=()=>void applyPlan(planID(picker.value));
        const remove=root.querySelector<HTMLButtonElement>('#delete-plan')!;
        remove.onclick=async()=>{
          if(changing)return;
          const selected=history.find(h=>h.id===Number(picker.value));
          if(!selected)return;
          const path='/meal-plans/'+selected.id;
          remove.disabled=true;
          try{
            const weeks=await api<string[]>('member',path+'/weeks');
            if(!active(n)||changing)return;
            removeDialog.innerHTML='<h2 id="m6-remove-title">刪除計畫 #'+E(selected.plan_number??selected.id)+'？</h2>'+
              (weeks.length?'<p>以下 '+weeks.length+' 個週次將變為無計畫。</p><ul>'+
                weeks.map(start=>'<li>'+E(weekRange(start))+'</li>').join('')+'</ul>':'<p>此計畫尚未套用至任何週次。</p>')+
              '<p>刪除後無法復原。已加入採買清單的項目會保留。</p>'+errorBlock+
              '<div class="bar"><button type="button" autofocus>取消</button><button type="button" class="m6-delete">確認刪除</button></div>';
            removeDialog.querySelector<HTMLButtonElement>('button')!.onclick=()=>removeDialog.close();
            const confirmDelete=removeDialog.querySelector<HTMLButtonElement>('.m6-delete')!;
            confirmDelete.onclick=async()=>{
              if(changing)return;
              changing=true;
              confirmDelete.disabled=true;
              try{
                await api('member',path,{method:'DELETE',data:weeks});
                if(!active(n))return;
                removeDialog.close();
                for(const [start,plan] of plans)if(plan.id===selected.id)plans.delete(start);
                if(weeks.includes(target))renderSaved(null);
                history.splice(history.indexOf(selected),1);
                picker.querySelector('option[value="'+selected.id+'"]')?.remove();
                if(history.length){
                  for(const label of root.querySelectorAll('#restore-plan .m6-heading > *')){
                    label.textContent='已保存計畫（'+history.length+' / 30）';
                  }
                  sync();
                }else{
                  root.querySelector('.m6-history')!.innerHTML=historyForm(history);
                  bindToggles();
                }
                refreshCalendar();
                toast('已刪除計畫 #'+(selected.plan_number??selected.id));
              }catch(e){
                if(active(n))removeDialog.querySelector('[data-error]')!.textContent=errorText(e);
              }finally{changing=false;confirmDelete.disabled=false;}
            };
            removeDialog.showModal();
          }catch(e){if(active(n))toast(errorText(e));}
          finally{remove.disabled=false;}
        };
        async function openPreview(selected:number){
          const plan=await api<MealPlan>('member','/meal-plans/'+selected);
          if(!active(n))return;
          const start=history.find(row=>row.id===selected)?.week_start;
          dialog.innerHTML='<div class="m6-dialog-bar"><button type="button">關閉</button><button type="button" class="primary">套用至 '+E(weekRange(target))+'</button></div>'+
            displayPlan(plan,false,start??null,true);
          dialog.querySelector<HTMLButtonElement>('button')!.onclick=()=>dialog.close();
          dialog.querySelector<HTMLButtonElement>('.primary')!.onclick=()=>void applyPlan(selected);
          setupDays(dialog);
          dialog.showModal();
          dialog.scrollTop=0;
        }
        bindForm('restore-plan',async f=>openPreview(planID(value(f,'id'))));
        if(ident&&chosen&&chosen.id!==existing?.id)openPreview(chosen.id).catch(e=>{if(active(n))toast(errorText(e));});
      }
      let revision=0;
      root.querySelector('#plan-form')!.addEventListener('input',()=>{
        revision++;
        root.querySelector('#preview')!.textContent='';
      });
      bindForm('plan-form',async(f,alive)=>{
        if(pending)throw Error('已有計畫產生請求正在處理');
        const options={allow_freezing:f.has('allow_freezing'),dish_count:Number(value(f,'dish_count')),exclude:f.has('exclude'),preferences:f.has('preferences')};
        const version=revision,g=generation,t=token('member'),preview=root.querySelector<HTMLElement>('#preview')!;
        preview.textContent='正在安排七天晚餐…';
        pending=true;
        try{
          const settings=f.has('estimate')?planPayload(f):{estimate:false,people:Number(value(f,'people'))};
          const data={...settings,week_start:target,...options};
          type Draft={plan:MealPlan;mode:string;preference_available:boolean;snapshot:string;signature:string};
          const first=await api<Draft>('member','/meal-plans/draft',{method:'POST',data});
          if(version!==revision||!alive()||g!==generation||t!==token('member'))return;
          const renderDraft=(d:Draft,notice='',selectedDay?:number)=>{
          preview.innerHTML='<p role="status">'+E(notice)+'</p><p>'+E(d.mode)+(data.preferences?(d.preference_available?' · 已套用個人星等偏好':' · 尚無評價，可在不估價預覽或已保存計畫點星評分'):'')+'</p>'+
            (d.mode==='規則排程'?'<p class="notice" role="alert">AI 未啟用或未能提供可用的排序，已改用規則排程。預算、人數與勾選設定已保留，可直接換菜或重新排週。</p>':'')+
            displayPlan(d.plan,true)+'<form id="confirm-plan" class="card form">'+errorBlock+
            '<p>草稿保留 30 分鐘。確認後儲存至 '+E(target)+' 當週。</p><button type="submit" class="primary">確認並儲存計畫</button></form>';
          setupDays(preview,selectedDay);
          for(const button of preview.querySelectorAll<HTMLButtonElement>('[data-swap]')){
            button.onclick=async(event)=>{
              event.preventDefault();
              const course=button.dataset.course===undefined?undefined:Number(button.dataset.course);
              const controls=preview.querySelectorAll('button');
              controls.forEach(b=>b.disabled=true);
              const day=Number(button.dataset.swap);
              const status=preview.querySelector<HTMLElement>('[role=status]')!;
              status.textContent=d.plan.budget===null?'正在換菜…':'正在重新計算七餐預算…';
              try{
                const next=await api<Draft>('member','/meal-plans/swap',{method:'POST',
                  data:{signature:d.signature,snapshot:d.snapshot,day,course}});
                if(!alive()||version!==revision||!button.isConnected)return;
                const changed=next.plan.days[day-1];
                const message='已換成 '+(course===undefined?changed.title:changed.courses![course].title)+
                  (next.plan.budget===null?'':'，整週估價 '+money(next.plan.estimated_total));
                renderDraft(next,message,day);
                toast(message);
                const selector=course===undefined?':not([data-course])':'[data-course="'+course+'"]';
                preview.querySelector<HTMLButtonElement>('[data-swap="'+day+'"]'+selector)?.focus();
              }catch(e){status.textContent=errorText(e);toast(errorText(e));}
              finally{controls.forEach(b=>b.disabled=false);}
            };
          }
          bindForm('confirm-plan',async(_,current)=>{
            const previous=getPlan(target);
            if(changing||root.querySelector('#apply-plan:disabled'))throw Error('請等待計畫套用完成');
            if(previous&&!confirm('儲存草稿並取代 '+weekRange(target)+' 的計畫 #'+(previous.plan_number??previous.id)+'？'))return;
            changing=true;
            try{await api<{id:number}>('member','/meal-plans/confirm',{method:'POST',data:{signature:d.signature,snapshot:d.snapshot}});
            }finally{changing=false;}
            if(current()){plans.clear();toast('已保存計畫');go(16);}
          });
          };
          renderDraft(first);
          preview.scrollIntoView({block:'start'});
        }catch(e){
          preview.textContent='';
          throw e;
        }finally{if(g===generation)pending=false;}
      });
    }catch(e){failure(16,n,e);}
  }
  async function weeklyShopping(n:number,ident:string){
    root.innerHTML=heading(17,'讀取已保存計畫採買快照')+'<p>讀取中…</p>';
    try{
      const p=await api<MealPlan>('member','/meal-plans/'+planID(ident));if(!active(n))return;
      if(p.budget===null){root.innerHTML=link('16/'+p.id,'不估價計畫，返回查看菜單');return;}
      root.innerHTML=heading(17,'計畫 #'+(p.plan_number??p.id)+' · 採買需求')+summary(p)+disclaimer+
        '<form id="weekly-shopping" class="card form"><h2>確認加入採買項目</h2><p class="muted">預設為計畫保存時的採買需求，新計畫按七餐完整用量估價；調整需求不會重算已存報價。待買同名同單位取較大需求，不增加或扣減庫存。</p>'+
        p.purchases.map((x,i)=>'<div class="market-offer"><div><label class="check-row"><input type="checkbox" name="purchase" value="'+i+'" checked><strong>'+E(x.name)+'</strong></label><p>需求：'+E(x.quantity)+' '+E(x.unit)+'</p><p>'+E(x.offer.store)+' · '+(x.offer.source_type==='wholesale'?'按重量估算':E(x.packs)+' 包 × '+E(x.offer.package_quantity)+' '+E(x.unit))+' · '+E(money(x.total))+'</p><p class="muted">'+(x.offer.availability==='unknown'?'供貨未知':'觀測時有貨')+'</p>'+source(x.offer)+'</div><label>確認需求（'+E(x.unit)+'）<input name="quantity-'+i+'" type="number" min="0.001" max="999999" step="0.001" required value="'+E(x.quantity)+'"></label></div>').join('')+errorBlock+'<div class="bar"><button class="primary" type="submit">確認加入採買清單</button>'+link('16/'+p.id,'返回計畫')+link(12,'查看採買清單')+'</div></form>';
      bindForm('weekly-shopping',async(f,alive)=>{
        const data=planShoppingPayload(p,f);
        if(!confirm('確定將選定需求加入採買清單？不影響庫存。'))return;
        await api('member','/meal-plans/'+p.id+'/shopping',{method:'POST',data});if(alive()){toast('一週採買已加入');go(12);}
      });
    }catch(e){failure(17,n,e);}
  }
  return {planning,weeklyShopping,loadWeek,selectWeek,getWeek,reset};
}
