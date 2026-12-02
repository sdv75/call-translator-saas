'use strict';
// Only temporary fixture credentials arrive over stdin; never real browser profiles.
const fs = require('node:fs'), path = require('node:path'), assert = require('node:assert/strict');
const {chromium} = require('../.tools/browser-qa/node_modules/playwright');

async function main(fixture) {
  const executablePath = [process.env.PROGRAMFILES, process.env['PROGRAMFILES(X86)']].filter(Boolean)
    .map(folder => path.join(folder, 'Google/Chrome/Application/chrome.exe')).find(file => fs.existsSync(file));
  assert(executablePath, 'Chrome is required');
  const browser = await chromium.launch({executablePath, headless: true, args: ['--disable-gpu']});
  const errors = [];
  try {
    const context = await browser.newContext({viewport: {width: 1440, height: 1000}});
    const page = await context.newPage(); page.on('pageerror', error => errors.push(error.message));
    const noOverflow = async () => assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), 'Horizontal page overflow');
    const screenshot = async file => {
      await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
      await page.screenshot({path: file, fullPage: true, animations: 'disabled'});
    };
    const copy = async () => page.locator('#site-messages').evaluate(node => JSON.parse(node.content.textContent));
    const waitPage = (id, number) => page.waitForFunction(({id, number}) => {
      const t = JSON.parse(document.getElementById('site-messages').content.textContent);
      return document.getElementById(id + '-page').textContent.startsWith(t.page_label.split('{page}')[0] + number);
    }, {id, number});
    await page.goto(fixture.base + '/');
    assert.equal(await page.locator('html').getAttribute('lang'), 'uk');
    for (const language of ['uk', 'ru', 'en']) {
      for (const width of [1440, 390, 320]) {
        await page.setViewportSize({width, height: 1000});
        for (const route of ['/', '/install', '/pricing', '/account', '/support', '/privacy', '/terms']) {
          await page.goto(fixture.base + route + '?lang=' + language);
          await noOverflow(); assert.equal(await page.locator('h1').count(), 1);
          assert.equal(await page.locator('html').getAttribute('lang'), language);
          assert.equal(await page.locator('main').innerText().then(text => text.includes('{{')), false);
          const t = await copy();
          assert(await page.locator('.site-header').getByText(t.pricing, {exact: true}).isVisible());
          if (route === '/') {
            assert.equal(await page.locator('h1>span').count(), 3);
            assert.equal(await page.locator('h1>span').allTextContents().then(items=>items.join('|')), [t.hero_voice,t.hero_two_way,t.hero_online].join('|'));
            assert.equal(await page.locator('.value-strip>div').last().locator('strong').innerText(), t.confidential);
            assert(await page.locator('#language-count').innerText().then(text => text.includes('29')));
            assert.equal(await page.locator('.quick-steps li').count(), 4);
            if (width !== 320) await screenshot(`build/redesign-home-${language}-${width}.png`);
          }
          if (route === '/install') {
            await page.locator('.install-guide details').nth(1).locator('summary').click();
            assert(await page.getByText(t.install_2c, {exact: true}).isVisible());
            if (width === 1440) await screenshot(`build/redesign-install-${language}.png`);
          }
          if (route === '/pricing') {
            assert.equal(await page.locator('.paid-plan button:disabled').count(), 3);
            assert.deepEqual(await page.locator('.package-price').allTextContents(), ['$9', '$29', '$69']);
            const before = page.url();
            await page.locator('.paid-plan button').first().dispatchEvent('click');
            assert.equal(page.url(), before);
            if (width === 1440) await screenshot(`build/redesign-pricing-${language}.png`);
          }
          if (route === '/account') await page.locator('#signed-out').waitFor({state: 'visible'});
        }
      }
    }
    // Language switches retain the route; the cookie retains the choice after OAuth/reload.
    await page.goto(fixture.base + '/pricing?lang=uk');
    await page.locator('.language-switcher a[lang="ru"]').click();
    assert(new URL(page.url()).pathname.endsWith('/pricing'));
    await page.goto(fixture.base + '/install');
    assert.equal(await page.locator('html').getAttribute('lang'), 'ru');

    await context.addCookies([{name: 'ct_session', value: fixture.customer, url: fixture.base}]);
    for (const language of ['uk', 'ru', 'en']) {
      await page.goto(fixture.base + '/account?lang=' + language);
      await page.locator('#signed-in').waitFor({state: 'visible'});
      assert(await page.locator('#panel-connection').isVisible());
      assert(await page.locator('#panel-calls').isHidden()); assert(await page.locator('#panel-topups').isHidden());
      assert.equal(await page.getByRole('tab').first().getAttribute('id'), 'tab-connection');
      await page.locator('#tab-calls').click(); await page.locator('#calls tr').first().waitFor();
      assert.equal(await page.locator('#calls tr').count(), 10);
      assert(await page.locator('#panel-connection').isHidden());
      await page.locator('#calls-next').click(); await waitPage('calls', 2);
      await page.locator('#tab-topups').click(); await page.locator('#topups tr').first().waitFor();
      assert(await page.locator('#panel-calls').isHidden());
      await page.locator('#tab-calls').click(); await waitPage('calls', 2);
      const t = await copy(); assert(await page.locator('#calls-page').innerText().then(text => text.includes(t.page_label.split('{page}')[0])));
    }
    await page.goto(fixture.base + '/account?lang=uk');
    await page.locator('#signed-in').waitFor({state: 'visible'});
    await page.locator('#tab-connection').focus(); await page.keyboard.press('ArrowRight');
    assert.equal(await page.locator('#tab-calls').getAttribute('aria-selected'), 'true');
    await page.keyboard.press('Home'); assert(await page.locator('#panel-connection').isVisible());
    await page.locator('#pair-device').click(); await page.locator('#pair-code').waitFor({state: 'visible'});
    await page.reload(); await page.locator('#signed-in').waitFor({state: 'visible'});
    await screenshot('build/redesign-account-connection.png');
    assert(await page.locator('#owner-link').isHidden());
    assert.equal((await page.request.get(fixture.base + '/api/owner/users')).status(), 403);
    await page.locator('#tab-calls').click(); await page.locator('#calls tr').first().waitFor();
    const first = await page.locator('#calls').innerText();
    await page.route('**/api/calls?page=2', route => route.fulfill({status: 503, body: '{}'}), {times: 1});
    await page.locator('#calls-next').click(); await page.locator('#calls-retry').waitFor({state: 'visible'});
    assert.equal(await page.locator('#calls').innerText(), first);
    await page.locator('#calls-retry').click(); await waitPage('calls', 2);
    await page.locator('#calls-next').click(); await waitPage('calls', 3);
    assert.equal(await page.locator('#calls tr').count(), 3); assert(await page.locator('#calls-next').isDisabled());
    await screenshot('build/redesign-account-calls.png');
    await page.locator('#tab-topups').click(); await page.locator('#topups-next').click(); await waitPage('topups', 2);
    assert.equal(await page.locator('#topups tr').count(), 3);
    for (const width of [390, 320]) { await page.setViewportSize({width, height: 900}); await noOverflow(); }

    await context.clearCookies(); await context.addCookies([{name: 'ct_session', value: fixture.owner, url: fixture.base}]);
    await page.setViewportSize({width: 1440, height: 1000});
    await page.goto(fixture.base + '/account?lang=en');
    await page.locator('#owner-link').waitFor({state: 'visible'}); await page.locator('#owner-link').click();
    await page.locator('#owner-users tr').first().waitFor(); assert.equal(await page.locator('#owner-clients').innerText(), '14');
    assert.equal(await page.locator('#owner-users tr').count(), 10);
    await page.locator('#owner-users-next').click(); await waitPage('owner-users', 2);
    assert.equal(await page.locator('#owner-users tr').count(), 4);
    await screenshot('build/redesign-owner-users.png');
    await page.locator('#owner-users tr').filter({hasText: 'customer@example.com'}).getByRole('button').click();
    await page.locator('#user-calls tr').first().waitFor();
    assert.equal(await page.locator('#owner-user-title').innerText(), 'customer@example.com');
    assert.equal(await page.locator('#user-calls-count').innerText(), '23');
    assert.equal(await page.locator('#user-calls tr').count(), 10);
    await page.locator('#user-calls-next').click(); await waitPage('user-calls', 2);
    await page.locator('#user-topups-next').click(); await waitPage('user-topups', 2);
    assert.equal(await page.locator('#user-topups tr').count(), 3);
    await screenshot('build/redesign-owner-user-detail.png');
    for (const width of [390, 320]) { await page.setViewportSize({width, height: 900}); await noOverflow(); }
    await page.locator('#owner-user-back').click();
    await page.locator('#owner-users tr').filter({hasText: 'other@example.com'}).getByRole('button').click();
    await page.locator('#user-calls tr').first().waitFor();
    assert.equal(await page.locator('#user-calls-count').innerText(), '1');
    assert.equal(await page.locator('#user-calls tr').count(), 1);
    assert(await page.locator('#user-calls-next').isDisabled());
    // A delayed response for the first selected user must not overwrite the next one.
    await page.locator('#owner-user-back').click();
    let release;
    const gate = new Promise(resolve => release = resolve);
    await page.route(/\/api\/owner\/users\/[^/]+$/, async route => {
      const response = await route.fetch();
      if ((await response.json()).email === 'customer@example.com') await gate;
      await route.fulfill({response});
    });
    await page.locator('#owner-users tr').filter({hasText: 'customer@example.com'}).getByRole('button').click();
    await page.locator('#owner-user-back').click();
    await page.locator('#owner-users tr').filter({hasText: 'other@example.com'}).getByRole('button').click();
    await page.locator('#user-calls tr').first().waitFor(); release();
    assert.equal(await page.locator('#owner-user-title').innerText(), 'other@example.com');
    await page.locator('#logout').click(); await page.locator('#signed-out').waitFor({state: 'visible'});
    assert.equal(await page.locator('html').getAttribute('lang'), 'en');
    assert.deepEqual(errors, []);
    const report = {chrome: true, locales: ['uk', 'ru', 'en'], default_locale: 'uk',
      widths: [1440, 390, 320], pages_per_locale: 7, languages: 29, tabs: true,
      user_list_and_details: true, stale_user_response_ignored: true, pagination: true,
      retry_after_error: true, pairing: true, logout: true, fixture_database_only: true,
      real_google_login: false, deployed: false};
    fs.writeFileSync('build/redesign-browser-report.json', JSON.stringify(report, null, 2));
    console.log(JSON.stringify(report));
  } finally { await browser.close(); }
}
let input = '';
process.stdin.on('data', data => input += data);
process.stdin.on('end', () => main(JSON.parse(input)).catch(error => {console.error(error.stack); process.exitCode = 1;}));
