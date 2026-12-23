import base64, json, os, re, datetime as dt, urllib.request as u
from html.parser import HTMLParser
from urllib.parse import urljoin, quote

def safe(url): return quote(url, safe=":/?&=%#+,;@()!*$-._~")

JOB = r"recruit|vacanc|advertisement|advt|भर्ती|विज्ञापन"
SOON = r"calendar|कैलेंडर|कलेंडर"
CARD = r"admit|answer.?key|प्रवेश.?पत्र|उत्तर.?कुंजी"
RES = r"result|cut.?off|merit|परिणाम"

class Links(HTMLParser):
    def __init__(s): super().__init__(); s.out=[]; s.href=None; s.text=[]
    def handle_starttag(s,t,a):
        if t=="a": s.href=dict(a).get("href"); s.text=[]
    def handle_data(s,d):
        if s.href: s.text.append(d)
    def handle_endtag(s,t):
        if t=="a" and s.href:
            s.out.append((" ".join("".join(s.text).split()), s.href)); s.href=None

def fetch(url):
    r=u.Request(safe(url),headers={"User-Agent":"Mozilla/5.0"})
    return u.urlopen(r,timeout=30).read().decode("utf-8","ignore")

def notify(msg):
    topic=os.environ.get("NTFY_TOPIC")
    if topic:
        try: u.urlopen(u.Request("https://ntfy.sh/"+topic,data=msg.encode()),timeout=20)
        except Exception as e: print("notify failed",e)

ASK = """Read this Indian government notice. Reply in simple Hindi as JSON with keys:
last_date (YYYY-MM-DD, last date to apply), start_date, exam_date, qualification, age_limit, fee, posts,
salary, selection, documents, syllabus (short), procedure (short steps to apply),
summary (for an exam calendar: upcoming recruitments with dates). Use "" if the notice does not say. Never guess."""

def enrich(items):
    key=os.environ.get("GEMINI_API_KEY")
    if not key: return
    todo=[i for i in items if i["kind"] in ("job","soon") and "ai" not in i and i.get("tries",0)<3]
    for i in todo[:8]:
        try:
            raw=u.urlopen(u.Request(safe(i["url"]),headers={"User-Agent":"Mozilla/5.0"}),timeout=60).read()
            if raw[:4]==b"%PDF": part={"inline_data":{"mime_type":"application/pdf","data":base64.b64encode(raw).decode()}}
            else: part={"text":raw.decode("utf-8","ignore")[:60000]}
            body={"contents":[{"parts":[part,{"text":ASK}]}],"generationConfig":{"responseMimeType":"application/json"}}
            r=u.Request("https://generativelanguage.googleapis.com/v1beta/models/gemini-3.8-flash:generateContent",
                data=json.dumps(body).encode(),headers={"Content-Type":"application/json","x-goog-api-key":key})
            out=json.load(u.urlopen(r,timeout=120))
            i["ai"]=json.loads(out["candidates"][0]["content"]["parts"][0]["text"])
        except Exception as e:
            i["tries"]=i.get("tries",0)+1; print("ai failed",i["url"],e)

def run():
    data=json.load(open("data.json",encoding="utf-8"))
    before=json.dumps(data,sort_keys=True)
    seen={i["url"] for i in data["items"]}
    known={i["source"] for i in data["items"]}
    today=str(dt.date.today()); failed=[]; new=[]
    for s in json.load(open("sources.json")):
        try:
            p=Links(); p.feed(fetch(s["url"]))
        except Exception as e:
            print(s["name"],e); failed.append(s["name"]); continue
        found=0
        for title,href in p.out:
            url=urljoin(s["url"],href)
            kind="soon" if re.search(SOON,title,re.I) else "card" if re.search(CARD,title,re.I) else "result" if re.search(RES,title,re.I) else "job" if re.search(JOB,title,re.I) else None
            if not kind or len(title)<12 or not url.startswith("http"): continue
            found+=1
            if url in seen: continue
            seen.add(url)
            item=dict(title=title,url=url,source=s["name"],kind=kind,found=today)
            data["items"].insert(0,item)
            if s["name"] in known: new.append(item)
        if not found: failed.append(s["name"])
    data["items"]=data["items"][:400]; data["failed"]=failed
    enrich(data["items"])
    for i in data["items"]:
        try: left=(dt.date.fromisoformat(i["ai"]["last_date"])-dt.date.today()).days
        except Exception: continue
        if 0<=left<=3 and not i.get("reminded"):
            notify(f'Last date {i["ai"]["last_date"]}: {i["title"]}\n{i["url"]}'); i["reminded"]=True
    if json.dumps(data,sort_keys=True)!=before:
        data["updated"]=dt.datetime.now(dt.timezone.utc).isoformat()
        json.dump(data,open("data.json","w",encoding="utf-8"),ensure_ascii=False,indent=1)
    for i in new[:5]: notify(f'{i["source"]}: {i["title"]}\n{i["url"]}')

if __name__=="__main__": run()
