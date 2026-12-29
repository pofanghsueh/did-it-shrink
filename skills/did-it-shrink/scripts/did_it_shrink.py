#!/usr/bin/env python3
"""Did my AI coding limit shrink? Shows how much work 1% of your Codex or Claude Code limit buys, and whether that changed.

Reads the logs that both tools keep on your computer. Sends nothing.

  did_it_shrink.py              the answer, for every limit found
  did_it_shrink.py --share      the same as a table to paste into an issue, without private data
  did_it_shrink.py --json       the same facts as JSON
  did_it_shrink.py --days 90    look further back (default 60)
  did_it_shrink.py --also DIR   add the logs of another computer: a copy of its .codex or .claude folder (can be repeated)
  did_it_shrink.py --elsewhere  Codex: compare each day with the usage page of your account, to see whether something else used the limit
  did_it_shrink.py --setup      let Claude Code note your limit percentages from now on (--undo to go back)

Exit codes: 0 report printed, 2 no Codex or Claude Code logs with percentages found.
"""
import argparse, bisect, collections, datetime, glob, json, os, re, shlex, shutil, statistics, subprocess, sys, time

# Dollars per million tokens. Claude: input, 5-minute cache write, 1-hour cache write, cache read, output.
# https://platform.claude.com/docs/en/about-claude/pricing
PRICES_READ = '2026-12-26'
CLAUDE = {
    'fable-5-2': (8, 10, 16, .2, 40), 'mythos-5-2': (8, 10, 16, .2, 40), 'fable-5-1': (10, 12.5, 20, .25, 50), 'mythos-5-1': (10, 12.5, 20, .25, 50),
    'fable-5': (10, 12.5, 20, 1, 50), 'mythos-5': (10, 12.5, 20, 1, 50), 'opus-5-6': (4, 5, 8, .2, 20), 'opus-5-5': (4, 5, 8, .2, 20),
    'opus-5': (5, 6.25, 10, .5, 25), 'opus-4-8': (5, 6.25, 10, .5, 25), 'opus-4-7': (5, 6.25, 10, .5, 25), 'opus-4-6': (5, 6.25, 10, .5, 25), 'opus-4-5': (5, 6.25, 10, .5, 25),
    'sonnet-5-6': (2, 2.5, 4, .1, 10), 'sonnet-5-5': (2, 2.5, 4, .1, 10), 'sonnet-5': (2, 2.5, 4, .2, 10), 'sonnet-4-6': (3, 3.75, 6, .3, 15), 'sonnet-4-5': (3, 3.75, 6, .3, 15),
    'haiku-5-5': (.1, .125, .2, .01, .5), 'haiku-4-5': (1, 1.25, 2, .1, 5)}
# Codex: input, cached input, output, in credits per million tokens. 1,000 credits are 40 dollars of API usage.
# https://developers.openai.com/codex/pricing
CREDIT = .04
CODEX = {
    'gpt-6.3-astra': (200, 10, 1000), 'gpt-6.2-astra': (200, 10, 1000), 'gpt-6-astra': (250, 25, 1250), 'gpt-6.2-sol': (50, 2.5, 250), 'gpt-6.1-sol': (50, 2.5, 250),
    'gpt-6.1-terra': (25, 1.25, 125), 'gpt-6-sol': (50, 5, 250), 'gpt-6-luna': (2.5, .25, 12.5), 'gpt-5.6-sol': (125, 12.5, 750), 'gpt-5.6-terra': (50, 5, 300), 'gpt-5.6-luna': (5, .5, 30),
    'codex-auto-review': (2.5, .25, 12.5)}   # not in the official table: counted like GPT-6 Luna, which is a guess
# How much faster the included usage goes at higher speeds, from the same page.
SPEED = {'fast': {'gpt-6.3-astra': 2, 'gpt-6.2-astra': 2, 'gpt-6.2-sol': 2, 'gpt-6.1-sol': 2.5, 'gpt-6.1-terra': 2.5, 'gpt-6-astra': 2.5, 'gpt-6-sol': 2.5, 'gpt-6-luna': 2.5},
         'ultrafast': {'gpt-6.2-astra': 6, 'gpt-6.2-sol': 6, 'gpt-6-astra': 8, 'gpt-6.1-sol': 8}}
# `claude -p` and the Agent SDK use a limit up faster than the app and the terminal do, for the same tokens. Anthropic does not
# publish a factor. Users measured 1.8 to 2.9: https://github.com/anthropics/claude-code/issues/97074
HEADLESS = (1.8, 2.4, 2.9)
ELSEWHERE = 10    # when 1% buys this many times less than before, the limit was most likely used outside these logs
LEAST = 10        # percentage points a period must cover
BREAK = 3600      # seconds without a reply in Codex. Points that are added in a break were not used by the replies in these logs
AWAY = .05        # share of the points that may come in breaks before the time before and after a break is measured apart
MOST = .8         # one or two breaks with this share of the points from all breaks are named, if it is at least
FEW = 5           # this many points: readings are whole numbers, so one or two points can be rounding
SAME = .05         # days on which the usage page shows this much more or less for the same work count as equal
SMALL = .15        # a smaller share of a day from elsewhere is called a weak sign
TINY = .01         # days with a smaller share of the largest day are too small to compare: the page rounds its numbers
PAGE_DAYS, PAGE_DELAY = 30, 6 * 3600   # how far the usage page of Codex goes back, and how late it can be
SLACK = 1.0       # readings are whole numbers and can arrive out of order
# API prices do not explain the percentages perfectly. The range is never narrower than this share of the result.
LEAST_ERROR = {'Codex': .05, 'Claude Code': .15}
UNKNOWN = .05     # largest share of use without a known price, counted as if it were the most expensive model


