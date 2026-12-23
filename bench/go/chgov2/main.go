// clickhouse-go's entry in the benchmark, using its native row API. See ../../WORKLOADS.md.
package main

import (
	"context"
	"crypto/tls"
	"encoding/binary"
	"fmt"
	"math"
	"os"
	"strconv"
	"time"

	"github.com/ClickHouse/clickhouse-go/v2"
	"github.com/google/uuid"
)

func ss(s string) uint64 {
	if len(s) == 0 {
		return 0
	}
	return uint64(len(s))*31 + uint64(s[0])
}

// Dates arrive as midnight in the server's time zone.
func days(d time.Time) uint64 {
	_, off := d.Zone()
	return uint64((d.Unix() + int64(off)) / 86400)
}

func check(err error) {
	if err != nil {
		panic(err)
	}
}

func env(k, d string) string {
	if v, ok := os.LookupEnv(k); ok {
		return v
	}
	return d
}

func count(k, d string) uint64 {
	n, err := strconv.ParseUint(env(k, d), 10, 64)
	if err != nil {
		panic(err)
	}
	return n
}

var db = env("CH_DATABASE", "bench")

func main() {
	ctx, w := context.Background(), os.Args[3]
	o := &clickhouse.Options{Addr: []string{env("CH_HOST", "127.0.0.1") + ":" + os.Args[1]}, Auth: clickhouse.Auth{Username: env("CH_USER", "default"), Password: env("CH_PASSWORD", "")}}
	if os.Getenv("CH_HOST") != "" {
		o.TLS = &tls.Config{}
	}
	if os.Args[2] == "lz4" {
		o.Compression = &clickhouse.Compression{Method: clickhouse.CompressionLZ4}
	}
	c, err := clickhouse.Open(o)
	check(err)
	var rows, t uint64
	read := func(sum func(), dst ...any) {
		r, err := c.Query(ctx, "SELECT * FROM "+db+"."+w+" SETTINGS max_threads = 1")
		check(err)
		for r.Next() {
			check(r.Scan(dst...))
			rows++
			sum()
		}
		check(r.Err())
	}
	switch w {
	case "ping":
		for i := count("BENCH_PINGS", "5000"); i > 0; i-- {
			var v uint8
			check(c.QueryRow(ctx, "SELECT 1").Scan(&v))
			rows++
			t += uint64(v)
		}
	case "ints":
		var v uint64
		read(func() { t += v }, &v)
	case "strings":
		var v string
		read(func() { t += ss(v) }, &v)
	case "nested":
		var n *int64
		var l string
		var a []uint32
		read(func() {
			if n == nil {
				t++
			} else {
				t += uint64(*n)
			}
			t += ss(l) + uint64(len(a))
			for _, x := range a {
				t += uint64(x)
			}
		}, &n, &l, &a)
	case "mixed":
		var id uint64
		var user uint32
		var at, day, ms time.Time
		var price, score float64
		var ratio float32
		var delta int32
		var amount int64
		var url, agent, note, country, event string
		var disc *float64
		var ref *string
		var flag uint8
		var session uuid.UUID
		var tags []string
		read(func() {
			t += id + uint64(user) + uint64(at.Unix()) + days(day) + uint64(ms.UnixMilli()) + math.Float64bits(price) + math.Float64bits(score) +
				uint64(math.Float32bits(ratio)) + uint64(int64(delta)) + uint64(amount) + uint64(flag) + ss(url) + ss(agent) + ss(note) + ss(country) + ss(event)
			if disc == nil {
				t++
			} else {
				t += math.Float64bits(*disc)
			}
			if ref == nil {
				t++
			} else {
				t += ss(*ref)
			}
			t += binary.BigEndian.Uint64(session[:8]) + binary.BigEndian.Uint64(session[8:]) + uint64(len(tags))
			for _, x := range tags {
				t += ss(x)
			}
		}, &id, &user, &at, &day, &ms, &price, &score, &ratio, &delta, &amount, &url, &agent, &note, &country, &event, &disc, &ref, &flag, &session, &tags)
	default:
		table := db + ".sink"
		if w == "insert_check" {
			table = db + ".check"
		}
		total := count("BENCH_ROWS", "10000000")
		b, err := c.PrepareBatch(ctx, "INSERT INTO "+table)
		check(err)
		buf := []byte("user-")
		for i := uint64(0); i < total; i++ {
			buf = strconv.AppendUint(buf[:5], i, 10)
			check(b.Append(i, float64(i)*0.5, string(buf), time.Unix(int64(1700000000+i), 0)))
			if i%65536 == 65535 {
				check(b.Flush())
			}
		}
		check(b.Send())
		rows = total
	}
	fmt.Println(rows, t)
}
