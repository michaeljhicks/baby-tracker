"""Checks for the numbers at the top of Insights (sleep over the past 24 hours and
yesterday, and the three 24-hour counts) and for weight history.

Uses a fake database, so nothing real is read or written.
Run: python3 tests/sleep_days_and_weight_check.py $(pwd)/index.html [folder for screenshots]
Needs: pip install playwright, and Chrome at /usr/bin/google-chrome
"""
import asyncio, sys
from playwright.async_api import async_playwright
from harness import check, failed, open_page, open_insights, glance, cards, tiles, summary, toggle, baby

# Two days of sleep, Denver time (UTC-7). Now is Fri Dec 25, 4:16 PM.
#   Dec 24: the first sleep started Dec 23 at 10:00 PM, the last one ran past midnight
#           to 2:00 AM, and one entry (6:00-7:00 PM) sits inside another. By hand:
#           3h00 + 3h30 + 2h30 + 2h30 + 2h50 + 1h52 + 2h26 = 18h 38m asleep, 5h 22m awake.
#   Past 24 hours (Dec 24 4:16 PM to Dec 25 4:16 PM): 44m (the end of a nap that began
#           2:10 PM) + 1h52 + 4h26 + 3h35 + 2h00 + 2h11 + 2h03 + 26m (still asleep since
#           3:50 PM) = 17h 17m asleep, 6h 43m awake.
#   One sleep is dated tonight at 11:00 PM (in the future) and must not count.
#   Feeds, diapers and medicine: the 24 hours begin at 4:16 PM by the clock, so the bottle
#   logged at 4:15:30 PM yesterday and the 3:00 PM diaper are out, and the 4:16 PM bottle,
#   the 11:00 PM diaper and the 3:00 AM medicine are in.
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
  R('f0','Feed','2026-12-24T23:15:30Z',{amount:3,unit:'oz',feed_kind:'Liquid'}),
  R('f2','Feed','2026-12-24T23:16:00Z',{amount:2.5,unit:'oz',feed_kind:'Liquid'}),
  R('d2','Diaper','2026-12-25T06:00:00Z',{details:'Wet'}),
  R('m1','Medicine','2026-12-25T10:00:00Z',{medicine:'Vitamin D',amount:1,unit:'mL'}),
]"""
# One bottle at 10:00 PM on Dec 24 and nothing else, ever: tracking began then.
ONE_FEED = r"""[ R('f1','Feed','2026-12-25T05:00:00Z',{amount:2,unit:'oz',feed_kind:'Liquid'}) ]"""
# The clocks go forward on Sun Mar 14 2027, so that day is 23 hours long.
# One sleep from midnight to 6:00 AM that morning lasts 5 hours, not 6.
SPRING_FORWARD = r"""[
  R('f1','Feed','2027-03-13T20:00:00Z',{amount:2,unit:'oz',feed_kind:'Liquid'}),
  S('s1','2027-03-14T07:00:00Z','2027-03-14T12:00:00Z'),
]"""

CLARK = baby('baby1', 'Clark', '2026-12-01')
MALCOLM = baby('baby2', 'Malcolm', '2025-04-02')
MALCOLM_WEIGHTS = """[
  {id:'m1',family_id:'fam',baby_id:'baby2',weighed_on:'2026-06-01',weight_oz:352,recorded_by:'Alison',created_at:'2026-06-01T18:00:00Z'},
  {id:'m2',family_id:'fam',baby_id:'baby2',weighed_on:'2026-11-30',weight_oz:387,recorded_by:'Michael',created_at:'2026-11-30T18:00:00Z'},
]"""

async def run(path, shots):
    async with async_playwright() as pw:
        b = await pw.chromium.launch(executable_path='/usr/bin/google-chrome', args=['--no-sandbox'])

        # ---- 1. Sleep at a glance and the 24-hour counts, Fri Dec 25 at 4:16 PM Denver
        page = await open_page(b, path, TWO_DAYS, '2026-12-25T23:16:00Z', f'[{CLARK}]')
        await open_insights(page)
        check('glance: the past 24 hours, then yesterday', await glance(page), [
            ['PAST 24 HOURS Rolling | Dec 24, 4:16 PM – Dec 25, 4:16 PM', 'Time asleep 17h 17m', 'Time awake 6h 43m',
             'Asleep: 72.0% | Awake: 28.0%', ['asleep 72', 'awake 28']],
            ['YESTERDAY Calendar day | Thursday, Dec 24', 'Time asleep 18h 38m', 'Time awake 5h 22m',
             'Asleep: 77.6% | Awake: 22.4%', ['asleep 77', 'awake 22']]])
        check('glance: says what "awake" means', await page.inner_text('#insGlance > .fine'),
              'Awake means no sleep was logged for that time. It is not checked any other way.')
        check('counts: feeds, diapers and medicine cover the same 24 hours', await cards(page),
              ['2 | Feeds | Past 24 hours', '2 | Diaper changes | Past 24 hours', '1 | Medication doses | Past 24 hours'])
        if shots: await page.screenshot(path=f'{shots}/insights-top.png')
        # an hour later, still asleep: the 24 hours slide along (the 44m drops out, the open
        # sleep gains 60m, the 4:16 PM bottle is now too old), yesterday does not move
        await page.clock.fast_forward('01:00:00'); await page.wait_for_timeout(100)
        blocks = await glance(page)
        check('glance: the 24 hours slide along while Insights is open', blocks[0][:4],
              ['PAST 24 HOURS Rolling | Dec 24, 5:16 PM – Dec 25, 5:16 PM', 'Time asleep 17h 33m', 'Time awake 6h 27m', 'Asleep: 73.1% | Awake: 26.9%'])
        check('glance: yesterday stays put', blocks[1][1:4], ['Time asleep 18h 38m', 'Time awake 5h 22m', 'Asleep: 77.6% | Awake: 22.4%'])
        check('counts: the 4:16 PM bottle has dropped out', (await cards(page))[0], '1 | Feeds | Past 24 hours')
        # ending the sleep that crossed midnight an hour earlier (1:00 AM, not 2:00 AM) takes
        # an hour off the past 24 hours and leaves yesterday alone
        await page.click('#insightsBack'); await page.click('#historyLink'); await page.wait_for_timeout(150)
        await page.click('#historyList .history-row:has-text("9:34 PM")'); await page.fill('#sleepEnd', '2026-12-25T01:00'); await page.click('#saveSleepEdit'); await page.wait_for_timeout(300)
        await open_insights(page)
        blocks = await glance(page)
        check('glance: an edit shows up at once', [blocks[0][1:3], blocks[1][1:3]],
              [['Time asleep 16h 33m', 'Time awake 7h 27m'], ['Time asleep 18h 38m', 'Time awake 5h 22m']])
        check('sleep page: no script errors', page.errs, [])
        await page.context.close()

        # ---- 2. tracking began last night at 10:00 PM; now it is just after midnight
        page = await open_page(b, path, ONE_FEED, '2026-12-25T07:00:20Z', f'[{CLARK}]')  # 12:00 AM Denver
        await open_insights(page)
        check('not tracked: time before the first entry is not called awake', await glance(page), [
            ['PAST 24 HOURS Rolling | Dec 24, 12:00 AM – Dec 25, 12:00 AM', 'Time asleep 0m', 'Time awake 2h 00m',
             'Asleep: 0.0% | Not tracked: 91.7% | Awake: 8.3%', ['awake 8', 'na 91']],
            ['YESTERDAY Calendar day | Thursday, Dec 24', 'Time asleep 0m', 'Time awake 2h 00m',
             'Asleep: 0.0% | Not tracked: 91.7% | Awake: 8.3%', ['awake 8', 'na 91']]])
        check('not tracked: said in words too', await page.inner_text('#insGlance .sleep-day .fine >> nth=0'),
              'Not tracked: 22h 00m before the first entry was logged.')
        check('midnight: last night\'s 10:00 PM bottle still counts', (await cards(page))[0], '1 | Feeds | Past 24 hours')
        await page.clock.fast_forward('06:30:00'); await page.wait_for_timeout(100)
        check('6:30 AM: it still counts (no morning reset)', (await cards(page))[0], '1 | Feeds | Past 24 hours')
        await page.clock.fast_forward('15:29:50'); await page.wait_for_timeout(100)
        check('10:00 PM: 24 hours on, it is still inside', [(await glance(page))[0][0], (await cards(page))[0]],
              ['PAST 24 HOURS Rolling | Dec 24, 10:00 PM – Dec 25, 10:00 PM', '1 | Feeds | Past 24 hours'])
        await page.clock.fast_forward('01:00'); await page.wait_for_timeout(100)
        check('10:01 PM: now it has dropped out', [(await glance(page))[0][0], (await cards(page))[0]],
              ['PAST 24 HOURS Rolling | Dec 24, 10:01 PM – Dec 25, 10:01 PM', '0 | Feeds | Past 24 hours'])
        check('midnight page: no script errors', page.errs, [])
        await page.context.close()

        # ---- 3. the day the clocks go forward is 23 hours long
        page = await open_page(b, path, SPRING_FORWARD, '2027-03-15T15:00:00Z', f'[{CLARK}]')  # Mon 9:00 AM daylight time
        await open_insights(page)
        blocks = await glance(page)
        check('clock change: yesterday adds up to 23 hours, and the sleep to 5', blocks[1][:4],
              ['YESTERDAY Calendar day | Sunday, Mar 14', 'Time asleep 5h 00m', 'Time awake 18h 00m', 'Asleep: 21.7% | Awake: 78.3%'])
        check('clock change: the past 24 hours are still 24', blocks[0][:3],
              ['PAST 24 HOURS Rolling | Mar 14, 9:00 AM – Mar 15, 9:00 AM', 'Time asleep 0m', 'Time awake 24h 00m'])
        check('clock-change page: no script errors', page.errs, [])
        await page.context.close()

        # ---- 4. weight history
        page = await open_page(b, path, TWO_DAYS, '2026-12-25T23:16:00Z', f'[{CLARK},{MALCOLM}]', weights=MALCOLM_WEIGHTS)
        t = lambda i: page.inner_text('#' + i)
        val = lambda i: page.input_value('#' + i)
        weight_writes = lambda: page.evaluate("window.__writes.filter(w => w.t === 'weights')")
        await open_insights(page)
        check('weight: collapsed, says nothing is recorded', [await summary(page, 'weight'), await page.get_attribute('[data-acc="weight"]', 'aria-expanded')],
              ['No weight recorded yet', 'false'])
        await toggle(page, 'weight')
        check('weight: an empty state, not made-up numbers', [await page.inner_text('#accBody-weight .empty-note'), await tiles(page, 'weight')],
              ["No weight recorded yet. Add Clark's first weigh-in to start the growth chart.", []])
        await page.click('#recordWeight'); await page.wait_for_timeout(100)
        check('weight: the sheet opens over Insights', [await page.locator('#weightModal.open').count(), await page.locator('#insightsPage.open').count(), await t('weightTitle'), await t('weightNote')],
              [1, 1, "Record Clark's weight", 'Enter the weight from the most recent weigh-in.'])
        check('weight: starts empty, dated today, no Delete', [await val('weightLb'), await val('weightOz'), await val('weightDate'), await page.get_attribute('#weightDate', 'max'), await page.get_attribute('#weightDate', 'min'), await page.is_visible('#deleteWeight')],
              ['', '', '2026-12-25', '2026-12-25', '2026-12-01', False])
        if shots: await page.screenshot(path=f'{shots}/weight-sheet.png')
        async def save(lb, oz, day):
            await page.wait_for_timeout(2700)
            if not await page.locator('#weightModal.open').count():
                await page.click('#recordWeight'); await page.wait_for_timeout(100)
            await page.fill('#weightLb', lb); await page.fill('#weightOz', oz); await page.fill('#weightDate', day)
            await page.click('#saveWeight'); await page.wait_for_timeout(300)
            return await t('toast')
        check('weight: both boxes empty', await save('', '', '2026-12-25'), 'Enter the pounds and ounces.')
        check('weight: 16 ounces is a pound', await save('8', '16', '2026-12-25'), 'Ounces must be between 0 and 15.9.')
        check('weight: half a pound is ounces', await save('8.5', '0', '2026-12-25'), 'Pounds must be a whole number.')
        check('weight: zero', await save('0', '0', '2026-12-25'), 'Enter a weight above zero.')
        check('weight: a future date', await save('8', '6', '2026-12-26'), 'The date weighed cannot be in the future.')
        check('weight: a date before the birthday', await save('8', '6', '2026-11-30'), 'That date is before Clark was born. Check the date.')
        check('weight: nothing written by any of those', await weight_writes(), [])
        await page.fill('#weightDate', '2026-12-01')
        check('weight: a weigh-in dated on the birthday is the birth weight', await t('weightNote'),
              'Enter the weight from the most recent weigh-in. This date is the birthday, so it will show as the birth weight.')
        check('weight: birth weight saved', await save('7', '10', '2026-12-01'), 'Weight saved · 7 lb 10 oz')
        w = (await weight_writes())[0]
        check('weight: kept as one number of ounces, for this baby, by this person',
              [w['op'], {k: w['p'].get(k) for k in ['family_id', 'baby_id', 'weighed_on', 'weight_oz', 'recorded_by', 'recorded_by_user_id']}, len(w['p']['id']) > 10],
              ['insert', {'family_id': 'fam', 'baby_id': 'baby1', 'weighed_on': '2026-12-01', 'weight_oz': 122, 'recorded_by': 'Tester', 'recorded_by_user_id': 'u1'}, True])
        check('weight: one weigh-in shows the weight but no line yet', [await summary(page, 'weight'), await page.locator('#accBody-weight .wplot').count(), await page.inner_text('#accBody-weight .empty-note')],
              ['7 lb 10 oz · Dec 1', 0, 'One weigh-in so far. Add another to see the growth line.'])
        check('weight: a second weigh-in', await save('8', '6.5', '2026-12-22'), 'Weight saved · 8 lb 6.5 oz')
        check('weight: the first one is still there (nothing overwritten)', await page.evaluate("window.__weights.filter(w => w.baby_id === 'baby1').map(w => w.weighed_on + ':' + w.weight_oz)"),
              ['2026-12-01:122', '2026-12-22:134.5'])
        check('weight: the tiles', await tiles(page, 'weight'), [
            'Latest weight = 8 lb 6.5 oz (Dec 22 · 3 days ago)',
            'Birth weight = 7 lb 10 oz (Dec 1)',
            'Change since birth = +12.5 oz (over 21 days)',
            'Change since previous = +12.5 oz (since Dec 1)',
            'Average change per day = +0.6 oz (Dec 1 to Dec 22)',
            'Days since last weigh-in = 3 (Dec 22)'])
        check('weight: the header follows', await summary(page, 'weight'), '8 lb 6.5 oz · Dec 22')
        check('weight: the chart has one dot per weigh-in and starts on the latest', [await page.locator('#accBody-weight .pt').count(), await page.inner_text('#accBody-weight .chart-tip')],
              [2, 'Dec 22 · 8 lb 6.5 oz · +12.5 oz since Dec 1'])
        await page.click('#accBody-weight .pt >> nth=0'); await page.wait_for_timeout(100)
        check('weight: tapping a dot shows that weigh-in', await page.inner_text('#accBody-weight .chart-tip'), 'Dec 1 · 7 lb 10 oz')
        check('weight: a third, today', await save('8', '8', '2026-12-25'), 'Weight saved · 8 lb 8 oz')
        check('weight: the tiles move on', (await tiles(page, 'weight'))[0:1] + (await tiles(page, 'weight'))[3:], [
            'Latest weight = 8 lb 8 oz (Dec 25 · today)',
            'Change since previous = +1.5 oz (since Dec 22)',
            'Average change per day = +0.5 oz (Dec 22 to Dec 25)',
            'Days since last weigh-in = Today'])
        rows = lambda: page.evaluate("[...document.querySelectorAll('#accBody-weight .recs .rec')].map(r => r.innerText.replace(/\\s*\\n\\s*/g, ' | '))")
        check('weight: the full history, newest first', await rows(), [
            '8 lb 8 oz | +1.5 oz | Dec 25 · Tester | Correct ›',
            '8 lb 6.5 oz | +12.5 oz | Dec 22 · Tester | Correct ›',
            '7 lb 10 oz | First entry | Dec 1 · birth weight · Tester | Correct ›'])
        if shots:
            await page.set_viewport_size({'width': 375, 'height': 1900}); await page.wait_for_timeout(2700)
            await page.locator('.acc[data-section="weight"]').screenshot(path=f'{shots}/weight-section.png')
            await page.set_viewport_size({'width': 375, 'height': 667})
        # correct the Dec 22 weigh-in
        await page.wait_for_timeout(2700); await page.click('#accBody-weight .rec >> nth=1'); await page.wait_for_timeout(100)
        check('correct: opens that entry', [await t('weightTitle'), await t('weightNote'), await val('weightLb'), await val('weightOz'), await val('weightDate'), await page.is_visible('#deleteWeight'), await t('saveWeight')],
              ['Correct weight', 'Fix the weight or the date of this entry.', '8', '6.5', '2026-12-22', True, 'Save Correction'])
        await page.fill('#weightOz', '7'); await page.click('#saveWeight'); await page.wait_for_timeout(300)
        w = (await weight_writes())[-1]
        check('correct: changes that entry only', [await t('toast'), w['op'], w['id'] == (await weight_writes())[1]['p']['id'], w['p'], (await rows())[1]],
              ['Weight corrected · 8 lb 7 oz', 'update', True, {'weighed_on': '2026-12-22', 'weight_oz': 135}, '8 lb 7 oz | +13 oz | Dec 22 · Tester | Correct ›'])
        # delete today's weigh-in
        await page.wait_for_timeout(2700); await page.click('#accBody-weight .rec >> nth=0'); await page.wait_for_timeout(100)
        await page.click('#deleteWeight'); await page.wait_for_timeout(300)
        check('delete: removes that entry only', [await t('toast'), (await weight_writes())[-1]['op'], await summary(page, 'weight'), len(await rows())],
              ['Weigh-in deleted', 'delete', '8 lb 7 oz · Dec 22', 2])
        # the other baby has their own
        await page.click('#insightsBabies [data-baby="baby2"]'); await page.wait_for_timeout(500)
        check('other baby: their own weights, none of Clark\'s', [await page.inner_text('#insightsTitle'), await summary(page, 'weight'), (await tiles(page, 'weight'))[:4], await rows()], [
            "Malcolm's Insights", '24 lb 3 oz · Nov 30',
            ['Latest weight = 24 lb 3 oz (Nov 30 · 25 days ago)', 'Birth weight = Not recorded (Add a weigh-in dated on the birthday)',
             'Change since birth = —', 'Change since previous = +2 lb 3 oz (since Jun 1)'],
            ['24 lb 3 oz | +2 lb 3 oz | Nov 30 · Michael | Correct ›', '22 lb 0 oz | First entry | Jun 1 · Alison | Correct ›']])
        check('weight page: no script errors', page.errs, [])
        await page.context.close()

        # ---- 5. the weight history table has not been added to the database yet
        page = await open_page(b, path, TWO_DAYS, '2026-12-25T23:16:00Z', '[' + baby('baby1', 'Clark', '2026-12-01', ",weight_lb:8,weight_oz:8,weighed_on:'2026-12-25'") + ']', weights_table=False)
        await open_insights(page); await toggle(page, 'weight')
        check('no table: the one saved weight still shows', [await summary(page, 'weight'), (await tiles(page, 'weight'))[0], await page.inner_text('#accBody-weight .empty-note >> nth=0')],
              ['8 lb 8 oz · Dec 25', 'Latest weight = 8 lb 8 oz (Dec 25 · today)',
               'Weight history needs a one-time database update before more weigh-ins can be added: run db/weight_history.sql in Supabase.'])
        await page.click('#recordWeight'); await page.wait_for_timeout(200)
        check('no table: Record Weight says why, writes nothing', [await page.inner_text('#toast'), await page.locator('#weightModal.open').count(), await page.evaluate('window.__writes.length')],
              ['Weight history is not set up yet. Run db/weight_history.sql in Supabase first.', 0, 0])
        check('no table: the sleep numbers are unaffected', (await glance(page))[1][1:3], ['Time asleep 18h 38m', 'Time awake 5h 22m'])
        check('no-table page: no script errors', page.errs, [])
        await b.close()
    print('\n' + ('ALL PASS' if not failed else f'{len(failed)} FAILED: ' + '; '.join(failed)))
    sys.exit(1 if failed else 0)

asyncio.run(run(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None))
