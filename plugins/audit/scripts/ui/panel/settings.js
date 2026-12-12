// ---------- Settings ----------
// The view id stays `guards`: it is the hash route (#/guards), the screenshot name
// and what several selftests pin. An internal id is an address, not a description —
// renaming it would break every link anyone already has for the sake of a word only
// this file ever sees.
/**
 * A chip list with an add box — the editor behind every array-valued setting.
 *
 * The array is never held here. Every read goes back through `getArr` and every
 * write through `setArr`, so the caller's draft stays the one copy of the value;
 * that is what lets one call site write into the config draft and another into
 * the ADO draft without this helper knowing that either exists.
 *
 * The accessible name is a PARAMETER rather than something derived from `ph`,
 * because neither this helper nor the wrapper around it can supply one. From
 * inside, the box is built once and shared by every caller, so it has no idea
 * what it is collecting. From outside, a <label> around the editor binds it only
 * while it is EMPTY — MEASURED: add one chip and that chip's own remove button
 * becomes the label's first labelable descendant, so the box's `labels` drops
 * from 1 to 0. A field labelled only while it is empty is not labelled, which is
 * why the wrappers at the call sites are a span or a div and the name is passed
 * in. The `||null` fallback is what keeps the shape safe for a caller that omits
 * it, since el() drops a null attribute.
 *
 * @param {() => string[]|null|undefined} getArr - reads the current value; a
 *   null or missing value draws as an empty list rather than failing
 * @param {(next: string[]) => void} setArr - receives a NEW array, never the one
 *   just read; the caller decides whether empty means "delete the key"
 * @param {string} [ph] - placeholder for the add box, 'add…' when omitted
 * @param {((value: string) => string|null)|null} [validate] - per-chip check; a
 *   returned message marks that chip bad and becomes its tooltip, null passes it
 * @param {string|null} [ariaName] - accessible name for the add box
 * @returns {HTMLDivElement} the editor, for the caller to place
 */
function listEditor(getArr,setArr,ph,validate,ariaName){const wrap=el('div',{class:'pill-in'});
 const draw=()=>{wrap.textContent='';(getArr()||[]).forEach((v,i)=>{
   const bad=validate?validate(v):null;
   wrap.append(el('span',{class:'chip'+(bad?' bad':''),title:bad||null},v,
     el('button',{'aria-label':'remove '+v,
       onclick:()=>{const a=getArr().slice();a.splice(i,1);setArr(a);draw();}},'×')));});
   const inp=el('input',{placeholder:ph||'add…','aria-label':ariaName||null});inp.addEventListener('keydown',e=>{
    if(e.key==='Enter'&&inp.value.trim()){const a=(getArr()||[]).slice();a.push(inp.value.trim());setArr(a);draw();}});
   wrap.append(inp);};draw();return wrap;}
/**
 * Does the browser's engine accept this pattern?
 *
 * A first pass only, and the asymmetry is the point: the config is compiled by
 * Python's `re` on save and the two dialects are not the same, so a message here
 * means "your browser rejects it" and silence never means "this is valid". The
 * save is decided by the engine the hook actually uses.
 *
 * @param {string} src - the pattern as typed; empty is not an error, because an
 *   empty box is how a rule is left unfinished rather than written wrong
 * @returns {string|null} the engine's own message, or null when it compiled
 */
function reErr(src){if(!src)return null;
 try{new RegExp(src);return null;}catch(e){return String(e.message||e);}}
/**
 * Read a dotted config path, e.g. 'usage.bands.highUSD'.
 *
 * The form is described BY PATH in Python — every field in the table carries the
 * path it edits — so the alternative to these three walkers is a hand-written
 * getter and setter per field, one pair for every row of that table.
 *
 * @param {object} o - the object to read from
 * @param {string} p - dot-separated path; a single segment is a top-level key
 * @returns {*} the value stored there. Deliberately open: the config holds
 *   strings, numbers, booleans, arrays and nested objects, and a caller that
 *   knows which field it asked about already knows which of those it gets back.
 *   `undefined` means the path is absent, which is how this form spells "use the
 *   default" — an answer, not a failure.
 */
function getPath(o,p){let cur=o;for(const k of p.split('.')){
  if(cur==null||typeof cur!=='object')return undefined;cur=cur[k];}return cur;}
/**
 * Write a dotted config path, creating the objects on the way down.
 *
 * MUTATES `o`, which is the deliberate exception in this file: `o` is the
 * caller's own draft — a deep clone of the served config, or the connector's
 * draft — and every control on the form edits that one object so that Save can
 * diff it against what the server last sent. Returning a new object instead
 * would make each of the field builders thread the result back out.
 *
 * A segment holding a scalar, or holding null, is replaced by a fresh object: a
 * path is itself a statement about shape, so writing 'usage.bands.highUSD' says
 * usage.bands is an object, and whatever was there is what this write overrides.
 *
 * @param {object} o - the draft to write into; mutated in place
 * @param {string} p - dot-separated path
 * @param {*} v - the value to store. Nothing is validated here; the server's
 *   validator is what decides whether it may be saved
 * @returns {void}
 */
function setPath(o,p,v){const ks=p.split('.');let cur=o;
 for(const k of ks.slice(0,-1)){if(typeof cur[k]!=='object'||cur[k]===null)cur[k]={};cur=cur[k];}
 cur[ks[ks.length-1]]=v;}
