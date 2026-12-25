'use strict';
const $=id=>document.getElementById(id), jobs=new Map(), inputs=new Map();
let pending=null,epoch=0;
function tell(msg){$('status').textContent=msg}
function reset(){pending=null;$('review').replaceChildren();$('fill').disabled=true;$('result').textContent=''}
for(const name of names){
 const label=document.createElement('label'),el=document.createElement(name==='Cover letter'?'textarea':'input');
 el.autocomplete='off';el.spellcheck=false;el.maxLength=name==='Cover letter'?7000:240;el.oninput=reset;
 label.append(name,el);$('fields').append(label);inputs.set(name,el);
}
function render(){
 const filtered=rank(jobs.values(),$('roles').value,$('place').value,$('avoid').value);
 $('count').textContent=filtered.length+(filtered.length===1?' match / ':' matches / ')+jobs.size+' openings';
 $('jobs').replaceChildren();
 for(const j of filtered.slice(0,250)){
  const a=document.createElement('a');a.href=j.url;a.target='_blank';a.rel='noreferrer noopener';
  a.textContent=[j.title,j.place,new URL(j.url).hostname,j.hits.join(', ')].filter(Boolean).join(' · ');
  $('jobs').append(a);
 }
 if(filtered.length>250)$('jobs').append('Showing 250. Narrow the filters.');
}
function add(j){
 const u=new URL(j.url);
 if(u.protocol!=='https:'||u.username||u.password||u.port)return;
 j.url=u.origin+u.pathname;jobs.set(j.url,j);
}
for(const id of ['roles','place','avoid'])$(id).oninput=render;
$('parse').onclick=()=>{
 for(const [key,id] of [['Roles','roles'],['Locations','place'],['Exclusions','avoid']]){
  const line=$('prefs').value.split('\n').find(x=>x.startsWith(key+':'));
  $(id).value=line?line.slice(key.length+1).trim():'';
 }
 $('prefs').value='';render();
};
async function active(){return (await chrome.tabs.query({active:true,currentWindow:true}))[0].id}
async function run(target,func,args=[]){
 const [r]=await chrome.scripting.executeScript({target,func,args});
 if(!r?.result)throw Error();
 return r;
}
$('scan').onclick=async()=>{
 try{
  const {result}=await run({tabId:await active()},links);
  result.forEach(add);render();tell('Read '+result.length+' job links. Page scans only match text visible in each link.');
 }catch{tell('Open a public careers page and click the Roz toolbar icon on that tab first.')}
};
$('search').onclick=async()=>{
 const ids=[...new Set($('boards').value.split(',').map(x=>x.trim()).filter(Boolean))];
 if(!ids.length||ids.length>10||ids.some(x=>!/^[\w-]{1,80}$/.test(x)))return tell('Enter 1–10 valid Greenhouse board IDs.');
 const failed=[];
 $('search').disabled=true;
 try{
  if(!await chrome.permissions.request({origins:['https://boards-api.greenhouse.io/*']}))return tell('Permission declined. No search sent.');
  for(const id of ids){
   tell('Reading '+id);
   try{
    const r=await fetch('https://boards-api.greenhouse.io/v1/boards/'+id+'/jobs',{credentials:'omit',redirect:'error',cache:'no-store',referrerPolicy:'no-referrer',signal:AbortSignal.timeout(12000)});
    if(!r.ok)throw Error();
    const data=await r.json();
    if(!Array.isArray(data.jobs))throw Error();
    for(const item of data.jobs.slice(0,5000)){
     if(!Number.isSafeInteger(item.id)||item.id<=0||typeof item.title!=='string'||item.title.length>500)continue;
     add({title:item.title,place:String(item.location?.name||''),url:'https://job-boards.greenhouse.io/'+id+'/jobs/'+item.id});
    }
   }catch{failed.push(id)}
  }
  render();tell(failed.length?'Could not read '+failed.join(', '):'Search complete. Verify each listing on the employer site.');
 }catch{tell('Board access unavailable. Use page scan.')}
 finally{$('search').disabled=false}
};
$('preview').onclick=async()=>{
 reset();
 try{
  const start=epoch,tabId=await active(),{result,documentId}=await run({tabId},application);
  if(await active()!==tabId||start!==epoch)return;
  if(!documentId)throw Error();
  const selected=[];
  $('review').append(result.here);
  for(const key of result.keys){
   const value=inputs.get(key)?.value.trim();
   if(!value)continue;
   const check=document.createElement('input'),label=document.createElement('label');
   check.type='checkbox';label.append(check,key+' — '+value);$('review').append(label);
   selected.push({key,value,check});
   check.onchange=()=>{$('fill').disabled=!selected.some(item=>item.check.checked)};
  }
  if(!selected.length){$('result').textContent='No matching empty fields. Check your answers or fill manually.';return}
  pending={epoch,tabId,documentId,here:result.here,selected};$('fill').disabled=true;
 }catch{$('result').textContent='Open a supported application page, click the Roz toolbar icon on that tab and retry.'}
};
$('fill').onclick=async()=>{
 const p=pending;if(!p)return;
 const values=p.selected.filter(x=>x.check.checked).map(x=>[x.key,x.value]);
 if(!values.length){$('result').textContent='Select at least one field.';return}
 reset();
 try{
  if(await active()!==p.tabId||p.epoch!==epoch)throw Error();
  const {result}=await run({tabId:p.tabId,documentIds:[p.documentId]},application,[p.here,values]);
  $('result').textContent='Filled '+result.done.length+' of '+values.length+'. Verify every field on the page. Nothing submitted by Roz.';
 }catch{$('result').textContent='Could not confirm completion. Check fields and preview again.'}
};
$('clear').onclick=()=>{for(const el of document.querySelectorAll('input,textarea'))el.value='';reset();location.reload()};



