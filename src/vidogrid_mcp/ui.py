"""Inline views (MCP Apps) that hosts such as Claude render next to a tool result.

- result view: shows the finished images / videos of get_generation instead of bare links.
- upload view: a file picker that sends the file straight to this server's /upload/{id} endpoint.

Hosts without MCP Apps support ignore these and use the normal JSON result, which still has every URL.
Both views speak the small part of the MCP Apps postMessage protocol they need (ui/initialize, tool-result,
size-changed, open-link, message), so they load no external script.
"""
from __future__ import annotations

MIME = "text/html;profile=mcp-app"
RESULT_URI = "ui://vidogrid/result.html"
UPLOAD_URI = "ui://vidogrid/upload.html"

# VidoGrid mark (vidogrid-web/public/favicon.svg), inlined so the view loads no outside image for it.
LOGO_DATA_URI = "data:image/svg+xml;base64," + (
    "PHN2ZyB3aWR0aD0iNTEyIiBoZWlnaHQ9IjUxMiIgdmlld0JveD0iMCAwIDUxMiA1MTIiIGZpbGw9Im5vbmUiIHhtbG5zPSJodHRwOi8vd3d3Ln"
    "czLm9yZy8yMDAwL3N2ZyI+DQogIDwhLS0gVmlkb0dyaWQg4oCUIEFJIHZpZGVvICYgaW1hZ2Ugc3R1ZGlvLiBBIDLDlzIgbWVkaWEgZ3JpZCBv"
    "biBhIGJyYW5kLWxpbWUgdGlsZToNCiAgICAgICBhIHZpZGVvIHRpbGUgKHBsYXkpLCBhbiBpbWFnZSB0aWxlIChzdW4gKyBtb3VudGFpbnMpLC"
    "B0d28gZW1wdHkgc2xvdHMsIGFuZA0KICAgICAgIGFuIEFJIHNwYXJrbGUgYXQgdGhlIGNlbnRyZSB3aGVyZSB0aGUgdGlsZXMgbWVldC4gTGlt"
    "ZSArIGluayBvbmx5LiAtLT4NCiAgPGRlZnM+DQogICAgPGxpbmVhckdyYWRpZW50IGlkPSJiZyIgeDE9IjAiIHkxPSIwIiB4Mj0iNTEyIiB5Mj"
    "0iNTEyIiBncmFkaWVudFVuaXRzPSJ1c2VyU3BhY2VPblVzZSI+DQogICAgICA8c3RvcCBvZmZzZXQ9IjAiIHN0b3AtY29sb3I9IiNkNmZmNWMi"
    "Lz4NCiAgICAgIDxzdG9wIG9mZnNldD0iMSIgc3RvcC1jb2xvcj0iI2I0ZjAwMCIvPg0KICAgIDwvbGluZWFyR3JhZGllbnQ+DQogICAgPGNsaX"
    "BQYXRoIGlkPSJpbWFnZUNsaXAiPg0KICAgICAgPHJlY3QgeD0iMjY4IiB5PSIyNjgiIHdpZHRoPSIxODgiIGhlaWdodD0iMTg4IiByeD0iNDgi"
    "Lz4NCiAgICA8L2NsaXBQYXRoPg0KICA8L2RlZnM+DQoNCiAgPHJlY3Qgd2lkdGg9IjUxMiIgaGVpZ2h0PSI1MTIiIHJ4PSIxMTIiIGZpbGw9In"
    "VybCgjYmcpIi8+DQoNCiAgPCEtLSBFbXB0eSBzbG90cyAtLT4NCiAgPHJlY3QgeD0iMjY4IiB5PSI1NiIgd2lkdGg9IjE4OCIgaGVpZ2h0PSIx"
    "ODgiIHJ4PSI0OCIgZmlsbD0iIzBhMGIwZCIgZmlsbC1vcGFjaXR5PSIwLjE2Ii8+DQogIDxyZWN0IHg9IjU2IiB5PSIyNjgiIHdpZHRoPSIxOD"
    "giIGhlaWdodD0iMTg4IiByeD0iNDgiIGZpbGw9IiMwYTBiMGQiIGZpbGwtb3BhY2l0eT0iMC4xNiIvPg0KDQogIDwhLS0gVmlkZW8gdGlsZSAt"
    "LT4NCiAgPHJlY3QgeD0iNTYiIHk9IjU2IiB3aWR0aD0iMTg4IiBoZWlnaHQ9IjE4OCIgcng9IjQ4IiBmaWxsPSIjMGEwYjBkIi8+DQogIDxwYX"
    "RoIGQ9Ik0xMzEgMTE0IEwxMzEgMTg2IEwxOTMgMTUwIFoiIGZpbGw9IiNjOGZmMmUiIHN0cm9rZT0iI2M4ZmYyZSIgc3Ryb2tlLXdpZHRoPSIy"
    "MCIgc3Ryb2tlLWxpbmVqb2luPSJyb3VuZCIvPg0KDQogIDwhLS0gSW1hZ2UgdGlsZSAtLT4NCiAgPHJlY3QgeD0iMjY4IiB5PSIyNjgiIHdpZH"
    "RoPSIxODgiIGhlaWdodD0iMTg4IiByeD0iNDgiIGZpbGw9IiMwYTBiMGQiLz4NCiAgPGcgY2xpcC1wYXRoPSJ1cmwoI2ltYWdlQ2xpcCkiPg0K"
    "ICAgIDxjaXJjbGUgY3g9IjMyNiIgY3k9IjMyMyIgcj0iMTkiIGZpbGw9IiNjOGZmMmUiLz4NCiAgICA8cGF0aCBkPSJNMjYwIDQ2NCBMMjYwID"
    "QzMSBMMzM2IDM1OCBMMzc2IDM5OCBMNDAzIDM3MyBMNDY0IDQzMSBMNDY0IDQ2NCBaIiBmaWxsPSIjYzhmZjJlIi8+DQogIDwvZz4NCg0KICA8"
    "IS0tIEFJIHNwYXJrbGUgd2hlcmUgdGhlIHRpbGVzIG1lZXQgKGxpbWUgc3Ryb2tlIGN1dHMgaXQgb3V0IG9mIHRoZSB0aWxlcykgLS0+DQogID"
    "xwYXRoIGQ9Ik0yNTYgMTc0IEMyNjYgMjMxIDI4MSAyNDYgMzM4IDI1NiBDMjgxIDI2NiAyNjYgMjgxIDI1NiAzMzggQzI0NiAyODEgMjMxIDI2"
    "NiAxNzQgMjU2IEMyMzEgMjQ2IDI0NiAyMzEgMjU2IDE3NCBaIiBmaWxsPSIjMGEwYjBkIiBzdHJva2U9IiNjOGZmMmUiIHN0cm9rZS13aWR0aD"
    "0iMTYiIHN0cm9rZS1saW5lam9pbj0icm91bmQiIHBhaW50LW9yZGVyPSJzdHJva2UiLz4NCjwvc3ZnPg0K"
)
# Mark plus wordmark, shown at the top of both views.
BRAND_HTML = f'<span class="brand"><img src="{LOGO_DATA_URI}" alt=""><b>VidoGrid</b></span>'

