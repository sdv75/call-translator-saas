import json
import re
import tempfile
import unittest
from html import unescape
from html.parser import HTMLParser
from pathlib import Path

from aiohttp.test_utils import TestClient, TestServer

from server.app import available_language_count, available_languages, create_app
from server.config import DEFAULT_CATALOG, Settings
from server.locales import COPY
from server.pages import PAGES, render


class Markup(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.ids = []
        self.links = []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if 'id' in attrs:
            self.ids.append(attrs['id'])
        if tag == 'a':
            self.links.append(attrs.get('href', ''))


class RenderTests(unittest.TestCase):
    def test_all_pages_have_complete_translations_and_unique_ids(self):
        self.assertTrue(all(len(values) == 3 and all(values) for values in COPY.values()))
        for language in ('uk', 'ru', 'en'):
            for page in PAGES:
                with self.subTest(language=language, page=page):
                    html = render(page, '/service', language, 29)
                    self.assertIn(f'<html lang="{language}"', html)
                    self.assertNotIn('{{', html)
                    self.assertNotIn('{base}', html)
                    self.assertNotIn('Deepgram', html)
                    self.assertNotIn('Groq', html)
                    if language == 'uk':
                        self.assertNotIn('Установлення', html)
                    dom = Markup(html)
                    self.assertEqual(len(dom.ids), len(set(dom.ids)))
                    for link in dom.links:
                        if any(link.startswith('/service/'+path) for path in ('account', 'install', 'pricing', 'privacy', 'terms', 'support')):
                            self.assertIn('?lang=', link)
            account = render('/account', '', language)
            payload = re.search(r'<template id="site-messages">(.*?)</template>', account, re.S)[1]
            self.assertIn('request_error', json.loads(unescape(payload)))

    def test_exact_requested_russian_copy(self):
        html = render('/', '', 'ru', 29)
        self.assertIn('<span>Голосовой</span><span>Двухсторонний</span><span>Онлайн-переводчик.</span>', html)
        self.assertIn('Windows · Chrome · Google Meet', html)
        self.assertIn('Вы и собеседник слышите перевод речи.', html)
        self.assertIn('Сейчас доступно 29 языков.', html)
        self.assertIn('2–3 минуты', html)
        self.assertNotIn('Ваш язык.', html)
        self.assertLess(html.index('Собеседнику ничего настраивать не надо'), html.index('<strong>Конфиденциально</strong>'))
        self.assertIn('Стенограммы только на вашем компьютере.', html)

    def test_paid_packages_render_prices_and_account_links(self):
        html = render('/pricing', '', 'ru', 29)
        for price in (9, 29, 69):
            self.assertIn(f'<div class="package-price">${price}</div>', html)
        self.assertEqual(html.count('<a class="button" href="/account?lang=ru">Купить ↗</a>'), 3)
        self.assertIn('support@calltranslator.net', render('/support', '', 'en'))
        self.assertIn('14 days', render('/refund', '', 'en'))

    def test_language_count_uses_verified_catalog_and_never_guesses(self):
        codes = available_languages(DEFAULT_CATALOG)
        self.assertEqual(len(codes), 29)
        self.assertEqual(available_language_count(DEFAULT_CATALOG), 29)
        self.assertIn('<li>Українська</li>', render('/', '', 'uk', language_codes=codes))
        self.assertIn('<li>Украинский</li>', render('/', '', 'ru', language_codes=codes))
        self.assertIn('<li>Ukrainian</li>', render('/', '', 'en', language_codes=codes))
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp)/'voices.signed.json'
            full = source.with_name('voices.all.signed.json')
            self.assertIsNone(available_language_count(source))
            full.write_text('{}', encoding='utf-8')
            self.assertIsNone(available_language_count(source))
            self.assertIn('Каталог языков временно недоступен.', render('/', '', 'ru'))


class LocaleHTTPTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.client = TestClient(TestServer(create_app(Settings(
            database=Path(self.temp.name)/'db.sqlite3', public_url='http://localhost:5086/service'))))
        await self.client.start_server()

    async def asyncTearDown(self):
        await self.client.close()
        self.temp.cleanup()

    async def test_ukrainian_default_and_explicit_choice_persistence(self):
        response = await self.client.get('/service/', headers={'Accept-Language': 'en-US,ru'})
        self.assertEqual(response.headers['Content-Language'], 'uk')
        self.assertIn('Двосторонній голосовий онлайн-перекладач', await response.text())
        for language in ('ru', 'en', 'uk'):
            response = await self.client.get('/service/?lang='+language)
            self.assertEqual(response.headers['Content-Language'], language)
            self.assertEqual(response.cookies['ct_language'].value, language)
            self.assertEqual(response.cookies['ct_language']['path'], '/service')
            response = await self.client.get('/service/pricing', cookies={'ct_language': language})
            self.assertEqual(response.headers['Content-Language'], language)
        response = await self.client.get('/service/?lang=de')
        self.assertEqual(response.headers['Content-Language'], 'uk')
