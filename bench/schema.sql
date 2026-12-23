-- Tables read by the benchmark. Merged to one part each so every run streams the same blocks.
CREATE DATABASE IF NOT EXISTS bench;
CREATE TABLE IF NOT EXISTS bench.ints (v UInt64) ENGINE = MergeTree ORDER BY tuple() AS SELECT cityHash64(number) FROM numbers(100000000);
CREATE TABLE IF NOT EXISTS bench.strings (s String) ENGINE = MergeTree ORDER BY tuple() AS SELECT concat('/', lower(hex(cityHash64(number))), repeat('x', number % 24)) FROM numbers(20000000);
CREATE TABLE IF NOT EXISTS bench.nested (n Nullable(Int64), l LowCardinality(String), a Array(UInt32)) ENGINE = MergeTree ORDER BY tuple() AS
  SELECT if(cityHash64(number) % 5 = 0, NULL, toInt64(cityHash64(number, 1))), concat('country-', toString(cityHash64(number) % 200)), arrayMap(x -> toUInt32(cityHash64(number, x)), range(cityHash64(number) % 7)) FROM numbers(20000000);
CREATE TABLE IF NOT EXISTS bench.mixed (id UInt64, user_id UInt32, at DateTime, day Date, at_ms DateTime64(3), price Float64, score Float64, ratio Float32, delta Int32, amount Int64,
  url String, agent String, note String, country LowCardinality(String), event LowCardinality(String), discount Nullable(Float64), referrer Nullable(String), flag UInt8, session UUID, tags Array(String)) ENGINE = MergeTree ORDER BY id AS
  SELECT number, h % 1000000, toDateTime(1700000000 + number), toDate(19000 + number % 500), toDateTime64(1700000000 + number / 7, 3), h % 100000 / 100, h / 3, toFloat32(h % 977) / 7, toInt32(h % 20001) - 10000, toInt64(h),
    concat('https://example.com/', toString(h % 100000), '/', toString(number)), concat('Mozilla/5.0 (X11; Linux x86_64) build/', toString(h % 5000)), if(h % 4 = 0, '', repeat('note ', h % 12)),
    concat('c', toString(h % 200)), concat('event_', toString(h % 40)), if(h % 3 = 0, NULL, h % 100 / 10), if(h % 2 = 0, NULL, concat('https://ref/', toString(h % 999))), h % 2, reinterpretAsUUID(sipHash128(number)), arrayMap(x -> concat('tag', toString((h + x) % 50)), range(h % 4))
  FROM (SELECT number, cityHash64(number) AS h FROM numbers(5000000));
CREATE TABLE IF NOT EXISTS bench.sink (id UInt64, value Float64, name String, at DateTime) ENGINE = Null;
CREATE TABLE IF NOT EXISTS bench.check (id UInt64, value Float64, name String, at DateTime) ENGINE = MergeTree ORDER BY id;
OPTIMIZE TABLE bench.ints FINAL; OPTIMIZE TABLE bench.strings FINAL; OPTIMIZE TABLE bench.nested FINAL; OPTIMIZE TABLE bench.mixed FINAL;