_BRIDGE = r"""
<script>
const bridge = (() => {
  let nextId = 1; const pending = new Map(); const handlers = {};
  window.addEventListener('message', (e) => {
    const m = e.data; if (!m || m.jsonrpc !== '2.0') return;
    if (m.id !== undefined && pending.has(m.id)) { const p = pending.get(m.id); pending.delete(m.id); m.error ? p.reject(m.error) : p.resolve(m.result); return; }
    if (m.method && handlers[m.method]) handlers[m.method](m.params || {});
  });
  const post = (msg) => window.parent.postMessage({ jsonrpc: '2.0', ...msg }, '*');
  const request = (method, params) => new Promise((resolve, reject) => { const id = nextId++; pending.set(id, { resolve, reject }); post({ id, method, params }); });
  const notify = (method, params) => post({ method, params });
  const on = (method, fn) => { handlers[method] = fn; };
  // Đo theo nội dung (body), không theo documentElement: documentElement luôn cao ít nhất bằng iframe nên chỉ tăng không giảm
  const resize = () => { const r = document.body.getBoundingClientRect(); notify('ui/notifications/size-changed', { width: Math.ceil(r.width), height: Math.ceil(r.height) }); };
  new ResizeObserver(resize).observe(document.body);
  const ready = request('ui/initialize', { protocolVersion: '2026-01-26', appInfo: { name: 'vidogrid', version: '1' }, appCapabilities: {} })
    .then((r) => { const t = r && r.hostContext && r.hostContext.theme; if (t) document.documentElement.dataset.theme = t; notify('ui/notifications/initialized', {}); return r; })
    .catch(() => null);
  // A tool result's JSON, from structuredContent or from the first text block.
  const payload = (result) => {
    if (!result) return null;
    let v = result.structuredContent;
    if (v && typeof v === 'object' && 'result' in v && Object.keys(v).length === 1) v = v.result;
    if (v) return v;
    const text = (result.content || []).find((c) => c.type === 'text');
    try { return text ? JSON.parse(text.text) : null; } catch { return null; }
  };
  const openLink = (url) => request('ui/open-link', { url }).catch(() => window.open(url, '_blank'));
  const say = (text) => request('ui/message', { role: 'user', content: [{ type: 'text', text }] }).catch(() => null);
  return { on, ready, payload, openLink, say, resize };
})();
</script>
"""

