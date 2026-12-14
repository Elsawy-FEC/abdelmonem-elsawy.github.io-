"""Run with --refresh to update the public cache, or without arguments to build offline."""
import csv, json, os, re, sys, time, math
from pathlib import Path
from datetime import date
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

today=date.today().isoformat()
orcid='0000-0002-6765-6683'
scopus='57153447400'
scholar='HMRNXk0AAAAJ'
email='elsawy2020@eng.cu.edu.eg'

def fetch(url, headers=None):
    time.sleep(.55)
    req=Request(url,headers={'Accept':'application/json','User-Agent':'ElsawyPortfolio/1.0 (mailto:'+email+')',**(headers or {})})
    with urlopen(req,timeout=18) as response:
        return json.load(response)

def doi(s):
    s=re.sub(r'^(?:https?://(?:dx\.)?doi.org/|doi:\s*)','',str(s).strip().lower())
    return s if re.fullmatch(r'10\.\d{4,9}/[^\s<>"]+',s) else None

def discover():
    headers={}
    if os.getenv('ORCID_TOKEN'):
        headers['Authorization']='Bearer '+os.environ['ORCID_TOKEN']
    groups=fetch('https://pub.orcid.org/v3.0/'+orcid+'/works',headers)['group']
    found=set()
    for group in groups:
        for item in [group]+group.get('work-summary',[]):
            for e in (item.get('external-ids') or {}).get('external-id',[]):
                if e.get('external-id-type')=='doi' and e.get('external-id-relationship')=='self':
                    found.add(doi(e.get('external-id-value')))
    return found-{None}

def scopus_dois(headers):
    out=set()
    for start in range(0,500,25):
        r=fetch('https://api.elsevier.com/content/search/scopus?'+urlencode(
            dict(query='AU-ID('+scopus+')',start=start,count=25,view='STANDARD')),headers)['search-results']
        out.update(doi(e.get('prism:doi')) for e in r['entry'])
        if start+25>=int(r['opensearch:totalResults']): break
    return out-{None}

def paper(key,previous):
    m=fetch('https://api.crossref.org/works/'+quote(key,safe='')+'?mailto='+email)['message']
    if doi(m['DOI'])!=key: raise ValueError()
    w=previous.copy()
    if not w:
        kind={'journal-article':'Journal','proceedings-article':'Conference'}.get(m['type'])
        if not kind:return None
        names=[(' '.join((a.get('given',''),a.get('family',''))).strip() or a.get('name','')) for a in m.get('author',[])]
        w=dict(title=m['title'][0],authors=', '.join(names),year=m['published']['date-parts'][0][0],
               venue=m['container-title'][0],kind=kind)
    if m.get('ISSN') and w['kind']=='Journal':
        w['issn']=m['ISSN'][0]
    if 'is-referenced-by-count' in m:
        w.update(citations=int(m['is-referenced-by-count']),checked=today)
    return w

def annual(issn,headers):
    code=issn.replace('-','')
    if not re.fullmatch('[0-9]{7}[0-9X]',code): raise ValueError()
    entry=fetch('https://api.elsevier.com/content/serial/title/issn/'+code+'?view=STANDARD',headers)['serial-metadata-response']['entry'][0]
    source=str(entry['source-id'])
    if not source.isdigit():raise ValueError()
    result={}
    def add(year,label,value):
        if re.fullmatch(r'20\d\d',str(year)) and value is not None and math.isfinite(float(value)):
            result.setdefault(str(year),{})[label]=float(value)
    c=entry.get('citeScoreYearInfoList') or {}
    add(c.get('citeScoreCurrentMetricYear'),'CiteScore',c.get('citeScoreCurrentMetric'))
    for name in ['SJR','SNIP']:
        rows=(entry.get(name+'List') or {}).get(name,[])
        for row in rows if isinstance(rows,list) else [rows]:
            add(row['@year'],name,row['$'])
    if not result:raise ValueError()
    return source,result

