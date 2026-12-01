"""Make Edge UI stop the managed VPP unit and verify router state."""
import ast
import sys
from pathlib import Path

REPLACEMENT = '''def _stop_router():
    if fwutils.get_router_status()[0] == "stopped":
        return
    subprocess.run(
        ["fwagent", "cli", "-f", "./commands/stop-router.cli"],
        check=True, timeout=45,
    )
    # The package unit can keep VPP alive independently of the agent.
    subprocess.run(["systemctl", "stop", "vpp.service"], check=True, timeout=30)
    state, _ = fwutils.get_router_status()
    if state != "stopped":
        raise RuntimeError(f"vRouter did not stop (state: {state})")
'''


def patch(path):
    source = path.read_text(encoding="utf-8")
    nodes = [n for n in ast.parse(source).body if isinstance(n, ast.FunctionDef) and n.name == "_stop_router"]
    if len(nodes) != 1:
        raise ValueError("Expected exactly one _stop_router function")
    node = nodes[0]
    old = ast.get_source_segment(source, node) or ""
    if old == REPLACEMENT.rstrip():
        return
    if 'subprocess.Popen(' not in old or './commands/stop-router.cli' not in old:
        raise ValueError("Unexpected legacy stop handler")
    lines = source.splitlines(keepends=True)
    lines[node.lineno - 1:node.end_lineno] = [REPLACEMENT]
    updated = ''.join(lines)
    compile(updated, str(path), 'exec')
    path.write_text(updated, encoding='utf-8')


if __name__ == '__main__':
    patch(Path(sys.argv[1]))
