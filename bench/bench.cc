// clickhouse-cpp's entry in the benchmark. See WORKLOADS.md.
#include <clickhouse/client.h>
#include <charconv>
#include <cstring>
#include <iostream>
using namespace clickhouse; using namespace std; typedef uint64_t u64;
static inline u64 ss(string_view s) { return s.empty() ? 0 : s.size() * 31 + (unsigned char)s[0]; }
template <class C> static u64 nums(const Column& c, size_t n) { auto& k = static_cast<const C&>(c); u64 t = 0; for (size_t i = 0; i < n; i++) t += (u64)(int64_t)k.At(i); return t; }
static u64 bits(double v) { u64 b; memcpy(&b, &v, 8); return b; }
static u64 sum(const ColumnRef& r, size_t n) {
  const Column& c = *r; u64 t = 0;
  switch (c.Type()->GetCode()) {
    case Type::UInt8: { auto& k = static_cast<const ColumnUInt8&>(c); for (size_t i = 0; i < n; i++) t += k.At(i); return t; }
    case Type::UInt32: { auto& k = static_cast<const ColumnUInt32&>(c); for (size_t i = 0; i < n; i++) t += k.At(i); return t; }
    case Type::UInt64: { auto& k = static_cast<const ColumnUInt64&>(c); for (size_t i = 0; i < n; i++) t += k.At(i); return t; }
    case Type::Int32: return nums<ColumnInt32>(c, n);
    case Type::Int64: return nums<ColumnInt64>(c, n);
    case Type::Float32: { auto& k = static_cast<const ColumnFloat32&>(c); for (size_t i = 0; i < n; i++) { float f = k.At(i); uint32_t b; memcpy(&b, &f, 4); t += b; } return t; }
    case Type::Float64: { auto& k = static_cast<const ColumnFloat64&>(c); for (size_t i = 0; i < n; i++) t += bits(k.At(i)); return t; }
    case Type::DateTime: { auto& k = static_cast<const ColumnDateTime&>(c); for (size_t i = 0; i < n; i++) t += (u64)k.At(i); return t; }
    case Type::Date: { auto& k = static_cast<const ColumnDate&>(c); for (size_t i = 0; i < n; i++) t += k.RawAt(i); return t; }
    case Type::DateTime64: { auto& k = static_cast<const ColumnDateTime64&>(c); for (size_t i = 0; i < n; i++) t += (u64)(int64_t)k.At(i); return t; }
    case Type::UUID: { auto& k = static_cast<const ColumnUUID&>(c); for (size_t i = 0; i < n; i++) { auto v = k.At(i); t += v.first + v.second; } return t; }
    case Type::String: { auto& k = static_cast<const ColumnString&>(c); for (size_t i = 0; i < n; i++) t += ss(k.At(i)); return t; }
    case Type::LowCardinality: { auto k = r->As<ColumnLowCardinalityT<ColumnString>>(); for (size_t i = 0; i < n; i++) t += ss(k->At(i)); return t; }
    case Type::Nullable: {
      auto& k = static_cast<const ColumnNullable&>(c); auto in = k.Nested();
      switch (in->Type()->GetCode()) {
        case Type::String: { auto& v = static_cast<const ColumnString&>(*in); for (size_t i = 0; i < n; i++) t += k.IsNull(i) ? 1 : ss(v.At(i)); return t; }
        case Type::Int64: { auto& v = static_cast<const ColumnInt64&>(*in); for (size_t i = 0; i < n; i++) t += k.IsNull(i) ? 1 : (u64)v.At(i); return t; }
        default: { auto& v = static_cast<const ColumnFloat64&>(*in); for (size_t i = 0; i < n; i++) t += k.IsNull(i) ? 1 : bits(v.At(i)); return t; } } }
    case Type::Array: {
      // Offsets and items directly, which avoids an allocation per row.
      auto k = r->As<ColumnArray>(); auto items = k->GetData(); size_t total = n ? k->GetOffsets()->At(n - 1) : 0;
      return total + sum(items, total); }
    default: throw runtime_error("type " + c.Type()->GetName());
  }
}
string env(const char* k, const char* d) { auto v = getenv(k); return v ? v : d; }
int main(int, char** v) {
  const string db = env("CH_DATABASE", "bench"); ClientOptions o; o.SetHost(env("CH_HOST", "127.0.0.1")).SetUser(env("CH_USER", "default")).SetPassword(env("CH_PASSWORD", ""));
#ifdef WITH_OPENSSL
  if (getenv("CH_HOST")) o.SetSSLOptions(ClientOptions::SSLOptions());
#endif
  string w = v[3]; Client c(o.SetPort(atoi(v[1])).SetCompressionMethod(string(v[2]) == "lz4" ? CompressionMethod::LZ4 : CompressionMethod::None).SetPingBeforeQuery(false));
  u64 rows = 0, t = 0; auto on = [&](const Block& b) { size_t n = b.GetRowCount(); rows += n; for (size_t i = 0; i < b.GetColumnCount() && n; i++) t += sum(b[i], n); };
  if (w == "ping") for (int i = 0; i < stoi(env("BENCH_PINGS", "5000")); i++) c.Select("SELECT 1", on);
  else if (w.rfind("insert", 0) == 0) {
    const u64 total = stoull(env("BENCH_ROWS", "10000000")); string table = db + (w == "insert" ? ".sink" : ".check"); Block b = c.BeginInsert("INSERT INTO " + table + " VALUES");
    auto id = b[0]->As<ColumnUInt64>(); auto val = b[1]->As<ColumnFloat64>(); auto name = b[2]->As<ColumnString>(); auto at = b[3]->As<ColumnDateTime>();
    char s[32] = "user-";
    for (u64 i = 0; i < total;) { u64 end = min(total, i + 65536); for (; i < end; i++) { id->Append(i); val->Append(i * 0.5); auto e = to_chars(s + 5, s + 32, i).ptr; name->Append(string_view(s, e - s)); at->AppendRaw(1700000000 + i); } b.RefreshRowCount(); c.SendInsertBlock(b); b.Clear(); }
    c.EndInsert(); rows = total;
  } else c.Select("SELECT * FROM " + db + "." + w + " SETTINGS max_threads = 1", on);
  cout << rows << " " << t << "\n";
}
