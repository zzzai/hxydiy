"""Normal query navigation only selects the scoped source store."""
import pytest
from contracts import Stop
from test_source_login import login_page
from financial_ui import select_store_dialog


def test_initial_store_picker_requires_id_and_name(login_page):
    page=login_page
    html="<p>荷小悦（1581452）</p><div role='dialog'><div class='custom-modal__header'>门店选择</div><div class='group-list__item' title='1581454 荷小悦' onclick='window.selected=2'><div class='store-name'>华富世家店</div></div><div class='group-list__item' title='1581453 荷小悦' onclick='window.selected=1;this.parentElement.remove()'><div class='store-name'>紫薇壹号店</div></div></div>"
    page.evaluate('(html)=>document.body.innerHTML=html',html)
    assert select_store_dialog(page) is True
    assert page.evaluate('window.selected')==1
    assert select_store_dialog(page) is False
    page.evaluate('(html)=>document.body.innerHTML=html',html.replace('1581453','1581499'))
    with pytest.raises(Stop,match='finance_initial_store_choice_ambiguous'):select_store_dialog(page)
    page.evaluate('(html)=>document.body.innerHTML=html',html.replace('紫薇壹号店','other store'))
    with pytest.raises(Stop,match='finance_initial_store_choice_ambiguous'):select_store_dialog(page)


def test_background_wait_survives_paused_render_frames(login_page):
    from financial_collector import wait_source_change
    page=login_page
    page.evaluate("() => { window.requestAnimationFrame=()=>0; window.queryReady=false; setTimeout(()=>{window.queryReady=true},100); }")
    wait_source_change(page,'()=>window.queryReady',None,timeout=700)
    assert page.evaluate('window.queryReady') is True
    from playwright.sync_api import TimeoutError
    with pytest.raises(TimeoutError):wait_source_change(page,'()=>false',None,timeout=100)


def test_failure_state_excludes_url_secrets_and_page_content(login_page):
    from finance_schedule import collection_failure_state
    page=login_page
    page.evaluate("() => { history.replaceState(null,'','#/login?token=synthetic-secret'); document.body.innerHTML='<input placeholder=账户><p>synthetic-customer</p>'; }")
    result=collection_failure_state(page)
    assert result['expected_host'] and result['login_route'] and result['login_form']
    assert result['active_page_count']==0
    assert 'synthetic' not in str(result)


def test_finance_page_wait_requires_completed_target_page(login_page):
    from financial_collector import wait_finance_page
    from playwright.sync_api import TimeoutError
    page=login_page
    page.evaluate("""()=>document.body.innerHTML='<div class="ant-pagination-item-active">2</div><div class="ant-pagination-next"></div><div class="ant-pagination-total-text">共计 10 条</div><div class="ant-spin-spinning">Loading</div><table class="vxe-table--body"><tbody><tr rowid="new"><td>row</td></tr></tbody></table>'""")
    with pytest.raises(TimeoutError):wait_finance_page(page,2,'old',timeout=100)
    page.evaluate("()=>document.querySelector('.ant-spin-spinning').remove()")
    with pytest.raises(TimeoutError):wait_finance_page(page,3,'old',timeout=100)
    with pytest.raises(TimeoutError):wait_finance_page(page,2,'new',timeout=100)
    page.evaluate("()=>document.querySelector('tbody').innerHTML=''")
    with pytest.raises(TimeoutError):wait_finance_page(page,2,'old',timeout=100)
    page.evaluate("()=>setTimeout(()=>document.querySelector('tbody').innerHTML='<tr rowid=ready><td>row</td></tr>',50)")
    wait_finance_page(page,2,'old',timeout=1000)
    page.evaluate("()=>{document.querySelector('tbody').innerHTML='';document.querySelector('.ant-pagination-total-text').textContent='共计 0 条'}")
    with pytest.raises(TimeoutError):wait_finance_page(page,2,timeout=200)

def test_ledger_accepts_ready_store_query_before_pagination_exists(login_page):
    from financial_ui import wait_query_controls
    page=login_page
    page.evaluate("""()=>{location.hash='/main/bill-record';
      document.body.innerHTML='<p>紫薇壹号店（1581453）</p><input class="range-input" placeholder="开始时间"><input class="range-input"><input placeholder="单号/手机号/卡号"><button>查 询</button><table class="vxe-table--body"></table>'}""")
    wait_query_controls(page,'ledger',seconds=1)
    assert page.locator('.ant-pagination-total-text').count()==0
    page.locator('p').evaluate("e=>e.textContent='紫薇壹号店（1581454）'")
    with pytest.raises(Stop,match='finance_ledger_not_ready'):wait_query_controls(page,'ledger',seconds=.2)
    page.locator('p').evaluate("e=>e.textContent='紫薇壹号店（1581453）'")
    page.evaluate("location.hash='/main/other'")
    with pytest.raises(Stop,match='finance_ledger_not_ready'):wait_query_controls(page,'ledger',seconds=.2)


