// --- sparklines ------------------------------------------------------------------
// A KPI tile is one number, and one number cannot say whether it is the top of a
// climb or the bottom of one. The spark is that shape and nothing else: no axis, no
// labels, no interaction — everything needed to read it precisely is in the chart
// directly below, and a tile that tried to be a chart would be a worse one.
//
// Drawn at its intrinsic pixel size, NOT stretched to the tile, for the reason the
// main chart is drawn 1:1: a viewBox scaled non-uniformly scales the strokes with
// it, and at this size a 1.4px line becoming 2px on the verticals is the whole
// drawing. It bins by the same ladder the chart uses (via uBin/binAt), so the tile
// and the chart under it can never be showing two different resolutions, and the
// period it settled on is named in the tile's own tooltip rather than left implied.
/**
 * The spark's intrinsic size in CSS pixels. It is drawn at exactly this size and
 * never stretched to the tile, which is what keeps its strokes at their declared
 * width.
 */
const SPW=76,SPH=20;
/**
 * The per-bin series behind the tile sparklines, binned by the same ladder the
 * chart uses so a tile and the chart under it can never show two resolutions.
 * @param {UsageFact[]} facts Rows the filter bar has already narrowed.
 * @returns {{period: string, series: {tokens: number[], cost: number[],
 *   msgs: number[], attributed: Array<number|null>}}} `period` is the bin width
 *   in words, which the tile's own tooltip reports. With no rows at all
 *   `series` is EMPTY rather than four arrays of zeros: uSpark() reads a missing
 *   key as "no series", which is what makes the tile say so instead of drawing a
 *   flat line through nothing.
 */
function uDaily(facts){
 const per=new Map();
 for(const f of facts){const d=f[F.ts].slice(0,10);
  const s=per.get(d)||[0,0,0,0];      // tokens, cost, msgs, unattributed tokens
  s[0]+=f[F.tokens];s[1]+=f[F.cost];s[2]+=f[F.msgs];
  if(f[F.attr]==='unattributed')s[3]+=f[F.tokens];
  per.set(d,s);}
 const ds=[...per.keys()].sort();
 if(!ds.length)return{period:'day',series:{}};
 const{size,bins}=uBin(ds),at=binAt(bins);
 const acc=bins.map(()=>[0,0,0,0]);
 for(const[d,s]of per){const i=at(d);for(let k=0;k<4;k++)acc[i][k]+=s[k];}
 return{period:size===1?'day':BINNAME[size],
   series:{tokens:acc.map(v=>v[0]),cost:acc.map(v=>v[1]),msgs:acc.map(v=>v[2]),
     // A bucket with no tokens has no coverage to report; carrying 0% would draw a
     // cliff to the floor on a quiet day and call it a collapse in attribution.
     attributed:acc.map(v=>v[0]?100*(v[0]-v[3])/v[0]:null)}};}

// `zero` is not decoration, it is the claim the drawing makes. A magnitude is
// measured from nothing, so its baseline is 0 and the area under it means the
// quantity. A SHARE is not: attribution moving 96% -> 99% against a 0..100 axis is
// three pixels of a solid block, which is a sparkline that says nothing while
// looking like it says something. A share is therefore scaled to its own range and
// drawn as a line alone — no area, because there is no zero for the area to be
// measured from, and a filled shape would invite exactly that reading.
/**
 * One sparkline: shape only - no axis, no labels, no interaction.
 * @param {Array<number|null>|undefined} vals One value per bin, oldest first.
 *   Nulls are GAPS and are dropped rather than plotted as zero.
 * @param {string} label Accessible name for the whole drawing.
 * @param {boolean} zero True for a magnitude, which is measured from 0 and gets
 *   a filled area under the line; false for a share, which is scaled to its own
 *   range and gets a line alone.
 * @returns {SVGSVGElement|null} null with fewer than two plottable points - one
 *   point is a claim about a trend from a single sample.
 */
