"""Shared by the Insights checks: a fake database, a fixed clock and a pass/fail printer.

Nothing real is read or written. Needs: pip install playwright, and Chrome at /usr/bin/google-chrome
"""
import os
from datetime import datetime, timedelta, timezone

STUB = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fakedb.js')).read()
DENVER_WINTER = timezone(timedelta(hours=-7))  # Mountain Standard Time

failed = []
def check(name, got, want):
    ok = got == want
    if not ok:
        failed.append(name)
    print(("PASS  " if ok else "FAIL  ") + name + ("" if ok else f"\n   got:  {got!r}\n   want: {want!r}"))

def utc(day, clock):
    """'2026-12-24', '4:30 PM' in Denver winter time -> '2026-12-24T23:30:00Z'."""
    t = datetime.strptime(f'{day} {clock}', '%Y-%m-%d %I:%M %p').replace(tzinfo=DENVER_WINTER)
    return t.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')

def baby(id, name, dob, extra=''):
    return f"{{id:'{id}',name:'{name}',nap_start_hour:6,nap_end_hour:18,wake_target_minutes:120,date_of_birth:'{dob}',active:true,family_id:'fam'{extra}}}"

async def open_page(browser, path, rows, now, babies, weights='[]', weights_table=True, size=(375, 667),
                    notes='[]', note_reads='[]', notes_table=True):
    ctx = await browser.new_context(timezone_id='America/Denver', viewport={'width': size[0], 'height': size[1]})
    page = await ctx.new_page()
    await page.clock.install(time=now)
    stub = (STUB.replace('__ROWS__', rows).replace('__BABIES__', babies).replace('__WEIGHTS__', weights)
            .replace('__WEIGHTS_TABLE__', 'true' if weights_table else 'false')
            .replace('__NOTES__', notes).replace('__NOTE_READS__', note_reads)
            .replace('__NOTES_TABLE__', 'true' if notes_table else 'false'))
    await page.route('**/supabase.js', lambda r: r.fulfill(body=stub, content_type='application/javascript'))
    await page.route('https://api.open-meteo.com/**', lambda r: r.abort())  # keep the check offline
    page.errs = []
    page.on('pageerror', lambda e: page.errs.append(str(e)))
    page.on('dialog', lambda d: d.accept())  # "Delete this entry?" -> OK
    await page.goto('file://' + path)
    await page.wait_for_function("document.getElementById('personChip').textContent==='Tester'")
    await page.wait_for_selector('#timeline .tl-row, #timeline .empty')
    return page

async def open_insights(page, wait=350):
    await page.click('#insightsLink')
    await page.wait_for_timeout(wait)

async def glance(page):
    """The two Sleep at a glance blocks: [heading, time asleep, time awake, legend, bar widths in % of the bar]."""
    return await page.evaluate("""[...document.querySelectorAll('#insGlance .sleep-day')].map(b => {
      const bar = b.querySelector('.sleep-bar').getBoundingClientRect().width;
      return [b.querySelector('.sleep-day-head').innerText.replace(/\\s*\\n\\s*/g, ' | '),
        ...[...b.querySelectorAll('.sleep-day-totals div')].map(d => d.innerText.replace(/\\n/g, ' ')),
        b.querySelector('.sleep-day-legend').innerText.replace(/\\s*\\n\\s*/g, ' | '),
        [...b.querySelectorAll('.sleep-bar i')].map(i => i.className.replace('c-', '') + ' ' + Math.round(i.getBoundingClientRect().width / bar * 100))];
    })""")

async def cards(page):
    """The three summary cards under Sleep at a glance, as 'number label | period'."""
    return await page.evaluate("[...document.querySelectorAll('#insMetrics .metric')].map(m => m.innerText.replace(/\\s*\\n\\s*/g, ' | '))")

async def tiles(page, key):
    """The tiles in one open section, as 'label = value (note)'."""
    return await page.evaluate("""k => [...document.querySelectorAll('#accBody-' + k + ' .stat')].map(s =>
      s.querySelector('small').innerText + ' = ' + s.querySelector('strong').innerText + (s.querySelector('span') ? ' (' + s.querySelector('span').innerText + ')' : ''))""", key)

async def summary(page, key):
    return await page.inner_text(f'#accSum-{key}')

async def toggle(page, key):
    await page.click(f'[data-acc="{key}"]')
    await page.wait_for_timeout(350)
