# Did it shrink?

**Shows how much work 1% of your Codex or Claude Code limit buys, and whether that got smaller.** Claude Code support is experimental. [中文](README.zh-TW.md)

**Early version.** So far it was tested on two free Codex accounts and one Claude Pro account. If you have a paid Codex plan or Claude Max, [open an issue](https://github.com/pofanghsueh/did-it-shrink/issues/new) with the output of `--share`. That helps most.

Many people feel that their limit runs out faster than before, and count tokens by hand to find out ([claude-code#97074](https://github.com/anthropics/claude-code/issues/97074), [codex#68137](https://github.com/openai/codex/issues/68137)). This does it for you, from logs that are already on your computer. With the figures from codex#68137 it says:

```
Codex, weekly limit (prolite plan)
  SMALLER. 1% now buys 50% less than in the period before (between 68% less and 22% less).

  since        1% buys  range            1% in tokens  100% buys  used  change   what used it
  12 Dec 2026  $10.25   $8.52 to $12.86  18.6M         $1,025     12%   -        gpt-6.3-astra 100%
  15 Dec 2026  $5.12    $4.16 to $6.66   9.4M          $512       12%   SMALLER  gpt-6.3-astra 100%
```

In this case the limit was reset early, after three days, so the two weeks start close together. The reporter worked out 52% less by hand.

**The dollars are not what you pay.** They are what the same tokens would cost through the API. That makes a week of small, cheap requests comparable with a week of large ones. A subscription can buy far more than it costs.

It takes about a second and sends nothing.

## Use it

One file, Python 3.9 or newer, nothing to install:

```
curl -O https://raw.githubusercontent.com/pofanghsueh/did-it-shrink/main/skills/did-it-shrink/scripts/did_it_shrink.py
python3 did_it_shrink.py
```

- `--share` prints a table without private data, ready for an issue or a post.
- `--also DIR` adds the logs of another computer. Copy its `.codex` or `.claude` folder to this computer, to any place, and give the path of the copy: `--also ~/laptop/.codex`. If you use two computers and leave this out, your limit looks smaller than it is.
- `--days 90` looks back 90 days. The default is 60. Claude Code itself deletes logs after 30 days, unless you raise `cleanupPeriodDays` in its settings.

Or add it as a plugin, and ask "did my limit shrink?":

| Claude Code | Codex |
|---|---|
| `/plugin marketplace add pofanghsueh/did-it-shrink` | `codex plugin marketplace add pofanghsueh/did-it-shrink` |
| `/plugin install did-it-shrink@did-it-shrink` | `codex plugin add did-it-shrink@did-it-shrink` |

If the terminal says `command not found: codex`, you use Codex inside the ChatGPT desktop app. On a Mac, write `/Applications/ChatGPT.app/Contents/Resources/codex-cli/bin/codex` instead of `codex`.

### Claude Code needs one more step

Codex logs your percentages after every reply. Claude Code only logs a limit at the moment you reach it. That is enough for a first answer if you often reach your limits. For more, let it note your percentages from now on:

```
python3 did_it_shrink.py --setup
```

This adds a small command to the status line in your Claude Code settings. If you have a status line, it stays. `--undo` puts everything back. The status line only exists in the terminal, not in the desktop app or in `claude -p`. The percentages it notes are those of your whole account, so one computer is enough.

## How to read the answer

The tool compares a period with the one before it. A period is the time between two resets. For limits shorter than a day it is a calendar week.

| Answer | Meaning |
|---|---|
| **SMALLER** | Even the mildest change in the range is a cut. Rule out the points below before you blame the company. |
| **Larger** | The same in the other direction. |
| **No large cut** | The answer names the largest cut that is still possible, for example 22%. A smaller cut may have happened. |
| **Cannot tell yet** | Not enough use, or a change too small to see. For Codex, 15% of the limit in each period was usually enough in our test to see a cut by half, and 30% to see a cut by 30%. For Claude Code only cuts of more than about 26% can be seen at all. |
| **Cannot tell: used elsewhere** | 1% matches less than a tenth of the work of the period before. That is more likely use outside these logs than a cut. |

What else makes 1% look smaller: use on another computer or in the chat apps, a change of plan, or a promotion that ended. The tool cannot see these, except for one part: points that are added while Codex gives no reply for an hour or longer. If that is more than 5% of the points in a period, they are left out, and the column "used" says how many came in breaks. If one or two breaks hold most of them, the report names these breaks with their times, so that you can check what else you used then. `--share` leaves the times out. **On some paid plans ChatGPT and Codex share one limit**, so ChatGPT use at the same time as Codex makes Codex look worse. The cleanest comparison is between periods in which you used almost only Codex.

## How it works

Tokens do not cost the same. A cached token can cost a twentieth of a new one, and models differ a lot. So the tool counts every reply at the official API price and compares the sum with the percentages in the logs.

The result is one number: what 1% buys. Its range holds every value that fits the readings almost as well as the best one, with a largest error of at most one more percentage point. Percentages are whole numbers and can arrive out of order, so more than one value fits. The range is never narrower than 5% to each side for Codex and 15% for Claude Code, because prices do not explain the percentages perfectly. It is not a statistical confidence interval.

If Codex points were added in breaks, the time before and after each break gets its own starting point. Then use elsewhere during the break does not count as work of Codex. The price for this is a wider range. Points in breaks can also be points that the company counted late. In that case 1% looks a little larger than it is.

It also counts higher speeds in Codex and the higher price of long Haiku 5.5 prompts. Work through `claude -p` or the Agent SDK uses a Claude limit up 1.8 to 2.9 times as fast, as measured by users in claude-code#97074. Anthropic has not published a factor. The tool counts such work 2.4 times, and the range covers 1.8 to 2.9. If most of your work runs that way in one period and not in the other, expect "Cannot tell yet".

## What was tested

December 2026, on one Mac. The rules were written before each test.

| | Result |
|---|---|
| Codex: does the price explain the percentage? | From 0% to 99% of a 30-day limit, at most 2.7 points off. Adding up raw tokens was up to 4.5 points off. |
| Codex: real use cut into stretches and compared, taking it that these limits did not change | No false alarm in 4,006 comparisons of 111 stretches |
| Codex: the same with a cut by half put in | Seen in 93% of 992 comparisons with 15% used in each stretch, 64% of 2,652 with 10% |
| Codex: the same with a cut by 30% | Seen in 83% of 90 comparisons with 30% used in each stretch, 29% of 992 with 15% |
| Codex: real use of 20 to 90 points with 2 to 25 points added in made-up breaks | The true value was in the range in all 480 cases, with no false alarm. Version 0.1.1 had it in 21% and raised a false alarm in 39%. A cut by half was seen in 98 to 100% with 50 points or more of own use, in 40 to 82% with 20 points |
| Codex: figures that two paying users published in codex#68137, put into made-up logs | 50% less, by hand 52%. 78% less, by hand 78%. This checks the arithmetic, not their logs. |
| Claude Code: value and `claude -p` factor fixed on two days, then checked on new use | **Just missed.** 3.04 points off while 26% was used. Our rule allowed 3.0. That is why it is experimental. |

**These are small tests.** Codex was tested on two free accounts and Claude Code on one Pro account. The stretches overlap, so thousands of comparisons are worth much less than they sound, and nobody knows the rate of false alarms on other plans. If the tool gives a strange answer for yours, please open an issue with the output of `--share`.

## Limits

- It gives you evidence. It cannot give the limit back.
- API prices are the best public guess for how limits count. The companies do not publish their formulas.
- New models need a price in the script. Without one the tool says so and gives no verdict.
- `claude -p` started inside the desktop app is logged as the app, not as `claude -p`. We do not know how it is counted. If it is counted as `claude -p`, your limit looks smaller than it is.
- Limits for a single model, credits and extra usage are not covered.

## Other tools

[codex-usage-audit](https://github.com/pshlos46/codex-usage-audit) answers a similar question for Codex. It compares similar turns before and after a date, by model, effort and cache use. This tool compares whole limits from reset to reset, gives an error range, and also reads Claude Code logs.

[ccusage](https://github.com/ccusage/ccusage) shows in detail what you used and what it would cost. Its README does not mention a comparison with your limit over time.

## Tests

`python3 -m unittest discover -s tests` uses made-up logs. No account is needed.

MIT license.