function uSpark(vals,label,zero){
 // Two points make a line; one makes a claim about a trend from a single sample.
 // Nulls are gaps (a bucket with no tokens has no share to report) and are dropped
 // rather than plotted as zero, which would draw a cliff on a quiet day.
 const v=(vals||[]).filter(x=>x!=null);
 if(v.length<2)return null;
 const hi=Math.max(...v),lo=zero?Math.min(0,Math.min(...v)):Math.min(...v);
 const rng=(hi-lo)||1;
 const X=i=>SPW*i/(v.length-1),Y=x=>1.5+(SPH-3)*(1-(x-lo)/rng);
 const d=v.map((x,i)=>(i?'L':'M')+X(i).toFixed(1)+' '+Y(x).toFixed(1)).join('');
 const svg=svgEl('svg',{class:'uspark',width:SPW,height:SPH,
   viewBox:'0 0 '+SPW+' '+SPH,role:'img','aria-label':label});
 if(zero)svg.appendChild(svgEl('path',{class:'sa',
   d:d+'L'+SPW.toFixed(1)+' '+SPH+'L0 '+SPH+'Z'}));
 svg.appendChild(svgEl('path',{class:'sl',d:d}));
 svg.appendChild(svgEl('circle',{class:'sd',cx:SPW,cy:Y(v[v.length-1]).toFixed(1),
   r:1.7}));
 return svg;}

// --- metrics, all recomputed under the current filter --------------------------
/**
 * How much of the selection's spend is attributed, and to what.
 * @param {UsageFact[]} facts Rows the filter bar has already narrowed.
 * @returns {{attributed: number|null, task: number|null,
 *   by: Object<string, number>, tot: number}} `attributed` and `task` are
 *   percentages through uShare(), so both are null over an empty selection - a
 *   share of nothing is undefined, not 0% and certainly not 100%. `by` is tokens
 *   per attribution kind and `tot` the tokens they add up to.
 */
function uCoverage(facts){const by={},tot=facts.reduce((a,f)=>a+f[F.tokens],0);
 for(const f of facts)by[f[F.attr]]=(by[f[F.attr]]||0)+f[F.tokens];
 const un=by['unattributed']||0;
 return {attributed:uShare(tot-un,tot),task:uShare(by['task']||0,tot),by,tot};}
/**
 * How many of the plan's done tasks the selection's rows attribute any tokens
 * to. Mirrors `_done_task_coverage()` on the Python side.
 *
 * `done` is every done task in the WHOLE plan (`USAGE.taskMeta`), never
 * narrowed by the filter bar - narrowing the view must not shrink how much
 * finished work there is to cover. `priced` counts only those done tasks whose
 * OWN rows, from the `facts` handed in, sum to more than zero tokens - so
 * filtering the rows narrows the numerator alone. A row with no task id (the
 * main-loop sentinel `'--'`) cannot match a real task id, so that spend is
 * never attributed to either side of the count.
 * @param {UsageFact[]} facts Rows the filter bar has already narrowed.
 * @returns {{done: number, priced: number}|null} `null` when the plan has no
 *   done task, because a zero-of-zero would read as complete coverage of
 *   nothing.
 */
function uDoneCoverage(facts){const M=USAGE.taskMeta||{};
 const doneIds=Object.keys(M).filter(t=>(M[t]||{}).status==='done');
 if(!doneIds.length)return null;
 const doneSet=new Set(doneIds),tokens={};
 for(const f of facts){const t=f[F.task];
  if(doneSet.has(t))tokens[t]=(tokens[t]||0)+f[F.tokens];}
 return {done:doneIds.length,
   priced:Object.values(tokens).filter(n=>n>0).length};}
/**
 * The attribution-coverage sentence printed beside a cost/task figure, shared
 * between the cost-per-task tile and the routing table's caption so the two
 * cannot read differently about the same selection.
 *
 * The wording MIRRORS `coverage_sentence()` in `_usage_economics.py` and MUST
 * change with it - the panel cannot import that module, so the counts are
 * this file's own (`uDoneCoverage`) but the sentence they are poured into is
 * typed to match, not phrased independently. `tools/ui-tests/usage-edges.test.mjs`
 * asks Python for the sentence over the same counts and compares the two, so a
 * change on one side alone fails there.
 * @param {{done: number, priced: number}|null} cov `uDoneCoverage()`'s reading.
 * @returns {string|null} `null` when there is no done task in the plan to cover.
 */
function uCoverageLine(cov){
 if(!cov)return null;
 return 'Of the plan\'s '+cov.done+' done task(s), '+cov.priced
   +' are priced; main-loop spend is not attributed to a task.';}
/**
 * Cost per completed task, and what the tasks still open would cost at that
 * rate.
 *
 * `remaining` is counted over the WHOLE plan rather than over the filtered rows:
 * a task that has not run yet has no rows to be filtered, so narrowing the view
 * must not make the work left to do shrink with it. `doneTaskCoverage` is
 * `uDoneCoverage()`'s reading: how much of the plan's finished work `perTask`
 * actually rests on.
 * @param {UsageFact[]} facts Rows the filter bar has already narrowed.
 * @returns {{completed: number, remaining: number, gate: number,
 *   perTask: number|null, proj: {low: number, high: number}|null,
 *   doneTaskCoverage: {done: number, priced: number}|null}} `perTask` is
 *   null with no completed task to average, and `proj` is null below `gate`
 *   samples - the caller prints the gate and the sample size rather than a
 *   forecast nobody should act on.
 */
