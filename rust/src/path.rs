//! Path normalization and route-template parsing.

use crate::errors::RouteError;

/// One parsed segment of a route template.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Segment {
    Static(String),
    /// `{name}` — matches exactly one non-empty segment.
    Param(String),
    /// `{name+}` — matches one or more remaining segments (API Gateway style).
    Greedy(String),
}

/// Normalize a request or template path:
/// * guarantees a leading `/`
/// * collapses repeated slashes
/// * removes the trailing slash unless `strict_slashes` is set
///
/// The root path is always `/`.
pub fn normalize(path: &str, strict_slashes: bool) -> String {
    let mut out = String::with_capacity(path.len() + 1);
    out.push('/');
    let mut prev_slash = true;
    for ch in path.chars() {
        if ch == '/' {
            if !prev_slash {
                out.push('/');
            }
            prev_slash = true;
        } else {
            out.push(ch);
            prev_slash = false;
        }
    }
    let had_trailing = path.len() > 1 && path.ends_with('/');
    if out.len() > 1 && out.ends_with('/') {
        out.pop();
    }
    if strict_slashes && had_trailing && out.len() > 1 {
        out.push('/');
    }
    out
}

/// Split a normalized path into segments without allocating new strings.
/// A trailing slash (strict mode) yields a final empty segment so that
/// `/a/` and `/a` remain distinct.
pub fn split(path: &str) -> Vec<&str> {
    let trimmed = path.strip_prefix('/').unwrap_or(path);
    if trimmed.is_empty() {
        return Vec::new();
    }
    trimmed.split('/').collect()
}

fn is_identifier(name: &str) -> bool {
    let mut chars = name.chars();
    match chars.next() {
        Some(c) if c == '_' || c.is_ascii_alphabetic() => {}
        _ => return false,
    }
    chars.all(|c| c == '_' || c.is_ascii_alphanumeric())
}

/// Parse a route template such as `/users/{user_id}/files/{path+}`.
pub fn parse_template(path: &str, strict_slashes: bool) -> Result<Vec<Segment>, RouteError> {
    let invalid = |reason: &str| RouteError::InvalidPath {
        path: path.to_string(),
        reason: reason.to_string(),
    };

    if path.is_empty() {
        return Err(invalid("path must not be empty"));
    }
    if path
        .chars()
        .any(|c| c.is_control() || c == ' ' || c == '?' || c == '#')
    {
        return Err(invalid(
            "path contains whitespace, control, '?' or '#' characters",
        ));
    }

    let normalized = normalize(path, strict_slashes);
    let raw_segments = split(&normalized);
    let mut segments = Vec::with_capacity(raw_segments.len());
    let mut seen: Vec<&str> = Vec::new();
    let last = raw_segments.len().saturating_sub(1);

    for (i, raw) in raw_segments.iter().enumerate() {
        let opens = raw.matches('{').count();
        let closes = raw.matches('}').count();
        if opens == 0 && closes == 0 {
            segments.push(Segment::Static((*raw).to_string()));
            continue;
        }
        if opens != 1 || closes != 1 || !raw.starts_with('{') || !raw.ends_with('}') {
            return Err(invalid(
                "parameters must occupy a whole segment, e.g. '/items/{item_id}'",
            ));
        }
        let inner = &raw[1..raw.len() - 1];
        let (name, greedy) = match inner.strip_suffix('+') {
            Some(n) => (n, true),
            None => (inner, false),
        };
        if !is_identifier(name) {
            return Err(invalid(&format!(
                "parameter name {name:?} is not a valid identifier"
            )));
        }
        if seen.contains(&name) {
            return Err(invalid(&format!(
                "parameter {name:?} appears more than once"
            )));
        }
        seen.push(name);
        if greedy {
            if i != last {
                return Err(invalid(
                    "greedy parameter '{name+}' must be the last segment",
                ));
            }
            segments.push(Segment::Greedy(name.to_string()));
        } else {
            segments.push(Segment::Param(name.to_string()));
        }
    }
    Ok(segments)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn normalizes_slashes() {
        assert_eq!(normalize("", false), "/");
        assert_eq!(normalize("/", false), "/");
        assert_eq!(normalize("//", false), "/");
        assert_eq!(normalize("users", false), "/users");
        assert_eq!(normalize("/users/", false), "/users");
        assert_eq!(normalize("//users///1//", false), "/users/1");
    }

    #[test]
    fn strict_slashes_keep_trailing() {
        assert_eq!(normalize("/users/", true), "/users/");
        assert_eq!(normalize("/users", true), "/users");
        assert_eq!(normalize("/", true), "/");
        assert_eq!(normalize("//users//", true), "/users/");
    }

    #[test]
    fn splits_segments() {
        assert!(split("/").is_empty());
        assert_eq!(split("/a/b"), vec!["a", "b"]);
        assert_eq!(split("/a/"), vec!["a", ""]);
    }

    #[test]
    fn parses_templates() {
        let segs = parse_template("/users/{user_id}/files/{path+}", false).unwrap();
        assert_eq!(
            segs,
            vec![
                Segment::Static("users".into()),
                Segment::Param("user_id".into()),
                Segment::Static("files".into()),
                Segment::Greedy("path".into()),
            ]
        );
    }

    #[test]
    fn rejects_malformed_templates() {
        for bad in [
            "",
            "/users/{",
            "/users/}",
            "/users/{}",
            "/users/{1abc}",
            "/users/x{id}",
            "/users/{id}x",
            "/users/{a}{b}",
            "/users/{id}/{id}",
            "/files/{path+}/more",
            "/with space",
            "/q?x=1",
            "/frag#x",
            "/users/{bad-name}",
        ] {
            assert!(
                parse_template(bad, false).is_err(),
                "expected error for {bad:?}"
            );
        }
    }
}
