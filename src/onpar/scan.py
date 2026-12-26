"""Find the places in a codebase that call a closed model.

Reads files on this machine and contacts nothing. A finding is a file, a line and the
name of the pattern that matched. The line itself is never returned, because the line
that sets up a client is also the line where people paste a key. For the same reason
files that usually hold secrets (`.env`, keys, credentials) are not opened.

ponytail: line patterns, not a parser per language. A call made through a wrapper of
your own, or a model name read from a config service, is missed; the report says so.
"""

from __future__ import annotations

import os
import re
from collections import Counter
from pathlib import Path
from typing import Any

SKIP_DIRS = frozenset(
    [
        ".git",
        ".hg",
        ".svn",
        ".venv",
        "venv",
        "env",
        "node_modules",
        "site-packages",
        "__pycache__",
        ".tox",
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
        ".next",
        ".nuxt",
        ".turbo",
        ".cache",
        "dist",
        "build",
        "target",
        "vendor",
        "coverage",
        "secrets",
        ".ssh",
        ".aws",
    ]
)
CODE = frozenset(
    [
        ".py",
        ".ipynb",
        ".js",
        ".jsx",
        ".mjs",
        ".cjs",
        ".ts",
        ".tsx",
        ".mts",
        ".cts",
        ".vue",
        ".svelte",
        ".go",
        ".java",
        ".kt",
        ".kts",
        ".scala",
        ".rb",
        ".php",
        ".cs",
        ".rs",
        ".swift",
        ".dart",
        ".ex",
        ".exs",
        ".sh",
        ".bash",
    ]
)
CONFIG = frozenset([".yaml", ".yml", ".toml", ".json", ".tf"])
MANIFESTS = frozenset(
    [
        "package.json",
        "requirements.txt",
        "pyproject.toml",
        "Pipfile",
        "go.mod",
        "pom.xml",
        "build.gradle",
        "build.gradle.kts",
        "Gemfile",
        "composer.json",
        "Cargo.toml",
    ]
)
#: Lists of resolved versions: thousands of lines that repeat what the manifest says.
LOCKS = frozenset(["package-lock.json", "pnpm-lock.yaml", "composer.lock"])
_SECRET = re.compile(r"(?i)^\.env|\.(pem|key|p12|pfx)$|^id_(rsa|ed25519)|credential|secret")

MAX_BYTES = 1_000_000

#: What has to change for each client library, once a model is served locally. The base
#: URL and variables are from each library's own source or documentation (2026-12-25).
SDKS: dict[str, dict[str, str]] = {
    "openai": {
        "name": "OpenAI SDK",
        "change": "Set base_url (baseURL in JavaScript) to the local address ending in /v1, and "
        "change the model name. OPENAI_BASE_URL does the first without a code change.",
    },
    "azure": {
        "name": "OpenAI SDK, Azure client",
        "change": "Replace AzureOpenAI with OpenAI, set base_url to the local address ending in "
        "/v1, drop api_version, and change the deployment name to the model name.",
    },
    "anthropic": {
        "name": "Anthropic SDK",
        "change": "vLLM, llama.cpp and Ollama also answer Anthropic's /v1/messages: set base_url "
        "(or ANTHROPIC_BASE_URL) to the local address without /v1. mlx-lm does not; there the "
        "call has to move to the OpenAI SDK.",
    },
    "gemini": {
        "name": "Google Gen AI SDK",
        "change": "No local engine onpar starts answers this API. Move the call to the OpenAI "
        "SDK: contents become messages, and config fields become arguments.",
    },
    "bedrock": {
        "name": "AWS SDK, Bedrock runtime",
        "change": "No local engine onpar starts answers this API. Move the call to the OpenAI "
        "SDK: converse messages become chat messages, and inferenceConfig becomes arguments.",
    },
    "cohere": {
        "name": "Cohere SDK",
        "change": "No local engine onpar starts answers this API. Move the call to the OpenAI SDK.",
    },
    "mistral": {
        "name": "Mistral SDK",
        "change": "Move the call to the OpenAI SDK; the messages keep their shape.",
    },
    "groq": {
        "name": "Groq SDK",
        "change": "Move the call to the OpenAI SDK; the messages keep their shape.",
    },
    "together": {
        "name": "Together SDK",
        "change": "Move the call to the OpenAI SDK; the messages keep their shape.",
    },
    "langchain": {
        "name": "LangChain",
        "change": "Use ChatOpenAI with base_url set to the local address ending in /v1, and "
        "change the model name.",
    },
    "ai-sdk": {
        "name": "Vercel AI SDK",
        "change": "Use createOpenAICompatible from @ai-sdk/openai-compatible with baseURL set to "
        "the local address ending in /v1, and change the model name.",
    },
    "litellm": {
        "name": "LiteLLM",
        "change": "Set the model to openai/<model name> and api_base to the local address ending "
        "in /v1.",
    },
}