def test_first_finance_page_requires_unambiguous_total_and_terminal_empty(login_page):
    from financial_collector import wait_finance_page
    from playwright.sync_api import TimeoutError
    page=login_page
    page.evaluate("""()=>document.body.innerHTML='<div class="ant-pagination-item-active">1</div><div class="ant-pagination-next ant-pagination-disabled"></div><table class="vxe-table--body"><tbody><tr rowid="a"><td>synthetic</td></tr></tbody></table>'""")
    with pytest.raises(TimeoutError):wait_finance_page(page,1,timeout=200)
    page.evaluate("""()=>{document.querySelector('tbody').innerHTML='';document.body.insertAdjacentHTML('beforeend','<span class="ant-pagination-total-text">共计 0 条</span>')}""")
    wait_finance_page(page,1,timeout=500)
    page.evaluate("document.querySelector('.ant-pagination-next').classList.remove('ant-pagination-disabled')")
    with pytest.raises(TimeoutError):wait_finance_page(page,1,timeout=200)


def test_date_query_requires_results_for_new_dates_even_when_page_one_is_already_visible(login_page):
    from financial_ui import submit_date_query
    from playwright.sync_api import TimeoutError
    page=login_page
    page.evaluate("""()=>{document.body.innerHTML='<button>查 询</button><div class="ant-pagination-item-active">1</div><div class="ant-pagination-next ant-pagination-disabled"></div><div class="ant-pagination-total-text">共计 1 条</div><table class="vxe-table--body"><tbody><tr rowid="before"><td>synthetic</td></tr></tbody></table><aside></aside>';
      document.querySelector('button').onclick=()=>{document.querySelector('aside').textContent='menu updated'};}""")
    with pytest.raises(TimeoutError):submit_date_query(page,timeout=220)
    page.evaluate("""()=>{document.querySelector('button').onclick=()=>{
      setTimeout(()=>{document.querySelector('tbody').innerHTML='<tr rowid="wrong-day"><td>old</td></tr>'},50);
      setTimeout(()=>{document.querySelector('tbody').innerHTML='<tr rowid="after"><td>synthetic</td></tr>'},330);
    }}""")
    submit_date_query(page,timeout=1500)
    assert page.locator('tbody tr').get_attribute('rowid')=='after'


def test_payment_query_uses_its_own_filters_without_default_rows(login_page):
    from financial_ui import wait_query_controls
    page=login_page
    page.evaluate("""()=>{location.hash='/main/payments';
      document.body.innerHTML='<p>紫薇壹号店（1581453）</p><input class="range-input" placeholder="开始时间"><input class="range-input"><button>查询</button><span class="ant-select-selection-item">全部支付方式</span><span class="ant-select-selection-item">全部支付状态</span>'}""")
    wait_query_controls(page,'payments',seconds=1)
    page.locator('.ant-select-selection-item').last.evaluate("e=>e.textContent='other'")
    with pytest.raises(Stop,match='finance_payments_not_ready'):wait_query_controls(page,'payments',seconds=.2)


