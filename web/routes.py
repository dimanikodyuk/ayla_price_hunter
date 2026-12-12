from flask import render_template,request,abort,redirect
import time,threading
from services import scanner
def register(app,db,lock,language):
 nav=[('/','Огляд'),('/catalog','Каталог'),('/findings','Знахідки'),('/stores','Магазини'),('/sales','Акції'),('/market','Ринкові орієнтири'),('/parser','Діагностика'),('/events','Журнал'),('/settings','Налаштування')]
 def page(body,active,**kw):return render_template(body,nav=nav,active=active,**kw)
 @app.get('/')
 def overview():
  with db() as c:
   metrics=[('Нові пропозиції',c.execute('SELECT count(*) FROM offers20').fetchone()[0]),('Чиста історія',c.execute('SELECT count(*) FROM history20').fetchone()[0]),('Архів спостережень',c.execute('SELECT count(*) FROM prices').fetchone()[0]),('Перевірені URL',c.execute('SELECT count(*) FROM url_queue WHERE checked>0').fetchone()[0])]
  return page('empty_history.html','/',metrics=metrics,busy=lock.locked())
 @app.post('/scan')
 def scan():
  from flask import redirect
  threading.Thread(target=scanner.scan,daemon=True).start();return redirect('/')
 @app.get('/catalog')
 def catalog():
  q=request.args.get('q',''); store=request.args.get('store',''); order={'low':'o.price ASC','high':'o.price DESC'}.get(request.args.get('sort'),'o.ts DESC')
  with db() as c:
   rows=c.execute('SELECT o.*,s.name store FROM offers20 o JOIN sources s ON s.id=o.source WHERE o.name LIKE ? AND (?=\'\' OR s.name=?) AND NOT EXISTS(SELECT 1 FROM hidden_products h WHERE h.source=o.source AND h.sku=o.sku) ORDER BY '+order+' LIMIT 500',('%'+q+'%',store,store)).fetchall(); stores=c.execute('SELECT DISTINCT s.name FROM offers20 o JOIN sources s ON s.id=o.source ORDER BY s.name').fetchall()
  return page('empty_history.html','/catalog',rows=rows,stores=stores,q=q,store=store)
 @app.get('/offer/<int:oid>')
 def offer(oid):
  with db() as c:
   r=c.execute('SELECT o.*,s.name store FROM offers20 o JOIN sources s ON s.id=o.source WHERE o.id=?',(oid,)).fetchone()
   if not r:abort(404)
   hist=c.execute('SELECT * FROM (SELECT * FROM history20 WHERE offer=? ORDER BY ts DESC LIMIT 200) ORDER BY ts',(oid,)).fetchall()
  if not hist: return page('empty_history.html',"/catalog")
  lo=min(x['price'] for x in hist);hi=max(x['price'] for x in hist); t0=hist[0]['ts'];t1=hist[-1]['ts']; pts=' '.join(f'{65+520*(x["ts"]-t0)/max(1,t1-t0):.1f},{185-140*(x["price"]-lo)/max(1,hi-lo):.1f}' for x in hist)
  return page('empty_history.html','/catalog',r=r,hist=hist,lo=lo,hi=hi,t0=t0,t1=t1,pts=pts)
 @app.get('/findings')
 def findings():
  with db() as c:rows=c.execute('SELECT s.*,o.name,o.url FROM signals20 s JOIN offers20 o ON o.id=s.offer WHERE s.ts>? ORDER BY s.ts DESC',(int(time.time())-86400,)).fetchall()
  return page('register.html','/findings',rows=rows)

 @app.get("/stores")
 def stores_page():
  with db() as c: return page('empty_history.html',"/stores",registry=c.execute("SELECT * FROM source_registry ORDER BY available DESC, url").fetchall(),auto=c.execute('SELECT * FROM auto_sources').fetchall(), candidates=c.execute('SELECT c.*,t.result FROM candidates c LEFT JOIN source_trials t ON t.url=c.url ORDER BY c.found').fetchall(), sources=c.execute('SELECT * FROM sources WHERE url NOT IN (SELECT url FROM auto_sources)').fetchall())

 @app.get("/sales")
 def sales_page():
  with db() as c: return page('empty_history.html',"/sales",flash_rows=c.execute('SELECT * FROM flash_state').fetchall())

 @app.get("/events")
 def events_page():
  with db() as c: return page('empty_history.html',"/events",events=c.execute('SELECT * FROM events ORDER BY ts DESC LIMIT 200').fetchall())

 @app.get("/settings")
 def settings_page():
  with db() as c: return page('empty_history.html',"/settings",cfg=c.execute('SELECT * FROM pro_settings').fetchone())

 @app.get('/market')
 def market_dashboard():
  with db() as c:
   rows=c.execute('SELECT * FROM market18_refs ORDER BY ts DESC LIMIT 200').fetchall()
   count=c.execute('SELECT count(*) FROM market18_refs WHERE ts>?',(int(time.time())-86400,)).fetchone()[0]
   c.execute('CREATE TABLE IF NOT EXISTS market_hints(offer INTEGER PRIMARY KEY,reference REAL,ts INTEGER)')
   matched=c.execute('SELECT h.*,o.name,o.price FROM market_hints h JOIN offers20 o ON o.id=h.offer WHERE h.ts>? ORDER BY h.ts DESC',(int(time.time())-86400,)).fetchall()
  return page('empty_history.html',"/market",rows=rows,count=count,matched=matched)

 @app.get('/parser')
 def parser_dashboard():
  with db() as c:
   stats=c.execute('SELECT * FROM parser_stats ORDER BY base,n DESC').fetchall()
   rows=c.execute('SELECT * FROM parser_observations ORDER BY ts DESC LIMIT 200').fetchall()
  return page('empty_history.html',"/parser",stats=stats,rows=rows)

 @app.post('/source')
 def source():
  url=request.form['url'].strip(); name=request.form['name'].strip()
  if url.startswith('https://') and name:
   with db() as c: c.execute('INSERT OR IGNORE INTO sources(name,url) VALUES(?,?)',(name,url))
  return redirect('/stores')

 @app.post('/auto')
 def add_auto():
  from parsers.discovery import safe
  try:
   url=safe(request.form['url'].strip().rstrip('/'))
   with db() as c:c.execute('INSERT OR IGNORE INTO auto_sources(url) VALUES(?)',(url,))
  except Exception:return 'Недозволена або недоступна адреса',400
  return redirect('/stores')

 @app.post('/toggle')
 def toggle():
  with db() as c: c.execute('UPDATE auto_sources SET enabled=1-enabled WHERE url=?',(request.form['url'],))
  return redirect('/stores')

 @app.post('/remove_feed')
 def remove_feed():
  with db() as c: c.execute("UPDATE sources SET status='Вимкнено' WHERE id=?",(request.form['id'],))
  return redirect('/stores')

 @app.post('/preferences')
 def preferences():
  try: minimum=max(0,float(request.form['minimum']))
  except ValueError:return 'Некоректна ціна',400
  category=request.form.get('category','all')
  if category not in ('all','phones','pc','power','home','gaming','other'):return 'Некоректна категорія',400
  with db() as c:c.execute('UPDATE pro_settings SET minimum=?,digital=?,category=?',(minimum,int('digital' in request.form),category))
  return redirect('/settings')

 @app.post('/hide')
 def hide():
  with db() as c:c.execute('INSERT OR IGNORE INTO hidden_products VALUES(?,?)',(request.form['source'],request.form['sku']))
  return redirect('/catalog')
