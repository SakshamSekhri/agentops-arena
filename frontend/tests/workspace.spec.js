import { test, expect } from '@playwright/test';
import fs from 'node:fs';
import path from 'node:path';

const env = fs.readFileSync(path.resolve('../.env'), 'utf8');
const token = env.match(/^ARENA_ACCESS_TOKEN=(.+)$/m)?.[1]?.trim();

test.beforeEach(async ({page}) => {
  await page.addInitScript(value => sessionStorage.setItem('arena_token', value), token);
});

test('dashboard shows real measured results, navigation, and a responsive layout', async ({page}) => {
  const errors=[]; page.on('pageerror',error=>errors.push(error.message));
  await page.goto('/');
  await expect(page.getByRole('heading',{name:'Every action. Accounted for.'})).toBeVisible();
  await expect(page.getByText('Backend connected')).toBeVisible();
  await expect(page.getByRole('heading',{name:'Recent executions'})).toBeVisible();
  await expect(page.locator('tbody tr').first()).toBeVisible();
  await page.screenshot({path:'../artifacts/dashboard-desktop.png',fullPage:true});
  await page.getByRole('link',{name:'Benchmarks',exact:true}).click();
  await expect(page.getByRole('heading',{name:'Benchmarks',exact:true})).toBeVisible();
  await expect(page.getByRole('button',{name:'Run benchmark',exact:true})).toBeEnabled({timeout:20000});
  await page.screenshot({path:'../artifacts/benchmarks-desktop.png',fullPage:true});
  await page.setViewportSize({width:390,height:844});
  await page.goto('/');
  await expect(page.getByRole('heading',{name:'Every action. Accounted for.'})).toBeVisible();
  await expect.poll(()=>page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await page.screenshot({path:'../artifacts/dashboard-mobile.png',fullPage:true});
  expect(errors).toEqual([]);
});

test('real saved execution exposes tool arguments, evaluation and JSON export', async ({page}) => {
  await page.goto('/executions');
  await expect(page.locator('tbody tr').first()).toBeVisible();
  const rows=page.locator('tbody tr');
  const count=await rows.count();
  let selected=false;
  for(let i=0;i<count;i++) {
    if((await rows.nth(i).innerText()).toLowerCase().includes('passed')) {await rows.nth(i).getByRole('link').first().click();selected=true;break;}
  }
  expect(selected).toBe(true);
  await expect(page.getByRole('heading',{name:'Every action, in order'})).toBeVisible();
  await page.locator('.trace-action summary').first().click();
  await expect(page.getByRole('heading',{name:'ARGUMENTS',exact:true}).first()).toBeVisible();
  await page.screenshot({path:'../artifacts/trace-desktop.png',fullPage:true});
  await page.getByRole('button',{name:'Evaluation & reliability'}).click();
  await expect(page.getByRole('heading',{name:'The saved state determines the result'})).toBeVisible();
  await expect(page.locator('.check-item').first()).toContainText('PASS');
  await page.screenshot({path:'../artifacts/evaluation-desktop.png',fullPage:true});
  const downloaded=page.waitForEvent('download');
  await page.getByRole('button',{name:'Export JSON'}).click();
  const file=await downloaded;
  const record=JSON.parse(fs.readFileSync(await file.path(),'utf8'));
  expect(record.success).toBe(true);
  expect(JSON.stringify(record)).not.toContain('GROQ_API_KEY');
});

test('settings and reports controls communicate with the backend', async ({page}) => {
  await page.goto('/settings');
  await expect(page.getByText('models discovered').first()).toBeVisible({timeout:20000});
  await expect(page.getByText('Temporary server files are in use.')).toBeVisible();
  await page.getByRole('link',{name:'Reports',exact:true}).click();
  await expect(page.getByRole('heading',{name:'Reports',exact:true})).toBeVisible();
  const downloaded=page.waitForEvent('download');
  await page.getByRole('button',{name:'Export CSV'}).click();
  const file=await downloaded;
  const text=fs.readFileSync(await file.path(),'utf8');
  expect(text).toContain('reliability');
  await page.getByRole('searchbox').fill('definitely-no-matching-execution');
  await expect(page.getByRole('heading',{name:'No matching executions'})).toBeVisible();
});

test('a measured run response remains inspectable when temporary server history disappears', async ({page,request}) => {
  const response=await request.get('http://127.0.0.1:8000/api/benchmarks',{headers:{Authorization:`Bearer ${token}`}});
  const saved=(await response.json()).find(run=>run.success);
  expect(saved).toBeTruthy();
  await page.route('**/api/benchmarks/run', async route=>{
    const body=route.request().postDataJSON();
    expect(body.provider).toBe('groq');
    expect(body.task_id).toBe('refund-escalation');
    await route.fulfill({status:201,json:saved});
  });
  await page.route('**/api/benchmarks',route=>route.fulfill({json:[]}));
  await page.goto('/benchmarks');
  await expect(page.getByRole('button',{name:'Run benchmark',exact:true})).toBeEnabled({timeout:20000});
  await page.getByRole('button',{name:'Run benchmark',exact:true}).click();
  await expect(page).toHaveURL(new RegExp(`/executions/${saved.id}`));
  await expect(page.getByRole('heading',{name:'Every action, in order'})).toBeVisible();
  await expect(page.locator('.trace-action').first()).toBeVisible();
});