@pytest.mark.parametrize("mode",["scroll_handle","complete_without_handle","partial_without_handle","missing_bill_number"])
def test_ledger_scans_each_bill_page_when_table_reuses_row_slots(login_page,mode):
    from contracts import SHOP
    from ledger_collector import FIELDS,collect_ledger
    page=login_page
    page.evaluate("""([fields,store,mode])=>{
      location.hash='/main/bill-record';
      document.body.innerHTML='<p>紫薇壹号店（1581453）</p><input placeholder="单号/手机号/卡号"><input type="radio" value="ALL" checked><div class="ant-pagination"><span class="ant-select-selection-item">10 条/页</span><span class="ant-pagination-item-active">1</span><span class="ant-pagination-total-text">共计 23 条</span><span class="ant-pagination-next"><button>下一页</button></span></div><table class="vxe-table--header"><thead><tr></tr></thead></table><table class="vxe-table--body"><tbody></tbody></table><div class="vxe-table--scroll-y-handle"></div>';
      document.querySelector('thead tr').innerHTML=fields.map((v,i)=>'<th class="col_'+i+'">'+v+'</th>').join('');
      const body=document.querySelector('tbody'), next=document.querySelector('.ant-pagination-next');
      function render(number) {
        body.innerHTML=Array.from({length:Math.min(10,23-(number-1)*10)},(_,slot)=>{
          const idx=(number-1)*10+slot;
          return '<tr rowid="slot'+slot+'">'+fields.map((v,i)=>'<td class="col_'+i+'">'+
            (v==='单号'?'SYN-'+idx:v==='消费门店'?store:v==='消费内容'?'<span>A</span><span>A</span>':v==='数量'?'<span>1</span><span>2</span>':'synthetic')+'</td>').join('')+'</tr>';}).join('');
        if(number===2 && mode!=='scroll_handle')document.querySelector('.vxe-table--scroll-y-handle')?.remove();
        if(number===2 && mode==='partial_without_handle')body.lastElementChild.remove();
        if(number===2 && mode==='missing_bill_number')body.lastElementChild.firstElementChild.textContent='';
        next.classList.toggle('ant-pagination-disabled',number===3);
      }
      render(1);
      next.querySelector('button').onclick=()=>{
        const active=document.querySelector('.ant-pagination-item-active');
        const number=Number(active.textContent)+1; active.textContent=String(number);
        setTimeout(()=>render(number),120);
      };
    }""",[FIELDS,SHOP,mode])
    targets={'SYN-0','SYN-15','SYN-22'}
    if mode in ('partial_without_handle','missing_bill_number'):
        reason='ledger_virtual_rows_incomplete' if mode=='partial_without_handle' else 'ledger_bill_number_missing'
        with pytest.raises(Stop,match=reason):collect_ledger(page,targets,lambda _:None)
        return
    result=collect_ledger(page,targets,lambda _:None)
    assert [p['source_rows'] for p in result['pages']]==[10,10,3]
    assert [r["单号"] for p in result["pages"] for r in p["store_rows"]] == [f"SYN-{i}" for i in range(23)]
    assert result["pages"][0]["content_cells"][0] == {"消费内容": ["A", "A"], "数量": ["1", "2"]}
    assert [p['last'] for p in result['pages']]==[False,False,True]
    assert [r['单号'] for p in result['pages'] for r in p['rows']]==['SYN-0','SYN-15','SYN-22']


def test_date_range_waits_for_visible_calendar_and_each_month(login_page,monkeypatch):
    import financial_ui
    page=login_page
    page.evaluate("""()=>{location.hash='/main/bill-record';
      document.body.innerHTML='<input class="range-input" placeholder="开始时间"><input class="range-input"><div style="display:none" class="calendar"><div class="calendar_header__center">2025 年 9 月</div></div>';
      document.querySelector('input').onclick=()=>setTimeout(()=>{
        const widget=document.createElement('div');
        widget.innerHTML='<div class="calendar"><div class="calendar_header__center"></div><button class="prev_icon">prev</button><button class="next_icon">next</button><button class="calendar_date">19</button><button class="calendar_date">22</button></div><input class="time-input"><input class="time-input"><div class="picker-footer"><button>cancel</button><button>ok</button></div>';
        document.body.append(widget);
        let month=11;const dates=[];const render=()=>{widget.querySelector('.calendar_header__center').textContent='2026 年 '+month+' 月'};
        render();
        for(const [cls,direction] of [['.prev_icon',-1],['.next_icon',1]])widget.querySelector(cls).onclick=()=>setTimeout(()=>{month+=direction;render()},80);
        for(const day of widget.querySelectorAll('.calendar_date'))day.onclick=()=>dates.push('2026-'+String(month).padStart(2,'0')+'-'+day.textContent);
        widget.querySelector('.picker-footer button:last-child').onclick=()=>document.querySelectorAll('.range-input').forEach((input,i)=>input.value=dates[i]+' '+widget.querySelectorAll('.time-input')[i].value);
      },190);
    }""")
    calls=[]
    monkeypatch.setattr(financial_ui,'submit_date_query',lambda p:calls.append(p))
    dates=['2026-09-19 00:00','2026-11-22 11:50']
    financial_ui.set_dates(page,dates)
    assert calls==[page]
    assert page.locator('.range-input').evaluate_all('inputs=>inputs.map(i=>i.value)')==dates