_STYLE = """
<style>
:root { --bg: transparent; --fg: #1a1a1a; --muted: #6b6b6b; --line: #e3e3e3; --accent: #4d7c0f; --brand: #c8ff2e; --brand-ink: #0a0b0d; --card: #fafafa; }
:root[data-theme="dark"] { --accent: #c8ff2e; --fg: #ececec; --muted: #a0a0a0; --line: #333; --card: #1f1f1f; }
@media (prefers-color-scheme: dark) { :root:not([data-theme="light"]) { --accent: #c8ff2e; --fg: #ececec; --muted: #a0a0a0; --line: #333; --card: #1f1f1f; } }
* { box-sizing: border-box; }
body { margin: 0; padding: 12px; background: var(--bg); color: var(--fg); font: 14px/1.45 system-ui, -apple-system, Segoe UI, sans-serif; }
.muted { color: var(--muted); font-size: 12px; }
.grid { display: grid; gap: 8px; grid-template-columns: repeat(auto-fill, minmax(220px, 1fr)); }
.item { border: 1px solid var(--line); border-radius: 10px; overflow: hidden; background: var(--card); }
.item img, .item video { display: block; width: 100%; height: auto; max-height: 520px; object-fit: contain; background: #000; }
.bar { display: flex; justify-content: space-between; align-items: center; gap: 8px; padding: 6px 10px; }
a, button.link { color: var(--accent); background: none; border: 0; padding: 0; cursor: pointer; font: inherit; text-decoration: none; }
.status { padding: 10px 12px; border: 1px solid var(--line); border-radius: 10px; background: var(--card); }
.drop { border: 2px dashed var(--line); border-radius: 12px; padding: 22px; text-align: center; cursor: pointer; }
.drop.over { border-color: var(--accent); }
.btn { background: var(--brand); color: var(--brand-ink); border: 0; border-radius: 8px; padding: 8px 14px; cursor: pointer; font: inherit; }
.btn[disabled] { opacity: .5; cursor: default; }
progress { width: 100%; accent-color: var(--accent); }
.head { display: flex; align-items: center; justify-content: space-between; gap: 8px; margin-bottom: 10px; }
.brand { display: inline-flex; align-items: center; gap: 6px; font-size: 15px; letter-spacing: -0.02em; }
.brand img { height: 20px; width: 20px; display: block; }
.head .muted { text-align: right; }
</style>
"""

