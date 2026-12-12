# Contest rules for the coding agent
@AGENTS.md

- Follow AGENTS.md.
- Work inline. Never use subagents, background agents, workflows, worktrees, scheduled prompts or background jobs.
- After every user turn, append its log entry to log.txt right away with `cat >> log.txt`. Never edit or rewrite old entries, and never use the Edit or Write tool on log.txt.
- Get every timestamp from `date -u +%Y-%m-%dT%H:%M:%SZ`.
- Copy my prompt word for word under "User Prompt:".
- tool= is Claude Code with its version (run `claude --version`), and model= is the exact model ID (claude-opus-5-5), both from session metadata.
- Never open, print or log .env or any key. To check the key, run only: echo "${OPENROUTER_API_KEY:+key is set}"
- Never run git commit or git push. I commit myself.
- Stop at each checkpoint and wait for me.
- Python 3.9+. Never edit output.csv by hand. Fix the code and rerun.