function uUnit(facts){const M=USAGE.taskMeta||{},cost={};
 for(const f of facts){const t=f[F.task];if(t&&t!=='--')cost[t]=(cost[t]||0)+f[F.cost];}
 const done=Object.keys(cost).filter(t=>(M[t]||{}).status==='done').map(t=>cost[t]);
 const remaining=Object.keys(M).filter(t=>['pending','in_progress','blocked']
   .includes((M[t]||{}).status)).length;
 const out={completed:done.length,remaining,gate:5,perTask:null,proj:null,
   doneTaskCoverage:uDoneCoverage(facts)};
 if(done.length)out.perTask=done.reduce((a,b)=>a+b,0)/done.length;
 // Same gate as the report: a forecast off too few samples is noise, so it is
 // suppressed rather than shown with false confidence. Branching on out.gate and
 // not on a second literal, because gate is the number the caller PRINTS - two
 // copies would let the message name a threshold the branch does not use.
 if(done.length>=out.gate){const s=[...done].sort((a,b)=>a-b),q=p=>s[Math.max(0,
   Math.min(s.length-1,Math.round(p*(s.length-1))))];
  out.proj={low:q(.25)*remaining,high:q(.75)*remaining};}
 return out;}
/**
 * What the selection spent on tasks that needed more than one attempt, and on
 * tasks that ended blocked.
 *
 * The same task can be in both sets, so `overlap` is reported rather than left
 * for a reader to assume the two figures are disjoint. `tot` is summed before
 * the plan lookup that can skip a row, so it counts every row - including spend
 * on a task the plan no longer knows about.
 * @param {UsageFact[]} facts Rows the filter bar has already narrowed.
 * @returns {{tot: number, re: number, bl: number, rn: number, bn: number,
 *   overlap: number}} Costs in USD (`tot`, `re`, `bl`) and task counts (`rn`
 *   retried, `bn` blocked, `overlap` in both).
 */
function uRetry(facts){const M=USAGE.taskMeta||{};let tot=0,re=0,bl=0;
 const rs=new Set(),bs=new Set();
 for(const f of facts){tot+=f[F.cost];const t=M[f[F.task]];if(!t)continue;
  if(uAtt(t)>1){re+=f[F.cost];rs.add(f[F.task]);}
  if(t.status==='blocked'){bl+=f[F.cost];bs.add(f[F.task]);}}
 return {tot,re,bl,rn:rs.size,bn:bs.size,
   overlap:[...rs].filter(x=>bs.has(x)).length};}
/**
 * Cost per task and mean attempts, per model, WITHIN each risk band.
 *
 * Within a band on purpose: hard work is routed to the stronger model
 * deliberately, so comparing spend per task across bands would flag a working
 * system as a fault. Both figures are per DISTINCT task, so a task billed across
 * twenty hourly rows still counts once.
 * @param {UsageFact[]} facts Rows the filter bar has already narrowed.
 * @returns {Array<{risk: string, model: string, tasks: number,
 *   perTask: number, att: number}>} Ordered by risk band, then model name. A row
 *   whose task the plan does not know about is absent rather than unrated: there
 *   is no band to file it under, and inventing one would put it in a comparison
 *   it was never part of.
 */
function uRouting(facts){const M=USAGE.taskMeta||{},acc={};
 for(const f of facts){const t=M[f[F.task]];if(!t)continue;
  const risk=t.risk||'unrated',model=f[F.model];
  acc[risk]=acc[risk]||{};
  const c=acc[risk][model]=acc[risk][model]||{cost:0,tasks:new Set(),att:[]};
  c.cost+=f[F.cost];
  if(!c.tasks.has(f[F.task])){c.tasks.add(f[F.task]);
   const a=uAtt(t);if(a!==null)c.att.push(a);}}
 const rows=[];
 for(const risk in acc)for(const model in acc[risk]){const c=acc[risk][model];
  rows.push({risk,model,tasks:c.tasks.size,perTask:c.cost/c.tasks.size,
    // null, not 0/0. Every task in this cell may record no attempts at all, and
    // `NaN.toFixed(1)` is the string "NaN" in a table cell - a figure nobody
    // could compute, printed as though somebody had.
    att:c.att.length?c.att.reduce((a,b)=>a+b,0)/c.att.length:null});}
 rows.sort((a,b)=>RISKS.indexOf(a.risk)-RISKS.indexOf(b.risk)||
   a.model.localeCompare(b.model));
 return rows;}
