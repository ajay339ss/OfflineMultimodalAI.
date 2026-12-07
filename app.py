import base64, hashlib, html, json, re, sqlite3, uuid
from datetime import datetime
from io import BytesIO
from pathlib import Path

import requests
import streamlit as st

from rag_engine import extract_pdf_text, split_text, retrieve_relevant_chunks, answer_from_context

OLLAMA = "http://localhost:11434"
MODELS = {"Chat": "qwen2.5:3b", "Vision": "minicpm-v:8b", "Embeddings": "nomic-embed-text"}
DB_PATH = Path(__file__).resolve().with_name("chat_history.db")
AVATAR = {"user": "🧑‍💻", "assistant": "🤖"}

st.set_page_config(page_title="Offline Assistant", page_icon="🤖", layout="wide")


# ==================================================
# DATABASE: PERSISTENT CHAT HISTORY
# ==================================================

def db(sql, args=()):
    with sqlite3.connect(DB_PATH, timeout=10) as con:
        con.row_factory = sqlite3.Row
        return [dict(r) for r in con.execute(sql, args).fetchall()]

db("CREATE TABLE IF NOT EXISTS conversations (id TEXT PRIMARY KEY, title TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL)")
db("CREATE TABLE IF NOT EXISTS messages (id INTEGER PRIMARY KEY AUTOINCREMENT, conversation_id TEXT NOT NULL, role TEXT NOT NULL, content TEXT NOT NULL, created_at TEXT NOT NULL)")

def now():
    return datetime.now().isoformat(timespec="seconds")

def new_chat():
    cid = str(uuid.uuid4())
    db("INSERT INTO conversations (id, title, created_at, updated_at) VALUES (?,?,?,?)", (cid, "New chat", now(), now()))
    return cid

def save(cid, role, text):
    db("INSERT INTO messages (conversation_id, role, content, created_at) VALUES (?,?,?,?)", (cid, role, text, now()))
    title = " ".join(text.split())[:40]
    db("UPDATE conversations SET updated_at=?, title=CASE WHEN lower(title)='new chat' AND ?='user' THEN ? ELSE title END WHERE id=?",
       (now(), role, title, cid))

def open_chat(cid):
    st.session_state.active = st.session_state.loaded = cid
    st.session_state.messages = db("SELECT role, content FROM messages WHERE conversation_id=? ORDER BY id", (cid,))


# ==================================================
# OLLAMA
# ==================================================

@st.cache_data(ttl=10, show_spinner=False)
def installed_models():
    try:
        return [m["name"] for m in requests.get(f"{OLLAMA}/api/tags", timeout=1.5).json()["models"]]
    except Exception:
        return None

def stream_chat(messages):
    opts = {"num_predict": 512, "temperature": 0.3}
    with requests.post(f"{OLLAMA}/api/chat", stream=True, timeout=180,
                       json={"model": MODELS["Chat"], "messages": messages, "stream": True, "options": opts}) as r:
        r.raise_for_status()
        for line in r.iter_lines():
            if line:
                data = json.loads(line)
                yield data.get("message", {}).get("content", "")
                if data.get("done"):
                    break

def describe_image(img, question):
    prompt = question + "\n\nBe concise and factual. Describe only what is visible."
    msg = {"role": "user", "content": prompt, "images": [base64.b64encode(img).decode()]}
    r = requests.post(f"{OLLAMA}/api/chat", timeout=300, json={
        "model": MODELS["Vision"], "messages": [msg], "stream": False,
        "options": {"num_predict": 256, "temperature": 0.2}})
    r.raise_for_status()
    return r.json().get("message", {}).get("content", "")


# ==================================================
# SIDEBAR SCENE: CAT CHASING A BUTTERFLY (pure SVG + CSS, fully offline)
# ==================================================

