"""Checks notes between caretakers and the red dot on a baby's name.

A note from someone else puts a red count on that baby's tab. Tapping the count opens the
note (who wrote it, when, and what it says) and clears the dot for the person reading.

Uses a fake database, so nothing real is read or written.
Run: python3 tests/notes_check.py $(pwd)/index.html [folder for screenshots]
Needs: pip install playwright, and Chrome at /usr/bin/google-chrome
"""
import asyncio, json, sys
from playwright.async_api import async_playwright
from harness import check, failed, baby, open_page

# The person on this phone is "Tester" (login u1). Alison is on the other phone (login u2).
BABIES = '[' + baby('baby1', 'Malcolm', '2025-03-25') + ',' + baby('baby2', 'Clark', '2026-12-10') + ']'
NOW = '2026-12-29T08:40:00Z'  # Tue Dec 29, 1:40 AM Denver
ROWS = r"""[
  S('s1','2026-12-29T06:39:00Z',null,{recorded_by:'Michael'}),
  R('f1','Feed','2026-12-29T06:31:00Z',{amount:3.5,unit:'oz',feed_kind:'Liquid',recorded_by:'Michael'}),
  R('d1','Diaper','2026-12-29T06:16:00Z',{details:'Wet',recorded_by:'Michael'}),
]"""
N = lambda id, baby_id, by, uid, at, body: json.dumps(
    {'id': id, 'family_id': 'fam', 'baby_id': baby_id, 'body': body, 'created_by': by, 'created_by_user_id': uid, 'created_at': at})
NOTES = '[' + ','.join([
    # Clark: two from Alison that Tester has not opened, one he has, and one he wrote himself
    N('a1', 'baby2', 'Alison', 'u2', '2026-12-29T08:12:00Z', 'Clark spit up most of the 11:30 bottle. Try 2.5 oz next time.'),
    N('a2', 'baby2', 'Alison', 'u2', '2026-12-29T04:05:00Z', 'Use the <b>green</b> bottle,\nnot the blue one.'),
    N('t1', 'baby2', 'Tester', 'u1', '2026-12-27T20:00:00Z', 'Pediatrician moved to Jan 4 at 9.'),
    N('a0', 'baby2', 'Alison', 'u2', '2026-12-26T17:30:00Z', 'New pack of size 1 diapers is in the hall closet.'),
    # Malcolm: one Tester wrote on his other device (another login, same name), and one
    # from Alison that he opened on that other device
    N('t2', 'baby1', 'tester ', 'u9', '2026-12-28T15:00:00Z', 'Malcolm has swim class Thursday.'),
    N('m1', 'baby1', 'Alison', 'u2', '2026-12-28T12:00:00Z', 'He skipped his nap today.'),
]) + ']'
READS = json.dumps([
    {'note_id': 'a0', 'family_id': 'fam', 'reader_user_id': 'u1', 'reader_name': 'Tester', 'read_at': '2026-12-26T18:00:00Z'},
    {'note_id': 'm1', 'family_id': 'fam', 'reader_user_id': 'u9', 'reader_name': 'Tester', 'read_at': '2026-12-28T12:30:00Z'},
])

DOTS = """[...document.querySelectorAll('#babyTabs .tab-wrap')].map(w => {
  const d = w.querySelector('.note-dot');
  return w.querySelector('.baby-tab').innerText + (d ? ' (' + d.innerText.trim() + ')' : '');
})"""
CARDS = """[...document.querySelectorAll('#notesList .note-card')].map(c =>
  (c.classList.contains('new') ? 'NEW ' : '') + c.innerText.replace(/\\s*\\n\\s*/g, ' | '))"""
NOTE_WRITES = "window.__writes.filter(w => w.t === 'notes' || w.t === 'note_reads')"
SHEET_OPEN = "document.getElementById('notesModal').classList.contains('open')"

