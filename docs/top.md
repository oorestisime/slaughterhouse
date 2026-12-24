[← Slaughterhouse](../README.md)

# Watch the server

<div align="center"><img src="recent.png" alt="slaughter top, recent queries: runs per second, errors, times, memory and load for each kind of query." width="860"></div>

`slaughter top` has three views, and Tab goes from one to the next:

- **Running now** has every query at this moment, with its memory, speed and progress, and the merges. `k` stops a query. One that you have chosen stays on the screen when it ends.
- **Recent queries** has what finished in the last minute, by the shape of the query: runs a second, errors, median and 95th percentile time, and its share of all the time spent. Queries of a few milliseconds only show up here. `w` looks further back, up to an hour, and then looks less often. `--recent` starts with this view.
- **Trouble** has only what is wrong, worst first. If nothing is, it says so. `--trouble` starts with this view.

<div align="center"><img src="running.png" alt="slaughter top, running now: six queries with their memory, speed and progress, and a merge." width="860"></div>

Enter shows a query in full and `s` changes the order. Values in queries are replaced by `?` on the server, so nobody's email ends up on your screen; `v` or `--values` shows them. `--once` prints one look and ends.

## Trouble

<div align="center"><img src="trouble.png" alt="slaughter top, trouble: a mutation and a refresh that keep failing, a dictionary with old data, and a partition with many parts." width="860"></div>

| It shows | |
| --- | --- |
| mutations | that keep failing, or are not done after 10 minutes |
| replicas | that are read-only, or a minute or more behind; steps that failed 5 times |
| parts | partitions at half of the number where inserts slow down, or more |
| disks | with less than 10% free, or broken |
| broken parts | that ClickHouse has set aside |
| dictionaries and refreshable views | whose last update failed |
| `Distributed` tables | that cannot send their rows |
| merges | that failed 3 times in the last hour, or twice after 10 minutes of work, and did not succeed since |
| materialized views | that fail on every insert, or on 1 in 100 or more; or whose target table is gone |
| async inserts | that failed without the client being told, as with `wait_for_async_insert = 0`, or where nobody can know if it was |

Enter shows one in full, with what usually helps. `slaughter` never runs that itself. What an error said can hold values, so you see only its name until you press `v`.

<details>
<summary>Where it looks</summary>

```
✗ merge          42m10s  shop.events      failed 31 times in the last hour, the last with MEMORY_LIMIT_EXCEEDED, after 38 min of work
✗ view            5m02s  shop.daily_mv    fails on every insert, 12 times in the last hour, the last with TYPE_MISMATCH
✗ view                   shop.totals_mv   its target shop.totals does not exist, so inserts into its source fail
! async insert   18m40s  shop.clicks      40 of 2100 inserts failed in the last hour, the last with a parsing error, and the client was not told
```

It looks every 10 seconds, at the server you are connected to. Tables that the user may not read are named at the end, and so are logs that the server does not keep. If ClickHouse hides tables from this user, it says that too.

Whether the client was told is in `system.query_log`. A user's settings can keep inserts out of it; then the view says that it is not known.

Except for a missing target, the last three rows come from `system.part_log`, `query_views_log` and `asynchronous_insert_log`, for the last hour. On ClickHouse Cloud each replica has its own, so they are read on all of them if the user has `GRANT READ ON REMOTE`; the top of the view says which it is.

</details>

## Filters

`/` narrows a view, and `--filter` does the same from the start. Trouble takes only words, and `-word`:

| Filter | Shows |
| --- | --- |
| `events` | queries with that word, also in a hidden value, or from a user or agent with it in the name |
| `-insert` | queries without it |
| `user:grafana` | one user's queries |
| `>500ms`, `>2s`, `>1m` | runs that took at least that long |
| `errors` | recent runs that failed, with the name of the last error |
| `agents` or `agent` | what AI agents run |
| `agent:claude` | one agent, by a part of its name |
| `-agent` | everything that is not from an agent |
| `-agent:claude`, `-user:grafana` | everything but that one's |

They combine: `user:grafana -now64 >1s`. All numbers then count only the runs that fit. Among recent queries, `f` goes from everything to errors to slow ones and back.

<details>
<summary>Agents, and words that are filters</summary>

Queries from AI agents carry the agent's name, as they run `slaughter --agent claude` or set `SLAUGHTER_AGENT`. Those of the AI assistant in `clickhouse-client` show as `clickhouse-ai`. Once there is one, both views have a column for it, and a query that an agent and a person both run is two rows among the recent ones. `slaughter top --filter agents` shows what agents are doing to your server. The name is what the client says it is, so it is a label, not proof.

`agent`, `agents`, `error` and `errors` are filters, not words to look for. To find them in a query, leave out the first letter: `gent`, `rror`.

</details>

## Rights

For the first two views it reads four tables, and this user can do nothing else:

```sql
CREATE USER watcher IDENTIFIED BY '...' SETTINGS readonly = 1;
GRANT SELECT ON system.processes TO watcher;
GRANT SELECT ON system.merges TO watcher;
GRANT SELECT ON system.query_log TO watcher;   -- recent queries
GRANT SELECT ON system.events TO watcher;      -- queries a second
```

Trouble needs more: `GRANT SELECT ON system.* TO watcher`, and `GRANT SHOW TABLES, SHOW COLUMNS, SHOW DICTIONARIES ON *.* TO watcher` for ClickHouse to list the tables of others.

<details>
<summary>Good to know</summary>

- Where a query has a syntax error, its whole text is held back, as nobody can tell which part is a value. `--no-text` leaves out queries altogether, along with the key that stops them.
- A ClickHouse Cloud service has several replicas. What is running is from the one you are connected to. Recent queries are from all of them if the user may read those, which takes `GRANT READ ON REMOTE`, and the top of the view says which it is.
- ClickHouse writes its query log every few seconds, so recent queries are a little behind.
- When you stop a query, ClickHouse sends its full text back. `top` drops it.
- The recent queries in `top` come from a table that can be large, so a tight `max_rows_read` or `max_time` can stop that view, and it says so. What is running always shows.

</details>
