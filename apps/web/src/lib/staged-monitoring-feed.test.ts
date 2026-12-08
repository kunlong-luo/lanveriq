import { afterEach,describe,expect,it,vi } from 'vitest';
import { startMonitoringFeed, type FeedPhase, type FeedResult } from './staged-monitoring-feed';
const id='00000000-0000-7000-8000-000000000001';
const other='00000000-0000-7000-8000-000000000002';
const ok=<T>(value:T):FeedResult<T>=>({kind:'ok',value});
function socket(){
  const s={onopen:null,onmessage:null,onerror:null,onclose:null,readyState:1,send:vi.fn(),close:vi.fn()};
  return s as unknown as WebSocket & {send:ReturnType<typeof vi.fn>;close:ReturnType<typeof vi.fn>};
}
function message(s:WebSocket,type:string,payload:object){
  s.onmessage?.call(s,{data:JSON.stringify({protocol_version:1,type,payload,
    notification_id:id,server_time:'2026-12-07T12:00:00Z'})} as MessageEvent);
}
async function tick(ms=0){await vi.advanceTimersByTimeAsync(ms);}
function fixture(){
  vi.useFakeTimers();
  const sockets:ReturnType<typeof socket>[]=[];
  const states:[FeedPhase,string|null][]=[];
  const authenticate=vi.fn(async()=>ok(null));
  const readIds=vi.fn(async()=>ok([id]));
  const snapshot=vi.fn(async()=>ok({ids:[id],data:'authoritative'}));
  const controller=startMonitoringFeed<string>({expectedOrigin:'https://console.lanveriq.internal',
    browserOrigin:'https://console.lanveriq.internal',open:url=>{
      expect(url).toBe('wss://console.lanveriq.internal/ws');const s=socket();sockets.push(s);return s;
    },authenticate,readIds,snapshot,publish:(p,d)=>states.push([p,d]),random:()=>1});
  return {sockets,states,authenticate,readIds,snapshot,controller};
}
async function ready(s:WebSocket){message(s,'system.ready',{connection_id:'s',protocol_version:1});await tick();}
async function accepted(s:WebSocket,devices=[id]){
  message(s,'subscription.accepted',{request_id:'initial',device_ids:devices});await tick();
}
afterEach(()=>{vi.clearAllTimers();vi.useRealTimers();});
describe('isolated monitoring reconnect and REST synchronization',()=>{
  it('takes a post-subscription snapshot and merges hints while reading',async()=>{
    const f=fixture();await tick();const s=f.sockets[0];await ready(s);
    expect(f.snapshot).not.toHaveBeenCalled();
    expect(JSON.parse(s.send.mock.calls[0][0])).toEqual({protocol_version:1,type:'subscribe',request_id:'initial',device_ids:[id]});
    let finish!:(r:FeedResult<{ids:string[];data:string}>)=>void;
    f.snapshot.mockImplementationOnce(()=>new Promise(resolve=>{finish=resolve;}));
    await accepted(s);expect(f.states.at(-1)).toEqual(['syncing',null]);
    for(let i=0;i<100;i++)message(s,'system.resync_required',{reason:'committed_health_change'});
    await tick(500);expect(f.snapshot).toHaveBeenCalledTimes(1);
    finish(ok({ids:[id],data:'after subscription'}));await tick(250);
    expect(f.snapshot).toHaveBeenCalledTimes(2);
    expect(f.states.at(-1)).toEqual(['synchronized','authoritative']);f.controller.stop();
  });
  it('clears on disconnect, reauthenticates, subscribes, and reconciles silent loss',async()=>{
    const f=fixture();await tick();await ready(f.sockets[0]);await accepted(f.sockets[0]);
    f.sockets[0].onclose?.call(f.sockets[0],{code:1006} as CloseEvent);
    expect(f.states.at(-1)).toEqual(['reconnecting',null]);await tick(1000);
    expect(f.authenticate).toHaveBeenCalledTimes(2);await ready(f.sockets[1]);
    expect(f.snapshot).toHaveBeenCalledTimes(1);await accepted(f.sockets[1]);
    expect(f.snapshot).toHaveBeenCalledTimes(2);await tick(60250);
    expect(f.snapshot).toHaveBeenCalledTimes(3);f.controller.stop();
  });
  it('rejects mismatched subscription and late callbacks after stop',async()=>{
    const f=fixture();await tick();await ready(f.sockets[0]);await accepted(f.sockets[0],[other]);
    expect(f.states.at(-1)).toEqual(['locked',null]);expect(f.snapshot).not.toHaveBeenCalled();
    await tick(30000);expect(f.sockets).toHaveLength(1);f.controller.stop();
    const g=fixture();await tick();await ready(g.sockets[0]);
    let finish!:(r:FeedResult<{ids:string[];data:string}>)=>void;
    g.snapshot.mockImplementationOnce(()=>new Promise(resolve=>{finish=resolve;}));
    await accepted(g.sockets[0]);g.controller.stop();
    finish(ok({ids:[id],data:'stale'}));await tick();
    expect(g.states).not.toContainEqual(['synchronized','stale']);
  });
  it('does not let an error event hide a subsequent policy close',async()=>{
    const f=fixture();await tick();await ready(f.sockets[0]);await accepted(f.sockets[0]);
    const s=f.sockets[0];
    s.onerror?.call(s,{} as Event);
    expect(f.states.at(-1)).toEqual(['reconnecting',null]);
    s.onclose?.call(s,{code:1008} as CloseEvent);
    expect(f.states.at(-1)).toEqual(['locked',null]);
    await tick(30000);expect(f.sockets).toHaveLength(1);
  });
  it('rejects an unsolicited empty ACK while authorized IDs are still loading',async()=>{
    const f=fixture();await tick();
    let finish!:(r:FeedResult<string[]>)=>void;
    f.readIds.mockImplementationOnce(()=>new Promise(resolve=>{finish=resolve;}));
    await ready(f.sockets[0]);await accepted(f.sockets[0],[]);
    expect(f.states.at(-1)).toEqual(['locked',null]);
    finish(ok([id]));await tick();
    expect(f.snapshot).not.toHaveBeenCalled();expect(f.sockets[0].send).not.toHaveBeenCalled();
  });
  it('does not publish a page whose IDs differ from the admitted subscription',async()=>{
    const f=fixture();await tick();await ready(f.sockets[0]);
    f.snapshot.mockResolvedValueOnce(ok({ids:[other],data:'different page'}));
    await accepted(f.sockets[0]);
    expect(f.states.at(-1)).toEqual(['reconnecting',null]);
    expect(f.states).not.toContainEqual(['synchronized','different page']);
    f.controller.stop();
  });
  it('stops after REST denial instead of automatically retrying authentication',async()=>{
    const f=fixture();await tick();await ready(f.sockets[0]);
    f.snapshot.mockResolvedValueOnce({kind:'forbidden'});await accepted(f.sockets[0]);
    expect(f.states.at(-1)).toEqual(['locked',null]);await tick(60000);
    expect(f.sockets).toHaveLength(1);f.controller.stop();
  });
});