#: (sdk, provider or "" when the file has to say, pattern). Imports, across languages.
_IMPORTS: tuple[tuple[str, str, str], ...] = (
    ("azure", "azure", r"\bAzureOpenAI(?:Client)?\b|\bAzure\.AI\.OpenAI\b"),
    (
        "openai",
        "openai",
        r"(?:from|import)\s+openai\b|(?:from\s+|require\(\s*|import\s+)['\"]openai['\"]"
        r"|github\.com/openai/openai-go|\bcom\.openai\.|\busing\s+OpenAI\b"
        r"|require\s+['\"]openai['\"]|\buse\s+async_openai\b|\bOpenAI\\Client\b",
    ),
    (
        "anthropic",
        "anthropic",
        r"(?:from|import)\s+anthropic\b|['\"]@anthropic-ai/(?:sdk|bedrock-sdk|vertex-sdk)['\"]"
        r"|github\.com/anthropics/anthropic-sdk-go|\bcom\.anthropic\."
        r"|require\s+['\"]anthropic['\"]|\busing\s+Anthropic\b",
    ),
    (
        "gemini",
        "gemini",
        r"from\s+google\s+import\s+genai\b|(?:import|from)\s+google\.(?:genai|generativeai)\b"
        r"|['\"]@google/(?:genai|generative-ai)['\"]|google\.golang\.org/genai"
        r"|\bcom\.google\.genai\.",
    ),
    ("gemini", "vertex", r"\bimport\s+vertexai\b|from\s+vertexai\b|['\"]@google-cloud/vertexai"),
    (
        "bedrock",
        "bedrock",
        r"['\"]bedrock-runtime['\"]|['\"]@aws-sdk/client-bedrock-runtime['\"]"
        r"|service/bedrockruntime\b|\.bedrockruntime\.",
    ),
    ("cohere", "cohere", r"(?:from|import)\s+cohere\b|['\"]cohere-ai['\"]"),
    ("mistral", "mistral", r"(?:from|import)\s+mistralai\b|['\"]@mistralai/mistralai['\"]"),
    ("groq", "groq", r"(?:from|import)\s+groq\b|['\"]groq-sdk['\"]"),
    ("together", "together", r"(?:from|import)\s+together\b|['\"]together-ai['\"]"),
    ("langchain", "openai", r"\blangchain_openai\b|['\"]@langchain/openai['\"]"),
    ("langchain", "anthropic", r"\blangchain_anthropic\b|['\"]@langchain/anthropic['\"]"),
    ("langchain", "gemini", r"\blangchain_google_genai\b|['\"]@langchain/google-genai['\"]"),
    ("langchain", "bedrock", r"\blangchain_aws\b|['\"]@langchain/aws['\"]"),
    ("ai-sdk", "openai", r"['\"]@ai-sdk/openai['\"]"),
    ("ai-sdk", "anthropic", r"['\"]@ai-sdk/anthropic['\"]"),
    ("ai-sdk", "gemini", r"['\"]@ai-sdk/google['\"]"),
    ("ai-sdk", "vertex", r"['\"]@ai-sdk/google-vertex['\"]"),
    ("ai-sdk", "bedrock", r"['\"]@ai-sdk/amazon-bedrock['\"]"),
    ("ai-sdk", "azure", r"['\"]@ai-sdk/azure['\"]"),
    ("litellm", "", r"(?:from|import)\s+litellm\b"),
)
IMPORTS = tuple((sdk, p, re.compile(rx)) for sdk, p, rx in _IMPORTS)

