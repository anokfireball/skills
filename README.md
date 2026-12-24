# Skills

General-purpose skills for coding agents. Each folder contains a `SKILL.md` file with workflows, rules, and reference material that an agent loads when a task matches.

## Skills

| Skill | Description |
| --- | --- |
| [commit-message-writing](commit-message-writing/SKILL.md) | Draft, improve, and review Git commit messages from staged changes or diffs |
| [commit-splitting](commit-splitting/SKILL.md) | Analyze uncommitted changes, split into atomic commits, and stage/commit in dependency order |
| [learn](learn/SKILL.md) | Run structured study sessions, diagnostics, and HTML study chapters in `~/learnings/` |

## Installing

Clone the repository and symlink each skill folder into `~/.agents/skills/`:

```bash
git clone https://github.com/anokfireball/skills.git ~/repos/public/skills
mkdir -p ~/.agents/skills

for skill in ~/repos/public/skills/*/SKILL.md; do
  dir=$(dirname "$skill")
  name=$(basename "$dir")
  ln -sfn "$dir" "$HOME/.agents/skills/$name"
done
```

Start a new agent session after linking so the agent picks up the skill list.
