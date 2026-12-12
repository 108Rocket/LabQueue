const { chromium }=require('playwright-core');
const assert=require('node:assert/strict');
const {execFileSync}=require('node:child_process');
const base=process.env.BASE;
(async()=>{
 const browser=await chromium.launch({channel:'chrome',headless:true});
 try{
 console.log('Chrome',browser.version());
 async function signin(user){
  const c=await browser.newContext({viewport:{width:1080,height:820}});
  const p=await c.newPage();
  p.setDefaultTimeout(6000);
  await p.goto(base);
  await p.fill('#username',user);
  await p.fill('#password',process.env['LABQUEUE_'+user.toUpperCase().replace('-','_')+'_PASSWORD']);
  await p.click('#login button');await p.waitForSelector('#submission');
  return p;
 }
 async function submit(p,name,n){
  await p.fill('#name',name);await p.fill('#command','echo synthetic');
  await p.click('#submit-button');await p.getByText(/已确认入队/).first().waitFor();
  await p.getByRole('link',{name:'我的任务'}).click();
  await p.getByText('全局队位 '+n,{exact:false}).first().waitFor();
  const t=await p.innerText('#task-results');
  assert(t.includes(name)&&t.includes('监测失败'));
 }
 const a=await signin('demo-a');const b=await signin('demo-b');
 await submit(a,'F16-A',1); await submit(b,'F16-B',2);
 assert(!(await b.innerText('#task-results')).includes('F16-A'));
 await a.getByRole('link',{name:'F16-A'}).press('Enter');
 await a.waitForSelector('#detail-task-status');
 const url=a.url();
 a.once('dialog',d=>d.accept());
 await a.getByRole('button',{name:'取消任务'}).press('Enter');
 await a.locator('#detail-task-status').filter({hasText:'已取消'}).waitFor();
 assert(await a.locator('#detail-task-status:focus').count());
 await b.click('#refresh-tasks');await b.getByText(/全局队位 1/).first().waitFor();
 await b.screenshot({path:'F16-queue.png'});
 await b.goto(url);await b.getByText(/未找到该任务/).first().waitFor();
 assert(!(await b.innerText('body')).includes('F16-A'));
 console.log('PASS live UI submission, queue 1/2, owner-only lists, keyboard cancel, status focus, queue moves, other owner detail hidden');
 await a.context().close();await b.context().close();
 let total=0;
 for(const scenario of ['write','commit','committed','retried']){
  for(const [reason,msg] of Object.entries({gpu_monitoring_failed:'监测失败',gpu_observation_expired:'观测已过期',gpu_visibility_unknown:'占用状态待确认'})){
   const results=JSON.parse(execFileSync(process.env.PYEXE,['tests/requeue_snapshots.py',scenario,reason],{cwd:process.env.CLEANDIR,encoding:'utf8',stdio:['ignore','pipe','pipe']}));
   const p=await signin('demo-a');
   const id=results.latest.detail.task.task_id;
   let stage='during';
   await p.route('**/api/tasks**',r=>{
    const path=new URL(r.request().url()).pathname;
    return r.fulfill({json:results[stage][path==='/api/tasks'?'list':'detail']});
   });
   for (const path of ['/tasks','/tasks/'+id]) {
    await p.goto(base+path);
    await p.locator('#task-results').filter({hasText:'正在核对回队结果'}).waitFor();
    assert((await p.innerText('#task-results')).includes(msg))
   }
   for(const step of ['latest','healthy']){
    stage=step;
    for(const path of ['/tasks','/tasks/'+id]){
     await p.goto(base+path);
     await p.locator('#task-results').filter({hasText:'已核实尚未启动'}).waitFor();
     const t=await p.innerText('#task-results');
     assert.equal(t.split('原卡保留').length,2);
     assert(!t.includes('正在核对回队结果'));
     assert.equal(t.includes(msg),step==='latest');
     if(step==='latest'){
      total++;
      if(total===2)await p.screenshot({path:'F16-retained.png'});
     }
    }
   }
   await p.context().close();
   console.log('PASS snapshot replay',scenario,reason,'list+detail');
  }
 }
 assert.equal(total,24);console.log('PASS 24 UI views with fixture data');
 }finally{await browser.close()}
})().catch(e=>{console.error(e.message);process.exitCode=1})