/**
 * Delete a dotted config path, and the container it emptied.
 *
 * An empty field means "use the default", and that is written by REMOVING the key
 * rather than by storing an empty string: a config listing every default is a
 * config nobody can read, and it freezes today's defaults into the file.
 *
 * A path that is not there is a no-op, and every shape of "not there" has to be
 * excluded by hand — a missing key, a scalar sitting where a section should be,
 * and null, which `typeof` reports as 'object' and which therefore passes an
 * object test that means to reject it. A hand-written config CAN hold a null
 * section, so the walk reaches the leaf only when every parent is a real object.
 *
 * @param {object} o - the draft to delete from; mutated in place
 * @param {string} p - dot-separated path
 * @returns {void}
 */
function delPath(o,p){const ks=p.split('.');let cur=o;
 for(const k of ks.slice(0,-1)){if(cur==null||typeof cur[k]!=='object'||cur[k]===null)return;cur=cur[k];}
 delete cur[ks[ks.length-1]];
 // Drop the container too if this emptied it, so removing the last usage override
 // does not leave `"usage": {}` behind.
 if(ks.length>1){const par=getPath(o,ks.slice(0,-1).join('.'));
  if(par&&typeof par==='object'&&!Object.keys(par).length)delPath(o,ks.slice(0,-1).join('.'));}}
/**
 * The DOM id of the control that edits one config path.
 *
 * The path goes in verbatim, dots and all, because a `for` attribute is an exact
 * string match and not a selector — no code here feeds these ids to
 * querySelector, where a dot would read as a class instead. Keeping the path
 * inside the id is what lets a notice anywhere in the panel address a setting by
 * name without a lookup table.
 *
 * @param {string} p - dot-separated config path
 * @returns {string} the element id, e.g. 'set-usage.bands'
 */
const fieldId=p=>'set-'+p;
/**
 * Show the Settings tab, then scroll one field into view and flash it.
 *
 * Every "set X in audit.config.json" notice elsewhere in the panel arrives here,
 * at the field itself: a notice that names a setting and cannot reach it is a
 * dead end on the one surface built to edit that setting.
 *
 * The lookup waits a frame because the tab switch is a class change and the
 * hidden view is `display:none` — until the browser has laid the view out, the
 * target has no box, and scrolling to an element with no box does nothing at all.
 *
 * Nothing is reported when the path has no control on the form: the tab switch
 * has already happened, so the reader is on the page that edits settings, which
 * is a better place to be stranded than the one they came from. Focus is
 * attempted rather than assumed, because the target may be a plain container
 * that a browser refuses, and the scroll and the flash must survive that.
 *
 * @param {string} path - dot-separated config path, as `fieldId` spells it
 * @returns {void}
 */
function gotoSetting(path){showTab('guards');
 requestAnimationFrame(()=>{const t=document.getElementById(fieldId(path));
  if(!t)return;t.scrollIntoView({block:'center',behavior:'auto'});
  try{t.focus({preventScroll:true});}catch(e){}
  t.classList.add('flash');setTimeout(()=>t.classList.remove('flash'),1600);});}
/**
 * An inline link that jumps to one setting.
 *
 * A button rather than an anchor: this navigates within the page and writes no
 * history entry, so there is no URL for an anchor to carry, and a bare href would
 * offer a middle-click that opens nothing. `type:'button'` matters wherever one
 * of these sits inside a form — the default is submit.
 *
 * @param {string} text - the visible words, which are also the accessible name
 * @param {string} path - dot-separated config path to reveal
 * @returns {HTMLButtonElement} the link, for the caller to place in its sentence
 */
function settingsLink(text,path){
 return el('button',{class:'lnk',type:'button',onclick:()=>gotoSetting(path)},text);}

/**
 * Build the Settings tab from the field table Python ships into the page.
 *
 * The form is generated, not written: `SETTINGS` arrives as groups of field
 * descriptors derived from the validator's own key list, so a new config key gets
 * a control here without a line being added to this file. A descriptor whose kind
 * is 'custom' names its own renderer in the local CUSTOM map; every other kind
 * goes through one of the two generic builders below.
 *
 * One draft and one Save for all of it, because the cards are one FILE.
 * Every control edits a deep clone of the served config; Save diffs that clone
 * against a second clone taken at the same moment — the config this form was
 * drawn from — and sends only that diff, as a patch the server applies to the
 * file it reads under its write lock. Never against `STATE.config` at Save time:
 * the disk refresh replaces it while the form is dirty (it defers the re-render,
 * not the read), and that diff names another writer's change as this reader's. The same diff is
 * what lets the confirm dialog list the change as rows and lets Discard say how
 * much it is about to throw away.
 *
 * Calling this again is how the form is reset to disk — Discard does exactly
 * that. It replaces the whole view, so it is also what makes the caret hand-back
 * below necessary rather than decorative.
 *
 * @returns {void} the form is written into the #guards view. Nothing here writes
 *   to disk: the draft reaches the server only when Save is pressed and the
 *   confirm dialog is answered
 */
