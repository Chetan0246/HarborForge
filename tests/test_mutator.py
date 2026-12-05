from __future__ import annotations

from harborforge.mutator import _added_lines, _candidates_for, _mutate_source, _select


def test_added_line_extraction_and_ast_candidates() -> None:
    patch = """diff --git a/src/click/demo.py b/src/click/demo.py
--- a/src/click/demo.py
+++ b/src/click/demo.py
@@ -1,3 +1,5 @@
 def existing():
     return 1
+def added(value):
+    return value if isinstance(value, str) else None
"""
    added = _added_lines(patch)
    assert added == {"src/click/demo.py": {3, 4}}
    source = "def existing():\n    return 1\ndef added(value):\n    return value if isinstance(value, str) else None\n"
    candidates = _candidates_for("src/click/demo.py", source, added["src/click/demo.py"])
    selected = _select(candidates, 3)
    assert selected
    mutated = _mutate_source(source, selected[0])
    assert mutated != source
    compile(mutated, "demo.py", "exec")
