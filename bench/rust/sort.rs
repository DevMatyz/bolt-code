fn main() {
    let mut s: u64 = 42;
    let mut rand = || { s ^= s >> 12; s ^= s << 25; s ^= s >> 27; s.wrapping_mul(0x2545F4914F6CDD1D) };
    let n = 20_000_000usize;
    let mut xs = vec![0i64; n];
    for i in 0..n { xs[i] = (rand() % 1_000_000_000) as i64; }
    xs.sort_unstable();
    let mut ok = true;
    for i in 1..n { if xs[i - 1] > xs[i] { ok = false; } }
    println!("{} {} {}", ok, xs[0], xs[n / 2]);
}