function renderSettings(){closeCombo();
 // This form is rebuilt wholesale, same as #policy and #over, so it owes the same
 // hand-back. MEASURED before it was written: with the caret resting in
 // #set-manifestPath at offset 1 and nothing typed, one refreshFromDisk moved it
 // to <body> — the form is CLEAN when nothing was typed, so the 5s poll re-renders
 // it. And after a confirmed Save the caret came back to the Save button at 574ms
 // and was taken off it again by the poll's re-render at 4144ms. No id special
 // case here: focusKeep carries the selection offsets, so a path being edited
 // comes back at the character it was left at.
 const keepBack=focusKeep('#guards');
 const c=$('#guards');c.textContent='';
 const cfg=JSON.parse(JSON.stringify(STATE.config||{})),d=STATE.defaults;
 // Reassigned once, after a save the server accepted: from then on the file holds
 // the draft's values for every key the patch named.
 let base=JSON.parse(JSON.stringify(STATE.config||{}));
 const findings=el('div',{class:'findings-slot'});
 // What this form would change, against the config it was drawn from. Read by
 // Save (to list it and to build the patch), by Discard (to say what is being
 // thrown away) and by beforeunload (to decide whether it may interrupt at all).
 const pendingRows=()=>configChanges(cfg,base);
 EDITS.guards=pendingRows;
 // One `cfg`, one Save: the four cards are one FILE, and one Save is one
 // confirm dialog listing everything about to change in it.
 // `data-save` is the hand-back's hook, the pair of `data-discard`: focusSel names
 // an element by its id or by its data- attributes, and a savebar Save carried
 // NEITHER — so the caret that a confirm dialog gave back to it had no way home
 // across the re-render that followed. #policy and the theme card already had
 // data-psave and data-thsave; these three are the ones that did not.
 const save=el('button',{class:'btn primary','data-save':'guards',onclick:async()=>{
   const rows=await confirmSave({rows:pendingRows,
     title:'Save settings',scope:'guards',empty:'no settings changed',
     note:'writes .claude/audit.config.json, rewritten in canonical JSON layout '
       +'— its existing formatting is not kept'});
   if(!rows)return;
   // Only what changed, applied by the server to the file as it reads it under
   // its write lock: the draft predates anything written since this page loaded.
   const res=await api('PUT','/api/config',
     {patch:configPatch(base,cfg,STATE.defaults||{})});
   findings.replaceChildren(findingsBox(res));
   saveOutcome(res,rows,'the config',findings);
   // The base moves only on the server's yes, and to the draft: every key the
   // patch named now holds the draft's value. A key another writer changed is
   // still stale in both until the refresh this save triggers redraws the form.
   if(res.ok){base=JSON.parse(JSON.stringify(cfg));
    STATE.config=JSON.parse(JSON.stringify(cfg));syncGuardsDirty();}}},
   'Save settings');
 const discard=discardButton({key:'guards',rows:pendingRows,
   title:'Discard unsaved settings',
   note:'nothing is written; the form goes back to the saved file',
   toast:'discarded — the form is back to the saved file',
   revert:renderSettings});
 // Every control in this form mutates `cfg` and none of them announces it, so the
 // counter is refreshed from the events that reach the view rather than from a
 // hook added to each of the twenty-odd field builders.
 // Both the count and the per-field marks come from ONE read of the form, and
 // the save path needs the same read: `onViewEdit` fires on the Save CLICK, which
 // is before the PUT resolves, so the last thing it ever computes is the state
 // just before the write. Without a second call after the base moves, the
 // savebar keeps offering to discard a change that is already on disk.
 const syncGuardsDirty=()=>{
   const rows=pendingRows();
   refreshDiscard(discard,rows.length);
   markPending('guards',rows,fieldId);};
 onViewEdit('guards',syncGuardsDirty);
 const CUSTOM={
  'planGate':()=>planGateField(cfg),
  'guardEdits.tokenVars':()=>tokenVarsField(cfg,d),
  'secretPatterns.extra':()=>secretPatternsField(cfg),
  'guardEdits.customRules':()=>customRulesField(cfg),
  'usage.bands':()=>bandsField(cfg),
  'usage.pricing':()=>pricingField(cfg,d)};
 for(const grp of SETTINGS){
  const card=el('div',{class:'card',id:'setgrp-'+grp.id});
  card.append(h2h(grp.title,null,grp.topic?{topic:grp.topic}:null));
  if(grp.blurb)card.append(el('p',{class:'blurb'},grp.blurb));
  // Ordinary fields flow into a shared row; a custom one gets its own heading and
  // closes the row before it. The row is APPENDED and replaced, never cloned —
  // cloneNode copies the elements and drops every listener on them, which would
  // leave a form that looks complete and edits nothing.
  let inline=el('div',{class:'row'}),was=null;
  const flush=()=>{if(inline.childNodes.length){card.append(inline);
    inline=el('div',{class:'row'});}};
  for(const f of grp.fields){
   const tip=HELP[f.path];
   if(f.kind==='custom'){
    flush();was=null;
    card.append(el('h3',{class:'sub2'},klabel(f.label,f.path,tip)),CUSTOM[f.path]());
    continue;}
   // Switches and boxes wrap differently — a checkbox is as wide as its words, a
   // text field claims 15rem — so mixing them in one flex row leaves a ragged edge
   // that reads as an accident. They get their own rows.
   const kind=f.kind==='bool'?'bool':'input';
   if(was&&kind!==was)flush();
   was=kind;
   inline.append(kind==='bool'?boolField(cfg,d,f,tip):scalarField(cfg,d,f,tip));}
  flush();
  c.append(card);}
 // Sticky, because the form is now four cards long and a Save you have to go
 // looking for is a Save people forget to press.
 c.append(el('div',{class:'savebar'},save,discard,
   el('span',{class:'mut small'},'writes .claude/audit.config.json'),findings));
 focusBack(keepBack);}

