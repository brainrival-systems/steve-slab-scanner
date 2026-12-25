"""Talks to OBS through its built-in WebSocket server (Tools > WebSocket Server Settings): lists sources and takes pictures of one.
The password is read from OBS's own settings file each time it connects. It is never printed, logged or copied anywhere."""
import base64, hashlib, json, os, threading, time, uuid
from websockets.sync.client import connect
CFG = os.path.expanduser('~/Library/Application Support/obs-studio/plugin_config/obs-websocket/config.json')


def jpeg_size(b):
    """Width and height of a JPEG, read from its header."""
    i = 2
    while i + 9 < len(b):
        if b[i] != 0xFF: i += 1; continue
        m = b[i + 1]
        if m in (0xC0, 0xC1, 0xC2): return int.from_bytes(b[i + 7:i + 9], 'big'), int.from_bytes(b[i + 5:i + 7], 'big')
        i += 2 + (int.from_bytes(b[i + 2:i + 4], 'big') if m not in (0xD8, 0x01) and not 0xD0 <= m <= 0xD7 else 0)
    raise ValueError('not a JPEG')


def enabled():
    try: return bool(json.load(open(CFG)).get('server_enabled'))
    except Exception: return False


class Refused(RuntimeError):
    """OBS answered, but said no to this one request (the connection itself is fine)."""


class OBS:
    def __init__(self): self.ws, self.lock, self.size = None, threading.Lock(), {}

    def open(self):
        cfg = json.load(open(CFG))
        if not cfg.get('server_enabled'): raise RuntimeError("OBS's WebSocket server is switched off")
        ws = connect(f"ws://127.0.0.1:{cfg.get('server_port', 4455)}", max_size=64 * 2 ** 20, open_timeout=3)
        try:
            hello = json.loads(ws.recv(timeout=3))['d']; ident = {'rpcVersion': 1, 'eventSubscriptions': 0}; a = hello.get('authentication')
            if a:
                secret = base64.b64encode(hashlib.sha256((cfg.get('server_password', '') + a['salt']).encode()).digest()).decode()
                ident['authentication'] = base64.b64encode(hashlib.sha256((secret + a['challenge']).encode()).digest()).decode()
            ws.send(json.dumps({'op': 1, 'd': ident}))
            if json.loads(ws.recv(timeout=3)).get('op') != 2: raise RuntimeError('OBS refused the connection')
        except Exception:
            ws.close(); raise
        self.ws = ws; return hello.get('obsStudioVersion') or hello.get('obsWebSocketVersion')

    def close(self):
        try: self.ws and self.ws.close()
        except Exception: pass
        self.ws = None

    def call(self, kind, **data):
        with self.lock:
            if self.ws is None: raise RuntimeError('not connected to OBS')
            rid = uuid.uuid4().hex; self.ws.send(json.dumps({'op': 6, 'd': {'requestType': kind, 'requestId': rid, 'requestData': data}}))
            while True:
                m = json.loads(self.ws.recv(timeout=6))
                if m.get('op') == 7 and m['d']['requestId'] == rid:
                    st = m['d']['requestStatus']
                    if not st['result']: raise Refused(f"OBS: {kind} failed ({st.get('code')} {st.get('comment', '')})")
                    return m['d'].get('responseData') or {}

    def shot(self, source, longest=1920, quality=95):
        """One JPEG picture of a source or scene, as OBS is drawing it right now, never larger than `longest` on its long side.
        OBS stretches a picture to whatever width and height it is given, so the right pair is worked out from the source's own shape (re-checked every 10 s)."""
        grab = lambda **size: base64.b64decode(self.call('GetSourceScreenshot', sourceName=source, imageFormat='jpg', imageCompressionQuality=quality, **size)['imageData'].split(',', 1)[1])
        known = self.size.get(source)
        if known is None or time.time() - known[1] > 10:
            b = grab(); w, h = jpeg_size(b); k = longest / max(w, h)
            self.size[source] = (dict(imageWidth=max(8, round(w * k)), imageHeight=max(8, round(h * k))) if k < 1 else {}, time.time())
            if k >= 1: return b
        return grab(**self.size[source][0])

    def cameras(self, source):
        """The cameras this Mac has, as an OBS camera source lists them, and the one it is set to. (id now, its name, [{id, name}])"""
        s = self.call('GetInputSettings', inputName=source)['inputSettings']; items = self.call('GetInputPropertiesListPropertyItems', inputName=source, propertyName='device')['propertyItems']
        return s.get('device') or '', s.get('device_name') or '', [dict(id=i['itemValue'], name=i['itemName']) for i in items if i.get('itemEnabled', True) and i.get('itemValue') and 'OBS Virtual' not in i['itemName']]

    def set_camera(self, source, cid, name):
        self.call('SetInputSettings', inputName=source, inputSettings=dict(device=cid, device_name=name), overlay=True); self.size.pop(source, None)

    def sources(self):
        """Things a card camera could be: video inputs first, then scenes. [{name, kind}]"""
        skip = ('browser_source', 'coreaudio', 'sck_audio', 'wasapi', 'pulse', 'text_', 'color_source', 'image_source', 'slideshow')
        ins = [dict(name=i['inputName'], kind=i['inputKind']) for i in self.call('GetInputList').get('inputs', []) if not any(i['inputKind'].startswith(s) for s in skip)]
        return ins + [dict(name=s['sceneName'], kind='scene') for s in self.call('GetSceneList').get('scenes', [])]
