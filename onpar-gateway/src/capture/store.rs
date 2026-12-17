//! The capture log — redacted, then encrypted, then written. In that order.
//!
//! ## Threat model, stated plainly
//!
//! Encryption here protects **data at rest**: a stolen laptop, a copied backup,
//! a directory synced somewhere it should not have been. That is a real and
//! common exposure for a file full of production prompts.
//!
//! It does **not** protect against an attacker who can read the running process
//! or the key file, because the key lives beside the data. onpar is a
//! local-first tool with no key server, so there is nowhere else to put it. The
//! honest summary: this raises the cost of a cold disk from *trivial* to
//! *needs the key file*, and does nothing against a warm host. Anyone who needs
//! more can write a 32-byte key their own KMS issues to the `--key` path before
//! first start; it is used as-is and never replaced.
//!
//! Claiming more than that would be worse than claiming nothing, because it
//! would let someone put this on a shared box and believe they were covered.
//!
//! ## Ordering
//!
//! Redaction runs **before** encryption, not instead of it. Encrypting raw
//! prompts would mean anyone who ever legitimately reads the log — an engineer
//! debugging a cluster, an exported eval set — sees the unredacted originals.
//! The plaintext inside the envelope is already redacted.
//!
//! A redaction failure drops the record. That is the whole contract, and it is
//! enforced here rather than left to callers.

use std::io::Write as _;
use std::path::{Path, PathBuf};

use chacha20poly1305::aead::{Aead, KeyInit, OsRng, rand_core::RngCore};
use chacha20poly1305::{Key, XChaCha20Poly1305, XNonce};
use serde::{Deserialize, Serialize};

use super::redact::{self, Report};

/// One tool call the model made, with its arguments already redacted.
///
/// Arguments are stored because in a multi-turn agent loop every step's
/// `messages` already carries the previous steps' `tool_calls` with full
/// arguments, so names-only protected only the final step and made argument
/// grading impossible. Arguments go through the same `redact::redact` pass
/// as the messages.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct ToolCall {
    /// The function name the model invoked.
    pub name: String,
    /// The arguments JSON string, exactly as the upstream sent it, redacted.
    ///
    /// Empty string when the call carried no arguments or was read from a
    /// legacy log that stored names only.
    #[serde(default)]
    pub arguments: String,
}

/// Deserialise either the current `{"name":…,"arguments":…}` shape or the
/// legacy bare-string shape `"refund"`, so existing logs remain readable.
impl<'de> Deserialize<'de> for ToolCall {
    fn deserialize<D: serde::Deserializer<'de>>(d: D) -> std::result::Result<Self, D::Error> {
        #[derive(Deserialize)]
        #[serde(untagged)]
        enum Helper {
            Legacy(String),
            Current {
                name: String,
                #[serde(default)]
                arguments: String,
            },
        }
        Ok(match Helper::deserialize(d)? {
            Helper::Legacy(name) => ToolCall {
                name,
                arguments: String::new(),
            },
            Helper::Current { name, arguments } => ToolCall { name, arguments },
        })
    }
}

/// One captured exchange, already redacted.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct Capture {
    /// Correlates with the gateway's request record.
    pub request_id: String,
    /// Model the client asked for.
    pub model: String,
    /// Backend that served it.
    pub backend: String,
    /// Redacted request messages, as sent.
    pub messages: serde_json::Value,
    /// Redacted response text.
    pub response: String,
    /// Prompt tokens, when the upstream reported them.
    pub prompt_tokens: Option<u64>,
    /// Completion tokens, when the upstream reported them.
    pub completion_tokens: Option<u64>,
    /// Wall-clock duration.
    pub duration_ms: u64,
    /// Tool schemas the request offered, as sent. Redacted like the messages.
    ///
    /// The distiller clusters on the *names* offered, because "summarise" and
    /// "summarise, and it may call `refund()`" are different workloads that a
    /// candidate can pass one of and fail the other. Without this every
    /// tool-using workload clustered as toolless, and nothing said so.
    #[serde(default)]
    pub tools: serde_json::Value,
    /// The tools the response called, with arguments redacted.
    ///
    /// Previously stored names only; arguments are now recorded because in a
    /// multi-turn agent loop every step's `messages` already carries the
    /// previous steps' `tool_calls` with full arguments, redacted by
    /// `redact_json`. Names-only protected only the final step and made
    /// argument grading impossible.
    #[serde(default)]
    pub tool_calls: Vec<ToolCall>,
    /// The output format the request demanded, when it demanded one.
    #[serde(default)]
    pub response_format: Option<String>,
    /// What redaction removed. Non-empty is the normal case for real traffic.
    pub redacted: Report,
}

