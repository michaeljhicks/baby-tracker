"""Checks for future-dated entries, sleeps that cross midnight, and sleep minutes.

Uses a fake database, so nothing real is read or written.
Run: python3 tests/history_flags_check.py $(pwd)/index.html
Needs: pip install playwright, and Chrome at /usr/bin/google-chrome
"""
import asyncio, json, sys
from playwright.async_api import async_playwright

STUB = r"""
window.__writes = [];
const R=(id,type,start,x)=>Object.assign({id,family_id:'fam',baby_id:'baby1',type,start_time:start,end_time:null,recorded_by:'Alison'},x||{});
window.__rows = __ROWS__;
function Q(table){ this.t=table; this.op='select'; this.f={}; }
Q.prototype.select=function(){return this}; Q.prototype.order=function(){return this}; Q.prototype.limit=function(){return this};
Q.prototype.eq=function(k,v){this.f[k]=v; return this};
Q.prototype.upsert=function(p){this.op='upsert'; this.p=p; return this};
Q.prototype.update=function(p){this.op='update'; this.p=p; return this};
Q.prototype.delete=function(){this.op='delete'; return this};
Q.prototype.maybeSingle=function(){return this};
Q.prototype.then=function(res){
  let data=null;
  if(this.t==='family_members') data={family_id:'fam',user_id:'u1',display_name:'Tester',role:'parent'};
  else if(this.t==='babies') data=[{id:'baby1',name:'Clark',nap_start_hour:6,nap_end_hour:18,wake_target_minutes:120,date_of_birth:'2026-12-01',active:true,family_id:'fam'}];
  else if(this.t==='events'){
    if(this.op==='select') data=window.__rows.filter(r=>!this.f.baby_id||r.baby_id===this.f.baby_id).sort((a,b)=>new Date(b.start_time)-new Date(a.start_time));
    else { window.__writes.push({op:this.op,p:this.p,id:this.f.id});
      if(this.op==='upsert') window.__rows.push({...this.p});
      if(this.op==='update') Object.assign(window.__rows.find(r=>r.id===this.f.id)||{}, this.p);
      if(this.op==='delete') window.__rows=window.__rows.filter(r=>r.id!==this.f.id); }
  }
  res({data,error:null});
};
window.supabase={createClient:()=>({from:t=>new Q(t), rpc:async()=>({data:null,error:null}),
  auth:{getSession:async()=>({data:{session:{user:{id:'u1'}}}}), signInAnonymously:async()=>({data:{session:{user:{id:'u1'}}}})},
  channel:()=>({on(){return this},subscribe(){return this}}), removeChannel:async()=>{}})};
"""

# The entries from the Dec 18 report, 8:49 PM Denver. Three diapers are dated
# 11:54-11:55 PM that night (in the future); one sleep runs Dec 16 to Dec 17.
REPORT_ROWS = r"""[
  R('d3','Diaper','2026-12-19T06:55:10Z',{details:'Wet',recorded_by:'Michael'}),
  R('d2','Diaper','2026-12-19T06:54:40Z',{details:'Wet',recorded_by:'Michael'}),
  R('d1','Diaper','2026-12-19T06:54:10Z',{details:'Wet',recorded_by:'Michael'}),
  R('s3','Sleep','2026-12-19T01:50:05Z',{end_time:'2026-12-19T03:48:50Z',duration_minutes:119,recorded_by:'Michael'}),
  R('f3','Feed','2026-12-18T14:58:00Z',{amount:2,unit:'oz',feed_kind:'Liquid',recorded_by:'Michael'}),
  R('s2','Sleep','2026-12-18T11:30:00Z',{end_time:'2026-12-18T14:50:00Z',duration_minutes:200}),
  R('f2','Feed','2026-12-18T06:45:30Z',{amount:0.5,unit:'oz',feed_kind:'Liquid',recorded_by:'Michael'}),
  R('s1','Sleep','2026-12-17T01:00:00Z',{end_time:'2026-12-18T06:45:40Z',duration_minutes:1786}),
  R('f1','Feed','2026-12-17T00:45:00Z',{amount:0.5,unit:'oz',feed_kind:'Liquid',recorded_by:'Alison'}),
]"""

