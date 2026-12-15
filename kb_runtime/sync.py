"""Prepare a complete embedding snapshot, then replace the index in one transaction."""
from __future__ import annotations
import argparse,hashlib,json,math,os,re,sys
from pathlib import Path
import psycopg,yaml
from psycopg.rows import dict_row
from pgvector import Vector
from pgvector.psycopg import register_vector
from .embeddings import criar_embedder
from .check_kb import checar

MODEL='gemini-embedding-2'
DIM=768
MAX_TOKENS_APROX=550

def chunks_por_secao(titulo_doc,corpo):
    saida=[]
    for s in re.split(r'(?m)^##\s+',corpo):
        s=s.strip()
        if not s:continue
        cab,_,texto=s.partition('\n');texto=texto.strip()or cab
        unidades=[]
        for p in [p.strip()for p in texto.split('\n\n')if p.strip()]:
            unidades.extend([l.strip()for l in p.split('\n')if l.strip()]if len(p.split())*1.3>MAX_TOKENS_APROX else[p])
        atual=''
        for u in unidades:
            if atual and (len((atual+' '+u).split())*1.3>MAX_TOKENS_APROX or u.startswith('###')):
                saida.append((cab.strip(),f'{titulo_doc} — {cab.strip()}\n{atual.strip()}'));atual=''
            atual+='\n'+u
        if atual.strip():saida.append((cab.strip(),f'{titulo_doc} — {cab.strip()}\n{atual.strip()}'))
    return saida

def read_documents(root):
    errors,warnings=checar(root)
    if errors:raise ValueError('KB validation failed: '+'; '.join(errors))
    docs=[];ids=set()
    for camada,pasta in [('curso','produtos'),('institucional','institucional')]:
        for p in sorted((root/pasta).glob('*.md')):
            raw=p.read_bytes();text=re.sub(r'<!--.*?-->','',raw.decode('utf8'),flags=re.S)
            _,fm,body=text.split('---',2);meta=yaml.safe_load(fm)or{}
            ident=str(meta['id_crm'])if camada=='curso'else None
            if ident in ids:raise ValueError('Duplicate course ID: '+ident)
            if ident:ids.add(ident)
            title=meta.get('nome')or p.stem.replace('-',' ').title()
            docs.append({'fonte':pasta+'/'+p.name,'camada':camada,'id_crm':ident,'meta':meta,'titulo':title,'hash':hashlib.sha256(raw).hexdigest(),'chunks':chunks_por_secao(title,body)})
    if not ids:raise ValueError('Refusing to prepare an empty course catalog')
    return docs

def prepare(root,cache_dir):
    docs=read_documents(root);cache_dir.mkdir(parents=True,exist_ok=True)
    provider=os.environ.get('EMBEDDING_PROVIDER','gemini');model=os.environ.get('EMBEDDING_MODEL',MODEL)
    if provider!='gemini'or model!=MODEL:raise ValueError('This snapshot requires the configured Gemini gemini-embedding-2 model')
    embedder=None;result=[]
    for i,d in enumerate(docs,1):
        key=hashlib.sha256((MODEL+'|'+d['fonte']+'|'+d['hash']).encode()).hexdigest();file=cache_dir/(key+'.json')
        if file.exists():entry=json.loads(file.read_text(encoding='utf8'))
        else:
            if embedder is None:embedder=criar_embedder(provedor=provider,modelo=model)
            vectors=embedder.embed_documents([(d['titulo']+' — '+s,t)for s,t in d['chunks']])
            if len(vectors)!=len(d['chunks']):raise ValueError('Embedding count mismatch')
            entry={**d,'vectors':vectors};file.write_text(json.dumps(entry,ensure_ascii=False,default=str),encoding='utf8')
        validate_entry(entry);result.append(entry)
        print(f"prepared {i}/{len(docs)} {d['fonte']} ({len(d['chunks'])} chunks)",flush=True)
    plan={'model':model,'dimensions':DIM,'documents':result}
    (cache_dir/'snapshot.json').write_text(json.dumps(plan,ensure_ascii=False,default=str),encoding='utf8')
    return plan

def validate_entry(d):
    if len(d['vectors'])!=len(d['chunks']):raise ValueError('Embedding count mismatch')
    for v in d['vectors']:
        if len(v)!=DIM or not all(isinstance(x,(int,float))and math.isfinite(x)for x in v):raise ValueError('Invalid vector')
        if abs(sum(x*x for x in v)-1)>0.001:raise ValueError('Vector not normalized')