SCENE_TEMPLATE = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 260 170">
<defs>
<linearGradient id="sky" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="@@sky1@@"/><stop offset="1" stop-color="@@sky2@@"/></linearGradient>
<linearGradient id="wing" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="@@w1@@"/><stop offset="1" stop-color="@@w2@@"/></linearGradient>
</defs>
<style>
.run-c{animation:runC 12s ease-in-out infinite}
.flip-c{transform-origin:28px 0;animation:flipC 12s ease-in-out infinite}
.jump-c{animation:jumpC 12s ease-in-out infinite}
.bob{animation:bob .5s ease-in-out infinite alternate}
.leg{transform-box:fill-box;transform-origin:50% 0;animation:step .5s ease-in-out infinite alternate}
.leg.b{animation-direction:alternate-reverse}
.tail{transform-box:fill-box;transform-origin:100% 100%;animation:sway 1.4s ease-in-out infinite alternate}
.run-b{animation:runB 12s ease-in-out -1.2s infinite}
.dip-b{animation:dipB 12s ease-in-out -1.2s infinite}
.flutter{animation:flut 1.8s ease-in-out infinite alternate}
.wings{transform-box:fill-box;transform-origin:50% 50%;animation:flap .28s ease-in-out infinite alternate}
@keyframes runC{0%{transform:translateX(0)}48%{transform:translateX(150px)}52%{transform:translateX(150px)}100%{transform:translateX(0)}}
@keyframes flipC{0%,46%{transform:scaleX(1)}52%,94%{transform:scaleX(-1)}100%{transform:scaleX(1)}}
@keyframes jumpC{0%,24%{transform:translateY(0)}30%{transform:translateY(-34px)}36%,74%{transform:translateY(0)}80%{transform:translateY(-34px)}86%,100%{transform:translateY(0)}}
@keyframes bob{from{transform:translateY(0)}to{transform:translateY(-1.6px)}}
@keyframes step{from{transform:rotate(-26deg)}to{transform:rotate(26deg)}}
@keyframes sway{from{transform:rotate(-10deg)}to{transform:rotate(12deg)}}
@keyframes runB{0%{transform:translateX(0)}48%{transform:translateX(190px)}52%{transform:translateX(190px)}100%{transform:translateX(0)}}
@keyframes dipB{0%,34%{transform:translateY(0)}40%{transform:translateY(30px)}47%{transform:translateY(-6px)}55%,84%{transform:translateY(0)}90%{transform:translateY(30px)}97%,100%{transform:translateY(0)}}
@keyframes flut{from{transform:translateY(-5px)}to{transform:translateY(6px)}}
@keyframes flap{from{transform:scaleX(1)}to{transform:scaleX(.28)}}
@media (prefers-reduced-motion:reduce){*{animation:none!important}}
</style>
<rect width="260" height="170" fill="url(#sky)"/>
@@orb@@
<rect y="132" width="260" height="38" fill="@@ground@@"/>
<path d="M14 132l3-9 3 9M24 132l2-6 2 6M92 132l3-8 3 8M101 132l2-6 2 6M158 132l3-9 3 9M240 132l2-7 3 7" stroke="@@grass@@" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" fill="none"/>
<g fill="@@flower@@"><circle cx="70" cy="150" r="2.6"/><circle cx="196" cy="153" r="2.6"/><circle cx="130" cy="158" r="2.2"/></g>

<g transform="translate(14 134)">
 <g class="run-c">
  <ellipse cx="28" cy="1" rx="27" ry="3" fill="@@shadow@@"/>
  <g class="flip-c"><g class="jump-c"><g class="bob">
   <rect class="leg a" x="16" y="-12" width="5" height="12" rx="2.5" fill="#D9822B"/>
   <rect class="leg b" x="44" y="-12" width="5" height="12" rx="2.5" fill="#D9822B"/>
   <path class="tail" d="M3 -18C-13 -22 -15 -42 -5 -47" fill="none" stroke="#F2A65A" stroke-width="6" stroke-linecap="round"/>
   <ellipse cx="26" cy="-18" rx="22" ry="12" fill="#F2A65A"/>
   <ellipse cx="28" cy="-12" rx="14" ry="5" fill="#FFE0B5"/>
   <path d="M17 -29l3 6M25 -30l3 6M33 -29l3 6" stroke="#D9822B" stroke-width="3" stroke-linecap="round"/>
   <rect class="leg b" x="8" y="-12" width="5" height="12" rx="2.5" fill="#F2A65A"/>
   <rect class="leg a" x="38" y="-12" width="5" height="12" rx="2.5" fill="#F2A65A"/>
   <polygon points="44,-33 45,-48 53,-36" fill="#F2A65A"/><polygon points="53,-36 61,-47 62,-31" fill="#F2A65A"/>
   <polygon points="46,-35 46.5,-44 51,-37" fill="#F58BA5"/><polygon points="55,-37 59,-43 60,-34" fill="#F58BA5"/>
   <circle cx="52" cy="-27" r="11" fill="#F2A65A"/>
   <path d="M49 -37l1 4M52 -38l0 4M55 -37l-1 4" stroke="#D9822B" stroke-width="1.8" stroke-linecap="round"/>
   <circle cx="48.5" cy="-28" r="2.1" fill="#2B2B33"/><circle cx="56.5" cy="-28" r="2.1" fill="#2B2B33"/>
   <circle cx="49.1" cy="-28.7" r=".7" fill="#fff"/><circle cx="57.1" cy="-28.7" r=".7" fill="#fff"/>
   <ellipse cx="53" cy="-24" rx="2" ry="1.4" fill="#F58BA5"/>
   <path d="M53 -22.6q-2 2.4 -4.6 1.2M53 -22.6q2 2.4 4.6 1.2" stroke="#2B2B33" stroke-width="1" fill="none" stroke-linecap="round"/>
   <path d="M60 -25l9 -3M60 -23l9 1M46 -25l-9 -3M46 -23l-9 1" stroke="@@whisker@@" stroke-width=".8" stroke-linecap="round"/>
  </g></g></g>
 </g>
