"""Creem Merchant of Record checkout creation and webhook verification."""

import hashlib
import hmac
import json
import uuid


def verify_creem_signature(raw_body: bytes, signature: str, secret: str) -> bool:
    if not secret or not signature:
        return False
    expected = hmac.new(secret.encode('utf-8'), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature.strip().lower())


async def create_creem_checkout(session, settings, account_id: str, email: str | None, package_key: str, language: str = 'uk') -> str:
    product_id, _, _ = settings.creem_packages[package_key]
    payload = {
        'product_id': product_id,
        'request_id': f'{account_id}:{package_key}:{uuid.uuid4().hex[:12]}',
        'success_url': f'{settings.public_url}/account?lang={language}',
        'metadata': {'account_id': account_id, 'package': package_key},
    }
    if email:
        payload['customer'] = {'email': email}
    async with session.post(
        f'{settings.creem_api_base}/v1/checkouts',
        headers={'x-api-key': settings.creem_api_key, 'Content-Type': 'application/json'},
        json=payload,
        allow_redirects=False,
    ) as response:
        if response.status >= 400:
            raise ValueError('creem_checkout_failed')
        data = await response.json()
    checkout_url = data.get('checkout_url', '')
    if not isinstance(checkout_url, str) or not checkout_url.startswith('https://'):
        raise ValueError('creem_checkout_invalid')
    return checkout_url


def handle_creem_webhook(settings, store, raw_body: bytes, signature: str) -> dict:
    if not verify_creem_signature(raw_body, signature, settings.creem_webhook_secret):
        raise ValueError('invalid_signature')
    event = json.loads(raw_body.decode('utf-8'))
    event_type = event.get('eventType') or event.get('type') or ''
    if event_type != 'checkout.completed':
        return {'status': 'ignored', 'event_type': event_type}
    obj = event.get('object') or {}
    metadata = obj.get('metadata') or {}
    account_id = metadata.get('account_id')
    if not isinstance(account_id, str) or not account_id:
        raise ValueError('missing_account_id')
    package_key = str(metadata.get('package') or '')
    product = obj.get('product')
    product_id = product.get('id') if isinstance(product, dict) else product
    matched = settings.creem_packages.get(package_key)
    if matched is None and product_id:
        matched = next((item for item in settings.creem_packages.values() if item[0] == product_id), None)
    if matched is None:
        raise ValueError('unknown_package')
    expected_product_id, expected_amount_minor, credited_ms = matched
    if product_id and product_id != expected_product_id:
        raise ValueError('product_mismatch')
    order = obj.get('order') or {}
    payment_id = order.get('id') or obj.get('id') or event.get('id')
    if not isinstance(payment_id, str) or not payment_id:
        raise ValueError('missing_payment_id')
    amount_minor = int(order['amount']) if order.get('amount') is not None else expected_amount_minor
    currency = str(order.get('currency') or 'USD')
    credited = store.record_payment(f'creem:{payment_id}', account_id, amount_minor, currency, credited_ms)
    return {'status': 'credited' if credited else 'duplicate'}
