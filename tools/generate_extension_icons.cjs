'use strict';
// Rasterize the code-native site logo for Chrome's PNG manifest icons.
const fs = require('node:fs'), path = require('node:path');
const {chromium} = require('../.tools/browser-qa/node_modules/playwright');
async function main() {
  const root = path.resolve(__dirname, '..'), folder = path.join(root, 'extension/icons');
  const svg = fs.readFileSync(path.join(root, 'server/static/logo.svg'), 'utf8');
  const executablePath = [process.env.PROGRAMFILES, process.env['PROGRAMFILES(X86)']].filter(Boolean)
    .map(base => path.join(base, 'Google/Chrome/Application/chrome.exe')).find(file => fs.existsSync(file));
  const browser = await chromium.launch({executablePath, headless: true, args: ['--disable-gpu']});
  try {
    fs.mkdirSync(folder, {recursive: true}); fs.writeFileSync(path.join(folder, 'logo.svg'), svg);
    const page = await browser.newPage();
    for (const size of [16, 32, 48, 128]) {
      const png = await page.evaluate(async ({svg, size}) => {
        const image = new Image(); image.src = 'data:image/svg+xml;base64,' + btoa(svg); await image.decode();
        const canvas = document.createElement('canvas'); canvas.width = canvas.height = size;
        canvas.getContext('2d').drawImage(image, 0, 0, size, size);
        return canvas.toDataURL('image/png').split(',')[1];
      }, {svg, size});
      fs.writeFileSync(path.join(folder, `icon-${size}.png`), Buffer.from(png, 'base64'));
    }
    console.log('Site logo exported to extension SVG and PNG icons: 16, 32, 48, 128.');
  } finally { await browser.close(); }
}
main().catch(error => {console.error(error.message); process.exitCode = 1;});
