'use client';

import { useEffect, useState, type ReactNode } from 'react';
import { Dialog } from '@base-ui/react/dialog';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import {
  Activity, BarChart3, Bell, BookOpen, ChevronRight, CircleHelp,
  LayoutDashboard, Layers3, Menu, Monitor, Plus, Settings2, ShieldCheck, X,
  type LucideIcon,
} from 'lucide-react';
import { activeConsoleRoute, consoleRoutes, type ConsoleRoute } from '../lib/console-navigation';
import { ConsoleCommandPalette } from './console-command-palette';

const routeIcons: Record<ConsoleRoute['id'], LucideIcon> = {
  overview: LayoutDashboard,
  devices: Monitor,
  monitoring: Activity,
  alerts: Bell,
  enrollment: Plus,
  policies: Layers3,
  reports: BarChart3,
  settings: Settings2,
  'design-system': BookOpen,
};

function NavigationLinks({ current, onNavigate, localOwner = false, developmentEnrollment=false, ownerMonitoring=false }: Readonly<{
  current: ConsoleRoute | null;
  onNavigate?: () => void;
  localOwner?: boolean;
  developmentEnrollment?:boolean;
  ownerMonitoring?:boolean;
}>) {
  return <nav className="navigation" aria-label="主导航">
    {consoleRoutes.map(({ href, label, id, planned }) => {
      const Icon = routeIcons[id];
      if (localOwner && (developmentEnrollment ? id !== 'enrollment' : id !== 'devices' && !(ownerMonitoring && id==='monitoring'))) return <span key={href} className="nav-item"
        aria-disabled="true"><Icon size={18} aria-hidden="true"/><span>{label}</span>
        <span className="bc-nav-planned">未开放</span></span>;
      return <Link key={href} href={href} onClick={onNavigate}
        className={`nav-item${current?.href === href ? ' selected' : ''}`}
        aria-current={current?.href === href ? 'page' : undefined}>
        <Icon size={18} aria-hidden="true" /><span>{label}</span>
        {planned && <span className="bc-nav-planned" aria-label="规划模块">设计</span>}
        {current?.href === href &&
          <ChevronRight size={14} className="nav-chevron" aria-hidden="true"/>}
      </Link>;
    })}
  </nav>;
}

function ConsoleBrand({ onNavigate, localOwner = false, developmentEnrollment=false }: Readonly<{ onNavigate?: () => void; localOwner?: boolean; developmentEnrollment?:boolean }>) {
  return <Link href={localOwner ? (developmentEnrollment?'/enrollment':'/devices') : '/overview'} className="brand" aria-label={localOwner ? (developmentEnrollment?'Lanveriq 设备注册':'Lanveriq 终端资产') : 'Lanveriq 概览'}
    onClick={onNavigate}>
    <span className="brand-mark" aria-hidden="true"><Layers3 size={24} /></span>
    <span><strong>Lanveriq</strong><small>ENTERPRISE CONSOLE</small></span>
  </Link>;
}

function PreviewSafetyNotice({localOwner = false,developmentEnrollment=false,ownerMonitoring=false,ownerManagement=false}: Readonly<{localOwner?: boolean;developmentEnrollment?:boolean;ownerMonitoring?:boolean;ownerManagement?:boolean}>) {
  return <div className="sidebar-notice">
    <ShieldCheck size={20} aria-hidden="true" />
    <span><strong>{localOwner ? (developmentEnrollment?'本机独立开发':ownerManagement?'本机隔离管理候选':'本机授权 · 只读') : '独立安全预览'}</strong><small>{localOwner ? (developmentEnrollment?'注册写入需独立批准':(ownerManagement?'管理操作需服务器确认':ownerMonitoring?'隔离构建：授权监控与资产':'仅开放授权设备列表')) : '无真实设备、管理员会话或业务数据'}</small></span>
  </div>;
}

/**
 * NXT-15: replace our handwritten mobile overlay/focus/Escape implementation
 * with Base UI Dialog's focus trap, dismissal and focus restoration.
 * Desktop sidebar remains ordinary semantic navigation, not a dialog.
 * The entire preview is disconnected from all business APIs.
 */
