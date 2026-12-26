# Homebrew formula.
#   brew tap dshakes/tap https://github.com/dshakes/onpar
#   brew install dshakes/tap/onpar
class Onpar < Formula
  include Language::Python::Virtualenv

  desc "Prove which open model can replace your closed one, then migrate safely"
  homepage "https://dshakes.github.io/onpar/"
  url "https://github.com/dshakes/onpar/archive/refs/tags/v1.10.1.tar.gz"
  # Filled in by the release workflow from the tarball GitHub actually published,
  # never from one built locally — the point of the checksum is that they match.
  sha256 "a6827bac67f523d580e1e4e55696e048c91430b8cce61bdfe66b4e2cef1407b8"
  license "Apache-2.0"
  head "https://github.com/dshakes/onpar.git", branch: "main"

  depends_on "python@3.13"

  def install
    virtualenv_install_with_resources
  end

  test do
    require "json"
    # --json is the contract other tools consume. If it stops being valid JSON,
    # or loses a key, the formula must fail rather than install something broken.
    parsed = JSON.parse(shell_output("#{bin}/onpar fit --json"))
    assert parsed.key?("hardware"), "fit --json must report hardware"
    assert parsed.key?("feasible"), "fit --json must report feasibility"
    assert parsed.key?("runtime"),  "fit --json must recommend a runtime"

    # An unknown model is a clean error, not a traceback. Exit 1, not 2: the
    # invocation is well-formed and the catalogue simply lacks that id (see the
    # exit-code convention in CLAUDE.md; tests/test_doctor.py pins it). This
    # asserted 2 and failed the first `brew test` ever run on the formula.
    assert_match(/error/, shell_output("#{bin}/onpar fit --explain nope 2>&1", 1))
  end
end
