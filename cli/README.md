# slaughter

A small ClickHouse client for the terminal: queries, inserts from files and pipes, a prompt with completion, tables and columns at a glance, a comparison of two servers, and a live view of what the server is doing. One file of a little over 3 MB, ready in a millisecond. [AI agents](#ai-agents) can use it safely too.

<div align="center"><img src="../docs/prompt.png" alt="The slaughter prompt: a dripping red logo, a coloured query with its result, an error that names the right column, and a list of columns to complete." width="820"></div>

```console
$ slaughter "SELECT city, count() AS visits, avg(seconds) AS avg FROM visits GROUP BY city ORDER BY city"
 city   │ visits │   avg
────────┼────────┼───────
 Athens │   1204 │ 31.25
 Berlin │    873 │  28.5
2 rows in 3 ms
```

Built with [Slaughterhouse](..), the ClickHouse library in this repository.

## Install

On Linux, and on Macs with Apple silicon and macOS 15 or newer:

```sh
curl -fsSL https://raw.githubusercontent.com/oorestisime/slaughterhouse/main/install.sh | sh
```

[The script](../install.sh) checks the download and puts one file in `~/.local/bin`, without `sudo`. `slaughter update` gets the newest version later, and `slaughter update 0.7.0` a certain one. The files are also on the [releases page](https://github.com/oorestisime/slaughterhouse/releases/latest).

Or build it with [Blood 0.0.20](https://github.com/anomalyco/blood):

```sh
git clone https://github.com/oorestisime/slaughterhouse && cd slaughterhouse
blood build terminal_client.main -o ~/.local/bin/slaughter
```

## Connect

```sh
slaughter --url "clickhouse://me@abc.clickhouse.cloud/shop"
slaughter --host db.local:9000 -u me -d shop
```

The environment works too: `CLICKHOUSE_URL`, or `CLICKHOUSE_HOST`, `CLICKHOUSE_PORT`, `CLICKHOUSE_USER`, `CLICKHOUSE_PASSWORD` and `CLICKHOUSE_DATABASE`. Keep the password there, as other users of the computer can read command lines. TLS is on for port 9440 and ClickHouse Cloud, or with `--tls`.

### Saved connections

Give a server a name in `~/.config/slaughter/connections.toml`, and what queries on it may do:

```toml
[prod]
url = "clickhouse://watcher@abc.eu-west-1.aws.clickhouse.cloud:9440/shop"
password_command = "op read op://ops/clickhouse/password"
read_only = true
max_memory = "2GB"
max_time = "30s"
max_rows_read = 1_000_000_000
```

```sh
slaughter prod                      # the prompt, which says prod (read-only)
slaughter prod "SELECT 1"
slaughter prod top
slaughter connections               # what there is
```

| Key | |
| --- | --- |
| `url`, or `host`, `port`, `user`, `database`, `tls` | where to connect and as whom |
| `http_port`, `ca` | as `--http-port` and `--ca` |
| `password_command` | a shell command that prints the password |
| `password` | the password itself; then the file has to be yours alone, with `chmod 600` |
| `read_only` | nothing that writes, no change of settings in SQL, no `KILL` or `BACKUP` |
| `max_memory` | `"500MB"`, `"2GB"` |
| `max_time` | `"30s"`, `"5m"`, `"1h"` |
| `max_rows_read` | how many rows a query may read |

ClickHouse enforces the limits, for every query. With `read_only`, nothing in the SQL or `--set` can change them, and `SET` takes only a `ROLE` or `param_` values. **Without `read_only`, a query can raise them**, with `SET` or `SETTINGS`. A misspelt key or a value that makes no sense is an error, and so is a file that others can change, so a limit is never off by accident.

A saved connection takes nothing from the `CLICKHOUSE_*` variables. `-d` and the like still work; `--host`, `--port`, `--user` and `--url` do not go with it.

This guards against mistakes. Someone who can read the file or run the command can also connect without it, so for people and agents you do not trust, set the same limits on the user in ClickHouse.

## Tables and columns

`slaughter schema` shows what it takes to write a good query, in one go. The sort key comes first, as filters on it are what makes a query fast.

```console
$ slaughter schema shop.visits
shop.visits  MergeTree  1.2B rows, 48.0 GiB  -- one row per page view
  sorted by (user_id, time); one partition per toYYYYMM(time)
  user_id UInt64  5.1 GiB
  time DateTime('UTC')  4.4 GiB
  city LowCardinality(String)  310 MiB  -- where the visit came from
  day Date MATERIALIZED toDate(time)  12.0 MiB
  INDEX url_words url TYPE tokenbf_v1(8192, 3, 0) GRANULARITY 4
  inserts also go to shop.daily_mv

Times are in UTC unless the type names a zone.
```

```sh
slaughter schema                   # the current database
slaughter schema shop              # another one
slaughter schema 'shop.vis*'       # tables that match
slaughter schema --examples shop.visits
```

The biggest tables come first. Above 30 tables, each gets one line without its columns. A name that is both a table in the current database and a database is taken as the table, and the last line says so.

`--examples` adds up to three values to each column of one table. They are real values, maybe of real people, so it is off unless you ask. They come from the first 100 rows the server finds, and it gives up early where a row policy hides nearly everything, so this is cheap on a table of any size.

A user sees the tables and columns they may read, and needs no other rights; `readonly = 1` is fine. The definition of a view is shown as it is, so a password that someone wrote into one is too.

## Compare two servers

`slaughter diff` shows how the tables of two [saved connections](#saved-connections) differ. It only reads.

```console
$ slaughter diff dev prod
dev is shop_dev on localhost:9000, prod is shop on abc.eu-west-1.aws.clickhouse.cloud:9440

visits
  column city
    dev   LowCardinality(String)
    prod  String
  sorted by
    dev   user_id, time
    prod  user_id
  only in dev: column referrer String DEFAULT ''

Only in dev: signups
Only in prod: visits_old

1 table differs, 2 only on one side, 11 the same
```

```sh
slaughter diff dev prod visits     # one table
slaughter diff dev prod 'vis*'     # tables that match
slaughter diff dev prod 'logs.*'   # another database than the ones the connections name
```

It compares columns with their types, defaults, codecs and TTLs, and their order; engines, sort keys, partitions, indexes, projections, constraints and settings; the queries of views; and dictionaries. The same table counts as the same if it is a `MergeTree` here and a `SharedMergeTree` on ClickHouse Cloud, if the two databases have different names, or if two versions of ClickHouse write it down differently.

It leaves out only this: comments, who a view runs as, which disks a table is on, and where dictionaries and tables such as `Kafka`, `URL` or `Distributed` get their rows. Anything else in the statement that creates a table counts, also what this version does not know yet. If in doubt, it reports a difference: between databases with different names, that can be a view that has the name of its own in `merge('shop', ...)` or `IN (shop.ids)`. What may hold a login is compared but not shown, such as the arguments of `url()` and `remote()`. Where ClickHouse itself hides a part, nobody can compare it, and the last lines name the table.

The exit code is 0 if all is the same, 1 if something differs and 2 if it could not compare, so it can stop a deployment. Both users need `SELECT` on the tables. A table that one of them cannot see at all looks like one that is not there.

## Query

```sh
slaughter "SELECT * FROM visits LIMIT 10"            # a table on a terminal, tab-separated in a pipe
slaughter -f json "SELECT * FROM visits" > out.json
slaughter "SELECT * FROM visits WHERE id = 7\G"      # one value per line
slaughter --param city=Athens "SELECT count() FROM visits WHERE city = {city:String}"
slaughter < schema.sql                               # several statements
```

Formats: `table`, `vertical`, `csv`, `csvwithnames`, `tsv`, `tsvwithnames`, `json`, `jsonl`, `markdown`, `compact`, `null`. `FORMAT CSV` in the query works as well.

### Short results

```console
$ slaughter --agent claude "SELECT id, city, note FROM visits"
id UInt64	city LowCardinality(String)	note Nullable(String)
1	Athens	\N
...
9	Berlin	Asked for a table by the window, then for…(+1234 chars)
# 9 rows in 3 ms, read 9 rows (1.7 KiB). Long values are cut; FORMAT Vertical shows them whole.
```

With `--agent NAME` or `SLAUGHTER_AGENT`, results are `compact` unless you name another format; `-f compact` gives the same to anyone. No result is much over 30 KB, whatever the query: it stops after 100 rows, or `--rows N` with 0 for no limit, cuts values at about 200 characters, and leaves out columns when there are hundreds. Up to 5 rows are left whole as long as they take less than 15 KB, so `SHOW CREATE TABLE` and a JSON document are not cut, and `EXPLAIN` stops only at 30 KB. The last line begins with `# ` and says what is missing. If it is not there, the result is not complete.

Values are escaped as in TSV. Control characters are written like `\x1b`, bytes that are not UTF-8 become `�`, and a row that begins with `# ` starts with `\x23` instead, so no row looks like the last line. `WITH TOTALS` adds a line `# totals: ...` ahead of that one, and the setting `extremes` adds `# min: ...` and `# max: ...`. A single value of several lines is printed as it is, and the first line says how many there are: `statement String, as 14 lines of plain text:`.

### Parquet, Arrow, ORC and Avro

```sh
slaughter -f parquet "SELECT * FROM visits" > visits.parquet
slaughter "INSERT INTO visits" < visits.parquet
```

ClickHouse itself writes and reads these, over its HTTP port: 8443 with TLS, as on ClickHouse Cloud, 8123 without, or `--http-port`. Files are streamed, so they can be larger than memory. An ORC or Arrow stream file needs its format named, as in `INSERT INTO visits FORMAT ORC`.

Columns go by name, and `ID` is not `id`. ClickHouse leaves out columns that the table does not have, gives those that the file does not have their default, and wraps numbers that are too large for their column. For Parquet, `SETTINGS input_format_parquet_allow_missing_columns = 0` makes a missing one an error, and `input_format_parquet_case_insensitive_column_matching = 1` takes `ID` for `id`.

## Insert

```sh
slaughter "INSERT INTO visits" < visits.csv
cat events.jsonl | slaughter "INSERT INTO events"
slaughter "INSERT INTO visits (id, city) VALUES (1, 'Athens')"
```

It tells CSV, TSV and JSON apart by itself, and notices a first line with column names. What is missing takes the column's default: an empty CSV field, or a name that a JSON row leaves out. Dates can be ISO 8601 or Unix times; bare numbers in JSON and `VALUES` mean what they mean to ClickHouse. In all of these, a number that does not fit its column is an error, not a different number.

## Prompt

`slaughter` without SQL opens a prompt. Tab completes tables, columns, functions and keywords, `\d` and `\d visits` show [tables and columns](#tables-and-columns), Ctrl-R searches history, brackets and quotes left open start a new line, and Ctrl-C stops the running query. History is in `~/.local/state/slaughter/history`; a line that starts with a space, or looks like it has a password or key in it, is not kept.

## AI agents

An agent that can run commands can use `slaughter` as it is. Four things make that safe and cheap:

- **A saved connection** with `read_only` and limits decides [what it may do](#saved-connections), and keeps the password out of its sight.
- **`--agent claude`**, or `SLAUGHTER_AGENT=claude`, keeps [results short](#short-results), so that they fit in its context.
- **`slaughter schema`** tells it [all about the tables](#tables-and-columns) in one go.
- **`slaughter top --filter agents`** shows you [what agents are running](#watch-the-server).

Limits come with the name of the connection. An agent that leaves out `prod` gets whatever the `CLICKHOUSE_*` variables point at, without any, so do not have those point at production.

A [skill](skill/slaughter/SKILL.md) teaches it the rest. For Claude Code:

```sh
mkdir -p ~/.claude/skills && cp -r cli/skill/slaughter ~/.claude/skills/
```

## Why was that query slow?

`slaughter autopsy QUERY_ID` puts what ClickHouse knows about one run on a page: why it was slow, took so much memory or failed is for you, or your AI agent, to conclude. It prints facts, not advice.

```
$ slaughter prod autopsy 7c1e0a52-9d0e-4c57-8b1d-6f1a2b3c4d5e
QUERY 7c1e0a52-9d0e-4c57-8b1d-6f1a2b3c4d5e
  Ended      finished
  Took       3.4s, with 2.1s of CPU time, so 0.60 CPUs on average
  Memory     6.2 MiB at its peak; its own limit was 9.3 GiB (max_memory_usage)
  Machine    ClickHouse used 2.0 of 2 cores on average during the run; up for 9m10s when it began; 30.4 GiB of RAM

USUAL RUNS
  Others     212 runs of the same shape in the day before it, none failed
  Time       this run 3.4s, usually 511ms (median), 95% within 514ms; 0 of 212 took as long or longer
  Wait CPU   this run waited 11.3s for a CPU, usually <1ms

BIGGEST STEPS
  Times      are sums over threads and include waiting for a CPU. These are the slowest, and those that keep rows in memory
    Join, FillingRightJoinSide of shop.users ×3: 4ms, 50.0K rows in each (391 KiB)

MEANWHILE ON home
  Queries    2 others overlapped it, and none that had begun by its end still runs
  By user    grafana 2 queries (CPU 4.2s)
...
NOT CHECKED
    queries and merges that ended more than an hour after it
```

There is more: the tables and their keys, what a view reads, where the time went, how full the server's memory was and the settings. "Usual" is the day before the run, or the 7 days if that has fewer than 50 runs; CPU, waits and data from object storage are from the last 50 of them. What could not be seen is always listed at the end, and "the part of the query log that could be read has no ..." says that some of it could not. That is also so if your user may not read some of the tables of a log: ClickHouse leaves those out without a word.

It looks through the query log of all replicas, also in the tables that ClickHouse set aside when it was upgraded. Values stay hidden without `--values`, as in `top`, and `--agent` makes it shorter. Values in sort keys, partition keys and indexes are hidden too.

It only reads, and never runs the query again. To see which indexes the query uses, it asks for an `EXPLAIN`. ClickHouse can run parts of a query even for that, so it only does this if all of the query is on a list of what does no work then: no subquery like `WHERE id = (SELECT ...)`, no table functions, no dictionaries, only functions that calculate, and only tables that keep their rows themselves. The keys, skip indexes, projections and `ALIAS` columns of those tables may only calculate too. Otherwise it says why it did not. That `EXPLAIN` may take 5 seconds, 500 MB of memory and read 1 MB, or less if you have a stricter limit. One thing can escape it: a row policy like `id = (SELECT ...)`, if your user may not see row policies (`SHOW ROW POLICIES`). ClickHouse runs that subquery, within these limits, or without them if your user has `readonly = 1`, as such a user cannot send any.

What `autopsy`, `drain` and the trouble view of `top` ask the server themselves may take 60 seconds and 1 GB of memory a query, or less if your connection or user has a stricter limit, and is sent with `readonly = 1`. A user with `readonly = 2` keeps that, as ClickHouse lets nobody change it; it cannot write either. A user that may not change these settings asks without them. If `slaughter` cannot find out which limits hold, it sets none on time and memory, says so, and sends no `EXPLAIN`. What hits a limit is listed as not checked.

It works with `GRANT SELECT ON system.query_log`; with `SELECT ON system.*`, `READ ON REMOTE` and `SELECT` on the tables it sees everything.

## Watch the server

<div align="center"><img src="../docs/recent.png" alt="slaughter top, recent queries: runs per second, errors, times, memory and load for each kind of query." width="860"></div>

`slaughter top` has three views, and Tab goes from one to the next:

- **Running now** has every query at this moment, with its memory, speed and progress, and the merges. `k` stops a query. One that you have chosen stays on the screen when it ends.
- **Recent queries** has what finished in the last minute, by the shape of the query: runs a second, errors, median and 95th percentile time, and its share of all the time spent. Queries of a few milliseconds only show up here. `w` looks further back, up to an hour, and then looks less often. `--recent` starts with this view.
- **Trouble** has only what is wrong, worst first. If nothing is, it says so. `--trouble` starts with this view.

<div align="center"><img src="../docs/running.png" alt="slaughter top, running now: six queries with their memory, speed and progress, and a merge." width="860"></div>

### Trouble

<div align="center"><img src="../docs/trouble.png" alt="slaughter top, trouble: a mutation and a refresh that keep failing, a dictionary with old data, and a partition with many parts." width="860"></div>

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

```
✗ merge          42m10s  shop.events      failed 31 times in the last hour, the last with MEMORY_LIMIT_EXCEEDED, after 38 min of work
✗ view            5m02s  shop.daily_mv    fails on every insert, 12 times in the last hour, the last with TYPE_MISMATCH
✗ view                   shop.totals_mv   its target shop.totals does not exist, so inserts into its source fail
! async insert   18m40s  shop.clicks      40 of 2100 inserts failed in the last hour, the last with a parsing error, and the client was not told
```

Enter shows one in full, with what usually helps. `slaughter` never runs that itself. What an error said can hold values, so you see only its name until you press `v`.

It looks every 10 seconds, at the server you are connected to. Tables that the user may not read are named at the end, and so are logs that the server does not keep. If ClickHouse hides tables from this user, it says that too.

Whether the client was told is in `system.query_log`. A user's settings can keep inserts out of it; then the view says that it is not known.

Except for a missing target, the last three rows come from `system.part_log`, `query_views_log` and `asynchronous_insert_log`, for the last hour. On ClickHouse Cloud each replica has its own, so they are read on all of them if the user has `GRANT READ ON REMOTE`; the top of the view says which it is.

### Filters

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

Queries from AI agents carry the agent's name, as they run `slaughter --agent claude` or set `SLAUGHTER_AGENT`. Those of the AI assistant in `clickhouse-client` show as `clickhouse-ai`. Once there is one, both views have a column for it, and a query that an agent and a person both run is two rows among the recent ones. `slaughter top --filter agents` shows what agents are doing to your server. The name is what the client says it is, so it is a label, not proof.

`agent`, `agents`, `error` and `errors` are filters, not words to look for. To find them in a query, leave out the first letter: `gent`, `rror`.

Enter shows a query in full and `s` changes the order. Values in queries are replaced by `?` on the server, so nobody's email ends up on your screen; `v` or `--values` shows them. Where a query has a syntax error, its whole text is held back, as nobody can tell which part is a value. `--no-text` leaves out queries altogether, along with the key that stops them. `--once` prints one look and ends.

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

- A ClickHouse Cloud service has several replicas. What is running is from the one you are connected to. Recent queries are from all of them if the user may read those, which takes `GRANT READ ON REMOTE`, and the top of the view says which it is.
- ClickHouse writes its query log every few seconds, so recent queries are a little behind.
- `AggregateFunction` columns hold unfinished results. Read them with `finalizeAggregation(x)`, or over many rows with the function's name and `Merge`, as in `sumMerge(x)`.
- Rows from here cannot go into `Variant` and `Dynamic` columns. `INSERT INTO ... SELECT` can. A user with `readonly = 1` cannot read a `Dynamic` column with values of more types than it has room for, usually 32, without a cast.
- Totals and extremes come where ClickHouse puts them: below an empty line in CSV and TSV, under a title in tables and `vertical`, and with a key of their own in `json`. `jsonl` and `markdown` leave them out, as in ClickHouse; `WITH ROLLUP` has them as rows. A result that was stopped or cut short has none.
- `INTO OUTFILE` and `FROM INFILE` are `> file` and `< file` here.
- Parquet, Arrow, ORC and Avro use a connection of their own, so they do not see temporary tables. If an export fails halfway, `slaughter` says so and ends with an error, and the file is not complete. If the pipe pauses for 30 seconds, the server gives up, and the export or insert fails. A query stopped with Ctrl-C before its first rows may go on for a while on the server. The count after an insert includes rows that materialized views wrote.
- In `compact`, the count after `INSERT ... SELECT` includes rows that materialized views wrote.
- When you stop a query, ClickHouse sends its full text back. `top` drops it.
- ClickHouse's own `input_format_csv_detect_header=0` and `input_format_tsv_detect_header=0`, with `--set`, keep a first line that looks like column names. A second line that looks like their types has to match the table; if it is a row, name the format, as in `FORMAT CSVWithNames`.
- Rows are read on this side, so ClickHouse's `input_format_*` settings do not apply, except to Parquet and the like. The few that do are the header ones above, `format_csv_delimiter` and `input_format_null_as_default`; the rest are refused.
- A large insert is not all or nothing: if a value is refused far into a file, rows before it may be in the table.
- ClickHouse reads floats inside arrays and maps quickly rather than exactly, so their last digit can change.
- A user with `readonly = 1` in ClickHouse cannot be sent limits, and one with `readonly = 2` can change them in SQL also on a `read_only` connection. `slaughter` then stops and says so: set the limits on the user instead. `read_only` alone works with both.
- The recent queries in `top` come from a table that can be large, so a tight `max_rows_read` or `max_time` can stop that view, and it says so. What is running always shows.
- Rows that you insert from a file or pipe do not count for `max_time` and `max_rows_read`.
- On a `read_only` connection, SQL with `= DEFAULT` for a setting is refused, as ClickHouse would let it turn `readonly` off. If your query looks for such a text, pass that with `--param`.
- `SLAUGHTER_CONNECTIONS` names another file for saved connections.
- `password_command` can ask you for something in the terminal. It does not get what you pipe into `slaughter`.
- `NO_COLOR=1` turns the colours off.
- Tables on a terminal stop after 10,000 rows, and `compact` after 100, except for `EXPLAIN`. Everything else prints all of them.

</details>
## What the server spends itself on

`slaughter drain` looks back a day, prints one page and ends: which queries, users and tables take the CPU, the memory and the disks.

```console
$ slaughter prod drain
db.example.com  ClickHouse 26.8   last 24h

CPU     10% of 4 CPUs, 24.9 CPU-seconds. In the busiest 1% of seconds 73% or more
        queries 93%, merges and mutations 4%, other work 1%
Memory  mostly 77.2 MiB, highest reading 1.1 GiB of 5.0 GiB; 1 query failed at a memory limit

 CPU SECONDS    RUNS     AVG      READ  READ/RUN  ROWS/RUN  OUT/RUN  USER     AGENT   QUERY
 42%    10.0      90    32ms   7.1 GiB  81.2 MiB      1.8M      140  grafana          6 like it: SELECT toStartOfHour(ts) AS hour, count()…
      heaviest run 1ea0f774-4a99-4079-9a4d-19f1ab51a76d
 33%    7.72     900     3ms  25.3 GiB  28.8 MiB      1.5M        7  app              SELECT * FROM shop.orders WHERE user_id = ? ORDER BY …
      heaviest run 6ff3c231-b6b5-4d0f-b56b-d7f300c08388

    PEAK   TYPICAL    RUNS  FAILED     AVG  USER     AGENT   QUERY
 1.1 GiB   640 MiB       3       1   151ms  app      claude  SELECT user_id, groupArray(payload) FROM shop.events GROUP BY user_id
      biggest run 2241f9ac-7bfc-472f-9ce0-8d390f385bcc

 CPU SECONDS  QUERIES  READ      SIZE  PEAK MEM  USER     AGENT
 42%    10.0       90   20%   7.1 GiB  38.5 MiB  grafana
 33%    7.72      900   74%  25.3 GiB   2.2 MiB  app

DISK     SIZE   RATIO    ROWS  READ         TABLE
 63%  207 MiB    1.8x    4.9M  3s ago       shop.events
 12% 41.8 MiB    3.0x    2.5M  not in 24h   shop.visits_2024

    SIZE  OF TABLE   RATIO  COLUMN
 172 MiB       83%    1.8x  payload of shop.events  String
```

`drain 90m`, `drain 12h` and `drain 7d` look back that long. `drain 2026-12-10` is that day and `drain 2026-12-07 2026-12-11` all days from the first to the last, by the server's clock.

- Queries that differ only in their values are one row, and `6 like it` are six that also differ a little further on: same first 150 characters, user and tables. READ/RUN, ROWS/RUN and OUT/RUN are what one run reads and returns, on average: above, 1.5 million rows to find 7. The second list has those that took the most memory in one run, and always the two that failed most often at a memory limit. TYPICAL is the median of all runs, within 2 or 3%; with an even number of them, the lower of the two in the middle. FAILED counts only that.
- It reads the logs that ClickHouse keeps, also the older ones that an upgrade renamed (`query_log_1`, ...). They can have gaps or begin later than you ask for, and then it says how much of the time they cover. `not in 24h` means that no query in that time read the table. It says nothing about the time before.
- Memory in use is logged once a second, so a short query can peak above the highest reading.
- On ClickHouse Cloud it reads the logs of all replicas, which takes `GRANT READ ON REMOTE`. Cloud replaces machines every few days, so there it can say `2 servers with 4 CPUs each (8 machines in turn)`. Elsewhere it is the server you are connected to.
- The user needs `GRANT SELECT ON system.*`. With less, it shows what it can and names the logs it could not read. ClickHouse does not tell a user about renamed logs that they may not read, so then it says that those would be missing.

