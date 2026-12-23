# Workloads

Every program takes `PORT plain|lz4 WORKLOAD` and prints `rows checksum`. The checksum is a
wrapping u64 sum, so every client has to look at every value:

| Value | Adds |
|---|---|
| Integer, date | its value (signed ones sign-extended) |
| Float | its bits |
| String | `length * 31 + first byte` (0 when empty) |
| Null | 1 |
| UUID | both halves |
| Array | its length, then each item |

- `ping`: 5,000 times `SELECT 1`
- `ints`, `strings`, `nested`, `mixed`: `SELECT * FROM bench.X` on one server thread
- `insert`, `insert_check`: 10M generated rows in blocks of 65,536, into `bench.sink` (discarded)
  or `bench.check` (kept, to verify)

## Building the clients

From the repository's root, with `clickhouse-cpp` 2.6.2 checked out in `.tmp/cpp`:

```sh
scripts/build.sh
gcc -O2 bench/launch.c -o bin/launch && g++ -O2 bench/tape.cc -o bin/tape -lpthread
(cd bench/go && go build -o ../../bin/bench-chgo ./chgo && go build -o ../../bin/bench-chgov2 ./chgov2)
(cd bench/rust && cargo build --release) && cp bench/rust/target/release/bench-rust bin/
cmake -S .tmp/cpp -B .tmp/cpp/build -DCMAKE_BUILD_TYPE=Release -DWITH_OPENSSL=ON && cmake --build .tmp/cpp/build -j
g++ -std=c++17 -O2 -DWITH_OPENSSL -I.tmp/cpp -I.tmp/cpp/contrib/absl bench/bench.cc .tmp/cpp/build/clickhouse/*.a \
  $(find .tmp/cpp/build/contrib -name '*.a') -lssl -lcrypto -o bin/bench-cpp
```

`bench/cloud.py` runs the same programs, copied to `bin/cloud-*`, against a remote server.
