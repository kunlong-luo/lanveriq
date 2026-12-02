import { describe, expect, it } from 'vitest';
import {createStagedEnrollment} from './staged-enrollment';
import type {BrowserFetch} from './staged-console-read';
const origin='https://console.lanveriq.internal';
const id='00000000-0000-7000-8000-000000000001';
const json=(body:unknown,status=200,cache='no-store')=>new Response(JSON.stringify(body),
  {status,headers:{'content-type':'application/json','cache-control':cache}});
const session=()=>json({login:'synthetic'});
function stub(responses:Response[]){
  const calls:{url:string,init?:RequestInit}[]=[];
  const fetcher:BrowserFetch=async(input,init)=>{
    calls.push({url:String(input),init});
    const r=responses.shift();if(!r)throw new Error('unexpected request');return r;
  };
  return {calls,fetcher};
}
describe('PF-01 staged console enrollment transport',()=>{
  it('selects only scoped server groups and rejects inconsistent pending rows',async()=>{
    const payload={groups:[{id,name:'empty'}],pending:[],groupsTruncated:false,pendingTruncated:false};
    const a=stub([session(),json(payload),session()]);
    await expect(createStagedEnrollment(origin,origin,'synthetic',a.fetcher).selection()).resolves.toEqual(payload);
    const b=stub([session(),json({...payload,pending:[{deviceId:id,groupId:id,groupName:'other'}]}),session()]);
    await expect(createStagedEnrollment(origin,origin,'synthetic',b.fetcher).selection()).rejects.toThrow();
  });
  it('issues with a fresh CSRF and same-origin no-store, never retries',async()=>{
    const receipt={token_id:id,token:'A'.repeat(43),policy_notice_version:9,expires_in_seconds:300};
    const a=stub([session(),json({csrfToken:'synthetic-csrf'}),json(receipt,201),session()]);
    await expect(createStagedEnrollment(origin,origin,'synthetic',a.fetcher).issue(id)).resolves.toEqual(receipt);
    expect(a.calls[2]).toMatchObject({url:origin+'/api/v1/enrollments',init:{method:'POST',
      credentials:'same-origin',cache:'no-store',redirect:'error',headers:{'X-CSRF-TOKEN':'synthetic-csrf'},
      body:JSON.stringify({group_id:id})}});
    expect(a.calls).toHaveLength(4);
  });
  it('rejects a changed principal after issuance without returning a token',async()=>{
    const a=stub([session(),json({csrfToken:'synthetic-csrf'}),json({token:'secret'},201),json({login:'other'})]);
    await expect(createStagedEnrollment(origin,origin,'synthetic',a.fetcher).issue(id)).rejects.toThrow();
    expect(a.calls).toHaveLength(4);
  });
  it('rejects cacheable results, wrong origin and invalid ids',async()=>{
    const a=stub([session(),json({},200,'public')]);
    await expect(createStagedEnrollment(origin,origin,'synthetic',a.fetcher).selection()).rejects.toThrow();
    expect(()=>createStagedEnrollment(origin,'https://other.example','synthetic',a.fetcher)).toThrow();
    await expect(createStagedEnrollment(origin,origin,'synthetic',a.fetcher).issue('../auth/logout')).rejects.toThrow();
    expect(a.calls).toHaveLength(2);
  });
});