async def run(path, shots):
    async with async_playwright() as pw:
        b = await pw.chromium.launch(executable_path='/usr/bin/google-chrome', args=['--no-sandbox'])

        async def start(**kw):
            page = await open_page(b, path, ROWS, NOW, BABIES, **{'notes': NOTES, 'note_reads': READS, **kw})
            await page.wait_for_timeout(200)
            return page
        dots = lambda page: page.evaluate(DOTS)
        cards = lambda page: page.evaluate(CARDS)
        toast = lambda page: page.inner_text('#toast')
        async def close(page):
            await page.click('#notesModal .close'); await page.wait_for_timeout(80)
        async def other_phone(page, note):
            """Alison posts a note on her phone; the database tells this one."""
            await page.evaluate("n => { window.__notes.push(n); window.__rt.filter(x => x.table === 'notes').forEach(x => x.cb({})); }", json.loads(note))
            await page.wait_for_timeout(400)

        # ---- 1. the red dot: only on the baby with unread notes from someone else
        page = await start()
        check('dot: Clark has 2 unread, Malcolm none (my own notes and ones I read elsewhere do not count)', await dots(page), ['Malcolm', 'Clark (2)'])
        check('dot: it says what it is', await page.get_attribute('#babyTabs .note-dot', 'aria-label'), '2 new notes for Clark')
        geo = await page.evaluate("""(() => {
          const tab = document.querySelectorAll('#babyTabs .baby-tab')[1].getBoundingClientRect(),
            hit = document.querySelector('.note-dot').getBoundingClientRect(),
            dot = document.querySelector('.note-dot i').getBoundingClientRect(),
            red = getComputedStyle(document.querySelector('.note-dot i')).backgroundColor;
          return {corner: Math.abs((dot.left + dot.width / 2) - tab.right) <= 12 && Math.abs((dot.top + dot.height / 2) - tab.top) <= 12,
            onScreen: dot.left >= 0 && dot.top >= 0 && dot.right <= innerWidth, round: dot.width === dot.height && dot.width >= 20,
            easyToHit: hit.width >= 40 && hit.height >= 40, red, noSideScroll: document.documentElement.scrollWidth <= innerWidth};
        })()""")
        check('dot: red, round, on the top right corner of the tab, on screen and big enough to tap', geo,
              {'corner': True, 'onScreen': True, 'round': True, 'easyToHit': True, 'red': 'rgb(217, 45, 32)', 'noSideScroll': True})
        if shots: await page.screenshot(path=f'{shots}/notes-dot.png')

        # ---- 2. tapping the dot opens the notes: who, when, what
        await page.click('#babyTabs .note-dot'); await page.wait_for_timeout(250)
        check('open: the sheet is for the baby whose dot was tapped', [await page.evaluate(SHEET_OPEN), await page.inner_text('#notesTitle'), await page.inner_text('#saveNote')],
              [True, 'Notes for Clark', 'Post Note for Clark'])
        check('open: Home stays on the baby it was on', await page.inner_text('#babyTabs .selected'), 'Malcolm')
        check('open: unread first and marked New, each with who and when; then earlier notes', await cards(page), [
            'NEW Alison | Today at 1:12 AM | New | Clark spit up most of the 11:30 bottle. Try 2.5 oz next time.',
            'NEW Alison | Yesterday at 9:05 PM | New | Use the <b>green</b> bottle, | not the blue one.',
            'Tester | Dec 27 at 1:00 PM | Pediatrician moved to Jan 4 at 9. | Delete',
            'Alison | Dec 26 at 10:30 AM | New pack of size 1 diapers is in the hall closet.'])
        check('open: a note is shown as text, never run as HTML', await page.locator('#notesList .note-body b').count(), 0)
        if shots: await page.screenshot(path=f'{shots}/notes-sheet.png')
        check('read: the dot clears as soon as the notes are opened', await dots(page), ['Malcolm', 'Clark'])
        check('read: both notes are marked read for this person, once', [{k: w[k] for k in ('op', 't', 'p')} for w in await page.evaluate(NOTE_WRITES)],
              [{'op': 'upsert', 't': 'note_reads', 'p': [
                  {'note_id': 'a1', 'family_id': 'fam', 'reader_user_id': 'u1', 'reader_name': 'Tester'},
                  {'note_id': 'a2', 'family_id': 'fam', 'reader_user_id': 'u1', 'reader_name': 'Tester'}]}])
        await close(page)
        await page.click('#notesOpen'); await page.wait_for_timeout(200)
        check('Notes button: opens the notes for the baby on screen', [await page.inner_text('#notesTitle'), await cards(page)],
              ['Notes for Malcolm', ['tester | Yesterday at 8:00 AM | Malcolm has swim class Thursday. | Delete', 'Alison | Yesterday at 5:00 AM | He skipped his nap today.']])

        # ---- 3. posting a note
        await page.click('#saveNote'); await page.wait_for_timeout(60)
        check('post: an empty note is not posted', [await toast(page), await page.evaluate(SHEET_OPEN)], ['Write the note first.', True])
        await page.fill('#noteBody', '  Gave Malcolm Tylenol at 1:30, next dose after 5:30.  ')
        await page.click('#saveNote'); await page.wait_for_timeout(200)
        w = (await page.evaluate(NOTE_WRITES))[-1]
        check('post: saved on that baby with who wrote it; the database stamps the time', [w['op'], w['t'], {k: v for k, v in w['p'].items() if k != 'id'}],
              ['insert', 'notes', {'family_id': 'fam', 'baby_id': 'baby1', 'body': 'Gave Malcolm Tylenol at 1:30, next dose after 5:30.', 'created_by': 'Tester', 'created_by_user_id': 'u1'}])
        check('post: the sheet closes and says so; my own note gives me no dot', [await toast(page), await page.evaluate(SHEET_OPEN), await dots(page)],
              ['Note posted for Malcolm', False, ['Malcolm', 'Clark']])
        await page.click('#notesOpen'); await page.wait_for_timeout(200)
        check('post: the new note is at the top with my name and the time', (await cards(page))[0], 'Tester | Today at 1:40 AM | Gave Malcolm Tylenol at 1:30, next dose after 5:30. | Delete')
        check('post: the box is empty for the next note', await page.input_value('#noteBody'), '')

        # ---- 4. deleting my own note
        await page.click('#notesList .note-del >> nth=0'); await page.wait_for_timeout(150)
        w = (await page.evaluate(NOTE_WRITES))[-1]
        check('delete: my note is removed', [w['op'], w['t'], await toast(page), len(await cards(page))], ['delete', 'notes', 'Note deleted', 2])
        await close(page)

        # ---- 5. the other phone posts while this one is open
        await other_phone(page, N('a3', 'baby1', 'Alison', 'u2', '2026-12-29T08:41:00Z', 'Malcolm woke up at 1:35, back down by 1:40.'))
        check('live: a note from the other phone puts a dot on that baby right away', await dots(page), ['Malcolm (1)', 'Clark'])
        await page.evaluate("n => window.__notes.push(n)", json.loads(N('a4', 'baby2', 'Alison', 'u2', '2026-12-29T08:42:00Z', 'Clark is due a feed at 2:30.')))
        await page.evaluate("document.dispatchEvent(new Event('visibilitychange'))"); await page.wait_for_timeout(400)
        check('reopen: coming back to the app picks up notes it missed', await dots(page), ['Malcolm (1)', 'Clark (1)'])
        await page.click('#babyTabs .tab-wrap:has-text("Malcolm") .note-dot'); await page.wait_for_timeout(250)
        check('live: that note opens as New', (await cards(page))[0], 'NEW Alison | Today at 1:41 AM | New | Malcolm woke up at 1:35, back down by 1:40.')
        await other_phone(page, N('a5', 'baby1', 'Alison', 'u2', '2026-12-29T08:43:00Z', 'Never mind, he is up again.'))
        check('live: a note arriving while the sheet is open shows as New, and leaves no dot behind', [(await cards(page))[0], await dots(page)],
              ['NEW Alison | Today at 1:43 AM | New | Never mind, he is up again.', ['Malcolm', 'Clark (1)']])
        check('a short list is shown in full, with no button for more', [len(await cards(page)), await page.locator('#notesMore').count()], [4, 0])
        await close(page)
        check('notes: no script errors', page.errs, [])
        await page.context.close()

        # ---- 6. many earlier notes stay out of the way
        many = '[' + ','.join(N(f'o{i}', 'baby1', 'Alison', 'u2', f'2026-12-{10 + i:02d}T18:00:00Z', f'Old note {i}') for i in range(8)) + ']'
        old_reads = json.dumps([{'note_id': f'o{i}', 'family_id': 'fam', 'reader_user_id': 'u1', 'reader_name': 'Tester', 'read_at': '2026-12-20T00:00:00Z'} for i in range(8)])
        page = await start(notes=many, note_reads=old_reads)
        await page.click('#notesOpen'); await page.wait_for_timeout(200)
        check('earlier notes: the newest two, then a button for the rest', [await cards(page), await page.inner_text('#notesMore')],
              [['Alison | Dec 17 at 11:00 AM | Old note 7', 'Alison | Dec 16 at 11:00 AM | Old note 6'], 'Show 6 earlier notes'])
        box = await page.locator('#saveNote').bounding_box()
        check('writing a note: the Post button is on screen without scrolling', box['y'] + box['height'] <= 667, True)
        await page.click('#notesMore'); await page.wait_for_timeout(60)
        check('earlier notes: the button shows them all', len(await cards(page)), 8)
        check('earlier notes: no script errors', page.errs, [])
        await page.context.close()

        # ---- 7. offline: reading still clears the dot here, and is saved once back online
        page = await start()
        await page.context.set_offline(True); await page.wait_for_timeout(100)
        await page.click('#babyTabs .note-dot'); await page.wait_for_timeout(250)
        check('offline: the notes last loaded still open, and the dot clears on this phone', [len(await cards(page)), await dots(page), await page.evaluate(NOTE_WRITES)],
              [4, ['Malcolm', 'Clark'], []])
        await page.fill('#noteBody', 'x'); await page.click('#saveNote'); await page.wait_for_timeout(60)
        check('offline: a note cannot be posted, and says why', [await toast(page), await page.evaluate(SHEET_OPEN)], ['You are offline. Connect to post the note.', True])
        await close(page)
        await page.context.set_offline(False); await page.wait_for_timeout(500)
        check('back online: the read marks are sent, and the dot stays cleared', [[(w['op'], w['t'], [r['note_id'] for r in w['p']]) for w in await page.evaluate(NOTE_WRITES)], await dots(page),
              await page.evaluate("localStorage.getItem('bt3.notesSeen')")], [[('upsert', 'note_reads', ['a1', 'a2'])], ['Malcolm', 'Clark'], '[]'])
        check('offline: no script errors', page.errs, [])
        await page.context.close()

        # ---- 8. before db/notes.sql has been run: nothing breaks
        page = await start(notes_table=False)
        await page.click('#notesOpen'); await page.wait_for_timeout(100)
        check('no tables yet: no dots, and the Notes button says what to do', [await dots(page), await toast(page), await page.evaluate(SHEET_OPEN)],
              [['Malcolm', 'Clark'], 'Notes are not set up yet. Run db/notes.sql in Supabase first.', False])
        check('no tables yet: no script errors', page.errs, [])
        await page.context.close()

        # ---- 9. the Notes button never covers the status text, down to the narrowest phone
        clear = """(() => { const btn = document.getElementById('notesOpen').getBoundingClientRect();
          const hits = [...document.querySelectorAll('.strip-who span, #stateLabel, #stateMain, #stateSub, #stateSub span')].filter(e => e.getClientRects().length)
            .filter(e => [...e.getClientRects()].some(r => r.right > btn.left && r.left < btn.right && r.bottom > btn.top && r.top < btn.bottom)).map(e => e.id || e.className);
          return [hits, btn.right <= innerWidth, document.documentElement.scrollWidth <= innerWidth]; })()"""
        # awake with a nap target is the longest wording this card shows
        awake = r"""[ S('s9','2026-12-29T05:00:00Z','2026-12-29T07:30:00Z',{duration_minutes:150,recorded_by:'Michael'}) ]"""
        for width, height in ((375, 667), (320, 568)):
            page = await open_page(b, path, awake, NOW, BABIES, size=(width, height), notes=NOTES, note_reads=READS)
            check(f'{width}px wide: Notes button clear of the text while awake with a nap target',
                  [(await page.inner_text('.strip')).replace('\n', ' | ').replace('Notes', '').strip(' |'), await page.evaluate(clear)],
                  ['Malcolm | 1 year 9 months (21 months) | Awake 1h 10m | Awake since 12:30 AM | Next sleep around 2:30 AM50m remaining', [[], True, True]])
            await page.context.close()
            page = await start(size=(width, height))
            got = [await page.evaluate(clear)]
            await page.click('#babyTabs .baby-tab >> nth=1'); await page.wait_for_timeout(250)
            got.append(await page.evaluate(clear))
            check(f'{width}px wide: Notes button clear of the text for both babies, nothing off screen', got, [[[], True, True], [[], True, True]])
            dot = await page.evaluate("(() => { const d = document.querySelector('.note-dot i').getBoundingClientRect(); return d.left >= 0 && d.right <= innerWidth && d.top >= 0; })()")
            check(f'{width}px wide: the red dot is fully on screen', dot, True)
            if shots: await page.screenshot(path=f'{shots}/notes-{width}.png')
            await page.context.close()
        await b.close()
    print('\n' + ('ALL PASS' if not failed else f'{len(failed)} FAILED: ' + '; '.join(failed)))
    sys.exit(1 if failed else 0)

asyncio.run(run(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None))
