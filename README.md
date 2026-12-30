[![BloodPkg](https://bloodpkg.org/badge/oorestisime/slaughterhouse.svg)](https://bloodpkg.org/pkg/oorestisime/slaughterhouse/)

<div align="center">

<img src="docs/slaughterhouse.png" alt="Slaughterhouse" width="620">

**[ClickHouse](https://clickhouse.com), without mercy.**

</div>

Two things live here, and one runs on the other:

- **[`slaughter`](#slaughter-the-client)**, a ClickHouse client for the terminal. For humans, and for the agents they let near production.
- **[Slaughterhouse](#slaughterhouse-the-library)**, the library that powers it. If you write [Blood](https://blood-lang.org) and need ClickHouse, this is how.

## `slaughter`, the client

```sh
curl -fsSL https://raw.githubusercontent.com/oorestisime/slaughterhouse/main/install.sh | sh
```

One file of 4 to 5 MB for Linux and Apple silicon Macs, ready in a millisecond.

<div align="center"><a href="docs/top.md"><img src="docs/recent.png" alt="slaughter top: runs per second, errors, times, memory and load for each kind of query." width="820"></a></div>

### For humans

| You wonder | You type |
|---|---|
| What is the server doing right now? | [`slaughter top`](docs/top.md) |
| Is anything broken? | [`slaughter top --trouble`](docs/top.md#trouble) |
| What eats all the CPU and memory? | [`slaughter drain`](docs/diagnose.md#drain) |
| Why was that query so slow? | [`slaughter autopsy QUERY_ID`](docs/diagnose.md#autopsy) |
| How do dev and prod differ? | [`slaughter diff dev prod`](docs/tables.md#compare-two-servers) |
| What was that column called again? | [`slaughter`](docs/queries.md#prompt), a prompt that completes it for you |
| How do I get this file in? | [`slaughter "INSERT INTO visits" < visits.csv`](docs/queries.md#insert) |

### For agents

Agents can already run commands. This one is built for them:

- **Prod stays standing.** A [saved connection](docs/connections.md) can be read-only, with limits on memory, time and rows that ClickHouse itself enforces. The password stays out of the chat.
- **They don't drown in rows.** Results are kept short enough for their context, and say what was left out.
- **They know your tables.** `slaughter schema` gives columns, sizes and sort keys in one go, which is what it takes to write a good query.
- **They find the real cause.** `autopsy` puts a slow run next to its usual ones. One of ours took 1.9 s instead of 5 ms. The query was innocent: its server had been up for 39 seconds.
- **You see what they're up to.** `slaughter top --filter agents` shows what they're running.

Teach yours with one [skill](cli/skill/slaughter/SKILL.md), here for Claude Code:

```sh
curl -fsSL --create-dirs -o ~/.claude/skills/slaughter/SKILL.md \
  https://raw.githubusercontent.com/oorestisime/slaughterhouse/main/cli/skill/slaughter/SKILL.md
```

[More on agents](docs/agents.md)

## Slaughterhouse, the library

```rust
@derive(slaughter.Row)
struct Visit { id: u64, page: str, seconds: Option<f64>, tags: Vec<str> }

let c = slaughter.Conn.open(slaughter.Config { host: "localhost" })?
defer c.close()

c.insert_rows<Visit>("visits", visits)?
let latest = c.rows<Visit>("SELECT * FROM visits LIMIT 10")?
```

- **Native.** ClickHouse's own protocol, all in Blood. No HTTP, no C.
- **Fast.** Beats or matches the C++, Go and Rust clients in [11 of 12 benchmarks](docs/library.md#benchmarks).
- **Ready for a service.** Rows are structs, small inserts are batched for you, and a pooled connection can't leak: forget to return it and your program doesn't compile.
- **Proven by its own client.** `slaughter` runs on it.

[Get started with the library](docs/library.md#quick-start)

## More

[Connections](docs/connections.md) · [Queries, inserts and formats](docs/queries.md) · [Tables and diff](docs/tables.md) · [Watch the server](docs/top.md) · [Find the cause](docs/diagnose.md) · [Agents](docs/agents.md) · [The library](docs/library.md) · [MIT license](LICENSE)