#: Where each provider answers. The first that matches a line wins.
HOSTS: tuple[tuple[str, re.Pattern[str]], ...] = tuple(
    (p, re.compile(rx))
    for p, rx in (
        ("azure", r"\.openai\.azure\.com|\.services\.ai\.azure\.com"),
        ("openai", r"\bapi\.openai\.com"),
        ("anthropic", r"\bapi\.anthropic\.com"),
        ("gemini", r"\bgenerativelanguage\.googleapis\.com"),
        ("vertex", r"\baiplatform\.googleapis\.com"),
        ("bedrock", r"\bbedrock-runtime\.[a-z0-9-]+\.amazonaws\.com"),
        ("mistral", r"\bapi\.mistral\.ai"),
        ("cohere", r"\bapi\.cohere\.(?:com|ai)"),
        ("xai", r"\bapi\.x\.ai"),
        ("deepseek", r"\bapi\.deepseek\.com"),
        ("groq", r"\bapi\.groq\.com"),
        ("together", r"\bapi\.together\.(?:ai|xyz)"),
        ("fireworks", r"\bapi\.fireworks\.ai"),
        ("openrouter", r"\bopenrouter\.ai/api"),
    )
)

#: Calls. `needs` is a provider the same file has to show, for shapes other libraries share.
CALLS: tuple[tuple[str, str, bool, re.Pattern[str]], ...] = tuple(
    (label, p, needs, re.compile(rx))
    for label, p, needs, rx in (
        (
            "chat.completions",
            "openai",
            False,
            r"\.chat\.completions\.(?:create|parse|stream)\b|\.Chat\.Completions\.New",
        ),
        ("responses", "openai", True, r"\.responses\.(?:create|parse|stream)\b|\.Responses\.New"),
        ("embeddings", "openai", True, r"\.embeddings\.create\b|\.Embeddings\.New"),
        ("messages", "anthropic", True, r"\.messages\.(?:create|stream|parse)\b|\.Messages\.New"),
        ("generate_content", "gemini", True, r"\.generate_?[cC]ontent(?:_?[sS]tream)?\b"),
        ("converse", "bedrock", True, r"\.converse(?:_stream)?\(|\bConverse(?:Stream)?Command\b"),
        (
            "invoke_model",
            "bedrock",
            True,
            r"\.invoke_model(?:_with_response_stream)?\(|\bInvokeModel(?:WithResponseStream)?Command\b",
        ),
        ("chat", "cohere", True, r"\.(?:v2\.)?chat(?:_stream)?\("),
        ("completion", "", True, r"\blitellm\.a?completion\("),
    )
)

#: Model names, bounded so a match can only be a name.
MODELS: tuple[tuple[str, re.Pattern[str]], ...] = tuple(
    (p, re.compile(rf"(?<![\w-])({rx})(?![\w-])"))
    for p, rx in (
        ("bedrock", r"(?:(?:us|eu|apac|global)\.)?anthropic\.claude-[a-z0-9.:-]{1,48}"),
        ("openai", r"gpt-[0-9][a-z0-9.-]{0,30}|o[1-4](?:-(?:mini|pro|preview))?(?=['\"])"),
        ("anthropic", r"claude-(?:opus|sonnet|haiku|fable|mythos|instant|[0-9])[a-z0-9.-]{0,40}"),
        ("gemini", r"gemini-[0-9][a-z0-9.-]{0,40}"),
        ("mistral", r"(?:mistral|ministral|codestral|magistral)-[a-z0-9.-]{1,30}"),
        ("cohere", r"command-[ar][a-z0-9.+-]{0,30}"),
        ("xai", r"grok-[0-9][a-z0-9.-]{0,30}"),
        ("deepseek", r"deepseek-(?:chat|reasoner|flash|pro)"),
    )
)

