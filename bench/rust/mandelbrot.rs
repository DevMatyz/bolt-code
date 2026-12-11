fn main() {
    let size = 4000;
    let mut inside = 0i64;
    for py in 0..size {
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
            if i == 100 { inside += 1; }
        }
    }
    println!("{}", inside);
}