// ---------- the generic field renderers ----------
/**
 * One control's description, as Python ships it inside `SETTINGS`.
 *
 * @typedef {object} SettingField
 * @property {string} path - dot-separated config path this control edits
 * @property {string} label - the visible words naming the control
 * @property {'text'|'int'|'number'|'intOrAuto'|'bool'|'enum'|'list'|'date'|'custom'} kind -
 *   which builder renders it; 'custom' means the CUSTOM map names one by path
 * @property {string} [enum] - key into ENUMS, for kind 'enum'
 * @property {string} [placeholder] - what an empty box should say when the
 *   default is null, i.e. when there is no default value worth printing
 * @property {number} [min] - lower bound, for the numeric kinds
 */

/**
 * A checkbox for a boolean setting, wired so that agreeing with the default
 * clears the key instead of writing it.
 *
 * A default is ON only when the defaults carry exactly true: one this form cannot
 * find is drawn off, and so is a null one. A missing default is a payload that
 * forgot the key, and a box drawn ticked for it claims a behaviour nothing
 * checked - `ci.pushCarry` was drawn on while its reader answers false for an
 * absent key. `journal.enabled` ships null, and unset there means the per-call
 * recorder is off. A stored value that is not exactly false still reads as ON, so
 * a hand-edited config holding some other truthy value is not redrawn as off and
 * then saved that way.
 *
 * Ticking a box back to what the file held puts the held value back rather than
 * clearing the key. For a key whose unset and false mean different things - an
 * unset `journal.enabled` still writes the commands' own rows, a false one writes
 * nothing - clearing it would change the setting while the box looked untouched.
 *
 * @param {object} cfg - the config draft; mutated as the box is toggled
 * @param {object} d - the shipped defaults, which decide what an unset box shows
 *   and therefore which toggles count as a change worth writing
 * @param {SettingField} f - the field descriptor
 * @param {string|undefined} tip - help text for the ⓘ beside the label; absent
 *   for a path with no entry in HELP, and the ⓘ is then left off entirely
 * @returns {HTMLDivElement} the row: the control first, then the words that name
 *   it by id
 */
function boolField(cfg,d,f,tip){
 const cur=getPath(cfg,f.path),dv=getPath(d,f.path),def=dv===true;
 const held=cur===undefined?def:cur!==false;
 const cb=el('input',{type:'checkbox',id:fieldId(f.path)});
 cb.checked=held;
 cb.onchange=()=>{if(cb.checked===held&&cur!==undefined)setPath(cfg,f.path,cur);
  else if(cb.checked===def)delPath(cfg,f.path);else setPath(cfg,f.path,cb.checked);};
 // The checkbox bound its label already -- it is the first labelable descendant,
 // ahead of the i. What it did NOT have was a clean name. Same shape as every
 // other field now: the control, then the words pointing at it by id.
 return el('div',{class:'f cbf'},cb,klabel(f.label,f.path,tip,fieldId(f.path)));}

/**
 * Reads what was typed into a whole-number-or-"auto" box.
 *
 * A number must reach the config as a number: the validator refuses the string
 * "3", so a plain text box that stores what it holds saves a value the next
 * validation rejects. "auto" is the one word allowed; anything else is refused
 * here, with the reason, rather than by the server after Save.
 *
 * @param {string} v - the raw box text; an empty string is the caller's "unset"
 * @returns {{ok: boolean, value?: (number|string), reason?: string}} the value to
 *   store, or why there is none
 */
function parseIntOrAuto(v){
 const t=String(v).trim();
 if(t==='auto')return {ok:true,value:'auto'};
 if(/^[1-9][0-9]*$/.test(t)&&Number.isSafeInteger(Number(t)))return {ok:true,value:Number(t)};
 return {ok:false,reason:'enter a whole number of 1 or more, or the word auto'};}

/**
 * The control for every non-boolean, non-custom kind: text, int, number, date,
 * enum and list.
 *
 * Emptying the box DELETES the key rather than storing an empty string, which is
 * this form's whole grammar for "use the default" — so the placeholder carries
 * the default value and an empty box says what leaving it empty gets you. A
 * default of null still means something ("beside the manifest"), and an empty box
 * beside an empty placeholder says nothing, so a descriptor may supply that
 * sentence itself.
 *
 * The numeric kinds are parsed before they are stored, so what reaches the server
 * is a number and not the string the box held. `int` and `number` differ only in
 * which parse runs; the box is the same.
 *
 * @param {object} cfg - the config draft; mutated on every keystroke
 * @param {object} d - the shipped defaults, read for the placeholder and for the
 *   list kind's starting value
 * @param {SettingField} f - the field descriptor; its kind picks the branch
 * @param {string|undefined} tip - help text for the ⓘ, absent when HELP has no
 *   entry for this path
 * @returns {HTMLDivElement} the labelled row. The list kind returns a wider one
 *   whose label binds nothing, because the id there lands on a container that no
 *   `for` can address — see the note at that branch
 */