DEPENDENCIES: tuple[tuple[str, re.Pattern[str]], ...] = tuple(
    (p, re.compile(rf"(?:^|[\s\"'/])({rx})(?=$|[\s\"'=<>~!\[;,@])"))
    for p, rx in (
        ("openai", r"openai|openai-go(?:/v\d+)?|async-openai|langchain-openai|@ai-sdk/openai"),
        ("anthropic", r"anthropic|@anthropic-ai/sdk|anthropic-sdk-go|langchain-anthropic"),
        ("gemini", r"google-genai|google-generativeai|@google/genai|@google/generative-ai"),
        ("bedrock", r"@aws-sdk/client-bedrock-runtime|langchain-aws"),
        ("cohere", r"cohere|cohere-ai"),
        ("mistral", r"mistralai|@mistralai/mistralai"),
        ("groq", r"groq|groq-sdk"),
        ("together", r"together|together-ai"),
    )
)

LOCAL = re.compile(r"https?://(?:localhost|127\.0\.0\.1|\[::1\])(?::\d+)?/v1\b")

#: What the calls in a file rely on, so the eval set can be made to cover it.
USES: tuple[tuple[str, re.Pattern[str]], ...] = tuple(
    (name, re.compile(rx))
    for name, rx in (
        ("streaming", r"\bstream['\"]?\s*[=:]\s*[Tt]rue|\.stream\(|_stream\(|\bStreamCommand\b"),
        ("tools", r"\btools['\"]?\s*[=:]|\btool_choice\b|\btoolConfig\b|\bfunctionDeclarations\b"),
        ("images", r"\bimage_url\b|\binput_image\b|\binlineData\b|\binline_data\b"),
        (
            "structured output",
            r"\bresponse_format\b|\boutput_config\b|\bresponse_?(?:json_?)?[sS]chema\b",
        ),
    )
)


def _line(n: int, line: str, manifest: bool) -> list[dict[str, Any]]:
    """What one line shows. Only fixed names and model names are ever returned."""
    out: list[dict[str, Any]] = []

    def add(kind: str, provider: str, match: str, sdk: str = "") -> None:
        out.append({"line": n, "kind": kind, "provider": provider, "match": match, "sdk": sdk})

    if manifest:
        for p, rx in DEPENDENCIES:
            if m := rx.search(line):
                add("dependency", p, m[1])
        return out
    for sdk, p, rx in IMPORTS:
        if rx.search(line):
            add("client", p, SDKS[sdk]["name"], sdk)
    for p, rx in HOSTS:
        if m := rx.search(line):
            add("address", p, m[0].lstrip("."))
            break
    if LOCAL.search(line):
        add("address", "local", "a local address")
    for label, p, needs, rx in CALLS:
        if rx.search(line):
            add("call", p, label)
            out[-1]["needs"] = needs
    rest = line
    for p, rx in MODELS:
        for m in rx.finditer(rest):
            add("model", p, m[1])
        rest = rx.sub(" ", rest)  # a Bedrock id also contains Anthropic's name for it
    return out


