// The official Rust crate's entry in the benchmark. It uses HTTP, so its port differs. See ../../WORKLOADS.md.
use clickhouse::{Client, Compression, Row};
use serde::{Deserialize, Serialize};

fn ss(s: &str) -> u64 { if s.is_empty() { 0 } else { s.len() as u64 * 31 + s.as_bytes()[0] as u64 } }

#[derive(Row, Deserialize)]
struct Ints { v: u64 }
#[derive(Row, Deserialize)]
struct Strings<'a> { s: &'a str }
#[derive(Row, Deserialize)]
struct Nested<'a> { n: Option<i64>, l: &'a str, a: Vec<u32> }
#[derive(Row, Deserialize)]
struct Mixed<'a> {
    id: u64, user_id: u32, at: u32, day: u16, at_ms: i64, price: f64, score: f64, ratio: f32, delta: i32, amount: i64,
    url: &'a str, agent: &'a str, note: &'a str, country: &'a str, event: &'a str, discount: Option<f64>, referrer: Option<&'a str>,
    flag: u8, #[serde(with = "clickhouse::serde::uuid")] session: uuid::Uuid, tags: Vec<&'a str>,
}
#[derive(Row, Serialize)]
struct Out<'a> { id: u64, value: f64, name: &'a str, at: u32 }

#[tokio::main(flavor = "current_thread")]
async fn main() -> Result<(), clickhouse::error::Error> {
    let a: Vec<String> = std::env::args().collect();
    let env = |k: &str, d: &str| std::env::var(k).unwrap_or(d.into());
    let (db, total): (String, u64) = (env("CH_DATABASE", "bench"), env("BENCH_ROWS", "10000000").parse().unwrap());
    let url = match std::env::var("CH_HOST") { Ok(h) => format!("https://{h}:{}", a[1]), Err(_) => format!("http://127.0.0.1:{}", a[1]) };
    let c = Client::default().with_url(url).with_user(env("CH_USER", "default")).with_password(env("CH_PASSWORD", "")).with_database(&db).with_compression(if a[2] == "lz4" { Compression::Lz4 } else { Compression::None });
    let sql = format!("SELECT * FROM {db}.{} SETTINGS max_threads = 1", a[3]);
    let (mut rows, mut t) = (0u64, 0u64);
    macro_rules! read { ($ty:ty, $r:ident => $sum:expr) => {{ let mut cur = c.query(&sql).fetch::<$ty>()?; while let Some($r) = cur.next().await? { rows += 1; t = t.wrapping_add($sum); } }}; }
    match a[3].as_str() {
        "ping" => for _ in 0..env("BENCH_PINGS", "5000").parse::<u32>().unwrap() { t += c.query("SELECT 1").fetch_one::<u8>().await? as u64; rows += 1 },
        "ints" => read!(Ints, r => r.v),
        "strings" => read!(Strings<'_>, r => ss(r.s)),
        "nested" => read!(Nested<'_>, r => (r.n.map_or(1, |v| v as u64)).wrapping_add(ss(r.l)).wrapping_add(r.a.len() as u64 + r.a.iter().map(|&x| x as u64).sum::<u64>())),
        "mixed" => read!(Mixed<'_>, r => {
            let (hi, lo) = r.session.as_u64_pair();
            [r.user_id as u64, r.at as u64, r.day as u64, r.at_ms as u64, r.price.to_bits(), r.score.to_bits(), r.ratio.to_bits() as u64, r.delta as i64 as u64, r.amount as u64, ss(r.url), ss(r.agent), ss(r.note),
             ss(r.country), ss(r.event), r.discount.map_or(1, f64::to_bits), r.referrer.map_or(1, ss), r.flag as u64, hi, lo, r.tags.len() as u64].iter().fold(r.id, |a, b| a.wrapping_add(*b)).wrapping_add(r.tags.iter().map(|s| ss(s)).sum())
        }),
        w => {
            let mut ins = c.insert::<Out>(if w == "insert" { "sink" } else { "check" }).await?;
            let mut name = String::new();
            for i in 0..total { use std::fmt::Write; name.clear(); write!(name, "user-{i}").unwrap(); ins.write(&Out { id: i, value: i as f64 * 0.5, name: &name, at: (1_700_000_000 + i) as u32 }).await?; }
            ins.end().await?;
            rows = total;
        }
    }
    println!("{rows} {t}");
    Ok(())
}