function scalarField(cfg,d,f,tip){
 const cur=getPath(cfg,f.path),def=getPath(d,f.path);
 let inp;
 if(f.kind==='enum'){
  // Options come from the validator's own tuple — see _cfg_enums.
  inp=el('select',{id:fieldId(f.path)},
    el('option',{value:''},'default'+(def?' ('+def+')':'')),
    (ENUMS[f.enum]||[]).map(v=>el('option',Object.assign({value:v},
      v===cur?{selected:'selected'}:{}),v)));}
 else if(f.kind==='list'){
  // The id lands on the editor, not the label: it is what gotoSetting() scrolls to
  // and focuses, and a label is neither focusable nor the thing you came to edit.
  // Named here because listEditor's box cannot be named from inside it, and the
  // wrapping label is not an answer: MEASURED, a single chip's own "remove"
  // <button> becomes the label's first labelable descendant and the box's
  // `labels` drops 1 -> 0. A field that is labelled only while it is empty is not
  // labelled. The visible words are carried, so SC 2.5.3 holds with it.
  // The editor DRAWS the default while the key is unset, so it hands back a copy
  // of it on every edit. While the key is unset in the file and the list still
  // equals that default, nothing has changed and the key stays absent; the first
  // real change writes the list — which the confirm dialog marks as pinning.
  const wasSet=cur!==undefined;
  const ed=listEditor(()=>getPath(cfg,f.path)??def??[],
    a=>{if(!wasSet&&cfSame(a,def??[]))delPath(cfg,f.path);else setPath(cfg,f.path,a);},
    f.placeholder||'add…',null,f.label+': add');
  ed.id=fieldId(f.path);ed.tabIndex=-1;
  // No forId: the id is on the editor, which is a <div> and not labelable, so a
  // `for` pointing at it would associate nothing while looking as if it did. The
  // box inside it is named where it is built.
  return el('div',{class:'f wide'},klabel(f.label,f.path,tip),ed);}
 else{const t=f.kind==='date'?'date':(f.kind==='int'||f.kind==='number')?'number':'text';
  // The placeholder is the DEFAULT, so an empty box says what leaving it empty
  // gets you. Some defaults are null and mean something anyway ("beside the
  // manifest"), and an empty box beside an empty placeholder says nothing at all —
  // so a field may supply that sentence itself.
  inp=el('input',Object.assign({type:t,id:fieldId(f.path),value:cur??'',
    placeholder:def==null?(f.placeholder||''):String(def)},
    f.min!=null?{min:String(f.min)}:{}));}
 // The reason a typed value was refused sits beside the box, named by it. The
 // refused text stays in the draft as typed, so the box and the draft agree and
 // the server's validator refuses it again if Save is pressed anyway.
 const refusal=f.kind==='intOrAuto'
  ?el('span',{class:'mut small',role:'alert','data-refusal':f.path}):null;
 inp.oninput=inp.onchange=()=>{const v=inp.value;
  if(v===''){delPath(cfg,f.path);if(refusal){refusal.textContent='';inp.removeAttribute('aria-invalid');}return;}
  if(f.kind==='intOrAuto'){const r=parseIntOrAuto(v);
   setPath(cfg,f.path,r.ok?r.value:v);
   refusal.textContent=r.ok?'':r.reason;
   if(r.ok)inp.removeAttribute('aria-invalid');else inp.setAttribute('aria-invalid','true');
   return;}
  if(f.kind==='int')setPath(cfg,f.path,parseInt(v,10));
  else if(f.kind==='number')setPath(cfg,f.path,Number(v));
  else setPath(cfg,f.path,v);};
 const box=el('div',{class:'f'},klabel(f.label,f.path,tip,fieldId(f.path)),inp);
 if(refusal)box.append(refusal);
 return box;}

// ---------- the custom field renderers ----------
/**
 * The plan gate's tier, stated ONCE.
 *
 * Two keys can say what the gate does: the current `planGate` and a legacy
 * boolean `enforce`, where true meant the strictest tier. This control reads
 * planGate first and falls back to presetting 'deny' from that flag, and any
 * change writes planGate while deleting enforce — so a file that stated the tier
 * twice leaves this form stating it once. The save's patch carries both halves
 * — the planGate write and the enforce removal — and the server echoes both,
 * which is what keeps the removal visible instead of incidental.
 *
 * The caption is the honest part: while both keys are still in the file it says
 * where the shown value came from and what saving will do about it, because
 * "deny" preset from a legacy flag and "deny" chosen deliberately look identical
 * in a select.
 *
 * Tier choices come from the validator's own tuple, like every other enum here,
 * so a tier added in Python appears in this menu without an edit.
 *
 * @param {object} cfg - the config draft; mutated on change, including the
 *   deletion of the legacy key
 * @returns {HTMLDivElement} the select and its caption
 */
function planGateField(cfg){
 // Named from the <h3> the generic loop prints above it ("How hard the gate
 // pushes"). A heading is not a label and cannot become one without demoting it,
 // and aria-labelledby AT that heading would fold in the JSON key and the ⓘ
 // button's own name ("What is How hard the gate pushes?") — so the words are
 // repeated here instead. Same reasoning for every other control under a heading.
 const sel=el('select',{id:fieldId('planGate'),'aria-label':'How hard the gate pushes'},
   el('option',{value:''},'graded on evidence (default)'),
   (ENUMS.planGate||[]).map(v=>el('option',{value:v},v)));
 sel.value=cfg.planGate??(cfg.enforce===true?'deny':'');
 const cap=el('div',{class:'mut small'});
 const legacy=()=>{cap.textContent=
   (cfg.planGate===undefined&&cfg.enforce===true)
    ?'preset from the legacy enforce: true — saving rewrites it as planGate: "deny"'
    :(cfg.planGate===undefined&&typeof cfg.enforce==='boolean')
    ?'a legacy enforce key is in the file — any change here removes it'
    :'';};
 legacy();
 sel.onchange=()=>{const v=sel.value;
  if(v)setPath(cfg,'planGate',v);else delPath(cfg,'planGate');
  delPath(cfg,'enforce');legacy();};
 return el('div',{class:'f'},sel,cap);}