def seconds(stamp): return datetime.datetime.fromisoformat(stamp.replace('Z', '+00:00')).timestamp()
def number(x): return x if isinstance(x, (int, float)) and not isinstance(x, bool) else 0
def as_dict(x): return x if isinstance(x, dict) else {}


def lines_of(path, words):
    """The JSON records in a log that contain one of the words. None if the file cannot be read here."""
    try:
        if path.endswith('.zst'):
            try:
                from compression import zstd   # Python 3.14
                with zstd.open(path, 'rt', encoding='utf-8', errors='replace') as f: text = f.read()
            except ImportError:
                text = subprocess.run(['zstd', '-dc', path], capture_output=True, check=True).stdout.decode('utf-8', 'replace')
            source = text.splitlines()
        else: source = open(path, encoding='utf-8', errors='replace')
    except (OSError, subprocess.CalledProcessError): return None
    out = []
    for line in source:
        if any(w in line for w in words):
            try: record = json.loads(line)
            except ValueError: continue   # the last line of a running session can be incomplete
            if isinstance(record, dict): out.append(record)
    if source is not None and hasattr(source, 'close'): source.close()
    return out


# ---------- Codex: every reply is logged with its tokens and with the percentages at that moment ----------

def read_codex(since, notes, also=()):
    homes = [os.environ.get('CODEX_HOME') or os.path.expanduser('~/.codex'), *also]; events, seen, unread = [], set(), 0
    for path in sorted(p for home in homes for pattern in ('sessions/**/rollout-*.jsonl*', 'archived_sessions/rollout-*.jsonl*') for p in glob.glob(os.path.join(glob.escape(home), pattern), recursive=True)):
        if os.path.getmtime(path) < since: continue
        records = lines_of(path, ('"turn_context"', '"token_count"', '"thread_settings_applied"', '"session_meta"'))
        if records is None: unread += 1; continue
        model, speed, before, version = '', '', None, ''
        for r in records:
            p = as_dict(r.get('payload'))
            if r.get('type') == 'session_meta': version = version or p.get('cli_version') or ''
            if r.get('type') == 'turn_context': model = p.get('model') or model; speed = p.get('service_tier') or speed
            if p.get('type') == 'thread_settings_applied': s = as_dict(p.get('thread_settings')); model = s.get('model') or model; speed = s.get('service_tier') or speed
            if p.get('type') != 'token_count' or 'timestamp' not in r: continue
            info = as_dict(p.get('info')); total = as_dict(info.get('total_token_usage')).get('total_tokens'); use = as_dict(info.get('last_token_usage'))
            limits = as_dict(p.get('rate_limits')); t = seconds(r['timestamp']); key = (r['timestamp'], total)
            # A subagent's log can start with a copy of its parent's records, and a record can be repeated when only the percentage changed.
            new = use and total != before and key not in seen; before = total; seen.add(key)
            readings = [] if limits.get('limit_id') not in ('codex', None) else [(number(w.get('window_minutes')), number(w.get('resets_at')), number(w.get('used_percent')), limits.get('plan_type'))
                                                                               for w in (as_dict(limits.get('primary')), as_dict(limits.get('secondary'))) if w.get('window_minutes') and w.get('resets_at')]
            if not new and not readings: continue
            fresh = number(use.get('input_tokens')) - number(use.get('cached_input_tokens')); tokens = number(use.get('input_tokens')) + number(use.get('output_tokens'))
            known = CODEX.get(model); rate = known or max(CODEX.values()); tier = 'fast' if speed in ('fast', 'priority') else speed if speed in SPEED else ''
            cost = (fresh * rate[0] + number(use.get('cached_input_tokens')) * rate[1] + number(use.get('output_tokens')) * rate[2]) / 1e6 * CREDIT * (SPEED[tier].get(model, 1) if tier else 1)
            events.append(dict(t=t, cost=(cost if new and known else 0,) * 3, tokens=tokens if new else 0, unknown=cost if new and not known else 0, label=(model or 'unknown model') + (f' ({tier})' if tier else ''), readings=readings, version=version))
    if unread: notes.append(f'{unread} compressed Codex logs could not be read. Install zstd, or use Python 3.14 or newer.')
    return events


# ---------- Claude Code: tokens are in the logs. Percentages come from --setup, and from every time you reached a limit ----------

def claude_folder(*names): return os.path.join(os.environ.get('CLAUDE_CONFIG_DIR') or os.path.expanduser('~/.claude'), *names)
def readings_file(): return claude_folder('did-it-shrink', 'readings.jsonl')


WINDOWS = {'five_hour': 300, 'seven_day': 10080}


def claude_price(model):
    name = re.sub(r'-\d{8}$', '', model.split('claude-')[-1].split('[')[0]); return CLAUDE.get(name)


