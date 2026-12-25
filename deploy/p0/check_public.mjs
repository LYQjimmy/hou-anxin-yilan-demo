// Ordinary anonymous headless navigation. No copied cookies or challenge bypass.
import {createRequire} from 'node:module';
import fs from 'node:fs/promises';
import {fileURLToPath} from 'node:url';
const require = createRequire(import.meta.url);
const {chromium} = require(process.env.PLAYWRIGHT_PACKAGE || 'playwright');
const output = new URL('../../outputs/p0-sites-20261130/', import.meta.url);
const browser = await chromium.launch({channel:'msedge', headless:true, chromiumSandbox:true});
const results = [];
try {
  const context = await browser.newContext({locale:'zh-TW', timezoneId:'Asia/Taipei', viewport:{width:1440,height:1000}});
  for (const [name,url] of [
    ['render-health','https://houanxin-ai-demo.onrender.com/api/health'],
    ['existing-site','https://hou-anxin-yilan-demo.jimmy484002.chatgpt.site/']
  ]) {
    const page=await context.newPage();
    try {
      const response=await page.goto(url,{waitUntil:'domcontentloaded',timeout:90000});
      const record={name,url,status:response?.status(),title:await page.title(),contentType:response?.headers()['content-type']};
      if(record.contentType?.includes('application/json')) record.data=await response.json();
      else record.text=(await page.locator('body').innerText()).slice(0,1200);
      await page.screenshot({path:fileURLToPath(new URL(name+'.png',output)),fullPage:false});
      results.push(record);
    } catch(error) { results.push({name,url,error:String(error).slice(0,700)}); }
    await page.close();
  }
} finally {
  await browser.close();
  await fs.writeFile(new URL('public-readiness.json',output),JSON.stringify({checked_at:new Date().toISOString(),results},null,2));
  console.log(JSON.stringify(results,null,2));
}
