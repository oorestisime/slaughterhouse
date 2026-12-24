[← Slaughterhouse](../README.md)

# Agents

An agent that can run commands can use `slaughter` as it is. Four things make that safe and cheap:

- **A saved connection** with `read_only` and limits decides [what it may do](connections.md#saved-connections), and keeps the password out of its sight.
- **`--agent claude`**, or `SLAUGHTER_AGENT=claude`, keeps [results short](queries.md#short-results), so that they fit in its context.
- **`slaughter schema`** tells it [all about the tables](tables.md) in one go.
- **`slaughter top --filter agents`** shows you [what agents are running](top.md).

## Teach yours

A [skill](../cli/skill/slaughter/SKILL.md) tells it how to use all this. For Claude Code:

```sh
curl -fsSL --create-dirs -o ~/.claude/skills/slaughter/SKILL.md \
  https://raw.githubusercontent.com/oorestisime/slaughterhouse/main/cli/skill/slaughter/SKILL.md
```

## Let it find the cause

Ask it why a query was slow, and it can run [`slaughter prod autopsy QUERY_ID`](diagnose.md#autopsy) by itself. The page puts that run next to its usual ones: waits, memory, cache, and what else the server was doing. Without it, an agent sees only the text of the query, and can easily blame that.

## Mind the default

Limits come with the name of the connection. An agent that leaves out `prod` gets whatever the `CLICKHOUSE_*` variables point at, without any, so do not have those point at production.
