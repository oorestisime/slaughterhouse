[← Slaughterhouse](../README.md)

# Tables and columns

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

`--examples` adds up to three values to each column of one table. They are real values, maybe of real people, so it is off unless you ask. They come from the first 100 rows the server finds, and it gives up early where a row policy hides nearly everything, so this is cheap on a table of any size.

<details>
<summary>Good to know</summary>

- The biggest tables come first. Above 30 tables, each gets one line without its columns. A name that is both a table in the current database and a database is taken as the table, and the last line says so.
- A user sees the tables and columns they may read, and needs no other rights; `readonly = 1` is fine. The definition of a view is shown as it is, so a password that someone wrote into one is too.

</details>

## Compare two servers

`slaughter diff` shows how the tables of two [saved connections](connections.md#saved-connections) differ. It only reads.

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

The exit code is 0 if all is the same, 1 if something differs and 2 if it could not compare, so it can stop a deployment.

<details>
<summary>What it compares</summary>

It compares columns with their types, defaults, codecs and TTLs, and their order; engines, sort keys, partitions, indexes, projections, constraints and settings; the queries of views; and dictionaries. The same table counts as the same if it is a `MergeTree` here and a `SharedMergeTree` on ClickHouse Cloud, if the two databases have different names, or if two versions of ClickHouse write it down differently.

It leaves out only this: comments, who a view runs as, which disks a table is on, and where dictionaries and tables such as `Kafka`, `URL` or `Distributed` get their rows. Anything else in the statement that creates a table counts, also what this version does not know yet. If in doubt, it reports a difference: between databases with different names, that can be a view that has the name of its own in `merge('shop', ...)` or `IN (shop.ids)`. What may hold a login is compared but not shown, such as the arguments of `url()` and `remote()`. Where ClickHouse itself hides a part, nobody can compare it, and the last lines name the table.

Both users need `SELECT` on the tables. A table that one of them cannot see at all looks like one that is not there.

</details>
