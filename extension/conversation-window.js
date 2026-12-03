'use strict';
const el=id=>document.getElementById(id);
let lastCallState;
async function request(type){const reply=await chrome.runtime.sendMessage({type});if(!reply?.ok)throw Error(reply?.error||CTI18n.t('Расширение не ответило.'));return reply.result;}
function status(state){
  if(!state)return;
  lastCallState=state;
  el('call-panel').dataset.phase=state.phase;el('call-state').textContent=CTI18n.t(state.text);
  el('call-heading').textContent=({active:CTI18n.t('Перевод работает'),starting:CTI18n.t('Подготовка…'),stopping:CTI18n.t('Остановка…'),error:CTI18n.t('Перевод остановлен: ошибка'),stopped:CTI18n.t('Перевод выключен')})[state.phase]||CTI18n.t('Состояние перевода');
  el('call-stop').disabled=!['starting','active'].includes(state.phase);
  el('transcript-folder').disabled=['starting','active','stopping'].includes(state.phase);
  el('call-error-code').hidden=!state.code;el('call-error-code').textContent=state.code?CTI18n.t('Код ошибки: ')+state.code:'';
}
el('call-stop').addEventListener('click',async()=>{el('call-stop').disabled=true;try{status(await request('call-stop'));}catch(error){status({phase:'error',text:CTI18n.t(error.message)});}});
el('transcripts').addEventListener('click',()=>request('open-transcripts').catch(error=>status({phase:'error',text:CTI18n.t(error.message)})));
el('transcript-folder').addEventListener('click',async()=>{try{const folder=await request('transcript-folder-choose');el('transcript-path').textContent=folder.name;}catch(error){status({phase:'error',text:CTI18n.t(error.message)});}});
request('transcript-destination').then(folder=>{el('transcript-path').textContent=folder.name;el('transcript-path').title=folder.path;}).catch(()=>{});
el('export-metrics').addEventListener('click',CTConversation.exportMetrics);
chrome.storage.onChanged.addListener((changes,area)=>{if(area!=='session')return;if(changes.callStatus)status(changes.callStatus.newValue);if(changes.liveConversation)CTConversation.render(changes.liveConversation.newValue);});
CTI18n.onChange(()=>{if(lastCallState)status(lastCallState);CTConversation.refresh();});
CTI18n.ready.then(()=>Promise.all([request('state').then(data=>{CTI18n.setLanguage(data.ui_language);el('diagnostics').hidden=data.is_owner!==true;}),request('call-state').then(status),request('conversation-state').then(CTConversation.render)])).catch(error=>status({phase:'error',text:CTI18n.t(error.message)}));