</g>

<g transform="translate(30 48)">
 <g class="run-b"><g class="dip-b"><g class="flutter"><g transform="rotate(-12)">
  <g class="wings">
   <ellipse cx="-7" cy="-4" rx="7" ry="9" transform="rotate(-25 -7 -4)" fill="url(#wing)"/>
   <ellipse cx="7" cy="-4" rx="7" ry="9" transform="rotate(25 7 -4)" fill="url(#wing)"/>
   <ellipse cx="-5" cy="6" rx="5" ry="6" transform="rotate(20 -5 6)" fill="url(#wing)" opacity=".9"/>
   <ellipse cx="5" cy="6" rx="5" ry="6" transform="rotate(-20 5 6)" fill="url(#wing)" opacity=".9"/>
  </g>
  <ellipse cx="0" cy="0" rx="1.7" ry="8" fill="@@body@@"/>
  <path d="M0 -7q-2 -5 -5 -6M0 -7q2 -5 5 -6" stroke="@@body@@" stroke-width=".9" fill="none" stroke-linecap="round"/>
 </g></g></g></g>
</g>
</svg>"""

SCENES = {
    "dark": dict(sky1="#142230", sky2="#1B3A44", ground="#1F3B30", grass="#3A7358", flower="#FF9BC2",
                 shadow="rgba(0,0,0,.35)", whisker="#F6E7D0", w1="#FF9BC2", w2="#9B8CFF", body="#F3E9FF",
                 orb='<circle cx="236" cy="24" r="9" fill="#F3EBC8"/><circle cx="240" cy="21" r="8" fill="#142230"/>'
                      '<g fill="#F3EBC8"><circle cx="40" cy="20" r="1.1"/><circle cx="110" cy="14" r="1"/>'
                      '<circle cx="170" cy="26" r="1.2"/><circle cx="75" cy="38" r=".9"/></g>'),
    "light": dict(sky1="#BFE3F6", sky2="#EAF7FB", ground="#A6D9A0", grass="#5DB070", flower="#FF6FA5",
                  shadow="rgba(20,40,60,.22)", whisker="#7A5A3A", w1="#FF6FA5", w2="#7B61FF", body="#3A2A4A",
                  orb='<circle cx="236" cy="24" r="16" fill="#FFE9A0" opacity=".55"/><circle cx="236" cy="24" r="9" fill="#FFC83D"/>'),
}

def scene_html(theme):
    svg = SCENE_TEMPLATE
    for k, v in SCENES[theme].items():
        svg = svg.replace(f"@@{k}@@", v)
    b64 = base64.b64encode(svg.encode()).decode()
    return f'<div class="scene" aria-hidden="true"><img alt="" src="data:image/svg+xml;base64,{b64}"></div>'



# ==================================================
# THEME (dark / light) AND STYLE
# ==================================================

THEMES = {
    "dark": dict(bg="#0C0E11", surface="#14171C", surface2="#1A1E25", border="#262B33", hover="#212731",
                 ink="#E6E9ED", muted="#8B94A1", accent_text="#5ED6C0", user_bg="#15303A",
                 warn="#FF8A6B", warn_bg="#2B1A16", glow="rgba(43,181,156,.13)", shadow="rgba(0,0,0,.45)",
                 tog_bg="linear-gradient(135deg,#FFD76A,#F5A524)", tog_fg="#1B1300",
                 tog_border="#FFE7A3", tog_shadow="rgba(245,165,36,.35)", brand_end="#8DB4FF", code_bg="#0B0E13", code_ink="#D9E6F5"),
    "light": dict(bg="#F4F6F8", surface="#FFFFFF", surface2="#F0F3F6", border="#DCE3E8", hover="#E6EBEF",
                  ink="#121D26", muted="#5E6E7B", accent_text="#0A7466", user_bg="#DFF1ED",
                  warn="#B4441F", warn_bg="#FBE7DF", glow="rgba(42,98,214,.08)", shadow="rgba(20,40,60,.12)",
                  tog_bg="linear-gradient(135deg,#2A3D63,#111B30)", tog_fg="#FFFFFF",
                  tog_border="#3C4E75", tog_shadow="rgba(17,27,48,.35)", brand_end="#2A62D6", code_bg="#EEF2F5", code_ink="#16222E"),
}
theme = st.session_state.setdefault("theme", "dark")
ROOT = (f":root{{color-scheme:{theme};--grad:linear-gradient(135deg,#0B8F7C,#2A62D6);"
        + ";".join(f"--{k.replace('_', '-')}:{v}" for k, v in THEMES[theme].items()) + "}")

CSS = """
.stApp{background:radial-gradient(900px 480px at 12% -8%,var(--glow),transparent 70%),var(--bg)!important}
.stApp *{color:var(--ink)!important}
[data-testid=stHeader]{background:transparent!important}
[data-testid=stToolbar],[data-testid=stAppDeployButton],footer{display:none!important}
[data-testid=stSidebar],[data-testid=stSidebar]>div:first-child{background:var(--surface)!important}
[data-testid=stSidebar]{border-right:1px solid var(--border)}
[data-testid=stBottom]>div{background:linear-gradient(to top,var(--bg) 65%,transparent)!important}
.block-container{max-width:860px;padding:1.6rem 1.2rem 7rem}
::-webkit-scrollbar{width:8px}
::-webkit-scrollbar-thumb{background:var(--border);border-radius:8px}

