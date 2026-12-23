#!/bin/bash
# Compares Slaughterhouse with ClickHouse's own client, byte for byte, for reads and inserts.
cd "$(dirname "$0")/.."; S=bin/slaughter; P=19000; export SLAUGHTER_CA=$(cat .tmp/ch/ca.pem); T=.tmp/conf; mkdir -p $T; pass=0; fail=0
port() { case $1 in tls*) echo 19440 ;; *) echo $P ;; esac; }
ch() { clickhouse client --port $P "$@"; }
SET="SETTINGS allow_suspicious_low_cardinality_types=1, output_format_binary_write_json_as_string=1"
same() { if [ -s "$2" ] && cmp -s "$2" "$3"; then pass=$((pass+1)); else fail=$((fail+1)); echo "FAIL $1 ($(stat -c%s "$2") vs $(stat -c%s "$3") bytes)"; fi; }
read -r -d '' TYPES <<'Q'
ints|toUInt8(number) a, toUInt16(number*7) b, toUInt32(number*70001) c, number*18446744073709551557 d, toInt8(number) e, toInt16(-number) f, toInt32(-number*99991) g, -toInt64(number*number) h
wide|toUInt128(number)*toUInt128('340282366920938463463') a, toInt128(-number) b, toUInt256(number)*7 c, toInt256(-number) d
floats|toFloat32(number/7) a, number/7 b, if(number%5=0, nan, if(number%5=1, inf, -inf)) c, -0.0 d
dates|toDate(number%60000) a, toDate32('1900-01-01')+number%80000 b, toDateTime(number*1000) c, toDateTime64(number/3, 3) d, toDateTime64(number/3, 9, 'Europe/Athens') e
misc|toUUID(concat('61f0c404-5cb3-11e7-907b-', leftPad(hex(number%1000000), 12, '0'))) a, toIPv4(toUInt32(number)) b, toIPv6(concat('2001:db8::', hex(number%65536))) c, number%2=0 d, toFixedString(leftPad(toString(number), 9, 'x'), 9) e
decimals|toDecimal32(number%1000, 2) a, toDecimal64(number, 5) b, toDecimal128(number, 10) c, toDecimal256(number, 20) d
enums|CAST(number%3+1, 'Enum8(''a, b''=1, ''it\\''s''=2, ''c)''=3)') a, CAST(number%2+500, 'Enum16(''x''=500, ''y''=501)') b
strings|toString(number) a, '' b, repeat('é', number%200) c, unhex(hex(number)) d, repeat('z', if(number%5000=0, 300000, 3)) e
nullable|if(number%3=0, NULL, number) a, if(number%4=0, NULL, toString(number)) b, CAST(NULL, 'Nullable(UInt8)') c
arrays|range(number%9) a, arrayMap(x->toString(x), range(number%5)) b, arrayMap(x->range(x), range(number%4)) c, CAST([], 'Array(String)') d, arrayMap(x->if(x%2=0,NULL,x), range(number%6)) e
lowcard|toLowCardinality(toString(number%10)) a, toLowCardinality(toString(number%1000)) b, toLowCardinality(toString(number)) c, toLowCardinality(if(number%3=0, NULL, toString(number%7))) d, arrayMap(x->toLowCardinality(toString(x)), range(number%4)) e
tuples|(number, toString(number)) a, CAST((number, [1,2]), 'Tuple(id UInt64, `odd name` Array(UInt8))') b, map(toString(number%5), number, 'k', 1) c, map(toLowCardinality('a'), [number]) d
json|concat('{"id":', toString(number), ',"user":{"name":"é \\"', toString(number%7), '\\"","tags":["a",', toString(number), ']},"ok":true,"none":null}')::JSON a, concat('{"n":', toString(number), ',"k', toString(number%3000), '":1.5}')::JSON(n UInt32, max_dynamic_paths=4) b, arrayMap(x->concat('{"x":', toString(x), '}')::JSON, range(number%3)) c, if(number%2=0, NULL, '{"z":1}')::Nullable(JSON) d, ('{}'::JSON, number) e
geo|(1.5, number+0.5)::Point a, [(0.,1.),(2.,number/3)]::Ring b, [[(0.,1.)],[(2.,3.)]]::Polygon c
Q
while IFS='|' read -r name cols; do for rows in 1 100000; do
  q="SELECT $cols FROM numbers($rows) $SET"; ch -q "$q" --format RowBinary > $T/want 2>$T/err || { echo "SKIP $name: $(head -c200 $T/err)"; fail=$((fail+1)); continue; }
  for mode in plain lz4 zstd tls tls-lz4; do $S rows $(port $mode) $mode "$q" > $T/got 2>$T/err || head -c300 $T/err; same "read $name/$rows/$mode" $T/want $T/got; done
done
  ch -q "DROP TABLE IF EXISTS conf_a"; ch -q "DROP TABLE IF EXISTS conf_b"
  ch -q "CREATE TABLE conf_a ENGINE=MergeTree ORDER BY tuple() AS SELECT number AS n__, $cols FROM numbers(70000) $SET" || continue
  ch -q "CREATE TABLE conf_b AS conf_a"; ch -q "SELECT * FROM conf_a ORDER BY n__" --format RowBinary > $T/want
  for mode in plain lz4 zstd tls tls-lz4; do ch -q "TRUNCATE TABLE conf_b"; $S copy $(port $mode) $mode "SELECT * FROM conf_a" "INSERT INTO conf_b VALUES" 2>$T/err || head -c300 $T/err
    ch -q "SELECT * FROM conf_b ORDER BY n__" --format RowBinary > $T/got; same "insert $name/$mode" $T/want $T/got; done
done <<< "$TYPES"
ch -q "DROP TABLE IF EXISTS conf_a"; ch -q "DROP TABLE IF EXISTS conf_b"; rm -rf $T; echo "passed $pass, failed $fail"; [ $fail = 0 ]
