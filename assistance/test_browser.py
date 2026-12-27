"""Optional browser integration check. Uses an isolated loopback site and a virtual test device."""
import os
import tempfile
import unittest
from pathlib import Path

from aiohttp import web
from playwright.async_api import async_playwright, expect

from portal import Device, create_app


class Portals(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.device = Device('http://localhost:8765', Path(temp.name) / 'pin.json', enroll=True)
        runner = web.AppRunner(create_app(self.device))
        await runner.setup()
        self.addAsyncCleanup(runner.cleanup)
        await web.TCPSite(runner, '127.0.0.1', 8765).start()
        playwright = await async_playwright().start()
        self.addAsyncCleanup(playwright.stop)
        self.browser = await playwright.chromium.launch(executable_path=os.getenv('CHROMIUM'))
        self.addAsyncCleanup(self.browser.close)
        self.errors = []

    async def page(self, path, width=1100):
        page = await self.browser.new_page(viewport=dict(width=width, height=915))
        page.on('pageerror', lambda error: self.errors.append(str(error)))
        await page.goto(self.device.origin + path)
        return page

    async def test_windows_guide(self):
        page = await self.page('/windows', 390)
        await expect(page.locator('#setup')).to_be_visible()
        self.assertEqual(await page.locator('.publisher').evaluate_all('links => links.map(a => a.href)'),
                         ['https://www.radmin-vpn.com/', 'https://www.bimmerutility.com/remoteutility'])
        await page.click('#advance')
        await page.click('#advance')
        await expect(page.locator('#reportReady')).to_have_text('Go to portal')
        await page.click('#reportReady')
        await expect(page.locator('#title')).to_be_focused()
        await page.click('#advance')
        await page.check('#utilityClosed')
        await expect(page.locator('#advance')).to_be_disabled()
        await page.check('#vpnLeft')
        await page.click('#advance')
        await expect(page.locator('#advance')).to_have_text('Start over')
        await page.click('#advance')
        await page.get_by_role('button', name='Finish', exact=True).click()
        await expect(page.locator('#utilityClosed')).not_to_be_checked()
        await expect(page.locator('#vpnLeft')).not_to_be_checked()
        self.assertTrue(await page.evaluate('document.body.scrollWidth <= window.innerWidth'))
        self.assertFalse(self.errors)

    async def test_two_browsers(self):
        tech = await self.page('/enroll')
        cdp = await tech.context.new_cdp_session(tech)
        await cdp.send('WebAuthn.enable')
        await cdp.send('WebAuthn.addVirtualAuthenticator', {'options': dict(
            protocol='ctap2', transport='internal', hasUserVerification=True,
            hasResidentKey=True, isUserVerified=True, automaticPresenceSimulation=True)})
        await tech.fill('#number', self.device.setup_token)
        await tech.click('#primary')
        await expect(tech.locator('#description')).to_contain_text('Laptop enrolled')
        await tech.click('#primary')
        await tech.wait_for_url('**/technician')
        client = await self.page('/', 390)
        for answer in ('Deny', 'Accept and share'):
            await client.select_option('#backup', 'yes')
            await client.click('#primary')
            await expect(client.locator('#code')).to_be_visible()
            number = await client.inner_text('#code')
            await tech.fill('#number', number)
            await tech.click('#primary')
            await expect(client.locator('#cancel')).to_have_text('Deny')
            await expect(tech.locator('#checks')).to_be_empty()
            await client.get_by_role('button', name=answer).click()
            if answer == 'Deny':
                await expect(tech.locator('#description')).to_contain_text('declined')
                await tech.click('#primary')
                await client.click('#primary')
        await expect(tech.locator('.answer').last).to_have_text('Backup visibleYes')
        await client.click('#toggleSetup')
        await client.get_by_role('button', name='Session', exact=True).click()
        await client.click('#reportReady')
        await expect(tech.locator('#checkIn')).to_contain_text('customer reports')
        await expect(client.locator('#readyFeedback')).to_contain_text('sent')
        await expect(client.locator('#reportReady')).to_be_disabled()
        await client.click('#toggleSetup')
        await tech.click('#send')
        await expect(client.locator('#note')).to_contain_text('cable')
        for page in (client, tech):
            self.assertTrue(await page.evaluate('document.body.scrollWidth <= window.innerWidth'))
        if os.environ.get('PORTAL_SHOTS'):
            for page, filename in ((client, 'customer'), (tech, 'technician')):
                await page.screenshot(path=os.path.join(os.environ['PORTAL_SHOTS'], filename + '.png'),
                                      full_page=True)
        await client.close()
        await expect(tech.locator('#badge')).to_have_text('Disconnected')
        self.assertFalse(self.errors)


if __name__ == '__main__':
    unittest.main()
