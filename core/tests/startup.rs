//! Tests of the binary's startup. None of them lets the binary bind a port.

use std::process::Command;

#[test]
fn invalid_bind_addr_exits_non_zero_with_error_naming_variable() {
    let output = Command::new(env!("CARGO_BIN_EXE_factory-core"))
        .env("CORE_BIND_ADDR", "not-an-address")
        .output()
        .unwrap();

    assert!(!output.status.success(), "status: {:?}", output.status);
    let stderr = String::from_utf8(output.stderr).unwrap();
    assert!(stderr.contains("CORE_BIND_ADDR"), "stderr: {stderr}");
    assert!(stderr.contains("not-an-address"), "stderr: {stderr}");
}
