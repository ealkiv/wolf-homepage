#!/usr/bin/env python3
"""Put the newest alliance numbers into the app (index.html + sw.js).

Usage: python3 tools/sync.py <saved source page.html> [--check]

Only the public fields listed below are written. Names on the naughty list, the past
offenders and the trains are edited by hand in index.html, so they are kept as they are.
Prints NOTHING NEW, OLDER (source is behind the app, nothing written) or UPDATED + a summary.
Keep the source page outside this repo and never commit it: this repo is public.
"""
import datetime, hashlib, json, os, re, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TAG = re.compile(r'(<script id="data" type="application/json">)(.*?)(</script>)', re.S)
EVENT_ALIASES = {'Cities': 'City Capture'}
MERGE = {'puppu': 'puppy12524'}
FREEZE_OVER, FREEZE_EXEMPT = True, {'thegeneralishere'}   # same switches as in build.py


def read(path):
    return open(path, encoding='utf-8', newline='').read()


def data_of(html, what):
    found = TAG.findall(html)
    if len(found) != 1:
        sys.exit(f'STOP: expected one data block in {what}, found {len(found)}')
    return json.loads(found[0][1])


def public(D, old):
    for a in D['attendance'].values():
        for wrong, right in MERGE.items():
            if wrong in a:
                a.setdefault(right, a.pop(wrong))
    current = [p for p in D['players'] if p.get('status') != 'left']
    ids = {p['id'] for p in current}
    members = [p for p in current if 'attendance' in p['sources']]

    events, seen = [], {}
    for e in sorted(D['events'], key=lambda e: e['date']):
        a = D['attendance'].get(e['id'], {})
        if not a:
            continue
        events.append({'name': EVENT_ALIASES.get(e['name'], e['name']), 'date': e['date'],
                       'rate': sum(v == 'on' for v in a.values()) / len(a)})
        for pid, v in a.items():
            r = seen.setdefault(pid, [0, 0])
            r[1] += 1
            r[0] += v == 'on'
    per = {k: v[0] / v[1] for k, v in seen.items()}
    counted = [per[p['id']] for p in members if p['id'] in per]

    names = {p['id']: p['name'] for p in D['players']}
    vs, weeks, by_player = D.get('vs', {}), [], {}
    for w in sorted(vs.get('weeks', []), key=lambda w: w['start'] or '9999', reverse=True):
        v = vs.get('values', {}).get(w['id'], {})
        tots = sorted(((sum(x or 0 for x in d), k) for k, d in v.items()), reverse=True)
        for i, (t, k) in enumerate(tots):
            if k in ids:
                by_player.setdefault(k, {})[w['id']] = {'t': t, 'r': i + 1, 'd': v[k]}
        weeks.append({'id': w['id'], 'opponent': w['opponent'], 'start': w['start'], 'end': w['end'],
                      'note': w.get('note'), 'complete': w.get('complete'), 'total': sum(t for t, _ in tots),
                      'players': len(tots),
                      'top': [{'id': k, 'n': names[k], 't': t} for t, k in tots[:10] if k in ids]})
    full = [w for w in vs.get('weeks', []) if w.get('complete') and w.get('start')]

    thp, players = D['thp'], []
    for p in current:
        tv = thp['values'].get(p['id'])
        row = {'id': p['id'], 'name': p['name'], 'aliases': p['aliases'], 'thp': None, 'd0': None, 'up': False,
               'vs': by_player.get(p['id'], {})}
        if p.get('nick'):
            row['nick'] = p['nick']
        if tv and any(tv):
            s = [x for x in tv if x]
            first, peak = s[0]['v'], thp['peaks'].get(p['id'], 0)
            row['thp'] = [[x['v'], x['r']] if x else None for x in tv]
            row['d0'] = s[-1]['v'] - first
            row['up'] = (not FREEZE_OVER and bool(tv[0]) and p['id'] not in FREEZE_EXEMPT
                         and s[-1]['v'] > max(peak, first) + thp['tolerance'])
            cand = [(x['v'], i) for i, x in enumerate(tv) if x]
            if p['id'] in thp['peaks']:
                cand.append((peak, -1))
            row['pk'], row['pd'] = max(cand, key=lambda c: (c[0], -c[1]))
        players.append(row)

    new = {'updated': D['meta']['updated'], 'events': events, 'avg': sum(counted) / max(1, len(counted)),
           'perfect': sorted((p['name'] for p in members if per.get(p['id']) == 1), key=str.lower),
           'thpdays': thp['days'], 'tol': thp['tolerance'], 'vsdays': vs.get('days', []), 'weeks': weeks,
           'lastweek': max(full, key=lambda w: w['start'])['id'] if full else None, 'players': players}
    for k in ('naughty', 'naughtyPast', 'trains'):
        if k in old:
            new[k] = old[k]
    new['rank'] = rank(D.get('rank', {}), old.get('rank', {}), ids)
    return new