let attachment=null;
function forget(){
 attachment=null;
 $('consent').checked=false;$('attach').disabled=true;$('consent').disabled=true;
 $('destination').textContent='';$('fileStatus').textContent='';
}
$('resume').onchange=forget;
$('consent').onchange=()=>{$('attach').disabled=!attachment||!$('consent').checked};
$('inspect').onclick=async()=>{
 forget();
 const file=$('resume').files[0];
 const ext=file?.name.split('.').pop().toLowerCase();
 const mime=new Map([['pdf','application/pdf'],['txt','text/plain'],['docx','application/vnd.openxmlformats-officedocument.wordprocessingml.document']]).get(ext);
 if(!file||!file.size||file.size>3000000||!mime){$('fileStatus').textContent='Choose one PDF, DOCX or TXT up to 3 MB.';return}
 try{
  const start=epoch,tabId=await active(),{result,documentId}=await run({tabId},application);
  if(await active()!==tabId||start!==epoch)return;
  if(!documentId||!result.slot||file!==$('resume').files[0])throw Error();
  attachment={epoch,tabId,documentId,here:result.here,file,ext,mime};
  $('destination').textContent=file.name+' ('+file.size+' bytes) → '+result.here+' as resume.'+ext;
  $('consent').disabled=false;
 }catch{$('fileStatus').textContent='No unique empty résumé control found. Check the application and attach manually if needed.'}
};
$('attach').onclick=async()=>{
 const a=attachment;
 if(!a||!$('consent').checked||a.file!==$('resume').files[0])return;
 forget();
 try{
  if(await active()!==a.tabId||a.epoch!==epoch)throw Error();
  const data=await new Promise((resolve,reject)=>{
   const reader=new FileReader();
   reader.onload=()=>resolve(reader.result.split(',')[1]);reader.onerror=reject;reader.readAsDataURL(a.file);
  });
  if(a.file!==$('resume').files[0]||await active()!==a.tabId||a.epoch!==epoch)throw Error();
  const target={tabId:a.tabId,documentIds:[a.documentId]};
  const checked=await run(target,application,[a.here,[]]);
  if(!checked.result.slot||await active()!==a.tabId||a.epoch!==epoch)throw Error();
  const r=await run(target,application,[a.here,[],{ext:a.ext,mime:a.mime,data}]);
  if(!r.result.attached)throw Error();
  $('fileStatus').textContent='File passed to the page. Upload unconfirmed. Check the site for acceptance or errors before continuing. Roz did not submit.';
 }catch{$('fileStatus').textContent='Attachment unconfirmed. Check the site before trying again.'}
 finally{$('resume').value=''}
};

// No tab URLs or histories are stored. Discard any consent tied to the old page.
function pageChanged(){
 epoch++;
 const reviewed=pending||attachment||$('review').childElementCount||$('resume').files.length;
 reset();forget();
 const picker=$('resume');
 if(picker.files.length){
  const clean=picker.cloneNode(false);
  clean.value='';clean.onchange=forget;picker.replaceWith(clean);
 }
 if(reviewed)$('result').textContent='Page changed. Preview this application again and reselect any file.';
}
chrome.tabs.onActivated?.addListener(pageChanged);
chrome.tabs.onUpdated?.addListener((id,change,tab)=>{
 if((tab.active||pending?.tabId===id||attachment?.tabId===id)&&
    (change.status==='loading'||change.url))pageChanged();
});
chrome.tabs.onRemoved?.addListener(id=>{
 if(pending?.tabId===id||attachment?.tabId===id)pageChanged();
});