/* Sidebar */
.brand{display:flex;align-items:center;gap:.7rem;margin:.2rem 0 1.1rem}
.logo{display:inline-flex;align-items:center;justify-content:center;flex:none;width:42px;height:42px;font-size:1.35rem;border-radius:13px;background:var(--grad);box-shadow:0 0 0 3px var(--glow),0 6px 18px rgba(11,143,124,.4)}
.brand-name{font-weight:800;font-size:1.22rem;letter-spacing:-.01em;line-height:1.15;background:linear-gradient(90deg,var(--accent-text),var(--brand-end));-webkit-background-clip:text;background-clip:text}
.stApp .brand-name{-webkit-text-fill-color:transparent!important;color:transparent!important}
.brand-tag{display:flex;align-items:center;gap:.4rem;margin-top:.2rem;font-size:.72rem}
.stApp .brand-tag{color:var(--muted)!important}
.brand-tag i{width:7px;height:7px;border-radius:50%;background:var(--accent-text);box-shadow:0 0 0 3px var(--glow)}

/* New chat button */
[data-testid=stSidebar] :is(button[kind=primary],button[data-testid=stBaseButton-primary]){position:relative;overflow:hidden;min-height:2.9rem;border-radius:13px!important;box-shadow:0 8px 22px rgba(42,98,214,.32);transition:transform .15s,box-shadow .15s,filter .15s}
[data-testid=stSidebar] :is(button[kind=primary],button[data-testid=stBaseButton-primary]) *{font-weight:700!important;font-size:.98rem;letter-spacing:.01em}
[data-testid=stSidebar] :is(button[kind=primary],button[data-testid=stBaseButton-primary])::after{content:"";position:absolute;top:0;left:-60%;width:35%;height:100%;background:linear-gradient(100deg,transparent,rgba(255,255,255,.35),transparent);transform:skewX(-20deg);transition:left .6s}
[data-testid=stSidebar] :is(button[kind=primary],button[data-testid=stBaseButton-primary]):hover{transform:translateY(-1px);box-shadow:0 12px 28px rgba(42,98,214,.45)}
[data-testid=stSidebar] :is(button[kind=primary],button[data-testid=stBaseButton-primary]):hover::after{left:130%}
[data-testid=stSidebar] :is(button[kind=primary],button[data-testid=stBaseButton-primary]):active{transform:translateY(0)}
.label{font-size:.78rem;font-weight:600;margin:1.2rem 0 .4rem;letter-spacing:.02em}
.sep{height:1px;background:var(--border);margin:1.1rem 0 0}
.stApp .label,.stApp [data-testid=stCaptionContainer] *{color:var(--muted)!important}
.stApp .active{background:var(--hover);border-left:3px solid var(--accent-text);border-radius:8px;padding:.45rem .7rem;font-weight:600;font-size:.92rem;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
[data-testid=stSidebar] button[kind=secondary],[data-testid=stSidebar] button[data-testid=stBaseButton-secondary]{background:transparent!important;border-color:transparent!important;justify-content:flex-start!important}
[data-testid=stSidebar] button[kind=secondary]:hover,[data-testid=stSidebar] button[data-testid=stBaseButton-secondary]:hover{background:var(--hover)!important}
[data-testid=stSidebar] button[kind=secondary] div,[data-testid=stSidebar] button[data-testid=stBaseButton-secondary] div{justify-content:flex-start!important;width:100%}
[data-testid=stSidebar] button[kind=secondary] p,[data-testid=stSidebar] button[data-testid=stBaseButton-secondary] p{text-align:left;width:100%;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;font-size:.92rem}

/* Sidebar scene (cat and butterfly) */
.scene{margin:1.3rem 0 .4rem;border:1px solid var(--border);border-radius:16px;overflow:hidden;line-height:0;background:var(--surface2);box-shadow:0 6px 20px var(--shadow);pointer-events:none;user-select:none}
.scene img{display:block;width:100%;height:auto;max-width:100%}

/* Document card */
.doc{display:flex;align-items:center;gap:.7rem;background:var(--surface2);border:1px solid var(--border);border-radius:12px;padding:.65rem .8rem;margin:.5rem 0}
.doc-ico{font-size:1.4rem}
.doc-name{font-weight:600;font-size:.9rem;word-break:break-all}
.stApp .doc-meta{color:var(--muted)!important;font-size:.78rem}

/* Top bar */
div[data-testid=stHorizontalBlock]:has(.nav-anchor){align-items:center}
.nav-title{font-size:1.35rem;font-weight:700;letter-spacing:-.01em;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.chips{display:flex;flex-wrap:wrap;gap:.35rem;margin:.35rem 0 .9rem}
.chip{display:inline-flex;align-items:center;gap:.4rem;background:var(--surface);border:1px solid var(--border);border-radius:999px;padding:.12rem .65rem;font-size:.76rem}
.chip i{width:7px;height:7px;border-radius:50%;background:var(--accent-text)}
.stApp .chip.off{background:var(--warn-bg);border-color:transparent;color:var(--warn)!important}
.chip.off i{background:var(--warn)}
.stApp .chip.src{background:var(--user-bg);border-color:transparent;color:var(--accent-text)!important}

/* Buttons */
.stButton>button{border-radius:10px;border:1px solid var(--border);background:var(--surface2)!important;transition:border-color .15s,background .15s,filter .15s}
.stButton>button:hover{border-color:var(--accent-text)}
.stApp button[kind=primary],.stApp button[data-testid=stBaseButton-primary]{background:var(--grad)!important;border-color:transparent}
.stApp button[kind=primary]:hover,.stApp button[data-testid=stBaseButton-primary]:hover{filter:brightness(1.1)}
.stApp button[kind=primary] *,.stApp button[data-testid=stBaseButton-primary] *{color:#fff!important}

/* Theme toggle: amber pill in dark mode, navy pill in light mode (always high contrast) */
.stApp :is(.st-key-theme_toggle,
           [data-testid=stHorizontalBlock]:has(.nav-anchor)>[data-testid=stColumn]:last-child,
           [data-testid=stHorizontalBlock]:has(.nav-anchor)>[data-testid=column]:last-child) button{
  background:var(--tog-bg)!important;border:1px solid var(--tog-border)!important;border-radius:999px!important;
  padding:.45rem 1.1rem!important;min-height:2.5rem;opacity:1!important;white-space:nowrap;
  box-shadow:0 4px 14px var(--tog-shadow);transition:transform .15s,box-shadow .15s,filter .15s}
.stApp :is(.st-key-theme_toggle,
           [data-testid=stHorizontalBlock]:has(.nav-anchor)>[data-testid=stColumn]:last-child,
           [data-testid=stHorizontalBlock]:has(.nav-anchor)>[data-testid=column]:last-child) button:hover{
  transform:translateY(-1px);filter:brightness(1.07);box-shadow:0 8px 22px var(--tog-shadow);border-color:var(--tog-border)!important}
.stApp :is(.st-key-theme_toggle,
           [data-testid=stHorizontalBlock]:has(.nav-anchor)>[data-testid=stColumn]:last-child,
           [data-testid=stHorizontalBlock]:has(.nav-anchor)>[data-testid=column]:last-child) button:active{transform:translateY(0);filter:brightness(.97)}
.stApp :is(.st-key-theme_toggle,
           [data-testid=stHorizontalBlock]:has(.nav-anchor)>[data-testid=stColumn]:last-child,
           [data-testid=stHorizontalBlock]:has(.nav-anchor)>[data-testid=column]:last-child) button:focus-visible{outline:2px solid var(--accent-text);outline-offset:2px}
.stApp :is(.st-key-theme_toggle,
           [data-testid=stHorizontalBlock]:has(.nav-anchor)>[data-testid=stColumn]:last-child,
           [data-testid=stHorizontalBlock]:has(.nav-anchor)>[data-testid=column]:last-child) button,
.stApp :is(.st-key-theme_toggle,
           [data-testid=stHorizontalBlock]:has(.nav-anchor)>[data-testid=stColumn]:last-child,
           [data-testid=stHorizontalBlock]:has(.nav-anchor)>[data-testid=column]:last-child) button *{
  color:var(--tog-fg)!important;font-weight:700!important;font-size:.88rem;letter-spacing:.01em;white-space:nowrap}

/* Inputs and uploaders */
input,textarea{background:var(--surface2)!important;border-radius:12px;caret-color:var(--accent-text)}
textarea::placeholder{color:var(--muted)!important;opacity:1}
[data-testid=stFileUploaderDropzone]{background:var(--surface2)!important;border:1.5px dashed var(--border);border-radius:14px;transition:border-color .15s}
[data-testid=stFileUploaderDropzone]:hover{border-color:var(--accent-text)}
/* Highlighted upload areas */
.stApp .label.hl{display:flex;align-items:center;gap:.45rem;color:var(--accent-text)!important;font-weight:700}
.label.hl::before{content:"";width:4px;height:14px;border-radius:4px;background:var(--grad)}
[data-testid=stFileUploaderDropzone]{border-color:var(--accent-text)!important;background:linear-gradient(135deg,var(--user-bg),var(--surface2))!important;box-shadow:0 0 0 3px var(--glow),0 4px 14px var(--shadow)}
[data-testid=stFileUploaderDropzone]:hover{box-shadow:0 0 0 4px var(--glow),0 6px 18px var(--shadow)}
.stApp [data-testid=stFileUploaderDropzone] button{border-color:var(--accent-text)!important;font-weight:600}
.stApp [data-testid=stFileUploaderDropzone] *{color:var(--muted)!important}
.stApp [data-testid=stFileUploaderDropzone] button{background:var(--surface)!important;border:1px solid var(--border)}
.stApp [data-testid=stFileUploaderDropzone] button *{color:var(--ink)!important}
[data-testid=stAlert]{background:var(--surface2)!important;border:1px solid var(--border);border-radius:12px}
[data-testid=stAlert]>div{background:transparent!important}
[data-testid=stImage] img{border-radius:12px;border:1px solid var(--border)}

/* Code blocks and inline code (readable in both themes) */
.stApp pre,.stApp [data-testid=stCode]{background:var(--code-bg)!important;border:1px solid var(--border);border-radius:12px}
.stApp [data-testid=stCode] *,.stApp pre *{background:transparent!important}
.stApp code,.stApp pre *,.stApp [data-testid=stCode] *{color:var(--code-ink)!important;font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace}
.stApp :not(pre)>code{background:var(--code-bg)!important;border:1px solid var(--border);border-radius:6px;padding:.1rem .4rem;font-size:.88em}
.stApp pre code,.stApp [data-testid=stCode] code{background:transparent!important;border:0!important;padding:0!important}

/* Chat */
[data-testid=stChatInput]{border:1px solid var(--border);border-radius:16px;box-shadow:0 6px 28px var(--shadow)}
[data-testid=stChatInput],[data-testid=stChatInput]>div{background:var(--surface)!important}
[data-testid=stChatInput]:focus-within{border-color:var(--accent-text)}
[data-testid=stChatInputSubmitButton]{background:var(--grad)!important;border-radius:10px}
[data-testid=stChatInputSubmitButton] *{color:#fff!important}
[data-testid=stChatMessage]{background:var(--surface);border:1px solid var(--border);border-radius:16px;padding:1rem 1.1rem;margin-bottom:.8rem;width:fit-content;max-width:100%}
[data-testid=stChatMessage]:has([data-testid=stChatMessageAvatarUser]){background:var(--user-bg);border-color:transparent;margin-left:auto;max-width:82%}
.empty{text-align:center;padding:4.5rem 0 1rem}
.empty h2{font-size:1.9rem;font-weight:700;letter-spacing:-.02em;margin:0 0 .4rem;padding:0}
.stApp .empty p{color:var(--muted)!important}

@media (max-width:768px){
  .block-container{padding:1rem .7rem 7rem}
  .nav-title{font-size:1.1rem}
  [data-testid=stChatMessage]:has([data-testid=stChatMessageAvatarUser]){max-width:95%}
  .empty{padding-top:2.5rem}
}
@media (prefers-reduced-motion:reduce){*{transition:none!important;animation:none!important}}
"""
st.markdown(f"<style>{ROOT}{CSS}</style>", unsafe_allow_html=True)


# ==================================================
# SESSION STATE
# ==================================================

for key, default in {"chunks": [], "pdf_hash": None, "pdf_name": None, "pdf_pages": 0,
                     "mode": "Chat", "use_pdf": True}.items():
    st.session_state.setdefault(key, default)

# Chats that never received a message are removed (except the open one).
db("DELETE FROM conversations WHERE id NOT IN (SELECT conversation_id FROM messages) AND id != ?",
   (st.session_state.get("active") or "",))
chats = db("SELECT id, title FROM conversations ORDER BY updated_at DESC")
if not chats:
    new_chat()
    chats = db("SELECT id, title FROM conversations ORDER BY updated_at DESC")
if st.session_state.get("active") not in [c["id"] for c in chats]:
    st.session_state.active = chats[0]["id"]
if st.session_state.get("loaded") != st.session_state.active:
    open_chat(st.session_state.active)


# ==================================================
# SIDEBAR
# ==================================================

with st.sidebar:
    st.markdown('<div class="brand"><span class="logo">🤖</span><div><div class="brand-name">Offline Assistant</div>'
                '<div class="brand-tag"><i></i>Private &middot; runs on this computer</div></div></div>', unsafe_allow_html=True)

    if st.button("＋  New chat", type="primary", use_container_width=True):
        if st.session_state.messages:  # don't pile up blank chats
            open_chat(new_chat())
        st.rerun()

    # ---- Conversations ----
    st.markdown('<div class="label">Conversations</div>', unsafe_allow_html=True)
    for c in chats[:8]:
        if c["id"] == st.session_state.active:
            row, delete = st.columns([5, 1])
            row.markdown(f'<div class="active">{html.escape(c["title"])}</div>', unsafe_allow_html=True)
            if delete.button("✕", key="delete", help="Delete this chat"):
                db("DELETE FROM messages WHERE conversation_id=?", (c["id"],))
                db("DELETE FROM conversations WHERE id=?", (c["id"],))
                st.session_state.pop("active")
                st.rerun()
        elif st.button(c["title"], key=c["id"], use_container_width=True):
            open_chat(c["id"])
            st.rerun()
    st.caption("Saved on this computer.")
    st.markdown('<div class="sep"></div>', unsafe_allow_html=True)

    # ---- Document assistant ----
    st.markdown('<div class="label hl">Document</div>', unsafe_allow_html=True)
    pdf = st.file_uploader("PDF", type=["pdf"], label_visibility="collapsed", help="Drop a PDF here")
    if pdf:
        data = pdf.getvalue()
        digest = hashlib.sha256(data).hexdigest()
        if digest != st.session_state.pdf_hash:
            with st.spinner("Reading your PDF..."):
                try:
                    pages = extract_pdf_text(BytesIO(data))
                    st.session_state.chunks = [f"[Page {p['page']}]\n{c}" for p in pages for c in split_text(p["text"])]
                    st.session_state.pdf_hash = digest
                    st.session_state.pdf_name = pdf.name
                    st.session_state.pdf_pages = len(pages)
                except Exception as e:
                    st.session_state.chunks, st.session_state.pdf_hash = [], None
                    st.error(f"Could not read this PDF: {e}")
        if st.session_state.chunks:
            st.markdown(
                f'<div class="doc"><div class="doc-ico">📄</div><div><div class="doc-name">{html.escape(st.session_state.pdf_name)}</div>'
                f'<div class="doc-meta">{st.session_state.pdf_pages} pages, {len(st.session_state.chunks)} passages</div></div></div>',
                unsafe_allow_html=True)
            if st.button("Answering from PDF: on" if st.session_state.use_pdf else "Answering from PDF: off",
                         key="use_pdf_btn", use_container_width=True):
                st.session_state.use_pdf = not st.session_state.use_pdf
                st.rerun()
        else:
            st.warning("No selectable text found. This PDF may need OCR.")
    elif st.session_state.pdf_hash:  # file was removed from the uploader
        st.session_state.chunks, st.session_state.pdf_hash = [], None
    use_pdf = st.session_state.use_pdf and bool(st.session_state.chunks)
    st.markdown('<div class="sep"></div>', unsafe_allow_html=True)

    # ---- Image assistant ----
    st.markdown('<div class="label hl">Image</div>', unsafe_allow_html=True)
    image = st.file_uploader("Image", type=["png", "jpg", "jpeg", "webp"], label_visibility="collapsed")

    # ---- Cat chasing a butterfly (fills the blank space below the uploader) ----
    st.markdown(scene_html(theme), unsafe_allow_html=True)


# ==================================================
# TOP BAR
# ==================================================

chip = lambda text, ok=True: f'<span class="chip{"" if ok else " off"}"><i></i>{text}</span>'
have = installed_models()
if have is None:
    chips = chip("Ollama is not running", False)
else:
    chips = chip("Ollama running") + "".join(
        chip(f"{k}: {m}" + ("" if ok else " missing"), ok)
        for k, m in MODELS.items() for ok in [m in have or f"{m}:latest" in have])

title = next((c["title"] for c in chats if c["id"] == st.session_state.active), "New chat")
nav, b_chat, b_image, b_theme = st.columns([4, 1.1, 1.1, 2.2])
nav.markdown(f'<div class="nav-anchor nav-title">{html.escape(title)}</div><div class="chips">{chips}</div>', unsafe_allow_html=True)

for col, name in ((b_chat, "Chat"), (b_image, "Image")):
    if col.button(name, key=f"mode_{name}", use_container_width=True,
                  type="primary" if st.session_state.mode == name else "secondary"):
        st.session_state.mode = name
        st.rerun()

if b_theme.button("☀  Light Mode" if theme == "dark" else "☾  Dark Mode", key="theme_toggle", use_container_width=True,
                  help="Switch between dark and light mode"):
    st.session_state.theme = "light" if theme == "dark" else "dark"
    st.rerun()


# ==================================================
# IMAGE MODE
# ==================================================

def image_mode():
    if not image:
        st.markdown('<div class="empty"><h2>Add an image</h2>'
                    '<p>Upload a photo, diagram or screenshot in the sidebar, then ask about it.</p></div>',
                    unsafe_allow_html=True)
        return
    left, right = st.columns([1, 1.2], gap="large")
    left.image(image.getvalue(), use_container_width=True)
    question = right.text_area("What do you want to know?", "Describe this image and explain its important details.", height=100)
    if right.button("Analyze image", type="primary"):
        try:
            with st.spinner("Analyzing on this computer..."):
                answer = describe_image(image.getvalue(), question)
            right.markdown(answer or "The model returned no answer. Try rephrasing.")
        except Exception as e:
            right.error(f"Image analysis failed: {e}")


# ==================================================
# CHAT MODE
# ==================================================

def chat_mode():
    messages = st.session_state.messages
    empty = st.empty()
    if not messages:
        sub = (f"Answering from {html.escape(st.session_state.pdf_name)}. Ask about your document." if use_pdf
               else "Ask anything. Everything stays on this computer.")
        empty.markdown(f'<div class="empty"><h2>How can I help today?</h2><p>{sub}</p></div>', unsafe_allow_html=True)

    for m in messages:
        with st.chat_message(m["role"], avatar=AVATAR[m["role"]]):
            st.markdown(m["content"])

    prompt = st.chat_input("Ask about your document..." if use_pdf else "Message your assistant...")
    if not prompt:
        return
    empty.empty()

    cid = st.session_state.active
    save(cid, "user", prompt)
    messages.append({"role": "user", "content": prompt})
    with st.chat_message("user", avatar=AVATAR["user"]):
        st.markdown(prompt)

    with st.chat_message("assistant", avatar=AVATAR["assistant"]):
        try:
            if use_pdf:
                with st.spinner("Searching the document..."):
                    found = retrieve_relevant_chunks(prompt, st.session_state.chunks, top_k=3)
                    answer = answer_from_context(prompt, "\n\n".join(found)) if found else "I could not find relevant passages in the PDF."
                st.markdown(answer)
                pages = sorted({int(p) for c in found for p in re.findall(r"^\[Page (\d+)\]", c, re.M)})
                if pages:
                    st.markdown('<div class="chips">' + "".join(f'<span class="chip src">Page {p}</span>' for p in pages) + "</div>",
                                unsafe_allow_html=True)
            else:
                answer = st.write_stream(stream_chat(messages))
        except Exception as e:
            st.error(f"Could not get an answer. Is Ollama running? ({e})")
            return

    if answer.strip():
        save(cid, "assistant", answer)
        messages.append({"role": "assistant", "content": answer})

(image_mode if st.session_state.mode == "Image" else chat_mode)()