RESULT_HTML = f"""<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
{_STYLE}</head><body><div class="head">{BRAND_HTML}<span id="meta" class="muted"></span></div><div id="root" class="muted">Waiting for the result…</div>{_BRIDGE}
<script>
const root = document.getElementById('root'), meta = document.getElementById('meta');
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}}[c]));
function render(r) {{
  if (!r) return;
  // Running: ~estimate (credits locked). Finished: the final charge (0 when failed, since it is refunded).
  const credits = r.credits_used != null ? r.credits_used + ' credits'
    : r.credits_estimated != null ? '~' + r.credits_estimated + ' credits' : '';
  meta.textContent = [r.model, credits].filter(Boolean).join(' · ');
  if (r.failed) {{ root.className = 'status'; root.innerHTML = '<b>Generation failed.</b> ' + esc(r.error || ''); return; }}
  if (!r.done) {{ root.className = 'status'; root.innerHTML = 'Still generating' + (r.progress_percent ? ' (' + esc(r.progress_percent) + '%)' : '') + '…'; return; }}
  const media = [...(r.image_urls || []).map((u) => ['img', u]), ...(r.video_urls || []).map((u) => ['video', u])];
  root.className = '';
  root.innerHTML = '<div class="grid">' + media.map(([kind, url], i) =>
    '<div class="item">' + (kind === 'img' ? '<img src="' + esc(url) + '" alt="Generated image ' + (i + 1) + '">' : '<video src="' + esc(url) + '" controls playsinline preload="metadata"></video>') +
    '<div class="bar"><span class="muted">' + (kind === 'img' ? 'Image' : 'Video') + ' ' + (i + 1) + '</span><button class="link" data-url="' + esc(url) + '">Open</button></div></div>').join('') + '</div><div class="muted" style="margin-top:8px">Links expire. Download what you want to keep.</div>';
  root.querySelectorAll('button[data-url]').forEach((b) => b.onclick = () => bridge.openLink(b.dataset.url));
}}
bridge.on('ui/notifications/tool-result', (p) => render(bridge.payload(p)));
</script></body></html>"""

UPLOAD_HTML = f"""<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
{_STYLE}</head><body>
<div class="head">{BRAND_HTML}<span class="muted">Upload a reference file</span></div>
<div id="drop" class="drop"><b>Choose a file</b> or drop it here<div class="muted">Images up to 20 MB, videos up to 100 MB, audio up to 20 MB</div>
<input id="file" type="file" accept="image/*,video/*,audio/*" hidden></div>
<div id="state" class="muted" style="margin-top:8px"></div>
{_BRIDGE}
<script>
const drop = document.getElementById('drop'), input = document.getElementById('file'), state = document.getElementById('state');
// The standalone page gets its target from the server; the inline view gets it from the upload_media result.
let target = window.VIDOGRID_UPLOAD || null;
bridge.on('ui/notifications/tool-result', (p) => {{ const r = bridge.payload(p); if (r && r.upload_url) target = r; }});
drop.onclick = () => input.click();
drop.ondragover = (e) => {{ e.preventDefault(); drop.classList.add('over'); }};
drop.ondragleave = () => drop.classList.remove('over');
drop.ondrop = (e) => {{ e.preventDefault(); drop.classList.remove('over'); if (e.dataTransfer.files[0]) send(e.dataTransfer.files[0]); }};
input.onchange = () => input.files[0] && send(input.files[0]);
function send(file) {{
  if (!target) {{ state.textContent = 'This upload link is not ready yet. Ask for a new one.'; return; }}
  const form = new FormData(); form.append('file', file);
  const xhr = new XMLHttpRequest();
  state.innerHTML = '<progress max="100" value="0"></progress>';
  xhr.upload.onprogress = (e) => {{ if (e.lengthComputable) state.firstChild.value = Math.round(e.loaded * 100 / e.total); }};
  xhr.onload = () => {{
    let body = {{}}; try {{ body = JSON.parse(xhr.responseText); }} catch {{}}
    if (xhr.status === 200) {{
      state.textContent = 'Uploaded ' + file.name + '. You can go back to the chat.';
      drop.style.display = 'none';
      bridge.say('I uploaded ' + file.name + ' (upload_id ' + target.upload_id + '). Use it as the reference.');
    }} else {{ state.textContent = body.error_description || ('Upload failed (' + xhr.status + ').'); }}
  }};
  xhr.onerror = () => {{ state.textContent = 'Upload failed: network error.'; }};
  xhr.open('POST', target.upload_url); xhr.send(form);
}}
</script></body></html>"""


def standalone_upload_page(upload_id: str, upload_url: str) -> str:
    """The upload view as a normal web page, for clients that only show the link."""
    import json

    inject = f"<script>window.VIDOGRID_UPLOAD = {json.dumps({'upload_id': upload_id, 'upload_url': upload_url})};</script>"
    page = UPLOAD_HTML.replace("<body>", "<body>" + inject, 1)
    return page.replace("<head>", "<head><title>VidoGrid upload</title>", 1)
