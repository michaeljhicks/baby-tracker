"""Checks for the Insights page (sections, trends, switching babies, loading and errors),
the Insights link on Home, and the date range in All history.

Uses a fake database, so nothing real is read or written.
Run: python3 tests/insights_check.py $(pwd)/index.html [folder for screenshots]
Needs: pip install playwright, and Chrome at /usr/bin/google-chrome
"""
import asyncio, sys
from datetime import date, timedelta
from playwright.async_api import async_playwright
from harness import check, failed, open_page, open_insights, glance, cards, tiles, summary, toggle, baby, utc

# Clark: nine days with the same routine, Dec 16 to Dec 24, then today (Fri Dec 25, 4:16 PM).
#   Every day: asleep 12:00-6:00 AM, 9:00-11:00 AM, 1:00-3:00 PM, 8:00-11:00 PM = 13h, awake 11h.
#   Dec 22 has one more nap, 4:00-5:00 PM = 14h asleep.
#   Feeds: breast milk at 7:00 AM, 11:30 AM, 3:30 PM; a 3 oz bottle at 6:30 PM and 11:30 PM.
#   Up to Dec 20 breast milk was logged by size, all Medium. Those entries keep the estimate they
#   were logged with (Small 0.5-1.5 oz, Medium 2-2.5 oz, Large 3-4 oz), so three are "est. 6-7.5 oz".
#   From Dec 21 it is logged by session type, which is never given a volume:
#   Light, Substantial, Substantial each day; today Brief, Substantial, Extended.
#   Diapers: wet 7:30 AM, wet 12:00 PM, dirty 4:30 PM, wet and dirty 9:00 PM.
#   Vitamin D, 1 mL, at 8:00 AM.
#   Today so far: the first three sleeps, asleep again since 4:00 PM, and the entries up to now.
# Nothing exists before Dec 16 12:00 AM, so earlier days are "not tracked".
def clark_rows(first=date(2026, 12, 16), extra_diapers=0):
    rows, n = [], 0
    def add(js):
        nonlocal n; n += 1
        rows.append(js.replace('ID', f'c{n}'))
    for i in range((date(2026, 12, 25) - first).days + 1):
        on = first + timedelta(days=i)
        day, today = on.isoformat(), on == date(2026, 12, 25)
        sleeps = [('12:00 AM', '6:00 AM'), ('9:00 AM', '11:00 AM'), ('1:00 PM', '3:00 PM')]
        if on == date(2026, 12, 22): sleeps.append(('4:00 PM', '5:00 PM'))
        if not today: sleeps.append(('8:00 PM', '11:00 PM'))
        for a, z in sleeps:
            add(f"S('ID','{utc(day, a)}','{utc(day, z)}')")
        if today: add(f"S('ID','{utc(day, '4:00 PM')}')")
        typed = on >= date(2026, 12, 21)
        kinds = ['Brief', 'Substantial', 'Extended'] if today else ['Light', 'Substantial', 'Substantial'] if typed else ['Medium'] * 3
        for at, kind in zip(['7:00 AM', '11:30 AM', '3:30 PM'], kinds):
            add(f"R('ID','Feed','{utc(day, at)}',{{feed_kind:'Breast',{'nursing_session' if typed else 'meal_size'}:'{kind}'}})")
        for at in ([] if today else ['6:30 PM', '11:30 PM']):
            add(f"R('ID','Feed','{utc(day, at)}',{{feed_kind:'Liquid',amount:3,unit:'oz',recorded_by:'Michael'}})")
        for at, kind in [('7:30 AM', 'Wet'), ('12:00 PM', 'Wet')] + ([] if today else [('4:30 PM', 'Dirty'), ('9:00 PM', 'Both')]):
            add(f"R('ID','Diaper','{utc(day, at)}',{{details:'{kind}'}})")
        add(f"R('ID','Medicine','{utc(day, '8:00 AM')}',{{medicine:'Vitamin D',amount:1,unit:'mL'}})")
        for k in range(extra_diapers):  # every half hour from 12:10 AM
            add(f"R('ID','Diaper','{utc(day, f'{(k // 2) % 12 or 12}:{10 + 30 * (k % 2)} AM')}',{{details:'Wet'}})")
    return rows
# Malcolm: one long night, one meal and one diaper, so his numbers cannot be mistaken for Clark's.
MALCOLM_ROWS = [
    f"S('m1','{utc('2026-12-24', '8:00 PM')}','{utc('2026-12-25', '7:00 AM')}',{{baby_id:'baby2'}})",
    f"R('m2','Feed','{utc('2026-12-25', '8:00 AM')}',{{baby_id:'baby2',feed_kind:'Solid',meal_size:'Medium',meal_notes:'Oats'}})",
    f"R('m3','Diaper','{utc('2026-12-25', '9:00 AM')}',{{baby_id:'baby2',details:'Wet'}})",
]
ROWS = '[\n  ' + ',\n  '.join(clark_rows() + MALCOLM_ROWS) + '\n]'
BABIES = '[' + baby('baby1', 'Clark', '2026-12-10') + ',' + baby('baby2', 'Malcolm', '2025-04-02') + ']'
NOW = '2026-12-25T23:16:00Z'  # Fri Dec 25, 4:16 PM Denver
# The same routine for 40 days with 20 more diapers a day: about 1,400 entries, far more
# than the 250 the app keeps on hand, and more than one page of 1,000 from the database.
LONG_ROWS = '[\n  ' + ',\n  '.join(clark_rows(date(2026, 11, 15), 20)) + '\n]'