// vs the window immediately before this one, same length. Null when there is no
// prior period -- a first-run dashboard must not invent a trend.
//
// "All time" has no window, so it gets one: the last 30 days of the LEDGER against
// the 30 before them, anchored on the last day that has data rather than on the
// wall clock. Anchoring on today would make the default view of a ledger that
// stopped two months ago compare an empty window with an empty window and show no
// trend at all, forever — which is exactly the state a project is in when someone
// opens the panel to ask what it cost.
//
// Both date ranges travel with the number in `basis`, because "+18%" against an
// unnamed period is not a measurement.
/**
 * The tiles' trend: this window against the one immediately before it, of the
 * same length.
 * @param {UsageFact[]} facts Under a range preset, the rows already on screen;
 *   under "all time", the whole ledger, which this then slices itself.
 * @param {string[]} days Every ISO day in the selection, ascending. Only its
 *   last entry is read, and that is what anchors the all-time window on the
 *   LEDGER rather than on the clock.
 * @returns {{tokens: number|null, cost: number|null, msgs: number|null,
 *   attributed: number|null, label: string, basis: string}|null} null when
 *   either window is empty - a first-run dashboard must not invent a trend.
 *   `tokens`, `cost` and `msgs` are percentage CHANGES; `attributed` is a
 *   difference in percentage POINTS; `basis` names both date ranges, because a
 *   percentage against an unnamed period is not a measurement.
 */
function uDelta(facts,days){
 if(!days.length)return null;
 const all=UF.range==='all',span=all?30:parseInt(UF.range,10);
 const anchor=all?days[days.length-1]:dayIso(Math.floor(Date.now()/DAY_MS));
 // One boundary convention: the window is [cut, anchor], the one before it is
 // [prevCut, cut). Under a range preset `cut` is the same cut uFiltered() applies,
 // so the "now" side is exactly the rows the tiles are counting and `facts` can be
 // used as-is; under "all time" `facts` is the whole ledger and has to be sliced.
 const cut=dayIso(dnum(anchor)-span+(all?1:0)),prevCut=dayIso(dnum(cut)-span);
 const day=f=>f[F.ts].slice(0,10);
 const now=all?facts.filter(f=>day(f)>=cut):facts;
 const base=USAGE.facts.filter(f=>{const d=day(f);
  return d>=prevCut&&d<cut&&uMatch(f);});
 if(!base.length||!now.length)return null;
 const sum=a=>{let t=0,c=0,m=0,un=0;
  for(const f of a){t+=f[F.tokens];c+=f[F.cost];m+=f[F.msgs];
   if(f[F.attr]==='unattributed')un+=f[F.tokens];}
  return{tokens:t,cost:c,msgs:m,attributed:t?100*(t-un)/t:null};};
 const A=sum(now),B=sum(base);
 const pc=(x,y)=>y?100*(x-y)/y:null;
 return {tokens:pc(A.tokens,B.tokens),cost:pc(A.cost,B.cost),
         msgs:pc(A.msgs,B.msgs),
         // A share compared with a share is a difference in POINTS. 90% to 95% is
         // five points, and calling it +5.6% would be a third number nobody asked
         // for and the one a reader would misread as the coverage itself.
         attributed:(A.attributed==null||B.attributed==null)
           ?null:A.attributed-B.attributed,
         label:'vs prior '+span+'d',
         basis:(all?'the ledger’s last '+span+' days':'the last '+span+' days')
           +' ('+cut+' to '+anchor+') against '+prevCut+' to '+dayIso(dnum(cut)-1)};}

