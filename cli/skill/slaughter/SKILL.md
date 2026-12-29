---
name: slaughter
description: Query a ClickHouse database from the shell with the slaughter client. Use it for questions about data in ClickHouse, to look at its tables, to write or speed up ClickHouse SQL, to export or load files, to compare the tables of two servers, to see what a ClickHouse server is busy with, and to find out why a query was slow, failed or took so much memory.
---

# slaughter

Put `--agent NAME` in every command, with your own name, such as `claude` or `codex`. Results are then short, and the person can see which queries are yours.

## Which server

`slaughter connections` lists the saved ones. Name one first: `slaughter prod --agent claude "SELECT 1"`. If there are several and it is not clear which one is meant, ask. Without a saved connection, `slaughter --agent claude "SELECT 1"` uses the `CLICKHOUSE_*` variables, or localhost.

Do not open the connections file or look for passwords. If a connection is read-only or stops a query at a limit, that is on purpose: change the query, and do not look for a way around it. `--set` may change how a query runs, as below, but not the limits.

## Before the first query

```sh
slaughter prod --agent claude schema            # the tables of the current database
slaughter prod --agent claude schema shop       # another database
slaughter prod --agent claude schema visits     # one table, with sizes and indexes
```

`sorted by (user_id, time)` is what makes a query fast: filter on the first of these columns if you can, then on the next. A filter on the partition or an indexed column helps too. Anything else reads the whole table. A line at the end names the time zone, which decides where a day or month begins. `--examples` shows real values of one table, which can be personal data, so use it only if you need it.

## Two servers

```sh
slaughter --agent claude diff dev prod           # how their tables differ
slaughter --agent claude diff dev prod visits    # one table
```

Both are saved connections. Exit code 1 means that something differs, 2 that it could not compare. A table that is "only in dev" may also be one that the user of `prod` cannot see. It writes no migration: if you write one, show it to the person and do not run it.

## Queries

```sh
slaughter prod --agent claude "SELECT city, count() FROM visits WHERE time > now() - INTERVAL 1 DAY GROUP BY city ORDER BY 2 DESC"
```

The first line has names and types, and the last line, after `#`, says how many rows there are and how much was read. It also says so if rows, columns or parts of values were left out: do not count or add up what you see then, but let ClickHouse do that. With `WITH TOTALS`, the line `# totals:` has the totals of all rows, in the same columns; it is not a row. `--rows 500` shows more. A `FORMAT` in the query turns all of this off and prints everything, so keep that for files.

- Let the server do the work: `count()`, `GROUP BY`, `quantile(0.95)(ms)`, `topK(10)(url)`. Name the columns you need rather than `*`.
- If the last line says that far more was read than you need, look at the sort key again.
- Stopped for memory? In this order:
  - Filter more, group by fewer values, name fewer columns. `IN (SELECT ...)` takes less than a `JOIN`; else put the smaller table on the right of it.
  - To count distinct ids, `groupBitmap(user_id)` is as exact as `uniqExact` and far smaller, if they are whole numbers that lie close together or fit in 32 bits. For hashes and random 64-bit ids it takes more. `uniq` takes anything, but is only close, usually within 1%, so say so.
  - Grouping by the first columns of the sort key needs almost no memory with `--set optimize_aggregation_in_order=1 --set max_threads=1 --set max_block_size=8192`. It is slower.
- Values from outside go in as parameters: `--param "name=O'Hara" "SELECT * FROM users WHERE name = {name:String}"`.
- An exit code other than 0 means it failed, and what was printed before is not complete.

## Files

```sh
slaughter prod --agent claude -f csvwithnames "SELECT ..." > out.csv     # everything; also jsonl, parquet
slaughter --agent claude "INSERT INTO visits" < visits.csv               # CSV, TSV, JSON or Parquet
```

When a file is complete, its size or number of rows goes to stderr, after `#`. So do not send stderr into the file with `2>&1`.

## What the server is doing

```sh
slaughter prod --agent claude top --once                   # running now
slaughter prod --agent claude top --once --trouble         # only what is wrong: mutations, merges, views, replicas, parts, disks
slaughter prod --agent claude top --once --recent          # the last minute, by kind of query
slaughter prod --agent claude top --once --recent --filter ">1s"
slaughter prod --agent claude top --once --recent --filter agent:claude    # your own
slaughter prod --agent claude drain 7d                     # what used the CPU, memory and disks, merges too; or a day, or two days
slaughter prod --agent claude --rows 40 drain 7d           # 40 queries instead of the first 8
slaughter prod --agent claude autopsy QUERY_ID             # one run: why it was slow, failed or took so much memory
```

`autopsy` gives facts, and the conclusion is yours. Compare the run with its usual runs before you blame the text of the query: often it only waited for a CPU, or the server had just started and read from cold storage. It lists what it could not check. `drain` shows the IDs of a typical run and of the heaviest of each kind of query. The heaviest can be an odd one, so look at the typical one first. To see what grew, run `drain` for both periods with `--rows 100` and compare: a query that left the short list did not stop.

To find other IDs, `system.query_log` alone is often not enough. An upgrade renames it to `query_log_1` and so on, and each server of a cluster has its own. This reads all of them, also on ClickHouse Cloud; on a single server leave out `clusterAllReplicas`:

```sh
slaughter prod --agent claude "SELECT event_time, query_id, query_duration_ms FROM clusterAllReplicas('default', merge('system', '^query_log(_[0-9]+)?\$')) WHERE event_date = '2026-12-09' AND toInt8(type) = 2 AND user = 'grafana' ORDER BY query_duration_ms DESC LIMIT 20"
```

Always give an `event_date`, as these logs are big. 2 is a run that finished, 3 and 4 are those that failed; compare the number, as the words fail if two of these logs differ. A log can have gaps: old rows expire, and settings can keep queries out.

Values in these queries are hidden on purpose, so leave `--values` out unless the person asks for it.
