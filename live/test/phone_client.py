"""Test tool: talk to the phone app's listener the way a phone does (https, the Mac's own certificate, the private link)."""
import http.client, json, os, ssl, secrets
HERE = os.path.dirname(os.path.abspath(__file__)); DIR = os.path.join(os.path.dirname(HERE), 'phone')

class PhoneClient:
    def __init__(self, host='127.0.0.1', port=8766, key=None, verify=True):
        self.key = key or json.load(open(f'{DIR}/link.json'))['key']; self.host, self.port = host, port
        self.ctx = ssl.create_default_context(cafile=f'{DIR}/ca.crt') if verify else ssl.create_default_context()  # verify=False here means: the phone's ordinary trust store, without the Mac's certificate
        self.con = None; self.sid = secrets.token_hex(10)
    def raw(self, method, path, body=None, headers=None, timeout=30):
        for attempt in (0, 1):
            try:
                if self.con is None: self.con = http.client.HTTPSConnection(self.host, self.port, context=self.ctx, timeout=timeout)
                self.con.request(method, path, body=body, headers=headers or {}); r = self.con.getresponse(); b = r.read(); return r.status, dict(r.getheaders()), b
            except (http.client.HTTPException, ConnectionError, BrokenPipeError):
                try: self.con.close()
                except Exception: pass
                self.con = None
                if attempt: raise
    def get(self, path, key=None, **kw): return self.raw('GET', f'/k/{key or self.key}/{path}', **kw)
    def json(self, path, **kw): s, h, b = self.get(path, **kw); return s, (json.loads(b) if b[:1] in (b'{', b'[') else None)
    def look(self, jpg, printing='1st', focus='', only=1, one=0, sid=None):
        s, h, b = self.raw('POST', f'/k/{self.key}/api/look?s={sid or self.sid}&p={printing}&f={focus}&o={only}&one={one}', body=jpg, headers={'Content-Type': 'image/jpeg'})
        return s, (json.loads(b) if b[:1] == b'{' else None)
