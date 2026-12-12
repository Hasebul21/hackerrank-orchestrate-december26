# Contest rules for the coding agent
@AGENTS.md

- Follow AGENTS.md.
- Work inline. Never use subagents, background agents, workflows, worktrees, scheduled prompts or background jobs.
- Logging is automatic. Hooks write the SESSION START entry and one entry per turn to log.txt, with my prompt word for word, and copy the session trace into agent-trace/claude-code/sessions/. Never write to, edit or delete log.txt or agent-trace/. Reading the tail of log.txt is fine.
- The OPENROUTER_* variables from .env are loaded into your commands at session start. Never open, print or log .env or any key. To check the key, run only: echo "${OPENROUTER_API_KEY:+key is set}"
- Never run git commit or git push. I commit myself.
- Stop at each checkpoint and wait for me.
- Python 3.9+. Never edit output.csv by hand. Fix the code and rerun.
