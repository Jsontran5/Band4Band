"""Run against a staged demo build with Playwright and Edge on Windows."""
from pathlib import Path
import sys
import tempfile

from playwright.sync_api import sync_playwright

ios = Path(__file__).resolve().parent
sys.path[:0] = [str(ios / 'src'), str(ios / 'stage')]
from band4band.runtime import start
with tempfile.TemporaryDirectory() as tmp,sync_playwright() as pw:
    url,s,t=start(Path(tmp))
    try:
        b=pw.chromium.launch(channel='msedge',headless=True)
        p=b.new_page(viewport={'width':430,'height':850},has_touch=True,is_mobile=True)
        p.on('pageerror',lambda e:print('ERROR',e))
        p.set_default_timeout(4000)
        p.goto(url+'#preview='+s.config.app.state.preview.token)
        lock = p.locator('.app-lock-button')
        lock.wait_for()
        assert lock.evaluate("""button => {
            const a = button.getBoundingClientRect(), b = button.querySelector('svg').getBoundingClientRect()
            return Math.abs(a.left+a.right-b.left-b.right)<2 && Math.abs(a.top+a.bottom-b.top-b.bottom)<2
        }""")

        def check_alignment():
            assert p.locator('.chart-readout').evaluate("""bubble => {
                const plot = bubble.parentElement
                const frame = plot.getBoundingClientRect()
                const marker = plot.querySelector('line[stroke-linecap="round"]').getBoundingClientRect()
                const card = bubble.getBoundingClientRect()
                const left = Math.max(frame.left, Math.min(marker.left - card.width/2, frame.right-card.width))
                const tip = parseFloat(bubble.style.getPropertyValue('--tip'))
                return Math.abs(left-card.left)<1 && Math.abs(card.left+tip-marker.left)<1 &&
                    (card.bottom<marker.top || card.top>marker.bottom)
            }""")

        for sel,name in [('.chart','worth'),('.spending-svg','spend')]:
            if name=='spend':p.locator('.mobile-navigation').get_by_text('Spending',exact=True).tap()
            chart=p.locator('svg'+sel).first
            chart.wait_for()
            chart.evaluate("s=>s.scrollIntoView({block:'center'})")
            p.wait_for_timeout(400)
            box=chart.bounding_box()
            p.touchscreen.tap(box['x']+9,box['y']+60)
            first = p.locator('.chart-readout').inner_text()
            assert '$' in first
            check_alignment()
            p.touchscreen.tap(box['x']+box['width']-5,box['y']+70)
            last = p.locator('.chart-readout').inner_text()
            assert last != first
            check_alignment()
            session=p.context.new_cdp_session(p)
            for i in range(7):
                session.send('Input.dispatchTouchEvent',{'type':'touchStart' if i==0 else 'touchMove','touchPoints':[{'x':box['x']+box['width']*(.9-i*.14),'y':box['y']+60}]})
            session.send('Input.dispatchTouchEvent',{'type':'touchEnd','touchPoints':[]})
            assert p.locator('.chart-readout').inner_text() != last
            p.touchscreen.tap(22,200)
            assert not p.locator('.chart-readout').count()
            chart.locator('.chart-point').first.press('Enter')
            p.locator('.chart-readout').wait_for()
            p.keyboard.press('Escape')
            assert not p.locator('.chart-readout').count()
        p.get_by_label('More sections',exact=True).first.tap()
        p.locator('dialog').get_by_text('Budgets',exact=True).tap()
        p.locator('.budget-pending-controls [data-help]').tap()
        assert 'pending' in p.locator('.context-tooltip').inner_text()
        p.get_by_text('Spending breakdown',exact=True).first.tap()
        ring=p.locator('.budget-ring svg').first
        ring.wait_for()
        ring.evaluate("s=>s.scrollIntoView({block:'center'})")
        p.wait_for_timeout(400)
        box=ring.bounding_box()
        p.touchscreen.tap(box['x']+box['width']*.875,box['y']+box['height']*.5)
        p.locator('.budget-ring [aria-pressed=true]').wait_for()
        p.get_by_text('Show total',exact=False).first.tap()
        assert not p.locator('.budget-ring [aria-pressed=true]').count()
        print('Chart taps, drag, dismissal, keyboard, help and budget selection passed')
    finally:
        b.close()
        s.should_exit=True;t.join()