def read_claude(since, notes, also=()):
    found, events = {}, []; homes = [claude_folder(), *also]
    for path in (p for home in homes for p in glob.glob(os.path.join(glob.escape(home), 'projects', '*', '**', '*.jsonl'), recursive=True)):
        if os.path.getmtime(path) < since: continue
        for r in lines_of(path, ('"usage"', '"quotaLimits"')) or []:
            m = as_dict(r.get('message'))
            if r.get('type') != 'assistant' or not r.get('timestamp'): continue
            t = seconds(r['timestamp']); hit = as_dict(r.get('quotaLimits'))
            if hit.get('status') == 'rejected' and hit.get('rateLimitType') in WINDOWS and hit.get('resetsAt'):
                events.append(dict(t=t, cost=(0,) * 3, tokens=0, unknown=0, label='', readings=[(WINDOWS[hit['rateLimitType']], hit['resetsAt'], 100, None)], version=''))
            if not m.get('usage') or m.get('model') == '<synthetic>': continue
            # A reply is logged over several lines, and again in resumed sessions. The last line has the final counts.
            key = m.get('id') or r.get('uuid'); old = found.get(key); found[key] = dict(t=t if not old else max(t, old['t']) if t - old['t'] < 3600 else old['t'], model=str(m.get('model')), use=m['usage'], entry=str(r.get('entrypoint') or ''), version=r.get('version') or '')
    for d in found.values():
        u = d['use']; written = number(u.get('cache_creation_input_tokens')); hour = min(number(as_dict(u.get('cache_creation')).get('ephemeral_1h_input_tokens')), written)
        given, read, out = (number(u.get(k)) for k in ('input_tokens', 'cache_read_input_tokens', 'output_tokens')); tokens = given + written + read + out; known = claude_price(d['model']); p = known or max(CLAUDE.values())
        if u.get('speed') == 'fast': continue   # paid from usage credits, not from the limit
        cost = (given * p[0] + (written - hour) * p[1] + hour * p[2] + read * p[3] + out * p[4]) / 1e6
        if 'haiku-5-5' in d['model'] and given + written + read > 100_000: cost *= 5
        if u.get('inference_geo') == 'us': cost *= 1.1
        headless = d['entry'].startswith('sdk')
        events.append(dict(t=d['t'], cost=(0,) * 3 if not known else tuple(cost * f for f in HEADLESS) if headless else (cost,) * 3, tokens=tokens, unknown=0 if known else cost, label=d['model'].replace('claude-', '') + (' in claude -p or the SDK' if headless else ''), readings=[], version=d['version']))
    for n in (n for home in homes for n in lines_of(os.path.join(home, 'did-it-shrink', 'readings.jsonl'), ('_hour"', '_day"')) or []):
        readings = [(WINDOWS[k], n[k][1], n[k][0], None) for k in WINDOWS if isinstance(n.get(k), list)]
        if n.get('t', 0) >= since and readings: events.append(dict(t=n['t'], cost=(0,) * 3, tokens=0, unknown=0, label='', readings=readings, version=''))
    if found and not any(e['readings'] for e in events):
        notes.append('Claude Code: no percentages yet. Its logs only show them when you reach a limit. Run this script with --setup to note them from now on.')
    return events


# ---------- from events to windows ----------

def windows(tool, events):
    """One entry for each period between two resets of a limit: the readings, with what had been used by then."""
    events.sort(key=lambda e: e['t']); out = []
    for minutes in sorted({r[0] for e in events for r in e['readings']}):
        resets = []   # the same reset is reported a few seconds apart
        for x in sorted({r[1] for e in events for r in e['readings'] if r[0] == minutes}):
            if not resets or x - resets[-1][-1] > 600: resets.append([x])
            else: resets[-1].append(x)
        group = {x: i for i, g in enumerate(resets) for x in g}; found = {}
        for e in events:
            mine = [r for r in e['readings'] if r[0] == minutes]
            for r in mine:
                w = found.setdefault(group[r[1]], dict(tool=tool, minutes=minutes, reset=r[1], plan=r[3], own=[], readings=[]))
                w['readings'].append((e['t'], r[2])); w['plan'] = r[3] or w['plan']
            if mine: found[group[mine[0][1]]]['own'].append(e)
        lost = [e for e in events if e['tokens'] and not any(r[0] == minutes for r in e['readings'])]; times = [e['t'] for e in lost]
        for w in found.values():
            # Usage without a reading of its own belongs to the window that was running. Codex can have two accounts at once: there, start at the first reading.
            start = w['reset'] - minutes * 60 if tool == 'Claude Code' else min(t for t, _ in w['readings']); end = w['reset'] if tool == 'Claude Code' else max(t for t, _ in w['readings'])
            w['use'] = sorted(w.pop('own') + lost[bisect.bisect_left(times, start):bisect.bisect_right(times, end)], key=lambda e: e['t']); w['start'] = start
            full = next((t for t, p in w['readings'] if p >= 100), None); w['readings'] = [(t, p) for t, p in w['readings'] if p < 100 or t == full]
            if full: w['use'] = [e for e in w['use'] if e['t'] <= full]
            if tool == 'Claude Code': w['readings'].insert(0, (start - 1, 0))   # a window starts at zero
            w['points'] = max(p for _, p in w['readings']) - min(p for _, p in w['readings'])
            parts = stretches(w['readings']) if tool == 'Codex' else [w['readings']]; w['breaks'] = breaks(parts); w['away'] = sum(b[0] for b in w['breaks'])
            if w['away'] <= AWAY * w['points']: parts = [w['readings']]; w['breaks'] = []; w['away'] = 0
            times_used = [e['t'] for e in w['use']]; w['xy'] = []
            for f in range(3):
                total = [0]
                for e in w['use']: total.append(total[-1] + e['cost'][f])
                w['xy'].append([thin([(total[bisect.bisect_right(times_used, t)], p) for t, p in part]) for part in parts])
            out.append(w)
    return out


