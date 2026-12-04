//! Route registry: a segment trie keyed by static text, with at most one
//! named-parameter child and one greedy child per node.

use std::collections::HashMap;

use crate::errors::RouteError;
use crate::path::{parse_template, Segment};

#[derive(Debug, Default)]
pub struct Node {
    pub(crate) statics: HashMap<String, Node>,
    pub(crate) param: Option<(String, Box<Node>)>,
    pub(crate) greedy: Option<(String, Box<Node>)>,
    /// (METHOD, route_id). Kept as a small vector: nodes rarely carry more
    /// than a handful of methods, so a linear scan beats hashing.
    pub(crate) handlers: Vec<(String, usize)>,
}

impl Node {
    #[inline]
    pub(crate) fn lookup(&self, method: &str) -> Option<usize> {
        self.handlers
            .iter()
            .find(|(m, _)| m == method)
            .map(|(_, id)| *id)
            .or_else(|| {
                // HEAD is served by GET when no explicit HEAD route exists.
                if method == "HEAD" {
                    self.handlers
                        .iter()
                        .find(|(m, _)| m == "GET")
                        .map(|(_, id)| *id)
                } else {
                    None
                }
            })
    }
}

fn validate_method(method: &str) -> Result<(), RouteError> {
    let ok =
        !method.is_empty() && method.len() <= 32 && method.bytes().all(|b| b.is_ascii_uppercase());
    if ok {
        Ok(())
    } else {
        Err(RouteError::InvalidMethod {
            method: method.to_string(),
        })
    }
}

#[derive(Debug, Default)]
pub struct Registry {
    pub(crate) root: Node,
    pub(crate) len: usize,
}

impl Registry {
    pub fn new() -> Self {
        Self::default()
    }

    pub fn len(&self) -> usize {
        self.len
    }

    pub fn is_empty(&self) -> bool {
        self.len == 0
    }

    /// Insert a route. `method` must already be upper-case.
    pub fn insert(
        &mut self,
        method: &str,
        path: &str,
        route_id: usize,
        strict_slashes: bool,
    ) -> Result<(), RouteError> {
        validate_method(method)?;
        let segments = parse_template(path, strict_slashes)?;

        let mut node = &mut self.root;
        for segment in segments {
            node = match segment {
                Segment::Static(text) => node.statics.entry(text).or_default(),
                Segment::Param(name) => {
                    let slot = node
                        .param
                        .get_or_insert_with(|| (name.clone(), Box::default()));
                    if slot.0 != name {
                        return Err(RouteError::ConflictingParameter {
                            path: path.to_string(),
                            existing: slot.0.clone(),
                            new: name,
                        });
                    }
                    &mut slot.1
                }
                Segment::Greedy(name) => {
                    let slot = node
                        .greedy
                        .get_or_insert_with(|| (name.clone(), Box::default()));
                    if slot.0 != name {
                        return Err(RouteError::ConflictingParameter {
                            path: path.to_string(),
                            existing: format!("{}+", slot.0),
                            new: format!("{name}+"),
                        });
                    }
                    &mut slot.1
                }
            };
        }

        if node.handlers.iter().any(|(m, _)| m == method) {
            return Err(RouteError::DuplicateRoute {
                method: method.to_string(),
                path: path.to_string(),
            });
        }
        node.handlers.push((method.to_string(), route_id));
        self.len += 1;
        Ok(())
    }
}
