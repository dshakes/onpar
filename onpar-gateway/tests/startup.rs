//! The binary's refusals, exercised by running the binary.
//!
//! `ready()` and `parse()` have unit tests, and they both passed while the
//! *call site* was missing — which is the same shape as the bug they were
//! written for: a guard that exists and is not on the path. So these run the
//! real process and read its exit code.

#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic)]

use std::process::Command;

/// The binary under test, where cargo says it built it.
///
/// Asked, not guessed. This used to walk up from the test executable, which
/// assumed a `target/debug/deps` layout cargo never promised: on 1.100 the
/// binary was not there and all four tests died at `spawn` in 0.00s.
fn bin() -> &'static str {
    env!("CARGO_BIN_EXE_onpar-gateway")
}

/// Run the binary and wait for it to exit — but only for a while.
///
/// Every case here asserts a *refusal*, so the failure mode under test is the
/// binary deciding to serve instead. `output()` would then block until the heat
/// death of the suite, and a test that hangs is worse than one that fails: CI
/// reports a timeout, not a diagnosis. So: poll, and on the deadline kill it and
/// report the thing that actually happened.
fn run(args: &[&str]) -> (i32, String) {
    use std::process::Stdio;
    let mut child = Command::new(bin())
        .args(args)
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .expect("spawn gateway");

    let deadline = std::time::Instant::now() + std::time::Duration::from_secs(10);
    loop {
        match child.try_wait().expect("wait") {
            Some(status) => {
                let out = child.wait_with_output().expect("output");
                let text = String::from_utf8_lossy(&out.stdout).to_string()
                    + &String::from_utf8_lossy(&out.stderr);
                return (status.code().unwrap_or(-1), text);
            }
            None if std::time::Instant::now() > deadline => {
                let _ = child.kill();
                let _ = child.wait();
                panic!("still running after 10s — it served instead of refusing: {args:?}");
            }
            None => std::thread::sleep(std::time::Duration::from_millis(20)),
        }
    }
}

#[test]
fn it_refuses_to_serve_when_the_capture_log_cannot_be_written() {
    // The whole reason to be in the request path is the recording. A gateway
    // that proxies happily while recording nothing looks identical to one that
    // is working — and the append error is logged from a spawned task, so
    // nothing surfaces it.
    let dir = tempfile::tempdir().expect("tempdir");
    let occupied = dir.path().join("log-is-a-directory");
    std::fs::create_dir(&occupied).expect("mkdir");

    let (code, out) = run(&[
        "--upstream",
        "http://127.0.0.1:1",
        "--capture",
        occupied.to_str().expect("utf8"),
    ]);
    assert_eq!(code, 2, "should exit rather than serve: {out}");
    assert!(out.contains("not writable"), "{out}");
    assert!(!out.contains("listening"), "it bound a port anyway: {out}");
}

#[test]
fn it_refuses_to_move_traffic_at_startup() {
    // `control.rs` refuses an unconfirmed candidate-share increase — reason,
    // admin token, transition record. A launch flag had none of that.
    let (code, out) = run(&[
        "--upstream",
        "http://a",
        "--candidate",
        "http://b",
        "--percent",
        "100",
        "--no-capture",
    ]);
    assert_eq!(code, 2, "{out}");
    assert!(out.contains("control surface"), "{out}");
    assert!(!out.contains("listening"), "{out}");
}

#[test]
fn it_refuses_an_upstream_it_would_have_to_invent() {
    let (code, out) = run(&["--no-capture"]);
    assert_eq!(code, 2, "{out}");
    assert!(out.contains("--upstream is required"), "{out}");
}

#[test]
fn help_is_help_and_not_an_error() {
    // The control: a binary that exited 2 on everything would satisfy every
    // assertion above.
    let (code, out) = run(&["--help"]);
    assert_eq!(code, 0, "{out}");
    assert!(out.contains("--upstream"), "{out}");
}

#[test]
fn a_key_file_that_is_not_32_raw_bytes_stops_startup_and_survives() {
    // M4, at the binary: a KMS key written as base64 used to be replaced by a
    // fresh random key, silently, and the gateway served under it.
    let dir = tempfile::tempdir().expect("tempdir");
    let key = dir.path().join("kms.key");
    let b64 = b"c2VjcmV0LWtleS1tYXRlcmlhbC1mcm9tLWEta21zLTEyMw==\n";
    std::fs::write(&key, b64).expect("write key");
    let (code, out) = run(&[
        "--upstream",
        "http://127.0.0.1:1",
        "--capture",
        dir.path().join("c.log").to_str().expect("utf8"),
        "--key",
        key.to_str().expect("utf8"),
    ]);
    assert_eq!(code, 2, "{out}");
    assert!(
        out.contains("kms.key") && out.contains("32 raw bytes"),
        "{out}"
    );
    assert!(!out.contains("listening"), "{out}");
    assert_eq!(
        std::fs::read(&key).expect("read"),
        b64,
        "the key was replaced"
    );
}

#[cfg(unix)]
#[test]
fn without_a_configured_token_one_is_written_owner_only_and_never_printed() {
    // H3: there is no open control surface. The binary must write the token
    // where the operator can read it and nobody else can, and print the path.
    use std::os::unix::fs::PermissionsExt;
    use std::process::Stdio;

    let dir = tempfile::tempdir().expect("tempdir");
    let log = dir.path().join("c.log");
    let token_file = dir.path().join("c.admin-token");
    let mut child = Command::new(bin())
        .args([
            "--upstream",
            "http://127.0.0.1:1",
            "--port",
            "0",
            "--capture",
        ])
        .arg(&log)
        .env_remove("ONPAR_ADMIN_TOKEN")
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .expect("spawn gateway");
    let deadline = std::time::Instant::now() + std::time::Duration::from_secs(10);
    while std::fs::read_to_string(&token_file).map_or(true, |t| t.len() < 64) {
        if std::time::Instant::now() > deadline || child.try_wait().expect("wait").is_some() {
            let _ = child.kill();
            let out = child.wait_with_output().expect("output");
            panic!("no token file: {}", String::from_utf8_lossy(&out.stderr));
        }
        std::thread::sleep(std::time::Duration::from_millis(20));
    }
    // Read the banner up to the control line instead of sleeping a fixed time:
    // on a loaded runner the line could land after a 200 ms wait had expired.
    // EOF (the gateway died) ends the loop too, and the assert below reports it.
    // Read on a thread and wait with a deadline, so a gateway that never prints
    // the line fails this test instead of hanging it.
    let stdout = child.stdout.take().expect("stdout");
    let (tx, rx) = std::sync::mpsc::channel();
    std::thread::spawn(move || {
        use std::io::BufRead;
        let mut seen = String::new();
        for line in std::io::BufReader::new(stdout).lines() {
            let Ok(line) = line else { break };
            seen.push_str(&line);
            seen.push('\n');
            if line.contains("control") {
                break;
            }
        }
        let _ = tx.send(seen);
    });
    let banner = rx
        .recv_timeout(std::time::Duration::from_secs(10))
        .unwrap_or_default();
    let _ = child.kill();
    let out = child.wait_with_output().expect("output");
    let text = banner + &String::from_utf8_lossy(&out.stderr);

    let token = std::fs::read_to_string(&token_file).expect("token");
    let mode = std::fs::metadata(&token_file)
        .expect("meta")
        .permissions()
        .mode();
    assert_eq!(mode & 0o777, 0o600, "the token file must be owner-only");
    assert!(
        text.contains("c.admin-token"),
        "the path is printed: {text}"
    );
    assert!(!text.contains(token.trim()), "the token itself was printed");
}
