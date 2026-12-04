import { existsSync } from 'node:fs';
import { pathToFileURL } from 'node:url';
import { resolve, join } from 'node:path';

const [, , playwrightPath, imagesDir, ...skus] = process.argv;
const { chromium } = await import(pathToFileURL(resolve(playwrightPath)).href);

const browserCandidates = [
  'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe',
  'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe',
  'C:\\Program Files\\Microsoft\\Edge\\Application\\msedge.exe',
];
const executablePath = browserCandidates.find((p) => existsSync(p));
const launchOpts = executablePath ? { executablePath } : { channel: 'msedge' };

const browser = await chromium.launch(launchOpts);
try {
  const page = await browser.newPage({ viewport: { width: 1080, height: 1080 }, deviceScaleFactor: 1 });
  for (const sku of skus) {
    const svgUrl = pathToFileURL(join(imagesDir, `${sku}.svg`)).href;
    await page.goto(svgUrl, { waitUntil: 'load' });
    await page.screenshot({ path: join(imagesDir, `${sku}.png`), type: 'png' });
  }
  const qaPage = await browser.newPage({ viewport: { width: 1920, height: 1180 }, deviceScaleFactor: 1 });
  await qaPage.goto(pathToFileURL(join(imagesDir, 'visual_qa_sheet.html')).href, { waitUntil: 'networkidle' });
  await qaPage.screenshot({ path: join(imagesDir, 'visual_qa_sheet.png'), type: 'png', fullPage: true });
} finally {
  await browser.close();
}
console.log('RENDERED_PNG_COUNT=' + skus.length);
