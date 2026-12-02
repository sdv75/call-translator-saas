import sqlite3
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from aiohttp.test_utils import TestClient, TestServer

from server.accounting import Accounting, SCHEMA, AUTH_SCHEMA, USAGE_SCHEMA
from server.app import COOKIE, IDENTITY, STORE, create_app
from server.config import Settings
from server.history import calls, topups
from tools.grant_minutes import grant_single_account


class HistoryTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.settings = Settings(database=Path(self.temp.name)/'test.sqlite3', owner_email='owner@example.com')
        self.app = create_app(self.settings)
        self.client = TestClient(TestServer(self.app))
        await self.client.start_server()
        self.store = self.app[STORE]
        self.owner = self.store.register('owner-sub', 'owner@example.com')
        self.customer = self.store.register('customer-sub', 'customer@example.com')
        self.token = self.app[IDENTITY].issue_browser(self.customer)
        self.owner_token = self.app[IDENTITY].issue_browser(self.owner)

    async def asyncTearDown(self):
        await self.client.close()
        self.temp.cleanup()

    async def get(self, path, token=None):
        return await self.client.get(path, cookies={COOKIE: token or self.token})

    def make_call(self, account, second):
        with patch('server.accounting.time.time', return_value=second):
            call = self.store.start(account)
            self.store.speech(call, 'incoming', 0, 1100)
        with patch('server.accounting.time.time', return_value=second+60):
            self.store.stop(call)
        return call

    async def test_history_page_boundaries_isolation_and_duration(self):
        for n in range(23):
            self.make_call(self.customer, 1700000000+n*100)
        self.make_call(self.owner, 1800000000)
        first = await (await self.get('/api/calls?page=1&account_id='+self.owner)).json()
        second = await (await self.get('/api/calls?page=2')).json()
        third = await (await self.get('/api/calls?page=3')).json()
        self.assertEqual([len(x['calls']) for x in (first, second, third)], [10, 10, 3])
        self.assertEqual(first['total'], 23)
        self.assertFalse(set(x['id'] for x in first['calls']) & set(x['id'] for x in second['calls']))
        self.assertEqual(first['calls'][0]['duration_ms'], 60000)
        self.assertEqual(first['calls'][0]['speech_ms'], 1100)
        self.assertEqual(first['calls'][0]['charged_minor'], 0)
        self.assertNotIn('email', first['calls'][0])
        self.assertGreater(first['calls'][0]['started_at'], second['calls'][0]['started_at'])
        self.assertEqual((await (await self.get('/api/calls?page=4')).json())['calls'], [])
        for page in ('0', '-1', 'abc', '1.5', '99999999'):
            self.assertEqual((await self.get('/api/calls?page='+page)).status, 400)

    async def test_owner_is_server_enforced_and_browser_only(self):
        self.make_call(self.customer, 1700000000)
        for kind in ('calls', 'topups', 'summary'):
            self.assertEqual((await self.get('/api/owner/'+kind)).status, 403)
            self.assertEqual((await self.client.get('/api/owner/'+kind)).status, 401)
        data = await (await self.get('/api/owner/calls', self.owner_token)).json()
        self.assertEqual(data['calls'][0]['email'], 'customer@example.com')
        summary = await (await self.get('/api/owner/summary', self.owner_token)).json()
        self.assertEqual(summary['clients'], 2)
        self.assertEqual(summary['speech_ms'], 1100)
        device, _ = self.app[IDENTITY].redeem_pairing(self.app[IDENTITY].new_pairing(self.owner))
        response = await self.client.get('/api/owner/calls', headers={'Authorization': 'Bearer '+device})
        self.assertEqual(response.status, 401)
        self.store.db.execute('UPDATE accounts SET email=NULL WHERE id=?', (self.owner,))
        self.assertEqual((await self.get('/api/owner/calls', self.owner_token)).status, 403)

    async def test_account_owner_flag_does_not_depend_on_client_claims(self):
        data = await (await self.get('/api/account?is_owner=true&email=owner@example.com')).json()
        self.assertFalse(data['is_owner'])
        self.assertTrue((await (await self.get('/api/account', self.owner_token)).json())['is_owner'])

    async def test_topups_distinguish_gifts_payments_and_trial(self):
        self.store.db.execute("INSERT INTO administrative_credits VALUES ('gift', ?, 6000000, 1700000000)", (self.customer,))
        for n in range(11):
            self.store.db.execute("INSERT INTO payments VALUES (?, ?, ?, 900, 'USD', 6000000, 'paid')",
                                  (str(n), self.customer, 1800000000+n))
        # A reserve and its refund must never look like a purchase.
        self.make_call(self.customer, 1600000000)
        first = await (await self.get('/api/topups')).json()
        second = await (await self.get('/api/topups?page=2')).json()
        self.assertEqual(first['total'], 13)
        self.assertEqual(len(first['topups']), 10)
        self.assertEqual(len(second['topups']), 3)
        rows = first['topups'] + second['topups']
        self.assertEqual({x['kind'] for x in rows}, {'trial', 'gift', 'payment'})
        self.assertTrue(all(x['amount_minor'] == 0 for x in rows if x['kind'] != 'payment'))
        self.assertNotIn('email', rows[0])
        self.assertEqual((await (await self.get('/api/owner/topups', self.owner_token)).json())['total'], 14)

    async def test_assets_and_all_public_pages(self):
        for path in ('/', '/account', '/pricing', '/install', '/privacy', '/terms', '/support'):
            response = await self.client.get(path)
            self.assertEqual(response.status, 200)
            self.assertIn('Тарифи', await response.text())
        response = await self.client.get('/assets/logo.svg')
        self.assertEqual(response.status, 200)
        self.assertEqual(response.content_type, 'image/svg+xml')

    async def test_owner_users_include_idle_accounts_and_paginate(self):
        for index in range(13):
            self.store.register('idle-'+str(index), f'idle-{index}@example.com')
        first = await (await self.get('/api/owner/users', self.owner_token)).json()
        second = await (await self.get('/api/owner/users?page=2', self.owner_token)).json()
        self.assertEqual(first['total'], 15)
        self.assertEqual([len(first['users']), len(second['users'])], [10, 5])
        self.assertEqual(first['users'][0]['calls'], 0)
        self.assertEqual(first['users'][0]['balance_ms'], 300000)
        self.assertEqual((await self.get('/api/owner/users')).status, 403)

    async def test_user_detail_is_scoped_and_all_routes_are_owner_only(self):
        for index in range(12):
            self.make_call(self.customer, 1700000000+index*100)
        self.make_call(self.owner, 1800000000)
        for suffix in ('', '/calls', '/topups'):
            url = '/api/owner/users/'+self.customer+suffix
            self.assertEqual((await self.get(url)).status, 403)
            self.assertEqual((await self.client.get(url)).status, 401)
        detail = await (await self.get('/api/owner/users/'+self.customer, self.owner_token)).json()
        self.assertEqual(detail['calls'], 12)
        self.assertEqual(detail['duration_ms'], 720000)
        self.assertEqual(detail['speech_ms'], 13200)
        self.assertEqual(detail['email'], 'customer@example.com')
        self.assertEqual(detail['balance_ms'], 286800)
        self.assertEqual(detail['spent'], [{'currency': 'USD', 'amount_minor': 0}])
        second = await (await self.get('/api/owner/users/'+self.customer+'/calls?page=2', self.owner_token)).json()
        self.assertEqual(second['total'], 12)
        self.assertEqual(len(second['calls']), 2)
        self.assertNotIn('email', second['calls'][0])
        self.assertEqual((await self.get('/api/owner/users/missing', self.owner_token)).status, 404)
        self.assertEqual((await self.get('/api/owner/users/'+self.customer+'/calls?page=0', self.owner_token)).status, 400)

    async def test_user_money_totals_keep_currencies_and_unknown_values_separate(self):
        for currency, amount in (('USD', 250), ('EUR', 125)):
            call = self.make_call(self.customer, 1700000000)
            self.store.db.execute('UPDATE calls SET charged_minor=?, currency=? WHERE id=?', (amount, currency, call))
        old = self.make_call(self.customer, 1700001000)
        self.store.db.execute('UPDATE calls SET charged_minor=NULL, started_at=NULL WHERE id=?', (old,))
        self.store.db.execute("INSERT INTO payments VALUES ('paid', ?, 1700000000, 900, 'USD', 6000000, 'paid')", (self.customer,))
        self.store.db.execute("INSERT INTO payments VALUES ('failed', ?, 1700000000, 700, 'USD', 0, 'failed')", (self.customer,))
        data = await (await self.get('/api/owner/users/'+self.customer, self.owner_token)).json()
        self.assertEqual({item['currency']: item['amount_minor'] for item in data['spent']}, {'EUR': 125, 'USD': 250})
        self.assertEqual(data['paid'], [{'currency': 'USD', 'amount_minor': 900}])
        self.assertEqual(data['unknown_amounts'], 1)
        self.assertEqual(data['unknown_durations'], 1)


