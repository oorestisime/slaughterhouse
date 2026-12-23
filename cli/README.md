# slaughter

A small ClickHouse client for the terminal: queries, inserts from files and pipes, a prompt with completion, and a live view of what the server is doing. One 2.7 MB file, ready in a millisecond.

```console
$ slaughter "SELECT city, count() AS visits, avg(seconds) AS avg FROM visits GROUP BY city ORDER BY city"
 city   │ visits │   avg
────────┼────────┼───────
 Athens │   1204 │ 31.25
 Berlin │    873 │  28.5
2 rows in 3 ms
```

Built with [slaughterhouse](https://github.com/oorestisime/slaughterhouse), a ClickHouse library for [Blood](https://github.com/anomalyco/blood).

## Install

With Blood 0.0.19 on Linux or macOS:

```sh
git clone https://github.com/oorestisime/slaughter && cd slaughter
scripts/build.sh            # makes bin/slaughter
```

## Connect

```sh
slaughter --url "clickhouse://me@abc.clickhouse.cloud/shop"
slaughter --host db.local:9000 -u me -d shop
```

The environment works too: `CLICKHOUSE_URL`, or `CLICKHOUSE_HOST`, `CLICKHOUSE_PORT`, `CLICKHOUSE_USER`, `CLICKHOUSE_PASSWORD` and `CLICKHOUSE_DATABASE`. Keep the password there, as other users of the computer can read command lines. TLS is on for port 9440 and ClickHouse Cloud, or with `--tls`.

## Query

```sh
slaughter "SELECT * FROM visits LIMIT 10"            # a table on a terminal, tab-separated in a pipe
slaughter -f json "SELECT * FROM visits" > out.json
slaughter "SELECT * FROM visits WHERE id = 7\G"      # one value per line
slaughter --param city=Athens "SELECT count() FROM visits WHERE city = {city:String}"
slaughter < schema.sql                               # several statements
```

Formats: `table`, `vertical`, `csv`, `csvwithnames`, `tsv`, `tsvwithnames`, `json`, `jsonl`, `markdown`, `null`. `FORMAT CSV` in the query works as well.

## Insert

```sh
slaughter "INSERT INTO visits" < visits.csv
cat events.jsonl | slaughter "INSERT INTO events"
slaughter "INSERT INTO visits (id, city) VALUES (1, 'Athens')"
```

It tells CSV, TSV and JSON apart by itself, and notices a first line with column names. What is missing takes the column's default: an empty CSV field, or a name that a JSON row leaves out. Dates can be ISO 8601 or Unix times; bare numbers in JSON and `VALUES` mean what they mean to ClickHouse. A number that does not fit its column is an error, not a different number.

## Prompt

`slaughter` without SQL opens a prompt. Tab completes tables, columns, functions and keywords, Ctrl-R searches history, brackets and quotes left open start a new line, and Ctrl-C stops the running query. History is in `~/.local/state/slaughter/history`; a line that starts with a space, or looks like it has a password or key in it, is not kept.

## Watch the server

```console
$ slaughter top
localhost  ClickHouse 26.1   3 queries   3.7 GiB memory   155M rows/s   1 merge

   TIME  USER          KIND         MEMORY     ROWS   ROWS/S  DONE  QUERY
  15.1s  default       Select          0 B     1.8B     121M    9%  SELECT count() FROM events WHERE email = ?
   4.2s  default       Select      3.4 GiB     134M    32.0M   33%  SELECT uniqExact(user) FROM visits WHERE day > ?
   4.0s  default       Insert      269 MiB     5.7M     1.2M   47%  INSERT INTO daily SELECT * FROM visits

   TIME  DONE       SIZE     MEMORY  PARTS  MERGE
   0.7s   34%    1.3 GiB   57.5 MiB      6  default.visits
```

Values in queries are replaced by `?` on the server, so nobody's email ends up on your screen. `v` or `--values` shows them, and `--no-text` leaves out queries altogether, along with the key that stops them. Enter shows a whole query, `k` stops it, `s` changes the order. `--once` prints one look and ends.

It needs to read two tables, and this user can do nothing else:

```sql
CREATE USER watcher IDENTIFIED BY '...' SETTINGS readonly = 1;
GRANT SELECT ON system.processes TO watcher;
GRANT SELECT ON system.merges TO watcher;
```

<details>
<summary>Good to know</summary>

- `top` shows the one server it is connected to. A ClickHouse Cloud service has several.
- `Variant`, `Dynamic` and `AggregateFunction` columns need a cast in the query, as in `x::String`.
- When you stop a query, ClickHouse sends its full text back. `top` drops it.
- ClickHouse's own `input_format_csv_detect_header=0` and `input_format_tsv_detect_header=0`, with `--set`, keep a first line that looks like column names.
- Rows are read on this side, so ClickHouse's `input_format_*` settings do not apply. The few that do are the header ones above, `format_csv_delimiter` and `input_format_null_as_default`; the rest are refused.
- A large insert is not all or nothing: if a value is refused far into a file, rows before it may be in the table.
- ClickHouse reads floats inside arrays and maps quickly rather than exactly, so their last digit can change.
- Tables on a terminal stop after 10,000 rows. Everything else prints all of them.

</details>

## Tests

```sh
blood test
scripts/compare.py 9000     # output against clickhouse client, byte for byte
scripts/inserts.py 9000     # random rows of 40 types, in and back out, and what must be refused
```

MIT