async def run(path, shots):
    async with async_playwright() as pw:
        b = await pw.chromium.launch(executable_path='/usr/bin/google-chrome', args=['--no-sandbox'])
        flat = lambda s: ' | '.join(x.strip() for x in s.split('\n') if x.strip())

        # ---- 1. Home, opening Insights, and what is there before anything is expanded
        page = await open_page(b, path, ROWS, NOW, BABIES)
        t = lambda i: page.inner_text('#' + i)
        check('home: Insights sits beside All history', flat(await page.inner_text('.tl-head')), 'LAST 24 HOURS | Insights | All history ›')
        check('home: Insights is closed to begin with', await page.locator('#insightsPage.open').count(), 0)
        if shots: await page.screenshot(path=f'{shots}/home.png')
        await open_insights(page)
        check('insights: opens for the baby on screen', [await page.locator('#insightsPage.open').count(), await t('insightsTitle')], [1, "Clark's Insights"])
        check('insights: asked the database for this baby only',
              sorted(set(q['baby'] for q in await page.evaluate("window.__queries.filter(q => q.t === 'events' || q.t === 'weights')"))), ['baby1'])
        check('insights: sleep at a glance is there without expanding anything', await glance(page), [
            ['PAST 24 HOURS Rolling | Dec 24, 4:16 PM – Dec 25, 4:16 PM', 'Time asleep 13h 16m', 'Time awake 10h 44m',
             'Asleep: 55.3% | Awake: 44.7%', ['asleep 55', 'awake 44']],
            ['YESTERDAY Calendar day | Thursday, Dec 24', 'Time asleep 13h 00m', 'Time awake 11h 00m',
             'Asleep: 54.2% | Awake: 45.8%', ['asleep 54', 'awake 46']]])
        check('insights: three summary cards', await cards(page),
              ['5 | Feeds | Past 24 hours', '4 | Diaper changes | Past 24 hours', '1 | Medication doses | Past 24 hours'])
        heads = await page.evaluate("[...document.querySelectorAll('#insSections .acc')].map(a => [a.querySelector('.acc-title').innerText, a.querySelector('.acc-sum').innerText, a.querySelector('.acc-head').getAttribute('aria-expanded'), a.classList.contains('open')])")
        check('sections: five, in order, all collapsed, each with a summary', heads, [
            ['Sleep analytics', 'Avg 13h 09m asleep a day', 'false', False],
            ['Weight & growth', 'No weight recorded yet', 'false', False],
            ['Feeding', '5 feeds in the past 24 hours', 'false', False],
            ['Diapers', '4 changes in the past 24 hours', 'false', False],
            ['Medication', '1 dose in the past 24 hours', 'false', False]])
        check('sections: nothing inside is on show while collapsed', await page.evaluate("[...document.querySelectorAll('.acc-wrap')].map(w => getComputedStyle(w).visibility + ':' + Math.round(w.getBoundingClientRect().height))"), ['hidden:0'] * 5)
        check('trends: 7 days by default, full days only', [await t('insRangeLabel'), await page.inner_text('#insRange .selected')], ['Dec 18 – Dec 24 · 7 full days', '7 days'])
        check('insights: no history list in here', await page.locator('#insightsPage .history-row').count(), 0)
        if shots: await page.screenshot(path=f'{shots}/insights.png')

        # ---- 2. Sleep analytics
        await toggle(page, 'sleep')
        check('sleep: expands', [await page.get_attribute('[data-acc="sleep"]', 'aria-expanded'), await page.evaluate("getComputedStyle(document.querySelector('.acc.open .acc-wrap')).visibility")], ['true', 'visible'])
        check('sleep: three averages, for Dec 18 to Dec 24', [await page.inner_text('#accBody-sleep .sub-head >> nth=0'), await tiles(page, 'sleep')], ['SLEEP AVERAGES\nDec 18 – Dec 24', [
            'Average sleep time = 3h 10m (per sleep, over 29 sleeps)', 'Average time awake between sleeps = 2h 41m',
            'Average sleep per day = 13h 09m (over 7 full days)']])
        tl = lambda: page.evaluate("[...document.querySelectorAll('#accBody-sleep .tline button')].map(s => s.getAttribute('aria-label'))")
        check('timeline: the past 24 hours, stretch by stretch', await tl(), [
            'Awake (no sleep logged) 4:16 PM – 8:00 PM · 3h 44m', 'Asleep 8:00 PM – 11:00 PM · 3h 00m',
            'Awake (no sleep logged) 11:00 PM – 12:00 AM · 1h 00m', 'Asleep 12:00 AM – 6:00 AM · 6h 00m',
            'Awake (no sleep logged) 6:00 AM – 9:00 AM · 3h 00m', 'Asleep 9:00 AM – 11:00 AM · 2h 00m',
            'Awake (no sleep logged) 11:00 AM – 1:00 PM · 2h 00m', 'Asleep 1:00 PM – 3:00 PM · 2h 00m',
            'Awake (no sleep logged) 3:00 PM – 4:00 PM · 1h 00m', 'Asleep 4:00 PM – 4:16 PM · 16m'])
        check('timeline: clock labels along the bottom', await page.locator('#accBody-sleep .taxis span').all_inner_texts(), ['6 PM', '12 AM', '6 AM', '12 PM'])
        check('timeline: the stretches fill the bar exactly', await page.evaluate("Math.round([...document.querySelectorAll('#accBody-sleep .tline button')].reduce((n, s) => n + parseFloat(s.style.width), 0))"), 100)
        await page.click('#accBody-sleep .tline button >> nth=3'); await page.wait_for_timeout(100)
        check('timeline: tapping a stretch shows its times', await page.inner_text('#accBody-sleep .chart-tip >> nth=0'), 'Asleep 12:00 AM – 6:00 AM · 6h 00m')
        await page.click('[data-tl="yesterday"]'); await page.wait_for_timeout(100)
        check('timeline: yesterday, midnight to midnight', [await page.inner_text('#accBody-sleep .chart .sub-note >> nth=0'), len(await tl()), (await tl())[0], (await tl())[-1], await page.locator('#accBody-sleep .taxis span').all_inner_texts()],
              ['Thu, Dec 24, midnight to midnight', 8, 'Asleep 12:00 AM – 6:00 AM · 6h 00m', 'Awake (no sleep logged) 11:00 PM – 12:00 AM · 1h 00m', ['12 AM', '6 AM', '12 PM', '6 PM', '12 AM']])
        bars = lambda id: page.evaluate("id => [...document.querySelectorAll('[data-chart=\"' + id + '\"]')].map(c => c.getAttribute('aria-label'))", id)
        check('sleep by day: one bar per day, oldest first', await bars('sleepDays'), [
            'Fri, Dec 18 · 13h 00m asleep · 11h 00m awake', 'Sat, Dec 19 · 13h 00m asleep · 11h 00m awake', 'Sun, Dec 20 · 13h 00m asleep · 11h 00m awake',
            'Mon, Dec 21 · 13h 00m asleep · 11h 00m awake', 'Tue, Dec 22 · 14h 00m asleep · 10h 00m awake', 'Wed, Dec 23 · 13h 00m asleep · 11h 00m awake',
            'Thu, Dec 24 · 13h 00m asleep · 11h 00m awake'])
        check('sleep by day: bar heights follow the hours', await page.evaluate("""[...document.querySelectorAll('[data-chart="sleepDays"]')].slice(4, 6).map(c => [...c.children].map(i => i.className + ' ' + Math.round(i.getBoundingClientRect().height / c.getBoundingClientRect().height * 24) + 'h'))"""),
              [['c-asleep 14h', 'c-awake 10h'], ['c-asleep 13h', 'c-awake 11h']])
        check('sleep by day: the average is named', flat(await page.inner_text('#accBody-sleep .chart >> nth=1 >> .legend')), 'Asleep | Awake (no sleep logged) | Average asleep 13h 09m')
        await page.click('[data-chart="sleepDays"] >> nth=4'); await page.wait_for_timeout(100)
        check('sleep by day: tapping a bar shows that day', [await page.inner_text('#accBody-sleep .chart-tip >> nth=1'), await page.locator('[data-chart="sleepDays"].sel').count()],
              ['Tue, Dec 22 · 14h 00m asleep · 10h 00m awake', 1])
        if shots:
            await page.set_viewport_size({'width': 375, 'height': 1700}); await page.wait_for_timeout(100)
            await page.locator('.acc[data-section="sleep"]').screenshot(path=f'{shots}/sleep-section.png')
            await page.set_viewport_size({'width': 375, 'height': 667})

        # ---- 3. more than one section open; they stay open when the numbers refresh
        await toggle(page, 'feed')
        check('sections: two open at once', await page.evaluate("[...document.querySelectorAll('.acc.open')].map(a => a.dataset.section)"), ['sleep', 'feed'])
        check('feeding: the tiles for the past 24 hours: nursing counted and not measured, bottles measured', await tiles(page, 'feed'), [
            'Total feeds = 5', 'Avg. interval = 5h 15m', 'Nursing = 3 sessions (Not measured)', 'Bottle = 2 feeds (6 oz, measured)'])
        feed_text = await page.inner_text('#accBody-feed')
        check('feeding: no last feed, no start time, no estimated total, no second chart', ['Last feed' in feed_text, 'since' in feed_text, 'total milk' in feed_text.lower(), await page.locator('#accBody-feed .plot').count(), await page.locator('#accBody-feed .sub-head').all_inner_texts()],
              [False, False, False, 1, ['PAST 24 HOURS', 'BREASTFEEDING SESSIONS\nPast 24 hours', 'FEEDS BY DAY\nDec 18 – Dec 24']])
        # each row of the breakdown: [name, bars lit in its icon, colour, width of its bar in % of the track, count]
        check('feeding: the sessions of the past 24 hours by type, each with its icon and its share', await page.evaluate("""[...document.querySelectorAll('#accBody-feed .nb-row')].map(r => {
            const t = r.querySelector('.nb-track').getBoundingClientRect().width, i = r.querySelector('.nb-track i');
            return [r.children[1].innerText, r.querySelectorAll('.sig i.on').length, i.className, Math.round(i.getBoundingClientRect().width / t * 100), r.querySelector('b').innerText]; })"""),
              [['Brief', 1, 'c-n1', 33, '1'], ['Light', 2, 'c-n2', 0, '0'], ['Substantial', 3, 'c-n3', 33, '1'], ['Extended', 4, 'c-n4', 33, '1']])
        check('feeding: feeds by day, by session type from Dec 21 and by the size logged before that', [(await bars('feedDays'))[0]] + (await bars('feedDays'))[-2:], [
            'Fri, Dec 18 · 5 feeds · 3 nursing (3 by size, est. 6–7.5 oz), 2 bottle (6 oz)',
            'Wed, Dec 23 · 5 feeds · 3 nursing (1 light, 2 substantial), 2 bottle (6 oz)',
            'Thu, Dec 24 · 5 feeds · 3 nursing (1 light, 2 substantial), 2 bottle (6 oz)'])
        # A day is five feeds on a 0-6 scale. Each segment is "colour to height in % of the plot".
        shape = lambda: page.evaluate("""() => { const plot = document.querySelector('#accBody-feed .plot').getBoundingClientRect(),
            up = y => Math.round((plot.bottom - y) / plot.height * 100), cols = [...document.querySelectorAll('[data-chart="feedDays"]')],
            segs = c => [...c.querySelectorAll('i')].map(i => i.className + ' to ' + up(i.getBoundingClientRect().top));
            return [[...document.querySelectorAll('#accBody-feed .plot .gl span')].map(s => s.innerText), segs(cols[0]), segs(cols[cols.length - 1]),
              up(document.querySelector('#accBody-feed .plot .ref').getBoundingClientRect().bottom)]; }""")
        check('feeding: the bars count feeds: nursing at the bottom (by size, or lighter to darker by type), bottles on top; the average is marked',
              await shape(), [['0', '2', '4', '6'], ['c-nold to 50', 'c-bottle to 83'], ['c-n2 to 17', 'c-n3 to 50', 'c-bottle to 83'], 83])
        day = lambda: page.evaluate("[...document.querySelector('#accBody-feed .chart-tip').children].map(r => r.innerText.replace(/\\s*\\n\\s*/g, ' | '))")
        check('feeding: the newest day is broken down under the chart to begin with', [await day(), await page.locator('[data-chart="feedDays"].sel').get_attribute('data-key')],
              [['Thu, Dec 24 · 5 feeds', 'Brief | 0 sessions', 'Light | 1 session', 'Substantial | 2 sessions', 'Extended | 0 sessions', 'Nursing, by size | 0 feeds', 'Bottle | 2 feeds · 6 oz'], '2026-12-24'])
        await page.click('[data-chart="feedDays"] >> nth=0'); await page.wait_for_timeout(100)
        check('feeding: tapping a bar breaks down that day instead; an earlier day keeps the estimate it was logged with', [await day(), await page.locator('[data-chart="feedDays"].sel').get_attribute('data-key')],
              [['Fri, Dec 18 · 5 feeds', 'Brief | 0 sessions', 'Light | 0 sessions', 'Substantial | 0 sessions', 'Extended | 0 sessions', 'Nursing, by size | 3 feeds · est. 6–7.5 oz', 'Bottle | 2 feeds · 6 oz'], '2026-12-18'])
        check('feeding: the day\'s rows carry the chart\'s colours and the type icons, so the key names only the average',
              [await page.evaluate("[...document.querySelectorAll('#accBody-feed .tip-row')].map(r => r.querySelector('.key').className.replace('key ', '') + ':' + r.querySelectorAll('.sig i.on').length)"), flat(await page.inner_text('#accBody-feed .legend'))],
              [['c-n1:1', 'c-n2:2', 'c-n3:3', 'c-n4:4', 'c-nold:0', 'c-bottle:0'], 'Average 5 feeds a day over 7 days'])
        check('feeding: the notes say what is measured, what each type means (with its icon), and what the striped entries are',
              [await page.inner_text('#accBody-feed .note-line'),
               await page.evaluate("[...document.querySelectorAll('#accBody-feed .nb-key > div')].map(d => d.querySelectorAll('.sig i.on').length + ' ' + d.innerText.trim())"),
               await page.inner_text('#accBody-feed > .fine'), await page.locator('#accBody-feed button:not(.col)').count()],
              ['Breastfeeding types describe the nursing seen, not how much milk was taken. Only bottles are measured.',
               ['1 Brief: a short session with limited active nursing', '2 Light: some active nursing, less than usual',
                '3 Substantial: sustained, active nursing', '4 Extended: prolonged, active nursing'],
               'Striped entries were logged by size and keep those estimates: Small 0.5–1.5 oz · Medium 2–2.5 oz · Large 3–4 oz.', 0])
        check('feeding: the section\'s one-line summary shows only while it is closed', await page.evaluate("['feed', 'weight'].map(k => getComputedStyle(document.getElementById('accSum-' + k)).display)"), ['none', 'block'])
        await page.evaluate("localStorage.setItem('bt3.milkUnit', 'mL')"); await page.clock.fast_forward('00:11'); await page.wait_for_timeout(150)
        check('feeding: the amounts follow the unit chosen in Settings; counts do not change', [(await tiles(page, 'feed'))[2:], (await day())[5:], await page.inner_text('#accBody-feed > .fine'), (await shape())[0]],
              [['Nursing = 3 sessions (Not measured)', 'Bottle = 2 feeds (177 mL, measured)'], ['Nursing, by size | 3 feeds · est. 177–222 mL', 'Bottle | 2 feeds · 177 mL'],
               'Striped entries were logged by size and keep those estimates: Small 15–44 mL · Medium 59–74 mL · Large 89–118 mL.', ['0', '2', '4', '6']])
        await page.evaluate("localStorage.setItem('bt3.milkUnit', 'oz')")
        await page.clock.fast_forward('00:25'); await page.wait_for_timeout(150)   # the page refreshes every 10 seconds
        check('sections: still open after the clock ticks, and the tap is remembered',
              [await page.evaluate("[...document.querySelectorAll('.acc.open')].map(a => a.dataset.section)"), await page.inner_text('#accBody-sleep .chart-tip >> nth=1'), await page.get_attribute('[data-acc="feed"]', 'aria-expanded')],
              [['sleep', 'feed'], 'Tue, Dec 22 · 14h 00m asleep · 10h 00m awake', 'true'])
        await toggle(page, 'sleep'); await toggle(page, 'feed')
        check('sections: collapse again', await page.locator('.acc.open').count(), 0)

        # ---- 4. diapers and medication
        await page.click('#insMetrics [data-open-acc="diaper"]'); await page.wait_for_timeout(500)
        check('diapers: a summary card opens its section', await page.evaluate("[...document.querySelectorAll('.acc.open')].map(a => a.dataset.section)"), ['diaper'])
        check('diapers: the tiles, in the family\'s words (a poopy pee pee is a single change)', await tiles(page, 'diaper'), [
            'Diaper changes = 4', '💦 Pee pee = 2', '💩 Poo poo = 1', '💩💦 Poopy pee pee = 1', 'Last change = 4h 16m ago (💦 Pee pee · 12:00 PM)'])
        check('diapers: changes by day', (await bars('diaperDays'))[-1], 'Thu, Dec 24 · 4 changes · 2 pee pee, 1 poo poo, 1 poopy pee pee')
        check('diapers: the key names all three kinds, in plain words', [flat(await page.inner_text('#accBody-diaper .legend')), await page.inner_text('#accBody-diaper > .fine')],
              ['Pee pee | Poo poo | Poopy pee pee', 'A poopy pee pee is one change, counted once.'])
        await toggle(page, 'diaper'); await toggle(page, 'med')
        check('medication: the tiles', await tiles(page, 'med'), ['Doses given = 1', 'Medicines = 1', 'Most recent dose = 8h 16m ago (Vitamin D · 1 mL · 8:00 AM)'])
        recs = lambda i: page.evaluate("i => [...document.querySelectorAll('#accBody-med .recs')[i].children].map(r => r.innerText.replace(/\\s*\\n\\s*/g, ' | '))", i)
        check('medication: counts by medicine since the start of the period', await recs(0), ['Vitamin D | 8 doses | Last given 8:00 AM'])
        check('medication: each dose, newest first', [len(await recs(1)), (await recs(1))[0], (await recs(1))[-1]], [8, 'Vitamin D · 1 mL | Today | Alison | 8:00 AM', 'Vitamin D · 1 mL | Dec 18 | Alison | 8:00 AM'])
        await page.click('#accBody-med button.rec >> nth=1'); await page.wait_for_timeout(150)
        check('medication: a dose opens for correcting', [await page.locator('#eventEditModal.open').count(), await t('eventEditTitle'), await page.input_value('#eventMedicine')], [1, 'Edit Medicine', 'Vitamin D'])
        await page.click('#eventEditModal [data-close]'); await toggle(page, 'med')

        # ---- 5. 14 and 30 days: days before the first entry are not tracked, and not averaged
        await toggle(page, 'sleep'); await page.click('#insRange [data-range="14"]'); await page.wait_for_timeout(150)
        check('14 days: label, bars and average', [await t('insRangeLabel'), len(await bars('sleepDays')), (await bars('sleepDays'))[1], (await bars('sleepDays'))[5], (await tiles(page, 'sleep'))[2], await summary(page, 'sleep')],
              ['Dec 11 – Dec 24 · 14 full days', 14, 'Sat, Dec 12 · not tracked yet', 'Wed, Dec 16 · 13h 00m asleep · 11h 00m awake', 'Average sleep per day = 13h 07m (over 9 full days)', 'Avg 13h 07m asleep a day'])
        check('14 days: an untracked day draws no bar', await page.evaluate("[...document.querySelectorAll('[data-chart=\"sleepDays\"]')].slice(0, 6).map(c => c.children.length)"), [0, 0, 0, 0, 0, 2])
        await page.click('#insRange [data-range="30"]'); await page.wait_for_timeout(150)
        check('30 days: label, bars, sparse dates', [await t('insRangeLabel'), len(await bars('sleepDays')), [x for x in await page.locator('#accBody-sleep .xaxis span').all_inner_texts() if x]],
              ['Nov 25 – Dec 24 · 30 full days', 30, ['29', '4', '9', '14', '19', '24']])
        await page.reload(); await page.wait_for_function("document.getElementById('personChip').textContent==='Tester'"); await open_insights(page)
        check('trends: the chosen range is remembered on this phone', await page.inner_text('#insRange .selected'), '30 days')
        await page.click('#insRange [data-range="7"]')

        # ---- 6. switching babies shows nothing stale, even on a slow connection
        await page.evaluate('window.__delay = 400')
        await page.click('#insightsBabies [data-baby="baby2"]'); await page.wait_for_timeout(120)
        mid = [await t('insightsTitle'), (await glance(page))[0][1], await cards(page)]
        check('switch: while Malcolm loads, none of Clark\'s numbers are on screen', mid,
              ["Malcolm's Insights", 'Time asleep 0m', ['0 | Feeds | Past 24 hours', '0 | Diaper changes | Past 24 hours', '0 | Medication doses | Past 24 hours']])
        await page.wait_for_timeout(1800)
        check('switch: then Malcolm\'s own', [(await glance(page))[0][1:3], await cards(page), await summary(page, 'feed')],
              [['Time asleep 11h 00m', 'Time awake 9h 16m'], ['1 | Feeds | Past 24 hours', '1 | Diaper changes | Past 24 hours', '0 | Medication doses | Past 24 hours'], '1 feed in the past 24 hours'])
        # his first entry ever is last night's 8:00 PM sleep, so 4:16 PM to 8:00 PM (3h 44m) is not tracked
        check('switch: tracking began with his first entry, so earlier time is not called awake', (await glance(page))[0][3], 'Asleep: 45.8% | Not tracked: 15.6% | Awake: 38.6%')
        check('switch: Home follows the same baby', await page.inner_text('#babyTabs .selected'), 'Malcolm')
        await page.click('#insightsBabies [data-baby="baby1"]'); await page.wait_for_timeout(1800)
        check('switch: back to Clark', [await t('insightsTitle'), await cards(page)], ["Clark's Insights", ['5 | Feeds | Past 24 hours', '4 | Diaper changes | Past 24 hours', '1 | Medication doses | Past 24 hours']])
        await page.evaluate('window.__delay = 0')
        # the fault reported on Dec 26: after switching babies in Insights, everything read zero.
        # A tap on a baby there also asked the database for a baby called "undefined", and when
        # that empty answer arrived last it wiped the entries that had just loaded.
        await page.clock.fast_forward('00:11'); await page.wait_for_timeout(150)   # one refresh, as on a real phone
        await page.click('#insightsBabies [data-baby="baby2"]'); await page.wait_for_timeout(900)
        check('switch (Dec 26 fault): Malcolm\'s numbers stay on screen', [await t('insightsTitle'), (await glance(page))[0][1], await cards(page)],
              ["Malcolm's Insights", 'Time asleep 11h 00m', ['1 | Feeds | Past 24 hours', '1 | Diaper changes | Past 24 hours', '0 | Medication doses | Past 24 hours']])
        await page.click('#insightsBabies [data-baby="baby1"]'); await page.wait_for_timeout(900)
        check('switch (Dec 26 fault): and Clark\'s, switching back', [await t('insightsTitle'), (await glance(page))[0][1], await cards(page)],
              ["Clark's Insights", 'Time asleep 13h 16m', ['5 | Feeds | Past 24 hours', '4 | Diaper changes | Past 24 hours', '1 | Medication doses | Past 24 hours']])
        check('switch (Dec 26 fault): the database is only ever asked about a real baby', sorted(set(q['baby'] for q in await page.evaluate("window.__queries.filter(q => q.baby !== null)"))), ['baby1', 'baby2'])
        # two quick taps on a slow connection: the answer for the baby left behind must not land on top
        await page.evaluate('window.__delayBy = {baby2: 700}')
        await page.click('#insightsBabies [data-baby="baby2"]'); await page.wait_for_timeout(60); await page.click('#insightsBabies [data-baby="baby1"]'); await page.wait_for_timeout(1800)
        check('switch: a late answer for the other baby is ignored', [await t('insightsTitle'), await cards(page), await page.inner_text('#babyTabs .selected')],
              ["Clark's Insights", ['5 | Feeds | Past 24 hours', '4 | Diaper changes | Past 24 hours', '1 | Medication doses | Past 24 hours'], 'Clark'])
        await page.evaluate('window.__delayBy = {}')
        await page.click('#insightsBack'); await page.wait_for_timeout(100)
        check('insights: Back returns to Home', await page.locator('#insightsPage.open').count(), 0)
        check('switch: Home shows the same baby\'s entries', [await page.inner_text('#babyTabs .selected'), await page.locator('#timeline .tl-row').count() > 5], ['Clark', True])
        await page.click('#babyTabs .baby-tab:has-text("Malcolm")'); await page.wait_for_timeout(400)
        check('switch: the tabs on Home still work', [await page.inner_text('#babyTabs .selected'), [flat(r).split(' | ')[1] for r in await page.locator('#timeline .tl-row').all_inner_texts()]],
              ['Malcolm', ['💦 Pee pee · Alison', 'Medium meal · Oats · Alison', 'Slept 11h 00m · until Today 7:00 AM']])
        check('page 1: no script errors', page.errs, [])
        await page.context.close()

        # ---- 7. older days fail to load: say so, keep what is known, offer a retry
        page = await open_page(b, path, ROWS, NOW, BABIES)
        await page.evaluate('window.__fail.events = true'); await open_insights(page); await toggle(page, 'sleep')
        check('load failed: says so, and still shows the last day', [flat(await page.inner_text('#insStatus')), (await glance(page))[0][1], await summary(page, 'sleep'), flat(await page.inner_text('#accBody-sleep .empty-note >> nth=0'))],
              ['Older days could not be loaded. The past 24 hours and yesterday are still shown. Try again', 'Time asleep 13h 16m', 'Past 24 hours only', 'Older days could not be loaded. Try again'])
        check('load failed: no chart drawn from partial data', await page.locator('[data-chart="sleepDays"]').count(), 0)
        await page.evaluate('window.__fail.events = false'); await page.click('#insStatus [data-retry]'); await page.wait_for_timeout(400)
        check('load failed: Try again recovers', [await summary(page, 'sleep'), len(await page.locator('[data-chart="sleepDays"]').all())], ['Avg 13h 09m asleep a day', 7])
        check('page 2: no script errors', page.errs, [])
        await page.context.close()

        # ---- 8. All history: the summary cards are gone, and older days can be picked by date
        page = await open_page(b, path, ROWS, NOW, BABIES)
        t = lambda i: page.inner_text('#' + i)
        await page.click('#historyLink'); await page.wait_for_timeout(150)
        check('history: just the filters and the list now', [await page.locator('#historyModal .today-card, #historyModal .sleep-bar').count(), await page.locator('#historyList .history-row').count() > 100, await t('historyDatesToggle')],
              [0, True, 'Choose dates'])
        await page.click('#historyDatesToggle'); await page.fill('#historyFrom', '2026-12-17'); await page.dispatch_event('#historyFrom', 'change')
        await page.fill('#historyTo', '2026-12-17'); await page.dispatch_event('#historyTo', 'change'); await page.wait_for_timeout(250)
        rows = lambda: page.evaluate("[...document.querySelectorAll('#historyList .history-row')].map(r => r.innerText.replace(/\\s*\\n\\s*/g, ' | '))")
        check('history dates: one day, everything from that day and nothing else', [await t('historyDatesLabel'), len(await rows()), (await rows())[0], (await rows())[-1], sorted(set(r.split(' | ')[-2] for r in await rows()))],
              ['Dec 17', 14, 'Bottle | 3 oz · Michael | Dec 17 | 11:30 PM', 'Sleep | 12:00 AM–6:00 AM · 6h 00m | Dec 17 | 12:00 AM', ['Dec 17']])
        await page.click('#historyFilters [data-history-filter="Sleep"]'); await page.wait_for_timeout(100)
        check('history dates: the filters still apply', len(await rows()), 4)
        await page.click('#historyList .history-row >> nth=0'); await page.fill('#sleepEnd', '2026-12-17T22:30'); await page.click('#saveSleepEdit'); await page.wait_for_timeout(400)
        w = await page.evaluate('window.__writes[window.__writes.length - 1]')
        check('history dates: an older entry can still be corrected', [await t('toast'), w['op'], w['p']['end_time'], w['p']['duration_minutes']], ['Sleep updated', 'update', '2026-12-18T05:30:00.000Z', 150])
        await page.click('#historyLink'); await page.wait_for_timeout(700)
        check('history dates: the range is kept, and shows the correction', [await t('historyDatesLabel'), (await rows())[0]], ['Dec 17', 'Sleep | 8:00 PM–10:30 PM · 2h 30m | Dec 17 | 8:00 PM'])
        await page.wait_for_timeout(2700)
        await page.fill('#historyFrom', '2026-12-20'); await page.dispatch_event('#historyFrom', 'change'); await page.wait_for_timeout(150)
        check('history dates: From after To is refused', [await t('toast'), await t('historyDatesLabel')], ['The From date is after the To date.', 'Dec 17'])
        await page.click('#historyDatesClear'); await page.wait_for_timeout(150)
        check('history dates: Clear goes back to the recent entries', [await t('historyDatesLabel'), await t('historyDatesToggle'), (await rows())[0].split(' | ')[-2]], ['', 'Choose dates', 'Today'])
        if shots: await page.screenshot(path=f'{shots}/history.png')
        check('page 3: no script errors', page.errs, [])
        await page.context.close()

        # ---- 8b. diaper kinds are Pee, Poop and Both on the logging buttons and the edit sheet, and
        #          Pee pee, Poo poo, Poopy pee pee everywhere else; the database still gets Wet, Dirty, Both.
        #          The emojis show in three places only: a diaper row on Home, a diaper row in
        #          All history, and the Past 24 hours cards in the Diapers section of Insights.
        emoji_outside = """(() => { const out = [], w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
          for (let n; (n = w.nextNode()); ) if (/💦|💩/u.test(n.nodeValue) && !n.parentElement.closest('script, #timeline .tl-row, #historyList .history-row, #accBody-diaper .stat'))
            out.push(n.nodeValue.trim().slice(0, 40));
          const attrs = [...document.querySelectorAll('[aria-label], [title], option')].map(e => (e.getAttribute('aria-label') || '') + (e.getAttribute('title') || '') + (e.tagName === 'OPTION' ? e.textContent : '')).filter(x => /💦|💩/u.test(x));
          return out.concat(attrs.map(a => 'attr: ' + a.slice(0, 40))); })()"""
        page = await open_page(b, path, ROWS, NOW, BABIES)
        t = lambda i: page.inner_text('#' + i)
        await page.click('#diaperQuick'); await page.wait_for_timeout(100)
        check('diaper names: the three choices when logging', [await page.locator('#diaperTypes button').all_inner_texts(), await page.inner_text('#diaperTypes .selected')], [['Pee', 'Poop', 'Both'], 'Pee'])
        await page.click('#diaperTypes button:has-text("Poop")'); await page.click('#saveDiaper'); await page.wait_for_timeout(300)
        w = await page.evaluate('window.__writes[window.__writes.length - 1]')
        check('diaper names: saved under the same value as before', [await t('toast'), w['p']['type'], w['p']['details']], ['Diaper saved', 'Diaper', 'Dirty'])
        home = [flat(r) for r in await page.locator('#timeline .tl-row').all_inner_texts()]
        diapers = [r.split(' | ')[1] for r in home if 'pee' in r or 'Poo' in r]
        check('diaper names: Home timeline uses the long names', [home[0].split(' | ')[1], diapers[1:4], [r for r in home if 'diaper' in r.lower() or 'Wet' in r or 'Dirty' in r]],
              ['💩 Poo poo · Tester', ['💦 Pee pee · Alison', '💦 Pee pee · Alison', '💩💦 Poopy pee pee · Alison'], []])
        if shots: await page.screenshot(path=f'{shots}/home-diapers.png')
        await page.click('#diaperQuick'); await page.wait_for_timeout(150)
        check('diaper emojis: the buttons keep their size and stay on one line', await page.evaluate("[...document.querySelectorAll('#diaperTypes button')].map(b => [Math.round(b.getBoundingClientRect().height), b.scrollWidth <= b.clientWidth, getComputedStyle(b).fontSize])"),
              [[48, True, '16px']] * 3)
        if shots: await page.screenshot(path=f'{shots}/diaper-sheet.png')
        await page.click('#diaperModal [data-close]')
        await page.click('#historyLink'); await page.wait_for_timeout(150); await page.click('#historyFilters [data-history-filter="Diaper"]'); await page.wait_for_timeout(100)
        if shots: await page.screenshot(path=f'{shots}/history-diapers.png')
        check('diaper names: All history', [' | '.join(flat(r).split(' | ')[:2]) for r in (await page.locator('#historyList .history-row').all_inner_texts())[:5]],
              ['Diaper | 💩 Poo poo · Tester', 'Diaper | 💦 Pee pee · Alison', 'Diaper | 💦 Pee pee · Alison', 'Diaper | 💩💦 Poopy pee pee · Alison', 'Diaper | 💩 Poo poo · Alison'])
        check('diaper emojis: a history row keeps its icon, who logged it, and its time', flat(await page.inner_text('#historyList .history-row >> nth=1')) + ' | icon ' + str(await page.locator('#historyList .history-row >> nth=1 >> .ico').count()),
              'Diaper | 💦 Pee pee · Alison | Today | 12:00 PM | icon 1')
        await page.click('#historyFilters [data-history-filter="All"]'); await page.wait_for_timeout(100)
        check('diaper emojis: the same in the unfiltered list, and only on diaper rows', sorted(set(flat(r).split(' | ')[0] for r in await page.locator('#historyList .history-row').all_inner_texts() if '💦' in r or '💩' in r)), ['Diaper'])
        await page.click('#historyFilters [data-history-filter="Diaper"]'); await page.wait_for_timeout(100)
        await page.click('#historyList .history-row >> nth=0'); await page.wait_for_timeout(150)
        check('diaper names: the edit sheet opens on the right one', [await page.locator('#eventDiaper option').all_inner_texts(), await page.input_value('#eventDiaper'), await page.inner_text('#eventDiaper option:checked')],
              [['Pee', 'Poop', 'Both'], 'Dirty', 'Poop'])
        check('diaper emojis: none in the edit sheet or the logging sheet', await page.evaluate("[...document.querySelectorAll('#eventEditModal, #diaperModal')].map(m => /💦|💩/u.test(m.textContent))"), [False, False])
        await page.select_option('#eventDiaper', label='Both'); await page.click('#saveEventEdit'); await page.wait_for_timeout(300)
        w = await page.evaluate('window.__writes[window.__writes.length - 1]')
        check('diaper names: a correction saves the same value as before', [w['op'], w['p']['details'], flat(await page.inner_text('#timeline .tl-row >> nth=0')).split(' | ')[1]], ['update', 'Both', '💩💦 Poopy pee pee · Tester'])
        await page.wait_for_timeout(2700); await open_insights(page); await toggle(page, 'diaper')
        check('diaper emojis: the four Past 24 hours cards in Insights', (await tiles(page, 'diaper'))[1:], ['💦 Pee pee = 2', '💩 Poo poo = 1', '💩💦 Poopy pee pee = 2', 'Last change = just now (💩💦 Poopy pee pee · 4:16 PM)'])
        await page.click('[data-chart="diaperDays"] >> nth=6'); await page.wait_for_timeout(100)
        check('diaper emojis: none in the chart, its key, the day it shows, or the note', [await page.inner_text('#accBody-diaper .chart-tip'), flat(await page.inner_text('#accBody-diaper .legend')), await page.inner_text('#accBody-diaper > .fine'), await page.inner_text('#accSum-diaper'), (await cards(page))[1]],
              ['Thu, Dec 24 · 4 changes · 2 pee pee, 1 poo poo, 1 poopy pee pee', 'Pee pee | Poo poo | Poopy pee pee', 'A poopy pee pee is one change, counted once.', '5 changes in the past 24 hours', '5 | Diaper changes | Past 24 hours'])
        for key in ['sleep', 'weight', 'feed', 'med']: await toggle(page, key)
        await page.click('#insightsBack'); await page.click('#historyLink'); await page.wait_for_timeout(150)   # Home, History and every Insights section are now filled in
        check('diaper emojis: nowhere on the page outside those three places', await page.evaluate(emoji_outside), [])
        check('diaper emojis: and they are in all three', await page.evaluate("['#timeline .tl-row', '#historyList .history-row', '#accBody-diaper .stat'].map(s => [...document.querySelectorAll(s)].filter(e => /💦|💩/u.test(e.textContent)).length > 0)"), [True, True, True])
        check('page 3b: no script errors', page.errs, [])
        await page.context.close()

        # ---- 8c. a baby's age on Home (today is Fri Dec 25 2026):
        #          under 1 year: months, with weeks in brackets; 1 to 2 years: years and months, with
        #          the total months in brackets; 2 and up: years and months
        ages = [('2026-12-25', '0 months (0 weeks)'), ('2026-12-22', '0 months (0 weeks)'), ('2026-12-18', '0 months (1 week)'), ('2026-12-10', '0 months (2 weeks)'),
                ('2026-11-25', '1 month (4 weeks)'), ('2026-09-01', '3 months (16 weeks)'), ('2025-12-26', '11 months (52 weeks)'),
                ('2025-12-25', '1 year (12 months)'), ('2025-11-25', '1 year 1 month (13 months)'), ('2025-03-25', '1 year 9 months (21 months)'), ('2024-12-26', '1 year 11 months (23 months)'),
                ('2024-12-25', '2 years'), ('2024-04-02', '2 years 8 months'), ('', '')]
        page = await open_page(b, path, ROWS, NOW, '[' + ','.join(baby(f'kid{i}' if i else 'baby1', f'Kid {i}', dob) for i, (dob, _) in enumerate(ages)) + ']')
        got = []
        for i in range(len(ages)):
            await page.click(f'#babyTabs .baby-tab >> nth={i}'); await page.wait_for_timeout(120)
            got.append(await page.inner_text('#summaryAge'))
        check('age: by birthday, from a newborn to a two-year-old', list(zip([d for d, _ in ages], got)), ages)
        check('age: no birthday set, no age shown', flat(await page.inner_text('.strip-who')), 'Kid 13')
        check('page 3c: no script errors', page.errs, [])
        await page.context.close()
        # the two real cases, on the narrowest phone
        page = await open_page(b, path, ROWS, NOW, '[' + baby('baby1', 'Clark', '2026-12-10') + ',' + baby('baby2', 'Malcolm', '2025-03-25') + ']', size=(320, 568))
        one_line = "(() => { const a = document.getElementById('summaryAge'); return [document.querySelector('.strip-who').innerText.replace(/\\s*\\n\\s*/g, ' | '), a.getClientRects().length, document.documentElement.scrollWidth <= innerWidth]; })()"
        check('age: a newborn, beside the name, on one line', await page.evaluate(one_line), ['Clark | 0 months (2 weeks)', 1, True])
        if shots: await page.screenshot(path=f'{shots}/age-newborn.png')
        await page.click('#babyTabs .baby-tab >> nth=1'); await page.wait_for_timeout(200)
        check('age: a one-year-old, beside the name, on one line', await page.evaluate(one_line), ['Malcolm | 1 year 9 months (21 months)', 1, True])
        if shots: await page.screenshot(path=f'{shots}/age-toddler.png')
        check('page 3c: no script errors', page.errs, [])
        await page.context.close()

        # ---- 9. nothing logged at all: clean empty states, no made-up numbers
        page = await open_page(b, path, '[]', NOW, '[' + baby('baby1', 'Clark', '2026-12-10') + ']')
        await open_insights(page)
        for key in ['sleep', 'weight', 'feed', 'diaper', 'med']: await toggle(page, key)
        check('empty: nothing is tracked, so nothing is called asleep or awake', (await glance(page))[0][1:4], ['Time asleep 0m', 'Time awake 0m', 'Asleep: 0.0% | Not tracked: 100.0% | Awake: 0.0%'])
        check('empty: every section says so plainly', [flat(await page.inner_text(f'#accBody-{k} .empty-note >> nth=-1')) for k in ['sleep', 'weight', 'feed', 'diaper', 'med']], [
            'Nothing was logged in these days yet.', "No weight recorded yet. Add Clark's first weigh-in to start the growth chart.",
            'No feeds were logged in these days.', 'No diaper changes were logged in these days.', 'No medicine was recorded since Dec 18.'])
        check('empty: no charts', await page.locator('#insightsPage .plot').count(), 0)
        check('page 4: no script errors', page.errs, [])
        await page.context.close()

        # ---- 10. a long history: every one of the 30 days is counted from all of its entries
        page = await open_page(b, path, LONG_ROWS, NOW, '[' + baby('baby1', 'Clark', '2026-11-10') + ']')
        check('long history: the test really has more than the app keeps on hand', [await page.evaluate('window.__rows.length') > 1300, await page.locator('#timeline .tl-row').count() < 250], [True, True])
        await open_insights(page, 600); await page.click('#insRange [data-range="30"]'); await toggle(page, 'sleep'); await toggle(page, 'diaper')
        check('long history: read from the database a page at a time', await page.evaluate("window.__queries.filter(q => q.t === 'events' && q.rng).map(q => q.rng[0])"), [0, 1000])
        days = await bars('sleepDays')
        check('long history: 30 full days, each with its whole sleep', [len(days), days[0], days[27], sum('13h 00m asleep · 11h 00m awake' in d for d in days), (await tiles(page, 'sleep'))[2]],
              [30, 'Wed, Nov 25 · 13h 00m asleep · 11h 00m awake', 'Tue, Dec 22 · 14h 00m asleep · 10h 00m awake', 29, 'Average sleep per day = 13h 02m (over 30 full days)'])
        check('long history: nothing is marked "not tracked"', [await page.locator('#accBody-sleep .c-na').count(), (await glance(page))[0][3]], [0, 'Asleep: 55.3% | Awake: 44.7%'])
        check('long history: a busy day is counted in full', [(await cards(page))[1], (await bars('diaperDays'))[0], (await bars('diaperDays'))[-1]],
              ['24 | Diaper changes | Past 24 hours', 'Wed, Nov 25 · 24 changes · 22 pee pee, 1 poo poo, 1 poopy pee pee', 'Thu, Dec 24 · 24 changes · 22 pee pee, 1 poo poo, 1 poopy pee pee'])
        await page.click('#insightsBack'); await page.click('#historyLink'); await page.wait_for_timeout(150)
        check('long history: All history says the list is the recent part, and how to see more', [await page.locator('#historyList .history-row').count(), await page.inner_text('#historyNote')],
              [250, 'Showing the most recent 250 entries. Choose dates to see older ones.'])
        check('page 5: no script errors', page.errs, [])
        await page.context.close()

        # ---- 11. fits a small phone, a large phone, a tablet and a desktop with everything open
        for name, size in [('small phone', (320, 568)), ('phone', (375, 667)), ('large phone', (430, 932)), ('tablet', (820, 1180)), ('desktop', (1280, 800))]:
            page = await open_page(b, path, ROWS, NOW, BABIES, size=size)
            await open_insights(page)
            for key in ['sleep', 'weight', 'feed', 'diaper', 'med']: await toggle(page, key)
            await page.click('#insRange [data-range="30"]'); await page.wait_for_timeout(150)
            fit = await page.evaluate("""(() => { const s = document.getElementById('insightsScroll'), w = innerWidth;
              const wide = [...document.querySelectorAll('#insightsPage *')].filter(e => { const r = e.getBoundingClientRect(); return r.width > 0 && (r.right > w + 0.5 || r.left < -0.5); }).map(e => e.className || e.tagName).slice(0, 4);
              const small = [...document.querySelectorAll('#insightsPage button')].filter(e => !e.closest('.plot, .tline') && e.offsetParent && (e.getBoundingClientRect().height < 36)).map(e => e.className || e.id);
              return [document.documentElement.scrollWidth <= w, s.scrollWidth <= s.clientWidth, wide, small]; })()""")
            check(f'{name} {size[0]}px: no sideways scrolling, nothing off the edge, buttons big enough to tap', fit, [True, True, [], []])
            if shots and name in ('desktop', 'tablet'):
                await page.evaluate("document.getElementById('insightsScroll').scrollTop = 0"); await page.screenshot(path=f'{shots}/{name}.png')
            check(f'{name}: no script errors', page.errs, [])
            await page.context.close()
        await b.close()
    print('\n' + ('ALL PASS' if not failed else f'{len(failed)} FAILED: ' + '; '.join(failed)))
    sys.exit(1 if failed else 0)

asyncio.run(run(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None))
