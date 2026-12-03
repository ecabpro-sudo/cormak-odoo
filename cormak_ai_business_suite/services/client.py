"""Minimal server-side client for Cormak's documented public REST API.

This transport is a foundation, not a complete Odoo integration. The caller must
persist the request UUID and immutable payload before the first paid submission.
"""
import json
import re
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener
from uuid import UUID

API_ROOT = 'https://api.cormak.app/v1'
MAX_RESPONSE = 1_000_000


class CormakError(Exception):
    def __init__(self, code, status=None):
        self.code, self.status = code, status
        super().__init__(code)


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class CormakClient:
    def __init__(self, key, *, opener=None, timeout=30):
        if not isinstance(key, str) or not re.fullmatch(r'ck_live_[0-9a-f]{64}', key):
            raise ValueError('Invalid Cormak API key format')
        self._key = key
        self._opener = opener or build_opener(_NoRedirect())
        self._timeout = timeout

    def _request(self, method, path, payload=None, request_id=None):
        headers = {'Authorization': 'Bearer ' + self._key, 'Accept': 'application/json',
                   'User-Agent': 'Cormak-Odoo/1.0'}
        body = None
        if payload is not None:
            body = json.dumps(payload, separators=(',', ':')).encode('utf-8')
            headers['Content-Type'] = 'application/json'
        if request_id is not None:
            headers['Idempotency-Key'] = str(UUID(str(request_id)))
        req = Request(API_ROOT + path, data=body, headers=headers, method=method)
        try:
            with self._opener.open(req, timeout=self._timeout) as response:
                raw = response.read(MAX_RESPONSE + 1)
                if len(raw) > MAX_RESPONSE:
                    raise CormakError('response_too_large')
                result = json.loads(raw)
                if not isinstance(result, dict):
                    raise CormakError('invalid_response')
                return result
        except HTTPError as exc:
            # Do not expose response bodies: a proxy may reflect credentials or data.
            raise CormakError('http_error', exc.code) from None
        except (URLError, TimeoutError, OSError):
            raise CormakError('transport_error') from None
        except (UnicodeError, ValueError):
            raise CormakError('invalid_response') from None

    def account(self):
        return self._request('GET', '/account')

    def quote(self, kind, payload):
        if kind not in ('image', 'video', '3d'):
            raise ValueError('Unsupported generation kind')
        return self._request('POST', '/quote', {**payload, 'kind': kind})

    def start(self, kind, payload, request_id):
        paths = {'image': '/images', 'video': '/videos', '3d': '/3d'}
        if kind not in paths:
            raise ValueError('Unsupported generation kind')
        request_id = str(UUID(str(request_id)))
        if 'request_id' in payload and payload['request_id'] != request_id:
            raise ValueError('Conflicting request IDs')
        return self._request('POST', paths[kind], {**payload, 'request_id': request_id}, request_id)

    def job(self, job_id):
        return self._request('GET', '/jobs/' + str(UUID(str(job_id))))
