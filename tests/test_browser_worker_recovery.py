"""Browser service recovery without a live Chrome or Apps Script."""
import shutil
import subprocess
import unittest

class BrowserWorkerRecoveryTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node.js unavailable")
    def test_park_unsupported_batch_continue_and_resume(self):
        script=r"""
const vm=require("vm"),fs=require("fs"),assert=require("assert");
const event={addListener:()=>{}};
const source="https://moet.gov.vn/van-ban";
const batch="aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee";
let state={enabled:true,endpoint:"https://script.google.com/macros/s/test/exec",token:"x".repeat(32),pending:{batch,source,items:[{deep_file:true}],scan_status:"detected"}};
let protocol=0, submitted=0, alarms=0;
const chrome={
  storage:{local:{setAccessLevel(){},async get(){return {workerB:state}},async set(v){state=v.workerB}}},
  runtime:{onInstalled:event,onStartup:event,onMessage:event},
  alarms:{onAlarm:event,async get(){return null},async create(){alarms++},async clear(){}},
  action:{onClicked:event},
  tabs:{async create(){return {id:1}},async get(){return {status:"complete",url:source}},async remove(){}},
  scripting:{async executeScript(){return [{result:{status:"no_candidates",items:[]}}]}}
};
const fetch=async (url,o)=>{
  const body=JSON.parse(o.body);
  if(body.mode==="submit")submitted++;
  return {ok:true,json:async()=>body.mode==="sources"?{status:"browser_b",sources:[source],deep_protocol:protocol}:{status:"browser_b",batch:body.batch,deep_protocol:protocol,accepted:0}};
};
const context=vm.createContext({chrome,fetch,URL,AbortSignal,crypto:require("crypto").webcrypto,
  setTimeout:(f)=>f(),Intl:{DateTimeFormat:class{format(){return "12"}}}});
vm.runInContext(fs.readFileSync("browser_worker/service.js","utf8"),context);
(async()=>{
 await context.resume();assert.equal(alarms,1);assert.equal(state.pending,null);assert.equal(state.parked.length,1);assert.equal(submitted,1);
 await context.tick();assert.equal(state.sourceCount,1);assert.equal(state.pending.scan_status,"no_candidates");assert.equal(state.parked.length,1);
 await context.tick();assert.equal(state.pending,null);assert.equal(submitted,2);assert.ok(state.lastSuccessAt);
 protocol=1;await context.tick();assert.equal(state.pending.batch,batch);assert.equal(state.parked.length,0);
 await context.tick();assert.equal(state.pending,null);assert.equal(submitted,3);
})().catch(e=>{console.error(e);process.exitCode=1});
"""
        subprocess.run(["node","-e",script],check=True,capture_output=True,text=True)

if __name__=="__main__":
    unittest.main()
