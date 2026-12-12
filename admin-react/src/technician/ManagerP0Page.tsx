import { useCallback, useContext, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import type { WorkbenchAccess } from './workbenchAccess';
import { Button, Input, Modal, message } from 'antd';
import { ArrowLeftOutlined, DownloadOutlined, HomeOutlined, ReloadOutlined, ShopOutlined, GiftOutlined, UserOutlined } from '@ant-design/icons';
import { createHalfPriceCouponLink, getManagerDaily, getStaff } from '../api';
import { createCouponPoster } from './couponPoster';
import { parseInspectionId, takeManagerPendingInspection, parseManagerReview, takeManagerPendingOrder, takeManagerPendingReview, type PendingReview } from '../wecomSession';
import { useTechnicianSession } from './useTechnicianSession';
import { createPortal } from 'react-dom';
import { lessonPath } from './meetingWork';
import { ManagerHeaderSlot, ManagerStoreNameContext } from './TechnicianMobileShell';
import ManagerMemberHome, { type MemberSection } from './ManagerMemberHome';
import ManagerTeamHome from './ManagerTeamHome';
import ManagerStoreHome from './ManagerStoreHome';
import ManagerSupplyShelf from './ManagerSupplyShelf';
import ManagerStorePage from './ManagerStorePage';
import { managerAgenda, type Task } from './managerAgenda';
import { useManagerAgenda } from './useManagerAgenda';
import type { InspectionEntry } from './inspectionAgenda';
import ManagerTodayHomeView, { AgendaStatus } from './ManagerTodayHomeView';
import ManagerDailyOpsView from './ManagerDailyOpsView';
import ManagerTeamView from './ManagerTeamView';
import ManagerPositionView from './ManagerPositionView';
import ManagerTasksView from './ManagerTasksView';
import ManagerServiceOrdersView from './ManagerServiceOrdersView';
import ManagerReviewsView from './ManagerReviewsView';
import ManagerCouponRedeemView from './ManagerCouponRedeemView';
import ManagerCouponHistoryView from './ManagerCouponHistoryView';
import './manager-mobile.css';
import './manager-p0.css';
import './manager-home.css';
import './manager-agenda.css';
import './manager-jade.css';

type Tab = 'today' | 'members' | 'team' | 'store';
type StoreSection = 'overview' | 'shelf' | 'business';
type Subview = 'orders' | 'tasks' | 'reviews' | 'coupons' | 'coupon-history' | 'ops' | 'positions' | 'selections' | 'weekly' | 'people' | null;

export default function ManagerP0Page({ workbenchAccess, learningEnabled = false }: { workbenchAccess?: WorkbenchAccess; learningEnabled?: boolean } = {}) {
  const navigate = useNavigate();
  const location = useLocation();
  const current = useTechnicianSession();
  const storeId = Number(getStaff()?.store_id || 0);
  const staffId = Number(getStaff()?.id);
  const resume = location.state?.managerScope === staffId + '/' + storeId ? location.state : null;
  const slot = useContext(ManagerHeaderSlot);
  const target = resume?.workTarget;
  const [inspecting, setInspecting] = useState(!!resume?.inspecting);
  const shelfLink = new URLSearchParams(location.search).get('section') === 'shelf';
  const [tab, setTab] = useState<Tab>(resume?.tab || (shelfLink ? 'store' : 'today'));
  const [section, setSection] = useState<StoreSection>(resume?.section || (shelfLink ? 'shelf' : 'overview'));
  const [memberSection, setMemberSection] = useState<MemberSection>(resume?.memberSection || 'followups');
  const [subview, setSubview] = useState<Subview>(resume?.subview || (target?.kind === 'issue' || location.state?.resumeInspection ? 'ops' : null));
  const [daily, setDaily] = useState<Awaited<ReturnType<typeof getManagerDaily>>['data'] | null>(null);
  const [inspectionEntry, setInspectionEntry] = useState<InspectionEntry>('today');
  const [areaFocus, setAreaFocus] = useState<string>();
  const [techFocus, setTechFocus] = useState<number>();
  const [supplyOrder, setSupplyOrder] = useState<string>();
  const [supplyProduct, setSupplyProduct] = useState<string | undefined>(target?.kind === 'stock' ? target.ref : undefined);
  const [supplyPanel, setSupplyPanel] = useState<'stock' | 'orders'>('stock');
  const agenda = useManagerAgenda(staffId, storeId, !!workbenchAccess?.value?.training, !subview || subview === 'weekly', learningEnabled);
  const identifyStore = useContext(ManagerStoreNameContext);
  useEffect(() => {
    if (agenda.snapshot?.store_id === storeId && agenda.snapshot.staff_id === staffId && agenda.snapshot.store_name) identifyStore(agenda.snapshot.store_name);
  }, [identifyStore, agenda.snapshot, storeId, staffId]);
  const tasks = managerAgenda(agenda.snapshot, agenda.team?.technicians ?? [], agenda.goals, agenda.supply, agenda.board, agenda.work);
  const openExternal = (path: string) => {
    const origin = { managerScope: staffId + '/' + storeId, tab, section, memberSection, subview, inspecting };
    navigate(location.pathname + location.search, {replace: true, state: origin});
    navigate(path, {state: {fromWorkbench: true, managerOrigin: origin}});
  };
  const openRecordings = () => openExternal('/store/recordings');
  const [loading, setLoading] = useState(true);
  const [couponShare, setCouponShare] = useState<{ link: string; issued: number; remaining: number; limit: number } | null>(null);
  const [posterUrl, setPosterUrl] = useState('');
  const [posterBusy, setPosterBusy] = useState(false);
  const [posterError, setPosterError] = useState('');
  const [posterRevision, setPosterRevision] = useState(0);
  const [couponBusy, setCouponBusy] = useState(false);
  const couponRequest = useRef('');
  const couponPending = useRef(false);
  const [couponToken, setCouponToken] = useState('');
  const [inspectionFocus, setInspectionFocus] = useState<number | null>(target?.kind === 'issue' ? Number(target.ref) : null);
  const [reviewFocus, setReviewFocus] = useState<PendingReview | null>(null);
  const uiState = useRef({ tab, subview, section });
  uiState.current = { tab, subview, section };
  const scrollPositions = useRef(new Map<string, number>());
  const scrollKey = [staffId, storeId, tab, subview || '', tab === 'store' ? section : '', tab === 'members' ? memberSection : ''].join('/');
  useLayoutEffect(() => {
    const remember = () => scrollPositions.current.set(scrollKey, window.scrollY);
    window.scrollTo(0, scrollPositions.current.get(scrollKey) || 0);
    window.addEventListener('scroll', remember, {passive: true});
    return () => window.removeEventListener('scroll', remember);
  }, [scrollKey]);

  useEffect(() => {
    // WeCom swipe-back is a browser history move. Keep one manager entry in
    // front of the app so a swipe closes the current sheet/subview instead of
    // falling back to the WeCom login/verification page.
    if (target) return;
    const pushGuard = () => window.history.pushState({ ...(window.history.state || {}), hxyManagerGuard: true }, '', window.location.href);
    if (!window.history.state?.hxyManagerGuard) pushGuard();
    const onPop = () => {
      const current = uiState.current;
      if (current.subview) setSubview(null);
      else if (current.tab === 'store' && current.section !== 'overview') setSection('overview');
      else if (current.tab !== 'today') setTab('today');
      pushGuard();
    };
    window.addEventListener('popstate', onPop);
    return () => window.removeEventListener('popstate', onPop);
  }, [target]);
  const dailyRead = useRef(0);
  const refreshInspection = useCallback(async () => {
    const version = ++dailyRead.current;
    try {
      const response = await getManagerDaily();
      if (current() && version === dailyRead.current) setDaily(response.data);
    } catch {
      if (current() && version === dailyRead.current) setDaily(null);
    } finally {
      if (current() && version === dailyRead.current) setLoading(false);
    }
  }, [current]);
  useEffect(() => {
    if (subview !== 'ops') return;
    setLoading(true); setDaily(null);
    void refreshInspection();
    const refresh = () => { if (!document.hidden) void refreshInspection(); };
    const timer = window.setInterval(refresh, 15000);
    window.addEventListener('focus', refresh);
    document.addEventListener('visibilitychange', refresh);
    return () => {
      ++dailyRead.current; window.clearInterval(timer);
      window.removeEventListener('focus', refresh); document.removeEventListener('visibilitychange', refresh);
    };
  }, [refreshInspection, subview]);

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const pendingInspection = takeManagerPendingInspection();
    const issue = parseInspectionId(params.get('inspection')) ?? pendingInspection;
    if (issue) { setTab('store'); setInspectionFocus(issue); setSubview('ops'); return; }
    const coupon = params.get('coupon');
    if (coupon) { setTab('members'); setMemberSection('coupons'); setCouponToken(coupon); setSubview('coupons'); return; }
    const directReview = new URLSearchParams(window.location.search).get('review');
    const pendingReview = takeManagerPendingReview();
    const review = parseManagerReview(directReview) || pendingReview;
    if (review) { setTab('members'); setMemberSection('reviews'); setReviewFocus(review); setSubview('reviews'); return; }
    if (new URLSearchParams(window.location.search).get('order') || takeManagerPendingOrder()) { setTab('store'); setSection('business'); setSubview('orders'); }
  }, [location.key]);

  const generateCoupon = async () => {
    if (couponPending.current) return;
    couponPending.current = true;
    setCouponBusy(true);
    try {
      couponRequest.current ||= crypto.randomUUID();
      const response = await createHalfPriceCouponLink(couponRequest.current);
      if (!current()) return;
      const url = new URL('/', window.location.origin);
      if (storeId > 0) url.searchParams.set('store', String(storeId));
      url.searchParams.set('c', response.data.code || response.data.token);
      const link = url.toString();
      setCouponShare({ link, issued: response.data.issued, remaining: response.data.remaining, limit: response.data.limit });
    } catch (failure) {
      const detail = (failure as { response?: { data?: { detail?: { message?: string } } } })?.response?.data?.detail;
      message.error(detail?.message || '生成券链接失败，请重试');
    } finally {
      couponPending.current = false;
      setCouponBusy(false);
    }
  };

  useEffect(() => {
    if (!couponShare) {
      setPosterUrl('');
      setPosterError('');
      setPosterBusy(false);
      return undefined;
    }
    let active = true;
    setPosterUrl('');
    setPosterError('');
    setPosterBusy(true);
    void createCouponPoster(couponShare.link, getStaff()?.store_name || '本店')
      .then((dataUrl) => {
        if (active) setPosterUrl(dataUrl);
      })
      .catch(() => { if (active) setPosterError('海报生成失败，请重试；领券链接仍可使用'); })
      .finally(() => { if (active) setPosterBusy(false); });
    return () => { active = false; };
  }, [couponShare, posterRevision]);

  const savePoster = () => {
    if (!posterUrl) return;
    const anchor = document.createElement('a');
    anchor.href = posterUrl;
    anchor.download = `荷小悦-半价券-${new Date().toISOString().slice(0, 10)}.png`;
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
  };

  const openTab = (next: Tab) => {
    if (target) navigate('/store', {replace:true, state:{managerScope:resume.managerScope, tab:next}});
    setSubview(null); setTab(next); setAreaFocus(undefined); setInspectionFocus(null); setTechFocus(undefined); setSupplyOrder(undefined); setSupplyProduct(undefined); setSupplyPanel('stock');
    if (next === 'store') { setSection('overview'); setInspecting(false); }
  };
  const inspection = (area?: string, issue?: number, entry: InspectionEntry = 'today') => {
    setInspectionEntry(entry); setAreaFocus(area); setInspectionFocus(issue ?? null); setSubview('ops');
  };
  const goDomain = (group: Task['group']) => {
    if (group === '人') setSubview('people');
    else { openTab('store'); setInspecting(group === '场'); }
  };
  const openTask = (task: Task) => {
    switch (task.target) {
      case 'area': inspection(task.ref); break;
      case 'issue': inspection(undefined, Number(task.ref)); break;
      case 'followup': openExternal('/store/followups?task=' + encodeURIComponent(task.ref)); break;
      case 'goal': openExternal('/store/training?goal=' + encodeURIComponent(task.ref)); break;
      case 'tech': openTab('team'); setTechFocus(Number(task.ref)); setSubview('weekly'); break;
      case 'cycle': openExternal(lessonPath(task.ref)); break;
      case 'stock': openTab('store'); setSection('shelf'); setSupplyProduct(task.ref); break;
      case 'delivery': openTab('store'); setSection('shelf'); setSupplyOrder(task.ref); setSupplyPanel('orders'); break;
    }
  };
  const title = subview && {orders:'服务单与点名确认', tasks:'待处理', reviews:'顾客评价', coupons:'核销券',
    'coupon-history':'券记录', ops:'区域巡检', positions:'服务位', selections:'DIY 选单', weekly:'本周学习与考核', people:'会员与技师'}[subview];
  const openFollowups = () => openExternal('/store/followups');

  const root = !subview && (tab !== 'store' || section === 'overview');
  const heading = root && <>
    <h1 className="daily-title">{{today:'今日', members:'会员与券', team:'技师', store:'门店'}[tab]}</h1>
    {tab === 'today' && <button aria-label="每日会议录音" className="daily-audio" onClick={openRecordings}>
      <svg width="19" height="20" viewBox="0 0 20 20" fill="none" aria-hidden="true"><path d="M2 8v4m4-7v10M10 2v16m4-13v10m4-7v4" stroke="currentColor" strokeWidth="2" strokeLinecap="round"/></svg>
      {agenda.draft === 'recording' ? '继续录音' : agenda.draft ? '继续保存' : '每日会议'}</button>}
  </>;
  return <section className="manager-p0-page manager-jade">
    {root && (slot ? createPortal(heading, slot) : <header className="daily-fallback">{heading}</header>)}
    {subview && <header className="manager-p0-head"><div>
      <button type="button" className="manager-p0-back" onClick={() => target ? navigate(-1) : setSubview(null)}><ArrowLeftOutlined /> {target ? '返回会议事项' : '返回'}</button><h1>{title}</h1>
    </div>{subview === 'ops' && <Button aria-label="刷新巡检" icon={<ReloadOutlined />} loading={loading} onClick={() => void refreshInspection()} />}</header>}
    {tab === 'today' && !subview && <ManagerTodayHomeView agenda={agenda} tasks={tasks} openRecordings={openRecordings}
      openTask={openTask} openDomain={goDomain} members={() => {openTab('members'); setMemberSection('followups');}} />}

    {tab === 'members' && !subview && <ManagerMemberHome key={staffId + '/' + storeId} storeId={storeId} section={memberSection} change={setMemberSection}
      commitments={agenda.snapshot?.followups} day={agenda.snapshot?.business_date}
      permitted={workbenchAccess?.value?.followups === false ? false : agenda.snapshot?.followups_available}
      error={!!workbenchAccess?.error || agenda.errors.includes('回访与巡检')} retry={() => { void agenda.refresh(); if (workbenchAccess?.error) workbenchAccess.reload(); }}
      openTask={id => openExternal('/store/followups?task=' + encodeURIComponent(id))} followups={openFollowups}
      reviews={() => { setReviewFocus(null); setSubview('reviews'); }} createCoupon={() => void generateCoupon()} couponBusy={couponBusy}
      redeem={() => { setCouponToken(''); setSubview('coupons'); }}/>}
    {tab === 'team' && !subview && <ManagerTeamHome key={staffId + '/' + storeId} storeId={storeId} staffId={staffId} enabled={learningEnabled}
      training={!!workbenchAccess?.value?.training} goals={agenda.goals} open={openExternal} weekly={() => setSubview('weekly')}/>}
    {subview === 'people' && <section className="jade-paper">
      <button className="jade-row" onClick={() => { openTab('members'); setMemberSection('followups'); }}><span><strong>会员跟进</strong><small>服务约定与本店会员策略</small></span>›</button>
      <button className="jade-row" onClick={() => openTab('team')}><span><strong>技师带教</strong><small>每日学习、训练和现场复评</small></span>›</button></section>}
    {subview === 'weekly' && (agenda.errors.includes('团队学习') ? <AgendaStatus agenda={agenda}/> :
      <ManagerTeamView team={agenda.team} onRefresh={agenda.refresh} focusStaff={techFocus}/>)}
    {tab === 'store' && !subview && section === 'overview' && <ManagerStoreHome key={staffId + '/' + storeId} storeId={storeId} agenda={agenda}
      inspecting={inspecting} switchView={setInspecting} inspect={inspection}
      shelf={product => { setSupplyProduct(product); setSupplyPanel('stock'); setSupplyOrder(undefined); setSection('shelf'); }}
      orders={() => { setSupplyProduct(undefined); setSupplyOrder(undefined); setSupplyPanel('orders'); setSection('shelf'); }}
      business={() => setSection('business')}/>}
    {tab === 'store' && !subview && section !== 'overview' && <section className="jade-page manager-destination">
      <button className="jade-back" onClick={() => target ? navigate(-1) : setSection('overview')}><ArrowLeftOutlined/> {target ? '返回会议事项' : '门店'}</button>
      <header className="jade-title"><h1>{{shelf: '区域货架', business: '门店事务'}[section]}</h1></header>
      {section === 'shelf' && <ManagerSupplyShelf storeId={storeId} order={supplyOrder} product={supplyProduct} initialPanel={supplyPanel} />}
      {section === 'business' && <div className="manager-business">
        {([['selections','DIY 选单'],['positions','选单与服务位 · 座位和房间'],['orders','服务单与顾客点名确认'],['tasks','现场待处理']] as const).map(([key,text]) =>
          <button key={key} className="agenda-row" onClick={() => setSubview(key)}><strong>{text}</strong>›</button>)}</div>}
    </section>}

    {subview === 'positions' && <ManagerPositionView storeId={storeId} refreshKey={0} />}
    {subview === 'selections' && <ManagerStorePage />}
    {subview === 'orders' && <ManagerServiceOrdersView onOpenPositions={() => setSubview('positions')} />}
    {subview === 'tasks' && <ManagerTasksView onOpenReviews={() => setSubview('reviews')} onOpenPositions={() => setSubview('positions')} onOpenOrders={() => setSubview('selections')} />}
    {subview === 'reviews' && <ManagerReviewsView focus={reviewFocus} onFocusConsumed={() => setReviewFocus(null)} onChanged={() => void agenda.refresh()} onFocusError={() => message.error('评价链接已失效')} />}
    {subview === 'ops' && <ManagerDailyOpsView daily={daily} loading={loading} entry={inspectionEntry} focusIssue={inspectionFocus} focusArea={areaFocus}
      onRefresh={refreshInspection} />}
    {subview === 'coupons' && <ManagerCouponRedeemView initialToken={couponToken} onBack={() => setSubview(null)} onOpenHistory={() => setSubview('coupon-history')} />}
    {subview === 'coupon-history' && <ManagerCouponHistoryView />}

    {couponShare && <Modal open title="半价券海报" footer={null} onCancel={() => { setCouponShare(null); couponRequest.current = ''; }}>
      <div className="manager-p0-coupon-share">
        {posterBusy ? <div className="manager-coupon-poster-loading">正在生成海报…</div> : posterError ? <div className="manager-coupon-poster-error">{posterError}</div> : posterUrl ? <img className="manager-coupon-poster-image" src={posterUrl} alt="荷小悦半价券分享海报" /> : null}
        <p className="manager-p0-muted">保存海报后发给顾客；顾客扫码领取，登录后自动存入券包。</p>
        <p className="manager-p0-muted">本店已发 {couponShare.issued}/{couponShare.limit} 张，剩余 {couponShare.remaining} 张。</p>
        <p>每张海报仅 1 张券。顾客登录后领取并绑定本人，其他人再扫显示已领取。</p>
        <Input readOnly value={couponShare.link} />
        <div className="manager-coupon-poster-actions"><Button type="primary" icon={<DownloadOutlined />} disabled={!posterUrl || posterBusy} onClick={savePoster}>保存海报</Button><Button onClick={() => void navigator.clipboard.writeText(couponShare.link).then(() => message.success('链接已复制')).catch(() => message.info(couponShare.link))}>复制链接</Button><Button aria-label="重新生成海报" loading={posterBusy} onClick={() => setPosterRevision(value => value + 1)}>重新生成海报</Button></div>
      </div>
    </Modal>}

    <nav className="manager-p0-nav" aria-label="店长导航">
      {([['today', '今日', <HomeOutlined />], ['members', '会员与券', <GiftOutlined />], ['team', '技师', <UserOutlined />], ['store','门店', <ShopOutlined />]] as const).map(([key, label, icon]) => <button type="button" key={key} aria-label={label} aria-current={tab === key ? 'page' : undefined} className={tab === key ? 'active' : ''} onClick={() => openTab(key)}>{icon}<span>{label}</span></button>)}
    </nav>
  </section>;
}
