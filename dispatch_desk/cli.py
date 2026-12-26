import argparse
import sys

from .desk import Desk, Refused


def main(argv=None):
    p = argparse.ArgumentParser(prog='dispatch_desk', description='One prompt to several AI reviewers, every reply in one place. Runs once and stops. Free.')
    p.add_argument('--desk', required=True, help='the 09 Dispatch Desk folder')
    p.add_argument('--by', required=True, help='who is running it: Muse, Claude or GPT')
    c = p.add_subparsers(dest='do', required=True)
    c.add_parser('check', help='take in drops, send, collect replies, update the pages')
    c.add_parser('seats', help='each reviewer, how a job reaches them, and whether that has been proved')
    for name, extra in {'claim': [], 'release': [], 'takeover': ['--from', '--why'], 'retry': ['--seat'], 'verify': ['--seat', '--note'], 'leave-out': ['--seat', '--why'], 'close': ['--guide']}.items():
        s = c.add_parser(name)
        s.add_argument('job')
        for e in extra:
            s.add_argument(e, required=True, dest='previous' if e == '--from' else None)
    d = c.add_parser('decide', help='record something Jason decided')
    for e in ('--question', '--answer', '--source'):
        d.add_argument(e, required=True)
    a = p.parse_args(argv)
    for out in (sys.stdout, sys.stderr):
        if hasattr(out, 'reconfigure'):
            out.reconfigure(errors='replace')  # a song title with an accent must not stop an older Windows console
    try:
        desk = Desk(a.desk, a.by)
        if a.do == 'check':
            r = desk.check()
            print(f'{len(r["new"])} new, {len(r["returned"])} replies collected.')
            print(*[f'- {x}' for x in r['new'] + r['returned']], sep='\n')
            print(*[f'! {x}' for x in r['trouble']], sep='\n')
            return 1 if r['trouble'] else 0
        if a.do == 'seats':
            for s in desk.seat_report():
                box = '' if s['box_found'] is None else ' (box found)' if s['box_found'] else ' (box NOT found)'
                print(f'{s["name"]}: {s["route"]}{box}. ' + (f'Last reply came back {s["proved"]}.' if s['proved'] else 'No reply has come back yet, so this route is not proved.') + f' {s["wakes"]}.')
        elif a.do == 'takeover':
            desk.takeover(a.job, a.previous, a.why)
            print('It is yours. Run a check.')
        elif a.do == 'retry':
            print(desk.retry(a.job, a.seat))
        elif a.do == 'verify':
            desk.verify(a.job, a.seat, a.note)
            print('Recorded as checked.')
        elif a.do == 'leave-out':
            desk.leave_out(a.job, a.seat, a.why)
            print('Left out.')
        elif a.do == 'close':
            print(desk.close(a.job, a.guide))
        elif a.do == 'decide':
            desk.decide(a.question, a.answer, a.source)
            print('Recorded.')
        else:
            getattr(desk, a.do)(a.job)
            print('Done.')
        return 0
    except (Refused, OSError, ValueError, KeyError) as e:  # a mistake in seats.json is told in a sentence
        print(f'Not done. {e}', file=sys.stderr)
        return 2
