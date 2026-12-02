"""Exercise B over real HTTP without resetting existing data or recording tokens."""
import argparse
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import time
from uuid import uuid4

import httpx

ROOT = Path(__file__).resolve().parent.parent


def run(base_url: str):
    accounts = json.loads((ROOT/'docs/demo-accounts.json').read_text(encoding='utf-8'))
    steps = []
    with httpx.Client(base_url=base_url, timeout=15) as client:
        def request(method, path, expected, **kwargs):
            response = client.request(method, path, **kwargs)
            steps.append({'method': method, 'path': path, 'status': response.status_code})
            if response.status_code != expected:
                raise RuntimeError(f'{method} {path}: {response.status_code}: {response.text}')
            return response.json()

        def login(role):
            account = next(a for a in accounts if a['role'] == role)
            body = request('POST', '/auth/login', 200,
                json={'email': account['email'], 'password': account['password']})
            return {'Authorization': 'Bearer '+body['access_token']}

        admin = login('ADMIN')
        student = login('STUDENT')
        me = request('GET', '/auth/me', 200, headers=student)
        types = request('GET', '/equipment-types', 200, headers=student)
        unit = request('POST', '/admin/units', 201, headers=admin, json={
            'type_id': types['items'][0]['type_id'], 'asset_code': 'B-SMOKE-'+uuid4().hex[:12],
            'location': 'B HTTP demo room',
        })
        unit_id = unit['unit_id']
        start = datetime.now(timezone.utc)+timedelta(seconds=2)
        end = start+timedelta(minutes=30)
        data = {'unit_id': unit_id, 'start_at': start.isoformat(), 'end_at': end.isoformat()}
        availability = request('GET', f'/units/{unit_id}/availability', 200, headers=student,
            params={'start_at': data['start_at'], 'end_at': data['end_at']})
        assert availability['available']
        reservation = request('POST', '/reservations', 201, headers=student, json=data)
        assert reservation['borrower_id'] == me['user_id']
        rid = reservation['reservation_id']
        conflict = request('POST', '/reservations', 409, headers=student, json=data)
        assert conflict['code'] == 'SLOT_CONFLICT'
        request('POST', f'/admin/reservations/{rid}/checkout', 403, headers=student)
        while datetime.now(timezone.utc) < start:
            time.sleep(0.05)
        picked = request('POST', f'/admin/reservations/{rid}/checkout', 200, headers=admin)
        assert picked['status'] == 'BORROWED' and picked['loan']['returned_at'] is None
        returned = request('POST', f'/admin/reservations/{rid}/return', 200, headers=admin)
        assert returned['status'] == 'RETURNED' and returned['loan']['returned_at'] is not None
        request('POST', f'/admin/reservations/{rid}/return', 409, headers=admin)
        start = end+timedelta(hours=1)
        cancelled = request('POST', '/reservations', 201, headers=student, json={
            'unit_id': unit_id, 'start_at': start.isoformat(), 'end_at': (start+timedelta(hours=1)).isoformat()})
        result = request('POST', f"/reservations/{cancelled['reservation_id']}/cancel", 200, headers=student)
        assert result['status'] == 'CANCELLED'
        maintenance = request('POST', f'/admin/units/{unit_id}/maintenance', 201,
            headers=admin, json={'reason': 'Post-demo check'})
        request('POST', f"/admin/maintenance/{maintenance['maintenance_id']}/close", 200, headers=admin)
        history = request('GET', '/reservations/me', 200, headers=student)
        assert any(i['reservation_id'] == rid and i['status'] == 'RETURNED' for i in history['items'])
    return {'measured_at': datetime.now(timezone.utc).isoformat(), 'base_url': base_url,
            'unit_id': unit_id, 'reservation_id': rid, 'steps': steps, 'passed': True}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base-url', default='http://127.0.0.1:8000')
    parser.add_argument('--output', type=Path, default=ROOT/'results/b-http-smoke.json')
    args = parser.parse_args()
    result = run(args.base_url)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f"HTTP smoke passed: {len(result['steps'])} requests; {args.output}")