class HistoryMigrationTests(unittest.TestCase):
    def test_existing_credit_and_unknown_dates_survive_upgrade(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)/'v3.sqlite3'
            db = sqlite3.connect(path)
            for sql in (*SCHEMA, *AUTH_SCHEMA, *USAGE_SCHEMA):
                db.execute(sql)
            db.execute('CREATE TABLE schema_version(version INTEGER PRIMARY KEY)')
            db.executemany('INSERT INTO schema_version VALUES(?)', [(1,), (2,), (3,)])
            db.execute("INSERT INTO accounts VALUES('a','google',123456)")
            db.execute("INSERT INTO calls VALUES('old','a','stopped',0,1000,'user_stop')")
            db.execute("INSERT INTO ledger(account_id,kind,amount_ms) VALUES('a','trial',300000)")
            db.commit(); db.close()
            grant_single_account(path, 100, 'existing-gift')
            store = Accounting(path)
            try:
                self.assertEqual(store.balance('a'), 6123456)
                old = calls(store, 'a', 1)['calls'][0]
                self.assertIsNone(old['started_at'])
                self.assertIsNone(old['duration_ms'])
                self.assertIsNone(old['charged_minor'])
                rows = topups(store, 'a', 1)['topups']
                self.assertEqual(len(rows), 2)
                self.assertEqual(sum(x['credited_ms'] for x in rows), 6300000)
            finally:
                store.close()
            reopened = Accounting(path)
            self.assertEqual(reopened.balance('a'), 6123456)
            reopened.close()
