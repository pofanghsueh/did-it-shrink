---
name: did-it-shrink
description: Measures how much work 1% of the user's Codex or Claude Code usage limit buys, and whether that got smaller. Use it when the user asks why their limit runs out faster, whether their limit, quota or allowance was cut or changed, what their plan is worth, or wants numbers for a report about limits. Also for 額度, 用量上限, 限額變少, 用太快.
license: MIT
compatibility: Needs Python 3.9 or newer.
---

# Did it shrink?

`<skill>` is the folder of this file.

```bash
python3 <skill>/scripts/did_it_shrink.py
```

It reads the logs of Codex and Claude Code on this computer and prints one block for each limit: an answer, then a table with one line for each period. It sends nothing.

Tell the user, in their language:

1. The answer for each limit, with its range. "No large cut" means that only a cut of more than the stated size is ruled out. "Cannot tell yet" is a result too. Do not turn either into "nothing changed", and do not turn a range into one number. Say that the part for Claude Code is experimental.
2. What used the limit, if one kind of work stands out.
3. If the answer is SMALLER: what else could explain it. The logs do not show use on other computers or in the chat apps, a plan change, or a promotion that ended. Ask about these before you call it a cut. For Codex, `--elsewhere` can check the first.

Other options:

- `--share` prints a table without private data for an issue or a post. Show it to the user. Do not post it yourself.
- `--setup` changes the user's Claude Code settings so that their percentages are noted from now on. Run it only if they agree. `--undo` reverts it. It works in the terminal, not in the desktop app.
- `--also DIR` adds the logs of another computer, from a copy of its `.codex` or `.claude` folder. Suggest it when the user works on more than one computer.
- `--elsewhere` checks, for Codex, whether another device or product used the limit. Offer it when the answer is SMALLER, or when points came in breaks. Run it without numbers first and give the user its steps: they read a few numbers from `/usage` in Codex, which you cannot open for them. Then run it again with their numbers, for example `--elsewhere 12-07=100 12-08=88.21 12-09=70.1`. Say that this check is new and was confirmed on one free account only.
- `--days 90` looks further back. `--tool codex` or `--tool claude` shows one tool.

Work through `claude -p` and the Agent SDK uses a Claude limit up faster. Running such work in the normal app instead is fine to suggest. Changing how Claude Code reports where a request comes from is not: that would be a way around Anthropic's metering.