def _file(text: str, manifest: bool, config: bool) -> tuple[list[dict[str, Any]], list[str]]:
    """The findings in one file, each with the provider the whole file points to."""
    found: list[dict[str, Any]] = []
    for n, line in enumerate(text.splitlines(), 1):
        found += _line(n, line[:2000], manifest)
    if manifest:
        return found, []
    if config:
        # A config file is evidence only where it names an address or a model.
        found = [f for f in found if f["kind"] in ("address", "model")]
    hosts = {f["provider"] for f in found if f["kind"] == "address"} - {"openai"}
    clients = {f["provider"] for f in found if f["kind"] == "client"} - {""}
    named = {f["provider"] for f in found if f["kind"] == "model"}
    seen = clients | hosts | named
    out = []
    for f in found:
        needs = f.pop("needs", False)
        if f["kind"] == "call":
            if f["provider"] == "openai" and "azure" in clients:
                f["provider"] = "azure"
            elif f["provider"] == "gemini" and "vertex" in clients:
                f["provider"] = "vertex"
            elif f["provider"] and needs and f["provider"] not in seen:
                continue  # `messages.create` is also how one sends a text message
        if f["provider"] == "openai" and f["kind"] in ("client", "call") and len(hosts) == 1:
            f["provider"] = next(iter(hosts))  # the OpenAI SDK pointed at someone else
        f["provider"] = f["provider"] or (next(iter(named)) if len(named) == 1 else "unknown")
        out.append(f)
    calls = any(f["kind"] in ("client", "call") for f in out)
    return out, [name for name, rx in USES if calls and rx.search(text)]


def scan(path: str | Path) -> dict[str, Any]:
    """Every place under `path` that names a closed model, its provider or its client.

    Raises:
        ValueError: `path` does not exist.
    """
    root = Path(path)
    if not root.exists():
        raise ValueError(f"no such file or folder: {path}")
    findings: list[dict[str, Any]] = []
    uses: Counter[str] = Counter()
    read = secret = large = unreadable = 0
    walk = [(str(root.parent), [], [root.name])] if root.is_file() else os.walk(root, topdown=True)
    base = root.parent if root.is_file() else root
    for folder, dirs, names in walk:
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        for name in sorted(names):
            p = Path(folder) / name
            manifest = name in MANIFESTS
            if name in LOCKS or p.is_symlink():
                continue
            if _SECRET.search(name):
                secret += 1
                continue
            if not manifest and p.suffix not in CODE | CONFIG:
                continue
            try:
                if p.stat().st_size > MAX_BYTES:
                    large += 1
                    continue
                text = p.read_text(encoding="utf-8", errors="replace")
            except OSError:
                unreadable += 1
                continue
            read += 1
            found, used = _file(text, manifest, p.suffix in CONFIG)
            uses.update(used)
            rel = p.relative_to(base).as_posix()
            findings += [{"file": rel, **f} for f in found]
    by: dict[str, Counter[str]] = {}
    for f in findings:
        by.setdefault(f["provider"], Counter())[f["kind"]] += 1
    sdks = sorted({f["sdk"] for f in findings if f["sdk"]})
    return {
        "files_read": read,
        "not_opened": {"may hold secrets": secret, "over 1 MB": large, "unreadable": unreadable},
        "providers": {p: dict(sorted(c.items())) for p, c in sorted(by.items())},
        "uses": dict(sorted(uses.items())),
        "to_change": [{"sdk": SDKS[s]["name"], "change": SDKS[s]["change"]} for s in sdks],
        "findings": findings,
        "limits": (
            "Found by pattern, line by line. A call through your own wrapper, or a model name "
            "kept outside the code, is not found. No line of code is included, and nothing "
            "was sent anywhere."
        ),
    }


def demo() -> None:
    import tempfile

    with tempfile.TemporaryDirectory() as d:
        key = "sk-NOT-a-real-key"
        Path(d, "a.py").write_text(
            f'from openai import OpenAI\nc = OpenAI(api_key="{key}")\n'
            'c.chat.completions.create(model="gpt-6.2-sol", stream=True)\n',
            encoding="utf-8",
        )
        Path(d, "sms.py").write_text("twilio.messages.create(to=n)\n", encoding="utf-8")
        Path(d, ".env").write_text(f"OPENAI_API_KEY={key}\n", encoding="utf-8")
        Path(d, "bundle.js").write_text("x" * 1_500_000, encoding="utf-8")
        got = scan(d)
    assert got["not_opened"]["over 1 MB"] == 1
    assert got["providers"] == {"openai": {"call": 1, "client": 1, "model": 1}}, got
    assert got["uses"] == {"streaming": 1}
    assert got["not_opened"]["may hold secrets"] == 1
    assert key not in str(got)
    print("ok")


if __name__ == "__main__":
    demo()
