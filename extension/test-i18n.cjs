'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
require('./ui-copy.js');
const i18n=require('./i18n.js');
const keys=new Set();
for(const row of globalThis.CTUICopy){assert.equal(row.length,3);assert(row.every(Boolean));assert(!keys.has(row[0]),'Duplicate source: '+row[0]);keys.add(row[0]);}
for(const name of ['popup.js','conversation.js','conversation-window.js','transcript.js']){
  const source=fs.readFileSync(path.join(__dirname,name),'utf8');
  for(const match of source.matchAll(/CTI18n\.t\('((?:\\.|[^'\\])*)'\)/g)){
    const key=match[1].trim();assert(keys.has(key),'Missing localized copy: '+key);
  }
}
i18n.setLanguage('en');
assert.equal(i18n.t('Версия '),'Version ');
assert.equal(i18n.t('Включить перевод'),'Turn on translation');
i18n.setLanguage('uk');
assert.equal(i18n.t('Turn on translation'),'Увімкнути переклад');
assert.equal(i18n.languageName('en'),'англійська');
i18n.setLanguage('invalid');assert.equal(i18n.language,'uk');
const source=fs.readFileSync(path.join(__dirname,'transcript-format.js'),'utf8');
const context={CTI18n:i18n,module:{exports:{}},Intl,Date};vm.runInNewContext(source,context);
const entry={direction:'incoming',original:'Настройка',text:'Включить перевод'};
const html=context.CTTranscript.html({started_at:1700000000000},[entry]);
assert(html.includes('lang="uk"'));
assert(html.includes('Стенограма Call Translator'));
assert(html.includes('>Настройка</p>'),'Original speech must stay unchanged');
assert(html.includes('>Включить перевод</p>'),'Translated speech must stay unchanged');
console.log('Extension i18n: complete copy, three locales, safe switching and unchanged transcript content passed');
