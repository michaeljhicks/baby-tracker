"""Checks for the History sheet: the past 24 hours (feeds, diapers, medicine, sleep),
yesterday's sleep, and the baby's weight.

Uses a fake database, so nothing real is read or written.
Run: python3 tests/sleep_days_and_weight_check.py $(pwd)/index.html [folder for screenshots]
Needs: pip install playwright, and Chrome at /usr/bin/google-chrome
"""
import asyncio, json, sys
from playwright.async_api import async_playwright

STUB = r"""
window.__writes = [];
const R=(id,type,start,x)=>Object.assign({id,family_id:'fam',baby_id:'baby1',type,start_time:start,end_time:null,recorded_by:'Alison'},x||{});
const S=(id,start,end)=>R(id,'Sleep',start,{end_time:end||null});
window.__rows = __ROWS__;
window.__babies = __BABIES__;
window.__weightColumns = __COLUMNS__;
function Q(table){ this.t=table; this.op='select'; this.f={}; }
Q.prototype.select=function(){return this}; Q.prototype.order=function(){return this}; Q.prototype.limit=function(){return this};
Q.prototype.eq=function(k,v){this.f[k]=v; return this};
Q.prototype.upsert=function(p){this.op='upsert'; this.p=p; return this};
Q.prototype.update=function(p){this.op='update'; this.p=p; return this};
Q.prototype.delete=function(){this.op='delete'; return this};
Q.prototype.maybeSingle=function(){return this};
Q.prototype.then=function(res){
  let data=null, error=null;
  if(this.t==='family_members') data={family_id:'fam',user_id:'u1',display_name:'Tester',role:'parent'};
  else if(this.t==='babies'){
    if(this.op==='select') data=window.__babies.map(b=>({...b}));
    else { window.__writes.push({op:this.op,t:'babies',p:this.p,id:this.f.id});
      if('weight_lb' in this.p && !window.__weightColumns) error={code:'PGRST204',message:"Could not find the 'weight_lb' column of 'babies' in the schema cache"};
      else { const b=window.__babies.find(b=>b.id===this.f.id); if(b) Object.assign(b,this.p); data=b?[{id:b.id}]:[]; } }
  }
  else if(this.t==='events'){
    if(this.op==='select') data=window.__rows.filter(r=>!this.f.baby_id||r.baby_id===this.f.baby_id).sort((a,b)=>new Date(b.start_time)-new Date(a.start_time));
    else { window.__writes.push({op:this.op,t:'events',p:this.p,id:this.f.id});
      if(this.op==='upsert') window.__rows.push({...this.p});
      if(this.op==='update') Object.assign(window.__rows.find(r=>r.id===this.f.id)||{}, this.p);
      if(this.op==='delete') window.__rows=window.__rows.filter(r=>r.id!==this.f.id); }
  }
  res({data,error});
};
window.supabase={createClient:()=>({from:t=>new Q(t), rpc:async()=>({data:null,error:null}),
  auth:{getSession:async()=>({data:{session:{user:{id:'u1'}}}}), signInAnonymously:async()=>({data:{session:{user:{id:'u1'}}}})},
  channel:()=>({on(){return this},subscribe(){return this}}), removeChannel:async()=>{}})};
"""

