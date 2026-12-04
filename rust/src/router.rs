//! Public facade over the registry and matcher. Pure Rust, no Python types.

use crate::errors::RouteError;
use crate::matcher::{match_path, MatchOutcome};
use crate::path::normalize;
use crate::registry::Registry;

#[derive(Debug, Default)]
pub struct Router {
    registry: Registry,
    strict_slashes: bool,
}

impl Router {
    pub fn new(strict_slashes: bool) -> Self {
        Self {
            registry: Registry::new(),
            strict_slashes,
        }
    }

    pub fn strict_slashes(&self) -> bool {
        self.strict_slashes
    }

    pub fn len(&self) -> usize {
        self.registry.len()
    }

    pub fn is_empty(&self) -> bool {
        self.registry.is_empty()
    }

    pub fn add(&mut self, method: &str, path: &str, route_id: usize) -> Result<(), RouteError> {
        self.registry
            .insert(method, path, route_id, self.strict_slashes)
    }

    pub fn find(&self, method: &str, path: &str) -> MatchOutcome {
        let normalized = normalize(path, self.strict_slashes);
        match_path(&self.registry.root, method, &normalized)
    }

    pub fn normalize(&self, path: &str) -> String {
        normalize(path, self.strict_slashes)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn found(r: &Router, m: &str, p: &str) -> (usize, Vec<(String, String)>) {
        match r.find(m, p) {
            MatchOutcome::Found { route_id, params } => (route_id, params),
            other => panic!("expected match for {m} {p}, got {other:?}"),
        }
    }

    fn kv(pairs: &[(&str, &str)]) -> Vec<(String, String)> {
        pairs
            .iter()
            .map(|(k, v)| (k.to_string(), v.to_string()))
            .collect()
    }

    #[test]
    fn static_routes() {
        let mut r = Router::new(false);
        r.add("GET", "/", 0).unwrap();
        r.add("GET", "/customers", 1).unwrap();
        r.add("POST", "/customers", 2).unwrap();
        assert_eq!(found(&r, "GET", "/"), (0, vec![]));
        assert_eq!(found(&r, "GET", "/customers"), (1, vec![]));
        assert_eq!(found(&r, "POST", "/customers/"), (2, vec![]));
        assert_eq!(found(&r, "GET", "//customers//"), (1, vec![]));
        assert_eq!(r.len(), 3);
    }

    #[test]
    fn dynamic_routes() {
        let mut r = Router::new(false);
        r.add("GET", "/customers/{customer_id}", 1).unwrap();
        r.add("GET", "/customers/{customer_id}/orders/{order_id}", 2)
            .unwrap();
        assert_eq!(
            found(&r, "GET", "/customers/42"),
            (1, kv(&[("customer_id", "42")]))
        );
        assert_eq!(
            found(&r, "GET", "/customers/42/orders/7"),
            (2, kv(&[("customer_id", "42"), ("order_id", "7")]))
        );
    }

    #[test]
    fn static_beats_dynamic_and_backtracks() {
        let mut r = Router::new(false);
        r.add("GET", "/users/me", 1).unwrap();
        r.add("GET", "/users/{id}", 2).unwrap();
        r.add("GET", "/a/b/c", 3).unwrap();
        r.add("GET", "/a/{x}/d", 4).unwrap();
        assert_eq!(found(&r, "GET", "/users/me"), (1, vec![]));
        assert_eq!(found(&r, "GET", "/users/you"), (2, kv(&[("id", "you")])));
        assert_eq!(found(&r, "GET", "/a/b/d"), (4, kv(&[("x", "b")])));
    }

    #[test]
    fn greedy_routes() {
        let mut r = Router::new(false);
        r.add("GET", "/files/{path+}", 1).unwrap();
        r.add("GET", "/files/readme", 2).unwrap();
        assert_eq!(
            found(&r, "GET", "/files/a/b/c.txt"),
            (1, kv(&[("path", "a/b/c.txt")]))
        );
        assert_eq!(found(&r, "GET", "/files/readme"), (2, vec![]));
        assert_eq!(r.find("GET", "/files"), MatchOutcome::NotFound);
    }

    #[test]
    fn method_not_allowed_lists_sorted_methods() {
        let mut r = Router::new(false);
        r.add("POST", "/items", 1).unwrap();
        r.add("GET", "/items", 2).unwrap();
        r.add("DELETE", "/items/{id}", 3).unwrap();
        assert_eq!(
            r.find("PUT", "/items"),
            MatchOutcome::MethodNotAllowed(vec!["GET".into(), "POST".into()])
        );
        assert_eq!(
            r.find("GET", "/items/1"),
            MatchOutcome::MethodNotAllowed(vec!["DELETE".into()])
        );
        assert_eq!(r.find("GET", "/nope"), MatchOutcome::NotFound);
    }

    #[test]
    fn head_falls_back_to_get() {
        let mut r = Router::new(false);
        r.add("GET", "/ping", 1).unwrap();
        assert_eq!(found(&r, "HEAD", "/ping"), (1, vec![]));
        r.add("HEAD", "/ping", 2).unwrap();
        assert_eq!(found(&r, "HEAD", "/ping"), (2, vec![]));
    }

    #[test]
    fn duplicates_and_conflicts() {
        let mut r = Router::new(false);
        r.add("GET", "/users/{id}", 1).unwrap();
        assert!(matches!(
            r.add("GET", "/users/{id}/", 2),
            Err(RouteError::DuplicateRoute { .. })
        ));
        assert!(matches!(
            r.add("GET", "/users/{user_id}/posts", 3),
            Err(RouteError::ConflictingParameter { .. })
        ));
        assert!(matches!(
            r.add("get", "/x", 4),
            Err(RouteError::InvalidMethod { .. })
        ));
        // Failed inserts must not change the count.
        assert_eq!(r.len(), 1);
    }

    #[test]
    fn strict_slashes() {
        let mut r = Router::new(true);
        r.add("GET", "/a", 1).unwrap();
        r.add("GET", "/a/", 2).unwrap();
        assert_eq!(found(&r, "GET", "/a"), (1, vec![]));
        assert_eq!(found(&r, "GET", "/a/"), (2, vec![]));
        r.add("GET", "/b/{id}", 3).unwrap();
        assert_eq!(r.find("GET", "/b/"), MatchOutcome::NotFound);
    }

    #[test]
    fn params_never_match_empty_segments() {
        let mut r = Router::new(true);
        r.add("GET", "/u/{id}", 1).unwrap();
        assert_eq!(r.find("GET", "/u/"), MatchOutcome::NotFound);
    }

    #[test]
    fn unicode_and_encoded_segments() {
        let mut r = Router::new(false);
        r.add("GET", "/tags/{tag}", 1).unwrap();
        assert_eq!(found(&r, "GET", "/tags/café"), (1, kv(&[("tag", "café")])));
        assert_eq!(
            found(&r, "GET", "/tags/a%2Fb"),
            (1, kv(&[("tag", "a%2Fb")]))
        );
    }

    #[test]
    fn many_routes() {
        let mut r = Router::new(false);
        for i in 0..10_000 {
            r.add("GET", &format!("/r{i}/{{id}}"), i).unwrap();
        }
        assert_eq!(found(&r, "GET", "/r9999/x"), (9999, kv(&[("id", "x")])));
    }
}
