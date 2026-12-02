"""Browser QA with synthetic accounts, no real OAuth or production database."""

import asyncio
import json
import socket
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

from aiohttp import web

from server.app import IDENTITY, STORE, create_app
from server.config import Settings


async def main():
    Path('build').mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='ct-redesign-') as temp, socket.socket() as listener:
        listener.bind(('127.0.0.1', 0))
        port = listener.getsockname()[1]
        app = create_app(Settings(database=Path(temp)/'test.sqlite3',
                                 public_url=f'http://127.0.0.1:{port}/call-translator-saas',
                                 google_client_id='test', google_client_secret='test',
                                 owner_email='owner@example.com'))
        runner = web.AppRunner(app, access_log=None)
        await runner.setup()
        try:
            site = web.SockSite(runner, listener)
            await site.start()
            store = app[STORE]
            owner = store.register('owner', 'owner@example.com')
            customer = store.register('customer', 'customer@example.com')
            other = store.register('other', 'other@example.com')
            for index in range(23):
                started = int(time.time())-10000-index*300
                with patch('server.accounting.time.time', return_value=started):
                    call = store.start(customer)
                    store.speech(call, 'incoming', 0, 1300)
                with patch('server.accounting.time.time', return_value=started+125):
                    store.stop(call)
            for index in range(12):
                store.db.execute("INSERT INTO administrative_credits VALUES (?, ?, 60000, ?)",
                                 (f'gift-{index}', customer, int(time.time())-index*60))
            for index in range(11):
                store.register('idle-'+str(index), f'idle-{index}@example.com')
            call = store.start(other)
            store.stop(call)
            process = await asyncio.create_subprocess_exec('node', 'tools/smoke_redesign.cjs',
                stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
            fixture = {'base': f'http://127.0.0.1:{port}/call-translator-saas',
                       'customer': app[IDENTITY].issue_browser(customer),
                       'owner': app[IDENTITY].issue_browser(owner)}
            try:
                out, err = await asyncio.wait_for(process.communicate(json.dumps(fixture).encode()), timeout=110)
            except BaseException:
                if process.returncode is None:
                    process.kill()
                    await process.wait()
                raise
            print(out.decode('utf-8', errors='replace'))
            if process.returncode:
                raise RuntimeError(err.decode('utf-8', errors='replace'))
        finally:
            await runner.cleanup()


if __name__ == '__main__':
    asyncio.run(main())
