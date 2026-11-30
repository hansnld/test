import json
import re
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import unquote

TOKEN = Path('/tmp/winluma-token').read_text().strip()
PUBLIC_KEY = Path('/tmp/winluma-public.pem').read_text()
OUT = Path('/tmp/winluma-upload')
OUT.mkdir(parents=True, exist_ok=True)
EXPECTED_NAME = 'audited109.zip'

UPLOADER = f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Winluma final translation upload</title>
<style>body{{font:16px system-ui;max-width:760px;margin:40px auto;padding:0 20px;background:#07152d;color:#fff}}button{{background:#ff6a00;color:#fff;border:0;border-radius:8px;padding:12px 18px;font-weight:700}}input{{display:block;margin:20px 0}}pre{{white-space:pre-wrap;background:#10254a;padding:14px;border-radius:8px}}</style></head>
<body><h1>Winluma — final 109-language audit</h1><p>Select <strong>Winluma_Round10_ALL_109_LANGUAGES_AUDITED_CORRECTED_CHECKPOINT.zip</strong>. The file is encrypted in your browser before upload.</p>
<input id="file" type="file" accept=".zip"><button id="send">Encrypt and upload</button><pre id="status">Ready.</pre>
<script>
const token={json.dumps(TOKEN)};
const pem={json.dumps(PUBLIC_KEY)};
const status=document.getElementById('status');
function b64(buf){{let s='';const b=new Uint8Array(buf);for(let i=0;i<b.length;i+=0x8000)s+=String.fromCharCode(...b.subarray(i,i+0x8000));return btoa(s)}}
function pemBytes(p){{const s=p.replace(/-----[^-]+-----/g,'').replace(/\s/g,'');return Uint8Array.from(atob(s),c=>c.charCodeAt(0)).buffer}}
function hex(buf){{return [...new Uint8Array(buf)].map(x=>x.toString(16).padStart(2,'0')).join('')}}
document.getElementById('send').onclick=async()=>{{
 try{{
  const file=document.getElementById('file').files[0];
  if(!file) throw new Error('Choose the ZIP file first.');
  if(file.size<45_000_000||file.size>70_000_000) throw new Error('Unexpected file size: '+file.size+' bytes.');
  status.textContent='Reading and encrypting '+file.name+'…';
  const plain=await file.arrayBuffer();
  const digest=hex(await crypto.subtle.digest('SHA-256',plain));
  const aes=await crypto.subtle.generateKey({{name:'AES-GCM',length:256}},true,['encrypt']);
  const raw=await crypto.subtle.exportKey('raw',aes);
  const iv=crypto.getRandomValues(new Uint8Array(12));
  const encrypted=await crypto.subtle.encrypt({{name:'AES-GCM',iv}},aes,plain);
  const rsa=await crypto.subtle.importKey('spki',pemBytes(pem),{{name:'RSA-OAEP',hash:'SHA-256'}},false,['encrypt']);
  const wrapped=await crypto.subtle.encrypt({{name:'RSA-OAEP'}},rsa,raw);
  status.textContent='Uploading encrypted file… Keep this page open.';
  const response=await fetch('/upload/'+token+'/audited109.zip',{{method:'POST',body:encrypted,headers:{{'Content-Type':'application/octet-stream','X-Encrypted-Key':b64(wrapped),'X-IV':b64(iv),'X-SHA256':digest,'X-Plain-Size':String(file.size)}}}});
  const body=await response.json();
  if(!response.ok) throw new Error(JSON.stringify(body));
  status.textContent='Upload complete. You may close this page and return to ChatGPT.';
 }}catch(error){{status.textContent='Error: '+error.message}}
}};
</script></body></html>'''

class Handler(BaseHTTPRequestHandler):
    def cors(self):
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'POST, OPTIONS, GET')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type, X-Encrypted-Key, X-IV, X-SHA256, X-Plain-Size')

    def reply_json(self, status_code, payload):
        body = json.dumps(payload).encode()
        self.send_response(status_code)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body)))
        self.cors()
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self.send_response(204)
        self.cors()
        self.end_headers()

    def do_GET(self):
        if self.path == '/':
            body = UPLOADER.encode()
            self.send_response(200)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            self.cors()
            self.end_headers()
            self.wfile.write(body)
            return
        if self.path == '/health':
            self.reply_json(200, {'ok': True, 'received': (OUT / 'audited109.zip.enc').exists()})
            return
        self.reply_json(404, {'error': 'not found'})

    def do_POST(self):
        match = re.fullmatch(r'/upload/([^/]+)/([^/]+)', self.path)
        if not match or match.group(1) != TOKEN or unquote(match.group(2)) != EXPECTED_NAME:
            self.reply_json(404, {'error': 'not found'})
            return
        try:
            length = int(self.headers.get('Content-Length', '0'))
        except ValueError:
            length = 0
        if length < 45_000_000 or length > 72_000_000:
            self.reply_json(400, {'error': 'invalid encrypted length', 'length': length})
            return
        meta = {
            'encrypted_key': self.headers.get('X-Encrypted-Key', ''),
            'iv': self.headers.get('X-IV', ''),
            'sha256': self.headers.get('X-SHA256', ''),
            'plain_size': self.headers.get('X-Plain-Size', ''),
        }
        if not all(meta.values()):
            self.reply_json(400, {'error': 'missing encryption metadata'})
            return
        temp = OUT / 'audited109.zip.enc.tmp'
        final = OUT / 'audited109.zip.enc'
        remaining = length
        with temp.open('wb') as stream:
            while remaining:
                chunk = self.rfile.read(min(1024 * 1024, remaining))
                if not chunk:
                    break
                stream.write(chunk)
                remaining -= len(chunk)
        if remaining:
            temp.unlink(missing_ok=True)
            self.reply_json(400, {'error': 'short body', 'remaining': remaining})
            return
        temp.replace(final)
        (OUT / 'audited109.zip.json').write_text(json.dumps(meta, indent=2))
        self.reply_json(200, {'ok': True, 'encrypted_size': final.stat().st_size})

    def log_message(self, fmt, *args):
        print('%s - %s' % (self.address_string(), fmt % args), flush=True)

ThreadingHTTPServer(('127.0.0.1', 8000), Handler).serve_forever()
