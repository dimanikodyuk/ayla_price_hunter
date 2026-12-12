"""Temporary read-only source audit for Ayla v3.1. Run from project root."""
import argparse, csv, time, random
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from urllib.parse import urlsplit
from parsers.discovery import Fetcher, discover, rank_url, SEEDS
from parsers.universal import parse, nonproduct
from services.sources import HOSTS, root

EXTRA = '''notebooker.ua notebook.com.ua hard.rozetka.com.ua can.ua lucky-link.kiev.ua
kasta.ua shafa.ua prom.ua bigl.ua kasta.ua epicentrk.ua
fozzyshop.ua novus.online varus.ua silpo.ua zakaz.ua
pethouse.ua masterzoo.ua zoo.com.ua zootovary.com
prostor.ua parfums.ua brocard.ua notino.ua
agromat.ua keramika.ua leoceramika.com
svit-matrasiv.com.ua matroluxe.ua taburetka.ua mebelok.com
knigoland.com.ua vivat.com.ua ranok.com.ua
chicco.com.ua panama.ua toys.com.ua
rozetka.com.ua gorgany.com alp.com.ua extremstyle.ua
shambala.com.ua atletmarket.com.ua
tehnoezh.ua eplio.com.ua estore.ua
motostuff.com.ua veliki.com.ua
aquacity.com.ua klimat.ua air-conditioner.ua
santehrai.com.ua santehsklad.com.ua
ukrparts.com.ua autoklad.ua japan-cars.com.ua
akumulyatory.ua 130.com.ua avtozvuk.ua
prof1group.ua ibis.net.ua'''.split()
# Exclude marketplace listings and weapon-oriented stores from extra candidates.
EXTRA = [h for h in EXTRA if h not in {'prof1group.ua','ibis.net.ua','hard.rozetka.com.ua'}]
AGG = {'hotline.ua','ek.ua','prom.ua','bigl.ua','shafa.ua','avto.pro'}

def audit(base, samples):
    start=time.monotonic(); f=Fetcher(); counts=Counter(); reasons=Counter(); examples=[]
    row=dict(source=base, status='', discovered=0, checked=0, priced=0, available=0, unknown=0, unavailable=0, aggregate=0, ambiguous=0, errors=0, reasons='', examples='', seconds=0)
    try:
        pages,total=discover(f,base,all_pages=True)
        # Existing discovery requires exact host; try www only when no URLs found.
        if not pages and not urlsplit(base).hostname.startswith('www.'):
            base2='https://www.'+urlsplit(base).hostname
            pages,total=discover(f,base2,all_pages=True)
        row['discovered']=total
        candidates=[p for p in pages if not nonproduct(p) and urlsplit(p).scheme=='https' and urlsplit(p).path not in ('','/')]
        # Sample across sitemap rather than only its first category.
        rng=random.Random(42); rng.shuffle(candidates); candidates.sort(key=rank_url)
        for page in candidates[:samples]:
            row['checked']+=1
            try:
                items,reason=parse(f.get(page),page); reasons[reason]+=1
                if not items: continue
                counts['priced']+=1
                if root(urlsplit(base).hostname) in AGG or any(i[5]=='Діапазон агрегатора' for i in items): counts['aggregate']+=1; continue
                if len({(i[0],i[3],i[5]) for i in items})!=1: counts['ambiguous']+=1; continue
                i=items[0]; status=i[5]
                counts[{'В наявності':'available','Невідомо':'unknown','Немає в наявності':'unavailable'}.get(status,'unknown')]+=1
                if len(examples)<3: examples.append(f'{i[1]} | {i[3]} UAH | {status} | {page}')
            except Exception as e: counts['errors']+=1; reasons[str(e)[:180]]+=1
        row.update(counts)
        row['status']='PASS' if row['available']>=2 else 'PARTIAL' if row['priced'] else 'NO_DATA' if row['checked'] else 'NO_URLS'
        if row['aggregate'] and not row['available']: row['status']='REFERENCE_ONLY'
    except Exception as e: row['status']='BLOCKED' if '403' in str(e) or '429' in str(e) or 'robots.txt' in str(e) else 'ERROR'; reasons[str(e)[:180]]+=1
    finally: f.session.close()
    row['reasons']='; '.join(f'{k}: {v}' for k,v in reasons.most_common()); row['examples']='\n'.join(examples); row['seconds']=round(time.monotonic()-start,1)
    return row

def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--samples',type=int,default=8); p.add_argument('--workers',type=int,default=3); p.add_argument('--limit',type=int,default=0); p.add_argument('--current-only',action='store_true'); p.add_argument('--output',default='source_test_results.csv'); a=p.parse_args()
    if not 1<=a.samples<=30 or not 1<=a.workers<=5 or a.limit<0: p.error('samples 1..30, workers 1..5, limit >=0')
    urls={root(urlsplit(u).hostname):u for u in SEEDS}
    for h in HOSTS+([] if a.current_only else EXTRA): urls.setdefault(root(h),'https://'+h)
    targets=list(urls.values()); targets=targets[:a.limit] if a.limit else targets
    print(f'Джерел: {len(targets)}; сторінок на джерело: {a.samples}',flush=True)
    summary=Counter()
    with Path(a.output).open('x',encoding='utf-8-sig',newline='') as out:
        writer=None
        with ThreadPoolExecutor(max_workers=a.workers) as pool:
            jobs=[pool.submit(audit,u,a.samples) for u in targets]
            for n,job in enumerate(as_completed(jobs),1):
                r=job.result(); summary[r['status']]+=1
                if writer is None: writer=csv.DictWriter(out,fieldnames=list(r),delimiter=';'); writer.writeheader()
                writer.writerow(r); out.flush()
                print(f"[{n}/{len(targets)}] {r['source']} | {r['status']} | ціни {r['priced']}/{r['checked']} | наявність {r['available']} | {r['reasons'][:140]}",flush=True)
    print(dict(summary)); print('Звіт:',Path(a.output).resolve())

if __name__=='__main__': main()