def stretches(readings):
    """The readings, cut at every break."""
    out = []
    for t, p in sorted(readings):
        if not out or t - out[-1][-1][0] >= BREAK: out.append([])
        out[-1].append((t, p))
    return out


def breaks(parts):
    """For each break the points that were added in it, and when it began and ended. They count from the highest reading before the break to the first one after it."""
    out, top = [], None
    for i, part in enumerate(parts):
        if i: out.append((max(0, part[0][1] - top), parts[i - 1][-1][0], part[0][0]))
        top = max([p for _, p in part] + ([] if top is None else [top]))
    return out


def few(found):
    """The one or two breaks that hold most of the points, if there are at least twice as many breaks. Largest first."""
    order = sorted(found, key=lambda b: -b[0]); least = max(FEW, MOST * sum(b[0] for b in order))
    return next((order[:n] for n in (1, 2) if len(order) >= 2 * n and sum(b[0] for b in order[:n]) >= least), [])


def thin(xy):
    """For each percentage only the least and the most usage matter."""
    ends = {}
    for x, p in xy: a = ends.setdefault(p, [x, x]); a[0] = min(a[0], x); a[1] = max(a[1], x)
    return sorted({(x, p) for p, a in ends.items() for x in a})


def fit(groups, slack=SLACK):
    """How much 1% buys, as (lowest, best, highest). Each group is a window, or a part of one, with its own starting point.
    Best is the line with the smallest largest error. The range is every line whose error is at most `slack` points larger."""
    groups = [g for g in groups if max(x for x, _ in g) > min(x for x, _ in g)]
    if not groups: return None
    def error(s):
        worst = 0
        for g in groups: off = [p - s * x for x, p in g]; worst = max(worst, (max(off) - min(off)) / 2)
        return worst
    low, high = 0, 4 * max((max(p for _, p in g) - min(p for _, p in g) + 2) / (max(x for x, _ in g) - min(x for x, _ in g)) for g in groups)
    for _ in range(80):
        a, b = low + (high - low) / 3, high - (high - low) / 3
        if error(a) < error(b): high = b
        else: low = a
    best = (low + high) / 2; allowed = error(best) + slack
    def edge(good, bad):
        for _ in range(50):
            m = (good + bad) / 2
            if error(m) <= allowed: good = m
            else: bad = m
        return good
    top = best * 2
    while error(top) <= allowed: top *= 2
    bottom = edge(best, 0)
    return 1 / edge(best, top), 1 / best, 1 / bottom if bottom > best / 1000 else float('inf')


def measure(tool, groups, slack=SLACK):
    size = fit(groups, slack); part = LEAST_ERROR[tool]
    return size and (min(size[0], size[1] * (1 - part)), size[1], max(size[2], size[1] * (1 + part)))


def periods(all_windows):
    """Windows of a day or longer stand alone. Shorter ones are taken together by week."""
    groups = collections.OrderedDict()
    for w in sorted(all_windows, key=lambda w: w['start']):
        day = datetime.date.fromtimestamp(w['start']); week = day - datetime.timedelta(days=day.weekday())
        groups.setdefault((w['tool'], w['minutes'], w['plan'], w['reset'] if w['minutes'] >= 1440 else str(week)), []).append(w)
    out = []
    for (tool, minutes, plan, _), ws in groups.items():
        use = [e for w in ws for e in w['use']]; tokens = sum(e['tokens'] for e in use); mix = collections.Counter()
        for e in use: mix[e['label']] += e['cost'][1]
        cost = sum(mix.values()); doubt = sum(e['unknown'] for e in use); sizes = [measure(tool, [g for w in ws for g in w['xy'][f]]) for f in range(3)] if cost else [None]
        size = (min(s[0] for s in sizes), sizes[1][1], max(s[2] for s in sizes)) if all(sizes) else None
        first = min(e['t'] for e in use) if use else ws[0]['start']
        out.append(dict(tool=tool, minutes=minutes, plan=plan, start=first, windows=len(ws), points=sum(w['points'] for w in ws), away=sum(w['away'] for w in ws), breaks=[b for w in ws for b in w['breaks']], tokens=tokens, size=size, tokens_per_point=size[1] * tokens / sum(e['cost'][0] for e in use) if size and sum(e['cost'][0] for e in use) else None,
                        mix=[(k, v / cost) for k, v in mix.most_common() if v / cost >= .01] if cost else [], unknown=sorted({e['label'] for e in use if e['unknown']}) if doubt > UNKNOWN * (cost + doubt) else [],
                        versions=sorted({e['version'] for e in use if e['version']})))
    return out


def usable(p): return p['size'] and p['points'] - p['away'] >= LEAST and not p['unknown'] and p['size'][2] != float('inf')


def compare(old, new):
    """The change in what 1% buys, as (lowest, best, highest), with a verdict."""
    a, b = old['size'], new['size']; change = b[0] / a[2] - 1, b[1] / a[1] - 1, b[2] / a[0] - 1
    if change[1] < 1 / ELSEWHERE - 1 or change[1] > ELSEWHERE - 1: return dict(change=change, verdict='used elsewhere')
    return dict(change=change, verdict='smaller' if change[2] < 0 else 'larger' if change[0] > 0 else 'no large change' if change[0] > -.3 and change[2] < .45 else 'cannot tell')


