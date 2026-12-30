"""Checks for breastfeeding session types (Brief, Light, Substantial, Extended): the Feed
pop-up, what is saved, Home and All history, the edit sheet, and entries logged by size
before the session types existed.

Uses a fake database, so nothing real is read or written.
Run: python3 tests/nursing_sessions_check.py $(pwd)/index.html [folder for screenshots]
Needs: pip install playwright, and Chrome at /usr/bin/google-chrome
"""
import asyncio, sys
from playwright.async_api import async_playwright
from harness import check, failed, open_page, open_insights, toggle, tiles, baby, utc

# Clark, Thu Dec 24, 10:34 AM. Two entries from before the session types: breast milk logged
# as Medium at 8:00 AM, and a 3 oz bottle at 9:00 AM.
ROWS = '[' + ','.join([
    f"R('old1','Feed','{utc('2026-12-24', '8:00 AM')}',{{feed_kind:'Breast',meal_size:'Medium'}})",
    f"R('b1','Feed','{utc('2026-12-24', '9:00 AM')}',{{feed_kind:'Liquid',amount:3,unit:'oz'}})",
]) + ']'
NOW = '2026-12-24T17:34:00Z'
KEYS = ['feed_kind', 'nursing_session', 'meal_size', 'meal_notes', 'amount', 'unit']
MISSING = 'absent'  # the write did not send this column at all

