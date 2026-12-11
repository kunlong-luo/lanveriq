'use client';

import { useEffect, useState, useRef } from 'react';
import { DeviceDirectory, statusLabel, type DirectoryState } from './components/device-directory';
import { DeviceDetailTabs } from './components/device-detail-tabs';
import { ScopedMonitoringMetrics } from './components/health-sections';
import { createStagedNextConsoleAuth } from './lib/staged-console-auth';
import { createStagedConsoleReader, type BrowserFetch } from './lib/staged-console-read';
import { isConsistentScopedDirectoryPage, sameScopedDirectoryMembership, parseScopedConsoleOverview, type ScopedConsoleOverview } from './lib/staged-console-overview';
import type { ScopedDeviceDetail } from './lib/console-device-projection';
import { startMonitoringFeed, type FeedPhase, type FeedResult } from './lib/staged-monitoring-feed';

type Snapshot={page:Extract<DirectoryState,{kind:'ready'}>; overview:ScopedConsoleOverview;
  detail:ScopedDeviceDetail|null};
const origin='https://console.lanveriq.internal';
const messages:Record<FeedPhase,string>={
  connecting:'正在验证会话并连接实时通道', subscribing:'正在授权设备订阅',
  syncing:'正在读取权威 REST 快照', synchronized:'实时通道已订阅；数据来自最近 REST 快照',
  reconnecting:'实时连接中断，正在重新验证并连接；旧数据已清除',
  locked:'授权无法确认，实时通道已锁定', unavailable:'实时通道不可用，已停止自动重试',
};

/** Explicit isolated route candidate only. Parent locks on hide/offline/logout.
 * Never import from ordinary app routes or shared components. */
