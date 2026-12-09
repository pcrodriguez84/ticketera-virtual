"""Public HTTP flow. The services themselves obtain both internal tokens."""

import os
import sys
from datetime import UTC, datetime, timedelta

import httpx
from prepare_users import IDENTITY, register

EVENT = 'http://event-service:8000'
SALES = 'http://sales-service:8000'


def check(condition, label):
    if not condition:
        raise SystemExit('FAIL ' + label)


def run(client):
    def api(method, url, expected=200, token=None, key=None, body=None):
        headers = {'Authorization': 'Bearer ' + token} if token else {}
        if key:
            headers['Idempotency-Key'] = key
        response = client.request(method, url, headers=headers, json=body)
        check(response.status_code == expected, f'{method} {url}: HTTP {response.status_code}, expected {expected}')
        return response.json()

    if sys.argv[1:] == ['register']:
        for url in [IDENTITY + '/health', EVENT + '/v1/events', SALES + '/health']:
            api('GET', url)
        check(api('GET', IDENTITY + '/.well-known/jwks.json')['keys'], 'empty JWKS')
        for role in ('owner', 'customer'):
            register(client, role)
        print('PASS availability, JWKS, customer registrations')
        return

    def login(role):
        values = {k: os.environ[f'ETAPA_G_{role}_{k.upper()}'] for k in ('email', 'password')}
        return api('POST', IDENTITY + '/v1/auth/login', body=values)['accessToken']

    owner, buyer = login('OWNER'), login('CUSTOMER')
    check('EVENT_OWNER' in api('GET', IDENTITY + '/v1/users/me', token=owner)['roles'], 'owner role')
    start = datetime.now(UTC) + timedelta(days=1)
    draft = api('POST', EVENT + '/v1/events', 201, owner, body={
        'title': 'Integración Etapa I', 'description': 'Prueba funcional',
        'startsAt': start.isoformat(), 'endsAt': (start + timedelta(hours=2)).isoformat(),
        'venue': {'name': 'Teatro', 'city': 'La Plata', 'address': 'Calle 1'},
    })
    check(draft['status'] == 'DRAFT', 'draft')
    event = draft['id']
    endpoint = EVENT + '/v1/events/' + event
    check(api('POST', endpoint + '/publish', 409, owner)['code'] == 'EVENT_NOT_READY', 'negative readiness')
    inventory = api('PUT', f'{SALES}/v1/events/{event}/inventory', token=owner, body={
        'zones': [{'code': 'GA', 'name': 'General', 'kind': 'GENERAL', 'capacity': 10}],
    })
    check(inventory['ready'] is True, 'inventory')
    check(api('POST', endpoint + '/publish', token=owner)['status'] == 'PUBLISHED', 'publish')
    check(api('GET', endpoint)['status'] == 'PUBLISHED', 'public event')
    print('PASS DRAFT, real readiness before/after inventory, public PUBLISHED')
    reservation = api('POST', SALES + '/v1/reservations', 201, buyer, event + '-reserve', {
        'eventId': event, 'selections': [{'zoneCode': 'GA', 'quantity': 2}],
    })
    check(reservation['status'] == 'HELD', 'reservation')
    def purchase():
        return api('POST', SALES + '/v1/purchases', 201, buyer, event + '-buy', {'reservationId': reservation['id']})

    first = purchase()
    check(first['status'] == 'CONFIRMED', 'payment')
    tickets = {t['id'] for t in first['tickets']}
    check(len(tickets) == 2, 'issued tickets')
    replay = purchase()
    stored = api('GET', SALES + '/v1/purchases/' + first['id'], token=buyer)
    for result in (first, replay, stored):
        check(result['id'] == first['id'] and len(result['tickets']) == 2
              and {t['id'] for t in result['tickets']} == tickets, 'duplicate tickets')
    print(f"PASS reservation, confirmed payment, replay and two persisted tickets; purchase={first['id']}")


if __name__ == '__main__':
    try:
        with httpx.Client(timeout=20, trust_env=False) as client:
            run(client)
    except Exception as exc:
        raise SystemExit('FAIL smoke: ' + type(exc).__name__) from None
