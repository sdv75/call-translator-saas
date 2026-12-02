'use strict';
// Real public website checks, using a new browser context without customer accounts.
const fs = require('node:fs'), path = require('node:path'), assert = require('node:assert/strict');
const {chromium} = require('../.tools/browser-qa/node_modules/playwright');
const base = 'https://ppsbot.pp.ua/call-translator-saas';
async function main() {
  const executablePath = [process.env.PROGRAMFILES, process.env['PROGRAMFILES(X86)']].filter(Boolean)
    .map(root => path.join(root, 'Google/Chrome/Application/chrome.exe')).find(file => fs.existsSync(file));
  const browser = await chromium.launch({executablePath, headless: true, args: ['--disable-gpu']});
  const errors = [];
  try {
    const page = await browser.newPage({viewport: {width: 1440, height: 1000}});
    page.on('pageerror', error => errors.push(error.message));
    await page.goto(base+'/'); assert.equal(await page.locator('html').getAttribute('lang'), 'uk');
    assert((await page.locator('body').innerText()).includes('Встановлення'));
    for (const language of ['uk','ru','en']) {
      await page.goto(base+'/privacy?lang='+language);
      const copy=await page.locator('body').innerText();
      assert(!/Deepgram|Groq/.test(copy));
      assert(copy.includes('Speech-to-text API') && copy.includes('LLM'));
    }
    for (const language of ['uk', 'ru', 'en']) {
      for (const width of [1440, 390]) {
        await page.setViewportSize({width, height: 1000});
        await page.goto(base+'/?lang='+language);
        assert.equal(await page.locator('h1>span').count(), 3);
        assert(await page.locator('#language-count').innerText().then(text => text.includes('29')));
        assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
        const t = await page.locator('#site-messages').evaluate(node => JSON.parse(node.content.textContent));
        assert.equal(await page.locator('.value-strip>div').last().locator('strong').innerText(), t.confidential);
        await page.goto(base+'/pricing?lang='+language);
        assert.deepEqual(await page.locator('.package-price').allTextContents(), ['$9', '$29', '$69']);
        assert.equal(await page.locator('.paid-plan button:disabled').count(), 3);
        assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
      }
    }
    await page.goto(base+'/account?lang=uk');
    await page.locator('#signed-out').waitFor({state:'visible'});
    assert(await page.locator('#signed-in').isHidden());
    assert.equal((await page.request.get(base+'/api/owner/users')).status(), 401);
    assert.equal((await page.request.get(base+'/download/setup')).status(), 401);
    const logo = await page.request.get(base+'/assets/logo.svg');
    assert((await logo.body()).equals(fs.readFileSync('server/static/logo.svg')));
    assert.deepEqual(errors, []);
    await page.setViewportSize({width:1440,height:1000});
    await page.goto(base+'/?lang=uk'); await page.screenshot({path:'build/published-home.png',fullPage:true});
    await page.goto(base+'/pricing?lang=uk'); await page.screenshot({path:'build/published-pricing.png',fullPage:true});
    const report = {published_site:true,locales:['uk','ru','en'],default_uk:true,
      stacked_heading:true,privacy_block_right:true,ready_languages:29,inactive_packages:true,
      anonymous_owner_and_installer_blocked:true,live_google_login:false,live_meet_call:false};
    fs.writeFileSync('build/published-design-report.json',JSON.stringify(report,null,2));
    console.log(JSON.stringify(report));
  } finally {await browser.close();}
}
main().catch(error=>{console.error(error.message);process.exitCode=1;});
