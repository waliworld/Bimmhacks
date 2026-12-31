"""Offline mobile regression check. Run with Python Playwright and its WebKit browser installed.

    python3 installer/tests/check_pocket_mobile.py

Only the checked-out web assets and simulated responses are used. No box or car is contacted.
"""
import io
import os
from pathlib import Path
import zipfile
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright


ASSETS = Path(__file__).resolve().parents[1] / 'pocket'
SAMPLE = 'coding-backup-example-with-a-long-name-20260101-120000.json'


def check(browser, device):
    page = browser.new_page(**device)
    errors, dialogs, requests = [], [], []
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.on('dialog', lambda dialog: (dialogs.append(dialog.type), dialog.dismiss()))
    page.set_default_timeout(5000)
    box = {'pin': '9271', 'online': True}
    state = {
        'chip': ['Not checked', 'neutral'], 'arches': ['id7'], 'sources': [],
        'snapshots': [SAMPLE], 'version': 'test', 'busy': None, 'last': None,
        'car': {'arch': 'id7', 'vin': '', 'ip': '', 'gateway': 'auto', 'key': ''},
        'box': {'host': 'Demo', 'enet': [], 'node': False, 'ssh': False},
    }
    sample = io.BytesIO()
    with zipfile.ZipFile(sample, 'w') as archive:
        archive.writestr(SAMPLE, '{}')

    def handle(route):
        request = route.request
        url = urlsplit(request.url)
        requests.append((request.method, request.url))
        if url.hostname != 'pocket.test':
            route.abort()
        elif url.path in ('/', '/manifest.webmanifest', '/icon.svg', '/apple-touch-icon.png'):
            route.fulfill(path=ASSETS / (url.path.lstrip('/') or 'index.html'))
        elif not box['online']:
            route.abort()
        elif box['pin'] and request.headers.get('x-pocket-pin') != box['pin']:
            route.fulfill(status=401, json={'pin': True, 'error': 'PIN needed.'})
        elif url.path == '/api/state':
            route.fulfill(json=state)
        elif url.path == '/api/log':
            route.fulfill(json={'lines': [], 'next': 0})
        elif url.path == '/api/download' and url.query == 'backup=' + SAMPLE:
            route.fulfill(headers={'Content-Disposition': 'attachment; filename="sample.zip"'},
                          content_type='application/zip', body=sample.getvalue())
        else:
            route.fulfill(status=400, json={'error': 'Unexpected request'})

    page.route('**/*', handle)
    page.add_init_script("localStorage.setItem('pocket_pin', 'legacy')")
    page.goto('http://pocket.test/')
    pin, dashboard = page.locator('#pin'), page.locator('#dashboard')
    expect(pin).to_be_visible()
    expect(pin).to_have_attribute('type', 'password')
    expect(dashboard).to_be_hidden()
    assert not page.evaluate("localStorage.getItem('pocket_pin')")
    assert page.locator('link[rel=apple-touch-icon]').get_attribute('href') == '/apple-touch-icon.png'
    page.locator('#pin-pad').tap()
    expect(pin).to_have_attribute('inputmode', 'text')
    page.locator('#pin-pad').tap()
    expect(pin).to_have_attribute('inputmode', 'numeric')

    def enter(value):
        pin.fill(value)
        page.locator('#pin-form button[type=submit]').tap()

    enter('0000')
    expect(page.locator('#connection-note')).to_contain_text('rejected')
    page.wait_for_timeout(1150)
    assert sum(url.endswith('/api/state') for _, url in requests) == 2
    expect(dashboard).to_be_hidden()
    enter(box['pin'])
    expect(dashboard).to_be_visible()
    expect(pin).to_have_value('')
    assert not page.evaluate("localStorage.getItem('pocket_pin')")
    page.evaluate("document.querySelectorAll('details').forEach(d => d.open = true)")
    for width, height in [(320, 568), (375, 667), (390, 844), (430, 932), (844, 390)]:
        page.set_viewport_size(dict(width=width, height=height))
        assert page.evaluate('document.documentElement.scrollWidth') <= width, width
        assert page.evaluate("""Array.from(document.querySelectorAll('input:not([type=checkbox]), select'))
            .every(e => parseFloat(getComputedStyle(e).fontSize) >= 16)""")
        assert page.evaluate("""Array.from(document.querySelectorAll('button, summary'))
            .every(e => !e.offsetWidth || e.offsetHeight >= 44)""")

    page.set_viewport_size(dict(width=390, height=844))
    download = page.get_by_role('button', name='Download backup ZIP')
    download.focus()
    page.wait_for_timeout(1100)
    expect(download).to_be_focused()
    with page.expect_download() as saved:
        download.tap()
    assert saved.value.suggested_filename == 'sample.zip'
    assert saved.value.path().read_bytes() == sample.getvalue()
    assert all('pin=' not in url and box['pin'] not in url for _, url in requests)

    # Simulate Safari suspending a tab. A foreground check must precede showing data.
    page.evaluate("window.scrollTo(0, 500)")
    page.evaluate("""() => {
        Object.defineProperty(document, 'hidden', {configurable: true, value: true});
        document.dispatchEvent(new Event('visibilitychange'));
    }""")
    expect(dashboard).to_be_hidden()
    page.evaluate("""() => {
        delete document.hidden;
        document.dispatchEvent(new Event('visibilitychange'));
    }""")
    expect(dashboard).to_be_visible()
    assert abs(page.evaluate('scrollY') - 500) < 2
    page.locator('#backup').check()
    page.evaluate("window.dispatchEvent(new PageTransitionEvent('pagehide', {persisted: true}))")
    expect(dashboard).to_be_hidden()
    expect(page.locator('#backup')).not_to_be_checked()
    box['online'] = False
    page.evaluate("window.dispatchEvent(new PageTransitionEvent('pageshow', {persisted: true}))")
    expect(page.locator('#retry')).to_be_visible()
    expect(dashboard).to_be_hidden()
    box['online'] = True
    page.locator('#retry').tap()
    expect(pin).to_be_visible()
    enter(box['pin'])
    expect(dashboard).to_be_visible()

    # A rejected settings edit must not be submitted again after reauthentication.
    box['pin'] = '1357'
    page.locator('#vin').dispatch_event('change')
    expect(pin).to_be_visible()
    enter(box['pin'])
    expect(dashboard).to_be_visible()
    assert [urlsplit(url).path for method, url in requests if method == 'POST'] == ['/api/car']
    box['pin'] = None
    page.reload()
    expect(dashboard).to_be_visible()
    box['online'] = False
    expect(page.locator('#retry')).to_be_visible()
    box['online'] = True
    expect(dashboard).to_be_visible(timeout=8000)
    assert [urlsplit(url).path for method, url in requests if method == 'POST'] == ['/api/car']
    assert not errors and not dialogs, (errors, dialogs)
    page.close()


if __name__ == '__main__':
    with sync_playwright() as pw:
        engine = os.environ.get('POCKET_BROWSER', 'webkit')
        with getattr(pw, engine).launch(executable_path=os.environ.get('POCKET_BROWSER_PATH')) as browser:
            check(browser, pw.devices['iPhone 13'])
            print('PASS', engine, browser.version, 'mobile PIN, five layouts, download, resume and retry')
