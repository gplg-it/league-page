"""Schedule pages must be identified only when every week agrees (Codex review, PR #8).
Loads parse_matchups from page_capture/parse-yahoo-pages.py without running the script.
Run: python3 yahoo-archive/pipeline/tests/test_schedule_identity.py"""
import ast, os, re, tempfile, glob, unicodedata
SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "page_capture", "parse-yahoo-pages.py")
tree = ast.parse(open(SRC).read())
keep = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in ("lines", "strip_pua", "norm", "parse_schedule", "parse_matchups")]
ns = {"re": re, "os": os, "glob": glob, "unicodedata": unicodedata}
exec(compile(ast.Module(body=keep, type_ignores=[]), SRC, "exec"), ns)
tmp = tempfile.mkdtemp(); ns["PAGES_DIR"] = tmp
def run(year, pages):
    d = os.path.join(tmp, str(year)); os.makedirs(d)
    for i, rows in enumerate(pages):
        open(os.path.join(d, f"sched_{i}.txt"), "w").write("\n".join(f"{w}\t{o}\t{'Win' if a > b else 'Loss'}\t{a} - {b}" for w, o, a, b in rows))
    std = [{"team": t} for t in "ABCD"]
    return ns["parse_matchups"](year, std)
# Codex's case: one week, A-B and C-D both 100-90 -> ambiguous, nothing invented
g = run(2001, [[(1, "B", 100, 90)], [(1, "A", 90, 100)], [(1, "D", 100, 90)], [(1, "C", 90, 100)]])
assert not any({x["home"], x["away"]} in ({"B", "C"}, {"A", "D"}) for x in g), g
# Same coincidence in week 1, but week 2 disambiguates -> exactly the real games
g = run(2002, [[(1, "B", 100, 90), (2, "C", 80, 70)], [(1, "A", 90, 100), (2, "D", 60, 50)],
               [(1, "D", 100, 90), (2, "A", 70, 80)], [(1, "C", 90, 100), (2, "B", 50, 60)]])
pairs = sorted(tuple(sorted((x["home"], x["away"]))) + (x["week"],) for x in g)
assert pairs == [("A", "B", 1), ("C", "D", 1), ("A", "C", 2), ("B", "D", 2)] or sorted(pairs) == sorted([("A", "B", 1), ("C", "D", 1), ("A", "C", 2), ("B", "D", 2)]), pairs
print("schedule identity test passed")
