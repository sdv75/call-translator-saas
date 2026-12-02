'use strict';
const el=id=>document.getElementById(id);
let sessions=[],entries=[];
async function request(type,extra={}) {
  const response=await chrome.runtime.sendMessage({type,...extra});
  if(!response?.ok) throw Error(response?.error || CTI18n.t('Не удалось прочитать стенограмму.'));
  return response.result;
}
async function show() {
  el('export').disabled=true;el('entries').replaceChildren();
  if(!el('session').value) return;
  entries=await request('journal-entries',{session:el('session').value});
  for(const entry of entries) {
    const article=document.createElement('article'),heading=document.createElement('h2'),original=document.createElement('p'),translated=document.createElement('p');
    heading.textContent=(entry.direction==='incoming'?CTI18n.t('Собеседники'):CTI18n.t('Я'))+(entry.uncertain?CTI18n.t(' · неуверенное распознавание'):'');
    original.textContent=entry.original;translated.textContent=entry.text || CTI18n.t('Перевод не получен');
    article.append(heading,original,translated);el('entries').append(article);
  }
  el('export').disabled=false;
}
el('session').addEventListener('change',()=>show().catch(error=>{el('status').textContent=CTI18n.t(error.message);}));
el('export').addEventListener('click',async()=>{
  const session=sessions.find(item=>item.id===el('session').value);
  if(!session) return;
  el('export').disabled=true;
  try{await request('journal-save',{session:session.id});el('status').textContent=CTI18n.t('Стенограмма сохранена в выбранной папке.');}
  catch(error){el('status').textContent=CTI18n.t(error.message);}
  finally{el('export').disabled=false;}
});
async function folder(){
  const value=await request('transcript-destination');
  el('folder-name').textContent=value.name;
  el('folder-status').textContent=value.requiresFolderChoice?CTI18n.t('Подтвердите прежнюю папку кнопкой «Выбрать папку».'):CTI18n.t('Автоматическое сохранение после разговора включено.');
}
function action(button,work){el(button).addEventListener('click',async()=>{
  try{await work();await folder();el('folder-status').textContent=CTI18n.t('Папка сохранена. Следующие стенограммы будут записываться сюда.');}
  catch(error){if(error.name!=='AbortError')el('folder-status').textContent=CTI18n.t(error.message);}
});}
action('choose-folder',()=>request('transcript-folder-choose'));
action('default-folder',()=>request('transcript-folder-default'));
CTI18n.onChange(()=>{
  for(const option of el('session').options){const session=sessions.find(item=>item.id===option.value);if(session)option.textContent=`${new Date(session.started_at).toLocaleString(CTI18n.locale)} · ${session.source} → ${session.target}`;}
  show().catch(error=>{el('status').textContent=CTI18n.t(error.message);});
});

(async()=>{
  await CTI18n.ready;
  try{
    await folder();
    const saved=(await chrome.storage.local.get('transcriptFileStatus')).transcriptFileStatus;
    if(saved?.ok===false)el('status').textContent=saved.text;
    sessions=await request('journal-sessions');
    if(!sessions.length) el('status').textContent=CTI18n.t('Сохранённых разговоров пока нет.');
    for(const session of sessions){const option=document.createElement('option');option.value=session.id;option.textContent=`${new Date(session.started_at).toLocaleString(CTI18n.locale)} · ${session.source} → ${session.target}`;el('session').append(option);}
    await show();
  }catch(error){el('status').textContent=CTI18n.t(error.message);}
})();
