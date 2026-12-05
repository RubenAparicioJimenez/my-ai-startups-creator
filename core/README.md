# core

Rust services of the factory, built on Axum and Tokio.

Status: not scaffolded. The Cargo package (`factory-core`; Cargo rejects `core` as a package name because it clashes with Rust's built-in `core` crate) and its code are created by the tasks of the OpenSpec change `m0-factory-bootstrap` once that change is approved (see `openspec/changes/m0-factory-bootstrap/tasks.md`).

Definition of Done, run from this directory:

```bash
cargo fmt --check && cargo clippy -- -D warnings && cargo test
```
