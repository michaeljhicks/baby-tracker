// A stand-in for the Supabase client, used by the scripted browser checks.
// Nothing real is read or written. The check fills in the rows, babies and
// weigh-ins before the page loads.
window.__writes = [];
window.__queries = [];
const R=(id,type,start,x)=>Object.assign({id,family_id:'fam',baby_id:'baby1',type,start_time:start,end_time:null,recorded_by:'Alison'},x||{});
const S=(id,start,end,x)=>R(id,'Sleep',start,Object.assign({end_time:end||null},x||{}));
window.__rows = __ROWS__;
window.__babies = __BABIES__;
window.__weights = __WEIGHTS__;
window.__weightsTable = __WEIGHTS_TABLE__;
window.__notes = __NOTES__;          // rows of public.notes
window.__noteReads = __NOTE_READS__; // rows of public.note_reads
window.__notesTable = __NOTES_TABLE__;
window.__rt = [];  // realtime handlers the page registered: {table, cb}. A check calls cb() to play "the other phone changed something".
window.__fail = {};  // __fail.events = true makes date-range reads of entries fail
window.__delay = 0;
window.__delayBy = {};  // extra milliseconds for one baby's reads, e.g. {baby2: 600}
// Like the real database: a filter must match exactly. Asking for a baby that does not
// exist (or for baby "undefined") returns no rows, and that empty answer comes back a
// little late, which is when it does the most harm.
const forBaby=(q,r)=>!('baby_id' in q.f)||r.baby_id===q.f.baby_id;
function Q(table){ this.t=table; this.op='select'; this.f={}; this.c=[]; this.lim=null; this.rng=null; }
Q.prototype.select=function(){return this}; Q.prototype.order=function(){return this}; Q.prototype.maybeSingle=function(){return this};
Q.prototype.limit=function(n){this.lim=n; return this}; Q.prototype.range=function(a,b){this.rng=[a,b]; return this};
Q.prototype.eq=function(k,v){this.f[k]=v; return this};
Q.prototype.gte=function(k,v){this.c.push([k,'gte',v]); return this}; Q.prototype.lt=function(k,v){this.c.push([k,'lt',v]); return this};
Q.prototype.upsert=function(p){this.op='upsert'; this.p=p; return this};
Q.prototype.insert=function(p){this.op='insert'; this.p=p; return this};
Q.prototype.update=function(p){this.op='update'; this.p=p; return this};
Q.prototype.delete=function(){this.op='delete'; return this};
Q.prototype.then=function(res){
  let data=null, error=null;
  const ranged=this.c.length>0||this.rng;
  if(this.op==='select') window.__queries.push({t:this.t,baby:'baby_id' in this.f?String(this.f.baby_id):null,c:this.c.map(x=>x[1]+' '+x[2]),lim:this.lim,rng:this.rng});
  if(this.t==='family_members') data={family_id:'fam',user_id:'u1',display_name:'Tester',role:'parent'};
  else if(this.t==='babies'){
    if(this.op==='select') data=window.__babies.map(b=>({...b}));
    else { window.__writes.push({op:this.op,t:'babies',p:this.p,id:this.f.id}); const b=window.__babies.find(b=>b.id===this.f.id); if(b) Object.assign(b,this.p); data=b?[{id:b.id}]:[]; }
  }
  else if(this.t==='weights'){
    if(!window.__weightsTable) error={code:'PGRST205',message:"Could not find the table 'public.weights' in the schema cache"};
    else if(window.__fail.weights) error={code:'XX000',message:'weights are down'};
    else if(this.op==='select') data=window.__weights.filter(r=>forBaby(this,r)).sort((a,b)=>a.weighed_on<b.weighed_on?-1:a.weighed_on>b.weighed_on?1:0).map(r=>({...r}));
    else { window.__writes.push({op:this.op,t:'weights',p:this.p,id:this.f.id});
      if(this.op==='insert'){ window.__weights.push({created_at:new Date().toISOString(),...this.p}); data=[{id:this.p.id}]; }
      if(this.op==='update'){ const r=window.__weights.find(r=>r.id===this.f.id); if(r) Object.assign(r,this.p); data=r?[{id:r.id}]:[]; }
      if(this.op==='delete') window.__weights=window.__weights.filter(r=>r.id!==this.f.id); }
  }
  else if(this.t==='notes'||this.t==='note_reads'){
    const reads=this.t==='note_reads', when=reads?'read_at':'created_at';
    if(!window.__notesTable) error={code:'PGRST205',message:"Could not find the table 'public."+this.t+"' in the schema cache"};
    else if(window.__fail.notes) error={code:'XX000',message:'notes are down'};
    else if(this.op==='select') data=(reads?window.__noteReads:window.__notes).map(r=>({...r})).sort((a,b)=>new Date(b[when])-new Date(a[when]));
    else { window.__writes.push({op:this.op,t:this.t,p:this.p,id:this.f.id});
      if(this.op==='insert'){ const row={created_at:new Date().toISOString(),...this.p}; window.__notes.push(row); data=[{...row}]; }
      // Like "on conflict do nothing": a read mark that is already there is left alone.
      if(this.op==='upsert') for(const r of [].concat(this.p)) if(!window.__noteReads.some(x=>x.note_id===r.note_id&&x.reader_user_id===r.reader_user_id)) window.__noteReads.push({read_at:new Date().toISOString(),...r});
      if(this.op==='delete'){ window.__notes=window.__notes.filter(r=>r.id!==this.f.id); window.__noteReads=window.__noteReads.filter(r=>r.note_id!==this.f.id); } }
  }
  else if(this.t==='events'){
    if(this.op==='select'){
      if(ranged && window.__fail.events) error={code:'XX000',message:'events are down'};
      else {
        data=window.__rows.filter(r=>forBaby(this,r)&&this.c.every(([k,op,v])=>op==='gte'?new Date(r[k])>=new Date(v):new Date(r[k])<new Date(v)))
          .sort((a,b)=>new Date(b.start_time)-new Date(a.start_time));
        if(this.rng) data=data.slice(this.rng[0],this.rng[1]+1);
        else if(this.lim!=null) data=data.slice(0,this.lim);
        data=data.map(r=>({...r}));
      }
    } else { window.__writes.push({op:this.op,t:'events',p:this.p,id:this.f.id});
      if(this.op==='upsert') window.__rows.push({...this.p});
      if(this.op==='update') Object.assign(window.__rows.find(r=>r.id===this.f.id)||{}, this.p);
      if(this.op==='delete') window.__rows=window.__rows.filter(r=>r.id!==this.f.id); }
  }
  // __delay (milliseconds) makes reads slow, to check nothing stale is shown meanwhile.
  const done=()=>res({data,error});
  const known=!('baby_id' in this.f)||window.__babies.some(b=>b.id===this.f.baby_id);
  const wait=(window.__delay||0)+(window.__delayBy[this.f.baby_id]||0)+(known?0:250);
  if(wait&&this.op==='select') setTimeout(done,wait); else done();
};
window.supabase={createClient:()=>({from:t=>new Q(t), rpc:async()=>({data:null,error:null}),
  auth:{getSession:async()=>({data:{session:{user:{id:'u1'}}}}), signInAnonymously:async()=>({data:{session:{user:{id:'u1'}}}})},
  channel:()=>({on(_e,f,cb){window.__rt.push({table:f&&f.table,cb}); return this},subscribe(){return this}}), removeChannel:async()=>{}})};