/// Why a capture was not stored.
#[derive(Debug, thiserror::Error)]
#[non_exhaustive]
pub enum StoreError {
    /// Redaction could not complete, so nothing was written.
    #[error("capture dropped: {0}")]
    RedactionRefused(#[from] redact::Refused),

    /// Encryption or decryption failed.
    #[error("{op} failed — the log may be truncated or the key wrong")]
    Crypto {
        /// Which direction failed.
        op: &'static str,
    },

    /// A key file exists but is not a key this store can use.
    ///
    /// Refused rather than replaced: overwriting it would destroy key material
    /// the operator chose and orphan every record already encrypted under it.
    #[error(
        "the key file {path} is {len} bytes; expected exactly 32 raw bytes \
         (not base64 or hex). Fix or move it — it is never overwritten."
    )]
    BadKey {
        /// The offending key file.
        path: PathBuf,
        /// Its actual length.
        len: usize,
    },

    /// Filesystem failure, with the path that caused it.
    #[error("{op} failed for {path}")]
    Io {
        /// What was attempted.
        op: &'static str,
        /// Path involved.
        path: PathBuf,
        /// Underlying cause.
        #[source]
        source: std::io::Error,
    },
}

impl StoreError {
    fn io(op: &'static str, path: impl Into<PathBuf>, source: std::io::Error) -> Self {
        Self::Io {
            op,
            path: path.into(),
            source,
        }
    }
}

type Result<T> = std::result::Result<T, StoreError>;

/// Length-prefixed record framing: 4-byte length, 24-byte nonce, then ciphertext.
const LEN_BYTES: usize = 4;
const NONCE_BYTES: usize = 24;

/// An append-only, encrypted capture log.
pub struct CaptureStore {
    path: PathBuf,
    cipher: XChaCha20Poly1305,
    /// Held across the whole of one record's write.
    ///
    /// `O_APPEND` makes a single `write` atomic, but a record is a length, a
    /// nonce and a ciphertext — three writes, which concurrent requests
    /// interleave into a log that decrypts as garbage. The frame is assembled in
    /// memory and written once, under this lock.
    ///
    /// The lock is process-wide, which is the right scope: one gateway owns its
    /// log. Two processes pointed at the same file would still corrupt it, and
    /// that would need `flock`.
    writer: parking_lot::Mutex<Option<std::fs::File>>,
}

impl CaptureStore {
    /// Open a log at `path`, using `key`.
    ///
    /// Touches nothing. The directory and the file are created on first
    /// [`append`](Self::append), so opening a store to *read* it — which is what
    /// the control plane does — has no side effect on the filesystem.
    ///
    /// # Errors
    /// None today; fallible so a future keyring or header check does not become a
    /// breaking change at every call site.
    pub fn open(path: impl Into<PathBuf>, key: &[u8; 32]) -> Result<Self> {
        Ok(Self {
            path: path.into(),
            cipher: XChaCha20Poly1305::new(Key::from_slice(key)),
            writer: parking_lot::Mutex::new(None),
        })
    }

    /// Load a key from `path`, generating one only if the file does not exist.
    ///
    /// The file is created with owner-only permissions, atomically: it never
    /// exists with looser ones, even briefly. That is the entire access control
    /// — see the module's threat model.
    ///
    /// An existing file of any length other than 32 is refused, never replaced:
    /// a KMS-issued key in base64, or a truncated file, is key material someone
    /// chose and records may already be encrypted under it.
    ///
    /// # Errors
    /// [`StoreError::BadKey`] for a file that is not 32 raw bytes;
    /// [`StoreError::Io`] on any other filesystem failure, including a read
    /// error on a file that exists.
    pub fn load_or_create_key(path: &Path) -> Result<[u8; 32]> {
        let _span = tracing::info_span!("capture_key", path = %path.display()).entered();
        match std::fs::read(path) {
            Ok(existing) => {
                return <[u8; 32]>::try_from(existing.as_slice()).map_err(|_| StoreError::BadKey {
                    path: path.to_path_buf(),
                    len: existing.len(),
                });
            }
            Err(e) if e.kind() == std::io::ErrorKind::NotFound => {}
            Err(e) => return Err(StoreError::io("read key", path, e)),
        }

        let mut key = [0u8; 32];
        OsRng.fill_bytes(&mut key);
        if let Some(parent) = path.parent()
            && !parent.as_os_str().is_empty()
        {
            std::fs::create_dir_all(parent)
                .map_err(|e| StoreError::io("create key dir", parent, e))?;
        }
        create_private(path, &key).map_err(|e| StoreError::io("write key", path, e))?;
        tracing::info!(path = %path.display(), "generated a capture key");
        Ok(key)
    }

