'use strict';
globalThis.CTI18n = (() => {
  const rows=globalThis.CTUICopy, bySource=new Map(rows.map(row=>[row[0],row]));
  const canonical=new Map();
  for(const row of rows)for(const value of row)canonical.set(value,row[0]);
  let language='uk';
  const listeners=[];
  const locales={uk:'uk-UA',ru:'ru-RU',en:'en-US'};
  const nameFormatters={};
  function t(value){
    if(typeof value!=='string')return value;
    const key=value.trim(),source=canonical.get(key),row=bySource.get(source);
    return row ? value.replace(key,row[{ru:0,uk:1,en:2}[language]]) : value;
  }
  function apply(root=globalThis.document){
    if(!root)return;
    const skip='script,style,template,.original,.translated,.interim,#entries article,#transcript-path,#folder-name';
    const walker=document.createTreeWalker(root,NodeFilter.SHOW_TEXT);
    let node;
    while((node=walker.nextNode()))if(!node.parentElement?.closest(skip))node.nodeValue=t(node.nodeValue);
    for(const node of root.querySelectorAll('[title],[placeholder],[aria-label]')){
      if(node.closest(skip))continue;
      for(const name of ['title','placeholder','aria-label'])if(node.hasAttribute(name))node.setAttribute(name,t(node.getAttribute(name)));
    }
  }
  function setLanguage(value){
    if(!Object.hasOwn(locales,value))return;
    const changed=language!==value; language=value;
    if(globalThis.document){document.documentElement.lang=language;apply();}
    if(changed)for(const listener of listeners)listener(language);
  }
  function languageName(code){
    try{return (nameFormatters[language]||=new Intl.DisplayNames([locales[language]],{type:'language'})).of(code);}
    catch{return code;}
  }
  const ready=globalThis.chrome?.storage?.local?.get('uiLanguage').then(data=>setLanguage(data.uiLanguage||'uk')).catch(()=>setLanguage('uk'))||Promise.resolve();
  globalThis.chrome?.storage?.onChanged?.addListener((changes,area)=>{
    if(area==='local'&&changes.uiLanguage)setLanguage(changes.uiLanguage.newValue);
  });
  if(globalThis.document){
    if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',()=>apply(),{once:true});else apply();
  }
  return {t,apply,setLanguage,languageName,ready,onChange:listener=>listeners.push(listener),
    get language(){return language;},get locale(){return locales[language];}};
})();
if(typeof module!=='undefined')module.exports=globalThis.CTI18n;
