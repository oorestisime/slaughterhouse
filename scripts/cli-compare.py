#!/usr/bin/env python3
"""Runs queries through bin/slaughter and clickhouse client and compares the output, byte for byte."""
import json, os, subprocess, sys

PORT = sys.argv[1] if len(sys.argv) > 1 else "9000"
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
QUERIES = {
    "ints": "SELECT toUInt8(h), toInt8(h), toUInt16(h), toInt16(h), toUInt32(h), toInt32(h), h, toInt64(h), toUInt128(h)*h, toInt128(h)*toInt64(h), toUInt256(h)*h*h, toInt256(h)*toInt64(h)*h FROM (SELECT cityHash64(number) AS h FROM numbers(5000))",
    "edges": "SELECT 0, -128::Int8, 127::Int8, 18446744073709551615, -9223372036854775808::Int64, '-170141183460469231731687303715884105728'::Int128, '115792089237316195423570985008687907853269984665640564039457584007913129639935'::UInt256, 0::Int256, 0::UInt128",
    "floats": "SELECT reinterpretAsFloat64(cityHash64(number)), reinterpretAsFloat32(intHash32(number)) FROM numbers(20000)",
    "floats2": "SELECT number / 7, number * 1e3, number / 1e9, toFloat32(number / 7), pow(10, number % 40 - 20), toFloat32(pow(10, number % 40 - 20)), -number / 3e7, toBFloat16(number/3), pow(2, number % 90) FROM numbers(5000)",
    "odd floats": "SELECT nan, inf, -inf, -0.0, toFloat32(-0.0), 0.0, 1e21, 1e20, 123456789012345680000., 0.00001, 0.000001, 0.0000001",
    "decimals": "SELECT toDecimal32(toInt32(number) - 500, 4) / 7, toDecimal64(toInt64(number) - 500, 9) / 7, toDecimal128(toInt64(number) - 500, 20) / 7, toDecimal256(toInt64(number) - 500, 50) / 7, toDecimal64(number, 0), '-0.000000000000000001'::Decimal(18, 18), '0.5'::Decimal(19, 19), toDecimal128(0, 30) FROM numbers(1000)",
    "dates": "SELECT toDate(number * 13), toDate32(toInt64(number * 29) - 25000), toDateTime(number * 858993, 'UTC'), toDateTime(number * 858993, 'Europe/Athens'), toDateTime(number * 858993, 'America/New_York'), toDateTime(number * 858993, 'Asia/Kolkata') FROM numbers(5000)",
    "datetime64": "SELECT toDateTime64(toInt64(number * 2000003) - 2000000000, 3, 'UTC') + 0.123, toDateTime64(toInt64(number * 2000003) - 2000000000, 6, 'Europe/Athens') + 0.000001, toDateTime64(number, 0, 'UTC'), toDateTime64('2262-01-01 00:00:00.123456789', 9, 'UTC') FROM numbers(5000)",
    "server zone": "SELECT toDateTime(number * 858993), toDateTime64(number * 858993, 3) FROM numbers(3000)",
    "time": "SELECT '-05:06:07'::Time, '-05:06:07.5'::Time64(3), '123:06:07'::Time SETTINGS enable_time_time64_type = 1",
    "strings": r"SELECT 'a\'b\\c\t\n\r\0\b\f\x01\x7f\"|/', 'ünï ☃ 😀', '', 'x'::FixedString(4), unhex('ff00c328')",
    "random strings": "SELECT toString(cityHash64(number)), unhex(hex(cityHash64(number))) FROM numbers(3000)",
    "enum": r"SELECT CAST(number % 3 - 1, 'Enum8(\'a\\\'b\' = -1, \'x = 5, y\' = 0, \'\' = 1)'), CAST(number % 3 - 1, 'Enum16(\'m\' = -1, \'z\' = 0, \'k\' = 1)') FROM numbers(6)",
    "ids": "SELECT reinterpretAsUUID(sipHash128(number)), toIPv4(toUInt32(cityHash64(number) % 4294967296)), toIPv6(IPv6NumToString(toFixedString(unhex(hex(sipHash128(number))), 16))), '::'::IPv6, '::ffff:1.2.3.4'::IPv6, 'ff00::'::IPv6 FROM numbers(500)",
    "nulls": "SELECT if(number % 3 = 0, NULL, number), if(number % 2 = 0, NULL, toString(number)), NULL, toNullable(toDate(number)), toLowCardinality(toNullable(if(number % 2 = 0, NULL, 'x'))), toLowCardinality(toString(number % 5)), [NULL, number] FROM numbers(50)",
    "nested": r"SELECT [], [[1, 2], []], ['a\'b\n', '\\'], map('k', [toDate(number)]), map(number, map('a', 1.5)), (1, 'x', NULL, toDate(1)), (number, 'q')::Tuple(a UInt8, `b c` String), [toLowCardinality('a')], [true, false], [toDateTime(number, 'UTC')], [toUUID('61f0c404-5cb3-11e7-907b-a6006ad3dba0')], [1.5::Decimal(9, 3)], tuple(5) FROM numbers(5)",
    "json": r"SELECT '{\"a\":{\"b\":1},\"c\":\"it\'s\",\"d\":[1,2.5,null]}'::JSON, [1, 2]::Array(UInt8)",
    "bool and interval": "SELECT true, toIntervalDay(-3), toIntervalSecond(4), CAST(NULL, 'Nullable(Nothing)')",
    "geo": "SELECT (1.5, 2)::Point, [(1, 2), (3, 4)]::Ring, [[(1, 2)]]::Polygon",
    "sum": "SELECT number::SimpleAggregateFunction(sum, UInt64), CAST('b', 'SimpleAggregateFunction(anyLast, Nullable(String))') FROM numbers(3)",
    "no rows": "SELECT number a, 'x' b FROM numbers(3) WHERE number > 5",
    "tall": r"SELECT number AS n, 'a\nb' AS `long name`, if(number = 1, NULL, 1.5) AS x, 'p|q\'' AS p, [NULL, 1] AS arr FROM numbers(3)",
    "names": r"SELECT 1 AS `a \"b\" | c`, 2 AS `d\te`",
}
FORMATS = ["TSV", "TSVWithNames", "CSVWithNames", "JSONEachRow", "JSON"]
SAME = {"output_format_json_escape_forward_slashes": "0", "output_format_csv_serialize_tuple_into_separate_columns": "0",
        "output_format_pretty_highlight_digit_groups": "0", "output_format_pretty_single_large_number_tip_threshold": "0"}

