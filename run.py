"""Project entry point. Default to synthetic offline tests."""
from pathlib import Path
import contextlib
import io
import argparse
import getpass
import logging
import sys
import unittest
from types import SimpleNamespace

ROOT=Path(__file__).resolve().parent
APP=ROOT/'app'
sys.path[:0]=[str(APP),str(APP/'vendor')]
from project_version import DISPLAY_NAME
from runlog import RunLog
import check_global as c

def local_only(event,args):
    if event in {'socket.connect','socket.getaddrinfo','socket.sendto','socket.bind','socket.gethostbyname'}:
        raise RuntimeError('Network blocked in offline mode')

def find_inputs(root):
    result=[]
    for region in ('c3','sgp2'):
        files=[p for folder in (root/'private',root)
               for p in folder.glob('*_'+region+'_data_copy.zip') if p.is_file()]
        c.require(len(files)==1,'select_zip_paths')
        result.append(files[0])
    c.require(result[0].parent==result[1].parent,'INPUT_FOLDER')
    return tuple(result)

def batch_inputs(root):
    folder = root/'data'/'input'
    folder.mkdir(parents=True, exist_ok=True)
    result = []
    for region in ('c3', 'sgp2'):
        files = [p for p in folder.glob('*_'+region+'_data_copy.zip') if p.is_file()]
        c.require(len(files) == 1, 'BATCH_INPUT')
        result.append(files[0])
    return tuple(result)

def offline_batch(paths, pwd, log, args):
    import batch
    scope = batch.Scope(tuple(sorted(set(args.group or batch.METRICS))),
                        args.start, args.end, tuple(sorted(map(tuple,args.offset))))
    counts = batch.run(paths,pwd,scope=scope,resume=args.resume,simulate=args.simulate)
    log.record('BATCH_READY',**counts)
    print('Applied the confirmed UTC+7 offset to',counts['assigned_offsets'],'draft records.')
    print('Candidates',counts['candidates'],'• eligible for simulation',counts['eligible'],
          '• held',counts['policy_held'],'• including missing time zones',counts['missing_offsets'])
    print('Already present',counts['already_present'],'• conflicts',counts['conflict'],
          '• unresolved',counts['unresolved'],'• verified in simulation',counts['verified'])
    if counts['incomplete'] or counts['unresolved']:
        print('RESULT BATCH_UNRESOLVED CLOUD=0')
        return 2
    print('RESULT BATCH_OK CLOUD=0')
    return 0