# Two days of sleep, Denver time (UTC-7). Now is Fri Dec 25, 4:16 PM.
#   Dec 24: the first sleep started Dec 23 at 10:00 PM, the last one ran past midnight
#           to 2:00 AM, and one entry (6:00-7:00 PM) sits inside another. By hand:
#           3h00 + 3h30 + 2h30 + 2h30 + 2h50 + 1h52 + 2h26 = 18h 38m asleep, 5h 22m awake.
#   Past 24 hours (Dec 24 4:17 PM through Dec 25 4:16 PM): 44m (the end of a nap that
#           began 2:10 PM) + 1h52 + 4h26 + 3h35 + 2h00 + 2h11 + 2h03 + 26m (still asleep
#           since 3:50 PM) = 17h 17m asleep, 6h 43m awake.
#   One sleep is dated tonight at 11:00 PM (in the future) and must not count.
#   Feeds, diapers and medicine: the past 24 hours start at 4:17 PM by the clock, so the
#   bottle logged at 4:16:30 PM yesterday and the 3:00 PM diaper are out, and the 4:17 PM
#   bottle, the 11:00 PM diaper and the 3:00 AM medicine (all before the old 6 AM reset) are in.
TWO_DAYS = r"""[
  S('y1','2026-12-24T05:00:00Z','2026-12-24T10:00:00Z'),
  S('y2','2026-12-24T10:30:00Z','2026-12-24T14:00:00Z'),
  S('y3','2026-12-24T14:40:00Z','2026-12-24T17:10:00Z'),
  S('y4','2026-12-24T18:00:00Z','2026-12-24T20:30:00Z'),
  S('y5','2026-12-24T21:10:00Z','2026-12-25T00:00:00Z'),
  S('y6','2026-12-25T00:38:20Z','2026-12-25T02:30:45Z'),
  S('y6b','2026-12-25T01:00:00Z','2026-12-25T02:00:00Z'),
  S('y7','2026-12-25T04:34:00Z','2026-12-25T09:00:00Z'),
  S('t1','2026-12-25T09:40:00Z','2026-12-25T13:15:00Z'),
  S('t2','2026-12-25T14:00:00Z','2026-12-25T16:00:00Z'),
  S('t3','2026-12-25T18:17:00Z','2026-12-25T20:28:00Z'),
  R('f1','Feed','2026-12-25T20:30:00Z',{feed_kind:'Breast',meal_size:'Medium'}),
  S('t4','2026-12-25T20:40:00Z','2026-12-25T22:43:00Z'),
  R('d1','Diaper','2026-12-25T22:39:00Z',{details:'Both',recorded_by:'Michael'}),
  S('t5','2026-12-25T22:50:40Z'),
  S('x1','2026-12-26T06:00:00Z','2026-12-26T08:00:00Z'),
  R('d0','Diaper','2026-12-24T22:00:00Z',{details:'Dirty'}),
  R('f0','Feed','2026-12-24T23:16:30Z',{amount:3,unit:'oz',feed_kind:'Liquid'}),
  R('f2','Feed','2026-12-24T23:17:00Z',{amount:2.5,unit:'oz',feed_kind:'Liquid'}),
  R('d2','Diaper','2026-12-25T06:00:00Z',{details:'Wet'}),
  R('m1','Medicine','2026-12-25T10:00:00Z',{medicine:'Vitamin D',amount:1,unit:'mL'}),
]"""
NO_SLEEP = r"""[ R('f1','Feed','2026-12-25T05:00:00Z',{amount:2,unit:'oz',feed_kind:'Liquid'}) ]"""

BABY = "{id:'baby1',name:'Clark',nap_start_hour:6,nap_end_hour:18,wake_target_minutes:120,date_of_birth:'2026-12-01',active:true,family_id:'fam'}"
ONE_BABY = f"[{BABY}]"
TWO_BABIES = f"[{BABY},{{id:'baby2',name:'Malcolm',nap_start_hour:6,nap_end_hour:18,date_of_birth:'2025-04-02',active:true,family_id:'fam',weight_lb:24,weight_oz:3,weighed_on:'2025-11-30'}}]"

failed = []
def check(name, got, want):
    ok = got == want
    if not ok:
        failed.append(name)
    print(("PASS  " if ok else "FAIL  ") + name + ("" if ok else f"\n   got:  {got!r}\n   want: {want!r}"))

async def open_page(browser, path, rows, now, babies=ONE_BABY, columns=True, size=(375, 667)):
    ctx = await browser.new_context(timezone_id='America/Denver', viewport={'width': size[0], 'height': size[1]})
    page = await ctx.new_page()
    await page.clock.install(time=now)
    stub = STUB.replace('__ROWS__', rows).replace('__BABIES__', babies).replace('__COLUMNS__', 'true' if columns else 'false')
    await page.route('**/supabase.js', lambda r: r.fulfill(body=stub, content_type='application/javascript'))
    await page.route('https://api.open-meteo.com/**', lambda r: r.abort())  # keep the test offline
    page.errs = []
    page.on('pageerror', lambda e: page.errs.append(str(e)))
    await page.goto('file://' + path)
    await page.wait_for_function("document.getElementById('personChip').textContent==='Tester'")
    await page.wait_for_selector('#timeline .tl-row')
    return page