// --- CSV export ------------------------------------------------------------------
// The rows behind the view, as a file, because the questions a spreadsheet is for
// are not the questions a dashboard is for. Numbers go out RAW — no thousands
// separators, no currency symbol, no locale — since the receiver parses them:
// '3,230,000' lands in Excel as text and every sum over the column is then wrong
// and silently so. (The panel's own selftest scans for toLocaleString on the screen
// side for the same reason, one surface up.)
/**
 * The selection as CSV text.
 *
 * Quoting is RFC 4180 and nothing more: a field is wrapped in double quotes when
 * it holds a comma, a double quote, CR or LF, and inner quotes are doubled -
 * so surrounding spaces, an apostrophe and a semicolon all go out bare. Every
 * record ends with CRLF, the last one included. This is the second of the two
 * copies of that rule in the tree, report/exports.js holding the other, and
 * tools/ui-tests/csv-quote.test.mjs holds them equal field for field through
 * this function's real output rather than by reading the two side by side.
 * @param {UsageFact[]} facts Rows to write, in the order given.
 * @returns {string} A header row plus one record per fact. Numbers go out RAW -
 *   no separators, no currency, no locale - because "3,230,000" lands in a
 *   spreadsheet as text and every sum over the column is then wrong, silently.
 *   The `costUSD` column itself is dropped, header and cells together, when
 *   `USAGE.showCost` is off - the same rule report/exports.js's `usageCsv`
 *   already applies, so a file saved from either surface never carries a
 *   dollar figure the screen was configured to withhold. `!USAGE` reads as
 *   "on" (the default), which is what the suites that call this function
 *   directly, with no payload loaded at all, already assume.
 *   The last column, `basis`, names where each row was read from ('ledger' or
 *   'journal'); a fact whose payload carried no basis says 'not recorded'
 *   rather than leaving a cell that reads as a ledger row.
 */