export function StagedRealtimeMonitoring({principal,onLocked}:Readonly<{principal:string;onLocked:()=>void}>){
  const [phase,setPhase]=useState<FeedPhase>('connecting');
  const [snapshot,setSnapshot]=useState<Snapshot|null>(null);
  const selected=useRef<string|null>(null);
  const [navigation,setNavigation]=useState<{after:string|null; previous:readonly (string|null)[]; generation:number}>(
    {after:null,previous:[],generation:0});
  const navigationGeneration=useRef(0);
  const resultHeading=useRef<HTMLHeadingElement>(null);
  const focusResult=useRef<{principal:string;generation:number;selection:string|null}|null>(null);
  const feed=useRef<ReturnType<typeof startMonitoringFeed<Snapshot>>|null>(null);
  const lock=useRef(onLocked);
  useEffect(()=>{lock.current=onLocked;},[onLocked]);
  useEffect(()=>{
    const request=focusResult.current;
    if(!request||phase!=='synchronized'||!snapshot)return;
    if(request.principal!==principal||request.generation!==navigationGeneration.current||
        request.selection!==selected.current){focusResult.current=null;return;}
    // A dirty refresh can finish an earlier selection before the requested
    // detail arrives. Never focus an unrelated or stale result.
    if(request.selection===null ? snapshot.detail!==null :
        snapshot.detail?.kind!=='ready'||snapshot.detail.row.id!==request.selection)return;
    focusResult.current=null;
    // The activating control has been unmounted. Do not steal focus if the
    // user moved elsewhere during the authorized read or left the document.
    if(document.visibilityState==='visible'&&document.hasFocus()&&
        (document.activeElement===document.body||document.activeElement===document.documentElement)){
      resultHeading.current?.focus();
    }
  },[phase,snapshot,principal]);
  useEffect(()=>{
    let active=true;
    const current=()=>active&&navigationGeneration.current===navigation.generation;
    function clients(signal:AbortSignal){
      const fetcher:BrowserFetch=(input,init)=>window.fetch(input,{...init,
        signal:AbortSignal.any([signal,AbortSignal.timeout(10000)])});
      return {auth:createStagedNextConsoleAuth(origin,window.location.origin,fetcher,async()=>{}),
        reader:createStagedConsoleReader(origin,window.location.origin,fetcher)};
    }
    async function authenticate(signal:AbortSignal):Promise<FeedResult<null>>{
      const s=await clients(signal).auth.session();
      if(s.kind==='authenticated')return s.login===principal?{kind:'ok',value:null}:{kind:'forbidden'};
      return {kind:s.kind==='invalid_credentials'?'signed_out':s.kind};
    }
    async function readPage(signal:AbortSignal):Promise<FeedResult<Snapshot['page']>>{
      const s=await authenticate(signal);if(s.kind!=='ok')return s;
      const page=await clients(signal).reader.list({limit:10, ...(navigation.after?{after:navigation.after}:{})});
      if(page.kind==='ready')return {kind:'ok',value:page};
      return {kind:page.kind==='loading'||page.kind==='unconnected'?'unavailable':page.kind};
    }
    function publish(p:FeedPhase,data:Snapshot|null){
      if(!current())return;
      if(p==='locked'||p==='unavailable'||p==='reconnecting')focusResult.current=null;
      setSnapshot(data);setPhase(p);
      if(p==='locked')lock.current();
    }
    try{
      feed.current=startMonitoringFeed<Snapshot>({
        expectedOrigin:origin,browserOrigin:window.location.origin,open:url=>new WebSocket(url),
        authenticate,
        readIds:async signal=>{
          const p=await readPage(signal);
          return p.kind==='ok'?{kind:'ok',value:p.value.rows.map(row=>row.id)}:p;
        },
        snapshot:async signal=>{
          const p=await readPage(signal);if(p.kind!=='ok')return p;
          const {reader}=clients(signal);
          const response=await reader.overview();
          if(response.kind!=='ok')return {kind:response.kind==='not_found'?'unavailable':response.kind};
          const overview=parseScopedConsoleOverview(response.data);
          if(!overview||!isConsistentScopedDirectoryPage(p.value,overview,!!navigation.after))return {kind:'unavailable'};
          let detail:ScopedDeviceDetail|null=null;
          const id=selected.current;
          if(id){
            detail=p.value.rows.some(row=>row.id===id)?await reader.scopedDetail(id):{kind:'not_found'};
            if(detail.kind==='not_found')return {kind:'unavailable'};
            if(detail.kind!=='ready')return {kind:detail.kind};
          }
          // Confirm live page membership after overview/detail, including
          // same-ID group moves. Use the newer authorized rows, not old rows.
          // This is a bounded defensive reread, not an atomic DB snapshot.
          const latest=await readPage(signal);if(latest.kind!=='ok')return latest;
          if(!sameScopedDirectoryMembership(p.value,latest.value)||
              !isConsistentScopedDirectoryPage(latest.value,overview,!!navigation.after))return {kind:'unavailable'};
          if(detail?.kind==='ready'){
            // Capture the narrowed immutable row before the callback.
            // detail is reassigned below when selection changes, so its
            // discriminant cannot be preserved inside Array.some.
            const authorizedDetail=detail.row;
            if(!latest.value.rows.some(row=>row.id===authorizedDetail.id&&
                row.groupId===authorizedDetail.groupId&&row.label===authorizedDetail.label)){
              return {kind:'unavailable'};
            }
          }
          const s=await authenticate(signal);if(s.kind!=='ok')return s;
          if(!current())return {kind:'unavailable'};
          // Selection is ephemeral; a later click must not restore old detail.
          if(id!==selected.current)detail=null;
          return {kind:'ok',value:{ids:latest.value.rows.map(row=>row.id),data:{page:latest.value,overview,detail}}};
        },publish,
      });
    }catch{publish('locked',null);}
    const stop=()=>{active=false;focusResult.current=null;feed.current?.stop();feed.current=null;setSnapshot(null);};
    const visibility=()=>{if(document.visibilityState==='hidden')stop();};
    const focus=()=>{if(active&&document.visibilityState==='visible')feed.current?.refresh();};
    document.addEventListener('visibilitychange',visibility);
    window.addEventListener('pagehide',stop);window.addEventListener('offline',stop);
    window.addEventListener('focus',focus);
    return ()=>{active=false;feed.current?.stop();feed.current=null;
      document.removeEventListener('visibilitychange',visibility);
      window.removeEventListener('pagehide',stop);window.removeEventListener('offline',stop);
      window.removeEventListener('focus',focus);};
  },[principal,navigation]);
  function navigate(after:string|null,previous:readonly (string|null)[]){
    // Close synchronously before any React effect can publish old rows.
    navigationGeneration.current+=1;
    focusResult.current={principal,generation:navigationGeneration.current,selection:null};
    feed.current?.stop();feed.current=null;selected.current=null;
    setSnapshot(null);setPhase('connecting');
    setNavigation({after,previous,generation:navigationGeneration.current});
  }
  function detail(id:string|null){
    focusResult.current={principal,generation:navigationGeneration.current,selection:id};
    selected.current=id;setSnapshot(null);setPhase('syncing');feed.current?.refresh();
  }
  return <section aria-label="隔离实时监控" data-monitoring-feed={phase}>
    <p role="status" aria-live="polite">{messages[phase]}</p>
    {snapshot&&phase==='synchronized'&&<>
      <ScopedMonitoringMetrics overview={snapshot.overview} testIdPrefix="route-metric-" subscribed/>
      <button type="button" className="secondary-action" onClick={()=>feed.current?.refresh()}>重新同步</button>
      {snapshot.detail?<section aria-label="当前已授权设备详情">
        <button type="button" className="secondary-action" onClick={()=>detail(null)}>返回监控列表</button>
        {snapshot.detail.kind==='ready'?<>
          <h2 tabIndex={-1} ref={resultHeading}>{snapshot.detail.row.label}</h2>
          <p>连接状态：{statusLabel[snapshot.detail.row.connectivity]}</p>
          <DeviceDetailTabs row={snapshot.detail.row}/>
        </>:<p>设备不存在或当前账号无权访问。</p>}
      </section>:<>
        <h2 tabIndex={-1} ref={resultHeading}>终端健康列表</h2>
        <p className="freshness-note">实时订阅当前页最多 10 台；统计覆盖全部当前授权设备。切页会重新验证权限与订阅。</p>
        <DeviceDirectory state={snapshot.page} allowDetailNavigation={false}
          externalPagination onOpenDetail={id=>detail(id)}/>
        <nav className="staged-view-tabs" aria-label="授权监控分页">
          <button type="button" className="secondary-action" disabled={!navigation.after}
            onClick={()=>navigate(null,[])}>首页</button>
          <button type="button" className="secondary-action" disabled={navigation.previous.length===0}
            onClick={()=>navigate(navigation.previous.at(-1)??null,navigation.previous.slice(0,-1))}>上一页</button>
          <span role="status">当前页 {snapshot.page.rows.length} 台 · 总计 {snapshot.overview.total} 台</span>
          <button type="button" className="secondary-action" disabled={!snapshot.page.hasMore||!snapshot.page.nextCursor}
            onClick={()=>{if(snapshot.page.nextCursor)navigate(snapshot.page.nextCursor,[...navigation.previous,navigation.after].slice(-100));}}>下一页</button>
        </nav>
      </>}
    </>}
  </section>;
}
