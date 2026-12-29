[← Slaughterhouse](../README.md)

# The library

A native ClickHouse client for [Blood](https://blood-lang.org). It powers [`slaughter`](../README.md#slaughter-the-client), the client for the terminal.

[Quick start](#quick-start) · [Batching](#many-small-inserts) · [Benchmarks](#benchmarks) · [Types](#types) · [TLS](#tls) · [Errors](#errors) · [Not yet](#not-yet)

```rust
@derive(slaughter.Row)
struct Visit { id: u64, page: str, seconds: Option<f64>, tags: Vec<str> }

let c = slaughter.Conn.open(slaughter.Config { host: "localhost" })?
defer c.close()

c.insert_rows<Visit>("visits", visits)?
for v in c.rows<Visit>("SELECT * FROM visits LIMIT 10")? {
    std.sys.Stdio.eprintln("${v.id} ${v.page}")
}
```

- **Native.** ClickHouse's own protocol, straight over TCP, with LZ4, ZSTD and TLS 1.3. Your SQL goes out exactly as you wrote it.
- **Fast.** Beats or matches the C++, Go and Rust clients in [11 of 12 benchmarks](#benchmarks), and uses the least CPU of them all against ClickHouse Cloud.
- **Rows are structs.** Derive `Row` once to read and insert. Columns match fields by name, with the types checked.
- **Batching built in.** Push rows from any task, and they go in together. It survives a ClickHouse restart without losing one.
- **Pooling that can't leak.** Forget to return a connection and your program doesn't compile.
- **Correct.** 210 checks match ClickHouse's own client, byte for byte.
- **Tough.** Over 10,000 corrupted server responses. Zero crashes, zero hangs.

## Quick start

You need [Blood](https://github.com/anomalyco/blood). This is tested with 0.0.20, 0.0.22, 0.0.25 and 0.0.26. In an empty folder, save this as `package.blood`:

```rust
Package {
    name: "app"
    entry: "app.main"
    deps: [Dep {
        name: "slaughter"
        source: .Git { url: "https://github.com/oorestisime/slaughterhouse", tag: "v0.8.1" }
        caps: [.Clock, .Fs, .Net, .Random]
    }]
    grants: [
        Grant { via: ["slaughter", "tls"], caps: [.Fs] }
        Grant { via: ["slaughter", "tls.io"], caps: [.Fs, .Net] }
    ]
}
```

File access is only for reading your system's trusted certificates and time zones. The package is called `slaughter`, not `slaughterhouse`, and `blood pkg add` refuses it until the two `grants` are there.

Save this next to it as `main.blood`:

```rust
namespace app

@derive(slaughter.Row)
struct Visit { id: u64, page: str, seconds: Option<f64>, tags: Vec<str> }

fn run() needs { slaughter.Dial, std.sys.Stdio } fails { slaughter.Error } {
    let c = slaughter.Conn.open(slaughter.Config { host: "localhost" })?
    defer c.close()

    c.exec("CREATE TEMPORARY TABLE visits (id UInt64, page String, seconds Nullable(Float64), tags Array(String))")?
    c.insert_rows<Visit>("visits", [Visit { id: 1, page: "/home", seconds: .Some(2.5), tags: ["new"] }])?
    for v in c.rows<Visit>("SELECT * FROM visits")? {
        std.sys.Stdio.eprintln("${v.id} ${v.page}")
    }
}

pub fn main() -> u8 {
    provide { std.sys.Host } {
        try { run()?; 0 } catch { err => { std.sys.Stdio.eprintln(std.text.show(err)); 1 } }
    }
}
```

`provide { std.sys.Host }` is where `main` hands out the system's network, clock and terminal. Without it, this doesn't compile.

With ClickHouse on port 9000, and no password for the user `default`, this prints `1 /home`:

```sh
blood pkg lock
blood run
```

[The tour](../dev/tour.blood) is a complete program that inserts, queries and uses a pool. To run it from a clone of this repository, with ClickHouse on port 9000 (it only makes a temporary table, so yours are safe):

```sh
blood run dev.tour.main -- 9000
```

This repository itself is pinned to Blood 0.0.20. With 0.0.25 or newer, put `BLOOD_TOOLCHAIN=0.0.20` in front of the command.

### Pass values safely

Use parameters. The server fills them in, so they are never read as SQL, and arrive exactly as you gave them.

```rust
let visits = c.rows_with<Visit>("SELECT * FROM visits WHERE page = {page:String}", slaughter.Options {
    params: [slaughter.Pair { name: "page", value: "/home" }],
})?
```

`Options` also takes `settings` and a query `id`.

### Read a lot of rows

Go through the columns a block at a time. This is the fast path, and it reuses the block's memory.

```rust
let b = slaughter.Block.new()
let total = 0u64
c.query("SELECT id FROM visits")?
while c.next(mut b)? {
    for i in 0u64..b.rows { total += b.columns[0].u64_at(i) }
}
```

`b.decode<Visit>()` turns one block into structs. `c.cancel()` stops a query early. To show progress or stop a query that has no rows yet, read with `c.step(mut b, 100)`, which waits 100 ms at most for the next packet to begin, and look at `c.progress`.

### Read any query as text

When you don't know the columns until the query runs, as in a dashboard or an admin tool, `text_rows` gives you their names and every value as text:

```rust
let r = c.text_rows("SELECT * FROM visits LIMIT 100")?
std.sys.Stdio.eprintln(std.text.join(r.names, " | "))
for row in r.rows {
    for cell in row { std.sys.Stdio.eprintln(cell ?? "(null)") }
}
```

Values look the way ClickHouse's own client writes them. A null is `None`, so you can tell it from an empty string or the text `NULL`. Bytes that aren't UTF-8 become `�`; select `hex(x)` if you need them. The names come back without rows too. `text_rows_with` takes `Options`, and `json: true` in the `Config` lets [`JSON` columns](#json) through.

It keeps the whole result in memory. For a large one, add a `LIMIT`, or go a block at a time as above, with `b.decode_text(zone)?` for the rows of each block and `b.columns[i].name` for the names. The zone is yours to give: `c.server.timezone`, or the `session_timezone` if the query has one, as a block doesn't know it.

Times whose type names no zone are in the server's zone, or in the `session_timezone` you pass in `Options`. One set in another way, such as in the SQL, isn't seen. Zones other than UTC come from `/usr/share/zoneinfo`, so a bare container needs `tzdata`.

### Insert

```rust
c.insert_rows<Visit>("visits", [
    Visit { id: 1, page: "/home", seconds: .Some(2.5), tags: ["new"] },
])?
```

Columns without a field get their default. Rows go out in blocks of 65,536, so if a large insert fails partway, earlier blocks may already be stored. Check before you retry it.

You can also fill the columns yourself, which is about 5% faster:

```rust
let b = slaughter.Block.new()
c.insert("INSERT INTO visits (id, page) VALUES", mut b)?
b.columns[0].push_u64(1)
b.columns[1].push_str("/home")
b.rows = 1
c.send(b)?
c.finish()?
```

Call `send` once per block, then `finish`. `send` refuses a block whose names, types, row counts or values don't fit the table, before any of it goes out.

### Many small inserts

ClickHouse wants a few large inserts. Services have many small ones. A `Batcher` sits in between: push rows from any task, and it inserts them together.

```rust
let q = slaughter.Batcher.new<Visit>("visits", slaughter.BatcherConfig { conn: config })?
defer q.close()

scope {
    let writer = fork { q.run(|rows: Vec<Visit>, why: slaughter.Error| { /* log or save them */ }) }
    defer { q.finish(); writer.join_ok() }

    q.push(visit)?        // Queued, and on its way within a second
    q.store([visit])?     // Returns once it is stored
}
```

- **A batch goes out** after 1 second, 50,000 rows or 32 MB, whichever comes first. `push_all` queues a list, all of it or none.
- **When ClickHouse is down or overloaded,** rows wait in memory and the batcher keeps trying. Once 256 MB wait, `push` fails, so your service can tell its callers to slow down. `q.stats()` shows how many wait, and why.
- **A row that doesn't fit its columns** fails its own `push`, before it can hold up anyone else's.
- **A batch ClickHouse refuses,** for a broken constraint, a dropped table or an `ALTER` it no longer fits, goes to the function you gave `run`, with the reason. So do rows still waiting 10 seconds after `finish`. Some of them may be stored all the same, such as when the connection died before the answer came or a materialized view failed. Check before you insert them again.
- **No duplicates from retries,** if the table remembers recent inserts. Replicated tables do. For a plain `MergeTree`, add `SETTINGS non_replicated_deduplication_window = 1000`. ClickHouse keeps track per partition, so partition by something in the row, not by the time of the insert.

All the limits are in `BatcherConfig`. Waiting rows live in your process, so if it is killed, they are gone. Use `store` where that matters.

[The example](../example) is a small service built on it. Your apps post every LLM call they make, and a page shows what they cost, live:

<div align="center"><img src="example.png" alt="A dark page: LLM spend in the last 10 minutes, a bar chart by model, and tables by model and team." width="760"></div>

### Share connections

```rust
let p = slaughter.Pool.new(slaughter.PoolConfig { conn: config, size: 10 })?
defer p.close()

let l = p.acquire()?
defer p.release(move l)
l.conn.exec("SELECT 1")?
```

`acquire` replaces connections the server has closed, and fails if none comes free within `wait_ms`. A connection returned in the middle of a query is closed, not reused. `SET` stays with a connection for its next user, so prefer per-query `settings`.

## Benchmarks

Against [clickhouse-cpp](https://github.com/ClickHouse/clickhouse-cpp), [ch-go](https://github.com/ClickHouse/ch-go), [clickhouse-go](https://github.com/ClickHouse/clickhouse-go) and the [Rust crate](https://github.com/ClickHouse/clickhouse-rs). Every client reads every value and has to get the same checksum.

### Next to the server

**First or level in 11 of 12 tests.** clickhouse-cpp takes the last one, by 6%. Elapsed seconds with LZ4, lower is better:

<div align="center"><img src="bench.svg" alt="Elapsed seconds per client. The numbers are in bench/results.json." width="880"></div>

### Against ClickHouse Cloud

**The least client CPU in every test.** CPU seconds, over TLS with LZ4:

| | Slaughterhouse | clickhouse-cpp | ch-go | clickhouse-go | Rust crate* |
|---|---:|---:|---:|---:|---:|
| 20-column table | **0.066** | 0.106 | 0.164 | 0.440 | 0.228 |
| Text | **0.046** | 0.082 | 0.118 | 0.212 | 0.090 |
| Nullable, dictionary, array | **0.073** | 0.103 | 0.137 | 0.874 | 0.257 |
| Integers | **0.031** | 0.051 | 0.060 | 0.118 | 0.083 |
| Insert | **0.086** | 0.104 | 0.155 | 0.295 | 0.153 |
| Small queries | **0.006** | 0.013 | 0.026 | 0.027 | 0.039 |

Elapsed time is mostly the network's, so there everyone is close.

<details>
<summary>Elapsed seconds, and how we measured</summary>

| | Slaughterhouse | clickhouse-cpp | ch-go | clickhouse-go | Rust crate* |
|---|---:|---:|---:|---:|---:|
| 20-column table | **3.74** | 3.81 | 3.81 | 3.89 | 3.77 |
| Text | 3.58 | 3.56 | 3.58 | 3.60 | **3.17** |
| Nullable, dictionary, array | 3.89 | 3.83 | 3.94 | 3.85 | **3.76** |
| Integers | 3.50 | **3.38** | 3.49 | 3.44 | 3.52 |
| Insert | 3.72 | 3.64 | 3.62 | 3.67 | **3.52** |
| Small queries | 8.16 | **7.98** | 8.01 | 8.13 | 11.01 |

- Medians of 10 rounds. Next to the server means client and server on one Ryzen 7 7700X, where a few of the shorter tests varied by 30 to 50%. ClickHouse Cloud was about 160 ms away, with smaller tables.
- clickhouse-go and the Rust crate return rows. The other three, Slaughterhouse included, read whole columns, which is less work.
- \* The Rust crate uses HTTP, where the server compresses more slowly. That is most of its time on compressed reads next to the server.
- All results are in [`bench/results.json`](../bench/results.json) and [`bench/cloud.json`](../bench/cloud.json). [`bench/WORKLOADS.md`](../bench/WORKLOADS.md) shows how to run them yourself.

</details>

## Types

| Field | ClickHouse |
|---|---|
| `u8`–`u64`, `i8`–`i64`, `f32`, `f64`, `bool` | The type of the same size |
| `str` | `String`, which must be UTF-8 |
| `Option<T>` | `Nullable(T)` |
| `Vec<T>`, `Vec<(K, V)>` | `Array(T)`, `Map(K, V)` |
| `(A, B)`, `(A, B, C)` | `Tuple` |
| `str` | `JSON`, as text |
| `u16`, `i32` | `Date`, `Date32`: days since 1970 |
| `u32`, `i64` | `DateTime`, `DateTime64`: seconds or ticks since 1970 |
| `i8`, `i16` | `Enum8`, `Enum16`: the number |
| `i32`, `i64` | `Decimal` of up to 9 or 18 digits, without the decimal point |
| `std.bytes.Bytes` | `String` or any fixed-width type, such as `UUID`: raw bytes |

`LowCardinality(T)` reads as `T`. `Variant` and `Dynamic` have no field; [read them by column](#values-of-several-types). When a column has another name, say so on the field: `@slaughter.Row(column: "user id")`.

### JSON

Set `json: true` in the `Config`, and `JSON` columns read as text:

```rust
@derive(slaughter.Row)
struct Event { id: u64, body: str, user: Option<str> }

let events = c.rows<Event>("SELECT id, body, body.user.name.:String AS user FROM events")?
```

The server does the parsing, so you can pull single paths out in SQL, like `user` here. ClickHouse writes `1.0` as `1`, so declare a type, as in `JSON(price Float64)`, where that matters. To insert, use a `str` field or `push_str`. The switch changes a server setting, so leave it off for users with `readonly = 1`.

### Values of several types

A `Variant` or `Dynamic` column has a child for each type, and `variant_at` says which one holds a row:

```rust
if col.variant_at(i) is .Some((k, row)) {
    let values = col.child(k)
    if values.ty.name == "UInt64" { total += values.u64_at(row) }
}
```

Nulls give `.None`. In a `Dynamic` column the types can change from block to block. One with values of more types than it has room for, usually 32, needs `json: true` too.

### Totals

`c.totals` has the row of `WITH TOTALS` once `next` has returned `false`, and `c.extremes` the lowest and highest values if you set `extremes`. Both are blocks, with 0 rows if the query has none.

## TLS

```rust
let config = slaughter.Config { host: "db.example.com", port: 9440, tls: true, user: "me", password }
```

TLS 1.3, with the certificate always checked against `host`. Set `ca_pem` to trust your own certificate authority. It's Blood's own TLS, not yet audited.

## Errors

| Error | Meaning | Connection |
|---|---|---|
| `Server` | ClickHouse refused the query, with its code and message | Usually still good: ask `c.ready()` |
| `Usage` | A mistake in the calling code, such as a field of the wrong type | Still good, unless `insert_rows` had already sent rows: ask `c.ready()` |
| `Io`, `Protocol` | The network failed, or the server sent nonsense | Close it |
| `Unsupported` | A type or feature we can't read | Close it |

A `Batcher` retries for you. Everywhere else, that is yours to decide.

## Not yet

- `AggregateFunction` columns; read them with `finalizeAggregation(x)`
- Inserting into `Variant` and `Dynamic` columns, or reading them into structs
- Inserting into dictionaries of anything but text, such as `LowCardinality(UInt64)`
- Failover between hosts

## Development

You need `clickhouse` and `openssl` on your path. The test server is private to this folder.

```sh
scripts/server.sh start          # localhost:19000, and 19440 with TLS
blood test
scripts/build.sh                 # the terminal client, and the tools the scripts below use
scripts/conformance.sh           # byte for byte against ClickHouse's client
python3 scripts/fuzz.py 3000 1   # damaged server responses
python3 scripts/chaos.py 4000000 1   # a batcher while the server is killed and connections are cut
scripts/example.sh               # the example, against this checkout
python3 scripts/cli-compare.py 19000   # the terminal client's output against ClickHouse's own
python3 scripts/cli-inserts.py 19000   # and what it inserts and refuses
```

## License

[MIT](../LICENSE)
