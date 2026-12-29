[← Slaughterhouse](../README.md)

# Find the cause

- **[`drain`](#drain)**: what uses up the server?
- **[`autopsy`](#autopsy)**: why was this one query slow, or why did it fail?

Both only read. They show facts next to what is usual, and the conclusion is yours, or your agent's. Values in queries stay hidden unless you add `--values`.

## Drain

`slaughter drain` looks back a day, prints one page and ends: which queries, users and tables take the CPU, the memory and the disks, and which tables cost the most to merge.

<div align="center"><img src="drain.png" alt="slaughter drain: CPU and memory of the last minutes, and the queries that took most of the CPU, with runs, average time and data read." width="860"></div>

`drain 90m`, `drain 12h` and `drain 7d` look back that long. `drain 2026-12-10` is that day and `drain 2026-12-07 2026-12-11` all days from the first to the last, by the server's clock. `drain --rows 40` lists 40 queries, users and tables with merges instead of the first few, and takes up to 500.

<details>
<summary>A whole page, as text</summary>

```console
$ slaughter prod drain 30m
localhost  ClickHouse 26.12   last 30m

CPU     8% of 16 CPUs, 41.9 CPU-minutes. In the busiest 1% of seconds 23% or more
        queries 90%, merges and mutations 7%, other work 1%
Memory  mostly 790 MiB, highest reading 2.7 GiB of 30.4 GiB; no query in the log failed at a memory limit

 CPU          MINUTES    RUNS     AVG      READ  READ/RUN  USER     QUERY
 42% ███▍        16.2    323K     2ms   474 GiB   1.5 MiB  web      SELECT id, product, amount, created_at FROM orders WHERE cu…
      heaviest run 723e7a9a-3bf5-45d0-a212-ad449ecb1470
 36% ██▉         13.7     366   703ms   153 GiB   429 MiB  reports  SELECT customer_city, product, uniqExact(customer_id) AS bu…
      heaviest run 8d2d540a-8229-4d6e-8746-3d6e16db6c18
 11% ▉           4.23    139K     1ms  51.6 GiB   389 KiB  web      SELECT path, count() AS views FROM page_views WHERE user_id…
      heaviest run e1544977-e938-4fe0-8bdf-3d551ad0613e
  5% ▍           2.00    1.6K    27ms   453 GiB   286 MiB  grafana  SELECT toStartOfHour(created_at) AS hour, sum(amount) AS re…
      heaviest run 5c8c58ad-093e-46f8-89f3-668f40b09fe5
  1% ▏           0.72   18.5K     2ms   7.6 GiB   432 KiB  web      SELECT coupon, count() FROM orders WHERE customer_id IN (?.…
      heaviest run c55e001e-51d8-452b-a7e2-461efb63e6ec
  1% ▏           0.44   22.7K     7ms   1.3 MiB      59 B  etl      INSERT INTO shop.page_views (user_id, path, referrer) SELEC…
      heaviest run a74b0d1e-ec0f-47b1-9ef9-a702d2c9f961
 <1%             0.28   22.7K    64ms  22.1 KiB       1 B  etl      INSERT INTO page_views (user_id, path, referrer) SELECT ?..
      heaviest run d5824d0f-8aa8-4419-a181-ba7c80a65a38
 <1%             0.16       4    1.0s   1.2 GiB   310 MiB  default  SELECT customer_id, groupArray(product), groupArray(created…
      heaviest run 8face863-10ac-4cf2-bdce-f78506c54eab

    PEAK   TYPICAL    RUNS  FAILED     AVG  USER     QUERY
 2.1 GiB   1.6 GiB       4            1.0s  default  SELECT customer_id, groupArray(product), groupArray(created_at) FROM order…
      biggest run 15cbec16-182b-4c43-80b9-50c58651adb5
 1.4 GiB   1.1 GiB     366           703ms  reports  SELECT customer_city, product, uniqExact(customer_id) AS buyers, sum(amoun…
      biggest run f8028e8b-bbbc-49e6-a91b-b94cd2c0a79e
10.2 MiB   558 KiB     194            18ms  etl      INSERT INTO sessions SELECT generateUUIDv4(), user_id, min(at), dateDiff(?…
      biggest run 5541ff21-6c67-4f89-b92a-7c66e9d71a53
 9.6 MiB   1.2 MiB    1.6K            27ms  grafana  SELECT toStartOfHour(created_at) AS hour, sum(amount) AS revenue FROM orde…
      biggest run 5c8c58ad-093e-46f8-89f3-668f40b09fe5
 4.3 MiB   3.4 MiB   22.7K             7ms  etl      INSERT INTO shop.page_views (user_id, path, referrer) SELECT ?.. FORMAT Na…
      biggest run 5cfeba8a-ba89-4773-8033-fd2478b1d544
 3.3 MiB   3.3 MiB     108            14ms  etl      INSERT INTO shop.sessions (id, user_id, at, seconds) SELECT generateUUIDv4…
      biggest run 3ff6f2d1-7178-4170-acdd-457f4d51c3fb

 CPU          MINUTES  QUERIES  READ      SIZE  PEAK MEM  USER
 55% ████▌       21.2     481K   46%   533 GiB   3.3 MiB  web
 36% ██▉         13.7      655   13%   153 GiB   1.4 GiB  reports
  5% ▍           2.00     2.7K   39%   453 GiB   9.6 MiB  grafana
  2% ▏           0.79    45.7K   <1%  11.3 GiB  10.2 MiB  etl
 <1%             0.16        8   <1%   1.2 GiB   2.1 GiB  default

DISK              SIZE   RATIO    ROWS  READ         TABLE
 47% ███▊      552 MiB    2.1x   12.0M  1s ago       shop.page_views
 20% █▋        245 MiB    3.0x   25.0M  1s ago       shop.orders
 19% █▋        230 MiB   34.2x   25.4M               system logs  processors_profile_log 114 MiB, query_log 108 MiB, part_log 5…
 11% ▉         131 MiB    3.1x   15.0M  not in 30m   shop.orders_2024
 <1% ▏        11.5 MiB    1.7x    729K  not in 30m   shop.sessions
Not in 30m: no query in the log of that time read it. What came before is not known.

    SIZE  OF TABLE   RATIO  COLUMN
 505 MiB       91%    2.0x  body of shop.page_views  String
79.4 MiB       32%    2.4x  id of shop.orders  UInt64
71.6 MiB       29%    1.3x  created_at of shop.orders  DateTime
54.3 MiB       22%    3.5x  amount of shop.orders  Decimal(10, 2)
```

</details>

<details>
<summary>How to read it</summary>

- Queries that differ only in their values are one row, and a row that says `6 like it` stands for six that also differ a little further on: same first 150 characters, user and tables. READ/RUN is what one run reads, on average: above, 286 MiB each time a dashboard draws its hours. A wider terminal also shows ROWS/RUN and OUT/RUN, the rows that one run reads and returns, and TYP CPU and MAX CPU, what the median run and the heaviest took. The second list has those that took the most memory in one run, and always the two that failed most often at a memory limit. TYPICAL is the median of all runs, within 2 or 3%; with an even number of them, the lower of the two in the middle. FAILED counts only that.
- The heaviest run can be an odd one, from just after a restart for example. The typical run is one that took about as much CPU as the median; `same` means that the heaviest did too. `autopsy` takes the ID of either.
- Merges are by the CPU that they took. Many small inserts make many merges, and no query shows that work, unless it was an `OPTIMIZE`. WRITTEN is the size of the parts that they made. The system logs are one row there, with the three that took most.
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

`drain` gives the ID of the heaviest run of each query and of a typical one. Others are in the query log, unless they expired or a setting kept them out. An upgrade of ClickHouse renames that to `query_log_1` and so on, and each server of a cluster has its own, so this finds the most:

```sql
SELECT event_time, query_id, query_duration_ms
FROM clusterAllReplicas('default', merge('system', '^query_log(_[0-9]+)?$'))   -- on a single server: merge('system', '^query_log(_[0-9]+)?$')
WHERE event_date = '2026-12-09' AND toInt8(type) = 2 AND user = 'grafana'
ORDER BY query_duration_ms DESC LIMIT 20
```

`autopsy` works with `GRANT SELECT ON system.query_log`; with `SELECT ON system.*`, `READ ON REMOTE` and `SELECT` on the tables it sees everything.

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