function uCsvText(facts){
 const showCost=!USAGE||USAGE.showCost!==false;
 const head=['ts','phase','task','model','author','agent','attr','tokens']
   .concat(showCost?['costUSD']:[]).concat(['msgs','basis']);
 // RFC 4180: quote anything containing a comma, a quote or a newline, and double
 // the quotes inside. A task title with a comma in it is not exotic.
 const q=v=>{const s=v==null?'':String(v);
  return /[",\r\n]/.test(s)?'"'+s.replace(/"/g,'""')+'"':s;};
 const out=[head.join(',')];
 for(const f of facts)out.push([f[F.ts],f[F.phase],f[F.task],f[F.model],
   f[F.author],f[F.agent],f[F.attr],f[F.tokens]]
  .concat(showCost?[f[F.cost].toFixed(6)]:[]).concat([f[F.msgs],
   f[F.basis]||'not recorded'])
  .map(q).join(','));
 return out.join('\r\n')+'\r\n';}
/**
 * Write the selection to a CSV file the reader saves.
 * @param {UsageFact[]} facts Rows to export.
 * @returns {void} Reports through toast() in both directions: an empty selection
 *   says so instead of downloading a header with nothing under it, and a failure
 *   says so instead of being a button that did nothing.
 */
function uExport(facts){
 if(!facts.length){toast('nothing to export — no rows match these filters','err');
  return;}
 // The name says what the file IS. These are aggregated buckets, not raw ledger
 // lines, and at 20000 rows the server rolls them from hourly to daily — a file
 // called usage.csv on someone's disk three weeks later cannot be trusted to be
 // either. Span, resolution and whether a filter was applied all go in the name.
 const C=USAGE.counts||{};
 const name='usage-'+(C.from||'start')+'_'+(C.to||'end')+'-'
   +(USAGE.rolled?'daily':'hourly')+(uAnyFilter()?'-filtered':'')+'.csv';
 try{
  // U+FEFF: without a byte-order mark Excel reads a UTF-8 CSV in the local 8-bit
  // codepage and turns every non-ASCII author name into mojibake on open. Written
  // as an escape, never as the character itself — an invisible literal in the
  // source is unreviewable and ungreppable.
  downloadText(name,'\ufeff'+uCsvText(facts),'text/csv');
  toast(plural(facts.length,'row')+' exported to '+name);
 }catch(e){toast('export failed: '+e,'err');}}

// --- fact basis ----------------------------------------------------------------
// A fact is read from the ledger (metered per turn) or from the journal (one total
// per session and model, one timestamp). A person's figure can hold both, and a
// figure that does not say so reads as one thing it is not. The words for each
// basis are served (`USAGE.factBasis.words`) and shown as served.
/**
 * Tokens by basis over some facts.
 * @param {UsageFact[]} facts Any rows; not narrowed by this function.
 * @returns {{ledger: number, journal: number, unknown: number}} `unknown` is
 *   the tokens of a fact that names no basis - a payload without the column -
 *   kept apart rather than counted as ledger, so a missing basis is shown as
 *   missing.
 */
function uBasisSplit(facts){const s={ledger:0,journal:0,unknown:0};
 for(const f of facts){const b=f[F.basis];
  s[b==='ledger'||b==='journal'?b:'unknown']+=f[F.tokens];}
 return s;}
/**
 * The short statement of a split: which basis, or how much from each.
 * @param {{ledger: number, journal: number, unknown: number}} s uBasisSplit().
 * @returns {string} 'ledger', 'journal', 'ledger 1.2K (60%), journal 800 (40%)',
 *   or 'not recorded' when no fact names its basis.
 */
function uBasisShort(s){
 const parts=['ledger','journal'].filter(k=>s[k]>0),tot=s.ledger+s.journal+s.unknown;
 if(!parts.length)return s.unknown>0?'not recorded':'none';
 if(parts.length===1&&!s.unknown)return parts[0];
 return parts.map(k=>k+' '+uTok(s[k])+' ('+uPct(uShare(s[k],tot))+')')
  .concat(s.unknown?['not recorded '+uTok(s.unknown)]:[]).join(', ');}
/**
 * The served words for each basis a split holds, one sentence apiece.
 * @param {{ledger: number, journal: number, unknown: number}} s uBasisSplit().
 * @returns {string[]} Empty when the payload served no words.
 */
function uBasisWords(s){const w=(USAGE.factBasis||{}).words||{};
 return ['ledger','journal'].filter(k=>s[k]>0&&w[k]).map(k=>k+': '+w[k]);}
/**
 * The basis line under the person header: where this person's figure was read
 * from, over the same all-time rows the header sums.
 * @returns {Array<HTMLElement>} Empty unless an author filter is on and that
 *   author has rows - the header it sits under is empty in the same case.
 */
function uPersonBasis(){
 if(!UF.author)return[];
 const mine=USAGE.facts.filter(f=>f[F.author]===UF.author);
 if(!mine.length)return[];
 const s=uBasisSplit(mine);
 return[el('div',{class:'mut small','data-pbasis':uBasisShort(s)},
  'Basis: '+uBasisShort(s)+(uBasisWords(s).length?' - '+uBasisWords(s).join('; '):'')
  +'.')];}
/**
 * What the tab says about where its facts were read from, beside the context
 * line and on the empty exit: why the journal was not read, or how many
 * sessions each basis holds (and the combiner's no-author / no-token counts).
 * @returns {HTMLElement|null} null when the payload served no `factBasis` - the
 *   empty exit with a readable journal, or metering off.
 */
function uBasisNote(){
 const b=(USAGE||{}).factBasis;
 if(!b)return null;
 if(b.readError)return el('div',{class:'unote','data-basis-error':'1'},
  'The journal could not be read ('+b.readError+'), so these figures are the '
  +'ledger\'s alone: anyone who ran sessions elsewhere is missing, and a '
  +'"ledger" basis below is not the whole of the spend.');
 return b.sessions?el('div',{class:'unote mut','data-basis-sessions':'1'},
  'Sessions by basis: '+b.sessions+'.'):null;}
/**
 * The facts the hour-by-day views may draw: the ledger's own. A journal fact has
 * ONE timestamp per session and no per-turn split, so placing it in an hour would
 * draw a figure nobody recorded at that hour.
 * @param {UsageFact[]} facts Rows the filter bar has already narrowed.
 * @returns {{facts: UsageFact[], left: {n: number, tokens: number}}} `left`
 *   is what was kept out, for uHourNote to state.
 */
function uHourFacts(facts){
 const kept=[],out=facts.filter(f=>f[F.basis]==='journal');
 for(const f of facts)if(f[F.basis]!=='journal')kept.push(f);
 return{facts:kept,left:{n:out.length,tokens:out.reduce((a,f)=>a+f[F.tokens],0)}};}
/**
 * The note that says what the hour-by-day views left out.
 * @param {{n: number, tokens: number}} left uHourFacts().left.
 * @param {number} total Tokens of the whole selection, for the share.
 * @returns {HTMLElement|null} null when nothing was left out, or when the ledger
 *   is rolled to days and no hour view is drawn to leave anything out of.
 */
function uHourNote(left,total){
 if(!left.n||USAGE.rolled)return null;
 return el('div',{class:'unote mut','data-hournote':String(left.n)},
  'Hour-by-day view: '+uTok(left.tokens)+' tokens ('+uPct(uShare(left.tokens,total))
  +' of this selection) from the journal are left out. A journal row has one '
  +'timestamp per session and no per-turn split, so it cannot be placed in an '
  +'hour. The day views above include it.');}

// --- render --------------------------------------------------------------------
// The dimensions whose unattributed bucket is not drawn as a bar.
const UNATTR_DIMS=['phase','task'];
const UNATTR_POINTER='/audit:usage --attr unattributed';

/**
 * The one sentence that states the spend a ranked list leaves out - the bucket
 * with no phase (or task) - worded exactly as `_usage_load.unattributed_block`
 * words it for the report and the Markdown twin, but over the facts the filter
 * bar has kept. Main loop is the facts whose agent is the orchestrator; the
 * backfill part needs the plan's first task start, which the server computes
 * (`USAGE.planStart`) and is left out when there is none or nothing predates it.
 * @param {UsageFact[]} facts Rows the filter bar has already narrowed.
 * @param {string} dim 'phase' or 'task'.
 * @param {boolean} drawn Whether any bar sits above the note.
 * @returns {HTMLElement|null} null when the bucket holds no tokens.
 */
function uUnattrNote(facts,dim,drawn){
 const sum=a=>a.reduce((n,f)=>n+f[F.tokens],0);
 const mine=facts.filter(f=>(f[F[dim]]||UNCAT)===UNCAT);
 const got=sum(mine);if(!got)return null;
 const main=sum(mine.filter(f=>f[F.agent]==='orchestrator'));
 const start=USAGE.planStart;
 const early=start?sum(mine.filter(f=>String(f[F.ts]).slice(0,10)<start)):0;
 // Lead and tail are the report's own (`_usage_overview._unattributed_note`):
 // the lead only when no bar sits above, the tail only when one does.
 const text=(drawn?'':'No '+dim+' bars: all spend in this ledger is unattributed. ')
  +'Unattributed spend (no '+dim+') is '+uTok(got)+' tokens, '
  +uPct(uShare(got,sum(facts)))+' of all spend: '+uTok(main)
  +' in the main loop, '+uTok(got-main)+' in subagents. '
  +(early?uTok(early)+' of it is dated before '+start+', the plan\'s first '
   +'recorded task start - a first-run backfill of older transcripts. ':'')
  +'It is not drawn as a bar, so it does not set the scale. List it with '
  +UNATTR_POINTER+'.'
  +(drawn?' Shares in the list above are of all spend, this included.':'');
 // The control does what the pointer says, here: the same bucket the chip row
 // names, so the filter and the figure above it are one set of rows.
 return el('div',{class:'unote mut','data-unattr':dim},el('span',{},text),' ',
  el('button',{class:'btn small',type:'button','data-unattr-filter':dim,
   onclick:()=>setF(dim,UNCAT)},'Show only unattributed '+dim));}

/**
 * One ranked list: a heading, a bar row per value, and the controls that page or
 * browse the rest.
 * @param {UsageFact[]} facts Rows the filter bar has already narrowed.
 * @param {string} dim Field name to rank by, resolved through `F` by uAgg().
 * @param {string} title Heading text, reused as the browse dialog's own title so
 *   the dialog cannot be titled differently from the list that opened it.
 * @returns {Array<HTMLElement>} Nodes for the caller to append, and an EMPTY
 *   array when the dimension has no values at all - a heading with nothing under
 *   it reads as a broken card rather than an empty one.
 */
function uBars(facts,dim,title){
 const g=uAgg(facts,dim);if(!g.length)return[];
 // The spend with no phase (or task) is not a phase: drawn as a bar it sets
 // the peak and every real row shrinks to a sliver. It is left out of the bars
 // and of the scale and stated once under them (`uUnattrNote`); `grand` still
 // counts it, so a share stays a share of ALL spend.
 const ranked=UNATTR_DIMS.includes(dim)?g.filter(x=>x[0]!==UNCAT):g;
 const grand=g.reduce((a,x)=>a+x[1][0],0);
 const note=UNATTR_DIMS.includes(dim)?uUnattrNote(facts,dim,!!ranked.length):null;
 if(!ranked.length)return note?[el('h2',{},title),note]:[];
 const limit=SHOWN[dim]||TOP;
 const head=ranked.slice(0,limit),tail=ranked.slice(limit);
 const peak=Math.max(...head.map(x=>x[1][0]))||1;
 // The tokens no rate covers, per value: a value whose every token is one of
 // them has a cost of 0 that is not a price, and says 'unpriced' instead.
 const unp=new Map();
 for(const f of facts){const u=f[F.unpriced]||0;
  if(u){const key=f[F[dim]]||'--';unp.set(key,(unp.get(key)||0)+u);}}
 const costOf=(k,v)=>uAllUnpriced(v[0],unp.get(k)||0)?'unpriced':uCost(v[1]);
 // Where each author's figure was read from, for the tooltip below: only the
 // author list asks, so no other dimension pays for the pass.
 const mineOf=new Map();
 if(dim==='author')for(const f of facts)
  mineOf.set(f[F.author],(mineOf.get(f[F.author])||[]).concat([f]));
 const basisOf=new Map([...mineOf].map(([a,fs])=>[a,uBasisSplit(fs)]));
 const out=[el('h2',{},title)];
 for(const[k,v]of head){
  // `||{}` on the container, not only on the lookup: every neighbouring reader
  // spells it this way, and these two were the exceptions. The server's shape
  // always carries both keys today, so this is consistency rather than a live
  // bug - but two spellings of one read is how the live one arrives.
  const meta=(USAGE.taskMeta||{})[k]||{};
  const nm=isUncat(k)?label(UNCAT)
    :dim==='phase'?(k+' '+((USAGE.phaseTitles||{})[k]||'')).trim()
    :(dim==='task'&&meta.title?(k+' '+meta.title):k);
  const active=UF[dim]===k;
  const row=el('div',{class:'urow pick'+(active?' on':''),
    onclick:()=>setF(dim,active?'':k)},
   el('span',{class:'unm'+(isUncat(k)?' uncat':''),
     title:isUncat(k)?UNCAT_WHY:null},nm),
   // Floor the width: a row that spent 0.08% of the peak rounds to 0.0% and
   // paints an empty track, which reads as "no data" rather than "a little".
   el('span',{class:'bar'},el('i',{style:'width:'+
     Math.max(v[0]?0.8:0,100*v[0]/peak).toFixed(1)+'%;'+
     'background:'+(dim==='model'?uMCol(k):'var(--bar-neutral)')})),
   el('span',{class:'uamt'},uTok(v[0])+(USAGE.showCost?' - '+costOf(k,v):'')));
  bindTip(row,()=>[el('div',{class:'utip-h'},nm),
    tipRow(dim==='model'?uMCol(k):null,'tokens',uTok(v[0],2)),
    tipRow(null,'share',uPct(uShare(v[0],grand))),
    USAGE.showCost?tipRow(null,'cost',costOf(k,v)):null,
    tipRow(null,'messages',v[2].toLocaleString()),
    basisOf.has(k)?tipRow(null,'basis',uBasisShort(basisOf.get(k))):null,
    basisOf.has(k)&&basisOf.get(k).journal>0
      ?el('div',{class:'utip-f'},uBasisWords(basisOf.get(k)).join(' | ')):null,
    el('div',{class:'utip-f'},active?'click to clear this filter':'click to filter')
   ].filter(Boolean));
  out.push(row);}
 if(tail.length){
  const more=tail.reduce((a,x)=>[a[0]+x[1][0],a[1]+x[1][1]],[0,0]);
  const tailUnp=tail.reduce((a,x)=>a+(unp.get(x[0])||0),0);
  out.push(el('div',{class:'urow pick tail',
    onclick:()=>{SHOWN[dim]=limit+TOP;renderUsage();}},
   el('span',{class:'unm mut'},'other ('+tail.length+') - show '+
     Math.min(TOP,tail.length)+' more'),
   el('span',{class:'bar'},el('i',{style:'width:'+(100*more[0]/peak).toFixed(1)+
     '%;background:var(--bar-neutral);opacity:.45'})),
   el('span',{class:'uamt'},uTok(more[0])+(USAGE.showCost?' - '+
     (uAllUnpriced(more[0],tailUnp)?'unpriced':uCost(more[1])):''))));}
 // Expanding costs one click, so collapsing must too. This used to be an `else if`
 // on the tail being empty, which meant the way back only appeared after paging
 // through the whole list - thirty clicks at 233 rows. And paging is the wrong tool
 // for finding one row among hundreds, which is what `browse all` is for.
 const ctl=[];
 if(limit>TOP)ctl.push(el('button',{class:'lnk',
   onclick:()=>{SHOWN[dim]=TOP;renderUsage();}},'show top '+TOP+' only'));
 if(g.length>TOP)ctl.push(el('button',{class:'lnk',
   'data-browse':dim,
   onclick:()=>openBrowse(dim,title,facts)},'browse all '+g.length+' →'));
 if(ctl.length){
  const bar=el('div',{class:'uctl'});
  ctl.forEach((b,i)=>{if(i)bar.append(el('span',{class:'mut'},'·'));bar.append(b);});
  out.push(bar);}
 if(note)out.push(note);
 return out;}