/**
 * The identifiers whose values are never written to a log.
 *
 * The shipped defaults are ACTIVE while this list is empty and vanish the moment
 * it is not: `_config.token_vars` returns the configured list only when that list
 * is non-empty, so writing anything here REPLACES the defaults and never adds to
 * them. An empty box that silently means the defaults and a one-entry box that
 * silently means only that one entry look identical, so both states say which
 * they are — empty shows the defaults as ghost chips, and a list that has dropped
 * some of them names what is no longer covered and offers to put it back.
 *
 * @param {object} cfg - the config draft; mutated as identifiers are added and
 *   removed, and the key is deleted outright when the list empties, so that the
 *   defaults come back rather than an empty array being saved
 * @param {{guardEdits: {tokenVars: string[]}}} d - the shipped defaults, read
 *   directly: both the ghost chips and the not-covered notice come from here, so
 *   this renderer assumes the panel was served its defaults
 * @returns {HTMLDivElement} the editor above its notice
 */
function tokenVarsField(cfg,d){
 // Guarded for the reason above, and stated rather than assumed: this renderer
 // needs the shipped defaults, and an install that did not serve them gets an
 // empty ghost row instead of a thrown render that takes the whole tab with it.
 const defs=((d&&d.guardEdits)||{}).tokenVars||[];
 const box=el('div',{id:fieldId('guardEdits.tokenVars'),tabindex:'-1'});
 const note=el('div');
 const cur=()=>{const v=getPath(cfg,'guardEdits.tokenVars');return Array.isArray(v)?v:[];};
 // Only the notice is redrawn. Rebuilding the list editor would take the caret out
 // of the box you are typing in, every time you add a name.
 const draw=()=>{note.textContent='';
  const list=cur();
  if(!list.length){
   note.append(el('div',{class:'ghost'},
     el('span',{class:'mut small'},'defaults are active:'),
     defs.map(v=>el('span',{class:'chip ghosted'},v))));return;}
  const missing=defs.filter(v=>!list.includes(v));
  if(missing.length)note.append(el('div',{class:'findings warn'},
    'Your list REPLACES the defaults — it does not add to them. Not covered any '
    +'more: '+missing.join(', ')+'. ',
    el('button',{class:'lnk',type:'button',onclick:()=>{
      const merged=[...missing,...cur()];setPath(cfg,'guardEdits.tokenVars',merged);
      redraw(merged);}},'put them back')));};
 let redraw=()=>{};
 const list=listEditor(cur,a=>{if(a.length)setPath(cfg,'guardEdits.tokenVars',a);
   else delPath(cfg,'guardEdits.tokenVars');draw();},'identifier…',null,
   'Secrets never written to logs: add an identifier');
 // The name has to be on the REPLACEMENT too. `redraw` swaps a whole new editor in
 // when the defaults notice changes, and an aria-label dropped there would be
 // invisible — the box looks the same and has stopped having a name.
 redraw=()=>{const fresh=listEditor(cur,a=>{
   if(a.length)setPath(cfg,'guardEdits.tokenVars',a);
   else delPath(cfg,'guardEdits.tokenVars');draw();},'identifier…',null,
   'Secrets never written to logs: add an identifier');
  list.replaceWith(fresh);draw();};
 box.append(list,note);draw();return box;}

/**
 * Extra path patterns treated as secrets, as regexes.
 *
 * Each pattern is checked against the browser's engine as it is typed and a
 * rejected one is marked, but the save is decided by Python's engine — the one
 * the hook actually runs. So this catches a typo early and never certifies a
 * pattern as valid.
 *
 * @param {object} cfg - the config draft; mutated as patterns are added and
 *   removed, and the key is deleted when the list empties
 * @returns {HTMLDivElement} the editor above the note explaining the match
 *   semantics, which are substring and case-insensitive rather than the
 *   whole-path match the word "pattern" suggests
 */
function secretPatternsField(cfg){
 const box=el('div',{id:fieldId('secretPatterns.extra'),tabindex:'-1'});
 const cur=()=>{const v=getPath(cfg,'secretPatterns.extra');return Array.isArray(v)?v:[];};
 box.append(listEditor(cur,a=>{if(a.length)setPath(cfg,'secretPatterns.extra',a);
   else delPath(cfg,'secretPatterns.extra');},'regex…  e.g.  \\.env$',reErr,
   'Extra files treated as secrets: add a pattern'));
 box.append(el('p',{class:'blurb'},'Regexes, matched case-insensitively anywhere in '
  +'the path — so ".env" also matches secrets.envelope. Anchor it (\\.env$) when you '
  +'mean the file. A pattern your browser rejects is marked here; the save is '
  +'decided by Python’s engine, which is the one the hook uses.'));
 return box;}