export function ConsoleShell({ children, localOwner = false,developmentEnrollment=false,ownerMonitoring=false,ownerMonitoringActive=false,ownerManagement=false }: Readonly<{ children: ReactNode; localOwner?: boolean;developmentEnrollment?:boolean;ownerMonitoring?:boolean;ownerMonitoringActive?:boolean;ownerManagement?:boolean }>) {
  const pathname = usePathname();
  const monitoring=localOwner&&!developmentEnrollment&&ownerMonitoring;
  const current = activeConsoleRoute(localOwner&&!developmentEnrollment ? (monitoring&&ownerMonitoringActive?'/monitoring':'/devices') : pathname);
  const [mobileOpen, setMobileOpen] = useState(false);

  useEffect(() => {
    setMobileOpen(false);
  }, [pathname]);

  return <>
    <a href="#main" className="skip-to-content">跳转到主要内容</a>
    <div className="shell bc-console">
      <aside id="console-sidebar" className="sidebar">
        <div className="bc-brand-row"><ConsoleBrand localOwner={localOwner} developmentEnrollment={developmentEnrollment} /></div>
        <p className="nav-label">WORKSPACE / 工作空间</p>
        <NavigationLinks current={current} localOwner={localOwner} developmentEnrollment={developmentEnrollment} ownerMonitoring={monitoring} />
        <PreviewSafetyNotice localOwner={localOwner} developmentEnrollment={developmentEnrollment} ownerMonitoring={monitoring} ownerManagement={ownerManagement} />
        <p className="bc-sidebar-signoff">LANVERIQ / PRIVATE BY DESIGN</p>
      </aside>
      <div className="workspace">
        <header className="topbar">
          <div className="bc-header-left">
            <Dialog.Root open={mobileOpen} onOpenChange={setMobileOpen}>
              <Dialog.Trigger type="button" className="bc-menu-button"
                aria-label="打开导航" aria-controls="console-mobile-navigation">
                <Menu size={21} aria-hidden="true"/>
              </Dialog.Trigger>
              <Dialog.Portal>
                <Dialog.Backdrop className="bc-base-dialog-backdrop" />
                <Dialog.Popup id="console-mobile-navigation" className="bc-mobile-sheet">
                  <div className="bc-brand-row">
                    <ConsoleBrand localOwner={localOwner} developmentEnrollment={developmentEnrollment} onNavigate={() => setMobileOpen(false)} />
                    <Dialog.Close type="button" className="bc-close-nav" aria-label="关闭导航">
                      <X size={20} aria-hidden="true" />
                    </Dialog.Close>
                  </div>
                  <Dialog.Title className="sr-only">Lanveriq 移动端主导航</Dialog.Title>
                  <Dialog.Description className="sr-only">
                    选择一个工作空间页面；关闭后焦点返回菜单按钮。
                  </Dialog.Description>
                  <p className="nav-label">WORKSPACE / 工作空间</p>
                  <NavigationLinks current={current} localOwner={localOwner} developmentEnrollment={developmentEnrollment} ownerMonitoring={monitoring} onNavigate={() => setMobileOpen(false)} />
                  <PreviewSafetyNotice localOwner={localOwner} developmentEnrollment={developmentEnrollment} ownerMonitoring={monitoring} ownerManagement={ownerManagement} />
                  <p className="bc-sidebar-signoff">LANVERIQ / PRIVATE BY DESIGN</p>
                </Dialog.Popup>
              </Dialog.Portal>
            </Dialog.Root>
            <div className="breadcrumb"><span>工作空间</span>
              <ChevronRight size={15} aria-hidden="true" />
              <strong>{current?.label ?? '管理控制台'}</strong>
            </div>
          </div>
          <div className="top-actions">
            {localOwner ? <span className="backend-state"><ShieldCheck size={15}/> {developmentEnrollment?'独立开发':ownerManagement?'管理验收候选':'本机只读'}</span> : <>
            <ConsoleCommandPalette />
            <span className="backend-state"><span aria-hidden="true" />业务 API 未连接</span>
            <button type="button" disabled aria-label="通知尚未接入" className="icon-button">
              <Bell size={19}/></button>
            <Link href="/design-system" className="icon-button bc-help-link"
              aria-label="查看设计系统与交互规范"><CircleHelp size={19}/></Link>
            <Link href="/login" className="demo-avatar"
              aria-label="查看尚未开放的管理员登录">DEMO</Link></>}
          </div>
        </header>
        <main id="main" tabIndex={-1} className="main-content">
          {localOwner ? <div className="warning-banner" role="status">
            <ShieldCheck size={17} aria-hidden="true"/><strong>{developmentEnrollment?'本机独立开发 · 逐动作审批':ownerManagement?'本机隔离管理候选':'本机授权验收 · 只读'}</strong>
            <span>{developmentEnrollment?'注册仅限独立批准范围；生产与普通设备操作关闭。':ownerManagement?'管理动作必须经服务端授权与明确确认；生产入口关闭。':'生产入口、注册及设备操作关闭。'}</span>
          </div> : <div className="warning-banner" role="status">
            <span className="bc-preview-dot" aria-hidden="true"/>
            <strong>独立预览 · 不含真实数据</strong>
            <span>Next.js App Router 设计预览；未连接 PostgreSQL、Redis、业务 API 或真实终端。</span>
            <span className="bc-preview-label">PREVIEW ONLY</span>
          </div>}
          {children}
        </main>
        <footer className="footer">
          {localOwner ? (developmentEnrollment?'Lanveriq · 独立开发注册 · 非生产环境':ownerManagement?'Lanveriq · 隔离管理候选 · 非生产环境':'Lanveriq · 本机授权只读 · 非生产环境') : 'Lanveriq · B+C 设计预览 · 尚未开放真实管理员登录、设备监控或操作'}
        </footer>
      </div>
    </div>
  </>;
}
