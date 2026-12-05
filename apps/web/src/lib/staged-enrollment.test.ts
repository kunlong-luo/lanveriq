import { describe, expect, it } from 'vitest';
import {createStagedEnrollment,isPublicLeafHandoffInput,publicLeafHandoff} from './staged-enrollment';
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
  it('pages with only scoped header positions and rejects nonadvancing or malformed pages',async()=>{
    const next='00000000-0000-7000-8000-000000000002';
    const payload={groups:[{id:next,name:'next'}],pending:[],groupsTruncated:false,pendingTruncated:false};
    const a=stub([session(),json(payload),session()]);
    await expect(createStagedEnrollment(origin,origin,'synthetic',a.fetcher)
      .selection({groupsAfter:id,pendingAfter:id})).resolves.toEqual(payload);
    expect(a.calls[1]).toMatchObject({url:origin+'/api/v1/enrollments/selection',
      init:{method:'GET',headers:{'X-Enrollment-Groups-After':id,'X-Enrollment-Pending-After':id}}});
    for(const invalid of [{...payload,groups:[{id,name:'old'}]}, {...payload,groupsTruncated:true},
      {...payload,pendingTruncated:true}, {...payload,groups:[{id:next,name:'next'},{id,name:'old'}]}]){
      const b=stub([session(),json(invalid),session()]);
      await expect(createStagedEnrollment(origin,origin,'synthetic',b.fetcher)
        .selection({groupsAfter:id})).rejects.toThrow();
    }
    const c=stub([]);
    await expect(createStagedEnrollment(origin,origin,'synthetic',c.fetcher)
      .selection({groupsAfter:'../auth/logout'})).rejects.toThrow();
    expect(c.calls).toHaveLength(0);
  });
  it('uses explicit CSRF POST for independent review and refuses a mode downgrade',async()=>{
    const pending={deviceId:id,groupId:id,groupName:'dev'};
    const payload={groups:[{id,name:'dev'}],pending:[pending],groupsTruncated:false,pendingTruncated:false};
    const selected=json(payload);selected.headers.set('X-Lanveriq-Enrollment-Mode','development');
    const a=stub([session(),selected,session()]);
    await expect(createStagedEnrollment(origin,origin,'synthetic',a.fetcher).selection()).resolves.toEqual({...payload,developmentApprovalRequired:true});
    const review={deviceId:id,groupId:id,publicPem:'-----BEGIN CERTIFICATE REQUEST-----\nAQID\n-----END CERTIFICATE REQUEST-----',csrSha256:'a'.repeat(64),spkiSha256:'b'.repeat(64)};
    const confirmed=json(review);confirmed.headers.set('X-Lanveriq-Enrollment-Mode','development');
    const b=stub([session(),json({csrfToken:'synthetic-csrf'}),confirmed,session()]);
    await expect(createStagedEnrollment(origin,origin,'synthetic',b.fetcher).review(pending,true)).resolves.toEqual(review);
    expect(b.calls[2]).toMatchObject({url:origin+'/api/v1/devices/'+id+'/enrollment-csr',
      init:{method:'POST',body:'{}',headers:{'X-CSRF-TOKEN':'synthetic-csrf','X-Lanveriq-Enrollment-Mode':'development'}}});
    const c=stub([session(),json({csrfToken:'synthetic-csrf'}),json(review)]);
    await expect(createStagedEnrollment(origin,origin,'synthetic',c.fetcher).review(pending,true)).rejects.toThrow();
    expect(c.calls).toHaveLength(3);
  });
  it('refuses an ordinary or forged JSON mode in the independent local page',async()=>{
    const payload={groups:[{id,name:'dev'}],pending:[],groupsTruncated:false,pendingTruncated:false};
    for(const data of [payload,{...payload,developmentApprovalRequired:true}]){
      const a=stub([session(),json(data),session()]);
      await expect(createStagedEnrollment(origin,origin,'synthetic',a.fetcher).selection({},true)).rejects.toThrow();
      expect(a.calls).toHaveLength(3);
      expect(a.calls.every(c=>c.init?.method!=='POST')).toBe(true);
    }
    const response=json(payload);response.headers.set('X-Lanveriq-Enrollment-Mode','development');
    const a=stub([session(),response,session()]);
    await expect(createStagedEnrollment(origin,origin,'synthetic',a.fetcher).selection({},true)).resolves.toEqual({...payload,developmentApprovalRequired:true});
  });
  it('prepares an exact independent descriptor before explicitly issuing its matching verifier',async()=>{
    const now=Math.floor(Date.now()/1000);
    const verifier=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',new Uint8Array(32))),
      b=>b.toString(16).padStart(2,'0')).join('');
    const descriptor={adminId:id,groupId:id,sessionVersion:0,serverUid:1000,
      baselineNotBefore:now-10,baselineExpires:now+600,noticeVersion:1,
      lifetimeSeconds:300,preparedAt:now,expiresAt:now+60,verifierSha256:verifier};
    const dev=(value:unknown,status=200)=>{
      const response=json(value,status);
      response.headers.set('X-Lanveriq-Enrollment-Mode','development');return response;
    };
    const receipt={token_id:id,token:'A'.repeat(43),policy_notice_version:1,expires_in_seconds:300};
    const a=stub([session(),json({csrfToken:'synthetic-csrf-first'}),dev(descriptor),session(),
      session(),json({csrfToken:'synthetic-csrf-second'}),dev(receipt,201),session()]);
    const client=createStagedEnrollment(origin,origin,'synthetic',a.fetcher);
    await expect(client.issue(id,true)).rejects.toThrow();
    expect(a.calls).toHaveLength(0);
    const prepared=await client.prepare(id);
    expect(prepared).toEqual(descriptor);
    expect(a.calls).toHaveLength(4);
    expect(a.calls[2]).toMatchObject({url:origin+'/api/v1/enrollments',init:{method:'POST',
      body:JSON.stringify({group_id:id}),headers:{'X-CSRF-TOKEN':'synthetic-csrf-first',
        'X-Lanveriq-Enrollment-Mode':'development','X-Lanveriq-Enrollment-Prepare':'1'}}});
    await expect(client.issue(id,true,prepared)).resolves.toEqual(receipt);
    expect(a.calls).toHaveLength(8);
    expect(a.calls[6]).toMatchObject({url:origin+'/api/v1/enrollments',init:{method:'POST',
      body:JSON.stringify({group_id:id}),headers:{'X-CSRF-TOKEN':'synthetic-csrf-second','X-Lanveriq-Enrollment-Mode':'development'}}});
    expect(a.calls[6].init?.headers).not.toHaveProperty('X-Lanveriq-Enrollment-Prepare');
  });
  it('rejects forged, expired, downgraded or mismatched preparation without fallback',async()=>{
    const now=Math.floor(Date.now()/1000);
    const descriptor={adminId:id,groupId:id,sessionVersion:0,serverUid:1000,
      baselineNotBefore:now-10,baselineExpires:now+600,noticeVersion:1,
      lifetimeSeconds:300 as const,preparedAt:now-1,expiresAt:now+60,verifierSha256:'b'.repeat(64)};
    const dev=(value:unknown,status=200)=>{
      const response=json(value,status);response.headers.set('X-Lanveriq-Enrollment-Mode','development');return response;
    };
    for(const invalid of [{...descriptor,token:'secret'},{...descriptor,groupId:'00000000-0000-7000-8000-000000000002'},
      {...descriptor,expiresAt:now},{...descriptor,expiresAt:now+121},{...descriptor,serverUid:0},
      {...descriptor,baselineExpires:now+200},{...descriptor,verifierSha256:'not-a-verifier'}]){
      const a=stub([session(),json({csrfToken:'synthetic-csrf-test'}),dev(invalid),session()]);
      await expect(createStagedEnrollment(origin,origin,'synthetic',a.fetcher).prepare(id)).rejects.toThrow();
      expect(a.calls.filter(c=>c.init?.method==='POST')).toHaveLength(1);
    }
    const down=stub([session(),json({csrfToken:'synthetic-csrf-test'}),json(descriptor)]);
    await expect(createStagedEnrollment(origin,origin,'synthetic',down.fetcher).prepare(id)).rejects.toThrow();
    const noRequest=stub([]);
    const client=createStagedEnrollment(origin,origin,'synthetic',noRequest.fetcher);
    await expect(client.issue(id,true,{...descriptor,expiresAt:now})).rejects.toThrow();
    await expect(client.issue(id,false,descriptor)).rejects.toThrow();
    expect(noRequest.calls).toHaveLength(0);
    const receipt={token_id:id,token:'A'.repeat(43),policy_notice_version:1,expires_in_seconds:300};
    const mismatch=stub([session(),json({csrfToken:'synthetic-csrf-test'}),dev(receipt,201),session()]);
    await expect(createStagedEnrollment(origin,origin,'synthetic',mismatch.fetcher)
      .issue(id,true,descriptor)).rejects.toThrow('Prepared verifier mismatch');
    expect(mismatch.calls).toHaveLength(4);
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
  it('rejects a noncanonical token receipt before displaying a secret',async()=>{
    const receipt={token_id:id,token:'A'.repeat(42)+'B',policy_notice_version:1,expires_in_seconds:300};
    const a=stub([session(),json({csrfToken:'synthetic-csrf'}),json(receipt,201),session()]);
    await expect(createStagedEnrollment(origin,origin,'synthetic',a.fetcher).issue(id)).rejects.toThrow();
    expect(a.calls).toHaveLength(4);
  });
  it('binds one public PEM to the exact server digest without claiming PKIX trust',async()=>{
    // Deliberately dummy DER bytes: only SHA-256/transport shape is under test.
    const pem='-----BEGIN CERTIFICATE-----\nAQID\n-----END CERTIFICATE-----\n';
    const fingerprint='039058c6f2c0cb492c533b0a4d14ef77cc0f78abccced5287d84a1a2011cfb81';
    await expect(publicLeafHandoff(pem,fingerprint)).resolves.toEqual({pem,fingerprint});
    await expect(publicLeafHandoff(pem.replace(/\n/g,'\r\n'),fingerprint)).resolves.toEqual({pem,fingerprint});
    for(const invalid of [pem+pem,pem.replace('AQID','AQIE'),pem.replace('AQID','AQID='),pem+'PRIVATE KEY','x'.repeat(16385)])
      await expect(publicLeafHandoff(invalid,fingerprint)).resolves.toBeNull();
    await expect(publicLeafHandoff(pem,'0'.repeat(64))).resolves.toBeNull();
  });
  it('rejects unusable independent leaf material before any session or registration request',async()=>{
    const review={deviceId:id,groupId:id,publicPem:'public CSR',csrSha256:'a'.repeat(64),spkiSha256:'b'.repeat(64)};
    const pem='-----BEGIN CERTIFICATE-----\nAQID\n-----END CERTIFICATE-----\n';
    const fingerprint='039058c6f2c0cb492c533b0a4d14ef77cc0f78abccced5287d84a1a2011cfb81';
    const a=stub([]);
    const client=createStagedEnrollment(origin,origin,'synthetic',a.fetcher);
    for(const invalid of [pem+pem,pem.replace('AQID','AQID='),pem.replace('AQID','!'),pem+'PRIVATE KEY',
      pem.replace('AQID','A'.repeat(16384))]){
      expect(isPublicLeafHandoffInput(invalid)).toBe(false);
      await expect(client.register(review,invalid,true)).rejects.toThrow();
    }
    expect(a.calls).toHaveLength(0);
    expect(isPublicLeafHandoffInput(pem)).toBe(true);
    expect(isPublicLeafHandoffInput(pem.replace(/\n/g,'\r\n'))).toBe(true);
    const receipt={deviceId:id,fingerprint,expiresAt:'2030-01-01T00:00:00Z'};
    const confirmed=json(receipt,201);confirmed.headers.set('X-Lanveriq-Enrollment-Mode','development');
    const b=stub([session(),json({csrfToken:'synthetic-csrf'}),confirmed,session()]);
    await expect(createStagedEnrollment(origin,origin,'synthetic',b.fetcher)
      .register(review,pem,true)).resolves.toEqual(receipt);
    expect(b.calls[2]).toMatchObject({init:{method:'POST',body:JSON.stringify({
      csr_sha256:review.csrSha256,certificate_chain_pem:pem
    }),headers:{'X-Lanveriq-Enrollment-Mode':'development','X-CSRF-TOKEN':'synthetic-csrf'}}});
    expect(b.calls).toHaveLength(4);
    // Ordinary scoped transport still delegates chain validation to Server.
    const c=stub([session(),json({csrfToken:'synthetic-csrf'}),json(receipt,201),session()]);
    await expect(createStagedEnrollment(origin,origin,'synthetic',c.fetcher)
      .register(review,pem+pem,false)).resolves.toEqual(receipt);
    expect(c.calls).toHaveLength(4);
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