/**
 * The table of per-path banned patterns, each with the message the guard prints.
 *
 * A rule is three fields and the hook needs all three: one that is missing a
 * field, or whose pattern will not compile, is skipped in silence when the guard
 * runs — so saving one from here is refused instead, which is the only place a
 * reader can be told.
 *
 * The path test is a SUBSTRING match, not a prefix. `pathPrefix` stays the key on
 * disk because configs in the field already use it, and the column label is what
 * tells the truth about what it does.
 *
 * @param {object} cfg - the config draft; mutated as rules are added, edited and
 *   removed, and the key is deleted when the last rule goes
 * @returns {HTMLDivElement} the header row, one row per rule with its own regex
 *   error line, the add button, and the note about the substring match
 */
function customRulesField(cfg){
 const wrap=el('div',{id:fieldId('guardEdits.customRules'),tabindex:'-1'});
 // The list is held here and written into `cfg` only when it has something in it.
 // It used to create `guardEdits.customRules: []` in the config the moment this
 // field RENDERED, so merely opening Settings on a project that had never set a
 // custom rule left an edit sitting in the form — invisible while a save wrote
 // whatever the form held, and, now that a save says what it is about to do, a
 // phantom row in the confirm dialog and a Discard button offering to throw away
 // a change nobody made.
 const cur=()=>{const v=getPath(cfg,'guardEdits.customRules');
  return Array.isArray(v)?v:[];};
 let arr=cur();
 const sync=()=>{if(arr.length)setPath(cfg,'guardEdits.customRules',arr);
  else delPath(cfg,'guardEdits.customRules');};
 const rules=()=>arr;
 const draw=()=>{wrap.textContent='';
  wrap.append(el('div',{class:'rule rulehead mut small'},
    el('span',{},'path contains'),el('span',{},'banned pattern (regex)'),
    el('span',{},'message shown when it fires'),el('span',{},'')));
  rules().forEach((r,i)=>{
   // `pathPrefix` is the key on disk and stays that, because configs in the field
   // already use it. The LABEL tells the truth about what it does: the hook tests
   // `prefix in path` against the path the tool reported, usually absolute.
   // Named by the column it sits under plus the row number. The `rulehead` row
   // above carries those three words visibly, but it is a header, not a label, and
   // it names three columns rather than one box — so the accessible name repeats
   // the column and adds the only thing that tells one row from the next.
   const pp=el('input',{value:r.pathPrefix||'',placeholder:'realtime/',
     'aria-label':'rule '+(i+1)+' path contains'});
   pp.oninput=()=>r.pathPrefix=pp.value;
   const bp=el('input',{value:r.bannedPattern||'',placeholder:'\\.removeAllListeners\\(',
     'aria-label':'rule '+(i+1)+' banned pattern (regex)'});
   const err=el('div',{class:'ferr'});
   const lint=()=>{const e=reErr(bp.value);bp.classList.toggle('bad',!!e);
     err.textContent=e?'your browser rejects this pattern: '+e:'';};
   bp.oninput=()=>{r.bannedPattern=bp.value;lint();};lint();
   const ms=el('input',{value:r.message||'',placeholder:'why this is banned here',
     'aria-label':'rule '+(i+1)+' message shown when it fires'});
   ms.oninput=()=>r.message=ms.value;
   wrap.append(el('div',{class:'rule'},pp,bp,ms,
     el('button',{class:'btn small','aria-label':'remove rule '+(i+1),
       onclick:()=>{arr.splice(i,1);sync();draw();}},'×')),err);});
  wrap.append(el('button',{class:'btn small',onclick:()=>{
    arr.push({pathPrefix:'',bannedPattern:'',message:''});sync();draw();}},'+ rule'));
  wrap.append(el('p',{class:'blurb'},'The path test is a SUBSTRING match, not a '
   +'prefix — "realtime/" fires under src/realtime/ and packages/web/src/realtime/ '
   +'alike. A rule missing either field, or whose pattern will not compile, is '
   +'skipped in silence when the hook runs; saving here refuses it instead.'));};
 draw();return wrap;}

/**
 * The two absolute cost thresholds, and a running verdict on the pair.
 *
 * The runtime applies one predicate — high above zero and no greater than
 * outlier — and anything else falls back to the project-relative basis computed
 * from completed tasks. That fallback is silent everywhere else, which is why all
 * three states are named here as they are typed: both empty (the relative basis,
 * and what it needs before it works), one set (ignored, so say so), and a pair
 * the predicate rejects.
 *
 * @param {object} cfg - the config draft; each box writes its own path and
 *   deletes it when cleared, so an unset threshold leaves no key behind
 * @returns {HTMLDivElement} the pair of boxes above the verdict, which is
 *   recomputed on every keystroke in either
 */
