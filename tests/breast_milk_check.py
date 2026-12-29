import asyncio, json, sys
from playwright.async_api import async_playwright
STUB = r'''
window.__writes = [];
const R=(id,type,start,x)=>Object.assign({id,family_id:'fam',baby_id:'baby1',type,start_time:start,end_time:null,recorded_by:'Alison'},x||{});
window.__rows = [
  R('s1','Sleep','2026-12-24T11:00:00Z',{end_time:'2026-12-24T13:30:00Z',duration_minutes:150}),
  R('f1','Feed','2026-12-24T14:00:00Z',{amount:3,unit:'oz',feed_kind:'Liquid'}),
  R('f2','Feed','2026-12-24T15:30:00Z',{feed_kind:'Solid',meal_size:'Small',meal_notes:'Peas'}),
  R('d1','Diaper','2026-12-24T15:00:00Z',{details:'Wet',recorded_by:'Nonna'}),
];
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
  else if(this.t==='babies') data=[{id:'baby1',name:'Malcolm',nap_start_hour:6,nap_end_hour:18,wake_target_minutes:90,date_of_birth:'2025-04-02',active:true,family_id:'fam'},{id:'baby2',name:'Clark',nap_start_hour:6,nap_end_hour:18,active:true,family_id:'fam'}];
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
'''
# Scripted browser check for the Breast milk feed type and its session types (fake database, clock set to 10:34 AM Denver).
# Run: python3 tests/breast_milk_check.py /full/path/to/index.html label
async def run(path, label):
    out={}
    async with async_playwright() as pw:
        b=await pw.chromium.launch(executable_path='/usr/bin/google-chrome', args=['--no-sandbox'])
        ctx=await b.new_context(timezone_id='America/Denver', viewport={'width':390,'height':844})
        page=await ctx.new_page()
        await page.clock.install(time='2026-12-24T17:34:00Z')  # 10:34 AM Denver
        await page.route('**/supabase.js', lambda r: r.fulfill(body=STUB, content_type='application/javascript'))
        await page.route('https://api.open-meteo.com/**', lambda r: r.abort())  # keep the test offline
        errs=[]; page.on('pageerror', lambda e: errs.append(str(e)))
        await page.goto('file://'+path)
        await page.wait_for_function("document.getElementById('personChip').textContent==='Tester'")
        t=lambda i: page.inner_text('#'+i)
        flat=lambda s: s.replace('\n',' ')
        shot=lambda n: page.screenshot(path=f'/tmp/baby-tracker-breast-{n}.png')
        vis=lambda i: page.is_visible('#'+i)
        async def sheet(): return {'ounces':await vis('liquidFeedFields'),'sizes':await vis('mealSizes'),'size_label':(await t('mealSizeLabel')) if await vis('mealSizeLabel') else None,'sessions':await vis('nursingSessions'),'session_picked':await page.locator('#nursingSessions .selected b').all_inner_texts(),'notes':await vis('mealNotes'),'picked':await page.inner_text('#feedKinds .selected')}
        await page.wait_for_selector('#timeline .tl-row')
        # A: the Feed sheet offers three types
        await page.click('#feedQuick')
        out['A types']=await page.locator('#feedKinds button').all_inner_texts()
        out['A bottle']=await sheet()
        await page.click('[data-feed-kind="Breast"]'); out['A breast']=await sheet()
        out['A sessions']=await page.locator('#nursingSessions .nurse-opt b').all_inner_texts(); await shot('sheet')
        await page.click('[data-feed-kind="Solid"]'); out['A solid']=await sheet()
        # B: save an Extended breastfeeding session, just now
        await page.fill('#mealNotes','typed while on Solid food'); await page.click('[data-feed-kind="Breast"]'); await page.click('#nursingSessions [data-nursing="Extended"]'); await page.click('#saveFeed'); await page.wait_for_timeout(300)
        w=await page.evaluate('window.__writes[window.__writes.length-1]')
        out['B saved']={'toast':await t('toast'),'write':{k:w['p'].get(k) for k in ['type','feed_kind','nursing_session','meal_size','meal_notes','amount','unit','start_time']}}
        out['B timeline']=[flat(r) for r in await page.locator('#timeline .tl-row').all_inner_texts()]
        out['B today']={'summary':await t('feedTodaySummary'),'list':flat(await page.inner_text('#feedTodayList')),'last':flat(await page.text_content('#lastFeed'))}
        await page.wait_for_timeout(2700); await shot('home')
        await page.click('#historyLink'); await page.wait_for_timeout(100); out['B history']=[flat(r) for r in await page.locator('#historyModal .history-row').all_inner_texts()]; await shot('history')
        # C: open it from History, make it Brief
        await page.click('#historyModal .history-row >> nth=0'); await page.wait_for_timeout(100)
        out['C edit opens']={'type':await page.input_value('#eventFeedKind'),'options':await page.locator('#eventFeedKind option').all_inner_texts(),'session':await page.locator('#eventNursingSessions .selected b').all_inner_texts(),'sizes':await vis('eventMealSize'),'ounces':await vis('eventFeedAmount'),'notes':await vis('eventMealNotes')}
        await shot('edit'); await page.click('#eventNursingSessions [data-nursing="Brief"]'); await page.click('#saveEventEdit'); await page.wait_for_timeout(300)
        w=await page.evaluate('window.__writes[window.__writes.length-1]')
        out['C edited']={'toast':await t('toast'),'op':w['op'],'write':{k:w['p'].get(k) for k in ['feed_kind','nursing_session','meal_size','meal_notes','amount','unit']},'last':flat(await page.text_content('#lastFeed'))}
        # D: the sheet remembers Breast milk; a bottle and a meal still save as before
        await page.wait_for_timeout(2700); await page.click('#feedQuick'); out['D reopened']=await sheet()
        await page.click('[data-feed-kind="Liquid"]'); await page.fill('#feedAmount','4'); await page.click('[data-when="feed"] [data-ago="15"]'); await page.click('#saveFeed'); await page.wait_for_timeout(300)
        w=await page.evaluate('window.__writes[window.__writes.length-1]')
        out['D bottle']={'toast':await t('toast'),'write':{k:w['p'].get(k) for k in ['feed_kind','meal_size','meal_notes','amount','unit']}}
        await page.wait_for_timeout(2700); await page.click('#feedQuick'); await page.click('[data-feed-kind="Solid"]'); await page.click('[data-meal-size="Medium"]'); await page.fill('#mealNotes','Yogurt'); await page.click('[data-when="feed"] [data-ago="30"]'); await page.click('#saveFeed'); await page.wait_for_timeout(300)
        w=await page.evaluate('window.__writes[window.__writes.length-1]')
        out['D meal']={'toast':await t('toast'),'write':{k:w['p'].get(k) for k in ['feed_kind','meal_size','meal_notes','amount','unit']}}
        out['D today']={'summary':await t('feedTodaySummary'),'list':flat(await page.inner_text('#feedTodayList'))}
        # E: change the breast milk feed to a 2 oz bottle, then back
        await page.wait_for_timeout(2700); await page.click('#timeline .tl-row:has-text("Breast milk")'); await page.wait_for_timeout(100)
        await page.select_option('#eventFeedKind','Liquid'); out['E as bottle shows']={'ounces':await vis('eventFeedAmount'),'sizes':await vis('eventMealSize')}
        await page.fill('#eventFeedAmount','2'); await page.click('#saveEventEdit'); await page.wait_for_timeout(300)
        w=await page.evaluate('window.__writes[window.__writes.length-1]')
        out['E to bottle']={k:w['p'].get(k) for k in ['feed_kind','nursing_session','meal_size','meal_notes','amount','unit']}
        out['E today']=await t('feedTodaySummary')
        out['rows']=await page.evaluate("window.__rows.filter(r=>r.type==='Feed').map(r=>[r.feed_kind,r.nursing_session||r.meal_size||null,r.amount??null].join(':'))")
        out['errors']=errs
        await b.close()
    print(label, json.dumps(out, indent=1, ensure_ascii=False))
asyncio.run(run(sys.argv[1], sys.argv[2]))