    /// Open the log for appending, if it is not already open.
    ///
    /// Split out of `append` so `ready` can perform exactly the same open. A
    /// readiness check that opened the file *differently* would be a check of
    /// something other than the thing it is checking.
    fn open_writer(&self, guard: &mut Option<std::fs::File>) -> Result<()> {
        if guard.is_some() {
            return Ok(());
        }
        if let Some(parent) = self.path.parent()
            && !parent.as_os_str().is_empty()
        {
            std::fs::create_dir_all(parent)
                .map_err(|e| StoreError::io("create capture dir", parent, e))?;
        }
        let f = std::fs::OpenOptions::new()
            .create(true)
            .append(true)
            .open(&self.path)
            .map_err(|e| StoreError::io("open capture log", &self.path, e))?;
        restrict(&self.path)?;
        *guard = Some(f);
        Ok(())
    }

    /// Open the log now, so a caller can fail before serving rather than after.
    ///
    /// `open` builds a cipher and touches no filesystem, and `append` opens
    /// lazily — from a spawned task whose errors are logged and dropped, because
    /// a slow disk must never become a slow response. Those two facts together
    /// mean an unwritable log path produces a gateway that starts, serves, and
    /// records nothing, which looks identical to one that is working.
    ///
    /// Anything that promises to fail closed on capture has to call this.
    ///
    /// # Errors
    /// [`StoreError::Io`] when the log cannot be created or opened for append —
    /// the same error `append` would have hit later, from a place where it can
    /// still stop the process.
    pub fn ready(&self) -> Result<()> {
        let mut guard = self.writer.lock();
        self.open_writer(&mut guard)
    }

    /// Redact, encrypt, and append.
    ///
    /// Redaction happens here rather than in the caller so it cannot be skipped:
    /// there is no path into this log that bypasses it.
    ///
    /// # Errors
    /// [`StoreError::RedactionRefused`] drops the record without writing;
    /// [`StoreError::Crypto`] or [`StoreError::Io`] on failure to persist.
    pub fn append(&self, mut c: Capture) -> Result<Report> {
        let (messages, mut report) = redact_json(&c.messages)?;
        // Client-supplied identifiers are text like any other: an `x-request-id`
        // of `ticket-<email>` or a model alias carrying a customer name reaches
        // disk unless it goes through the same pass.
        for field in [&mut c.request_id, &mut c.model] {
            let (clean, r) = redact::redact(field)?;
            merge(&mut report, r);
            *field = clean;
        }
        let (response, response_report) = redact::redact(&c.response)?;
        // Tool schemas are developer-authored, but they carry descriptions and
        // enum values that get pasted from real data often enough. Redacting
        // them costs a walk over a small object and removes the question.
        let (tools, tools_report) = redact_json(&c.tools)?;
        for r in [response_report, tools_report] {
            for (k, v) in r.counts {
                *report.counts.entry(k).or_insert(0) += v;
            }
        }
        // Redact arguments in every tool call (fail closed: `?` propagates
        // RedactionRefused so no partial record is ever written).
        for call in &mut c.tool_calls {
            let (args, args_report) = redact::redact(&call.arguments)?;
            merge(&mut report, args_report);
            call.arguments = args;
            let (name, name_report) = redact::redact(&call.name)?;
            merge(&mut report, name_report);
            call.name = name;
        }
        c.messages = messages;
        c.response = response;
        c.tools = tools;
        c.redacted = report.clone();

        let plaintext =
            serde_json::to_vec(&c).map_err(|_| StoreError::Crypto { op: "serialise" })?;

        let mut nonce_bytes = [0u8; NONCE_BYTES];
        OsRng.fill_bytes(&mut nonce_bytes);
        let nonce = XNonce::from_slice(&nonce_bytes);
        let ct = self
            .cipher
            .encrypt(nonce, plaintext.as_ref())
            .map_err(|_| StoreError::Crypto { op: "encrypt" })?;

        // One buffer, one write. See the note on `writer`.
        let len = u32::try_from(ct.len()).map_err(|_| StoreError::Crypto { op: "frame" })?;
        let mut frame = Vec::with_capacity(LEN_BYTES + NONCE_BYTES + ct.len());
        frame.extend_from_slice(&len.to_le_bytes());
        frame.extend_from_slice(&nonce_bytes);
        frame.extend_from_slice(&ct);

        let mut guard = self.writer.lock();
        self.open_writer(&mut guard)?;
        let Some(f) = guard.as_mut() else {
            return Err(StoreError::Crypto { op: "open" });
        };
        f.write_all(&frame)
            .and_then(|()| f.flush())
            .map_err(|e| StoreError::io("append capture", &self.path, e))?;

        Ok(report)
    }