async def run(path, shots):
    async with async_playwright() as pw:
        b = await pw.chromium.launch(executable_path='/usr/bin/google-chrome', args=['--no-sandbox'])
        page = await open_page(b, path, ROWS, NOW, '[' + baby('baby1', 'Clark', '2026-12-10') + ']', size=(390, 844))
        flat = lambda s: ' | '.join(x.strip() for x in s.split('\n') if x.strip())
        last = lambda: page.evaluate(f"(() => {{ const w = window.__writes[window.__writes.length - 1]; return [w.op, ...{KEYS!r}.map(k => k in w.p ? w.p[k] : '{MISSING}')]; }})()")
        writes = lambda: page.evaluate('window.__writes.length')
        toast = lambda: page.inner_text('#toast')
        # each option as [name, description, bars lit, picked?]
        opts = lambda box: page.evaluate("""box => [...document.querySelectorAll('#' + box + ' .nurse-opt')].map(o =>
            [o.querySelector('b').innerText, o.querySelector('small').innerText, o.querySelectorAll('.sig i.on').length + ' of ' + o.querySelectorAll('.sig i').length, o.classList.contains('selected'), o.getAttribute('aria-checked')])""", box)
        # the lit bars of every icon inside one element, e.g. [3]
        lit = lambda sel: page.evaluate("sel => [...document.querySelectorAll(sel + ' .sig')].map(s => s.querySelectorAll('i.on').length)", sel)
        settle = lambda: page.wait_for_timeout(2800)  # let the toast go

        # ---- 1. the Feed pop-up
        await page.click('#feedQuick'); await page.click('[data-feed-kind="Breast"]')
        check('pop-up: breast milk shows the Breastfeeding Session section, not sizes or ounces',
              [await page.inner_text('#nursingLabel'), await page.inner_text('#nursingFields .hint'), await page.is_visible('#mealSizes'), await page.is_visible('#liquidFeedFields'), await page.is_visible('#mealNotes')],
              ['BREASTFEEDING SESSION', 'How would you describe this feeding?', False, False, False])
        check('pop-up: four options, each with its description and one more bar lit than the last; none picked', await opts('nursingSessions'), [
            ['Brief', 'A short session with limited active nursing', '1 of 4', False, 'false'],
            ['Light', 'Some active nursing, less than usual', '2 of 4', False, 'false'],
            ['Substantial', 'Sustained, active nursing', '3 of 4', False, 'false'],
            ['Extended', 'Prolonged, active nursing', '4 of 4', False, 'false']])
        check('pop-up: the bars get taller, the options stack, and each is a comfortable tap', await page.evaluate("""() => {
            const o = [...document.querySelectorAll('#nursingSessions .nurse-opt')].map(x => x.getBoundingClientRect()),
              h = [...document.querySelectorAll('#nursingSessions .nurse-opt:first-child .sig i')].map(i => Math.round(i.getBoundingClientRect().height));
            return [h.every((x, i) => !i || x > h[i - 1]), o.every((r, i) => !i || r.top >= o[i - 1].bottom), o.every(r => r.height >= 48), o.every(r => r.right <= innerWidth)]; }"""),
              [True, True, True, True])
        if shots: await page.screenshot(path=f'{shots}/nursing-popup.png')
        before = await writes()
        await page.click('#saveFeed'); await page.wait_for_timeout(200)
        check('pop-up: nothing saves until a type is picked', [await toast(), await writes() - before, await page.is_visible('#feedModal .modal')],
              ['Choose how the breastfeeding session went.', 0, True])
        await page.click('[data-nursing="Light"]'); await page.click('[data-nursing="Substantial"]')
        check('pop-up: tapping picks one, and only one', [o[0] for o in await opts('nursingSessions') if o[3]], ['Substantial'])
        if shots: await page.screenshot(path=f'{shots}/nursing-picked.png')
        await page.click('#saveFeed'); await page.wait_for_timeout(300)
        check('saved: the type goes in nursing_session; no size, no ounces', [await toast(), await last()],
              ['Breast milk saved', ['upsert', 'Breast', 'Substantial', None, None, None, None]])

        # ---- 2. Home and All history
        rows = lambda: page.evaluate("[...document.querySelectorAll('#timeline .tl-row')].map(r => r.innerText.replace(/\\s*\\n\\s*/g, ' | '))")
        check('home: the timeline names the type', (await rows())[0], '10:34 AM | Breast milk, substantial · Tester')
        check('home: its icon has three bars lit; the earlier Medium entry and the bottle have no icon',
              [await lit('#timeline .tl-row:nth-of-type(1)'), (await rows())[2], await lit('#timeline .tl-row:nth-of-type(3)'), await lit('#timeline .tl-row:nth-of-type(2)')],
              [[3], '8:00 AM | Breast milk, medium · Alison', [], []])
        check('home: the Feed panel lists it the same way, newest last',
              [await page.locator('#feedTodayList .panel-event').all_inner_texts(), await lit('#feedTodayList .panel-event:last-child'), await lit('#feedTodayList .panel-event:first-child')],
              [['🤱 Breast milk · Medium8:00 AM', '🍼 3 oz9:00 AM', '🤱 Breast milk · Substantial10:34 AM'], [3], []])
        if shots: await settle(); await page.screenshot(path=f'{shots}/nursing-home.png')
        await page.click('#historyLink'); await page.wait_for_timeout(150)
        hist = lambda: page.evaluate("[...document.querySelectorAll('#historyModal .history-row')].map(r => r.querySelector('.history-name').innerText + ' | ' + r.querySelector('.history-detail').innerText.trim())")
        check('history: the new entry by type, the earlier one still by the size it was logged with',
              [await hist(), await lit('#historyModal .history-row:nth-of-type(1)'), await lit('#historyModal .history-row:nth-of-type(3)')],
              [['Breast milk | Substantial · Tester', 'Bottle | 3 oz · Alison', 'Breast milk | Medium · Alison'], [3], []])
        if shots: await page.screenshot(path=f'{shots}/nursing-history.png')

        # ---- 3. editing
        await page.click('#historyModal .history-row >> nth=0'); await page.wait_for_timeout(150)
        check('edit: opens on the saved type, with the same four options', [await page.input_value('#eventFeedKind'), [o[0] for o in await opts('eventNursingSessions')], [o[0] for o in await opts('eventNursingSessions') if o[3]], await page.is_visible('#eventMealSize'), await page.is_visible('#eventNursingEarlier')],
              ['Breast', ['Brief', 'Light', 'Substantial', 'Extended'], ['Substantial'], False, False])
        if shots: await page.screenshot(path=f'{shots}/nursing-edit.png')
        await page.click('#eventNursingSessions [data-nursing="Extended"]'); await page.click('#saveEventEdit'); await page.wait_for_timeout(300)
        check('edit: a different type saves', await last(), ['update', 'Breast', 'Extended', None, None, None, None])
        await settle()
        await page.click('#timeline .tl-row:has-text("Breast milk, medium")'); await page.wait_for_timeout(150)
        check('earlier entry: the edit sheet says how it was logged and picks nothing for it', [await page.inner_text('#eventNursingEarlier'), [o[0] for o in await opts('eventNursingSessions') if o[3]]],
              ['Logged as Medium, before session types. It stays that way unless you pick one.', []])
        await page.click('#saveEventEdit'); await page.wait_for_timeout(300)
        check('earlier entry: saving without picking keeps its size and sends no session type', await last(), ['update', 'Breast', MISSING, 'Medium', None, None, None])
        check('earlier entry: still reads as it was logged', (await rows())[2], '8:00 AM | Breast milk, medium · Alison')
        await settle()
        await page.click('#timeline .tl-row:has-text("Breast milk, extended")'); await page.wait_for_timeout(150)
        await page.select_option('#eventFeedKind', 'Liquid'); await page.fill('#eventFeedAmount', '2'); await page.click('#saveEventEdit'); await page.wait_for_timeout(300)
        check('edit: turning a session into a bottle clears its type', await last(), ['update', 'Liquid', None, None, None, 2, 'oz'])

        # ---- 4. bottle and solid food are as they were; the pop-up never remembers a type
        await settle(); await page.click('#feedQuick')
        check('pop-up: opens on breast milk again (the feed type is remembered) with nothing picked',
              [await page.inner_text('#feedKinds .selected'), [o[0] for o in await opts('nursingSessions') if o[3]]], ['Breast milk', []])
        await page.click('[data-feed-kind="Liquid"]')
        check('bottle: ounces only', [await page.is_visible('#feedAmount'), await page.is_visible('#nursingSessions'), await page.is_visible('#mealSizes')], [True, False, False])
        await page.fill('#feedAmount', '4'); await page.click('#saveFeed'); await page.wait_for_timeout(300)
        check('bottle: saves as before, without a session type', await last(), ['upsert', 'Liquid', MISSING, None, None, 4, 'oz'])
        await settle(); await page.click('#feedQuick'); await page.click('[data-feed-kind="Solid"]')
        check('solid food: Small, Medium and Large, Medium picked, notes offered',
              [await page.inner_text('#mealSizeLabel'), await page.locator('#mealSizes button').all_inner_texts(), await page.inner_text('#mealSizes .selected'), await page.is_visible('#mealNotes'), await page.is_visible('#nursingSessions')],
              ['MEAL SIZE', ['Small', 'Medium', 'Large'], 'Medium', True, False])
        await page.click('[data-meal-size="Large"]'); await page.fill('#mealNotes', 'Oats'); await page.click('#saveFeed'); await page.wait_for_timeout(300)
        check('solid food: saves as before, without a session type', await last(), ['upsert', 'Solid', MISSING, 'Large', 'Oats', None, None])

        # ---- 5. the database has not had db/nursing_sessions.sql run yet
        await settle()
        await page.evaluate("""() => { const then = Q.prototype.then; Q.prototype.then = function (res) {
            if (this.t === 'events' && this.op !== 'select' && this.p && 'nursing_session' in this.p)
              return res({ data: null, error: { code: 'PGRST204', message: "Could not find the 'nursing_session' column of 'events' in the schema cache" } });
            return then.call(this, res); }; }""")
        n = len(await rows())
        await page.click('#feedQuick'); await page.click('[data-feed-kind="Breast"]'); await page.click('[data-nursing="Brief"]'); await page.click('#saveFeed'); await page.wait_for_timeout(300)
        check('no column yet: a plain message says what to run, and the entry is not left on screen', [await toast(), len(await rows()) - n],
              ['Breastfeeding sessions need a one-time database update: run db/nursing_sessions.sql in Supabase.', 0])
        await settle(); await page.click('#feedQuick'); await page.click('[data-feed-kind="Liquid"]'); await page.click('#saveFeed'); await page.wait_for_timeout(300)
        check('no column yet: bottles still save', await toast(), 'Bottle saved')
        check('no script errors', page.errs, [])
        await page.context.close()

        # ---- 6. Insights on the first day of session types: two entries logged by size (Small at
        # 7:30 AM, Medium at 8:00 AM), a 3 oz bottle, then a Substantial and an Extended session.
        mixed = '[' + ','.join([
            f"R('o1','Feed','{utc('2026-12-24', '7:30 AM')}',{{feed_kind:'Breast',meal_size:'Small'}})",
            f"R('o2','Feed','{utc('2026-12-24', '8:00 AM')}',{{feed_kind:'Breast',meal_size:'Medium'}})",
            f"R('b1','Feed','{utc('2026-12-24', '9:00 AM')}',{{feed_kind:'Liquid',amount:3,unit:'oz'}})",
            f"R('n1','Feed','{utc('2026-12-24', '9:30 AM')}',{{feed_kind:'Breast',nursing_session:'Substantial'}})",
            f"R('n2','Feed','{utc('2026-12-24', '10:00 AM')}',{{feed_kind:'Breast',nursing_session:'Extended'}})",
        ]) + ']'
        page = await open_page(b, path, mixed, NOW, '[' + baby('baby1', 'Clark', '2026-12-10') + ']', size=(390, 844))
        await open_insights(page); await toggle(page, 'feed')
        check('insights: only the entries logged by size carry an estimate; sessions and bottles are not added to it', (await tiles(page, 'feed'))[2:],
              ['Nursing = 4 sessions (2 by size · est. 2.5–4 oz)', 'Bottle = 1 feed (3 oz, measured)'])
        check('insights: the breakdown gives the sized entries a row of their own, without an icon', await page.evaluate("""[...document.querySelectorAll('#accBody-feed .nb-row')].map(r => {
            const t = r.querySelector('.nb-track').getBoundingClientRect().width, i = r.querySelector('.nb-track i');
            return [r.children[1].innerText, r.querySelectorAll('.sig i').length, i.className, Math.round(i.getBoundingClientRect().width / t * 100), r.querySelector('b').innerText]; })"""),
              [['Brief', 4, 'c-n1', 0, '0'], ['Light', 4, 'c-n2', 0, '0'], ['Substantial', 4, 'c-n3', 25, '1'], ['Extended', 4, 'c-n4', 25, '1'], ['By size', 0, 'c-nold', 50, '2']])
        check('insights: with no earlier days to chart, the notes still say what is measured',
              [await page.inner_text('#accBody-feed .empty-note'), await page.inner_text('#accBody-feed .note-line'), await page.locator('#accBody-feed .nb-key > div').count(), 'keep those estimates: Small 0.5–1.5 oz · Medium 2–2.5 oz · Large 3–4 oz' in await page.inner_text('#accBody-feed > .fine')],
              ['No feeds were logged in these days.', 'Breastfeeding types describe the nursing seen, not how much milk was taken. Only bottles are measured.', 4, True])
        if shots: await page.locator('#accBody-feed').screenshot(path=f'{shots}/nursing-insights-first-day.png')
        check('insights: no script errors', page.errs, [])
        await b.close()
    print('\n' + (f'{len(failed)} FAILED: ' + '; '.join(failed) if failed else 'ALL PASS'))

asyncio.run(run(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None))
