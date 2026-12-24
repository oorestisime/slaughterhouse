[← Slaughterhouse](../README.md)

# Queries, inserts and formats

```sh
slaughter "SELECT * FROM visits LIMIT 10"            # a table on a terminal, tab-separated in a pipe
slaughter -f json "SELECT * FROM visits" > out.json
slaughter "SELECT * FROM visits WHERE id = 7\G"      # one value per line
slaughter --param city=Athens "SELECT count() FROM visits WHERE city = {city:String}"
slaughter < schema.sql                               # several statements
```

Formats: `table`, `vertical`, `csv`, `csvwithnames`, `tsv`, `tsvwithnames`, `json`, `jsonl`, `markdown`, `compact`, `null`. `FORMAT CSV` in the query works as well.

## Insert

```sh
slaughter "INSERT INTO visits" < visits.csv
cat events.jsonl | slaughter "INSERT INTO events"
slaughter "INSERT INTO visits (id, city) VALUES (1, 'Athens')"
```

It tells CSV, TSV and JSON apart by itself, and notices a first line with column names. What is missing takes the column's default: an empty CSV field, or a name that a JSON row leaves out. Dates can be ISO 8601 or Unix times; bare numbers in JSON and `VALUES` mean what they mean to ClickHouse. In all of these, a number that does not fit its column is an error, not a different number.

## Prompt

<div align="center"><img src="prompt.png" alt="The slaughter prompt: a dripping red logo, a coloured query with its result, an error that names the right column, and a list of columns to complete." width="820"></div>

`slaughter` without SQL opens a prompt. Tab completes tables, columns, functions and keywords, `\d` and `\d visits` show [tables and columns](tables.md), Ctrl-R searches history, brackets and quotes left open start a new line, and Ctrl-C stops the running query. History is in `~/.local/state/slaughter/history`; a line that starts with a space, or looks like it has a password or key in it, is not kept.

## Parquet, Arrow, ORC and Avro

```sh
slaughter -f parquet "SELECT * FROM visits" > visits.parquet
slaughter "INSERT INTO visits" < visits.parquet
```

ClickHouse itself writes and reads these, over its HTTP port: 8443 with TLS, as on ClickHouse Cloud, 8123 without, or `--http-port`. Files are streamed, so they can be larger than memory. An ORC or Arrow stream file needs its format named, as in `INSERT INTO visits FORMAT ORC`.

## Short results

```console
$ slaughter --agent claude "SELECT id, city, note FROM visits"
id UInt64	city LowCardinality(String)	note Nullable(String)
1	Athens	\N
...
9	Berlin	Asked for a table by the window, then for…(+1234 chars)
# 9 rows in 3 ms, read 9 rows (1.7 KiB). Long values are cut; FORMAT Vertical shows them whole.
```

With `--agent NAME` or `SLAUGHTER_AGENT`, results are `compact` unless you name another format; `-f compact` gives the same to anyone. No result is much over 30 KB, whatever the query: it stops after 100 rows, or `--rows N` with 0 for no limit, cuts values at about 200 characters, and leaves out columns when there are hundreds. Up to 5 rows are left whole as long as they take less than 15 KB, so `SHOW CREATE TABLE` and a JSON document are not cut, and `EXPLAIN` stops only at 30 KB. The last line begins with `# ` and says what is missing. If it is not there, the result is not complete.

<details>
<summary>How short results look exactly</summary>

Values are escaped as in TSV. Control characters are written like `\x1b`, bytes that are not UTF-8 become `�`, and a row that begins with `# ` starts with `\x23` instead, so no row looks like the last line. `WITH TOTALS` adds a line `# totals: ...` ahead of that one, and the setting `extremes` adds `# min: ...` and `# max: ...`. A single value of several lines is printed as it is, and the first line says how many there are: `statement String, as 14 lines of plain text:`.

</details>

<details>
<summary>Good to know</summary>

- Columns go by name, and `ID` is not `id`. ClickHouse leaves out columns that the table does not have, gives those that the file does not have their default, and wraps numbers that are too large for their column. For Parquet, `SETTINGS input_format_parquet_allow_missing_columns = 0` makes a missing one an error, and `input_format_parquet_case_insensitive_column_matching = 1` takes `ID` for `id`.
- Parquet, Arrow, ORC and Avro use a connection of their own, so they do not see temporary tables. If an export fails halfway, `slaughter` says so and ends with an error, and the file is not complete. If the pipe pauses for 30 seconds, the server gives up, and the export or insert fails. A query stopped with Ctrl-C before its first rows may go on for a while on the server. The count after an insert includes rows that materialized views wrote.
- A large insert is not all or nothing: if a value is refused far into a file, rows before it may be in the table.
- Rows are read on this side, so ClickHouse's `input_format_*` settings do not apply, except to Parquet and the like. The few that do are the header ones above, `format_csv_delimiter` and `input_format_null_as_default`; the rest are refused.
- ClickHouse's own `input_format_csv_detect_header=0` and `input_format_tsv_detect_header=0`, with `--set`, keep a first line that looks like column names. A second line that looks like their types has to match the table; if it is a row, name the format, as in `FORMAT CSVWithNames`.
- ClickHouse reads floats inside arrays and maps quickly rather than exactly, so their last digit can change.
- Rows from here cannot go into `Variant` and `Dynamic` columns. `INSERT INTO ... SELECT` can. A user with `readonly = 1` cannot read a `Dynamic` column with values of more types than it has room for, usually 32, without a cast.
- `AggregateFunction` columns hold unfinished results. Read them with `finalizeAggregation(x)`, or over many rows with the function's name and `Merge`, as in `sumMerge(x)`.
- Totals and extremes come where ClickHouse puts them: below an empty line in CSV and TSV, under a title in tables and `vertical`, and with a key of their own in `json`. `jsonl` and `markdown` leave them out, as in ClickHouse; `WITH ROLLUP` has them as rows. A result that was stopped or cut short has none.
- `INTO OUTFILE` and `FROM INFILE` are `> file` and `< file` here.
- Tables on a terminal stop after 10,000 rows, and `compact` after 100, except for `EXPLAIN`. Everything else prints all of them.
- In `compact`, the count after `INSERT ... SELECT` includes rows that materialized views wrote.
- `NO_COLOR=1` turns the colours off.

</details>
