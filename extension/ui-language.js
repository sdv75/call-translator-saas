'use strict';
(() => {
  const language = document.documentElement.lang;
  if (['uk', 'ru', 'en'].includes(language)) chrome.runtime.sendMessage({type:'ui-language', language}).catch(() => {});
})();
