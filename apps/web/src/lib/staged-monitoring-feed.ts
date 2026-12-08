import { canonicalConsoleOrigin } from './staged-console-read';
import { isCanonicalUuid } from './uuid';

export type FeedPhase = 'connecting' | 'subscribing' | 'syncing' | 'synchronized' |
  'reconnecting' | 'locked' | 'unavailable';
export type FeedResult<T> = {kind:'ok'; value:T} |
  {kind:'signed_out' | 'forbidden' | 'throttled' | 'unavailable'};
type Socket = Pick<WebSocket,'onopen'|'onmessage'|'onerror'|'onclose'|'send'|'close'|'readyState'>;
type FeedOptions<T> = {
  expectedOrigin:string; browserOrigin:string;
  open:(url:string)=>Socket;
  authenticate:(signal:AbortSignal)=>Promise<FeedResult<null>>;
  readIds:(signal:AbortSignal)=>Promise<FeedResult<readonly string[]>>;
  snapshot:(signal:AbortSignal)=>Promise<FeedResult<{ids:readonly string[]; data:T}>>;
  publish:(phase:FeedPhase,data:T|null)=>void;
  random?:()=>number;
};
const MAX_RETRIES=5, DEADLINE=10000, POLL=60000, COALESCE=250;
const ZERO='00000000-0000-0000-0000-000000000000';
function ids(value:unknown):string[]|null {
  if (!Array.isArray(value)||value.length>10||value.some(id=>!isCanonicalUuid(id)||
      id!==id.toLowerCase()||id===ZERO)||new Set(value).size!==value.length) return null;
  return [...value].sort();
}
function same(a:readonly string[],b:readonly string[]){return a.length===b.length&&a.every((id,i)=>id===b[i]);}
function object(value:unknown):Record<string,unknown>|null{
  return value!==null&&typeof value==='object'&&!Array.isArray(value)?value as Record<string,unknown>:null;
}
function envelope(raw:unknown){
  if(typeof raw!=='string'||raw.length>4096||new TextEncoder().encode(raw).length>4096)return null;
  try{
    const m=object(JSON.parse(raw));
    if(!m||Object.keys(m).length!==5||m.protocol_version!==1||
      !isCanonicalUuid(m.notification_id)||typeof m.server_time!=='string'||
      !Number.isFinite(Date.parse(m.server_time))||typeof m.type!=='string')return null;
    const payload=object(m.payload);
    return payload?{type:m.type,payload}:null;
  }catch{return null;}
}
type Cycle={abort:AbortController; socket:Socket|null; phase:FeedPhase; ids:string[];
  dirty:boolean; reading:boolean; awaitingAck:boolean; transportError:boolean; deadline:ReturnType<typeof setTimeout>|null;
  refresh:ReturnType<typeof setTimeout>|null; poll:ReturnType<typeof setTimeout>|null};

/** In-memory, one socket/operation generation. All actual data comes from
 * scoped REST; no WS payload can become a row or counter. The owner must
 * stop on pagehide, offline, hidden tab or logout (no automatic unlock). */
