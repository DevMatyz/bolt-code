use std::collections::HashMap;
fn main() {
    let mut counts: HashMap<String, i64> = HashMap::new();
    let mut total_len = 0usize;
    for i in 0..3_000_000i64 {
        let key = "user_".to_string() + &(i % 50_000).to_string() + "_" + &(i % 7).to_string();
        total_len += key.len();
        *counts.entry(key).or_insert(0) += 1;
    }
    let mut csv = String::new();
    for i in 0..200_000i64 {
        csv += &(i * 3).to_string();
        csv += ",";
    }
    let mut fields = 0;
    let mut digits = 0;
    for part in csv.split(',') {
        fields += 1;
        digits += part.len();
    }
    println!("{} {} {} {} {}", counts.len(), total_len, counts.get("user_42_0").copied().unwrap_or(0), fields, digits);
}
