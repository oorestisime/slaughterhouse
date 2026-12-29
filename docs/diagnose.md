[← Slaughterhouse](../README.md)

# Find the cause

- **[`drain`](#drain)**: what uses up the server?
- **[`autopsy`](#autopsy)**: why was this one query slow, or why did it fail?

Both only read. They show facts next to what is usual, and the conclusion is yours, or your agent's. Values in queries stay hidden unless you add `--values`.

## Drain

`slaughter drain` looks back a day, prints one page and ends: which queries, users and tables take the CPU, the memory and the disks, and which tables cost the most to merge.

<div align="center"><img src="drain.png" alt="slaughter drain: CPU and memory of the last minutes, and the queries that took most of the CPU, with runs, average time, data read, and the IDs of the heaviest and of a typical run." width="860"></div>

`drain 90m`, `drain 12h` and `drain 7d` look back that long. `drain 2026-12-10` is that day and `drain 2026-12-07 2026-12-11` all days from the first to the last, by the server's clock. `drain --rows 40` lists 40 queries, users and tables with merges instead of the first few, and takes up to 500.

<details>
<summary>A whole page, as text</summary>

```console
$ slaughter prod drain 10m
localhost  ClickHouse 26.12   last 10m

CPU     7% of 16 CPUs, 12.6 CPU-minutes. In the busiest 1% of seconds 22% or more
        queries 93%, merges and mutations 4%, other work 2%
Memory  mostly 861 MiB, highest reading 2.3 GiB of 30.4 GiB; no query in the log failed at a memory limit

 CPU          MINUTES    RUNS     AVG      READ  READ/RUN  USER     QUERY
 46% ███▋        5.44    110K     2ms   171 GiB   1.6 MiB  web      SELECT id, product, amount, created_at FROM orders WHERE cu…
      heaviest run c90cea5b-5f88-4ab3-9a8e-d1e8f716ffae   typical run 80df40e2-4d32-4bd0-a9b8-3a6f560a5ddd
 35% ██▊         4.15     128   544ms  53.6 GiB   429 MiB  reports  SELECT customer_city, product, uniqExact(customer_id) AS bu…
      heaviest run 4626b5d9-49cb-46db-aa3d-031d02d6049f   typical run 41bfaa58-1942-439d-8c57-aa9f9421f800
  8% ▊           1.04   47.8K     1ms   7.8 GiB   172 KiB  web      SELECT path, count() AS views FROM page_views WHERE user_id…
      heaviest run 497c6177-f618-444a-9d0e-4aacfe072dcc   typical run f6e923b3-477a-411d-ba93-78a13c76d73f
  5% ▍           0.61     550    23ms   154 GiB   286 MiB  grafana  SELECT toStartOfHour(created_at) AS hour, sum(amount) AS re…
      heaviest run 1a8cf1f7-c33e-46c2-8899-a5161562afaa   typical run dec7fd35-5603-4df0-9f22-c25a34cf7864
  2% ▏           0.26    6.3K     2ms   2.6 GiB   432 KiB  web      SELECT coupon, count() FROM orders WHERE customer_id IN (?.…
      heaviest run 1f363769-35cf-4cdf-a417-58ab99d012d7   typical run 18283b37-32e8-41db-aad3-9f4adb1ec909
  1% ▏           0.16    8.2K     2ms   399 KiB      50 B  etl      INSERT INTO shop.page_views (user_id, path, referrer) SELEC…
      heaviest run 5d26cc7c-496e-4fdd-b0a9-a5f514034339   typical run 642a2d54-04b9-444c-93cb-e3b94c668fc1
 <1% ▏           0.10    8.2K    60ms   8.0 KiB       1 B  etl      INSERT INTO page_views (user_id, path, referrer) SELECT ?..
      heaviest run a667898b-23df-40e3-9663-670f6cc46c32   typical run e0e415d2-d32b-44c5-9d42-555c33fff759
 <1%             0.03     365     2ms   3.3 GiB   9.2 MiB  grafana  SELECT quantile(?)(duration) FROM page_views WHERE at > now…
      heaviest run 0ee0f690-48b4-4795-abab-69e057f7117a   typical run 98ab52c5-0bba-40f4-aa4a-e7ee9101b5a5

    PEAK   TYPICAL    RUNS  FAILED     AVG  USER     QUERY
 1.2 GiB   431 MiB     128           544ms  reports  SELECT customer_city, product, uniqExact(customer_id) AS buyers, sum(amoun…
      biggest run bd86d968-f364-47af-a572-4a6f8f7f02f9
 4.3 MiB   3.4 MiB    8.2K             2ms  etl      INSERT INTO shop.page_views (user_id, path, referrer) SELECT ?.. FORMAT Na…
      biggest run b159b96d-8442-44ca-8c63-d5f378b643a8
 4.0 MiB   3.7 MiB      65            12ms  etl      INSERT INTO sessions SELECT generateUUIDv4(), user_id, min(at), dateDiff(?…
      biggest run 514bf0a2-45c5-458f-8234-53fffa05d334
 3.4 MiB   3.4 MiB      12             1ms  etl      INSERT INTO shop.sessions (id, user_id, at, seconds) SELECT generateUUIDv4…
      biggest run 01ed2e94-9579-434d-a8d1-03637f1923b5
 3.3 MiB   1.2 MiB     550            23ms  grafana  SELECT toStartOfHour(created_at) AS hour, sum(amount) AS revenue FROM orde…
      biggest run 46ba0e4e-fd84-44d0-882f-63d2a9966602
 3.0 MiB   1.2 MiB     365             2ms  grafana  SELECT quantile(?)(duration) FROM page_views WHERE at > now() - ?
      biggest run 3490f4b8-63e1-40d1-b54a-175d9f7b6b9e

 CPU          MINUTES  QUERIES  READ      SIZE  PEAK MEM  USER
 57% ████▌       6.74     164K   45%   182 GiB   2.7 MiB  web
 35% ██▊         4.15      226   13%  53.6 GiB   1.2 GiB  reports
  5% ▍           0.64      915   39%   157 GiB   3.3 MiB  grafana
  2% ▎           0.29    16.4K    1%   6.1 GiB   4.3 MiB  etl

 CPU          MINUTES  MERGES   WRITTEN  PEAK MEM  MERGES AND MUTATIONS OF
 90% ███████▎    0.46     850   764 MiB   152 MiB  system logs  processors_profile_log 0.13, metric_log 0.11, query_log 0.10; m…
  9% ▊           0.05    1.7K   8.7 MiB   7.2 MiB  shop.page_views
 <1%            <0.01      11  14.3 MiB   8.7 MiB  shop.sessions

DISK              SIZE   RATIO    ROWS  READ         TABLE
 33% ██▋       265 MiB    2.8x   12.0M  2s ago       shop.page_views
 32% ██▋       260 MiB    2.8x   25.0M  2s ago       shop.orders
 17% █▍        138 MiB    3.2x   15.0M  not in 10m   shop.orders_2024
 15% █▎        124 MiB   26.4x   10.6M               system logs  processors_profile_log 72.8 MiB, query_log 48.4 MiB, part_log…
 <1%           3.2 MiB    1.7x    204K  not in 10m   shop.sessions
Not in 10m: no query in the log of that time read it. What came before is not known.

    SIZE  OF TABLE   RATIO  COLUMN
 190 MiB       71%    1.7x  body of shop.page_views  String
81.2 MiB       31%    1.2x  created_at of shop.orders  DateTime
79.4 MiB       30%    2.4x  id of shop.orders  UInt64
54.3 MiB       20%    3.5x  amount of shop.orders  Decimal(10, 2)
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