    /// Read every record back.
    ///
    /// A truncated final record — a crash mid-append — is skipped rather than
    /// failing the whole read. Losing the last capture is acceptable; losing the
    /// corpus because of it is not.
    ///
    /// # Errors
    /// [`StoreError::Io`] if the log cannot be read, [`StoreError::Crypto`] if a
    /// complete record fails to decrypt (wrong key, or tampering).
    pub fn read_all(&self) -> Result<Vec<Capture>> {
        let raw = match std::fs::read(&self.path) {
            Ok(b) => b,
            Err(e) if e.kind() == std::io::ErrorKind::NotFound => return Ok(Vec::new()),
            Err(e) => return Err(StoreError::io("read capture log", &self.path, e)),
        };

        let mut out = Vec::new();
        let mut i = 0usize;
        loop {
            let header_end = i.saturating_add(LEN_BYTES);
            let start = header_end.saturating_add(NONCE_BYTES);
            let (Some(len_bytes), Some(nonce_bytes)) =
                (raw.get(i..header_end), raw.get(header_end..start))
            else {
                break;
            };
            let mut le = [0u8; LEN_BYTES];
            le.copy_from_slice(len_bytes);
            let len = u32::from_le_bytes(le) as usize;
            let end = start.saturating_add(len);
            let Some(ct) = raw.get(start..end) else {
                tracing::warn!("capture log ends mid-record; skipping the partial tail");
                break;
            };
            let pt = self
                .cipher
                .decrypt(XNonce::from_slice(nonce_bytes), ct)
                .map_err(|_| StoreError::Crypto { op: "decrypt" })?;
            if let Ok(c) = serde_json::from_slice::<Capture>(&pt) {
                out.push(c);
            }
            i = end;
        }
        Ok(out)
    }

    /// Number of records currently stored.
    ///
    /// # Errors
    /// As [`CaptureStore::read_all`].
    pub fn len(&self) -> Result<usize> {
        Ok(self.read_all()?.len())
    }

    /// Whether the log holds nothing.
    ///
    /// # Errors
    /// As [`CaptureStore::read_all`].
    pub fn is_empty(&self) -> Result<bool> {
        Ok(self.len()? == 0)
    }
}

/// Tool calls in a complete, non-streamed response body.
///
/// Empty when it called none, which is the common case and the one the
/// distiller reads as "tools offered, unused". Arguments are the raw JSON
/// string as the upstream sent them; if the upstream sent an object,
/// it is serialised to a string.
#[must_use]
pub fn body_tool_calls(body: &[u8]) -> Vec<ToolCall> {
    let Ok(v) = serde_json::from_slice::<serde_json::Value>(body) else {
        return Vec::new();
    };
    let calls = v
        .get("choices")
        .and_then(|c| c.get(0))
        .and_then(|c| c.get("message"))
        .and_then(|m| m.get("tool_calls"))
        .and_then(serde_json::Value::as_array);
    calls
        .map(|a| {
            a.iter()
                .filter_map(|c| {
                    let name = tool_call_name(c)?.to_owned();
                    let arguments = c
                        .get("function")
                        .and_then(|f| f.get("arguments"))
                        .map(|a| match a {
                            serde_json::Value::String(s) => s.clone(),
                            other => other.to_string(),
                        })
                        .unwrap_or_default();
                    Some(ToolCall { name, arguments })
                })
                .collect()
        })
        .unwrap_or_default()
}

/// One tool-call fragment from a streamed event.
///
/// Returns `(index, name, arguments_fragment)`. The first fragment for a call
/// carries the name; subsequent ones carry slices of the JSON arguments. The
/// caller accumulates fragments by `index` into the final `Vec<ToolCall>`.
/// `index` defaults to 0 when absent. Returns `None` when the event carries
/// no tool-call fragment at all.
#[must_use]
pub fn delta_tool_call(event: &crate::sse::Event) -> Option<(usize, Option<String>, String)> {
    let crate::sse::Event::Data(payload) = event else {
        return None;
    };
    let v: serde_json::Value = serde_json::from_str(payload).ok()?;
    let calls = v
        .get("choices")?
        .get(0)?
        .get("delta")?
        .get("tool_calls")?
        .as_array()?;
    let call = calls.first()?;
    let func = call.get("function")?;
    let index = call
        .get("index")
        .and_then(|i| i.as_u64())
        .and_then(|i| usize::try_from(i).ok())
        .unwrap_or(0);
    let name = func
        .get("name")
        .and_then(|n| n.as_str())
        .filter(|s| !s.is_empty())
        .map(ToOwned::to_owned);
    let arguments = func
        .get("arguments")
        .and_then(|a| a.as_str())
        .unwrap_or("")
        .to_owned();
    Some((index, name, arguments))
}

/// The name inside one tool-call object, streamed or complete.
fn tool_call_name(call: &serde_json::Value) -> Option<&str> {
    call.get("function")?
        .get("name")?
        .as_str()
        .filter(|s| !s.is_empty())
}