export function startMonitoringFeed<T>(o:FeedOptions<T>){
  const origin=canonicalConsoleOrigin(o.expectedOrigin);
  if(canonicalConsoleOrigin(o.browserOrigin)!==origin)throw new Error('Console origin mismatch');
  const url='wss://'+new URL(origin).host+'/ws';
  let active:Cycle|null=null, stopped=false, retries=0;
  let retry:ReturnType<typeof setTimeout>|null=null;
  const live=(c:Cycle)=>!stopped&&active===c&&!c.abort.signal.aborted;
  function clear(timer:ReturnType<typeof setTimeout>|null){if(timer!==null)clearTimeout(timer);}
  function dispose(c:Cycle){
    if(active===c)active=null;
    c.abort.abort();clear(c.deadline);clear(c.refresh);clear(c.poll);
    const socket=c.socket;
    if(socket){socket.onopen=null;socket.onmessage=null;socket.onerror=null;socket.onclose=null;
      try{socket.close();}catch{/* disconnected */}}
  }
  function terminal(c:Cycle,phase:'locked'|'unavailable'){
    if(!live(c))return;
    dispose(c);stopped=true;clear(retry);o.publish(phase,null);
  }
  function reconnect(c:Cycle){
    if(!live(c))return;
    dispose(c);
    if(retries>=MAX_RETRIES){stopped=true;o.publish('unavailable',null);return;}
    o.publish('reconnecting',null);
    const jitter=Math.min(1,Math.max(0,(o.random??Math.random)()));
    const delay=Math.min(30000,1000*2**retries)*(0.75+0.25*jitter);
    retries++;
    retry=setTimeout(()=>{retry=null;if(!stopped)void connect();},delay);
  }
  function phase(c:Cycle,p:FeedPhase,data:T|null=null){if(live(c)){c.phase=p;o.publish(p,data);}}
  function deadline(c:Cycle){clear(c.deadline);c.deadline=setTimeout(()=>reconnect(c),DEADLINE);}
  function result<V>(c:Cycle,r:FeedResult<V>):r is {kind:'ok';value:V}{
    if(!live(c)||c.transportError)return false;
    if(r.kind==='ok')return true;
    if(r.kind==='unavailable')reconnect(c);else terminal(c,'locked');
    return false;
  }
  function schedule(c:Cycle){
    if(!live(c)||c.transportError||!['syncing','synchronized'].includes(c.phase))return;
    c.dirty=true;
    if(c.reading||c.refresh!==null)return;
    c.refresh=setTimeout(()=>{c.refresh=null;void synchronize(c);},COALESCE);
  }
  async function synchronize(c:Cycle){
    if(!live(c)||c.reading)return;
    c.reading=true;c.dirty=false;clear(c.poll);phase(c,'syncing');deadline(c);
    try{
      const r=await o.snapshot(c.abort.signal);
      if(!result(c,r))return;
      const fresh=ids(r.value.ids);
      if(!fresh){terminal(c,'locked');return;}
      if(!same(fresh,c.ids)){reconnect(c);return;}
      clear(c.deadline);c.deadline=null;retries=0;
      phase(c,'synchronized',r.value.data);
      c.poll=setTimeout(()=>{c.poll=null;schedule(c);},POLL);
    }catch{reconnect(c);}
    finally{c.reading=false;if(live(c)&&c.dirty)schedule(c);}
  }
  async function subscribe(c:Cycle){
    phase(c,'subscribing');deadline(c);
    try{
      const r=await o.readIds(c.abort.signal);
      if(!result(c,r))return;
      const requested=ids(r.value);
      if(!requested){terminal(c,'locked');return;}
      c.ids=requested;
      if(c.socket?.readyState!==1){reconnect(c);return;}
      c.awaitingAck=true;
      c.socket.send(JSON.stringify({protocol_version:1,type:'subscribe',request_id:'initial',device_ids:requested}));
      deadline(c);
    }catch{reconnect(c);}
  }
  async function connect(){
    const c:Cycle={abort:new AbortController(),socket:null,phase:'connecting',ids:[],
      dirty:false,reading:false,awaitingAck:false,transportError:false,deadline:null,refresh:null,poll:null};
    active=c;phase(c,'connecting');deadline(c);
    try{
      const auth=await o.authenticate(c.abort.signal);
      if(!result(c,auth))return;
      const socket=o.open(url);c.socket=socket;deadline(c);
      socket.onopen=()=>{if(live(c))deadline(c);};
      socket.onerror=()=>{
        if(!live(c)||c.transportError)return;
        // Native error commonly precedes the authoritative close event.
        // Clear now, wait for policy close or bounded fallback, never
        // discard a pending 1008 by disposing the socket prematurely.
        c.transportError=true;clear(c.poll);clear(c.refresh);
        phase(c,'reconnecting');deadline(c);
      };
      socket.onclose=event=>{
        if([1003,1007,1008,1009].includes(event.code))terminal(c,'locked');else reconnect(c);
      };
      socket.onmessage=event=>{
        if(!live(c)||c.transportError)return;
        const m=envelope(event.data);
        if(!m){terminal(c,'locked');return;}
        if(m.type==='system.ready'&&c.phase==='connecting'&&
          Object.keys(m.payload).length===2&&m.payload.protocol_version===1&&typeof m.payload.connection_id==='string'&&m.payload.connection_id.length>0){
          void subscribe(c);return;
        }
        if(m.type==='subscription.rejected'){terminal(c,'locked');return;}
        if(m.type==='subscription.accepted'&&c.phase==='subscribing'&&c.awaitingAck&&
          Object.keys(m.payload).length===2&&m.payload.request_id==='initial'){
          const accepted=ids(m.payload.device_ids);
          if(!accepted||!same(accepted,c.ids)){terminal(c,'locked');return;}
          c.awaitingAck=false;void synchronize(c);return;
        }
        if(m.type==='system.resync_required'&&
           Object.keys(m.payload).length===1&&typeof m.payload.reason==='string'&&
           ['committed_health_change','periodic_reconciliation'].includes(m.payload.reason)&&
           ['syncing','synchronized'].includes(c.phase)){schedule(c);return;}
        terminal(c,'locked');
      };
    }catch{reconnect(c);}
  }
  void connect();
  return {refresh(){if(active)schedule(active);},stop(){
    stopped=true;clear(retry);if(active)dispose(active);
  }};
}
