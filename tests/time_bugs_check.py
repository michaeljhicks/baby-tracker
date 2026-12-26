import asyncio, json, sys
from playwright.async_api import async_playwright
STUB = r'''
window.__writes = [];
const R=(id,type,start,x)=>Object.assign({id,family_id:'fam',baby_id:'baby1',type,start_time:start,end_time:null,recorded_by:'Alison'},x||{});
window.__rows = [
  R('s1','Sleep','2026-12-18T01:00:00Z',{end_time:'2026-12-18T06:45:00Z',duration_minutes:345}),
  R('f1','Feed','2026-12-18T00:20:00Z',{amount:3,unit:'oz',feed_kind:'Liquid'}),
  R('d1','Diaper','2026-12-17T23:50:00Z',{details:'Dirty',recorded_by:'Nonna'}),
  R('s0','Sleep','2026-12-17T20:00:00Z',{end_time:'2026-12-17T21:30:00Z',duration_minutes:90}),
  R('m1','Medicine','2026-12-17T19:00:00Z',{medicine:'Tylenol',amount:3.75,unit:'mL'}),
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
async def run(path, label):
    out={}
    async with async_playwright() as pw:
        b=await pw.chromium.launch(executable_path='/usr/bin/google-chrome', args=['--no-sandbox'])
        ctx=await b.new_context(timezone_id='America/Denver', viewport={'width':390,'height':844})
        page=await ctx.new_page()
        await page.clock.install(time='2026-12-18T07:14:00Z')  # 12:14 AM Denver
        await page.route('**/supabase.js', lambda r: r.fulfill(body=STUB, content_type='application/javascript'))
        await page.route('https://api.open-meteo.com/**', lambda r: r.abort())  # keep the test offline
        errs=[]; page.on('pageerror', lambda e: errs.append(str(e)))
        await page.goto('file://'+path)
        await page.wait_for_function("document.getElementById('personChip').textContent==='Tester'")
        t=lambda i: page.inner_text('#'+i)
        async def toast(): return await t('toast')
        # A: reproduce Michael's case: Choose time, 11:54 PM with today's date
        shot=lambda n: page.screenshot(path=f'/tmp/baby-tracker-{n}.png')
        await page.wait_for_selector('#timeline .tl-row'); await shot('home')
        out['0 timeline']=[r.replace('\n',' ') for r in await page.locator('#timeline .tl-row').all_inner_texts()]
        await page.click('#diaperQuick')
        await page.click('[data-when="diaper"] [data-ago="other"]'); await page.fill('#diaperTime','2026-12-18T23:54'); out['A2 saves-as']=await t('diaperWhenText'); await page.click('#saveDiaper')
        await page.wait_for_timeout(200)
        out['A future diaper']={'toast':await toast(),'rows_saved':await page.evaluate('window.__rows.length'),'modal_open':await page.locator('#diaperModal.open').count()}
        await page.click('#diaperModal [data-close]'); await page.wait_for_timeout(2700); await page.click('#diaperQuick'); await page.click('[data-when="diaper"] [data-ago="15"]'); out['B0 chip saves-as']=await t('diaperWhenText'); await shot('diaper'); await page.click('[data-when="diaper"] [data-ago="other"]')
        # B: correct date, yesterday 11:54 PM, type Both
        await page.fill('#diaperTime','2026-12-17T23:54'); await page.click('#diaperTypes button[data-diaper="Both"]'); await page.click('#saveDiaper')
        await page.wait_for_timeout(300)
        out['B yesterday 11:54 PM Both']={'toast':await toast(),'today':await t('diaperTodaySummary'),'list':(await t('diaperTodayList')).replace('\n',' '),'last':(await t('lastDiaper')).replace('\n',' ')}
        # C: nap defaults at 12:14 AM
        await page.click('#sleepOpen'); await page.wait_for_timeout(100); await shot('sleep'); await page.click('#addNap')
        out['C nap defaults']=[await page.input_value('#sleepStart'), await page.input_value('#sleepEnd')]
        await page.fill('#sleepStart','2026-12-18T06:00'); await page.fill('#sleepEnd','2026-12-18T07:00'); await page.click('#saveSleepEdit'); await page.wait_for_timeout(200)
        out['D future nap']={'toast':await toast()}
        await page.fill('#sleepStart','2026-12-17T13:00'); await page.fill('#sleepEnd','2026-12-17T14:30'); await page.click('#saveSleepEdit'); await page.wait_for_timeout(300)
        out['E nap yesterday 1-2:30 PM']={'toast':await toast(),'naps':await t('napSummary'),'list':(await t('napList')).replace('\n',' ')}
        # F: feed + med future
        await page.click('#feedQuick'); await page.click('[data-when="feed"] [data-ago="other"]'); await page.fill('#feedTime','2026-12-18T23:00'); await page.click('#saveFeed'); await page.wait_for_timeout(200)
        out['F future feed']=await toast()
        await page.fill('#feedTime','2026-12-17T22:00'); await page.click('#saveFeed'); await page.wait_for_timeout(300)
        out['G feed yesterday 10 PM']={'toast':await toast(),'today':await t('feedTodaySummary')}
        # H: edit existing to future
        out['G2 timeline']=[r.replace('\n',' ') for r in await page.locator('#timeline .tl-row').all_inner_texts()]; await page.wait_for_timeout(2700); await shot('home_after'); await page.click('#historyLink'); await page.wait_for_timeout(100); await shot('history'); await page.click('#historyModal [data-close]'); await page.click('#timeline .tl-row >> nth=1'); await page.fill('#eventTime','2026-12-19T01:00'); await page.click('#saveEventEdit'); await page.wait_for_timeout(200)
        out['H edit to future']=await toast()
        # I: after 6 AM naps start over; feeds and diapers keep counting the past 24 hours
        await page.click('#eventEditModal [data-close]')
        await page.clock.set_fixed_time('2026-12-18T13:30:00Z'); await page.clock.run_for(11000)
        out['I at 6:30 AM']={'diaper':await t('diaperTodaySummary'),'feed':await t('feedTodaySummary'),'naps':await t('napSummary'),'last':(await t('lastDiaper')).replace('\n',' ')}
        out['writes']=await page.evaluate('window.__writes.map(w=>w.op+":"+(w.p&&w.p.type||"")+":"+(w.p&&w.p.start_time||""))')
        out['errors']=errs
        await b.close()
    print(label, json.dumps(out, indent=1, ensure_ascii=False))
asyncio.run(run(sys.argv[1], sys.argv[2]))
