'use strict';
const names=['Full name','First name','Last name','Email','Phone','LinkedIn','Portfolio','Website','Current company','Current title','Cover letter'];
function rank(jobs,roles,place,avoid){
 const split=s=>s.toLowerCase().split('|').map(x=>x.trim()).filter(Boolean);
 const targets=split(roles),locations=split(place),omit=split(avoid);
 const found=[];
 for(const j of jobs){
  const title=j.title.toLowerCase(),all=title+' '+j.place.toLowerCase();
  const hits=targets.filter(t=>title.includes(t));
  if((targets.length&&!hits.length)||(locations.length&&!locations.some(l=>all.includes(l)))||omit.some(x=>all.includes(x)))continue;
  found.push({...j,hits,points:hits.length+Number(targets.includes(title))*2});
 }
 return found.sort((a,b)=>b.points-a.points||a.title.localeCompare(b.title));
}
function links(){
 const out=[];
 for(const a of document.links){
  if(out.length>=500)break;
  if(!a.checkVisibility({checkOpacity:true,checkVisibilityCSS:true})||!a.getClientRects().length||a.protocol!=='https:'||a.username||a.password||a.port)continue;
  if(a.origin!==location.origin&&!['jobs.ashbyhq.com','boards.greenhouse.io','job-boards.greenhouse.io','jobs.lever.co'].includes(a.hostname))continue;
  if(!/(\/(jobs?|careers?|positions?|openings?|vacancies|postings?)\/[^/]+|\/[a-z0-9_-]+\/[0-9a-f-]{32,36})/i.test(a.pathname))continue;
  const title=a.innerText.trim().replace(/\s+/g,' ').slice(0,250);
  if(title)out.push({title,place:'',url:a.origin+a.pathname});
 }
 return out;
}
// Runs in Chrome's isolated world. Preview receives no candidate values.
function application(expected,approved,file){
 if(window.top!==window.self||location.username||location.password)throw Error('Unsupported destination');
 const here=location.origin+location.pathname;
 const ashby=location.origin==='https://jobs.ashbyhq.com'&&/^\/[\w.-]+\/[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}(\/application)?\/?$/i.test(location.pathname);
 const gh=['https://job-boards.greenhouse.io','https://boards.greenhouse.io'].includes(location.origin)&&/^\/[\w.-]+\/jobs\/\d+\/?$/.test(location.pathname);
 if(!(ashby||gh)||expected&&here!==expected)throw Error('Wrong page');
// Pass only an approved file to a unique résumé control on the reviewed document.
function resumeSlot(){
 const slots=[];
 for(const el of document.querySelectorAll('input[type=file]')){
  if(el.matches(':disabled,[multiple],[webkitdirectory]')||el.files.length||el.closest('[inert],[aria-hidden=true]'))continue;
  const visible=x=>x&&x.checkVisibility({checkOpacity:true,checkVisibilityCSS:true})&&x.getBoundingClientRect().width>=8&&x.getBoundingClientRect().height>=8;
  let label=el.labels?.[0]||document.getElementById(el.getAttribute('aria-labelledby')||'')||el.closest('.ashby-application-form-field-entry')?.querySelector('label');
  // The Greenhouse file control is labeled "Attach". Check its visible group too.
  if(gh&&el.closest('.file-upload')){
   const group=el.closest('.file-upload');
   const headings=group.querySelectorAll(':scope > .upload-label');
   const buttons=el.parentElement.querySelectorAll(':scope > button');
   if(el.id!=='resume'||document.querySelectorAll('[id="resume"]').length!==1||
      group.querySelectorAll('input[type=file]').length!==1||headings.length!==1||
      !visible(headings[0])||!/^resume\s*\/\s*cv[\s*]*$/i.test(headings[0].innerText.trim())||
      buttons.length!==1||!visible(buttons[0])||buttons[0].matches(':disabled,[aria-disabled=true]')||
      buttons[0].innerText.trim()!=='Attach'||label?.innerText.trim()!=='Attach')continue;
   label=headings[0];
  }
  if(ashby&&el.id.startsWith('_systemfield_')&&el.id!=='_systemfield_resume')continue;
  const title=(label?.innerText||el.getAttribute('aria-label')||'').normalize('NFD').replace(/[\u0300-\u036f]/g,'').trim().toLowerCase().replace(/[\s*:]+$/,'');
  if(!/^(upload (your )?)?(resume|cv|resume\s*\/\s*cv|curriculum vitae)$/.test(title))continue;
  if(!visible(el)&&!visible(label))continue;
  slots.push(el);
 }
 return slots.length===1?slots[0]:null;
}
const slot=resumeSlot();
if(file){
 if(!expected||expected!==here||!slot||!file.data||file.data.length>4200000)throw Error('Attachment changed');
 const accepts=slot.accept.toLowerCase().split(',').map(x=>x.trim()).filter(Boolean);
 if(accepts.length&&!accepts.some(x=>x===file.mime||x==='*/*'||x==='.'+file.ext))throw Error('Unsupported file');
 const bytes=Uint8Array.from(atob(file.data),c=>c.charCodeAt(0));
 const transfer=new DataTransfer();
 transfer.items.add(new File([bytes],'resume.'+file.ext,{type:file.mime}));
 slot.files=transfer.files;
 slot.dispatchEvent(new Event('input',{bubbles:true}));
 slot.dispatchEvent(new Event('change',{bubbles:true}));
 return {attached:true};
}

 const aliases=new Map(Object.entries({
 'name':'Full name','full name':'Full name','first name':'First name','last name':'Last name',
 'email':'Email','email address':'Email','phone':'Phone','phone number':'Phone','mobile phone':'Phone',
 'linkedin':'LinkedIn','linkedin url':'LinkedIn','linkedin profile':'LinkedIn','linkedin profile url':'LinkedIn',
 'portfolio':'Portfolio','portfolio url':'Portfolio','website':'Website','personal website':'Website',
 'current company':'Current company','current title':'Current title','cover letter':'Cover letter'
 }));
 const fields=new Map(),duplicates=new Set(),done=[];
 function identify(el){
  if(!['text','email','tel','url','textarea'].includes(el.type)||el.value.trim()||el.matches(':disabled,[readonly]')||el.closest('[hidden],[inert],[aria-hidden=true]')||el.matches('[role=combobox],[autocomplete*=password],[autocomplete=one-time-code]')||!el.checkVisibility({checkOpacity:true,checkVisibilityCSS:true})||el.getBoundingClientRect().width<12||el.getBoundingClientRect().height<8)return;
  const label=el.labels?.[0]?.innerText||el.getAttribute('aria-label')||document.getElementById(el.getAttribute('aria-labelledby')||'')?.innerText||el.closest('.ashby-application-form-field-entry')?.querySelector('label')?.innerText||'';
  const key=aliases.get(label.toLowerCase().replace(/[\s*:]+$/,'').trim());
  if(el.type==='email'&&key!=='Email'||el.type==='tel'&&key!=='Phone')return;
  if(el.type==='url'&&!['LinkedIn','Portfolio','Website'].includes(key))return;
  if(key==='Cover letter'&&el.type!=='textarea')return;
  return key;
 }
 for(const el of document.querySelectorAll('input,textarea')){
  const key=identify(el);
  if(!key)continue;
  if(fields.has(key))duplicates.add(key);
  fields.set(key,el);
 }
 for(const key of duplicates)fields.delete(key);
 for(const [key,value] of approved||[]){
  const el=fields.get(key);
  if(!el||!el.isConnected||here!==location.origin+location.pathname||identify(el)!==key||el.maxLength>=0&&value.length>el.maxLength)continue;
  const proto=el.type==='textarea'?HTMLTextAreaElement.prototype:HTMLInputElement.prototype;
  Object.getOwnPropertyDescriptor(proto,'value').set.call(el,value);
  el.dispatchEvent(new Event('input',{bubbles:true}));
  el.dispatchEvent(new Event('change',{bubbles:true}));
  if(el.value===value)done.push(key);
 }
 return {here,slot:!!slot,keys:[...fields.keys()],done};
}