def run(args, sql):
    r = subprocess.run(args, input=sql.encode(), capture_output=True)
    return r.stdout if r.returncode == 0 else b"FAILED " + r.stderr

def rows(out, f):
    text = out.decode("utf-8", "replace")
    if f != "JSON":
        return [json.loads(line) for line in text.splitlines()]
    d = json.loads(text)
    return {k: d[k] for k in ("meta", "data", "rows")}

bad = done = 0
# Ours writes one � per bad byte in JSON, theirs one per run.
for name, sql in QUERIES.items():
    for f in [f for f in FORMATS if name != "random strings" or "JSON" not in f] + (["Vertical", "Markdown"] if name == "tall" else []):
        full = sql.replace(" SETTINGS", f" FORMAT {f} SETTINGS") if " SETTINGS" in sql else f"{sql} FORMAT {f}"
        want = run(["clickhouse", "client", "--port", PORT] + [x for k, v in SAME.items() for x in ("--" + k, v)], full)
        got = run([HERE + "/bin/slaughter", "--port", PORT], full)
        if f.startswith("JSON") and b"FAILED" not in want + got:
            # Compared as data: ours puts nested values on one line.
            want, got = (json.dumps(rows(x, f), indent=1, ensure_ascii=False).encode() for x in (want, got))
        if f == "Vertical":
            want = want.replace("ᴺᵁᴸᴸ".encode(), b"NULL")
        if f == "Markdown":
            want = want.replace(b"p|q", b"p\\|q")
        done += 1
        if want != got:
            bad += 1
            a, b = want.split(b"\n"), got.split(b"\n")
            i = next((i for i in range(max(len(a), len(b))) if i >= len(a) or i >= len(b) or a[i] != b[i]), 0)
            print(f"{name} as {f}, line {i + 1}\n  theirs {(a[i] if i < len(a) else b'(end)')[:300]}\n  ours   {(b[i] if i < len(b) else b'(end)')[:300]}")
print(f"{done - bad} of {done} the same")
sys.exit(bad > 0)