def folders(also): return [f for d in also for f in (d, os.path.join(d, '.codex'), os.path.join(d, '.claude'))]   # the folder itself, or a home folder that holds both


def examine(days=60, tools=('codex', 'claude'), now=None, also=()):
    since = (now or time.time()) - days * 86400; notes, found = [], []; also = folders(also)
    if 'codex' in tools: found += windows('Codex', read_codex(since, notes, also))
    if 'claude' in tools: found += windows('Claude Code', read_claude(since, notes, also))
    limits = collections.OrderedDict()
    for p in periods(found): limits.setdefault((p['tool'], p['minutes'], p['plan']), []).append(p)
    out = []
    for (tool, minutes, plan), ps in limits.items():
        before = None
        for p in ps:
            p['compared'] = compare(before, p) if usable(p) and before else None; p['before'] = dict(points=before['points']) if before else None
            if usable(p) and not (p['compared'] and p['compared']['verdict'] == 'used elsewhere' and p['compared']['change'][1] < 0): before = p
        out.append(dict(tool=tool, minutes=minutes, plan=plan, periods=ps, latest=next((p for p in reversed(ps) if usable(p)), None)))
    return dict(limits=out, notes=notes, prices_read=PRICES_READ, days=days)


# ---------- use elsewhere: the usage page of the account against these logs, day by day ----------
# The page counts all of the account's Codex and Work use. Its units follow the published credit rates, so without use elsewhere every day has the same number of units for each credit in the logs.

def utc_day(t): return datetime.datetime.fromtimestamp(t, datetime.timezone.utc).date()
def first_day(now): return utc_day(now) - datetime.timedelta(days=PAGE_DAYS - 1)


def by_day(days=60, now=None, also=()):
    """For each day in UTC the credits in these logs, whether a price is missing, and the points that were added in long breaks, as {limit: (points, days of the break)}."""
    now = now or time.time(); notes = []; events = read_codex(now - max(days, PAGE_DAYS + 1) * 86400, notes, folders(also)); first = first_day(now); out = {}
    entry = lambda k: out.setdefault(k, dict(credits=0, unknown=False, breaks={}))
    for e in events:
        if e['tokens'] and utc_day(e['t']) >= first: x = entry(utc_day(e['t'])); x['credits'] += e['cost'][1] / CREDIT; x['unknown'] |= bool(e['unknown'])
    for w in windows('Codex', events):
        for points, a, b in w['breaks']:
            span = [utc_day(a) + datetime.timedelta(days=i) for i in range((utc_day(b) - utc_day(a)).days + 1)]
            for k in span if points >= FEW else ():
                if k >= first: x = entry(k)['breaks']; x[w['minutes']] = max((points, span), x.get(w['minutes'], (0, [])))
    return out, notes


def read_page(words, now=None):
    """The numbers from the usage page, given as 12-08=61.5 or 2026-12-08=61.5. A day without a year is the latest one."""
    today = utc_day(now or time.time()); out = {}
    for w in words:
        m = re.fullmatch(r'(?:(\d{4})-)?(\d{1,2})-(\d{1,2})=(\d+(?:\.\d+)?)%?', w)
        try: k = m and datetime.date(int(m[1] or today.year), int(m[2]), int(m[3])); k = k.replace(year=k.year - 1) if k and k > today and not m[1] else k
        except ValueError: k = None
        if not k or k > today: raise ValueError(w)
        out[k] = float(m[4])
    return out


def elsewhere(here, page, now=None):
    """What each day of the page says about use outside these logs. Such use can only add units. So the lowest number of units per credit that two or more days share is taken as that of a day without it."""
    now = now or time.time(); most = max(page.values(), default=0); out, ratio = {}, {}
    for k, units in page.items():
        x = here.get(k, dict(credits=0, unknown=False)); end = datetime.datetime.combine(k, datetime.time(), datetime.timezone.utc).timestamp() + 86400
        if end + PAGE_DELAY > now: out[k] = ('not final', None)
        elif k < first_day(now): out[k] = ('too old', None)
        elif x['unknown']: out[k] = ('no price', None)
        elif units < TINY * most and units: out[k] = ('too small', None)
        elif not x['credits']: out[k] = ('elsewhere', 1.0) if units else ('same', 0)
        elif not units: out[k] = ('absent', None)
        else: ratio[k] = units / x['credits']
    order = sorted(ratio.values()); low = next((a for a, b in zip(order, order[1:]) if b <= a * (1 + SAME)), None); base = low and statistics.median(r for r in order if low <= r <= low * (1 + SAME))
    for k, r in ratio.items(): out[k] = ('cannot tell', None) if not base else ('elsewhere', 1 - base / r) if r > base * (1 + SAME) else ('less', None) if r < base * (1 - SAME) else ('same', 0)
    return dict(sorted(out.items()))


# ---------- words ----------

def money(x): return f'${x:,.0f}' if x >= 99.5 else f'${x:.2f}' if x >= .995 else f'${x:.3f}' if x >= .0995 else f'${x:.4f}'
def day(t): return datetime.datetime.fromtimestamp(t).strftime('%d %b %Y').lstrip('0')
def clock(t): return datetime.datetime.fromtimestamp(t).strftime('%d %b %H:%M').lstrip('0')
def limit_name(m): return {300: '5-hour limit', 10080: 'weekly limit', 43200: '30-day limit'}.get(m) or (f'{m // 1440}-day limit' if m >= 1440 else f'{m / 60:g}-hour limit')
def percent(x): return f'{abs(x):.0%} ' + ('less' if x < 0 else 'more')
def tokens_text(n): return f'{n / 1e6:.1f}M' if n >= 1e6 else f'{n / 1e3:.0f}k'