def snapshot(conn):
    with conn.cursor(row_factory=dict_row)as cur:
        courses=cur.execute('SELECT * FROM kb.cursos ORDER BY id_crm').fetchall()
        chunks=cur.execute('SELECT id,fonte,camada,id_crm,secao,conteudo,embedding::text AS embedding,hash_conteudo FROM kb.chunks ORDER BY id').fetchall()
    return {'courses':courses,'chunks':chunks}

def fingerprint(value):return hashlib.sha256(json.dumps(value,ensure_ascii=False,default=str,sort_keys=True).encode()).hexdigest()

def apply(plan,conn,backup_path,expected_count=None):
    docs=plan['documents'];ids=[d['id_crm']for d in docs if d['camada']=='curso']
    if plan['model']!=MODEL or plan['dimensions']!=DIM or not ids or len(set(ids))!=len(ids):raise ValueError('Invalid snapshot identity')
    if expected_count is not None and len(ids)!=expected_count:raise ValueError('Catalog size differs from reviewed size')
    for d in docs:validate_entry(d)
    register_vector(conn)
    before=snapshot(conn);conn.commit()
    backup_path.parent.mkdir(parents=True,exist_ok=True)
    if backup_path.exists():
        saved=json.loads(backup_path.read_text(encoding='utf8'))
        if fingerprint(saved)!=fingerprint(before):raise ValueError('Existing backup differs from current database; choose a new backup path')
    else:
        backup_path.write_text(json.dumps(before,ensure_ascii=False,default=str),encoding='utf8')
    with conn.transaction():
        conn.execute('LOCK TABLE kb.cursos, kb.chunks IN SHARE ROW EXCLUSIVE MODE')
        if fingerprint(snapshot(conn))!=fingerprint(before):raise RuntimeError('KB changed since backup; no changes applied')
        type_row=conn.execute("SELECT format_type(atttypid,atttypmod) FROM pg_attribute WHERE attrelid='kb.chunks'::regclass AND attname='embedding'").fetchone()
        if type_row[0]!='vector(768)':raise ValueError('Unexpected embedding dimensions in database')
        # Keep unrelated IDs and sources; replace only the reviewed course catalog and institutional source.
        reviewed=set(ids);previous={c['id_crm']for c in before['courses']}
        if reviewed!=previous:raise ValueError('Course set differs from current database; explicit reconciliation required')
        for d in docs:
            fm=d['meta']
            if d['camada']=='curso':
                conn.execute('''INSERT INTO kb.cursos(id_crm,nivel,nome,modalidades,carga_horaria,duracao,cidades,pre_requisitos,certificacao,atualizado_em,dono,fonte_arquivo,hash_conteudo)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                    ON CONFLICT(id_crm) DO UPDATE SET nivel=EXCLUDED.nivel,nome=EXCLUDED.nome,modalidades=EXCLUDED.modalidades,carga_horaria=EXCLUDED.carga_horaria,duracao=EXCLUDED.duracao,cidades=EXCLUDED.cidades,pre_requisitos=EXCLUDED.pre_requisitos,certificacao=EXCLUDED.certificacao,atualizado_em=GREATEST(kb.cursos.atualizado_em,EXCLUDED.atualizado_em),dono=EXCLUDED.dono,fonte_arquivo=EXCLUDED.fonte_arquivo,hash_conteudo=EXCLUDED.hash_conteudo''',
                    (d['id_crm'],fm['nivel'],fm['nome'],fm['modalidades'],fm.get('carga_horaria'),fm.get('duracao'),fm.get('cidades',[]),fm.get('pre_requisitos'),fm.get('certificacao'),fm['atualizado_em'],fm['dono'],d['fonte'],d['hash']))
                conn.execute('DELETE FROM kb.chunks WHERE camada=%s AND id_crm=%s',('curso',d['id_crm']))
            else:conn.execute('DELETE FROM kb.chunks WHERE camada=%s AND fonte=%s',('institucional',d['fonte']))
            with conn.cursor()as cur:
                cur.executemany('INSERT INTO kb.chunks(fonte,camada,id_crm,secao,conteudo,embedding,hash_conteudo) VALUES(%s,%s,%s,%s,%s,%s,%s)',[(d['fonte'],d['camada'],d['id_crm'],s,t,Vector(v),d['hash'])for(s,t),v in zip(d['chunks'],d['vectors'])])
        count=conn.execute('SELECT count(*) FROM kb.chunks').fetchone()[0]
        expected=sum(len(d['chunks'])for d in docs)
        if count!=expected:raise RuntimeError('Chunk total differs from complete snapshot; transaction rolled back')
    return {'courses':len(ids),'chunks':count,'backup':str(backup_path),'model':MODEL}
