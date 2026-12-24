[← Slaughterhouse](../README.md)

# Find the cause

- **[`drain`](#drain)**: what uses up the server?
- **[`autopsy`](#autopsy)**: why was this one query slow, or why did it fail?

Both only read. They show facts next to what is usual, and the conclusion is yours, or your agent's. Values in queries stay hidden unless you add `--values`.

## Drain

`slaughter drain` looks back a day, prints one page and ends: which queries, users and tables take the CPU, the memory and the disks.

<div align="center"><img src="drain.png" alt="slaughter drain: CPU and memory of the last minutes, and the queries that took most of the CPU, with runs, average time and data read." width="860"></div>

`drain 90m`, `drain 12h` and `drain 7d` look back that long. `drain 2026-12-10` is that day and `drain 2026-12-07 2026-12-11` all days from the first to the last, by the server's clock.

<details>
<summary>A whole page, as text</summary>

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

</details>

<details>
<summary>How to read it</summary>

- Queries that differ only in their values are one row, and `6 like it` are six that also differ a little further on: same first 150 characters, user and tables. READ/RUN, ROWS/RUN and OUT/RUN are what one run reads and returns, on average: above, 1.5 million rows to find 7. The second list has those that took the most memory in one run, and always the two that failed most often at a memory limit. TYPICAL is the median of all runs, within 2 or 3%; with an even number of them, the lower of the two in the middle. FAILED counts only that.
- It reads the logs that ClickHouse keeps, also the older ones that an upgrade renamed (`query_log_1`, ...). They can have gaps or begin later than you ask for, and then it says how much of the time they cover. `not in 24h` means that no query in the log of that time read the table. It says nothing about the time before.
- Memory in use is logged once a second, so a short query can peak above the highest reading.
- On ClickHouse Cloud it reads the logs of all replicas, which takes `GRANT READ ON REMOTE`. Cloud replaces machines every few days, so there it can say `2 servers with 4 CPUs each (8 machines in turn)`. Elsewhere it is the server you are connected to.
- The user needs `GRANT SELECT ON system.*`. With less, it shows what it can and names the logs it could not read. ClickHouse does not tell a user about renamed logs that they may not read, so then it says that those would be missing.

</details>

## Autopsy

`slaughter autopsy QUERY_ID` puts what ClickHouse knows about one run on a page: why it was slow, took so much memory or failed is for you, or your AI agent, to conclude. It prints facts, not advice.

<div align="center"><img src="autopsy.png" alt="slaughter autopsy: a dashboard query that took 365 ms, usually 22 ms. It waited 519 ms for a CPU, usually 16 ms." width="820"></div>

This one read as many rows as ever. It was slow because it waited for a CPU: 519 ms over its threads, usually 16. Further down, the page shows who had the CPU instead.

<details>
<summary>More of a page, as text</summary>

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

MEANWHILE ON db1
  Queries    2 others overlapped it, and none that had begun by its end still runs
  By user    grafana 2 queries (CPU 4.2s)
...
NOT CHECKED
    queries and merges that ended more than an hour after it
```

</details>

IDs are in `drain`, and in `system.query_log`. It works with `GRANT SELECT ON system.query_log`; with `SELECT ON system.*`, `READ ON REMOTE` and `SELECT` on the tables it sees everything.

<details>
<summary>How to read it</summary>

There is more: the tables and their keys, what a view reads, where the time went, how full the server's memory was and the settings. "Usual" is the day before the run, or the 7 days if that has fewer than 50 runs; CPU, waits and data from object storage are from the last 50 of them. What could not be seen is always listed at the end, and "the part of the query log that could be read has no ..." says that some of it could not. That is also so if your user may not read some of the tables of a log: ClickHouse leaves those out without a word.

It looks through the query log of all replicas, also in the tables that ClickHouse set aside when it was upgraded. Values stay hidden without `--values`, as in `top`, and `--agent` makes it shorter. Values in sort keys, partition keys and indexes are hidden too.

</details>

## What they ask of your server

Where ClickHouse lets them set limits, each query of theirs may take at most 60 seconds and 1 GB of memory, or less if you have a stricter limit. Neither ever runs your query again.

<details>
<summary>Exactly what is sent, and when</summary>

What `autopsy`, `drain` and the trouble view of `top` ask the server themselves may take 60 seconds and 1 GB of memory a query, or less if your connection or user has a stricter limit, and is sent with `readonly = 1`. A user with `readonly = 2` keeps that, as ClickHouse lets nobody change it; it cannot write either. A user that may not change these settings asks without them. If `slaughter` cannot find out which limits hold, it sets none on time and memory, says so, and sends no `EXPLAIN`. What hits a limit is listed as not checked.

It only reads, and never runs the query again. To see which indexes the query uses, it asks for an `EXPLAIN`. ClickHouse can run parts of a query even for that, so it only does this if all of the query is on a list of what does no work then: no subquery like `WHERE id = (SELECT ...)`, no table functions, no dictionaries, only functions that calculate, and only tables that keep their rows themselves. The keys, skip indexes, projections and `ALIAS` columns of those tables may only calculate too. Otherwise it says why it did not. That `EXPLAIN` may take 5 seconds, 500 MB of memory and read 1 MB, or less if you have a stricter limit. One thing can escape it: a row policy like `id = (SELECT ...)`, if your user may not see row policies (`SHOW ROW POLICIES`). ClickHouse runs that subquery, within these limits, or without them if your user has `readonly = 1`, as such a user cannot send any.

</details>
