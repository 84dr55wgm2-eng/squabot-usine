"""19/12 (GEMINI-MCP-FIABLE-1912@1) : les tests du Worker MCP (idempotence, réponse sous 5 s) tournent avec la suite."""
import pathlib, shutil, subprocess, pytest


def test_worker_mcp():
    if not shutil.which("node"): pytest.skip("node absent")
    r = subprocess.run(["node", "tests/test_mcp.mjs"], cwd=pathlib.Path(__file__).parent.parent, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0 and "tous les tests passent" in r.stdout, r.stderr[-800:]
