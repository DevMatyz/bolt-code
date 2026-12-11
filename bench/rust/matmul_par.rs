use std::thread;
fn main() {
    let n = 1000usize;
    let mut a = vec![0.0f64; n * n];
    let mut b = vec![0.0f64; n * n];
    let mut c = vec![0.0f64; n * n];
    for i in 0..n * n {
        a[i] = ((i % 7) as f64) * 0.5;
        b[i] = ((i % 11) as f64) * 0.25;
    }
    let t = thread::available_parallelism().map(|x| x.get()).unwrap_or(1);
    let rows = (n + t - 1) / t;
    let (a, b) = (&a, &b);
    thread::scope(|s| {
        for (ci, block) in c.chunks_mut(rows * n).enumerate() {
            s.spawn(move || {
                for (r, crow) in block.chunks_mut(n).enumerate() {
                    let i = ci * rows + r;
                    for k in 0..n {
                        let aik = a[i * n + k];
                        let brow = &b[k * n..(k + 1) * n];
                        for (cv, bv) in crow.iter_mut().zip(brow) {
                            *cv += aik * bv;
                        }
                    }
                }
            });
        }
    });
    let s: f64 = c.iter().sum();
    println!("{}", s);
}
