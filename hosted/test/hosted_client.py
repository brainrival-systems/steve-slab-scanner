"""Test tool: talk to the hosted phone app the way its page does, including the short memory the page carries. Same calls as live/test/phone_client.py."""
import http.client, json, os, secrets, ssl, time, urllib.parse
import certifi
HERE = os.path.dirname(os.path.abspath(__file__)); DIR = HERE

class HostedClient:
    """SC_URL: the site, for example https://….vercel.app or http://127.0.0.1:8799. The key comes from hosted/private/link.json."""
    def __init__(self, key=None, **_):
        u = urllib.parse.urlparse(os.environ['SC_URL']); self.https, self.host = u.scheme == 'https', u.netloc; self.key = key or json.load(open(f'{HERE}/../private/link.json'))['key']
        self.extra = {'x-vercel-protection-bypass': os.environ['SC_BYPASS']} if os.environ.get('SC_BYPASS') else {}  # only when Vercel's own login guards the site
        self.con = None; self.sid = secrets.token_hex(10); self.memo = {}; self.trips = []
    def raw(self, method, path, body=None, headers=None, timeout=120):
        for attempt in (0, 1):
            try:
                if self.con is None: self.con = http.client.HTTPSConnection(self.host, context=ssl.create_default_context(cafile=certifi.where()), timeout=timeout) if self.https else http.client.HTTPConnection(self.host, timeout=timeout)
                t = time.time(); self.con.request(method, path, body=body, headers={'User-Agent': 'card-graphics/1.0', **self.extra, **(headers or {})}); r = self.con.getresponse(); b = r.read(); self.trips.append(time.time() - t); return r.status, dict(r.getheaders()), b
            except (http.client.HTTPException, ConnectionError, BrokenPipeError):
                try: self.con.close()
                except Exception: pass
                self.con = None
                if attempt: raise
    def get(self, path, key=None, **kw): return self.raw('GET', f'/k/{key or self.key}/{path}', **kw)
    def json(self, path, **kw): s, h, b = self.get(path, **kw); return s, (json.loads(b) if b[:1] in (b'{', b'[') else None)
    def look(self, jpg, printing='1st', focus='', only=1, one=0, sid=None):
        sid = sid or self.sid; h = {'Content-Type': 'image/jpeg', **({'X-Look-State': self.memo[sid]} if self.memo.get(sid) and not one else {})}
        s, _, b = self.raw('POST', f'/k/{self.key}/api/look?s={sid}&p={printing}&f={focus}&o={only}&one={one}', body=jpg, headers=h); r = json.loads(b) if b[:1] == b'{' else None
        if s == 200 and not one: self.memo[sid] = r.get('state', '')
        return s, r
