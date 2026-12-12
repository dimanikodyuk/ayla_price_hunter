"""Conservative independent reference checks; aggregate ranges are hints only."""
import time,statistics
from services import history,market

def assess(db,oid,price,name,gtin,threshold):
    ref=history.reference(db,oid)
    hint=market.reference(db,name,gtin)
    now=int(time.time())
    with db() as c:
        c.execute('CREATE TABLE IF NOT EXISTS market_hints(offer INTEGER PRIMARY KEY,reference REAL,ts INTEGER)')
        c.execute('DELETE FROM market_hints WHERE offer=?',(oid,))
        if hint and price<=hint*(1-threshold/100):
            c.execute('INSERT INTO market_hints VALUES(?,?,?)',(oid,hint,now))
    history.assess(db,oid,price,threshold)
    return ref
