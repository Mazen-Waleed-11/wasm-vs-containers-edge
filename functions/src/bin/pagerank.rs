//! SeBS `501.graph-pagerank`: PageRank (d=0.85, 30 iterations) on a
//! generated 20,000-node / 100,000-edge graph (scientific, memory access).
fn main() {
    wvc_functions::run("pagerank", || {
        let (n, m, iters, d) = (20_000usize, 100_000usize, 30, 0.85f64);
        let mut rng = wvc_functions::Lcg::new(501);
        let mut out_edges: Vec<Vec<u32>> = vec![Vec::new(); n];
        for _ in 0..m {
            let s = rng.below(n as u64) as usize;
            let t = rng.below(n as u64) as u32;
            out_edges[s].push(t);
        }
        let mut rank = vec![1.0 / n as f64; n];
        let mut next = vec![0.0f64; n];
        for _ in 0..iters {
            next.iter_mut().for_each(|x| *x = (1.0 - d) / n as f64);
            let mut dangling = 0.0;
            for (s, outs) in out_edges.iter().enumerate() {
                if outs.is_empty() { dangling += rank[s]; continue; }
                let share = d * rank[s] / outs.len() as f64;
                for &t in outs { next[t as usize] += share; }
            }
            let add = d * dangling / n as f64;
            next.iter_mut().for_each(|x| *x += add);
            std::mem::swap(&mut rank, &mut next);
        }
        let max = rank.iter().cloned().fold(0.0, f64::max);
        format!("{:.8}", max)
    });
}
