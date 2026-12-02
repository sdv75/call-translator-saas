"""Read-only account histories. Money is stored in currency minor units."""

import time

PAGE_SIZE = 10


def page_number(query):
    value = query.get('page', '1')
    if not value.isascii() or not value.isdigit() or not 1 <= len(value) <= 7:
        raise ValueError('Invalid page')
    number = int(value)
    if number < 1:
        raise ValueError('Invalid page')
    return number


def owner(store, account, settings):
    email = store.db.execute('SELECT email FROM accounts WHERE id=?', (account,)).fetchone()[0]
    return bool(settings.owner_email and email and email.casefold() == settings.owner_email.strip().casefold())


def calls(store, account, page):
    where, args = ('WHERE c.account_id=?', [account]) if account else ('', [])
    total = store.db.execute(f'SELECT count(*) FROM calls c {where}', args).fetchone()[0]
    rows = store.db.execute(f'''SELECT c.id, c.state, c.speech_ms, c.stop_reason,
        c.started_at, c.ended_at, c.charged_minor, c.currency, c.account_id, a.email
        FROM calls c JOIN accounts a ON a.id=c.account_id {where}
        ORDER BY c.started_at DESC, c.rowid DESC LIMIT ? OFFSET ?''',
        [*args, PAGE_SIZE, (page-1)*PAGE_SIZE]).fetchall()
    result = []
    now = int(time.time()*1000)
    for row in rows:
        item = dict(zip(('id', 'state', 'speech_ms', 'stop_reason', 'started_at', 'ended_at',
                         'charged_minor', 'currency', 'account_id', 'email'), row))
        item['duration_ms'] = (max(0, (item['ended_at'] or now)-item['started_at'])
                               if item['started_at'] is not None else None)
        if account:
            item.pop('account_id')
            item.pop('email')
        result.append(item)
    return {'calls': result, 'page': page, 'page_size': PAGE_SIZE, 'total': total}


def topups(store, account, page):
    # Administrative gifts are shown separately from actual purchases. Neither
    # a trial nor a gift is revenue; reserve/release movements are excluded.
    where, args = ('WHERE t.account_id=?', [account]) if account else ('', [])
    source = '''(
        SELECT id, account_id, created_at, amount_minor, currency, credited_ms, status, 'payment' AS kind FROM payments
        UNION ALL
        SELECT reference, account_id, created_at, 0, 'USD', amount_ms, 'paid', 'gift' FROM administrative_credits
        UNION ALL
        SELECT CAST(id AS TEXT), account_id, created_at, 0, 'USD', amount_ms, 'paid', 'trial' FROM ledger WHERE kind='trial'
    ) t'''
    total = store.db.execute(f'SELECT count(*) FROM {source} {where}', args).fetchone()[0]
    rows = store.db.execute(f'''SELECT t.id, t.created_at, t.amount_minor, t.currency,
        t.credited_ms, t.status, t.kind, t.account_id, a.email FROM {source}
        JOIN accounts a ON a.id=t.account_id {where}
        ORDER BY t.created_at DESC, t.kind, t.id DESC LIMIT ? OFFSET ?''',
        [*args, PAGE_SIZE, (page-1)*PAGE_SIZE]).fetchall()
    result = []
    for row in rows:
        item = dict(zip(('id', 'created_at', 'amount_minor', 'currency', 'credited_ms',
                         'status', 'kind', 'account_id', 'email'), row))
        if account:
            item.pop('account_id')
            item.pop('email')
        result.append(item)
    return {'topups': result, 'page': page, 'page_size': PAGE_SIZE, 'total': total}


def summary(store):
    counts = store.db.execute('''SELECT count(*), COALESCE(sum(speech_ms),0),
        COALESCE(sum(state='active'),0) FROM calls''').fetchone()
    return {'clients': store.db.execute('SELECT count(*) FROM accounts').fetchone()[0],
            'calls': counts[0], 'speech_ms': counts[1], 'active_calls': counts[2]}


def user_summary(store, account):
    row = store.db.execute('SELECT id, email, balance_ms FROM accounts WHERE id=?', (account,)).fetchone()
    if row is None:
        raise KeyError('Unknown account')
    totals = store.db.execute('''SELECT count(*), COALESCE(sum(speech_ms),0),
        COALESCE(sum(state='active'),0), COALESCE(sum(reserve_ms),0),
        sum(CASE WHEN started_at IS NOT NULL THEN max(0, COALESCE(ended_at,?)-started_at) END),
        COALESCE(sum(charged_minor IS NULL),0), COALESCE(sum(started_at IS NULL),0)
        FROM calls WHERE account_id=?''', (int(time.time()*1000), account)).fetchone()
    spent = store.db.execute('''SELECT currency, sum(charged_minor) FROM calls
        WHERE account_id=? AND charged_minor IS NOT NULL AND currency IS NOT NULL GROUP BY currency''', (account,)).fetchall()
    paid = store.db.execute('''SELECT currency, sum(amount_minor) FROM payments
        WHERE account_id=? AND status='paid' GROUP BY currency''', (account,)).fetchall()
    topups_count = store.db.execute("SELECT count(*) FROM payments WHERE account_id=? AND status='paid'", (account,)).fetchone()[0]
    return {'account_id': row[0], 'email': row[1], 'balance_ms': row[2]+totals[3],
            'calls': totals[0], 'speech_ms': totals[1], 'active_calls': totals[2],
            'duration_ms': totals[4] if totals[0] else 0, 'topups_count': topups_count,
            'unknown_amounts': totals[5], 'unknown_durations': totals[6],
            'spent': [{'currency': currency, 'amount_minor': amount} for currency, amount in spent],
            'paid': [{'currency': currency, 'amount_minor': amount} for currency, amount in paid]}


def users(store, page):
    total = store.db.execute('SELECT count(*) FROM accounts').fetchone()[0]
    ids = store.db.execute('SELECT id FROM accounts ORDER BY rowid DESC LIMIT ? OFFSET ?',
                           (PAGE_SIZE, (page-1)*PAGE_SIZE)).fetchall()
    return {'users': [user_summary(store, row[0]) for row in ids],
            'page': page, 'page_size': PAGE_SIZE, 'total': total}
