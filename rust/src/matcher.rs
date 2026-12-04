//! Deterministic route matching with backtracking.
//!
//! Priority at every segment: static > `{param}` > `{param+}`. If a more
//! specific branch fails deeper in the tree the matcher backtracks, so
//! `/a/{x}/d` still matches `/a/b/d` even when `/a/b/c` exists.

use crate::registry::Node;

#[derive(Debug, PartialEq, Eq)]
pub enum MatchOutcome {
    Found {
        route_id: usize,
        params: Vec<(String, String)>,
    },
    /// The path exists but not for this method. Methods are sorted and unique.
    MethodNotAllowed(Vec<String>),
    NotFound,
}

pub fn match_path(root: &Node, method: &str, normalized_path: &str) -> MatchOutcome {
    let segments = crate::path::split(normalized_path);
    let mut params: Vec<(&str, String)> = Vec::new();
    let mut allowed: Vec<&str> = Vec::new();

    match walk(root, &segments, 0, method, &mut params, &mut allowed) {
        Some(route_id) => MatchOutcome::Found {
            route_id,
            params: params
                .into_iter()
                .map(|(k, v)| (k.to_string(), v))
                .collect(),
        },
        None if !allowed.is_empty() => {
            let mut methods: Vec<String> = allowed.into_iter().map(str::to_string).collect();
            methods.sort_unstable();
            methods.dedup();
            MatchOutcome::MethodNotAllowed(methods)
        }
        None => MatchOutcome::NotFound,
    }
}

fn terminal<'n>(node: &'n Node, method: &str, allowed: &mut Vec<&'n str>) -> Option<usize> {
    if node.handlers.is_empty() {
        return None;
    }
    match node.lookup(method) {
        Some(id) => Some(id),
        None => {
            allowed.extend(node.handlers.iter().map(|(m, _)| m.as_str()));
            None
        }
    }
}

fn walk<'n>(
    node: &'n Node,
    segments: &[&str],
    idx: usize,
    method: &str,
    params: &mut Vec<(&'n str, String)>,
    allowed: &mut Vec<&'n str>,
) -> Option<usize> {
    if idx == segments.len() {
        return terminal(node, method, allowed);
    }
    let segment = segments[idx];

    if let Some(child) = node.statics.get(segment) {
        if let Some(id) = walk(child, segments, idx + 1, method, params, allowed) {
            return Some(id);
        }
    }

    if !segment.is_empty() {
        if let Some((name, child)) = &node.param {
            params.push((name.as_str(), segment.to_string()));
            if let Some(id) = walk(child, segments, idx + 1, method, params, allowed) {
                return Some(id);
            }
            params.pop();
        }

        if let Some((name, child)) = &node.greedy {
            if let Some(id) = terminal(child, method, allowed) {
                params.push((name.as_str(), segments[idx..].join("/")));
                return Some(id);
            }
        }
    }
    None
}
