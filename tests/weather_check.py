"""Checks the weather line beside the date (Albuquerque high, low and one word).

Uses a fake database and a fake weather service, so nothing real is read or written.
Run: python3 tests/weather_check.py $(pwd)/index.html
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

ROWS = r"""[
  R('f3','Feed','2026-12-18T14:58:00Z',{amount:2,unit:'oz',feed_kind:'Liquid',recorded_by:'Michael'}),
]"""

def reply(day, code, hi, lo):
    # The shape Open-Meteo returned for Albuquerque on Dec 18, 2026.
    return json.dumps({"latitude": 35.079155, "longitude": -106.63711, "timezone": "America/Denver",
        "daily_units": {"time": "iso8601", "weather_code": "wmo code", "temperature_2m_max": "°F", "temperature_2m_min": "°F"},
        "daily": {"time": [day], "weather_code": [code], "temperature_2m_max": [hi], "temperature_2m_min": [lo]}})

failed = []
def check(name, got, want):
    ok = got == want
    if not ok:
        failed.append(name)
    print(("PASS  " if ok else "FAIL  ") + name + ("" if ok else f"\n   got:  {got!r}\n   want: {want!r}"))

class Weather:
    """Stands in for api.open-meteo.com."""
    def __init__(self): self.body = None; self.status = 200; self.down = False; self.calls = []
    async def handle(self, route):
        self.calls.append(route.request.url)
        if self.down: return await route.abort()
        await route.fulfill(status=self.status, body=self.body, content_type='application/json',
                            headers={'access-control-allow-origin': '*'})

async def new_context(browser, wx, now, width=560):
    ctx = await browser.new_context(timezone_id='America/Denver', viewport={'width': width, 'height': 900})
    await ctx.route('**/supabase.js', lambda r: r.fulfill(body=STUB.replace('__ROWS__', ROWS), content_type='application/javascript'))
    await ctx.route('https://api.open-meteo.com/**', wx.handle)
    page = await ctx.new_page()
    await page.clock.install(time=now)
    page.errs = []
    page.on('pageerror', lambda e: page.errs.append(str(e)))
    return ctx, page

async def load(page, path):
    await page.goto('file://' + path)
    await page.wait_for_function("document.getElementById('personChip').textContent==='Tester'")
    await page.wait_for_selector('#timeline .tl-row')
    await page.wait_for_timeout(200)

async def header(page):
    # The date, then " | " and the weather when the weather is showing.
    date = (await page.inner_text('#dateLabel')).strip()
    if await page.locator('#weatherLabel.hidden').count():
        return date
    return date + ' | ' + (await page.inner_text('#weatherLabel')).strip()

async def look(page, selector):
    return await page.evaluate("s => { const c = getComputedStyle(document.querySelector(s)); return [c.color, c.fontWeight, c.borderLeftWidth]; }", selector)

async def run(path, shots):
    async with async_playwright() as pw:
        b = await pw.chromium.launch(executable_path='/usr/bin/google-chrome', args=['--no-sandbox'])

        # ---- 1. Dec 18, 8:49 PM Denver, the real reply from that day
        wx = Weather(); wx.body = reply('2026-12-18', 0, 52.9, 27.2)
        ctx, page = await new_context(b, wx, '2026-12-19T03:49:21Z')
        await load(page, path)
        check('shows high, low and a word beside the date', await header(page), 'Fri, Dec 18 | 53°/27° Sunny')
        check('asks once, for Albuquerque in Fahrenheit', [len(wx.calls), all(k in wx.calls[0] for k in (
            'latitude=35.0844', 'longitude=-106.6504', 'temperature_unit=fahrenheit', 'timezone=America%2FDenver', 'forecast_days=1',
            'daily=weather_code,temperature_2m_max,temperature_2m_min'))], [1, True])
        date_look, wx_look, temps_look = await look(page, '#dateLabel'), await look(page, '#weatherLabel'), await look(page, '#weatherLabel b')
        check('weather is set apart from the date: rule between, darker text, bold temperatures',
              [date_look[0] != wx_look[0], wx_look[2] != '0px', date_look[2], temps_look[1], date_look[1]], [True, True, '0px', '700', '500'])
        check('spoken label names the place', await page.get_attribute('#weatherLabel', 'title'), 'Albuquerque today: high 53°, low 27°, sunny')
        if shots: await page.screenshot(path=f'{shots}/weather-home.png')
        await page.clock.run_for(15 * 60000); await page.wait_for_timeout(100)
        check('does not ask again within the hour', len(wx.calls), 1)
        await load(page, path)
        check('reopening within the hour uses the saved reading', [await header(page), len(wx.calls)], ['Fri, Dec 18 | 53°/27° Sunny', 1])
        wx.body = reply('2026-12-18', 71, 40.4, 30.6)
        await page.clock.run_for(46 * 60000); await page.wait_for_timeout(200)
        check('asks again after an hour and shows the new forecast', [await header(page), len(wx.calls)], ['Fri, Dec 18 | 40°/31° Snow', 2])
        # service down: keep the last reading from today, and do not hammer the service
        wx.down = True
        await page.clock.run_for(70 * 60000); await page.wait_for_timeout(200)
        check('service down: keeps today\'s last reading', await header(page), 'Fri, Dec 18 | 40°/31° Snow')
        # the reading goes stale 60 minutes in, leaving 10 minutes of retries: 2 or 3, not 60
        check('service down: retries every 5 minutes, not every 10 seconds', len(wx.calls) - 2 in (2, 3), True)
        # past midnight with the service still down: yesterday's forecast must not be shown as today's
        await page.clock.run_for(3 * 3600000); await page.wait_for_timeout(200)
        check('next day, still down: date only', await header(page), 'Sat, Dec 19')
        wx.down = False; wx.body = reply('2026-12-19', 2, 48.2, 29.0)
        await page.clock.run_for(6 * 60000); await page.wait_for_timeout(200)
        check('service back: shows the new day', await header(page), 'Sat, Dec 19 | 48°/29° Cloudy')
        await page.click('#personChip'); await page.wait_for_timeout(150)
        check('Settings credits the source', await page.locator('#settingsModal a[href="https://open-meteo.com/"]').inner_text(), 'Open-Meteo')
        check('page 1: no script errors', page.errs, [])
        await ctx.close()

        # ---- 2. every word
        words = {}
        for code in (0, 1, 2, 3, 45, 48, 51, 57, 61, 67, 80, 82, 71, 77, 85, 86, 95, 99, 42):
            wx = Weather(); wx.body = reply('2026-12-18', code, 52.9, 27.2)
            ctx, page = await new_context(b, wx, '2026-12-19T03:49:21Z'); await load(page, path)
            words[code] = (await header(page)).replace('Fri, Dec 18 | 53°/27°', '').strip(); await ctx.close()
        check('weather codes map to plain words', words, {0: 'Sunny', 1: 'Sunny', 2: 'Cloudy', 3: 'Overcast', 45: 'Fog', 48: 'Fog',
            51: 'Drizzle', 57: 'Drizzle', 61: 'Rain', 67: 'Rain', 80: 'Rain', 82: 'Rain', 71: 'Snow', 77: 'Snow', 85: 'Snow', 86: 'Snow',
            95: 'Storms', 99: 'Storms', 42: ''})

        # ---- 3. bad replies never break the page
        for label, body, status in (('error status', '{"error":true,"reason":"x"}', 500), ('empty forecast', '{"daily":{"time":[],"weather_code":[]}}', 200),
                                    ('nulls', reply('2026-12-18', None, None, None), 200), ('not JSON', '<html>', 200)):
            wx = Weather(); wx.body = body; wx.status = status
            ctx, page = await new_context(b, wx, '2026-12-19T03:49:21Z'); await load(page, path)
            check(f'bad reply ({label}): date only, no errors', [await header(page), page.errs], ['Fri, Dec 18', []]); await ctx.close()

        # ---- 4. small phone, longest wording: the name button is not pushed off screen
        wx = Weather(); wx.body = reply('2026-12-18', 3, 100.4, 71.6)
        ctx, page = await new_context(b, wx, '2026-12-19T03:49:21Z', width=320); await load(page, path)
        box = await page.locator('#personChip').bounding_box()
        check('320px wide: name button stays fully on screen', [await header(page), box['x'] + box['width'] <= 320 - 16 + 0.5, await page.locator('#personChip').inner_text()],
              ['Fri, Dec 18 | 100°/72° Overcast', True, 'Tester'])
        if shots: await page.screenshot(path=f'{shots}/weather-320.png', clip={'x': 0, 'y': 0, 'width': 320, 'height': 120})
        await ctx.close()
        await b.close()
    print('\n' + ('ALL PASS' if not failed else f'{len(failed)} FAILED: ' + '; '.join(failed)))
    sys.exit(1 if failed else 0)

asyncio.run(run(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None))
