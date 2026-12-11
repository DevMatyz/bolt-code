use std::sync::atomic::{AtomicUsize, Ordering};
use std::thread;

/// Dynamic work-sharing over 0..n with per-thread accumulators (what Bolt's `par for` does).
fn par_sum<F: Fn(usize, usize) -> i64 + Sync>(n: usize, f: F) -> i64 {
    let t = thread::available_parallelism().map(|x| x.get()).unwrap_or(1);
    let chunk = (n / (t * 8)).max(1);
    let next = AtomicUsize::new(0);
    thread::scope(|s| {
        let hs: Vec<_> = (0..t).map(|_| s.spawn(|| {
            let mut acc = 0i64;
            loop {
                let st = next.fetch_add(chunk, Ordering::Relaxed);
                if st >= n { break; }
                acc += f(st, (st + chunk).min(n));
            }
            acc
        })).collect();
        hs.into_iter().map(|h| h.join().unwrap()).sum()
    })
}

fn main() {
    let size = 4000usize;
    let inside = par_sum(size, |lo, hi| {
        let mut cnt = 0i64;
        for py in lo..hi {
            let ci = 2.0 * (py as f64) / (size as f64) - 1.0;
            for px in 0..size {
                let cr = 2.0 * (px as f64) / (size as f64) - 1.5;
                let (mut zr, mut zi) = (0.0f64, 0.0f64);
                let mut i = 0;
                while i < 100 && zr * zr + zi * zi <= 4.0 {
                    let t = zr * zr - zi * zi + cr;
                    zi = 2.0 * zr * zi + ci;
                    zr = t;
                    i += 1;
                }
                if i == 100 { cnt += 1; }
            }
        }
        cnt
    });
    println!("{}", inside);
}