# A sleep started Dec 16 at 6:00 PM that nobody ended.
OPEN_SLEEP_ROWS = r"""[
  R('s1','Sleep','2026-12-17T01:00:00Z',{}),
  R('f1','Feed','2026-12-17T00:45:00Z',{amount:0.5,unit:'oz',feed_kind:'Liquid',recorded_by:'Alison'}),
]"""

failed = []
def check(name, got, want):
    ok = got == want
    if not ok:
        failed.append(name)
    print(("PASS  " if ok else "FAIL  ") + name + ("" if ok else f"\n   got:  {got!r}\n   want: {want!r}"))

async def open_page(browser, path, rows, now):
    ctx = await browser.new_context(timezone_id='America/Denver', viewport={'width': 560, 'height': 900})
    page = await ctx.new_page()
    await page.clock.install(time=now)
    await page.route('**/supabase.js', lambda r: r.fulfill(body=STUB.replace('__ROWS__', rows), content_type='application/javascript'))
    await page.route('https://api.open-meteo.com/**', lambda r: r.abort())  # keep the test offline
    page.errs = []
    page.on('pageerror', lambda e: page.errs.append(str(e)))
    await page.goto('file://' + path)
    await page.wait_for_function("document.getElementById('personChip').textContent==='Tester'")
    await page.wait_for_selector('#timeline .tl-row')
    return page

