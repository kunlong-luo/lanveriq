import { describe, expect, it, vi } from 'vitest';
import { createStagedAdminManagement, validManagementName, type ManagedGroup } from './staged-admin-management';
import type { BrowserFetch } from './staged-console-read';

const origin='https://console.lanveriq.internal';
const group:ManagedGroup={id:'00000000-0000-7000-8000-000000000001',name:'Synthetic group'};
const target={id:'00000000-0000-7000-8000-000000000002',login:'synthetic-target',enabled:true,roles:['it_operator']};
const session=()=>json({login:'synthetic-owner'});
function json(data:unknown){return new Response(JSON.stringify(data),{status:200,headers:{
  'Content-Type':'application/json','Cache-Control':'no-store'}});}
function empty(){return new Response(null,{status:204,headers:{'Cache-Control':'no-store'}});}
function mock(...responses:Response[]){
  const fetcher=vi.fn<BrowserFetch>();
  for(const response of responses)fetcher.mockResolvedValueOnce(response);
  return {fetcher,client:createStagedAdminManagement(origin,origin,'synthetic-owner',fetcher)};
}
describe('PF-06 isolated management transport',()=>{
  it('accepts only scoped bounded projections, rechecks the same principal and sends same-origin no-store requests',async()=>{
    const {client,fetcher}=mock(session(),json({items:[group],nextCursor:null}),session());
    expect(await client.groups()).toEqual({items:[group],nextCursor:null});
    expect(fetcher).toHaveBeenCalledTimes(3);
    expect(String(fetcher.mock.calls[1][0])).toBe(origin+'/api/v1/admin/groups?limit=50');
    expect(fetcher.mock.calls[1][1]).toMatchObject({method:'GET',cache:'no-store',credentials:'same-origin',redirect:'error'});
  });
  it('rejects additional fields and duplicate or stale identifiers',async()=>{
    for(const items of [[{...group,passwordHash:'not-a-secret'}],[group,group]]){
      const {client}=mock(session(),json({items,nextCursor:null}),session());
      await expect(client.groups()).rejects.toThrow();
    }
    const {client}=mock(session(),json({items:[group],nextCursor:null}),session());
    await expect(client.groups(group.id)).rejects.toThrow();
  });
  it('rejects a changed principal after a successful data response',async()=>{
    const {client}=mock(session(),json({items:[group],nextCursor:null}),json({login:'other'}));
    await expect(client.groups()).rejects.toThrow();
  });
  it('requests explicit audited metadata only on demand',async()=>{
    const {client,fetcher}=mock(session(),json({items:[],nextCursor:null}),session());
    await client.audit(group.id);
    expect(fetcher.mock.calls[1][1]?.headers).toEqual({'X-Lanveriq-Audit-Read':'management'});
    expect(String(fetcher.mock.calls[1][0])).toContain('/audit?limit=50');
  });
  it('binds role and session operations to exact group/member confirmation and fresh CSRF',async()=>{
    for(const kind of ['role','sessions','remove'] as const){
      const {client,fetcher}=mock(session(),json({csrfToken:'synthetic-csrf'}),empty(),session());
      if(kind==='role')await client.apply({kind,group,member:target,role:'security_auditor',grant:true});
      else await client.apply({kind,group,member:target});
      const init=fetcher.mock.calls[2][1];
      expect(init?.method).toBe('POST');
      expect(init?.body).toBeUndefined();
      const headers=init?.headers as Record<string,string>;
      expect(headers['X-CSRF-TOKEN']).toBe('synthetic-csrf');
      expect(headers[kind==='role'?'X-Lanveriq-Confirm-Role':kind==='remove'?'X-Lanveriq-Confirm-Member-Removal':'X-Lanveriq-Confirm-Sessions'])
        .toBe(group.id+'/'+target.id+(kind==='role'?'/security_auditor/grant':''));
      expect(fetcher).toHaveBeenCalledTimes(4);
    }
  });
  it('never retries an ambiguous mutation and never sends a write without CSRF',async()=>{
    const {client,fetcher}=mock(session(),json({csrfToken:'synthetic-csrf'}),new Response(null,{status:503}));
    await expect(client.apply({kind:'sessions',group,member:target})).rejects.toThrow();
    expect(fetcher).toHaveBeenCalledTimes(3);
    const missing=mock(session(),new Response(null,{status:403}));
    await expect(missing.client.apply({kind:'device',id:target.id,label:'synthetic device'})).rejects.toThrow();
    expect(missing.fetcher).toHaveBeenCalledTimes(2);
  });
  it('validates bounded names and refuses a foreign browser origin',()=>{
    expect(validManagementName('设备组')).toBe(true);
    expect(validManagementName(' local')).toBe(false);
    expect(validManagementName('local-test-devices')).toBe(false);
    expect(validManagementName('a'.repeat(121))).toBe(false);
    expect(()=>createStagedAdminManagement(origin,'https://other.example','synthetic-owner',vi.fn())).toThrow();
  });
});