def test_mixed_history_only_opens_target_rows(login_page, monkeypatch):
    from financial_collector import FinancialCollector, HISTORY_HEADERS
    from contracts import SHOP
    page = login_page
    page.evaluate("""a => {
      const rows = [...a.stores].map((shop, i) => `<tr><td><span class="bill-no">SYN-${i}</span></td>
        <td>2026-11-20 10:00</td><td><button class="consume-expanded" onclick="window.expanded.push(${i})"></button></td>
        <td>￥79</td><td>${shop}</td><td></td></tr>`).join('');
      window.expanded = [];
      document.body.innerHTML = `<div class="ant-drawer"><a>消费记录</a><input placeholder="开始时间">
        <input placeholder="结束时间"><button>开始查询</button><span class="ant-pagination-total-text">共计 3 条</span>
        <div class="ant-pagination-item-active">1</div><table class="vxe-table--header"><tr>
        ${a.headers.map(x=>'<th>'+x+'</th>').join('')}</tr></table>
        <table class="vxe-table--body"><tbody>${rows}</tbody></table>
        <div class="ant-pagination-next ant-pagination-disabled"></div></div>`;
    }""", {"stores": [SHOP, "华富世家店", SHOP], "headers": HISTORY_HEADERS})
    inspector = FinancialCollector(page, lambda _: None)
    opened = []
    def detail(_, key):
        opened.append(key)
        return {}
    monkeypatch.setattr(inspector, "bill_detail", detail)
    drawer = page.locator(".ant-drawer")
    registry = page.evaluate_handle("() => new Map()")
    try:
        record = inspector.history(drawer, registry)
        assert opened == ["SYN-0", "SYN-2"] and page.evaluate("window.expanded") == [0, 2]
        assert record["total"] == 3 and record["pages"][0]["excluded_other_store_rows"] == 1
        assert "SYN-1" not in str(record) and "华富" not in str(record)
        for label in ("", "其他未识别门店", SHOP + " / 华富世家店", SHOP):
            page.locator("tbody tr").nth(-2).locator("td").nth(4).evaluate("(td, name)=>td.innerText=name", label)
            with pytest.raises(Stop, match="finance_bill_store_conflict"):
                inspector.history(drawer, registry)
        row = page.locator("table.vxe-table--body tbody tr").nth(1)
        row.locator("td").nth(1).evaluate("(td)=>td.innerText='2026-11-20 11:12'")
        later = inspector.history(drawer, registry)
        assert later["pages"][0]["excluded_other_store_rows"] == 0
        assert len(later["pages"][0]["rows"]) == 3
        row.locator("td").nth(1).evaluate("(td)=>td.innerText='2026-11-20 10:00'")
        with pytest.raises(Stop, match="finance_bill_store_conflict"):
            inspector.history(drawer, registry)
    finally:
        registry.dispose()

def test_navigation_uses_store_menu_when_table_repeats_customer_label(login_page):
    from financial_ui import navigate
    page=login_page
    page.evaluate("""()=>{location.hash='/main/bill-record';
      document.body.innerHTML='<table><tr><th>顾客</th></tr></table><a class="router_link"><p>顾客</p></a><div id="items"></div>';
      document.querySelector('a').onclick=()=>{
        const item=document.createElement('button');item.setAttribute('role','menuitem');item.textContent='会员卡查询';
        item.onclick=()=>document.body.dataset.selected='member';document.querySelector('#items').append(item);
      };
    }""")
    navigate(page,'顾客','会员卡查询')
    assert page.locator('body').get_attribute('data-selected')=='member'

def test_ledger_pagination_waits_for_same_page_after_pager_remount(login_page):
    from ledger_collector import ledger_pagination
    from playwright.sync_api import TimeoutError
    page=login_page
    page.set_default_timeout(100)
    page.evaluate("""()=>{document.body.innerHTML='<table class="vxe-table--body"><tbody><tr rowid="s1"><td>SYN</td></tr></tbody></table>';
      setTimeout(()=>document.body.insertAdjacentHTML('beforeend','<i class="ant-pagination-item-active">84</i><i class="ant-pagination-total-text">共计 1336 条</i><i class="ant-pagination-next"></i>'),450);}""")
    assert ledger_pagination(page,84,timeout=3000)==['共计 1336 条',False]
    with pytest.raises(TimeoutError):ledger_pagination(page,83,timeout=200)
    page.evaluate("document.body.insertAdjacentHTML('beforeend','<i class=ant-pagination-total-text>共计 1336 条</i>')")
    with pytest.raises(TimeoutError):ledger_pagination(page,84,timeout=200)
