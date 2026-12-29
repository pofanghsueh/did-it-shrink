"""Tests with made-up logs. No account is needed."""
import contextlib, io, json, os, subprocess, sys, tempfile, time, unittest
from pathlib import Path

SCRIPT = Path(__file__).parent.parent / 'skills' / 'did-it-shrink' / 'scripts' / 'did_it_shrink.py'
sys.path.insert(0, str(SCRIPT.parent))
import did_it_shrink as d

NOW = 1_798_000_000; HOUR, DAY, WEEK = 3600, 86400, 604800


def stamp(t): return time.strftime('%Y-%m-%dT%H:%M:%S', time.gmtime(t)) + f'.{int(t * 1000) % 1000:03d}Z'


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); root = Path(self.tmp.name); self.codex, self.claude = root / 'codex', root / 'claude'; self.old = dict(os.environ); self.n = 0
        os.environ.update(CODEX_HOME=str(self.codex), CLAUDE_CONFIG_DIR=str(self.claude))

    def tearDown(self): os.environ.clear(); os.environ.update(self.old); self.tmp.cleanup()

    def log(self, path, records):
        path.parent.mkdir(parents=True, exist_ok=True); path.write_text(''.join(json.dumps(r) + '\n' for r in records)); os.utime(path, (NOW, NOW))

    # Codex. `size` is the number of credits that 1% buys; every reply uses 0.5% of that.
    def codex_log(self, start, reset, size, to, model='gpt-6-luna', speed=None, minutes=10080, name=None, plan='plus', frm=0, gap=60, extra=None, step=.5):
        rate = d.CODEX.get(model, (100, 10, 500)); factor = d.SPEED.get(speed, {}).get(model, 1); out = [dict(timestamp=stamp(start), type='session_meta', payload=dict(cli_version='0.180.0', cwd='/Users/secret/project')), dict(timestamp=stamp(start), type='turn_context', payload=dict(model=model))]
        if speed: out.append(dict(timestamp=stamp(start), type='event_msg', payload=dict(type='thread_settings_applied', thread_settings=dict(model=model, service_tier=speed))))
        total, used, t = 0, frm, start
        while used < to:
            t += gap; used += step; tokens = round(size * step * 1e6 / factor / (rate[0] * .1 + rate[1] * .85 + rate[2] * .05)); fresh, cached, o = round(tokens * .1), round(tokens * .85), round(tokens * .05); total += fresh + cached + o
            limits = dict(limit_id='codex', plan_type=plan, primary=dict(used_percent=float(int(used)), window_minutes=minutes, resets_at=reset + (len(out) % 3)), secondary=extra and dict(extra, used_percent=float(int(used * extra['times']))))
            out.append(dict(timestamp=stamp(t), type='event_msg', payload=dict(type='token_count', info=dict(total_token_usage=dict(total_tokens=total), last_token_usage=dict(input_tokens=fresh + cached, cached_input_tokens=cached, output_tokens=o)), rate_limits=limits)))
        self.n += 1; self.log(self.codex / 'sessions' / '2026' / f'rollout-{name or self.n}.jsonl', out); return out

    # Claude Code. `size` is the number of dollars that 1% buys.
    def claude_log(self, start, reset, size, to, entry='cli', factor=1, hit=True, model='claude-opus-5-5', kind='five_hour', more=None, name=None):
        out, t = [], start
        for i in range(int(to)):
            t += 60; cost = size / factor; u = dict(input_tokens=0, output_tokens=round(cost * .5 / 20 * 1e6), cache_read_input_tokens=round(cost * .5 / .2 * 1e6)); self.n += 1
            line = dict(type='assistant', timestamp=stamp(t), entrypoint=entry, version='2.1.350', cwd='/Users/secret', message=dict(id=f'm{self.n}', model=model, usage=dict(u, **(more or {}))))
            out += [dict(line, message=dict(line['message'], usage=dict(u, output_tokens=1))), line]   # one reply, two lines
        if hit: out.append(dict(type='assistant', timestamp=stamp(t + 1), isApiErrorMessage=True, message=dict(model='<synthetic>', usage=dict(input_tokens=0)), quotaLimits=dict(status='rejected', rateLimitType=kind, resetsAt=reset)))
        self.n += 1; self.log(self.claude / 'projects' / '-p' / f'{name or self.n}.jsonl', out); return out

    def look(self, **k): return d.examine(now=NOW, **k)

    def only(self, minutes=None):
        found = [l for l in self.look()['limits'] if minutes in (None, l['minutes'])]; self.assertEqual(len(found), 1); return found[0]


