'use strict';
// Actual unpacked extension in a fresh profile. Only synthetic cabinet/account data.
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const {chromium}=require('../.tools/browser-qa/node_modules/playwright');
async function main(){
  const root=path.resolve(__dirname,'..'),folder=fs.mkdtempSync(path.join(root,'build','extension-locale-'));
  const executablePath=[process.env.PROGRAMFILES,process.env['PROGRAMFILES(X86)']].filter(Boolean)
    .map(base=>path.join(base,'Google/Chrome/Application/chrome.exe')).find(fs.existsSync);
  const context=await chromium.launchPersistentContext(path.join(folder,'profile'),{executablePath,headless:true,
    ignoreDefaultArgs:['--disable-extensions'],args:['--enable-unsafe-extension-debugging','--disable-background-networking','--disable-gpu']});
  const errors=[];
  context.on('page',page=>page.on('pageerror',error=>errors.push(error.message)));
  try{
    const cdp=await context.browser().newBrowserCDPSession();
    await cdp.send('Extensions.loadUnpacked',{path:path.join(root,'extension')});
    const worker=context.serviceWorkers()[0]||await context.waitForEvent('serviceworker');
    for(let attempt=0;attempt<50;attempt++){
      if(await worker.evaluate(()=>typeof globalThis.LocalVoiceClient==='function'))break;
      await new Promise(resolve=>setTimeout(resolve,100));
    }
    await worker.evaluate(async envelope=>{
      globalThis.fixtureAccountLanguage='en';
      globalThis.fetch=async()=>({ok:true,status:200,json:async()=>envelope});
      LocalVoiceClient.prototype.request=async type=>type==='catalog-info'?{voices:[
        {id:'ru-basic',language:'ru',gender:'male',display_name:'Русский',version:'1',compatible:true,download_bytes:1000},
        {id:'en-basic',language:'en',gender:'female',display_name:'English',version:'1',compatible:true,download_bytes:1000}
      ]}:{voices:[],selected:{},capabilities:['language-variants'],ready:false,reason:null};
      CTTranscriptFiles.configure({request:async()=>({custom:false})});
      await chrome.storage.local.set({uiLanguage:'uk'});
    },JSON.parse(fs.readFileSync(path.join(root,'catalog/voices.all.signed.json'),'utf8')));
    const extension=worker.url().replace(/background\.js$/,'');
    const cabinet=await context.newPage();
    await cabinet.route('https://ppsbot.pp.ua/call-translator-saas/account*',route=>{
      const language=new URL(route.request().url()).searchParams.get('lang');
      return route.fulfill({contentType:'text/html',body:`<!doctype html><html lang="${language}"><body>Cabinet fixture</body></html>`});
    });
    await cabinet.goto('https://ppsbot.pp.ua/call-translator-saas/account?lang=en');
    await cabinet.waitForFunction(()=>document.documentElement.lang==='en');
    const popup=await context.newPage();await popup.setViewportSize({width:440,height:1000});
    await popup.goto(extension+'popup.html');
    await popup.waitForFunction(()=>document.documentElement.lang==='en');
    assert.equal(await popup.locator('#view-settings').innerText(),'Settings');
    assert.equal(await popup.locator('#connect').innerText(),'Link account');
    await worker.evaluate(()=>chrome.storage.session.set({liveConversation:{source:'ru',target:'en',events:[
      {direction:'outgoing',original:'Настройка',text:'Включить перевод'}],partial:{}}}));
    await popup.locator('#view-conversation').click();
    await popup.locator('.original').waitFor();
    assert.equal(await popup.locator('.original').innerText(),'Настройка');
    assert.equal(await popup.locator('.translated').innerText(),'Включить перевод');
    for(const language of ['ru','uk','en']){
      await cabinet.goto('https://ppsbot.pp.ua/call-translator-saas/account?lang='+language);
      await popup.waitForFunction(language=>document.documentElement.lang===language,language);
      assert.equal(await popup.locator('#view-settings').innerText(),{ru:'Настройка',uk:'Налаштування',en:'Settings'}[language]);
      assert.equal(await popup.locator('.original').innerText(),'Настройка');
      assert.equal(await popup.locator('.translated').innerText(),'Включить перевод');
    }
    await popup.screenshot({path:'build/extension-locale-en.png',fullPage:true});
    const conversation=await context.newPage();await conversation.goto(extension+'conversation.html');
    await conversation.waitForFunction(()=>document.documentElement.lang==='en');
    assert.equal(await conversation.locator('#call-stop').innerText(),'Stop translation');
    assert.equal(await conversation.locator('.original').innerText(),'Настройка');
    const transcript=await context.newPage();await transcript.goto(extension+'transcript.html');
    await transcript.waitForFunction(()=>document.documentElement.lang==='en');
    assert.equal(await transcript.locator('h1').innerText(),'Transcripts');
    // A linked account's server preference is also used when no cabinet tab is open.
    await cabinet.close();
    await worker.evaluate(async()=>{
      globalThis.fetch=async()=>({ok:true,status:200,json:async()=>({balance_ms:300000,ui_language:'en'})});
      await chrome.storage.local.set({service:CTService.url,credential:'SYNTHETIC-DEVICE',uiLanguage:'ru'});
    });
    await popup.reload();await popup.waitForFunction(()=>document.documentElement.lang==='en');
    assert.equal(await popup.locator('#view-settings').innerText(),'Settings');
    await worker.evaluate(async envelope=>{globalThis.fetch=async()=>({ok:true,status:200,json:async()=>envelope});},
      JSON.parse(fs.readFileSync(path.join(root,'catalog/voices.all.signed.json'),'utf8')));
    await popup.locator('#view-settings').click();await popup.locator('#native-check').click();
    await popup.waitForFunction(()=>!document.getElementById('catalog-refresh').disabled);
    await popup.locator('#catalog-refresh').click();
    await popup.locator('#source-language').selectOption('ru:male');
    await popup.waitForFunction(()=>!document.getElementById('target-language').disabled);
    await popup.locator('#target-language').selectOption('en:female');
    await popup.waitForFunction(()=>!document.getElementById('target-language').disabled);
    assert((await popup.locator('#source-language option[value="ru:male"]').innerText()).includes('Russian'));
    assert((await popup.locator('#voices').innerText()).includes('MB'));
    await popup.screenshot({path:'build/extension-locale-settings-en.png',fullPage:true});
    assert.deepEqual(errors,[]);
    const report={actual_extension_loaded:true,locales:['uk','ru','en'],first_launch_before_pairing:true,
      cabinet_live_sync:true,server_preference_fallback:true,conversation_content_unchanged:true,
      transcript_ui_localized:true,voice_options_localized:true,real_accounts:false,real_audio:false};
    fs.writeFileSync(path.join(root,'build/extension-locale-report.json'),JSON.stringify(report,null,2));
    console.log(JSON.stringify(report));
  }finally{await context.close();}
}
main().catch(error=>{console.error(error.stack);process.exitCode=1;});
