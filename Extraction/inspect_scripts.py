import json
import re
from bisect import bisect_right
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GAME = ROOT / "Game"
ASSETS = GAME / "Queen's Wish Files"
TOKEN = re.compile(rb'//[^\r\n]*|/\*[\s\S]*?\*/|"(?:\\[^\r\n]|[^"\\])*"|[{};()]')
ASSIGNMENT = re.compile(rb'(\w+)\s*=\s*$')
CALL = re.compile(rb'([A-Za-z_]\w*)\s*$')


def script_strings():
    for path in sorted((ASSETS / "Scripts").rglob("*.txt")):
        data = path.read_bytes()
        clean = bytearray(data)
        line_ends = [m.end() for m in re.finditer(rb"\r\n|\r|\n", data)]
        file = path.relative_to(GAME).as_posix()
        boundary = 0
        calls = []
        for match in TOKEN.finditer(data):
            token = match.group()
            start, end = match.span()
            if token.startswith((b"//", b"/*")):
                clean[start:end] = re.sub(rb"[^\r\n]", b" ", token)
            elif token.startswith(b'"'):
                assignment = ASSIGNMENT.search(clean, boundary, start)
                if assignment:
                    key = assignment[1].decode("ascii")
                    context = "assign:" + ("NUMBER" if key.isdigit() else key)
                else:
                    context = f"call:{calls[-1]}" if calls else "UNKNOWN"
                yield dict(
                    file=file, offset=start + 1, length=end - start - 2,
                    line=bisect_right(line_ends, start) + 1,
                    source=token[1:-1].decode("cp1252"), encoding="cp1252",
                    context=context, kind="script",
                    statement=bytes(clean[boundary:start]).strip()[-240:].decode("cp1252"),
                )
                clean[start:end] = b"_" * len(token)
            elif token == b"(":
                function = CALL.search(clean, boundary, start)
                calls.append(function[1].decode("ascii") if function else "?")
            elif token == b")":
                if calls:
                    calls.pop()
            else:
                boundary = end
                calls.clear()


if __name__ == "__main__":
    groups = defaultdict(list)
    for row in script_strings():
        groups[row["context"]].append(row)
    for context, rows in sorted(groups.items(), key=lambda item: (-len(item[1]), item[0])):
        examples = [row["source"][:110] for row in rows if row["source"].strip("_ ")]
        print(context, len(rows), json.dumps(examples[:3], ensure_ascii=True))
