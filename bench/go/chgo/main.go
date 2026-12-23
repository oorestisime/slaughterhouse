// ch-go's entry in the benchmark. See ../../WORKLOADS.md.
package main

import (
	"context"
	"crypto/tls"
	"encoding/binary"
	"fmt"
	"io"
	"math"
	"os"
	"strconv"

	"github.com/ClickHouse/ch-go"
	"github.com/ClickHouse/ch-go/proto"
	"github.com/google/uuid"
)

func ss(s []byte) uint64 {
	if len(s) == 0 {
		return 0
	}
	return uint64(len(s))*31 + uint64(s[0])
}

func strs(c *proto.ColStr) (t uint64) {
	for i := 0; i < c.Rows(); i++ {
		t += ss(c.RowBytes(i))
	}
	return
}

func low(c *proto.ColLowCardinality[string]) (t uint64) {
	for _, s := range c.Values {
		if len(s) > 0 {
			t += uint64(len(s))*31 + uint64(s[0])
		}
	}
	return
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
	ctx, mode, w := context.Background(), ch.CompressionDisabled, os.Args[3]
	if os.Args[2] == "lz4" {
		mode = ch.CompressionLZ4
	}
	o := ch.Options{Address: env("CH_HOST", "127.0.0.1") + ":" + os.Args[1], Compression: mode, User: env("CH_USER", "default"), Password: env("CH_PASSWORD", "")}
	if os.Getenv("CH_HOST") != "" {
		o.TLS = &tls.Config{}
	}
	c, err := ch.Dial(ctx, o)
	if err != nil {
		panic(err)
	}
	var rows, t uint64
	do := func(q ch.Query) {
		if err := c.Do(ctx, q); err != nil {
			panic(err)
		}
	}
	read := func(res proto.Results, sum func()) {
		do(ch.Query{Body: "SELECT * FROM " + db + "." + w + " SETTINGS max_threads = 1", Result: res, OnResult: func(_ context.Context, b proto.Block) error {
			rows += uint64(b.Rows)
			sum()
			return nil
		}})
	}
	switch w {
	case "ping":
		var v proto.ColUInt8
		for i := count("BENCH_PINGS", "5000"); i > 0; i-- {
			do(ch.Query{Body: "SELECT 1", Result: proto.Results{{Name: "1", Data: &v}}, OnResult: func(_ context.Context, b proto.Block) error {
				rows += uint64(b.Rows)
				for _, x := range v {
					t += uint64(x)
				}
				return nil
			}})
		}
	case "ints":
		var v proto.ColUInt64
		read(proto.Results{{Name: "v", Data: &v}}, func() {
			for _, x := range v {
				t += x
			}
		})
	case "strings":
		var v proto.ColStr
		read(proto.Results{{Name: "s", Data: &v}}, func() { t += strs(&v) })
	case "nested":
		n, l, items := new(proto.ColInt64).Nullable(), new(proto.ColStr).LowCardinality(), new(proto.ColUInt32)
		a := proto.NewArray[uint32](items)
		read(proto.Results{{Name: "n", Data: n}, {Name: "l", Data: l}, {Name: "a", Data: a}}, func() {
			vals := *(n.Values.(*proto.ColInt64))
			for i, null := range n.Nulls {
				if null != 0 {
					t++
				} else {
					t += uint64(vals[i])
				}
			}
			t += low(l)
			from := uint64(0)
			for _, end := range a.Offsets {
				t += end - from
				for _, x := range (*items)[from:end] {
					t += uint64(x)
				}
				from = end
			}
		})
	case "mixed":
		var id proto.ColUInt64
		var user proto.ColUInt32
		var at proto.ColDateTime
		var day proto.ColDate
		var ms proto.ColDateTime64
		var price, score proto.ColFloat64
		var ratio proto.ColFloat32
		var delta proto.ColInt32
		var amount proto.ColInt64
		var url, agent, note proto.ColStr
		var flag proto.ColUInt8
		var session proto.ColUUID
		country, event := new(proto.ColStr).LowCardinality(), new(proto.ColStr).LowCardinality()
		disc, ref := new(proto.ColFloat64).Nullable(), new(proto.ColStr).Nullable()
		tag := new(proto.ColStr)
		tags := proto.NewArray[string](tag)
		read(proto.Results{{Name: "id", Data: &id}, {Name: "user_id", Data: &user}, {Name: "at", Data: &at}, {Name: "day", Data: &day}, {Name: "at_ms", Data: &ms},
			{Name: "price", Data: &price}, {Name: "score", Data: &score}, {Name: "ratio", Data: &ratio}, {Name: "delta", Data: &delta}, {Name: "amount", Data: &amount},
			{Name: "url", Data: &url}, {Name: "agent", Data: &agent}, {Name: "note", Data: &note}, {Name: "country", Data: country}, {Name: "event", Data: event},
			{Name: "discount", Data: disc}, {Name: "referrer", Data: ref}, {Name: "flag", Data: &flag}, {Name: "session", Data: &session}, {Name: "tags", Data: tags}}, func() {
			for i := range id {
				t += id[i] + uint64(user[i]) + uint64(at.Data[i]) + uint64(day[i]) + uint64(ms.Data[i]) + math.Float64bits(price[i]) + math.Float64bits(score[i]) +
					uint64(math.Float32bits(ratio[i])) + uint64(int64(delta[i])) + uint64(amount[i]) + uint64(flag[i])
			}
			t += strs(&url) + strs(&agent) + strs(&note) + low(country) + low(event)
			dv, rv := *(disc.Values.(*proto.ColFloat64)), ref.Values.(*proto.ColStr)
			for i := range id {
				if disc.Nulls[i] != 0 {
					t++
				} else {
					t += math.Float64bits(dv[i])
				}
				if ref.Nulls[i] != 0 {
					t++
				} else {
					t += ss(rv.RowBytes(i))
				}
			}
			for _, u := range session {
				t += halves(u)
			}
			from := uint64(0)
			for _, end := range tags.Offsets {
				t += end - from
				from = end
			}
			t += strs(tag)
		})
	default:
		table := db + ".sink"
		if w == "insert_check" {
			table = db + ".check"
		}
		var id proto.ColUInt64
		var val proto.ColFloat64
		var name proto.ColStr
		var at proto.ColDateTime
		total := count("BENCH_ROWS", "10000000")
		i := uint64(0)
		buf := []byte("user-")
		next := func() {
			id, val = id[:0], val[:0]
			name.Reset()
			at.Reset()
			for end := min(total, i+65536); i < end; i++ {
				id = append(id, i)
				val = append(val, float64(i)*0.5)
				buf = strconv.AppendUint(buf[:5], i, 10)
				name.AppendBytes(buf)
				at.AppendRaw(proto.DateTime(1700000000 + i))
			}
		}
		next()
		do(ch.Query{Body: "INSERT INTO " + table + " VALUES", Input: proto.Input{{Name: "id", Data: &id}, {Name: "value", Data: &val}, {Name: "name", Data: &name}, {Name: "at", Data: &at}},
			OnInput: func(context.Context) error {
				next()
				if len(id) == 0 {
					return io.EOF
				}
				return nil
			}})
		rows = total
	}
	fmt.Println(rows, t)
}

func halves(u uuid.UUID) uint64 { return binary.BigEndian.Uint64(u[:8]) + binary.BigEndian.Uint64(u[8:]) }
