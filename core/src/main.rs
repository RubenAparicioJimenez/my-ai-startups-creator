//! Binary target of the `factory-core` service.

use std::process::ExitCode;

use factory_core::{BIND_ADDR_ENV, app, parse_bind_addr};
use tokio::net::TcpListener;

#[tokio::main]
async fn main() -> ExitCode {
    // A value that is not valid Unicode is converted lossily, so it fails to
    // parse and is reported like any other invalid value.
    let raw = std::env::var_os(BIND_ADDR_ENV).map(|value| value.to_string_lossy().into_owned());

    let addr = match parse_bind_addr(raw.as_deref()) {
        Ok(addr) => addr,
        Err(err) => {
            eprintln!("factory-core: {err}");
            return ExitCode::FAILURE;
        }
    };

    let listener = match TcpListener::bind(addr).await {
        Ok(listener) => listener,
        Err(err) => {
            eprintln!("factory-core: cannot listen on {addr}: {err}");
            return ExitCode::FAILURE;
        }
    };

    if let Err(err) = axum::serve(listener, app()).await {
        eprintln!("factory-core: server stopped: {err}");
        return ExitCode::FAILURE;
    }

    ExitCode::SUCCESS
}