def answer(limit):
    """The first line for one limit."""
    new = limit['latest']
    if not new: return f'Not enough use yet. At least {LEAST}% of the limit must have been used between two readings.' if not any(p['unknown'] for p in limit['periods']) else 'Cannot tell: no price known for ' + ', '.join(sorted({u for p in limit['periods'] for u in p['unknown']})) + '. Look for a newer version of this tool.'
    if not new['compared']: return f'1% buys about {money(new["size"][1])} of work. There is no earlier period to compare with yet.'
    c = new['compared']; low, best, high = c['change']
    if c['verdict'] == 'used elsewhere': return f'Cannot tell. The logs of this computer show too little work for the {(new if best < 0 else new["before"])["points"]:.0f}% that was used in one of the two periods. Most of it was probably used elsewhere, for example in ChatGPT, in a chat app or on another computer.'
    span = f'between {percent(low)} and {percent(high)}'
    return {'smaller': f'SMALLER. 1% now buys {percent(best)} than in the period before ({span}).', 'larger': f'Larger. 1% now buys {percent(best)} than in the period before ({span}).',
            'no large change': f'No large cut. Measured: {percent(best)} than in the period before, and anything {span} is possible. So a cut of more than {abs(min(low, 0)):.0%} is ruled out.',
            'cannot tell': f'Cannot tell yet. The change is somewhere {span}. ' + ('It gets clearer with more use: 15% of the limit in both periods is usually enough to see a cut by half, 30% to see a cut by 30%.' if limit['tool'] == 'Codex' else 'For Claude Code, only a cut of more than about 26% can be seen at all.')}[c['verdict']]


def table(limit, last=8):
    head = ['since', '1% buys', 'range', '1% in tokens', '100% buys', 'used', 'change', 'what used it']; body = []
    for p in limit['periods'][-last:]:
        ok, c = usable(p), p['compared']; s = p['size']
        body.append([day(p['start']), money(s[1]) if ok else '-', f'{money(s[0])} to {money(s[2])}' if ok else ('no price for ' + ', '.join(p['unknown']) if p['unknown'] else 'too little use'), tokens_text(p['tokens_per_point']) if ok else '-', money(s[1] * 100) if ok else '-',
                     f'{p["points"]:.0f}%' + (f' in {p["windows"]} windows' if p['windows'] > 1 else '') + (f', {p["away"]:.0f}% of it in breaks' if p['away'] else ''), {'smaller': 'SMALLER', 'larger': 'larger', 'no large change': 'no large one', 'cannot tell': 'cannot tell', 'used elsewhere': 'used elsewhere?'}[c['verdict']] if c else '-',
                     ', '.join(f'{k} {v:.0%}' for k, v in p['mix'][:3]) or '-'])
    return head, body


def few_text(limit, times, last=8):
    """Says when most of the points from breaks came in only one or two of them. The times stay on this computer."""
    out = []
    for p in limit['periods'][-last:]:
        top = few(p['breaks'])
        if top: out.append(f'Since {day(p["start"])}, {sum(b[0] for b in top):.0f} of the {p["away"]:.0f}% in breaks came in only {len(top)} of {len(p["breaks"])} breaks' + (': ' + ' and '.join(f'{b[0]:.0f}% between {clock(b[1])} and {clock(b[2])}' for b in top) + '. What else did you use then? --elsewhere helps to find out.' if times else '.'))
    return out


def title(limit): return f'{limit["tool"]}, {limit_name(limit["minutes"])}' + (f' ({limit["plan"]} plan)' if limit['plan'] else '') + (' (experimental)' if limit['tool'] == 'Claude Code' else '')


CAREFUL = ('"Buys" means the work in the logs of this computer at official API prices. Use on other devices or in the chat apps is not in these logs and makes 1% look smaller (--also adds another computer). On some paid plans ChatGPT and Codex share one limit, so chats count too. '
           'A plan change or the end of a promotion also changes it. Rule these out before you call it a cut.')
AWAY_NOTE = '"In breaks": this part of the limit was used while Codex on this computer gave no reply for an hour or longer. It was probably used elsewhere, for example in ChatGPT, or counted late. It is left out of what 1% buys.'
HEADLESS_NOTE = 'Work through `claude -p` or the Agent SDK uses a limit up faster, by 1.8 to 2.9 times as measured by users. The range includes this.'


def report(s):
    out = []
    for limit in s['limits']:
        head, body = table(limit); wide = [max(len(str(r[i])) for r in [head] + body) for i in range(len(head))]
        out += [title(limit), '  ' + answer(limit), ''] + ['  ' + '  '.join(str(c).ljust(w) for c, w in zip(r, wide)).rstrip() for r in [head] + body] + [''] + [x for t in few_text(limit, True) for x in ('  ' + t, '')]
    if any(p['away'] for l in s['limits'] for p in l['periods']): out.append(AWAY_NOTE)
    if s['limits']: out.append(CAREFUL)
    if any('claude -p' in k for l in s['limits'] for p in l['periods'] for k, _ in p['mix']): out.append(HEADLESS_NOTE)
    return '\n'.join(out + s['notes'] or ['No Codex or Claude Code logs found.'])