class Codex(Case):
    def two_weeks(self, second, to=40, **k):
        self.codex_log(NOW - 2 * WEEK, NOW - WEEK, 10, 60); self.codex_log(NOW - WEEK + HOUR, NOW + HOUR, second, to, **k); return self.only()

    def test_known_size_is_found(self):
        self.codex_log(NOW - WEEK, NOW, 10, 60); low, best, high = self.only()['latest']['size']
        self.assertAlmostEqual(best, 10 * d.CREDIT, delta=.02); self.assertTrue(low < 10 * d.CREDIT < high); self.assertLess(high / low, 1.12)

    def test_same_limit(self): self.assertEqual(self.two_weeks(10)['latest']['compared']['verdict'], 'no large change')

    def test_half_the_limit(self):
        c = self.two_weeks(5)['latest']['compared']; self.assertEqual(c['verdict'], 'smaller'); self.assertAlmostEqual(c['change'][1], -.5, delta=.04)

    def test_use_outside_the_logs_is_not_called_a_cut(self):
        """A Plus user in openai/codex#68137: 815k tokens for 1%, then 4k. Most of the limit went to ChatGPT."""
        l = self.two_weeks(.1); self.assertEqual(l['latest']['compared']['verdict'], 'used elsewhere'); text = d.report(self.look()); self.assertIn('used elsewhere', text); self.assertNotIn('SMALLER', text)

    def test_a_period_used_elsewhere_is_no_measure_for_the_next(self):
        self.codex_log(NOW - 3 * WEEK, NOW - 2 * WEEK, 10, 60); self.codex_log(NOW - 2 * WEEK + HOUR, NOW - WEEK + HOUR, .1, 60); self.codex_log(NOW - WEEK + 2 * HOUR, NOW + 2 * HOUR, 5, 60)
        self.assertEqual([p['compared'] and p['compared']['verdict'] for p in self.only()['periods']], [None, 'used elsewhere', 'smaller'])

    def with_breaks(self, size, added, to=40, days=0):
        """Every 10 points of Codex use a break of three hours, in which `added` points are used elsewhere."""
        start, used = NOW - WEEK + HOUR + days * DAY, 0
        for i in range(to // 10):
            self.codex_log(start + i * 6 * HOUR, NOW + HOUR, size, used + 10, frm=used, name=f'{days}-{i}'); used += 10 + added

    def test_points_added_in_breaks_are_not_called_a_cut(self):
        """Asked by pshlos46 in openai/codex#68137: how much does the first reading after a long break change?"""
        self.codex_log(NOW - 2 * WEEK, NOW - WEEK, 10, 60); self.with_breaks(10, 6); l = self.only(); p = l['latest']
        self.assertEqual(p['compared']['verdict'], 'no large change'); self.assertAlmostEqual(p['size'][1], 10 * d.CREDIT, delta=.04); self.assertAlmostEqual(p['away'], 18, delta=2); self.assertIn('of it in breaks', d.report(self.look())); self.assertIn('counted late', d.share(self.look()))

    def test_one_or_two_breaks_with_most_of_the_points_are_named(self):
        """Asked by pshlos46 in openai/codex#68137: 33 of 35 points came in only two of the breaks."""
        start, used = NOW - WEEK + HOUR, 0
        for i, added in enumerate([16, 1, 17, 0, 1, 0]): self.codex_log(start + i * 6 * HOUR, NOW + HOUR, 10, used + 8, frm=used, name=f'few-{i}'); used += 8 + added
        p = self.only()['latest']; self.assertEqual(len(p['breaks']), 5); top = d.few(p['breaks']); self.assertEqual(len(top), 2); self.assertGreaterEqual(top[0][0], top[1][0]); self.assertAlmostEqual(sum(b[0] for b in top), 33, delta=2)
        text, shared = d.report(self.look()), d.share(self.look()); self.assertIn('came in only 2 of 5 breaks', text); self.assertIn(d.clock(top[0][1]), text); self.assertIn('What else did you use then?', text)
        self.assertIn('came in only 2 of 5 breaks', shared)
        for b in p['breaks']: self.assertNotIn(d.clock(b[1]), shared); self.assertNotIn(d.clock(b[2]), shared)

    def test_points_spread_over_the_breaks_are_not_called_few(self): self.with_breaks(10, 6); self.assertNotIn('came in only', d.report(self.look()))

    def test_few(self):
        f = lambda *points: [b[0] for b in d.few([(x, 0, 0) for x in points])]
        self.assertEqual(f(), []); self.assertEqual(f(0, 0, 0), []); self.assertEqual(f(4, 0), []); self.assertEqual(f(9), []); self.assertEqual(f(9, 9), []); self.assertEqual(f(9, 0), [9]); self.assertEqual(f(9, 8, 0), []); self.assertEqual(f(16, 1, 17, 0, 1), [17, 16]); self.assertEqual(f(5, 5, 5, 5, 5), [])

    def test_a_cut_is_seen_in_spite_of_breaks(self):
        self.codex_log(NOW - 2 * WEEK, NOW - WEEK, 10, 60); self.with_breaks(5, 6); self.assertEqual(self.only()['latest']['compared']['verdict'], 'smaller')

    def test_breaks_without_use_elsewhere_change_nothing(self):
        self.with_breaks(10, 0); p = self.only()['latest']; self.assertEqual(p['away'], 0); self.assertAlmostEqual(p['size'][1], 10 * d.CREDIT, delta=.02); self.assertNotIn('in breaks', d.report(self.look()))

    def test_use_that_is_nearly_all_in_breaks_gives_no_verdict(self):
        self.codex_log(NOW - 2 * WEEK, NOW - WEEK, 10, 60)
        for i in range(4): self.codex_log(NOW - WEEK + HOUR + i * 6 * HOUR, NOW + HOUR, 10, 12 * i + 1, frm=12 * i, name=f'x{i}')
        self.assertIsNone(self.only()['periods'][-1]['compared'])

    def test_larger_limit(self): self.assertEqual(self.two_weeks(15)['latest']['compared']['verdict'], 'larger')

    def test_little_use_gives_no_verdict(self):
        l = self.two_weeks(5, to=6); self.assertIsNone(l['periods'][-1]['compared']); self.assertIn('no earlier period', d.answer(l))

    def test_small_change_with_little_use_is_not_called_a_cut(self): self.assertNotEqual(self.two_weeks(9, to=12)['latest']['compared']['verdict'], 'smaller')

    def test_a_cheaper_model_is_not_a_larger_limit(self): self.assertEqual(self.two_weeks(10, model='gpt-6.2-sol')['latest']['compared']['verdict'], 'no large change')

    def test_higher_speed_is_not_a_smaller_limit(self):
        l = self.two_weeks(10, speed='fast'); self.assertEqual(l['latest']['compared']['verdict'], 'no large change'); self.assertEqual(l['latest']['mix'][0][0], 'gpt-6-luna (fast)')

    def test_unknown_model_gives_no_verdict(self):
        l = self.two_weeks(10, model='gpt-9-nova'); self.assertEqual(l['periods'][-1]['unknown'], ['gpt-9-nova']); self.assertIsNone(l['periods'][-1]['compared']); self.assertIn('no price for gpt-9-nova', '\n'.join(map(str, d.table(l)[1])))

    def test_part_of_the_use_without_a_price_gives_no_verdict(self):
        self.codex_log(NOW - 2 * WEEK, NOW - WEEK, 10, 60); self.codex_log(NOW - WEEK + HOUR, NOW + HOUR, 10, 30); self.codex_log(NOW - WEEK + 3 * HOUR, NOW + HOUR, 10, 60, model='gpt-9-nova', frm=30)
        l = self.only(); self.assertTrue(l['periods'][-1]['size']); self.assertIsNone(l['periods'][-1]['compared']); self.assertEqual(l['periods'][-1]['unknown'], ['gpt-9-nova'])

    def test_a_small_cut_is_not_called_the_same(self):
        l = self.two_weeks(9.4, to=30); self.assertEqual(l['latest']['compared']['verdict'], 'no large change'); self.assertIn('ruled out', d.answer(l)); self.assertLess(l["latest"]["compared"]["change"][0], -.08)

    def test_copied_records_count_once(self):
        records = self.codex_log(NOW - WEEK, NOW, 10, 60, name='parent'); self.log(self.codex / 'sessions' / '2026' / 'rollout-zchild.jsonl', records)
        self.assertAlmostEqual(self.only()['latest']['size'][1], 10 * d.CREDIT, delta=.02)

    def test_two_accounts_at_the_same_time(self):
        self.codex_log(NOW - 5 * DAY, NOW + DAY, 10, 40); self.codex_log(NOW - 5 * DAY + 30, NOW + 2 * DAY, 10, 40)
        for p in self.only()['periods']: self.assertAlmostEqual(p['size'][1], 10 * d.CREDIT, delta=.02)

    def test_two_limits_in_one_reply(self):
        self.codex_log(NOW - 5 * HOUR, NOW, 2, 80, minutes=300, extra=dict(window_minutes=10080, resets_at=NOW + DAY, times=.2))
        sizes = {l['minutes']: l['latest']['size'][1] for l in self.look()['limits']}; self.assertAlmostEqual(sizes[300], 2 * d.CREDIT, delta=.005); self.assertAlmostEqual(sizes[10080], 10 * d.CREDIT, delta=.04)

    def test_other_plan_is_not_compared(self):
        self.codex_log(NOW - 2 * WEEK, NOW - WEEK, 10, 60, plan='pro'); self.codex_log(NOW - WEEK + HOUR, NOW + HOUR, 2, 60, plan='plus'); self.assertTrue(all(p['compared'] is None for l in self.look()['limits'] for p in l['periods']))

    def real_report(self, first, second):
        """The readings published in openai/codex#68137: tokens at 5%, 10% and 12% of two weekly limits, and the mix of tokens at 12%."""
        for start, readings, (fresh, cached, out) in ((first, (85_725_227, 177_859_313, 223_200_960), (2_490_181, 220_337_152, 373_627)), (second, (42_960_848, 100_899_732, 109_087_899), (1_169_717, 107_752_296, 165_886))):
            records, before, whole = [dict(timestamp=stamp(start), type='turn_context', payload=dict(model='gpt-6.3-astra'))], 0, fresh + cached + out
            for i, (percent, total) in enumerate(zip((0, 5, 10, 12), (0, *readings))):
                part = (total - before) / whole; before = total; use = dict(input_tokens=round((fresh + cached) * part), cached_input_tokens=round(cached * part), output_tokens=round(out * part))
                records.append(dict(timestamp=stamp(start + i * HOUR / 2), type='event_msg', payload=dict(type='token_count', info=dict(total_token_usage=dict(total_tokens=total), last_token_usage=use), rate_limits=dict(limit_id='codex', plan_type='prolite', primary=dict(used_percent=percent, window_minutes=10080, resets_at=start + WEEK)))))
            self.n += 1; self.log(self.codex / 'sessions' / '2026' / f'rollout-real-{self.n}.jsonl', records)

    def test_numbers_of_a_real_report(self):
        """The reporter worked out 3,075 and 1,477 credits by hand, 52% less."""
        self.real_report(NOW - 5 * DAY, NOW - DAY); got = self.only()['latest']; self.assertEqual(got['compared']['verdict'], 'smaller'); self.assertAlmostEqual(got['compared']['change'][1], -.52, delta=.04)
        self.assertAlmostEqual(self.only()['periods'][0]['size'][1], 3075.03 / 12 * d.CREDIT, delta=.6)

    def test_numbers_of_a_second_real_report(self):
        """A Plus user in openai/codex#68137: tokens for the first 30% of three weekly limits. They worked out about 78% less from the first to the last."""
        for i, (given, cached, out) in enumerate(((117_502_158, 116_108_928, 265_665), (91_584_215, 90_212_206, 222_959), (22_635_876, 22_263_172, 72_168))):
            start = NOW - (3 - i) * WEEK; records = [dict(timestamp=stamp(start), type='turn_context', payload=dict(model='gpt-6.2-sol'))]
            for percent, use in ((0, (0, 0, 0)), (30, (given, cached, out))):
                records.append(dict(timestamp=stamp(start + percent * 60), type='event_msg', payload=dict(type='token_count', info=dict(total_token_usage=dict(total_tokens=use[0] + use[2]), last_token_usage=dict(input_tokens=use[0], cached_input_tokens=use[1], output_tokens=use[2])), rate_limits=dict(limit_id='codex', plan_type='plus', primary=dict(used_percent=percent, window_minutes=10080, resets_at=start + WEEK)))))
            self.log(self.codex / 'sessions' / '2026' / f'rollout-plus-{i}.jsonl', records)
        first, second, last = self.only()['periods']; self.assertAlmostEqual(last['size'][1] / first['size'][1] - 1, -.78, delta=.01); self.assertEqual(last['compared']['verdict'], 'smaller')

    def test_broken_and_empty_logs(self):
        self.assertEqual(self.look()['limits'], []); path = self.codex / 'sessions' / 'rollout-x.jsonl'; path.parent.mkdir(parents=True); path.write_text('{"type":"token_count"\n[1]\n{"payload":null,"type":"turn_context"}\n{"timestamp":"2026-12-20T00:00:00Z","payload":{"type":"token_count","info":null,"rate_limits":null}}\n'); os.utime(path, (NOW, NOW)); self.assertEqual(self.look()['limits'], [])


class Elsewhere(Case):
    """The usage page of Codex against the logs. Its units follow the credit rates: on a real account two days were 100 and 8.36, and their credits 7.35 and 0.61."""
    FIRST = 1_797_984_000 - 10 * DAY   # midnight in UTC, ten days before the day of NOW

    def days(self, *credits, **k):
        """One log for each day. `credits` are the credits of the days, from the first one on."""
        for i, c in enumerate(credits): self.codex_log(self.FIRST + i * DAY + 3 * HOUR, NOW + WEEK, 1, c, name=f'day-{i}', minutes=43200, **k)
        return [d.utc_day(self.FIRST + i * DAY) for i in range(len(credits))]

    def check(self, page):
        here, notes = d.by_day(now=NOW); return {k: v for k, v in d.elsewhere(here, page, NOW).items()}, d.day_report(here, page, NOW, notes)

    def test_credits_are_counted_by_day_in_utc(self):
        days = self.days(20, 5); here, _ = d.by_day(now=NOW); self.assertEqual(sorted(here), days); self.assertAlmostEqual(here[days[0]]['credits'], 20, delta=.1); self.assertAlmostEqual(here[days[1]]['credits'], 5, delta=.1)
        self.codex_log(NOW - 40 * DAY, NOW + WEEK, 1, 9, name='old', minutes=43200); self.assertEqual(sorted(d.by_day(now=NOW)[0]), days)

    def test_no_use_elsewhere(self):
        a, b, c = self.days(20, 5, 11); found, text = self.check({a: 100, b: 25, c: 55}); self.assertEqual({v[0] for v in found.values()}, {'same'}); self.assertIn('No sign of other Codex or Work use', text)

    def test_the_share_from_elsewhere_is_found(self):
        a, b, c = self.days(20, 5, 11); found, text = self.check({a: 40, b: 100, c: 22}); self.assertEqual(found[b][0], 'elsewhere'); self.assertAlmostEqual(found[b][1], .9, delta=.01); self.assertEqual(found[a][0], 'same'); self.assertIn('at least 90%', text); self.assertIn(f'more than these logs on {b}.', text); self.assertNotIn('weak sign', text); self.assertIn('weak sign', self.check({a: 100, b: 27.5, c: 55})[1])

    def test_a_day_that_is_not_in_the_logs(self):
        a, b = self.days(20, 5); other = d.utc_day(self.FIRST + 4 * DAY); found, text = self.check({a: 100, b: 25, other: 30}); self.assertEqual(found[other], ('elsewhere', 1.0)); self.assertIn('all of it', text)

    def test_two_days_that_differ_give_no_answer(self):
        a, b = self.days(20, 5); found, text = self.check({a: 100, b: 60}); self.assertEqual({v[0] for v in found.values()}, {'cannot tell'}); self.assertIn('Cannot tell yet', text); self.assertNotIn('No sign', text)

    def test_a_page_that_is_not_complete_is_no_sign_of_use_elsewhere(self):
        a, b, c = self.days(20, 5, 11); found, text = self.check({a: 100, b: 10, c: 55}); self.assertEqual([found[k][0] for k in (a, b, c)], ['same', 'less', 'same']); self.assertNotIn('No sign', text); self.assertIn('not complete', text)
        found, text = self.check({a: 100, b: 0, c: 55}); self.assertEqual(found[b][0], 'absent'); self.assertIn('another account', text); self.assertIn('No sign', text)

    def test_days_that_cannot_be_compared(self):
        a, b, c = self.days(20, 5, 11); today = d.utc_day(NOW); found, _ = self.check({a: 100, b: .5, c: 55, today: 3}); self.assertEqual(found[b][0], 'too small'); self.assertEqual(found[today][0], 'not final')
        self.codex_log(self.FIRST + 5 * DAY, NOW + WEEK, 1, 9, model='gpt-99', name='new', minutes=43200); k = d.utc_day(self.FIRST + 5 * DAY); self.assertEqual(self.check({a: 100, c: 55, k: 90})[0][k][0], 'no price')

    def test_points_in_a_break_are_shown_with_their_day(self):
        """Asked by pshlos46 in openai/codex#68137: two breaks with 16 and 17 points, but the usage page showed almost only the desktop app."""
        used, t = 0, self.FIRST + 2 * HOUR
        for i, added in enumerate([0, 16, 0]): self.codex_log(t + i * DAY, NOW + HOUR, 1, used + 9, frm=used, name=f'b{i}'); self.codex_log(t + i * DAY + 4 * HOUR, NOW + HOUR, 1, used + added + 18, frm=used + added + 9, name=f'c{i}'); used += added + 18
        here, _ = d.by_day(now=NOW); k = [d.utc_day(self.FIRST + i * DAY) for i in range(3)]; self.assertEqual(sorted(x for x in here if here[x]['breaks']), [k[1]]); self.assertAlmostEqual(here[k[1]]['breaks'][10080][0], 16, delta=1)
        text = self.check({k[0]: 100, k[1]: 100, k[2]: 100})[1]; self.assertIn('of the weekly limit', text); self.assertIn('counted late', text); self.assertNotIn('counted late', self.check({k[0]: 50, k[1]: 100, k[2]: 50})[1])
        self.assertIn(f'{k[1]:%m-%d}=?', d.day_report(here))

    def test_a_break_over_midnight_counts_as_own_use_only_if_both_days_were_checked(self):
        evening = self.FIRST + DAY + 20 * HOUR; self.codex_log(self.FIRST + 2 * HOUR, NOW + HOUR, 1, 9, name='a'); self.codex_log(evening, NOW + HOUR, 1, 18, frm=9, name='b'); self.codex_log(evening + 10 * HOUR, NOW + HOUR, 1, 43, frm=34, name='c')
        a, b, c = [d.utc_day(self.FIRST + i * DAY) for i in range(3)]; here, _ = d.by_day(now=NOW); self.assertEqual(here[b]['breaks'][10080][1], [b, c]); self.assertIn(f'({b:%m-%d} to {c:%m-%d})', d.day_report(here)); self.assertIn(f'{c:%m-%d}=?', d.day_report(here))
        self.assertNotIn('counted late', self.check({a: 50, b: 50})[1]); self.assertNotIn('counted late', self.check({a: 50, b: 50, c: 100})[1]); self.assertIn('counted late', self.check({a: 50, b: 50, c: 50})[1])

    def test_a_day_before_the_last_thirty_is_not_called_use_elsewhere(self):
        a, b = self.days(20, 5); old = d.utc_day(NOW - 30 * DAY); found, text = self.check({a: 100, b: 25, old: 50}); self.assertEqual(found[old][0], 'too old'); self.assertNotIn('all of it', text); self.assertIn('No sign', text)
        self.assertEqual(self.check({a: 100, b: 25, d.utc_day(NOW - 29 * DAY): 50})[0][d.utc_day(NOW - 29 * DAY)], ('elsewhere', 1.0))

    def test_numbers_from_the_page(self):
        day = d.datetime.date; self.assertEqual(d.read_page(['12-08=61.5', '2026-12-09=7'], NOW), {day(2026, 12, 8): 61.5, day(2026, 12, 9): 7}); self.assertEqual(list(d.read_page(['12-31=1'], NOW)), [day(2025, 12, 31)]); self.assertEqual(d.read_page(['12-08=30%'], NOW), {day(2026, 12, 8): 30})
        for bad in ('12-08', '12-08=?', '13-40=2', '02-30=1', '2027-12-01=1', '12-08=-3', '12-08=1,5'): self.assertRaises(ValueError, d.read_page, [bad], NOW)

    def test_command(self):
        env = dict(os.environ); run = lambda *a: subprocess.run([sys.executable, str(SCRIPT), '--elsewhere', *a], capture_output=True, text=True, env=env)
        self.assertEqual(run().returncode, 2); now = int(time.time()); self.codex_log(now - 2 * DAY, now + WEEK, 1, 9); os.utime(self.codex / 'sessions' / '2026' / 'rollout-1.jsonl')
        got = run(); self.assertEqual(got.returncode, 0); self.assertIn('/usage', got.stdout); self.assertIn('=?', got.stdout); self.assertNotIn('secret', got.stdout); bad = run('12-08=?'); self.assertEqual(bad.returncode, 2); self.assertIn('Write it like', bad.stdout)


class Claude(Case):
    def test_reached_limits_are_enough(self):
        for week, size in ((3, .4), (1, .4)):
            for i in range(3): self.claude_log(NOW - week * WEEK + i * DAY, NOW - week * WEEK + i * DAY + 5 * HOUR, size, 100)
        l = self.only(300); self.assertEqual(l['latest']['windows'], 3); self.assertAlmostEqual(l['latest']['size'][1], .4, delta=.01); self.assertEqual(l['latest']['compared']['verdict'], 'no large change')

    def test_a_small_difference_is_not_called_a_cut(self):
        for week, size in ((3, .54), (1, .45)): self.claude_log(NOW - week * WEEK, NOW - week * WEEK + 5 * HOUR, size, 100)
        self.assertEqual(self.only(300)['latest']['compared']['verdict'], 'cannot tell'); self.assertIn('more than about 26%', d.report(self.look()))

    def test_half_the_limit(self):
        for week, size in ((3, .4), (1, .2)): self.claude_log(NOW - week * WEEK, NOW - week * WEEK + 5 * HOUR, size, 100)
        self.assertEqual(self.only(300)['latest']['compared']['verdict'], 'smaller')

    def test_a_move_to_headless_is_not_called_a_cut(self):
        for factor in (1.8, 2.4, 2.9):
            self.tearDown(); self.setUp(); self.claude_log(NOW - 3 * WEEK, NOW - 3 * WEEK + 5 * HOUR, .4, 100); self.claude_log(NOW - WEEK, NOW - WEEK + 5 * HOUR, .4, 100, entry='sdk-cli', factor=factor)
            c = self.only(300)['latest']['compared']; self.assertNotIn(c['verdict'], ('smaller', 'larger')); self.assertIn('claude -p', d.report(self.look()))

    def test_fast_mode_is_left_out_and_long_haiku_prompts_cost_more(self):
        self.claude_log(NOW - WEEK, NOW - WEEK + 5 * HOUR, .4, 100); self.claude_log(NOW - WEEK, 0, .4, 50, hit=False, more=dict(speed='fast')); self.assertAlmostEqual(self.only(300)['latest']['size'][1], .4, delta=.01)
        self.log(self.claude / 'projects' / '-p' / 'h.jsonl', [dict(type='assistant', timestamp=stamp(NOW - 9 * DAY), message=dict(id=f'h{n}', model='claude-haiku-5-5-20261001', usage=dict(input_tokens=n))) for n in (100_000, 100_001)])
        small, big = sorted(e['cost'][0] for e in d.read_claude(0, []) if 'haiku' in e['label']); self.assertAlmostEqual(small, .01); self.assertAlmostEqual(big, .05, places=5)

    def test_noted_percentages(self):
        self.claude_log(NOW - DAY, 0, .4, 50, hit=False)
        for i in range(0, 51, 5): self.line(dict(five_hour=dict(used_percentage=i, resets_at=NOW - DAY + 5 * HOUR)), t=NOW - DAY + i * 60 + 1)
        self.assertAlmostEqual(self.only()['latest']['size'][1], .4, delta=.02)

    def line(self, limits, command='', t=None):
        old, out = (sys.stdin, d.time.time), io.StringIO(); sys.stdin = io.StringIO(json.dumps(dict(rate_limits=limits)))
        try:
            if t: d.time.time = lambda: t
            with contextlib.redirect_stdout(out): d.status_line(command)
        finally: sys.stdin, d.time.time = old
        return out.getvalue()

    def test_status_line_notes_only_changes(self):
        now = dict(five_hour=dict(used_percentage=23.4, resets_at=9), seven_day=dict(used_percentage=41, resets_at=99)); self.assertEqual(self.line(now), '5h 23% · week 41%\n'); self.line(now); now['five_hour']['used_percentage'] = 24; self.line(now); self.line({})
        self.assertEqual(len(Path(d.readings_file()).read_text().splitlines()), 2)

    def test_setup_and_undo_leave_everything_else_alone(self):
        path = self.claude / 'settings.json'; path.parent.mkdir(parents=True)
        for before in ({'model': 'opus', 'note': '額度'}, {'model': 'opus', 'statusLine': {'type': 'command', 'command': "jq -r '.model.display_name' | sed \"s/x y/z/\"", 'padding': 2}}):
            path.write_text(json.dumps(before)); d.setup(True); after = json.loads(path.read_text()); self.assertIn('--status-line', after['statusLine']['command']); self.assertEqual(after['model'], 'opus'); self.assertIn('already on', d.setup(True))
            raw = json.dumps(dict(model=dict(display_name='x y'), rate_limits=dict(five_hour=dict(used_percentage=5, resets_at=9)))); got = subprocess.run(after['statusLine']['command'], shell=True, input=raw, capture_output=True, text=True); self.assertEqual(got.returncode, 0, got.stderr)
            if 'statusLine' not in before: self.assertEqual(got.stdout, '5h 5%\n')
            d.setup(False); self.assertEqual(json.loads(path.read_text()), before)
        path.write_text('{broken'); self.assertIn('Nothing changed', d.setup(True)); self.assertEqual(path.read_text(), '{broken')

    def test_own_status_line_still_shows(self):
        raw = json.dumps(dict(rate_limits=dict(five_hour=dict(used_percentage=5, resets_at=9)))); got = subprocess.run([sys.executable, str(SCRIPT), '--status-line', "tr a-z A-Z | cut -c1-14"], input=raw, capture_output=True, text=True); self.assertEqual(got.stdout, '{"RATE_LIMITS"\n')

    def test_hint_without_percentages(self): self.claude_log(NOW - DAY, 0, .4, 5, hit=False); self.assertIn('--setup', d.report(self.look()))


class TwoComputers(Case):
    def test_logs_of_another_computer(self):
        half = NOW - WEEK + HOUR, NOW + HOUR; self.codex_log(NOW - 2 * WEEK, NOW - WEEK, 10, 60); self.codex_log(*half, 5, 60); self.assertEqual(self.only()['latest']['compared']['verdict'], 'smaller')   # half of the use was elsewhere
        records = next(self.codex.rglob('rollout-2.jsonl')); other = Path(self.tmp.name) / 'laptop'; copy = other / '.codex' / 'sessions' / '2026' / 'rollout-other.jsonl'; copy.parent.mkdir(parents=True)
        copy.write_text(''.join(json.dumps(dict(json.loads(l), timestamp=json.loads(l)['timestamp'].replace('.000Z', '.500Z'))) + '\n' for l in records.read_text().splitlines())); os.utime(copy, (NOW, NOW))
        for folder in (other, other / '.codex'): self.assertEqual(self.look(also=[str(folder)])['limits'][0]['latest']['compared']['verdict'], 'no large change')
        self.assertEqual(self.look(also=[str(self.codex)])['limits'][0]['latest']['compared']['verdict'], 'smaller')   # the same logs twice change nothing

    def test_claude_logs_and_notes_of_another_computer(self):
        self.claude_log(NOW - DAY, 0, .2, 50, hit=False); mine, other = self.claude, Path(self.tmp.name) / 'laptop' / '.claude'; self.claude = other; self.claude_log(NOW - DAY, 0, .2, 50, hit=False); self.claude = mine
        notes = other / 'did-it-shrink' / 'readings.jsonl'; notes.parent.mkdir(); notes.write_text(''.join(json.dumps(dict(t=NOW - DAY + i * 60 + 1, five_hour=[i, NOW - DAY + 5 * HOUR])) + '\n' for i in range(0, 51, 5)))
        self.assertEqual(self.look()['limits'], []); self.assertAlmostEqual(self.look(also=[str(other)])['limits'][0]['latest']['size'][1], .4, delta=.02)


class Output(Case):
    def test_shared_table_has_no_private_data_and_exit_codes(self):
        env = dict(os.environ); run = lambda *a: subprocess.run([sys.executable, str(SCRIPT), '--days', '99999', *a], capture_output=True, text=True, env=env)
        self.assertEqual(run().returncode, 2); self.codex_log(NOW - 2 * WEEK, NOW - WEEK, 10, 60); self.assertEqual(run().returncode, 0); self.codex_log(NOW - WEEK + HOUR, NOW + HOUR, 5, 60)
        got = run('--share'); self.assertEqual(got.returncode, 0); self.assertNotIn('secret', got.stdout); self.assertNotIn(self.tmp.name, got.stdout); self.assertIn('SMALLER', got.stdout); self.assertIn('0.180.0', got.stdout)
        self.assertEqual(json.loads(run('--json').stdout)['limits'][0]['latest']['compared']['verdict'], 'smaller'); self.assertEqual(run('--tool', 'claude').returncode, 2); self.assertIn('No such folder', run('--also', '/no/such').stdout)


if __name__ == '__main__': unittest.main()
