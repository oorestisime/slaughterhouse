<div align="center">

<img src="docs/slaughterhouse.png" alt="Slaughterhouse" width="660">

**A native [ClickHouse](https://clickhouse.com) client for [Blood](https://blood-lang.org). No HTTP, no C, no mercy.**

[Quick start](#quick-start) · [Benchmarks](#benchmarks) · [Types](#types) · [TLS](#tls) · [Limits](#limits)

</div>

> [!WARNING]
> **Experimental, like Blood itself.** Slaughterhouse is pinned to Blood 0.0.19 and will change. TLS uses Blood's own implementation, which is unaudited. **Do not use it in production.**

```rust
@derive(slaughter.Row)
struct Visit { id: u64, page: str, seconds: Option<f64>, tags: Vec<str> }

let c = slaughter.Conn.open(slaughter.Config { host: "localhost" })?
defer c.close()

for v in c.rows<Visit>("SELECT * FROM visits LIMIT 10")? {
    std.sys.Stdio.eprintln("${v.id} ${v.page}")
}
```

- **Speaks ClickHouse's own protocol.** Straight over TCP, with LZ4, and your SQL is sent exactly as you wrote it.
- **Rows become structs.** Fields match columns by name. A wrong type is an error, never a silent conversion.
- **Fast.** First or level with the fastest client in 11 of 12 [local tests](#benchmarks).
- **Checked byte for byte** against ClickHouse's own client, for reads and inserts, and works with ClickHouse Cloud.
- **Hard to break.** Thousands of deliberately damaged server responses have not crashed or hung it.
- **Pooling that can't leak.** Forgetting to return a connection does not compile.

## Quick start

You need [Blood 0.0.19](https://github.com/anomalyco/blood). Add this to your `package.blood`:

```rust
Package {
    name: "app"
    entry: "app.main"
    deps: [Dep {
        name: "slaughter"
        source: .Git { url: "https://github.com/oorestisime/slaughterhouse", tag: "v0.0.1" }
        caps: [.Clock, .Fs, .Net, .Random]
    }]
    grants: [
        Grant { via: ["slaughter", "tls"], caps: [.Fs] }
        Grant { via: ["slaughter", "tls.io"], caps: [.Fs, .Net] }
    ]
}
```

Then run `blood pkg lock`. File access is only for reading your system's trusted certificates.

[The tour](dev/tour.blood) is a complete program that inserts, queries and uses a pool. To run it from a clone of this repository, with ClickHouse on port 9000:

```sh
blood run dev.tour.main -- 9000
```

### Pass values safely

Use parameters. The server fills them in, so they are never read as SQL.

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

`b.decode<Visit>()` turns one block into structs. `c.cancel()` stops a query early.

### Insert

```rust
let b = slaughter.Block.new()
c.insert("INSERT INTO visits (id, page) VALUES", mut b)?
b.columns[0].push_u64(1)
b.columns[1].push_str("/home")
b.rows = 1
c.send(b)?
c.finish()?
```

Call `send` once per block, then `finish`. If the columns disagree on their number of rows, `send` refuses the block before anything goes out.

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

Slaughterhouse 0.0.1 against [clickhouse-cpp](https://github.com/ClickHouse/clickhouse-cpp), [ch-go](https://github.com/ClickHouse/ch-go), [clickhouse-go](https://github.com/ClickHouse/clickhouse-go) and the [Rust crate](https://github.com/ClickHouse/clickhouse-rs), all reading every value and agreeing on the checksum. Median of 10 rounds.

### Close to the server

Seconds with LZ4, client and server on one Ryzen 7 7700X. Lower is better, and each panel has its own scale.

<div align="center"><img src="docs/bench.svg" alt="Elapsed seconds per client. The numbers are in bench/results.json." width="880"></div>

- With and without compression, Slaughterhouse is first or level in 11 of 12 tests. clickhouse-cpp wins the compressed "Nullable, dictionary, array" test by 6%.
- clickhouse-go and the Rust crate return rows. The other three, including Slaughterhouse here, read whole columns, which is less work. Our own [struct rows](#read-a-lot-of-rows) cost more than these numbers show.
- Treat small gaps as ties. Some of the shorter tests varied by 30 to 50% between rounds.
- \* The Rust crate uses HTTP, where the *server* compresses more slowly. Most of its time on compressed reads is spent waiting for that, not in the crate.

### Over the internet

ClickHouse Cloud, about 160 ms away, over TLS and with smaller tables. **The network decides the elapsed time, so it's mostly a tie.** The exception is the Rust crate, 11% faster on text and about 35% slower on small queries. The real difference is how much of your CPU the client uses.

CPU seconds with LZ4:

| | Slaughterhouse | clickhouse-cpp | ch-go | clickhouse-go | Rust crate* |
|---|---:|---:|---:|---:|---:|
| 20-column table | **0.066** | 0.106 | 0.164 | 0.440 | 0.228 |
| Text | **0.046** | 0.082 | 0.118 | 0.212 | 0.090 |
| Nullable, dictionary, array | **0.073** | 0.103 | 0.137 | 0.874 | 0.257 |
| Integers | **0.031** | 0.051 | 0.060 | 0.118 | 0.083 |
| Insert | **0.086** | 0.104 | 0.155 | 0.295 | 0.153 |
| Small queries | **0.006** | 0.013 | 0.026 | 0.027 | 0.039 |

<details>
<summary>Elapsed seconds</summary>

| | Slaughterhouse | clickhouse-cpp | ch-go | clickhouse-go | Rust crate* |
|---|---:|---:|---:|---:|---:|
| 20-column table | **3.74** | 3.81 | 3.81 | 3.89 | 3.77 |
| Text | 3.58 | 3.56 | 3.58 | 3.60 | **3.17** |
| Nullable, dictionary, array | 3.89 | 3.83 | 3.94 | 3.85 | **3.76** |
| Integers | 3.50 | **3.38** | 3.49 | 3.44 | 3.52 |
| Insert | 3.72 | 3.64 | 3.62 | 3.67 | **3.52** |
| Small queries | 8.16 | **7.98** | 8.01 | 8.13 | 11.01 |

Two rounds hit network stalls of 20 and 43 seconds, one with Slaughterhouse and one with clickhouse-go. The medians hide them.

</details>

[`bench/WORKLOADS.md`](bench/WORKLOADS.md) has the workloads and how to run them yourself. All results, with the fastest and slowest rounds, are in [`bench/results.json`](bench/results.json) and [`bench/cloud.json`](bench/cloud.json).

## Types

| Field | ClickHouse |
|---|---|
| `u8`–`u64`, `i8`–`i64`, `f32`, `f64`, `bool` | The type of the same size |
| `str` | `String`, which must be UTF-8 |
| `Option<T>` | `Nullable(T)` |
| `Vec<T>`, `Vec<(K, V)>` | `Array(T)`, `Map(K, V)` |
| `(A, B)`, `(A, B, C)` | `Tuple` |
| `u16`, `i32` | `Date`, `Date32`: days since 1970 |
| `u32`, `i64` | `DateTime`, `DateTime64`: seconds or ticks since 1970 |
| `i8`, `i16` | `Enum8`, `Enum16`: the number |
| `i32`, `i64` | `Decimal` of up to 9 or 18 digits, without the decimal point |
| `std.bytes.Bytes` | `String` or any fixed-width type, such as `UUID`: raw bytes |

`LowCardinality(T)` reads as `T`. When a column has another name, say so on the field: `@slaughter.Row(column: "user id")`.

## TLS

```rust
let config = slaughter.Config { host: "db.example.com", port: 9440, tls: true, user: "me", password }
```

TLS 1.3 only. The certificate must be valid for `host`, and there is no switch to skip that. Set `ca_pem` to trust your own certificate authority. Without `tls`, the password and all data travel unencrypted.

## Errors

| Error | Meaning | Connection |
|---|---|---|
| `Server` | ClickHouse refused the query, with its code and message | Still good |
| `Usage` | A mistake in the calling code, such as a field of the wrong type | Still good |
| `Io`, `Protocol` | The network failed, or the server sent nonsense | Close it |
| `Unsupported` | A type or feature we can't read | Close it |

Nothing is retried for you.

## Limits

- No `JSON`, `Variant`, `Dynamic` or `AggregateFunction` columns
- No ZSTD, only LZ4
- No inserting from structs yet
- One host per connection, without failover

## Development

You need `clickhouse` and `openssl` on your path. The test server is private to this folder.

```sh
scripts/server.sh start          # localhost:19000, and 19440 with TLS
blood test
scripts/build.sh                 # the tools the scripts below use
scripts/conformance.sh           # byte for byte against ClickHouse's client
python3 scripts/fuzz.py 3000 1   # damaged server responses
```

[`bench/WORKLOADS.md`](bench/WORKLOADS.md) explains how to run the benchmarks.

## License

[MIT](LICENSE), with a checksum ported from Google's [CityHash](LICENSE-CityHash). A community project, not affiliated with ClickHouse, Inc. or the Blood team. ClickHouse is a registered trademark of [ClickHouse, Inc.](https://clickhouse.com)