async def run(path, shots):
    async with async_playwright() as pw:
        b = await pw.chromium.launch(executable_path='/usr/bin/google-chrome', args=['--no-sandbox'])
        lines = lambda loc: loc.all_inner_texts()
        flat = lambda xs: [x.replace('\n', ' | ') for x in xs]

        # ---- 1. the Dec 18 report, 8:49 PM Denver
        page = await open_page(b, path, REPORT_ROWS, '2026-12-19T03:49:21Z')
        t = lambda i: page.inner_text('#' + i)
        check('home: warns about the hidden entries', await page.inner_text('#timeline .tl-future'),
              '3 entries have a future time, so they are hidden here. Review ›')
        check('home: sleep minutes match the clock times, end day named',
              flat(await lines(page.locator('#timeline .tl-row'))), [
                  '6:50 PM | Slept 1h 58m · until 8:48 PM',
                  '7:58 AM | Bottle, 2 oz · Michael',
                  '4:30 AM | Slept 3h 20m · until 7:50 AM',
                  '11:45 PM | Bottle, 0.5 oz · Michael',
                  '6:00 PM | Slept 29h 45m · until Yesterday 11:45 PM'])
        if shots: await page.screenshot(path=f'{shots}/home.png')
        await page.click('#timeline .tl-future'); await page.wait_for_timeout(150)
        check('home: the warning opens History', await page.locator('#historyModal.open').count(), 1)
        check('history: warning above the list', await t('historyFutureNote'),
              "3 entries have a future time, so they are hidden from Home and the 24-hour totals. Tap each one to fix the date.")
        check('history: rows', flat(await lines(page.locator('#historyList .history-row'))), [
            'Diaper | 💦 Pee pee · Michael | Future time · tap to fix | Today | 11:55 PM',
            'Diaper | 💦 Pee pee · Michael | Future time · tap to fix | Today | 11:54 PM',
            'Diaper | 💦 Pee pee · Michael | Future time · tap to fix | Today | 11:54 PM',
            'Sleep | 6:50 PM–8:48 PM · 1h 58m | Today | 6:50 PM',
            'Bottle | 2 oz · Michael | Today | 7:58 AM',
            'Sleep | 4:30 AM–7:50 AM · 3h 20m | Today | 4:30 AM',
            'Bottle | 0.5 oz · Michael | Yesterday | 11:45 PM',
            'Sleep | 6:00 PM–Yesterday 11:45 PM · 29h 45m | Dec 16 | 6:00 PM',
            'Bottle | 0.5 oz · Alison | Dec 16 | 5:45 PM'])
        if shots: await page.screenshot(path=f'{shots}/history.png')
        await page.click('#historyFilters [data-history-filter="Feed"]'); await page.wait_for_timeout(100)
        check('history: no warning on a filter with nothing wrong', await page.locator('#historyFutureNote.hidden').count(), 1)
        await page.click('#historyFilters [data-history-filter="All"]'); await page.wait_for_timeout(100)
        # fix one diaper: move it to last night
        await page.click('#historyList .history-row >> nth=0'); await page.fill('#eventTime', '2026-12-17T23:55'); await page.click('#saveEventEdit'); await page.wait_for_timeout(300)
        check('fix one: home now counts two', await page.inner_text('#timeline .tl-future'),
              '2 entries have a future time, so they are hidden here. Review ›')
        check('fix one: the diaper is back on Home', flat(await lines(page.locator('#timeline .tl-row')))[3], '11:55 PM | 💦 Pee pee · Michael')
        # a sleep longer than 16 hours is questioned once, then allowed
        await page.wait_for_timeout(2700); await page.click('#sleepOpen'); await page.wait_for_timeout(100); await page.click('#addNap')
        await page.fill('#sleepStart', '2026-12-17T01:00'); await page.fill('#sleepEnd', '2026-12-18T02:00'); await page.click('#saveSleepEdit'); await page.wait_for_timeout(200)
        before = await page.evaluate('window.__rows.length')
        check('long sleep: questioned on first Save', await t('toast'), 'That is a 25h 00m sleep. Check the dates, or tap Save again to keep it.')
        check('long sleep: nothing written yet', await page.locator('#sleepEditModal.open').count(), 1)
        await page.click('#saveSleepEdit'); await page.wait_for_timeout(300)
        check('long sleep: second Save keeps it', [await t('toast'), await page.evaluate('window.__rows.length') - before], ['Sleep saved', 1])
        check('report page: no script errors', page.errs, [])
        await page.context.close()

        # ---- 2. End Sleep on a sleep left running since Dec 16 6:00 PM; now Dec 17 11:45 PM
        page = await open_page(b, path, OPEN_SLEEP_ROWS, '2026-12-18T06:45:40Z')
        t = lambda i: page.inner_text('#' + i)
        await page.click('#sleepOpen'); await page.wait_for_timeout(100); await page.click('#sleepQuick'); await page.wait_for_timeout(200)
        check('end sleep: questioned, not ended', [await t('toast'), await page.locator('#sleepEditModal.open').count(), await page.evaluate('window.__writes.length')],
              ['This sleep has been running 29h 45m. Check when it really ended.', 1, 0])
        check('end sleep: the end time is shown to correct', await page.locator('#sleepEndWrap.hidden').count(), 0)
        if shots: await page.screenshot(path=f'{shots}/end-sleep.png')
        await page.fill('#sleepEnd', '2026-12-16T19:30'); await page.click('#saveSleepEdit'); await page.wait_for_timeout(300)
        check('end sleep: corrected end saves as 1h 30m', [await t('toast'), await page.evaluate('window.__writes.map(w=>w.op+":"+w.p.end_time+":"+w.p.duration_minutes)')],
              ['Sleep updated', ['update:2026-12-17T02:30:00.000Z:90']])
        check('open-sleep page: no script errors', page.errs, [])
        await b.close()
    print('\n' + ('ALL PASS' if not failed else f'{len(failed)} FAILED: ' + '; '.join(failed)))
    sys.exit(1 if failed else 0)

asyncio.run(run(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None))
