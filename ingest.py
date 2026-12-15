"""Validate or synchronize the reviewed course catalog with the production kb schema."""
import argparse,os,shutil,sys,tempfile
from pathlib import Path
from kb_runtime import convert,sync

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--apply',action='store_true')
    parser.add_argument('--check',action='store_true')
    parser.add_argument('--cache',type=Path,default=Path('.kb-cache'))
    parser.add_argument('--backup',type=Path)
    args=parser.parse_args()
    if args.apply and args.check:parser.error('Choose --check or --apply')
    if args.apply and not args.backup:parser.error('--apply requires --backup')
    root=Path(__file__).resolve().parent
    with tempfile.TemporaryDirectory(prefix='ipog-kb-')as tmp:
        target=Path(tmp);(target/'produtos').mkdir()
        original=sys.argv;sys.argv=['convert',str(root),str(target/'produtos')]
        try:convert.main()
        finally:sys.argv=original
        shutil.copytree(root/'institucional',target/'institucional')
        docs=sync.read_documents(target)
        print(f"Validated {sum(d['camada']=='curso'for d in docs)} courses and {sum(len(d['chunks'])for d in docs)} chunks")
        if args.apply:
            import psycopg
            plan=sync.prepare(target,args.cache)
            with psycopg.connect(os.environ['DATABASE_URL'],sslmode='require')as conn:
                print(sync.apply(plan,conn,args.backup))
    return 0

if __name__=='__main__':raise SystemExit(main())
