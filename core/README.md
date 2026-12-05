# core

Rust services of the factory, built on Axum and Tokio.

The Cargo package is `factory-core`: Cargo rejects `core` as a package name because it clashes with Rust's built-in `core` crate. It has a library target (`factory_core`) and a binary target (`factory-core`).

Run every command below from this directory (`core/`).

## Prerequisites

`rustup`. `rust-toolchain.toml` pins Rust 1.100.1 with `rustfmt` and `clippy`. Install the pinned toolchain and check that it is the active one:

```bash
rustup toolchain install
rustup show
```

## Build

```bash
cargo build
```

## Run

```bash
cargo run
```

The service listens on `127.0.0.1:8080` and prints nothing while it runs. Stop it with Ctrl+C. From another terminal:

```bash
curl -s 127.0.0.1:8080/health
```

Expected body (the version is the package version of the build):

```json
{"status":"ok","service":"factory-core","version":"0.1.0"}
```

To listen on another address, set `CORE_BIND_ADDR`:

```bash
CORE_BIND_ADDR=127.0.0.1:3000 cargo run
```

| Variable         | Default          | Meaning |
|------------------|------------------|---------|
| `CORE_BIND_ADDR` | `127.0.0.1:8080` | Socket address to listen on, as `IP:port` (`[IPv6]:port` for IPv6). Host names such as `localhost:8080` are rejected. |

If `CORE_BIND_ADDR` is not a valid socket address, or the address cannot be bound, the service prints an error to stderr and exits with code 1 without listening.

## Endpoints

| Method and path | Response |
|-----------------|----------|
| `GET /health`   | 200, `application/json`, body above |
| `HEAD /health`  | 200, same headers as `GET`, no body (Axum answers `HEAD` on every `GET` route) |
| Any other method on `/health` | 405, with `allow: GET,HEAD` |
| Any other path  | 404 |

Contract: `openspec/contracts/core/health.openapi.yaml`.

## Test

```bash
cargo test
```

The HTTP tests run the router in process with `tower::ServiceExt::oneshot` and bind no port. The startup test runs the binary with an invalid `CORE_BIND_ADDR`, so it exits before binding.

## Layout

- `src/lib.rs`: `HealthStatus`, `HealthResponse`, the router (`app()`) and `parse_bind_addr`.
- `src/main.rs`: reads `CORE_BIND_ADDR`, binds the listener and serves the router.
- `tests/health.rs`: `GET /health`, `HEAD /health`, 405 and 404.
- `tests/startup.rs`: exit code and error message on an invalid `CORE_BIND_ADDR`.

## Definition of Done

Run from this directory:

```bash
cargo fmt --check && cargo clippy -- -D warnings && cargo test
```
