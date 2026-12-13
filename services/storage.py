"""Cooperative scanner pause and bounded queue maintenance."""
import threading,time,logging,sqlite3,shutil
from pathlib import Path
from services import quality
pause=threading.Event()
state_lock=threading.Lock()
job={'running':False,'message':'','last':0}
DEFAULTS={'total':100000,'normal':5000,'priority':10000,'quarantine':100,'backups':3,'automatic':0}
def init(db):
 with db() as c:
  c.execute('CREATE TABLE IF NOT EXISTS storage_config(key TEXT PRIMARY KEY,value INTEGER)')
  c.executemany('INSERT OR IGNORE INTO storage_config VALUES(?,?)',DEFAULTS.items())
def config(db):
 with db() as c:return dict(c.execute('SELECT key,value FROM storage_config').fetchall())
def cap(db,base):
 cfg=config(db)
 with db() as c:s=c.execute('SELECT * FROM quality_state WHERE base=?',(base,)).fetchone()
 mode=quality.policy(s,quality.minimum(db))[2]
 return cfg['quarantine' if mode=='Карантин' else 'priority' if mode=='Пріоритетний' else 'normal']
def candidates(c,cfg,threshold):
 # Protect every known offer URL, even if its queue priority was lost.
 protected='q.priority<100 AND NOT EXISTS (SELECT 1 FROM sources s JOIN offers20 o ON o.source=s.id WHERE s.url=q.base AND o.url=q.url)'
 states={r['base']:r for r in c.execute('SELECT * FROM quality_state')}
 counts=c.execute('SELECT base,count(*) n FROM url_queue GROUP BY base').fetchall()
 excess=max(0,sum(r['n'] for r in counts)-cfg['total']); result=[]
 for r in sorted(counts,key=lambda r: (states[r['base']]['score'] if r['base'] in states else 50)):
  mode=quality.policy(states.get(r['base']),threshold)[2]; limit=cfg['quarantine' if mode=='Карантин' else 'priority' if mode=='Пріоритетний' else 'normal']
  need=max(0,r['n']-limit,excess)
  if not need:continue
  ids=[x[0] for x in c.execute('SELECT q.rowid FROM url_queue q WHERE q.base=? AND '+protected+' ORDER BY q.priority, q.checked DESC LIMIT ?', (r['base'],min(need,10000-len(result))))]
  result.extend(ids);excess=max(0,excess-len(ids))
  if len(result)>=10000:break
 return result

def preview(db):
 cfg=config(db); threshold=quality.minimum(db)
 with db() as c:return len(candidates(c,cfg,threshold))
def backup(db):
 with db() as c:
  path=Path(c.execute('PRAGMA database_list').fetchone()[2]); folder=path.parent/'backups';folder.mkdir(exist_ok=True)
  if shutil.disk_usage(folder).free<2*path.stat().st_size:raise RuntimeError('Недостатньо місця для копії')
  target=folder/('storage-'+str(time.time_ns())+'.sqlite3'); temp=target.with_suffix('.tmp')
  try:
   dst=sqlite3.connect(temp)
   try:c.backup(dst); assert dst.execute('PRAGMA quick_check').fetchone()[0]=='ok'
   finally:dst.close()
   temp.rename(target)
  finally:temp.unlink(missing_ok=True)
 for old in sorted(folder.glob('storage-*.sqlite3'),reverse=True)[config(db)['backups']:]:old.unlink()
 return target

def clean(db):
 cfg=config(db);threshold=quality.minimum(db)
 if not preview(db):return 'Немає надлишкових URL'
 backup(db); total=0
 for _ in range(10):
  with db() as c:
   ids=candidates(c,cfg,threshold)
   c.executemany('DELETE FROM url_queue WHERE rowid=?',[(i,) for i in ids]);total+=len(ids)
  if not ids:break
 return f'Видалено {total} URL; резервну копію створено'
def submit(db,lock,action):
 with state_lock:
  if job['running']:return False
  job.update(running=True,message='Очікування завершення активних запитів')
 def run():
  try:
   with lock:
    from services import intelligence
    with state_lock:job['message']='Обслуговування триває'
    if action=='queue':msg=clean(db)
    elif action=='backup':msg=str(backup(db).name)
    elif action=='cleanup':intelligence.cleanup(db);msg='Історію агреговано'
    elif action=='vacuum':
     backup(db)
     with db() as c:c.execute('VACUUM')
     msg='VACUUM завершено'
    else:raise ValueError('Невідома дія')
  except Exception as e:logging.exception('Storage maintenance');msg=str(e)
  finally:
   with state_lock:job.update(running=False,message=msg,last=int(time.time()))
 threading.Thread(target=run,daemon=True).start();return True