/// Assistant text carried by one streamed event.
///
/// Returns `None` for anything that is not generated content — the `[DONE]`
/// sentinel, role-only preamble frames, tool-call deltas. Concatenating those
/// would put protocol noise into the eval set.
pub fn delta_text(event: &crate::sse::Event) -> Option<String> {
    let crate::sse::Event::Data(payload) = event else {
        return None;
    };
    let v: serde_json::Value = serde_json::from_str(payload).ok()?;
    let s = v
        .get("choices")?
        .get(0)?
        .get("delta")?
        .get("content")?
        .as_str()?;
    (!s.is_empty()).then(|| s.to_owned())
}

/// Assistant text in a complete, non-streamed response body.
///
/// An unparseable or error body yields an empty string rather than a guess: a
/// fabricated response would poison the eval set far more quietly than a blank.
pub fn body_text(body: &[u8]) -> String {
    serde_json::from_slice::<serde_json::Value>(body)
        .ok()
        .and_then(|v| {
            v.get("choices")?
                .get(0)?
                .get("message")?
                .get("content")?
                .as_str()
                .map(ToOwned::to_owned)
        })
        .unwrap_or_default()
}

/// Redact every string in a JSON value, in place, preserving structure.
fn redact_json(v: &serde_json::Value) -> Result<(serde_json::Value, Report)> {
    let mut report = Report::default();
    let out = walk(v, &mut report)?;
    Ok((out, report))
}

fn walk(v: &serde_json::Value, report: &mut Report) -> Result<serde_json::Value> {
    use serde_json::Value;
    Ok(match v {
        Value::String(s) => {
            let (clean, r) = redact::redact(s)?;
            for (k, n) in r.counts {
                *report.counts.entry(k).or_insert(0) += n;
            }
            Value::String(clean)
        }
        Value::Array(a) => Value::Array(
            a.iter()
                .map(|x| walk(x, report))
                .collect::<Result<Vec<_>>>()?,
        ),
        Value::Object(o) => {
            let mut m = serde_json::Map::new();
            for (k, val) in o {
                // Keys too: a metadata map keyed by email, or a tool schema
                // whose property names were pasted from real data. Two keys that
                // redact to the same placeholder collapse into one entry — a
                // lost value, never a leaked one.
                let (key, r) = redact::redact(k)?;
                merge(report, r);
                m.insert(key, walk(val, report)?);
            }
            Value::Object(m)
        }
        other => other.clone(),
    })
}

fn merge(into: &mut Report, from: Report) {
    for (k, n) in from.counts {
        *into.counts.entry(k).or_insert(0) += n;
    }
}

/// Create `path` with owner-only permissions and write `contents`.
///
/// `create_new` with the mode set at `open`, so the file never exists with
/// looser permissions — `write` then `chmod` leaves a window where it is
/// world-readable under a default umask. Fails if the file already exists, and
/// does not follow a symlink planted at `path`.
///
/// # Errors
/// Any filesystem error, including `AlreadyExists`.
pub fn create_private(path: &Path, contents: &[u8]) -> std::io::Result<()> {
    let mut opts = std::fs::OpenOptions::new();
    opts.write(true).create_new(true);
    #[cfg(unix)]
    {
        use std::os::unix::fs::OpenOptionsExt;
        opts.mode(0o600);
    }
    let mut f = opts.open(path)?;
    f.write_all(contents)?;
    f.sync_all()
}

/// Owner-only permissions. Best effort on platforms without POSIX modes.
fn restrict(path: &Path) -> Result<()> {
    #[cfg(unix)]
    {
        use std::os::unix::fs::PermissionsExt;
        let perms = std::fs::Permissions::from_mode(0o600);
        std::fs::set_permissions(path, perms)
            .map_err(|e| StoreError::io("restrict permissions", path, e))?;
    }
    #[cfg(not(unix))]
    let _ = path;
    Ok(())
}

#[cfg(test)]
#[allow(
    clippy::unwrap_used,
    clippy::expect_used,
    clippy::panic,
    clippy::indexing_slicing
)]
mod tests {
    use super::*;
    use crate::capture::redact::Kind;
    use serde_json::json;

    fn key() -> [u8; 32] {
        [7u8; 32]
    }

    fn capture(msg: &str, resp: &str) -> Capture {
        Capture {
            request_id: "r1".into(),
            model: "gpt-5".into(),
            backend: "incumbent".into(),
            messages: json!([{"role": "user", "content": msg}]),
            response: resp.into(),
            prompt_tokens: Some(10),
            completion_tokens: Some(20),
            duration_ms: 42,
            tools: serde_json::Value::Null,
            tool_calls: Vec::new(),
            response_format: None,
            redacted: Report::default(),
        }
    }

