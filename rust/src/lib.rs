//! Native routing engine for `lambroute`.
//!
//! The routing core (`path`, `registry`, `matcher`, `router`) is plain Rust
//! with no Python dependency, so it is testable with `cargo test`. The PyO3
//! bindings are compiled only with the `python` feature (enabled by maturin).
//!
//! Boundary contract (one crossing per request):
//!   `NativeRouter.match_route(method, path)` returns
//!     * `(route_id: int, params: dict[str, str])`  on a match
//!     * `(None, ("GET", "POST", ...))`             path exists, method does not
//!     * `(None, ())`                               no route

pub mod errors;
pub mod matcher;
pub mod path;
pub mod registry;
pub mod router;

pub use errors::RouteError;
pub use matcher::MatchOutcome;
pub use router::Router;

#[cfg(feature = "python")]
mod python {
    use pyo3::create_exception;
    use pyo3::exceptions::PyValueError;
    use pyo3::prelude::*;
    use pyo3::types::{PyDict, PyTuple};

    use crate::{MatchOutcome, Router};

    create_exception!(
        _native,
        RouteDefinitionError,
        PyValueError,
        "Raised for invalid, duplicate or conflicting route definitions. args = (code, message)."
    );

    #[pyclass(module = "lambroute._native", name = "NativeRouter")]
    pub struct NativeRouter {
        inner: Router,
    }

    #[pymethods]
    impl NativeRouter {
        #[new]
        #[pyo3(signature = (strict_slashes = false))]
        fn new(strict_slashes: bool) -> Self {
            Self {
                inner: Router::new(strict_slashes),
            }
        }

        #[getter]
        fn strict_slashes(&self) -> bool {
            self.inner.strict_slashes()
        }

        fn add(&mut self, method: &str, path: &str, route_id: usize) -> PyResult<()> {
            self.inner
                .add(method, path, route_id)
                .map_err(|e| RouteDefinitionError::new_err((e.code(), e.to_string())))
        }

        fn match_route<'py>(
            &self,
            py: Python<'py>,
            method: &str,
            path: &str,
        ) -> PyResult<Bound<'py, PyTuple>> {
            match self.inner.find(method, path) {
                MatchOutcome::Found { route_id, params } => {
                    let dict = PyDict::new(py);
                    for (k, v) in params {
                        dict.set_item(k, v)?;
                    }
                    PyTuple::new(
                        py,
                        [route_id.into_pyobject(py)?.into_any(), dict.into_any()],
                    )
                }
                MatchOutcome::MethodNotAllowed(methods) => {
                    let allowed = PyTuple::new(py, methods)?;
                    PyTuple::new(py, [py.None().into_bound(py), allowed.into_any()])
                }
                MatchOutcome::NotFound => {
                    let empty = PyTuple::empty(py);
                    PyTuple::new(py, [py.None().into_bound(py), empty.into_any()])
                }
            }
        }

        fn normalize(&self, path: &str) -> String {
            self.inner.normalize(path)
        }

        fn __len__(&self) -> usize {
            self.inner.len()
        }

        fn __repr__(&self) -> String {
            format!(
                "NativeRouter(routes={}, strict_slashes={})",
                self.inner.len(),
                self.inner.strict_slashes()
            )
        }
    }

    #[pymodule]
    fn _native(m: &Bound<'_, PyModule>) -> PyResult<()> {
        m.add_class::<NativeRouter>()?;
        m.add(
            "RouteDefinitionError",
            m.py().get_type::<RouteDefinitionError>(),
        )?;
        m.add("__version__", env!("CARGO_PKG_VERSION"))?;
        Ok(())
    }
}
