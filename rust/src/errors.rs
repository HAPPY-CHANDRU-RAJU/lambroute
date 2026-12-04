//! Structured routing errors. These never panic; the Python binding layer
//! translates them into `lambroute.exceptions.RouteConfigurationError`.

use std::fmt;

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum RouteError {
    /// The path template is syntactically invalid.
    InvalidPath { path: String, reason: String },
    /// The HTTP method is not a valid token.
    InvalidMethod { method: String },
    /// The same method + normalized path was registered twice.
    DuplicateRoute { method: String, path: String },
    /// Two templates use different parameter names at the same position,
    /// e.g. `/users/{id}` and `/users/{user_id}/posts`.
    ConflictingParameter {
        path: String,
        existing: String,
        new: String,
    },
}

impl fmt::Display for RouteError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            RouteError::InvalidPath { path, reason } => {
                write!(f, "invalid route path {path:?}: {reason}")
            }
            RouteError::InvalidMethod { method } => {
                write!(f, "invalid HTTP method {method:?}")
            }
            RouteError::DuplicateRoute { method, path } => {
                write!(f, "duplicate route: {method} {path} is already registered")
            }
            RouteError::ConflictingParameter {
                path,
                existing,
                new,
            } => write!(
                f,
                "conflicting path parameter in {path:?}: {{{new}}} conflicts with \
                 existing {{{existing}}} at the same position"
            ),
        }
    }
}

impl std::error::Error for RouteError {}

impl RouteError {
    /// Stable machine-readable code, mirrored by the pure-Python engine.
    pub fn code(&self) -> &'static str {
        match self {
            RouteError::InvalidPath { .. } => "invalid_path",
            RouteError::InvalidMethod { .. } => "invalid_method",
            RouteError::DuplicateRoute { .. } => "duplicate_route",
            RouteError::ConflictingParameter { .. } => "conflicting_parameter",
        }
    }
}