async def sleep_blocks(page):
    """The two sleep blocks, each as [heading, total sleep, total awake, legend, bar widths in % of the bar].
    The first one's heading is the heading of the Past 24 hours card it sits in."""
    return await page.evaluate("""[...document.querySelectorAll('#sleepLast24 .sleep-day, #sleepYesterday .sleep-day')].map(b => {
      const bar = b.querySelector('.sleep-bar').getBoundingClientRect().width;
      return [(b.querySelector('.sleep-day-head') || b.closest('.today-card').querySelector('.card-head')).innerText.replace(/\\n/g, ' | '),
        ...[...b.querySelectorAll('.sleep-day-totals div')].map(d => d.innerText.replace(/\\n/g, ' ')),
        b.querySelector('.sleep-day-legend').innerText.replace(/\\s*\\n\\s*/g, ' | '),
        [...b.querySelectorAll('.sleep-bar i')].map(i => i.className + ' ' + Math.round(i.getBoundingClientRect().width / bar * 100))];
    })""")

async def run(path, shots):
    async with async_playwright() as pw:
        b = await pw.chromium.launch(executable_path='/usr/bin/google-chrome', args=['--no-sandbox'])

        # ---- 1. sleep totals, Fri Dec 25 at 4:16 PM Denver, on a small iPhone screen
        page = await open_page(b, path, TWO_DAYS, '2026-12-25T23:16:00Z')
        t = lambda i: page.inner_text('#' + i)
        await page.click('#historyLink'); await page.wait_for_timeout(150)
        check('sleep: the past 24 hours, then yesterday', await sleep_blocks(page), [
            ['PAST 24 HOURS | Since 4:17 PM yesterday', 'Total sleep 17h 17m', 'Total awake 6h 43m',
             'Asleep: 72.0% | Awake: 28.0%', ['asleep 72', 'awake 28']],
            ['YESTERDAY | Thu, Dec 24 · 12:00 AM–11:59 PM', 'Total sleep 18h 38m', 'Total awake 5h 22m',
             'Asleep: 77.6% | Awake: 22.4%', ['asleep 77', 'awake 22']]])
        counts = lambda: page.evaluate("[...document.querySelectorAll('#historyModal .panel-stat')].map(r => r.innerText.replace(/\\s*\\n\\s*/g, ' = '))")
        check('counts: feeds, diapers and medicine cover the same 24 hours', await counts(),
              ['FEEDS = 2 Feeds: 1 Breast milk | 2.5 oz', 'DIAPERS = 1 wet · 0 dirty · 1 both', 'MEDICINE = 1 dose'])
        check('counts: they sit in the same card as the 24-hour sleep', await page.evaluate("[sleepLast24.closest('.today-card') === feedTodaySummary.closest('.today-card'), sleepYesterday.contains(feedTodaySummary)]"), [True, False])
        check('sleep: the list still follows', (await page.locator('#historyList .history-row').all_inner_texts())[1].replace('\n', ' | '),
              'Sleep | Started 3:50 PM · sleeping | Today | 3:50 PM')
        if shots: await page.screenshot(path=f'{shots}/history-top.png')
        # an hour later, still asleep: the 24 hours slide along (the 44m drops out, the
        # open sleep gains 60m), yesterday does not move
        await page.clock.fast_forward('01:00:00'); await page.wait_for_timeout(100)
        blocks = await sleep_blocks(page)
        check('sleep: the 24 hours slide along while the sheet is open', blocks[0][:4],
              ['PAST 24 HOURS | Since 5:17 PM yesterday', 'Total sleep 17h 33m', 'Total awake 6h 27m', 'Asleep: 73.1% | Awake: 26.9%'])
        check('counts: the 4:17 PM bottle has dropped out an hour later', await counts(),
              ['FEEDS = 1 Feed: 1 Breast milk', 'DIAPERS = 1 wet · 0 dirty · 1 both', 'MEDICINE = 1 dose'])
        check('sleep: yesterday stays put', blocks[1][1:4], ['Total sleep 18h 38m', 'Total awake 5h 22m', 'Asleep: 77.6% | Awake: 22.4%'])
        # ending the sleep that crossed midnight an hour earlier (1:00 AM, not 2:00 AM)
        # takes an hour off the past 24 hours and leaves yesterday alone
        await page.click('#historyList .history-row:has-text("9:34 PM")'); await page.fill('#sleepEnd', '2026-12-25T01:00'); await page.click('#saveSleepEdit'); await page.wait_for_timeout(300)
        await page.click('#historyLink'); await page.wait_for_timeout(150)
        blocks = await sleep_blocks(page)
        check('sleep: an edit shows up at once', [blocks[0][1:3], blocks[1][1:3]],
              [['Total sleep 16h 33m', 'Total awake 7h 27m'], ['Total sleep 18h 38m', 'Total awake 5h 22m']])
        check('sleep page: no script errors', page.errs, [])
        await page.context.close()

        # ---- 2. just after midnight and a day with no sleep logged
        page = await open_page(b, path, NO_SLEEP, '2026-12-25T07:00:20Z')  # 12:00 AM Denver
        await page.click('#historyLink'); await page.wait_for_timeout(150)
        check('midnight, no sleep logged: both are a full day awake', await sleep_blocks(page), [
            ['PAST 24 HOURS | Since 12:01 AM yesterday', 'Total sleep 0m', 'Total awake 24h 00m', 'Asleep: 0.0% | Awake: 100.0%', ['awake 100']],
            ['YESTERDAY | Thu, Dec 24 · 12:00 AM–11:59 PM', 'Total sleep 0m', 'Total awake 24h 00m', 'Asleep: 0.0% | Awake: 100.0%', ['awake 100']]])
        counts = lambda: page.evaluate("[...document.querySelectorAll('#historyModal .panel-stat')].map(r => r.innerText.replace(/\\s*\\n\\s*/g, ' = '))")
        check('midnight: last night\'s 10:00 PM bottle still counts', await counts(), ['FEEDS = 1 Feed: 2 oz', 'DIAPERS = 0 wet · 0 dirty · 0 both', 'MEDICINE = 0 doses'])
        await page.clock.fast_forward('06:30:00'); await page.wait_for_timeout(100)
        check('6:30 AM: it still counts (no morning reset)', [await page.inner_text('#last24Range'), (await counts())[0]], ['Since 6:31 AM yesterday', 'FEEDS = 1 Feed: 2 oz'])
        await page.clock.fast_forward('15:30:00'); await page.wait_for_timeout(100)
        check('10:00 PM: 24 hours on, by the clock, it has dropped out', [await page.inner_text('#last24Range'), (await counts())[0]], ['Since 10:01 PM yesterday', 'FEEDS = 0 Feeds'])
        check('midnight page: no script errors', page.errs, [])
        await page.context.close()

        # ---- 3. weight
        page = await open_page(b, path, TWO_DAYS, '2026-12-25T23:16:00Z', babies=TWO_BABIES)
        t = lambda i: page.inner_text('#' + i)
        val = lambda i: page.input_value('#' + i)
        shown = lambda: page.evaluate("[weightValue.textContent, weightWhen.textContent, weightOpen.textContent]")
        await page.click('#historyLink'); await page.wait_for_timeout(150)
        check('weight: nothing recorded yet', await shown(), ['Not recorded yet', '', 'Add'])
        await page.click('#weightOpen'); await page.wait_for_timeout(100)
        check('weight: the sheet opens over History', [await page.locator('#weightModal.open').count(), await page.locator('#historyModal.open').count(), await t('weightTitle'), await t('weightNote')],
              [1, 1, "Clark's weight", 'Enter the weight from the most recent weigh-in.'])
        check('weight: starts empty, dated today', [await val('weightLb'), await val('weightOz'), await val('weightDate'), await page.get_attribute('#weightDate', 'max'), await page.get_attribute('#weightDate', 'min')],
              ['', '', '2026-12-25', '2026-12-25', '2026-12-01'])
        if shots: await page.screenshot(path=f'{shots}/weight-sheet.png')
        async def save(lb, oz, day):
            await page.wait_for_timeout(2700)
            await page.fill('#weightLb', lb); await page.fill('#weightOz', oz); await page.fill('#weightDate', day)
            await page.click('#saveWeight'); await page.wait_for_timeout(250)
            return await t('toast')
        check('weight: both boxes empty', await save('', '', '2026-12-25'), 'Enter the pounds and ounces.')
        check('weight: 16 ounces is a pound', await save('8', '16', '2026-12-25'), 'Ounces must be between 0 and 15.9.')
        check('weight: half a pound is ounces', await save('8.5', '0', '2026-12-25'), 'Pounds must be a whole number.')
        check('weight: zero', await save('0', '0', '2026-12-25'), 'Enter a weight above zero.')
        check('weight: a future date', await save('8', '6', '2026-12-26'), 'The date weighed cannot be in the future.')
        check('weight: a date before the birthday', await save('8', '6', '2026-11-30'), 'That date is before Clark was born. Check the date.')
        check('weight: nothing written by any of those', await page.evaluate('window.__writes.length'), 0)
        check('weight: saved', await save('8', '6.5', '2026-12-22'), 'Weight saved · 8 lb 6.5 oz')
        check('weight: what was written', await page.evaluate('window.__writes'),
              [{'op': 'update', 't': 'babies', 'p': {'weight_lb': 8, 'weight_oz': 6.5, 'weighed_on': '2026-12-22'}, 'id': 'baby1'}])
        check('weight: back on History, showing it', [await page.locator('#weightModal.open').count(), await page.locator('#historyModal.open').count(), await shown()],
              [0, 1, ['8 lb 6.5 oz', 'Weighed Dec 22 · 3 days ago', 'Update']])
        if shots: await page.screenshot(path=f'{shots}/history-weight.png')
        await page.click('#weightOpen'); await page.wait_for_timeout(100)
        check('weight: Update starts from the last one, dated today', [await t('weightNote'), await val('weightLb'), await val('weightOz'), await val('weightDate')],
              ['Last weigh-in: 8 lb 6.5 oz on Dec 22 · 3 days ago. Saving replaces it.', '8', '6.5', '2026-12-25'])
        check('weight: a whole-pound weigh-in today', [await save('9', '', '2026-12-25'), await shown()],
              ['Weight saved · 9 lb 0 oz', ['9 lb 0 oz', 'Weighed Dec 25 · today', 'Update']])
        check('weight: kept on this phone for the next open', await page.evaluate("JSON.parse(localStorage.getItem('bt3.cache')).babies.map(b=>[b.id,b.weight_lb,b.weight_oz,b.weighed_on].join(':'))"),
              ['baby1:9:0:2026-12-25', 'baby2:24:3:2025-11-30'])
        # the other baby has their own
        await page.click('[data-close="historyModal"]'); await page.click('.baby-tab[data-id="baby2"]'); await page.wait_for_timeout(200)
        await page.click('#historyLink'); await page.wait_for_timeout(150)
        check('weight: each baby has their own; an old one shows its date with the year', await shown(), ['24 lb 3 oz', 'Weighed Nov 30, 2025', 'Update'])
        check('weight page: no script errors', page.errs, [])
        await page.context.close()

        # ---- 4. the database has not had the weight columns added yet
        page = await open_page(b, path, TWO_DAYS, '2026-12-25T23:16:00Z', columns=False)
        t = lambda i: page.inner_text('#' + i)
        await page.click('#historyLink'); await page.wait_for_timeout(150); await page.click('#weightOpen')
        await page.fill('#weightLb', '8'); await page.fill('#weightOz', '6'); await page.click('#saveWeight'); await page.wait_for_timeout(250)
        check('no columns: says why, keeps the sheet open', [await t('toast'), await page.locator('#weightModal.open').count(), await page.evaluate("weightValue.textContent")],
              ['Weight cannot be saved yet. The database needs its weight columns added first.', 1, 'Not recorded yet'])
        check('no columns: the sleep totals still show', len(await sleep_blocks(page)), 2)
        check('no-columns page: no script errors', page.errs, [])
        await page.context.close()

        # ---- 5. a taller phone, for the look of it
        if shots:
            page = await open_page(b, path, TWO_DAYS, '2026-12-25T23:16:00Z', babies=TWO_BABIES.replace("family_id:'fam'}", "family_id:'fam',weight_lb:8,weight_oz:6,weighed_on:'2026-12-22'}", 1), size=(390, 844))
            await page.click('#historyLink'); await page.wait_for_timeout(150)
            await page.screenshot(path=f'{shots}/history-tall.png')
            await page.context.close()
        await b.close()
    print('\n' + ('ALL PASS' if not failed else f'{len(failed)} FAILED: ' + '; '.join(failed)))
    sys.exit(1 if failed else 0)

asyncio.run(run(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None))
