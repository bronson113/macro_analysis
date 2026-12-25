import {test,expect} from '@playwright/test'

test('overview, chart controls, theme and keyboard navigation', async ({page})=>{
  const errors=[]
  page.on('pageerror',error=>errors.push(error.message))
  await page.goto('/')
  await expect(page.locator('.quote')).toHaveCount(4)
  await expect(page.locator('.chart-svg')).toBeVisible()
  await page.getByRole('button',{name:'3M',exact:true}).click()
  await page.getByRole('slider').press('ArrowLeft')
  await expect(page.locator('.chart-tooltip')).toBeVisible()
  await page.getByLabel('Expand chart').click()
  await page.getByRole('dialog').getByText('10Y',{exact:true}).click()
  await expect(page.getByText('Weekly averages')).toBeVisible()
  await page.keyboard.press('Escape')
  await page.getByLabel('Macro guide').click()
  await expect(page.getByRole('dialog')).toContainText('Defiant Gatekeeper')
  await page.keyboard.press('Escape')
  await page.getByLabel('Switch to dark mode').click()
  await page.reload()
  await expect(page.getByLabel('Switch to light mode')).toBeVisible()
  await page.locator('.quote').first().click()
  await page.getByLabel('Comparison series').selectOption('vix')
  await page.getByLabel('Swap series').click()
  await expect(page.getByLabel('Main series')).toHaveValue('vix')
  expect(errors).toEqual([])
})

test('archives, briefing and quality filters',async ({page})=>{
  await page.goto('/')
  await page.getByRole('link',{name:'Daily report',exact:true}).click()
  const first = await page.getByLabel('Report date').inputValue()
  await page.getByLabel('Older report').click()
  await expect(page.getByLabel('Report date')).not.toHaveValue(first)
  await expect(page.locator('article.prose')).toContainText(/Macro/i)
  await page.getByText('Weekly digests',{exact:true}).click()
  await expect(page.locator('article.prose')).toContainText('Weekly')
  await page.getByText('AI analysis',{exact:true}).click()
  await expect(page.locator('article.prose')).toContainText(/policy/i)
  await page.getByRole('link',{name:'Data quality',exact:true}).click()
  await page.getByLabel('Search sources').fill('iorb')
  await expect(page.getByRole('table',{name:'Source health'})).toContainText(/IORB/i)
})

test('mobile navigation, research and narrow report tables',async ({page})=>{
  await page.setViewportSize({width:360,height:810})
  await page.goto('/')
  await expect(page.locator('.briefing')).toBeVisible()
  for(const pageName of ['Research','Data quality','Markets','Reports','Overview']) {
    await page.getByLabel('Menu',{exact:true}).click()
    await page.getByRole('navigation',{name:'Main'}).getByText(pageName,{exact:true}).click()
    if(pageName==='Research'){
      await page.getByRole('tab',{name:'Sectors'}).click()
      await page.getByRole('tab',{name:'Companies'}).click()
      await page.getByLabel('Ticker, name or group').fill('NVDA')
    }
    if(pageName==='Reports') await expect(page.locator('article.prose')).toBeVisible()
    await expect(page.locator('main .panel:visible').first()).toBeVisible()
    expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(360)
  }
})

test('historical replay deep link and review switch work without the current snapshot',async ({page})=>{
  await page.route('**/data.json',route=>route.fulfill({status:503}))
  await page.goto('/#research/replay')
  const replay = page.getByRole('tab',{name:'Replay'})
  await expect(replay).toHaveAttribute('aria-selected','true')
  const article = page.getByRole('article')
  await expect(article).toContainText('XLE')
  await page.setViewportSize({width:360,height:810})
  const picker = page.getByLabel('Historical review')
  await picker.selectOption({label:'Event review'})
  await expect(article).toContainText('Oracle')
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(360)
  await picker.selectOption({label:'Portfolio replay'})
  await expect(article).toContainText('Situation 0')
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(360)
  await replay.press('ArrowLeft')
  await expect(page.getByRole('tab',{name:'Companies'})).toBeFocused()
  await page.keyboard.press('ArrowRight')
  await expect(replay).toBeFocused()
  await expect(article).toContainText('XLE')
})

test('snapshot retry, stale editorial and failed refresh',async ({page})=>{
  let calls=0
  await page.route('**/data.json',route=>++calls===2?route.continue():route.fulfill({status:503}))
  await page.route('**/llm_analysis.md',route=>route.fulfill({body:'# Analysis 2001-01-01\n## Highlights\n- **Old** unrelated'}))
  await page.goto('/')
  await page.getByRole('button',{name:'Retry'}).click()
  await expect(page.locator('.briefing')).toContainText('AI update pending')
  await expect(page.locator('.briefing')).not.toContainText('unrelated')
  await page.getByLabel('Refresh data').click()
  await expect(page.getByRole('alert')).toContainText('previous copy')
  await expect(page.locator('.quotes')).toBeVisible()
})

test('weekly headlines stay compact and distinct summaries remain visible',async ({page})=>{
  await page.route('**/digests/weekly_digest_*.md',route=>route.fulfill({
    body:'# Weekly digest\n\n- **2026-12-24** — *[Policy]* **Fed meeting - Reuters**\n  > Fed meeting&nbsp;&nbsp;Reuters\n- **2026-12-24** — *[Prices]* **Inflation update**\n  > A short summary.',
  }))
  await page.goto('/#reports/weekly')
  const quote = page.locator('article.prose li blockquote')
  await expect(quote).toHaveCount(1)
  await expect(quote).toHaveText('A short summary.')
  for (const width of [1366,360]) {
    await page.setViewportSize({width,height:810})
    expect((await quote.boundingBox()).height).toBeLessThan(30)
  }
})

test('AI financing evidence stays dated and expires even in an open tab',async ({page})=>{
  await page.clock.install({time:new Date('2027-01-08T23:59:00Z')})
  await page.route('**/data.json',async route=>{
    const response = await route.fetch()
    const data = await response.json()
    const date = '2027-01-08'
    data.metadata = {date,generated_at:date+'T20:00:00Z'}
    data.source_health = []
    for (const [key,value] of Object.entries({high_yield_oas:3.55,treasury_10y:5.02,breakeven_5y:2.18})) {
      data.macro_quantitative[key] = {value,date:'2027-01-07'}
      data.source_health.push({fetch_key:key,status:key==='treasury_10y'?'ERROR':'CURRENT',
        is_stale:false,observation_time:'2027-01-07',fetch_time:date+'T19:59:00Z'})
    }
    data.recent_news_events=[{title:'Project debt update',published_at:date+'T11:00:00Z',
      link:'https://example.com/issuer',category:'AI infrastructure financing'}]
    await route.fulfill({response,json:data})
  })
  await page.goto('/')
  const watch=page.locator('.ai-watch')
  await expect(watch).toContainText('355 bp')
  await expect(watch).toContainText('−10 bp')
  await expect(watch).toContainText('Check source')
  await expect(watch).not.toContainText('5.02%')
  await watch.locator('summary').press('Enter')
  await expect(watch.getByText(/Narrower spreads/)).toBeVisible()
  await expect(watch.getByRole('link',{name:/Micron/})).toHaveAttribute('href',/Prepared-Remarks.pdf/)
  await expect(watch.getByText('Project debt update')).toBeVisible()
  await page.setViewportSize({width:360,height:810})
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(360)
  await page.clock.fastForward(61000)
  await expect(watch).toHaveCount(0)
  await expect(page.getByRole('heading',{name:'Macro regime'})).toBeVisible()
})