    #[test]
    fn a_record_written_before_the_shape_fields_existed_still_reads() {
        // Customers have logs on disk from before `tools`, `tool_calls` and
        // `response_format` existed. Adding a field to a serialised type is a
        // format change, and the failure mode is a decrypt that "fails" — which
        // this crate reports as a wrong key, sending the reader looking in
        // entirely the wrong place.
        let legacy = r#"{"request_id":"r1","model":"gpt-5","backend":"incumbent",
            "messages":[{"role":"user","content":"hi"}],"response":"yo",
            "prompt_tokens":10,"completion_tokens":20,"duration_ms":42,
            "redacted":{"counts":{}}}"#;
        let c: Capture = serde_json::from_str(legacy).expect("legacy record must still parse");
        assert_eq!(c.request_id, "r1");
        assert!(c.tools.is_null() && c.tool_calls.is_empty() && c.response_format.is_none());
    }

    #[test]
    fn a_capture_round_trips() {
        let d = tempfile::tempdir().unwrap();
        let s = CaptureStore::open(d.path().join("log"), &key()).unwrap();
        s.append(capture("hello", "world")).unwrap();
        let back = s.read_all().unwrap();
        assert_eq!(back.len(), 1);
        assert_eq!(back[0].response, "world");
        assert_eq!(back[0].duration_ms, 42);
    }

    #[test]
    fn nothing_reaches_disk_unredacted() {
        // The contract. Read the raw file and assert the secret is not in it.
        let d = tempfile::tempdir().unwrap();
        let path = d.path().join("log");
        let s = CaptureStore::open(&path, &key()).unwrap();
        s.append(capture(
            "email ada@example.com about card 4539578763621486",
            "reply to ada@example.com",
        ))
        .unwrap();

        let raw = std::fs::read(&path).unwrap();
        let as_text = String::from_utf8_lossy(&raw);
        assert!(!as_text.contains("ada@example.com"));
        assert!(!as_text.contains("4539578763621486"));

        let back = s.read_all().unwrap();
        assert!(back[0].response.contains("<EMAIL>"));
        assert!(!back[0].redacted.is_empty(), "removals must be recorded");
    }

    #[test]
    fn redaction_reaches_nested_json_not_just_the_top_level() {
        let d = tempfile::tempdir().unwrap();
        let s = CaptureStore::open(d.path().join("log"), &key()).unwrap();
        let mut c = capture("hi", "ok");
        c.messages = json!({
            "messages": [{"role": "user", "content": {"deep": ["mail ada@example.com"]}}]
        });
        s.append(c).unwrap();
        let back = s.read_all().unwrap();
        let text = back[0].messages.to_string();
        assert!(!text.contains("ada@example.com"), "{text}");
        assert!(text.contains("<EMAIL>"));
    }

    #[test]
    fn json_structure_survives_redaction() {
        // Clustering keys on shape; flattening or dropping keys would corrupt it.
        let d = tempfile::tempdir().unwrap();
        let s = CaptureStore::open(d.path().join("log"), &key()).unwrap();
        let mut c = capture("hi", "ok");
        c.messages = json!([{"role": "system", "content": "be brief"},
                            {"role": "user", "content": "mail a@b.com"}]);
        s.append(c).unwrap();
        let m = &s.read_all().unwrap()[0].messages;
        assert_eq!(m.as_array().unwrap().len(), 2);
        assert_eq!(m[0]["role"], "system");
        assert_eq!(m[1]["content"], "mail <EMAIL>");
    }

    #[test]
    fn an_unredactable_capture_is_dropped_not_stored() {
        // The fail-closed contract, enforced here rather than left to callers.
        let d = tempfile::tempdir().unwrap();
        let path = d.path().join("log");
        let s = CaptureStore::open(&path, &key()).unwrap();
        let huge = "a".repeat(redact::MAX_SCAN_BYTES + 1);
        let err = s.append(capture("hi", &huge)).unwrap_err();
        assert!(matches!(err, StoreError::RedactionRefused(_)));
        assert!(
            s.read_all().unwrap().is_empty(),
            "a refused capture must leave nothing behind"
        );
    }

    #[test]
    fn the_log_is_unreadable_with_the_wrong_key() {
        let d = tempfile::tempdir().unwrap();
        let path = d.path().join("log");
        CaptureStore::open(&path, &key())
            .unwrap()
            .append(capture("secret plan", "ok"))
            .unwrap();

        let wrong = CaptureStore::open(&path, &[9u8; 32]).unwrap();
        assert!(matches!(
            wrong.read_all(),
            Err(StoreError::Crypto { op: "decrypt" })
        ));
    }

    #[test]
    fn tampering_is_detected_rather_than_silently_accepted() {
        // AEAD: flipping a ciphertext byte must fail the tag, not decode garbage.
        let d = tempfile::tempdir().unwrap();
        let path = d.path().join("log");
        let s = CaptureStore::open(&path, &key()).unwrap();
        s.append(capture("hello", "world")).unwrap();

        let mut raw = std::fs::read(&path).unwrap();
        let last = raw.len() - 1;
        raw[last] ^= 0xff;
        std::fs::write(&path, raw).unwrap();

        assert!(matches!(s.read_all(), Err(StoreError::Crypto { .. })));
    }

    #[test]
    fn a_crash_mid_append_costs_one_record_not_the_corpus() {
        let d = tempfile::tempdir().unwrap();
        let path = d.path().join("log");
        let s = CaptureStore::open(&path, &key()).unwrap();
        s.append(capture("one", "1")).unwrap();
        s.append(capture("two", "2")).unwrap();

        // Simulate a partial write of a third record.
        let mut raw = std::fs::read(&path).unwrap();
        raw.extend_from_slice(&999u32.to_le_bytes());
        raw.extend_from_slice(&[0u8; NONCE_BYTES]);
        raw.extend_from_slice(b"truncated");
        std::fs::write(&path, raw).unwrap();

        let back = s.read_all().unwrap();
        assert_eq!(back.len(), 2, "the two complete records must survive");
    }

    #[test]
    fn many_appends_all_read_back_in_order() {
        let d = tempfile::tempdir().unwrap();
        let s = CaptureStore::open(d.path().join("log"), &key()).unwrap();
        for i in 0..50 {
            s.append(capture(&format!("q{i}"), &format!("a{i}")))
                .unwrap();
        }
        let back = s.read_all().unwrap();
        assert_eq!(back.len(), 50);
        assert_eq!(back[0].response, "a0");
        assert_eq!(back[49].response, "a49");
    }

    #[test]
    fn every_record_gets_its_own_nonce() {
        // Reusing a nonce with the same key breaks the cipher outright.
        let d = tempfile::tempdir().unwrap();
        let path = d.path().join("log");
        let s = CaptureStore::open(&path, &key()).unwrap();
        s.append(capture("same", "same")).unwrap();
        s.append(capture("same", "same")).unwrap();

        let raw = std::fs::read(&path).unwrap();
        let n1 = &raw[LEN_BYTES..LEN_BYTES + NONCE_BYTES];
        let mut le = [0u8; LEN_BYTES];
        le.copy_from_slice(&raw[..LEN_BYTES]);
        let second = LEN_BYTES + NONCE_BYTES + u32::from_le_bytes(le) as usize;
        let n2 = &raw[second + LEN_BYTES..second + LEN_BYTES + NONCE_BYTES];
        assert_ne!(n1, n2, "identical plaintexts must not share a nonce");
    }

    #[test]
    fn a_key_is_generated_once_and_reused() {
        let d = tempfile::tempdir().unwrap();
        let kp = d.path().join("keys").join("capture.key");
        let a = CaptureStore::load_or_create_key(&kp).unwrap();
        let b = CaptureStore::load_or_create_key(&kp).unwrap();
        assert_eq!(a, b, "a regenerated key would orphan the existing log");
        assert_ne!(a, [0u8; 32]);
    }

    #[test]
    fn a_key_file_that_is_not_32_raw_bytes_is_refused_and_left_alone() {
        // A KMS key in base64 is 44-45 bytes; a truncated file is anything. Both
        // used to be silently replaced, destroying the operator's key material
        // and orphaning every record encrypted under it.
        let d = tempfile::tempdir().unwrap();
        for bad in [
            &b"c2VjcmV0LWtleS1tYXRlcmlhbC1mcm9tLWEta21zLTEyMw==\n"[..],
            b"",
            &[1u8; 31],
            &[1u8; 33],
        ] {
            let kp = d.path().join("kms.key");
            std::fs::write(&kp, bad).unwrap();
            let e = CaptureStore::load_or_create_key(&kp).expect_err("must refuse");
            let msg = e.to_string();
            assert!(
                matches!(e, StoreError::BadKey { len, .. } if len == bad.len()),
                "{msg}"
            );
            assert!(
                msg.contains("kms.key") && msg.contains("32 raw bytes"),
                "{msg}"
            );
            assert_eq!(
                std::fs::read(&kp).unwrap(),
                bad,
                "the key file was modified"
            );
        }
    }

    #[test]
    fn an_unreadable_key_path_is_an_error_not_a_reason_to_generate() {
        // Only NotFound means "no key yet". A directory, a permission error, an
        // I/O fault — each is a key that may exist and must not be replaced.
        let d = tempfile::tempdir().unwrap();
        let e = CaptureStore::load_or_create_key(d.path()).expect_err("must refuse");
        assert!(matches!(e, StoreError::Io { op: "read key", .. }), "{e}");
    }

    #[test]
    fn identifiers_object_keys_and_tool_names_are_redacted() {
        // L1: everything that reaches disk goes through the redactor, not only
        // the string *values* of messages and tools.
        let d = tempfile::tempdir().unwrap();
        let s = CaptureStore::open(d.path().join("log"), &key()).unwrap();
        let e = "ada@example.com";
        let mut c = capture("hi", "ok");
        c.request_id = format!("ticket:{e}");
        c.model = format!("gpt-5 {e}");
        c.messages = json!([{"role": "user", "content": "hi", "metadata": {e: "x"}}]);
        c.tools = json!([{"function": {"name": "f", "parameters": {"properties": {e: {}}}}}]);
        c.tool_calls = vec![ToolCall {
            name: format!("notify:{e}"),
            arguments: "{}".into(),
        }];
        let report = s.append(c).unwrap();
        let back = &s.read_all().unwrap()[0];
        let all = serde_json::to_string(back).unwrap();
        assert!(!all.contains(e), "an email survived: {all}");
        assert_eq!(back.request_id, "ticket:<EMAIL>");
        assert_eq!(back.tool_calls[0].name, "notify:<EMAIL>");
        assert_eq!(report.counts[&Kind::Email], 5);
    }

    #[cfg(unix)]
    #[test]
    fn the_key_file_is_owner_only() {
        use std::os::unix::fs::PermissionsExt;
        let d = tempfile::tempdir().unwrap();
        let kp = d.path().join("capture.key");
        CaptureStore::load_or_create_key(&kp).unwrap();
        let mode = std::fs::metadata(&kp).unwrap().permissions().mode();
        assert_eq!(mode & 0o777, 0o600, "the key is the entire access control");
    }

    #[test]
    fn an_absent_log_reads_as_empty_rather_than_failing() {
        let d = tempfile::tempdir().unwrap();
        let s = CaptureStore::open(d.path().join("never-written"), &key()).unwrap();
        assert!(s.is_empty().unwrap());
    }

    #[test]
    fn opening_a_store_to_read_it_touches_nothing() {
        // The control plane opens a store only to read. A constructor that
        // mkdir'd would leave directories behind on every failed lookup — and
        // would fail outright on a path the reader cannot write to.
        let d = tempfile::tempdir().unwrap();
        let nested = d.path().join("a").join("b").join("log");
        let s = CaptureStore::open(&nested, &key()).unwrap();
        assert!(s.read_all().unwrap().is_empty());
        assert!(
            !d.path().join("a").exists(),
            "read must not create anything"
        );

        // Writing does create the path, because that is when it is needed.
        s.append(capture("hi", "ok")).unwrap();
        assert!(nested.exists());
    }

    // (a) Non-streamed body with two tool calls records both names and argument strings.
    #[test]
    fn body_tool_calls_records_names_and_argument_strings() {
        let body = serde_json::to_vec(&json!({
            "choices": [{"message": {"tool_calls": [
                {"function": {"name": "refund", "arguments": "{\"amount\":99}"}},
                {"function": {"name": "cancel", "arguments": "{\"id\":\"x\"}"}}
            ]}}]
        }))
        .unwrap();
        let calls = body_tool_calls(&body);
        assert_eq!(calls.len(), 2);
        assert_eq!(calls[0].name, "refund");
        assert_eq!(calls[0].arguments, "{\"amount\":99}");
        assert_eq!(calls[1].name, "cancel");
        assert_eq!(calls[1].arguments, "{\"id\":\"x\"}");
    }

    // (c) append redacts an email inside arguments and counts it.
    #[test]
    fn append_redacts_email_in_tool_call_arguments() {
        let d = tempfile::tempdir().unwrap();
        let s = CaptureStore::open(d.path().join("log"), &key()).unwrap();
        let mut c = capture("hi", "ok");
        c.tool_calls = vec![ToolCall {
            name: "send_email".into(),
            arguments: "{\"to\":\"ada@example.com\"}".into(),
        }];
        let report = s.append(c).unwrap();
        let back = s.read_all().unwrap();
        assert_eq!(back.len(), 1);
        assert!(
            !back[0].tool_calls[0].arguments.contains("ada@example.com"),
            "raw email must not survive redaction"
        );
        assert!(
            back[0].tool_calls[0].arguments.contains("<EMAIL>"),
            "placeholder must appear"
        );
        assert!(
            report.counts.values().any(|&n| n > 0),
            "report must record the removal"
        );
    }

    // (d) A record serialised with the legacy "tool_calls":["refund"] shape still deserialises.
    #[test]
    fn legacy_string_tool_calls_deserialise_with_empty_arguments() {
        let json = r#"{"request_id":"r1","model":"m","backend":"b",
            "messages":null,"response":"ok","prompt_tokens":null,
            "completion_tokens":null,"duration_ms":0,
            "tool_calls":["refund","cancel"],
            "redacted":{"counts":{}}}"#;
        let c: Capture = serde_json::from_str(json).unwrap();
        assert_eq!(c.tool_calls.len(), 2);
        assert_eq!(c.tool_calls[0].name, "refund");
        assert_eq!(c.tool_calls[0].arguments, "");
        assert_eq!(c.tool_calls[1].name, "cancel");
        assert_eq!(c.tool_calls[1].arguments, "");
    }
}