def rank(R, old, ids):
    out = {}
    days = R.get('kills', {}).get('days', [])
    if days:
        i = max(range(len(days)), key=lambda n: days[n])
        out['kills'] = {'date': days[i], 'v': {p: s[i] for p, s in R['kills']['values'].items()
                                              if p in ids and len(s) > i and s[i]}}
    if old.get('kills', {}).get('date', '') > out.get('kills', {}).get('date', ''):
        out['kills'] = old['kills']
    # squad power is also edited straight in the app: each player's newest value wins, the app on a tie
    v = {p: x for p, x in old.get('squad', {}).get('v', {}).items() if p in ids}
    sq = R.get('squad', {})
    for p, s in sq.get('values', {}).items():
        for d, x in zip(sq.get('days', []), s):
            if x and p in ids and (p not in v or d > v[p][2]):
                v[p] = [x[0], None, d]
    if v:
        out['squad'] = {'date': max(x[2] for x in v.values()), 'v': v}
    return out


def older(new, old):
    return (len(new['thpdays']) < len(old['thpdays']) or len(new['weeks']) < len(old['weeks'])
            or len(new['events']) < len(old['events']) or new['updated'] < old['updated'])


def main():
    page = read(os.path.join(ROOT, 'index.html'))
    old = data_of(page, 'index.html')
    new = public(data_of(read(sys.argv[1]), 'the source page'), old)
    if set(new) - set(old):
        sys.exit(f'STOP: new fields {set(new) - set(old)}')
    if new == old:
        return print('NOTHING NEW: THP up to', old['thpdays'][-1]['date'])
    if older(new, old):
        return print('OLDER: the source is behind the app, nothing written. App THP up to', old['thpdays'][-1]['date'],
                     '/ source', new['thpdays'][-1]['date'])
    if len(new['players']) < 0.8 * len(old['players']):
        sys.exit(f"STOP: players drop from {len(old['players'])} to {len(new['players'])}")
    o = {p['id']: p for p in old['players']}
    n = {p['id']: p for p in new['players']}
    print('UPDATED: THP', old['thpdays'][-1]['date'], '->', new['thpdays'][-1]['date'],
          '| players', len(o), '->', len(n), '| joined', [n[i]['name'] for i in n if i not in o],
          '| gone', [o[i]['name'] for i in o if i not in n], '| parts', [k for k in new if new[k] != old.get(k)])
    if '--check' in sys.argv:
        return
    text = json.dumps(new, ensure_ascii=False).replace('<', '\\u003c')
    page = TAG.sub(lambda m: m[1] + text + m[3], page)
    version = hashlib.sha256(page.encode()).hexdigest()[:10]
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%d %H:%M UTC')
    page = re.sub(r'<!-- built .*? -->', f'<!-- built {stamp}, v {version} -->', page, count=1)
    sw, hits = re.subn(r"const C='wolf-[0-9a-f]+'", f"const C='wolf-{version}'", read(os.path.join(ROOT, 'sw.js')), count=1)
    if hits != 1:
        sys.exit('STOP: cache name not found in sw.js')
    open(os.path.join(ROOT, 'index.html'), 'w', encoding='utf-8', newline='').write(page)
    open(os.path.join(ROOT, 'sw.js'), 'w', encoding='utf-8', newline='').write(sw)


main()
