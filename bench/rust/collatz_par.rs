use std::sync::atomic::{AtomicUsize, Ordering};
use std::thread;

fn steps(start: i64) -> i64 {
    let mut n = start;
    let mut s = 0;
    while n != 1 {
        if n % 2 == 0 { n = n / 2 } else { n = 3 * n + 1 }
        s += 1;
    }
    s
}

fn main() {
    let n = 10_000_000usize;
    let t = thread::available_parallelism().map(|x| x.get()).unwrap_or(1);
    let chunk = (n / (t * 8)).max(1);
    let next = AtomicUsize::new(1);
    let (best, total) = thread::scope(|s| {
        let hs: Vec<_> = (0..t).map(|_| s.spawn(|| {
            let (mut best, mut total) = (0i64, 0i64);
            loop {
                let st = next.fetch_add(chunk, Ordering::Relaxed);
                if st >= n { break; }
                for i in st..(st + chunk).min(n) {
                    let s = steps(i as i64);
                    best = best.max(s);
                    total += s;
                }
            }
            (best, total)
        })).collect();
        hs.into_iter().map(|h| h.join().unwrap()).fold((0, 0), |a, b| (a.0.max(b.0), a.1 + b.1))
    });
    println!("{} {}", best, total);
}
