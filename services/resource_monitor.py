"""Nonblocking resource snapshots; at most one expensive collector."""
import threading,time,logging
from services import intelligence
_lock=threading.Lock()
_state={}

def snapshot(db):
 with _lock:
  state=_state.setdefault(db,dict(data=None,updated=0,running=False,error=None))
  if not state['running'] and time.monotonic()-state.get('attempt',-10000)>=600:
   state.update(running=True,attempt=time.monotonic())
   def collect():
    try:
     data=intelligence.resources(db, detailed=True)
     with _lock:state.update(data=data,updated=int(time.time()),error=None)
    except Exception as e:
     logging.exception('Resource collection failed')
     with _lock:state['error']=str(e)
    finally:
     with _lock:state['running']=False
   threading.Thread(target=collect,daemon=True).start()
  return dict(state)