def searchapi_stats():
    params=urlencode(dict(engine='google_scholar_author',author_id=scholar,hl='en'))
    result=fetch('https://www.searchapi.io/api/v1/search?'+params,
                 {'Authorization':'Bearer '+os.environ['SEARCHAPI_KEY'].strip()})
    if result.get('search_parameters',{}).get('author_id',scholar)!=scholar:
        raise ValueError('Unexpected author')
    table=result['cited_by']['table']
    col=[str(h).strip().lower() for h in table['headers']].index('all')
    values={}
    for row in table['rows']:
        key=re.sub('[^a-z0-9]','',str(row[0]).lower())
        if key in ('citations','hindex','i10index'):
            raw=re.sub(r'[,\s]','',str(row[col]))
            if not raw.isdecimal():
                raise ValueError('Invalid metric')
            values[key]=int(raw)
    if not values['citations'] or values['hindex']**2>values['citations'] or 10*values['i10index']>values['citations']:
        raise ValueError('Inconsistent author metrics')
    print('Google Scholar totals updated via SearchApi')
    return dict(date=today+' · SearchApi',citations=values['citations'],h=values['hindex'],i10=values['i10index'])

def stats():
    r=fetch('https://serpapi.com/search.json?'+urlencode(dict(engine='google_scholar_author',author_id=scholar,hl='en',api_key=os.environ['SERPAPI_KEY'])))
    table={k:int(v['all']) for row in r['cited_by']['table'] for k,v in row.items()}
    return dict(date=today+' · SerpApi',citations=table['citations'],h=table['h_index'],i10=table['i10_index'])

def refresh(d):
    status=d['status']
    def attempt(label,fn):
        try:
            value=fn()
            status[label]=today
            return value
        except Exception as err:
            print('::warning::'+label+' refresh failed ('+type(err).__name__+'). Keeping saved data.')
    keys=set(d['works'])|(attempt('ORCID',discover) or set())
    headers={'X-ELS-APIKey':os.getenv('ELSEVIER_API_KEY','')}
    if headers['X-ELS-APIKey']:
        keys.update(attempt('Scopus',lambda:scopus_dois(headers)) or set())
    if os.getenv('SEARCHAPI_KEY'):
        d['scholar']=attempt('Google Scholar',searchapi_stats) or d['scholar']
    elif os.getenv('SERPAPI_KEY'):
        d['scholar']=attempt('Google Scholar',stats) or d['scholar']
    count=0
    for key in sorted(keys-set(d.get('exclude',[]))):
        w=attempt('Crossref '+key,lambda:paper(key,d['works'].get(key,{})))
        status.pop('Crossref '+key,None)
        if w:
            d['works'][key]=w
            count+=1
    if count:status['Crossref']=today+' ('+str(count)+' records)'
    if headers['X-ELS-APIKey']:
        for code in sorted({w['issn'] for w in d['works'].values() if w.get('issn')}):
            data=attempt('Scopus '+code,lambda:annual(code,headers))
            if data:
                source,years=data
                journal=d['journals'].setdefault(code,dict(years={}))
                journal.update(source=source,checked=today)
                for y,values in years.items():journal['years'].setdefault(y,{}).update(values)

if __name__=='__main__':
    path=Path('data.json')
    d=json.loads(path.read_text())
    if '--refresh' in sys.argv:
        refresh(d)
        path.write_text(json.dumps(d,indent=2,allow_nan=False)+'\n')
    for k in d.get('exclude',[]):d['works'].pop(k,None)
    with open('jcr.csv',encoding='utf-8-sig') as file:
        d['jcr']=list(csv.DictReader(file))
    Path('public').mkdir(exist_ok=True)
    Path('public/index.html').write_text(Path('template.html').read_text().replace('__DATA__',json.dumps(d,allow_nan=False).replace('<',r'\u003c')))