def share(s):
    out = []
    for limit in s['limits']:
        head, body = table(limit); versions = [v for p in limit['periods'] for v in p['versions']]
        out += [f'**{title(limit)}:** {answer(limit)}', '', '| ' + ' | '.join(head) + ' |', '|' + ' --- |' * len(head)] + ['| ' + ' | '.join(map(str, r)) + ' |' for r in body] + [''] + [x for t in few_text(limit, False) for x in (t, '')]
        if versions: out += [f'Versions: {versions[0]}' + (f' to {versions[-1]}' if versions[-1] != versions[0] else '') + '.', '']
    if any(p['away'] for l in s['limits'] for p in l['periods'][-8:]): out += [AWAY_NOTE, '']
    out += [CAREFUL + (' ' + HEADLESS_NOTE if any('claude -p' in r for r in out) else ''), '', f'Measured with [did-it-shrink](https://github.com/pofanghsueh/did-it-shrink), prices read {s["prices_read"]}.']
    return '\n'.join(out)


HOW = ('To see whether something else used your limit, compare this with your account. In Codex in the terminal, type /usage, open "View analytics" and then the tab "Usage". Press r for 30 days, and the left arrow for earlier days. '
       'The page then shows the usage units of one day. Note them for the day you wonder about and for at least three other days with much work, and run:\n\n  python3 did_it_shrink.py --elsewhere {}\n\nwith your numbers in place of the question marks. The days on that page are in UTC too, and the last six hours can be missing.')
SAYS = {'same': 'nothing', 'absent': 'not on the page', 'less': 'page shows less', 'not final': 'page not final yet', 'too old': 'too long ago', 'no price': 'no price for a model', 'too small': 'too little use', 'cannot tell': 'cannot tell'}


def day_report(here, page=None, now=None, notes=()):
    """The table for --elsewhere, and what it means."""
    found = elsewhere(here, page, now) if page else {}; most = max((x['credits'] for x in here.values()), default=0); body = []
    for k in sorted(set(here) | set(page or ())):
        x = here.get(k, dict(credits=0, unknown=False, breaks={})); what, part = found.get(k, (None, None))
        body.append([str(k), '-' if what == 'too old' else f'{x["credits"]:,.2f}' + ('+' if x['unknown'] else '')] + ([f'{page[k]:g}' if k in page else '', '' if not what else SAYS.get(what) or ('all of it' if part == 1 else f'at least {part:.0%}')] if page else [f'{100 * x["credits"] / most:.2f}' if most else '-'])
                    + [', '.join(f'{p:.0f}% of the {limit_name(m)}' + (f' ({span[0]:%m-%d} to {span[-1]:%m-%d})' if len(span) > 1 else '') for m, (p, span) in sorted(x['breaks'].items()))])
    head = ['day (UTC)', 'credits'] + (['usage page', 'not in these logs'] if page else ['largest day = 100']) + ['came in a break']
    if not any(r[-1] for r in body): head, body = head[:-1], [r[:-1] for r in body]
    wide = [max(len(r[i]) for r in [head] + body) for i in range(len(head))]; out = ['Codex use in the logs of this computer', ''] + ['  ' + '  '.join(c.ljust(w) for c, w in zip(r, wide)).rstrip() for r in [head] + body] + ['']
    named = lambda what: [k for k, v in found.items() if v[0] == what]; days = lambda ks: ', '.join(map(str, ks))
    if not page:
        broken = sorted((k for k in here if here[k]['breaks']), key=lambda k: (-max(p for p, _ in here[k]['breaks'].values()), k)); large = sorted((k for k in here if here[k]['credits'] and not here[k]['breaks']), key=lambda k: -here[k]['credits']); some = sorted(broken[:4] + large[:4])
        return '\n'.join(out + [HOW.format(' '.join(f'{k:%m-%d}=?' for k in some) or '12-08=?')] + list(notes))
    if named('elsewhere'):
        out.append(f'The page shows more than these logs on {days(named("elsewhere"))}. So something else probably used your account: another computer, Work in ChatGPT or a cloud task. Then these days say little about the size of your limit. The usage page can show more: press g until it says Surface.')
        if any(found[k][1] < SMALL for k in named('elsewhere')): out.append(f'A share below {SMALL:.0%} is a weak sign. The page and these logs can differ a little for other reasons.')
    elif named('same') and not named('less'): out.append(f'No sign of other Codex or Work use on {days(named("same"))}. The page shows the same number of units for each credit in these logs.')
    late = [k for k in named('same') if any(all(found.get(j, ('',))[0] == 'same' for j in span) for _, span in here.get(k, {}).get('breaks', {}).values())]   # every day of the break was checked
    if late and not named('less'): out.append(f'On {days(late)}, points came in a break although these logs hold all of the Codex and Work use. So they were probably counted late or at a higher rate, or came from normal ChatGPT chats, if your plan counts these too. If they were counted late, 1% is smaller there than this tool says, because it leaves them out.')
    if named('less'): out.append(f'On {days(named("less"))} the page shows less than on other days for the same work. Either the page is not complete, or the logs hold a second account, or it is the other days that had use elsewhere. More days make this clearer.')
    if named('absent'): out.append(f'On {days(named("absent"))} the page shows nothing. The work in these logs then belongs to another account, or the page is not complete.')
    if named('cannot tell'): out.append('Cannot tell yet: no two days have the same number of units for each credit. Add more days with much work.')
    return '\n'.join(out + ['As far as we know, normal ChatGPT chats are not on that page. Use elsewhere that is the same share of every day cannot be seen. This check is new and was confirmed on one free account only.'] + list(notes))


