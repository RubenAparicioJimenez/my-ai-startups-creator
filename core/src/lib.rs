//! Library target of the `factory-core` service.
//!
//! The HTTP contract is `openspec/contracts/core/health.openapi.yaml`.

use std::fmt;
use std::net::{AddrParseError, Ipv4Addr, SocketAddr, SocketAddrV4};

use axum::Json;
use axum::Router;
use axum::routing::get;
use serde::Serialize;

/// Name reported in the `service` field of the health payload.
const SERVICE_NAME: &str = "factory-core";

/// Environment variable that holds the address the service listens on.
pub const BIND_ADDR_ENV: &str = "CORE_BIND_ADDR";

/// Address the service listens on when `CORE_BIND_ADDR` is unset.
pub const DEFAULT_BIND_ADDR: SocketAddr =
    SocketAddr::V4(SocketAddrV4::new(Ipv4Addr::LOCALHOST, 8080));

/// Error returned by [`parse_bind_addr`].
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum BindAddrError {
    /// The value of `CORE_BIND_ADDR` is not a socket address such as `127.0.0.1:8080`.
    Invalid {
        value: String,
        reason: AddrParseError,
    },
}

impl fmt::Display for BindAddrError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            BindAddrError::Invalid { value, reason } => write!(
                f,
                "{BIND_ADDR_ENV} is not a valid socket address: {value:?} ({reason})"
            ),
        }
    }
}

impl std::error::Error for BindAddrError {}

/// Address to listen on, given the value of `CORE_BIND_ADDR` (`None` when it is unset).
pub fn parse_bind_addr(value: Option<&str>) -> Result<SocketAddr, BindAddrError> {
    match value {
        None => Ok(DEFAULT_BIND_ADDR),
        Some(raw) => raw
            .parse::<SocketAddr>()
            .map_err(|reason| BindAddrError::Invalid {
                value: raw.to_string(),
                reason,
            }),
    }
}

/// Liveness state reported by `GET /health`.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
#[serde(rename_all = "lowercase")]
pub enum HealthStatus {
    /// The service can answer requests.
    Ok,
}

/// Body of a `GET /health` response.
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct HealthResponse {
    pub status: HealthStatus,
    pub service: String,
    pub version: String,
}

impl HealthResponse {
    /// Health payload of the running build.
    pub fn current() -> Self {
        HealthResponse {
            status: HealthStatus::Ok,
            service: SERVICE_NAME.to_string(),
            version: env!("CARGO_PKG_VERSION").to_string(),
        }
    }
}

/// Router with every route the service defines.
pub fn app() -> Router {
    Router::new().route("/health", get(health))
}

async fn health() -> Json<HealthResponse> {
    Json(HealthResponse::current())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn health_status_ok_serializes_as_ok() {
        let json = serde_json::to_string(&HealthStatus::Ok).unwrap();
        assert_eq!(json, r#""ok""#);
    }

    #[test]
    fn unset_bind_addr_defaults_to_localhost_8080() {
        let addr = parse_bind_addr(None).unwrap();
        assert_eq!(addr, "127.0.0.1:8080".parse::<SocketAddr>().unwrap());
    }

    #[test]
    fn valid_ipv4_bind_addr_is_used() {
        let addr = parse_bind_addr(Some("0.0.0.0:3000")).unwrap();
        assert_eq!(addr, "0.0.0.0:3000".parse::<SocketAddr>().unwrap());
    }

    #[test]
    fn valid_ipv6_bind_addr_is_used() {
        let addr = parse_bind_addr(Some("[::1]:9000")).unwrap();
        assert_eq!(addr, "[::1]:9000".parse::<SocketAddr>().unwrap());
    }

    #[test]
    fn invalid_bind_addr_error_names_variable_and_value() {
        let err = parse_bind_addr(Some("not-an-address")).unwrap_err();
        let message = err.to_string();
        assert!(message.contains("CORE_BIND_ADDR"), "message: {message}");
        assert!(message.contains("not-an-address"), "message: {message}");
    }

    #[test]
    fn bind_addr_without_port_is_invalid() {
        let err = parse_bind_addr(Some("127.0.0.1")).unwrap_err();
        assert!(matches!(err, BindAddrError::Invalid { .. }));
    }
}
