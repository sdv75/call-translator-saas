import hashlib
import hmac
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from aiohttp.test_utils import TestClient, TestServer

from server.app import COOKIE, IDENTITY, STORE, create_app
from server.config import Settings


class CreemPaymentTests(unittest.IsolatedAsyncioTestCase):
    def _settings(self, db: Path, *, enabled=True):
        return Settings(
            database=db,
            public_url='https://calltranslator.net',
            creem_api_key='creem_test_secret_key' if enabled else '',
            creem_webhook_secret='whsec_test_secret' if enabled else '',
            creem_product_100='prod_100' if enabled else '',
            creem_product_500='prod_500' if enabled else '',
            creem_product_1500='prod_1500' if enabled else '',
        )

    def test_creem_api_base_switches_on_test_key_prefix(self):
        with tempfile.TemporaryDirectory() as temp:
            test_cfg = self._settings(Path(temp)/'a.sqlite3', enabled=True)
            self.assertTrue(test_cfg.sales_enabled)
            self.assertEqual(test_cfg.creem_api_base, 'https://test-api.creem.io')
            live_cfg = Settings(
                database=Path(temp)/'b.sqlite3', public_url='https://calltranslator.net',
                creem_api_key='creem_live_abc', creem_webhook_secret='whsec_live',
                creem_product_100='p1', creem_product_500='p2', creem_product_1500='p3',
            )
            self.assertTrue(live_cfg.sales_enabled)
            self.assertEqual(live_cfg.creem_api_base, 'https://api.creem.io')

    async def test_checkout_auth_csrf_and_creem_redirect(self):
        with tempfile.TemporaryDirectory() as temp:
            app = create_app(self._settings(Path(temp)/'db.sqlite3', enabled=True))
            client = TestClient(TestServer(app))
            await client.start_server()
            try:
                self.assertEqual((await client.post('/api/payments/checkout', json={'package': '100'})).status, 401)
                account_id = app[STORE].register('sub-pay-1', 'buyer@example.com')
                token = app[IDENTITY].issue_browser(account_id)
                client.session.cookie_jar.update_cookies({COOKIE: token})
                acc = await (await client.get('/api/account')).json()
                self.assertEqual((await client.post('/api/payments/checkout', json={'package': '100'})).status, 403)
                headers = {'X-CSRF-Token': acc['csrf_token'], 'Origin': 'https://calltranslator.net'}
                self.assertEqual((await client.post('/api/payments/checkout', json={'package': '999'}, headers=headers)).status, 400)
                with patch('server.app.create_creem_checkout', new=AsyncMock(return_value='https://creem.io/checkout/chk_1')) as mocked:
                    resp = await client.post('/api/payments/checkout', json={'package': '500'}, headers=headers)
                    self.assertEqual(resp.status, 200)
                    self.assertEqual((await resp.json())['checkout_url'], 'https://creem.io/checkout/chk_1')
                    mocked.assert_awaited_once()
            finally:
                await client.close()

    async def test_webhook_signature_credit_and_idempotency(self):
        with tempfile.TemporaryDirectory() as temp:
            secret = 'whsec_test_secret'
            app = create_app(self._settings(Path(temp)/'db.sqlite3', enabled=True))
            client = TestClient(TestServer(app))
            await client.start_server()
            try:
                account_id = app[STORE].register('sub-pay-2', 'buyer2@example.com')
                payload = json.dumps({
                    'id': 'evt_1',
                    'eventType': 'checkout.completed',
                    'object': {
                        'id': 'ch_1',
                        'product': {'id': 'prod_500'},
                        'order': {'id': 'ord_500_1', 'amount': 2900, 'currency': 'USD'},
                        'metadata': {'account_id': account_id, 'package': '500'},
                    },
                }).encode('utf-8')
                bad = await client.post('/api/webhooks/creem', data=payload, headers={'creem-signature': 'deadbeef'})
                self.assertEqual(bad.status, 400)
                self.assertEqual(app[STORE].balance(account_id), 300_000)

                sig = hmac.new(secret.encode('utf-8'), payload, hashlib.sha256).hexdigest()
                ok = await client.post('/api/webhooks/creem', data=payload, headers={'creem-signature': sig})
                self.assertEqual(ok.status, 200)
                self.assertEqual((await ok.json())['status'], 'credited')
                self.assertEqual(app[STORE].balance(account_id), 300_000 + 500 * 60_000)

                dup = await client.post('/api/webhooks/creem', data=payload, headers={'creem-signature': sig})
                self.assertEqual(dup.status, 200)
                self.assertEqual((await dup.json())['status'], 'duplicate')
                self.assertEqual(app[STORE].balance(account_id), 300_000 + 500 * 60_000)

                client.session.cookie_jar.update_cookies({COOKIE: app[IDENTITY].issue_browser(account_id)})
                topups = await (await client.get('/api/topups')).json()
                paid = [item for item in topups['topups'] if item['kind'] == 'payment']
                self.assertEqual(len(paid), 1)
                self.assertEqual(paid[0]['amount_minor'], 2900)
                self.assertEqual(paid[0]['credited_ms'], 30_000_000)
            finally:
                await client.close()

    async def test_rate_limit_isolates_proxied_client_ips(self):
        with tempfile.TemporaryDirectory() as temp:
            app = create_app(self._settings(Path(temp)/'db.sqlite3', enabled=True))
            client = TestClient(TestServer(app))
            await client.start_server()
            try:
                account_id = app[STORE].register('sub-rl-1', 'rl@example.com')
                token = app[IDENTITY].issue_browser(account_id)
                client.session.cookie_jar.update_cookies({COOKIE: token})
                csrf = (await (await client.get('/api/account')).json())['csrf_token']
                base_headers = {'X-CSRF-Token': csrf, 'Origin': 'https://calltranslator.net'}
                for _ in range(20):
                    resp = await client.post('/api/payments/checkout', json={'package': 'bad'},
                                             headers={**base_headers, 'X-Real-IP': '198.51.100.1'})
                    self.assertEqual(resp.status, 400)
                blocked = await client.post('/api/payments/checkout', json={'package': 'bad'},
                                            headers={**base_headers, 'X-Real-IP': '198.51.100.1'})
                self.assertEqual(blocked.status, 429)
                other_ip = await client.post('/api/payments/checkout', json={'package': 'bad'},
                                             headers={**base_headers, 'X-Real-IP': '198.51.100.2'})
                self.assertEqual(other_ip.status, 400)
            finally:
                await client.close()