# ---------- noting Claude Code's percentages ----------

def status_line(command):
    """Claude Code runs this after each reply. Notes the percentages if they changed, then shows the user's own status line."""
    raw = sys.stdin.read()
    try: limits = as_dict(as_dict(json.loads(raw)).get('rate_limits'))
    except ValueError: limits = {}
    now = {k: [as_dict(limits.get(k)).get('used_percentage'), as_dict(limits.get(k)).get('resets_at')] for k in WINDOWS if as_dict(limits.get(k)).get('resets_at') and as_dict(limits.get(k)).get('used_percentage') is not None}
    if now:
        try:
            path = readings_file(); last = ''
            os.makedirs(os.path.dirname(path), exist_ok=True)
            if os.path.exists(path):
                with open(path, 'rb') as f: f.seek(max(0, os.path.getsize(path) - 400)); last = f.read().decode('utf-8', 'replace').strip().split('\n')[-1]
            try: same = {k: v for k, v in json.loads(last).items() if k != 't'} == now
            except ValueError: same = False
            if not same:
                with open(path, 'a', encoding='utf-8') as f: f.write(json.dumps(dict(t=round(time.time(), 1), **now)) + '\n')
        except OSError: pass   # never break the status line
    if command: return subprocess.run(command, shell=True, input=raw, text=True).returncode
    print(' · '.join(f'{name} {now[k][0]:.0f}%' for k, name in (('five_hour', '5h'), ('seven_day', 'week')) if k in now)); return 0


def setup(on):
    path = os.path.realpath(claude_folder('settings.json')); mine = claude_folder('did-it-shrink', 'did_it_shrink.py')
    try:
        settings = {}
        if os.path.exists(path):
            with open(path, encoding='utf-8') as f: settings = json.load(f)
        if not isinstance(settings, dict) or not isinstance(settings.get('statusLine', {}), dict): raise ValueError('unexpected content')
    except (OSError, ValueError) as e: return f'Nothing changed: {path} could not be read ({e}).'
    line = settings.get('statusLine') or {}; command = line.get('command') or ''; ours = '--status-line' in command and 'did_it_shrink.py' in command
    if ours == on: return 'Nothing to change: this is already ' + ('on.' if on else 'off.')
    if on:
        os.makedirs(os.path.dirname(mine), exist_ok=True)
        if os.path.realpath(__file__) != os.path.realpath(mine): shutil.copy2(os.path.realpath(__file__), mine)   # a plugin's own folder changes with every version
        settings['statusLine'] = dict(line, type='command', command=f'python3 {shlex.quote(mine)} --status-line' + (' ' + shlex.quote(command) if command else ''))
    else:
        own = shlex.split(command); before = own[own.index('--status-line') + 1:]
        if before: settings['statusLine'] = dict(line, command=before[0])
        else: del settings['statusLine']
    kept = ''
    if os.path.exists(path): shutil.copy2(path, path + '.did-it-shrink.bak'); kept = f' The file as it was is in {path}.did-it-shrink.bak.'
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + '.tmp', 'w', encoding='utf-8') as f: json.dump(settings, f, indent=2, ensure_ascii=False); f.write('\n')
    if kept: shutil.copymode(path, path + '.tmp')
    os.replace(path + '.tmp', path)
    if not on: return 'Claude Code no longer notes your percentages.' + kept
    return 'From now on, Claude Code in the terminal notes your limit percentages after each reply, in ' + readings_file() + '.' + (' Your own status line stays as it is.' if command else ' You also see them below the message box.') + kept


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument('--share', action='store_true', help='a table to paste into an issue'); a.add_argument('--json', action='store_true'); a.add_argument('--days', type=int, default=60)
    a.add_argument('--also', action='append', default=[], metavar='DIR', help='logs of another computer')
    a.add_argument('--elsewhere', nargs='*', metavar='DAY=UNITS', help='Codex: compare days with the usage page of your account, for example 12-08=61.5 12-09=40')
    a.add_argument('--tool', choices=('codex', 'claude'), help='only this tool'); a.add_argument('--setup', action='store_true'); a.add_argument('--undo', action='store_true'); a.add_argument('--status-line', nargs='?', const='', help=argparse.SUPPRESS)
    o = a.parse_args(argv)
    if o.status_line is not None: return status_line(o.status_line)
    if o.setup or o.undo: print(setup(o.setup)); return 0
    for folder in o.also:
        if not os.path.isdir(folder): print('No such folder: ' + folder); return 2
    if o.elsewhere is not None:
        try: page = read_page(o.elsewhere)
        except ValueError as e: print(f'Not a day with its usage units: {e}. Write it like 12-08=61.5'); return 2
        here, notes = by_day(o.days, also=o.also); print(day_report(here, page, notes=notes) if here else 'No Codex logs of the last 30 days found.'); return 0 if here else 2
    s = examine(o.days, (o.tool,) if o.tool else ('codex', 'claude'), also=o.also)
    print(json.dumps(s, indent=1) if o.json else share(s) if o.share else report(s))
    return 0 if s['limits'] else 2


if __name__ == '__main__': sys.exit(main())
