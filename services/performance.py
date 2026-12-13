import time, threading, collections, sqlite3
from flask import request, g, jsonify
lock=threading.RLock()
metrics=collections.deque(maxlen=500)
cache={}
refreshing=set()
def cached(key, loader, ttl=30):
 with lock:
  old=cache.get(key)
  if old and time.monotonic()-old[0]<ttl:return old[1]
  if old:
   if key not in refreshing:
    refreshing.add(key)
    def refresh():
     try:
      value=loader()
      with lock:cache[key]=(time.monotonic(),value)
     except Exception:pass
     finally:
      with lock:refreshing.discard(key)
    threading.Thread(target=refresh,daemon=True).start()
   return old[1]
 value=loader()
 with lock:cache[key]=(time.monotonic(),value)
 return value
def invalidate():
 with lock:cache.clear()
def install(app,db):
 @app.before_request
 def start():g.started=time.perf_counter()
 @app.after_request
 def finish(response):
  ms=round((time.perf_counter()-g.started)*1000,1)
  response.headers['Server-Timing']=f'app;dur={ms}'
  with lock:metrics.append((request.url_rule.rule if request.url_rule else 'unknown',ms,response.status_code))
  if request.method=='POST':invalidate()
  return response
 @app.get('/performance.json')
 def diagnostic():
  with lock:rows=list(metrics)
  with db() as c:mode=c.execute('PRAGMA journal_mode').fetchone()[0]
  data={}
  for path,ms,status in rows:data.setdefault(path,[]).append(ms)
  response=jsonify(journal=mode,routes={k:dict(count=len(v),avg_ms=round(sum(v)/len(v),1),max_ms=max(v)) for k,v in data.items()},recent=rows)
  response.headers['Content-Disposition']='attachment; filename=ayla-performance.json'
  return response

def summary():
 with lock:rows=list(metrics)
 data={}
 for path,ms,status in rows:
  if not path.startswith('/static'):data.setdefault(path,[]).append(ms)
 return {k:dict(count=len(v),avg_ms=round(sum(v)/len(v),1),max_ms=max(v)) for k,v in data.items()}