def plan(root,paths,log,resume):
    cn,sg=paths
    if resume:
        print('The SQLite checkpoint contains unencrypted health data. Keep it on a private device.')
    args=SimpleNamespace(cn=cn,sg=sg,db=root/'private'/'plan.sqlite' if resume else None,
                         chunk=1000,simulate=True,preview=None,preview_limit=1)
    pwd=getpass.getpass('Password for both original ZIPs: ').encode()
    print('Checking offline...',flush=True)
    report=c.m.run(args,pwd)
    c.require(not report['blocked_by_invalid_rows'],'INVALID_ROWS')
    counts=report['counts']
    f=counts.get('fitness',{}).get('candidate',0)
    s=counts.get('sport',{}).get('candidate',0)
    sim=report['simulation']
    log.record('PLAN_READY',fitness=f,sport=s,simulated_batches=sim['new_local_batches']+sim['reused_local_batches'])
    print('Original ZIP candidates • health records',f,'• workouts',s,'• total',f+s)
    print('New simulated batches',sim['new_local_batches'],'• reused',sim['reused_local_batches'])
    print('The original ZIPs predate any uploads. Candidates may include records already imported.')
    print('RESULT PLAN_OK CLOUD=0')
    return 0

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--version',action='version',version=DISPLAY_NAME)
    parser.add_argument('mode',choices=['route','routes','recover','finish','remainder','test','plan','batch','compare','import','metrics','pilot'],default='test',nargs='?')
    parser.add_argument('--resume',action='store_true',help='Keep a private plaintext SQLite database for offline planning')
    parser.add_argument('--simulate',action='store_true')
    parser.add_argument('--group',choices=['heart_rate','sleep','steps'],action='append')
    parser.add_argument('--start',type=int,default=946684800)
    parser.add_argument('--end',type=int,default=4102444800)
    parser.add_argument('--offset',type=int,nargs=3,action='append',default=[])
    choice=parser.add_mutually_exclusive_group()
    choice.add_argument('--review',action='store_true')
    choice.add_argument('--isolate',action='store_true')
    parser.add_argument('--part',choices=['all','sport','sleep','extra'],default='all')
    args=parser.parse_args()
    if args.mode!='finish' and args.part!='all':parser.error('Use --part only with finish')
    if (args.mode not in ('route','routes','recover','finish','metrics') and args.review) or (args.isolate and args.mode!='metrics'):parser.error('Check which options are available for this command')
    if args.resume and args.mode not in ('plan','batch'):parser.error('--resume requires plan or batch')
    if args.mode!='batch' and (args.simulate or args.group or args.offset or
                               args.start!=946684800 or args.end!=4102444800):
        parser.error('These options require the batch command')
    logging.disable(logging.CRITICAL)
    if args.mode in ('test','plan','batch','remainder'):sys.addaudithook(local_only)
    try:log=RunLog(ROOT/'logs',args.mode)
    except OSError:
        print('RESULT STOP LOG_FOLDER')
        return 2
    try:
        print('Log',log.path.relative_to(ROOT),flush=True)
        if args.mode=='test':
            suite=unittest.defaultTestLoader.discover(str(ROOT/'tests'))
            print('Offline tests • Synthetic fixtures only',flush=True)
            with contextlib.redirect_stdout(io.StringIO()):
                result=unittest.TextTestRunner(verbosity=1).run(suite)
            ok=result.wasSuccessful() and result.testsRun>0
            log.record('TEST_PASS' if ok else 'TEST_FAIL',tests=result.testsRun,
                       failed=len(result.errors)+len(result.failures))
            return 0 if ok else 1
        c.require(sys.stdin.isatty() and sys.stdout.isatty(),'LOCAL_CONSOLE')
        if args.mode in ('route','routes'):
            import sg_route
            return sg_route.main(batch_inputs(ROOT),log,review=args.review,multiple=args.mode=='routes')
        if args.mode=='recover':
            import recovery
            return recovery.main(ROOT,batch_inputs(ROOT),log,review=args.review)
        if args.mode=='finish':
            import sg_finish
            return sg_finish.main(batch_inputs(ROOT),log,review=args.review,part=args.part)
        if args.mode=='remainder':
            import remainder
            return remainder.preview(batch_inputs(ROOT),log)
        if args.mode=='metrics':
            import sg_metrics
            return sg_metrics.main(batch_inputs(ROOT),log,isolate=args.isolate,review=args.review)
        if args.mode in ('compare','import'):
            paths=batch_inputs(ROOT)
            import sg_import
            return sg_import.main(paths,log,write=args.mode=='import')
        if args.mode=='batch':
            paths=batch_inputs(ROOT)
            print('Offline mode • comparing only with the SG export and simulated data.')
            pwd=getpass.getpass('Password for both original ZIPs: ').encode()
            return offline_batch(paths,pwd,log,args)
        paths=find_inputs(ROOT)
        if args.mode=='plan':return plan(ROOT,paths,log,args.resume)
        print('Live upload of one sleep session. If the session is already visible in the app, skip this command.')
        log.record('PILOT_PROMPT')
        if input('Type PILOT to start the live upload workflow or press Enter to cancel: ').strip()!='PILOT':
            log.record('CANCELLED')
            return 2
        import cloud
        return cloud.main(paths,log)
    except (KeyboardInterrupt,EOFError):
        log.record('CANCELLED')
        return 2
    except Exception as e:
        reason=str(e) if isinstance(e,c.Stop) else type(e).__name__
        if args.mode in ('route','routes','recover','compare','import','metrics','batch','finish','remainder'):
            from runlog import REASONS
            frame = e.__traceback__
            location = 0
            while frame is not None:
                if Path(frame.tb_frame.f_code.co_filename).parent == APP:
                    location = frame.tb_lineno
                frame = frame.tb_next
            reason = reason if reason in REASONS else 'OTHER'
            log.record('STOP',stage='SG' if args.mode in ('route','routes','recover','compare','import','metrics','finish') else 'LOCAL',
                       reason=reason,source_line=location)
            print('Check failed at source line',location)
            if reason in ('PREVIOUS_ATTEMPT','PILOT_MISSING'):
                print('Stopped to verify SG state. Keep protection files and do not repeat the upload.')
        else:
            log.record('STOP',stage='LOCAL',reason=reason)
        if reason=='BATCH_INPUT':
            print('Place both original ZIPs in data/input/ without renaming them.')
        if reason in ('select_zip_paths','INPUT_FOLDER'):
            print('Place exactly two original ZIPs together in private/ or next to run.py.')
        print('RESULT STOP LOCAL',reason)
        return 2
    finally:log.close()

if __name__=='__main__':sys.exit(main())
