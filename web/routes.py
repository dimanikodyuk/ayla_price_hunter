from flask import render_template,request,abort,redirect
import time,threading,statistics,math
from services.performance import cached, summary
from services.resource_monitor import snapshot
from services import scanner, historical
def register(app,db,lock,language):
 nav=[('/','Огляд'),('/catalog','Каталог'),('/compare','Порівняння'),('/monitor','Моніторинг товарів'),('/resources','Ресурси'),('/notifications','Сповіщення'),('/findings','Знахідки'),('/stores','Магазини'),('/queue-quality','Якість джерел'),('/sales','Акції'),('/market','Ринкові орієнтири'),('/parser','Діагностика'),('/events','Журнал'),('/settings','Налаштування')]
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
  pn=max(1,request.args.get('page',1,type=int)); q=request.args.get('q',''); store=request.args.get('store',''); order={'low':'o.price ASC','high':'o.price DESC'}.get(request.args.get('sort'),'o.ts DESC')
  with db() as c:
   rows=c.execute('SELECT o.*,s.name store FROM offers20 o JOIN sources s ON s.id=o.source WHERE o.name LIKE ? AND (?=\'\' OR s.name=?) AND NOT EXISTS(SELECT 1 FROM hidden_products h WHERE h.source=o.source AND h.sku=o.sku) ORDER BY '+order+' LIMIT 51 OFFSET ?',('%'+q+'%',store,store,(pn-1)*50)).fetchall(); stores=c.execute('SELECT DISTINCT s.name FROM offers20 o JOIN sources s ON s.id=o.source ORDER BY s.name').fetchall()
  return page('empty_history.html','/catalog',rows=rows[:50],stores=stores,q=q,store=store,pn=pn,more=len(rows)>50)
 @app.get('/offer/<int:oid>')
 def offer(oid):
  return detail(oid)
 from services import intelligence as intel
 def detail(oid):
  rows=next((v for v in cached("groups",lambda:intel.groups(db),30).values() if any(x['id']==oid for x in v)),None)
  if not rows:abort(404)
  days=request.args.get('days',30,type=int);days=days if days in (7,30,90,365) else 30
  return page('intelligence.html','/compare' if len({intel.host(x) for x in rows})>1 else '/monitor',mode='detail',rows=rows,selected=next(x for x in rows if x['id']==oid),days=days,series=[dict(name=x['store'],points=intel.series(db,x['id'],days)) for x in rows])
 @app.get('/compare')
 @app.get('/monitor')
 def products():
  compare=request.path=='/compare';q=request.args.get('q','').casefold();result=[]
  all_groups=cached("groups",lambda:intel.groups(db),30)
  coverage={}
  for key,rows in all_groups.items():
   nstores=len({intel.host(x) for x in rows});coverage[nstores]=coverage.get(nstores,0)+1
  for key,rows in all_groups.items():
   n=len({intel.host(x) for x in rows}); watched=any(x['target'] is not None for x in rows)
   if (compare and n<2) or (not compare and n>1 and not watched) or not any(q in x['name'].casefold() for x in rows):continue
   current={}
   for x in rows:
    if intel.fresh(x) and math.isfinite(x['price']) and x['price']>0:
     h=intel.host(x)
     if h not in current or x['price']<current[h]['price']:current[h]=x
   prices=sorted(x['price'] for x in current.values()); spread=None; discount=None; ref=None
   if len(prices)>=2:
    ref=statistics.median(prices[1:]);spread=prices[-1]-prices[0];discount=100*(ref-prices[0])/ref
   result.append(dict(rows=rows,n=n,key=key,price=min(x['price'] for x in rows),watched=watched,live=len(prices),low=prices[0] if prices else None,high=prices[-1] if prices else None,ref=ref,spread=spread,discount=discount,pct=100*spread/prices[-1] if spread is not None else None))
  order=request.args.get('sort','discount' if compare else 'low'); fields={'discount':'discount','spread':'spread','pct':'pct','stores':'n','low':'price'}
  if order not in fields:order='discount' if compare else 'low'
  field=fields[order];result.sort(key=lambda x:(x[field] is None, (x[field] or 0)*(1 if order=='low' else -1),x['key']))
  pn=max(1,request.args.get('page',1,type=int)); visible=result[(pn-1)*50:pn*50]
  selected=[]
  for g in visible:
   live=[x for x in g['rows'] if intel.fresh(x)]
   if live:
    o=min(live,key=lambda x:x['price']);selected.append((g,o))
  stats=historical.stats(db,[o['id'] for g,o in selected])
  for g,o in selected:g['historical']=historical.assess(o['price'],stats[o['id']])
  return page('intelligence.html',request.path,mode='list',groups=visible,total=len(result),coverage=sorted(coverage.items()),offer_count=sum(len(v) for v in all_groups.values()),q=q,pn=pn,more=len(result)>pn*50,order=order)

 @app.post('/watch/<int:oid>')
 def watch(oid):
  with db() as c:
   if not c.execute('SELECT 1 FROM offers20 WHERE id=?',(oid,)).fetchone():abort(404)
   if 'remove' in request.form:c.execute('DELETE FROM watchlist WHERE offer=?',(oid,))
   else:
    target=request.form.get('target',type=float)
    if target is None or not 0<target<1e9:abort(400)
    c.execute('INSERT OR REPLACE INTO watchlist VALUES(?,?)',(oid,target))
  return redirect('/offer/'+str(oid))
 @app.get('/resources')
 def resources_page():return page('intelligence.html','/resources',mode='resources',guardian=historical.guardian(db),r=intel.resources(db),detail=snapshot(db),timings=summary())
 @app.post('/resources/action')
 def resources_action():
  if not lock.acquire(False):return 'Сканування триває. Повторіть пізніше.',409
  try:
   action=request.form.get('action')
   if action=='backup':intel.backup(db)
   elif action=='cleanup':intel.cleanup(db)
   elif action=='vacuum':
    r=intel.resources(db)
    if r['free']<r['size']*2:return 'Недостатньо місця',409
    intel.backup(db)
    with db() as c:c.execute('VACUUM')
   else:abort(400)
  finally:lock.release()
  return redirect('/resources')
 @app.route('/notifications',methods=['GET','POST'])
 def notifications():
  if request.method=='POST':
   cfg={k:request.form.get(k,type=float) for k in intel.DEFAULTS if k!='telegram'};cfg['telegram']=int('telegram' in request.form)
   if any(v is None or not 0<v<1e9 for k,v in cfg.items() if k!='telegram') or cfg['discount']>99 or cfg['stores']<2 or cfg['stores']%1 or cfg['minimum']>cfg['maximum']:abort(400)
   with db() as c:c.executemany('INSERT OR REPLACE INTO intelligence_settings VALUES(?,?)',cfg.items())
   return redirect('/notifications')
  return page('intelligence.html','/notifications',mode='notifications',cfg=intel.settings(db))
 @app.get('/findings')
 def findings():
  with db() as c:rows=c.execute('SELECT s.*,o.name,o.url FROM signals20 s JOIN offers20 o ON o.id=s.offer WHERE s.ts>? ORDER BY s.ts DESC',(int(time.time())-86400,)).fetchall()
  return page('register.html','/findings',rows=rows)

 from services import quality
 @app.get('/queue-quality')
 def queue_quality():
  threshold=quality.minimum(db)
  with db() as c:
   states={r['base']:dict(r) for r in c.execute('SELECT * FROM quality_state')}
   rows=[dict(r) for r in c.execute('SELECT url,enabled FROM auto_sources ORDER BY url')]
  for r in rows:
   state=states.get(r['url']); r.update(score=state['score'] if state else None,n=state['n'] if state else 0,mode=quality.policy(state,threshold)[2])
  return page('quality.html','/queue-quality',rows=rows,minimum=threshold,preview=None)
 @app.post('/queue-quality/settings')
 def quality_settings():
  value=request.form.get('minimum',50,type=int)
  if not 0<=value<=100:abort(400)
  with db() as c:c.execute('UPDATE quality_config SET minimum=? WHERE id=1',(value,))
  return redirect('/queue-quality')
 @app.post('/queue-quality/cleanup')
 def quality_cleanup():
  if not lock.acquire(False):return 'Сканування активне. Спробуйте після завершення циклу.',409
  try:
   if request.form.get('apply')=='yes':
    from core.database import DB
    import sqlite3, shutil
    if shutil.disk_usage(DB.parent).free < DB.stat().st_size*2: return 'Недостатньо місця для резервної копії',409
    target=DB.with_name('queue-backup-'+str(time.time_ns())+'.sqlite3')
    with db() as c:
     dest=sqlite3.connect(target)
     try:c.backup(dest)
     finally:dest.close()
    n=quality.cleanup(db,True)
    return page('quality.html','/queue-quality',rows=[],minimum=quality.minimum(db),preview=None,message=f'Видалено {n} URL. Копія: {target.name}')
   n=quality.cleanup(db)
   return page('quality.html','/queue-quality',rows=[],minimum=quality.minimum(db),preview=n)
  finally:lock.release()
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
