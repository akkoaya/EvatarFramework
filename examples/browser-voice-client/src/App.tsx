import { Activity, AudioLines, Bot, Boxes, Gauge, Menu, Radio, X } from 'lucide-react'
import { lazy, Suspense, useState } from 'react'
import { NavLink, Navigate, Route, Routes } from 'react-router-dom'

const Overview = lazy(() => import('./pages/Overview').then(module => ({ default: module.Overview })))
const Providers = lazy(() => import('./pages/Providers').then(module => ({ default: module.Providers })))
const AudioLab = lazy(() => import('./pages/AudioLab').then(module => ({ default: module.AudioLab })))
const ModelLab = lazy(() => import('./pages/ModelLab').then(module => ({ default: module.ModelLab })))
const SessionTest = lazy(() => import('./pages/SessionTest').then(module => ({ default: module.SessionTest })))
const Benchmarks = lazy(() => import('./pages/Benchmarks').then(module => ({ default: module.Benchmarks })))

const navigation = [
  { to: '/overview', label: '概览', icon: Activity },
  { to: '/providers', label: '供应商', icon: Boxes },
  { to: '/audio', label: '音频实验室', icon: AudioLines },
  { to: '/models', label: '模型实验室', icon: Bot },
  { to: '/session', label: '会话测试', icon: Radio },
  { to: '/benchmarks', label: '基准测试', icon: Gauge },
]

export function App() {
  const [open, setOpen] = useState(false)
  return <div className="app-shell">
    <aside className={open ? 'sidebar open' : 'sidebar'}>
      <div className="brand"><span className="brand-mark">EF</span><div><strong>EvatarFramework</strong><small>Operations Console</small></div></div>
      <nav>{navigation.map(({ to, label, icon: Icon }) => <NavLink key={to} to={to} onClick={() => setOpen(false)}><Icon size={17} />{label}</NavLink>)}</nav>
      <div className="local-badge"><span />LOCALHOST ONLY</div>
    </aside>
    {open && <button className="scrim" aria-label="关闭导航" onClick={() => setOpen(false)} />}
    <div className="app-main">
      <header className="topbar">
        <button className="icon-button mobile-menu" onClick={() => setOpen(value => !value)} aria-label="打开导航">{open ? <X /> : <Menu />}</button>
        <div><strong>Framework Runtime</strong><span className="status-inline"><i /> 本地控制台</span></div>
      </header>
      <main className="content"><Suspense fallback={<div className="loading">加载页面...</div>}><Routes>
        <Route path="/overview" element={<Overview />} />
        <Route path="/providers" element={<Providers />} />
        <Route path="/audio" element={<AudioLab />} />
        <Route path="/models" element={<ModelLab />} />
        <Route path="/session" element={<SessionTest />} />
        <Route path="/benchmarks" element={<Benchmarks />} />
        <Route path="*" element={<Navigate to="/overview" replace />} />
      </Routes></Suspense></main>
    </div>
  </div>
}