function bandsField(cfg){
 const box=el('div',{id:fieldId('usage.bands'),tabindex:'-1'});
 const row=el('div',{class:'row'}),warn=el('div');
 const mk=(key,lbl)=>{const p='usage.bands.'+key;
  const inp=el('input',{type:'number',min:'0',step:'0.01',id:fieldId(p),
    value:getPath(cfg,p)??'',placeholder:'not set'});
  inp.oninput=()=>{if(inp.value==='')delPath(cfg,p);else setPath(cfg,p,Number(inp.value));lint();};
  return el('div',{class:'f'},klabel(lbl,p,null,fieldId(p)),inp);};
 const lint=()=>{const hi=getPath(cfg,'usage.bands.highUSD'),
   ou=getPath(cfg,'usage.bands.outlierUSD');
  warn.textContent='';
  if(hi==null&&ou==null){warn.append(el('div',{class:'findings ok'},
    'Both empty: bands calibrate from this project’s own completed tasks '
    +'(median and p90), once there are five of them.'));return;}
  if(hi==null||ou==null){warn.append(el('div',{class:'findings warn'},
    'Set BOTH or neither — one threshold alone is ignored and the bands fall back '
    +'to the project-relative basis.'));return;}
  if(!(hi>0&&hi<=ou))warn.append(el('div',{class:'findings warn'},
    'high must be above 0 and no greater than outlier. As written this pair is '
    +'ignored at runtime and the bands fall back to the project-relative basis — '
    +'silently, which is why it is said here.'));};
 row.append(mk('highUSD','high above'),mk('outlierUSD','outlier above'));
 box.append(row,warn);lint();
 return box;}

/**
 * Per-model token rates, as overrides on top of the shipped table.
 *
 * The rows are the union of the models Python prices and the models this config
 * already overrides, so an override for a model the plugin has never heard of
 * still has a row to live in. An empty box means the shipped rate — printed as
 * its placeholder — so only what was actually changed is written, and clearing
 * the last cell of a model drops that model's object rather than leaving an empty
 * one behind.
 *
 * An unrecognised model id is priced at the longest matching prefix and then at
 * the top-tier default, which over-states spend on purpose: for a cost display,
 * too high is the safer error.
 *
 * @param {object} cfg - the config draft; mutated per cell, and the whole key is
 *   deleted once no override is left
 * @param {{usage: {pricing: Object<string, {in?: number, out?: number,
 *   cacheW5m?: number, cacheW1h?: number, cacheR?: number}>}}} d - the shipped
 *   defaults, read directly for the row set and the placeholders
 * @returns {HTMLDivElement} the scrollable table, the add box with its model
 *   menu, and the note about how an unpriced id is charged
 */
function pricingField(cfg,d){
 const wrap=el('div',{id:fieldId('usage.pricing'),tabindex:'-1'});
 const COLS=[['in','input'],['out','output'],['cacheW5m','cache w 5m'],
   ['cacheW1h','cache w 1h'],['cacheR','cache read']];
 const cur=()=>{const v=getPath(cfg,'usage.pricing');
  return (v&&typeof v==='object'&&!Array.isArray(v))?v:{};};
 // The shipped rate table, guarded ONCE. It used to be read as
 // `d.usage.pricing` on the models line and as `(d.usage.pricing||{})` two lines
 // below - and the second guard could never fire, because the first read would
 // already have thrown. Two spellings of one assumption is how a reader comes to
 // believe the guarded one is the careful one.
 const shipped=((d&&d.usage)||{}).pricing||{};
 const draw=()=>{wrap.textContent='';
  const over=cur(),models=[...new Set([...Object.keys(shipped),...Object.keys(over)])].sort();
  const tbl=el('table',{class:'ptbl'},tableHead(['model'].concat(
    COLS.map(([,l])=>({attrs:{class:'n'},label:l})),[null])));
  const tb=el('tbody');
  models.forEach(m=>{
   const def=shipped[m]||{},row=over[m]||{};
   const tds=COLS.map(([k])=>{
    const inp=el('input',{type:'number',min:'0',step:'0.01',value:row[k]??'',
      placeholder:def[k]==null?'—':String(def[k]),'aria-label':m+' '+k});
    inp.oninput=()=>{const o=cur();
     if(inp.value===''){if(o[m])delete o[m][k];}
     else{o[m]=o[m]||{};o[m][k]=Number(inp.value);}
     if(o[m]&&!Object.keys(o[m]).length)delete o[m];
     if(Object.keys(o).length)setPath(cfg,'usage.pricing',o);
     else delPath(cfg,'usage.pricing');};
    return el('td',{class:'n'},inp);});
   tb.append(el('tr',{},el('td',{class:'mono'},m),tds,
     el('td',{},over[m]?el('button',{class:'btn small','aria-label':'reset '+m,
       title:'drop this override and use the shipped rate',
       onclick:()=>{const o=cur();delete o[m];
        if(Object.keys(o).length)setPath(cfg,'usage.pricing',o);
        else delPath(cfg,'usage.pricing');draw();}},'reset'):null)));});
  tbl.append(tb);wrap.append(el('div',{class:'ptblwrap'},tbl));
  const add=el('input',{placeholder:'add a model id…',
    'aria-label':'Rates per million tokens: add a model id'});
  const addModel=v=>{const o=cur();o[v]=o[v]||{};
   setPath(cfg,'usage.pricing',o);add.value='';draw();};
  add.addEventListener('keydown',e=>{if(e.key!=='Enter'||!add.value.trim())return;
   addModel(add.value.trim());});
  // close() BEFORE addModel: draw() rebuilds this whole box, menu included.
  wrap.append(el('div',{class:'row'},comboWrap(add,modelItems,(name,close)=>{
   close();addModel(name);})));
  wrap.append(el('p',{class:'blurb'},'Empty means the shipped rate shown in the box, '
   +'so only what you change is written. An unrecognised model id falls back to the '
   +'longest matching prefix and then to _default, which is priced at the top tier '
   +'on purpose: over-stating spend is the safer error for a cost display.'));};
 draw();return wrap;}
