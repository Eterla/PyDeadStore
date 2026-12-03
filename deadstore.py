"""Backward liveness for local variables in structured Python functions."""

import argparse
import ast
import json
import tokenize
from collections import deque
from dataclasses import dataclass
from pathlib import Path


def reads(node):
    if node is None:
        return set()
    return {n.id for n in ast.walk(node)
            if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)}


@dataclass
class Node:
    use: set[str]
    define: set[str]
    successors: set[int]
    target: ast.Name | None = None


class Graph:
    def __init__(self):
        self.nodes = [Node(set(), set(), set())]  # exit

    def add(self, use, successors, target=None, report=True):
        definitions = {target.id} if target else set()
        self.nodes.append(Node(use, definitions, successors, target if report else None))
        return len(self.nodes) - 1

    def block(self, statements, after=0, loop=None):
        """Build backwards so the continuation of each statement is known."""
        head = after
        for stmt in reversed(statements):
            if isinstance(stmt, ast.If):
                yes = self.block(stmt.body, head, loop)
                no = self.block(stmt.orelse, head, loop)
                head = self.add(reads(stmt.test), {yes, no})
            elif isinstance(stmt, (ast.While, ast.For)):
                normal = self.block(stmt.orelse, head, loop)
                test = reads(stmt.test) if isinstance(stmt, ast.While) else set()
                check = self.add(test, {normal})
                body = self.block(stmt.body, check, (head, check))
                if isinstance(stmt, ast.For):
                    if not isinstance(stmt.target, ast.Name):
                        raise ValueError("complex for target")
                    body = self.add(set(), {body}, stmt.target, report=False)
                    head = self.add(reads(stmt.iter), {check})
                else:
                    head = check
                self.nodes[check].successors.add(body)
            elif isinstance(stmt, (ast.Break, ast.Continue)):
                head = loop[0 if isinstance(stmt, ast.Break) else 1]
            elif isinstance(stmt, (ast.Return, ast.Raise)):
                head = self.add(reads(stmt), {0})
            elif isinstance(stmt, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
                if isinstance(stmt, ast.Assign):
                    if len(stmt.targets) != 1:
                        raise ValueError("chained assignment")
                    target = stmt.targets[0]
                else:
                    target = stmt.target
                if not isinstance(target, ast.Name):
                    raise ValueError("complex assignment target")
                if stmt.value is None:
                    continue
                use = reads(stmt.value)
                if isinstance(stmt, ast.AugAssign):
                    use.add(target.id)
                head = self.add(use, {head}, target)
            elif isinstance(stmt, (ast.Expr, ast.Assert, ast.Pass)):
                head = self.add(reads(stmt), {head})
            else:
                raise ValueError(type(stmt).__name__)
        return head

    def solve(self, entry):
        pred = [set() for _ in self.nodes]
        reachable = set()
        todo = [entry]
        while todo:
            i = todo.pop()
            if i in reachable:
                continue
            reachable.add(i)
            for j in self.nodes[i].successors:
                pred[j].add(i)
                todo.append(j)

        live = [set() for _ in self.nodes]
        out = [set() for _ in self.nodes]
        queue = deque(sorted(reachable))
        pending = set(queue)
        while queue:
            i = queue.popleft()
            pending.remove(i)
            node = self.nodes[i]
            out[i] = set().union(*(live[j] for j in node.successors))
            incoming = node.use | (out[i] - node.define)
            if incoming != live[i]:
                live[i] = incoming
                for j in pred[i] - pending:
                    pending.add(j)
                    queue.append(j)
        for i in reachable:
            target = self.nodes[i].target
            if target and target.id != "_" and target.id not in out[i]:
                yield target


UNSUPPORTED = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda,
               ast.NamedExpr, ast.ListComp, ast.SetComp, ast.DictComp,
               ast.GeneratorExp, ast.Yield, ast.YieldFrom)


def analyze(source, filename="<string>"):
    tree = ast.parse(source, filename)
    compile(tree, filename, "exec")  # validate context, never execute
    findings, skipped = [], []
    for fn in ast.walk(tree):
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        try:
            for stmt in fn.body:
                for n in ast.walk(stmt):
                    if isinstance(n, UNSUPPORTED):
                        raise ValueError(type(n).__name__)
                    if (isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
                            and n.func.id in {"locals", "vars", "eval", "exec"}):
                        raise ValueError(n.func.id)
            graph = Graph()
            entry = graph.block(fn.body)
            for target in graph.solve(entry):
                findings.append(dict(file=filename, function=fn.name,
                                     line=target.lineno, variable=target.id))
        except ValueError as exc:
            skipped.append(dict(file=filename, function=fn.name, line=fn.lineno,
                                reason=str(exc)))
    return sorted(findings, key=lambda item: item["line"]), skipped


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    root = args.path
    ignored = {".git", ".venv", "venv", "build", "dist", "__pycache__"}
    paths = [root] if root.is_file() else sorted(
        p for p in root.rglob("*.py") if p.is_file()
        and ignored.isdisjoint(p.relative_to(root).parts))
    if not paths:
        parser.error("No Python files found")
    findings, skipped, errors = [], [], []
    for path in paths:
        try:
            with tokenize.open(path) as stream:
                hits, gaps = analyze(stream.read(), str(path))
            findings.extend(hits)
            skipped.extend(gaps)
        except (SyntaxError, OSError, UnicodeError, RecursionError) as exc:
            errors.append(f"{path}: {exc}")
    if args.json:
        print(json.dumps(dict(findings=findings, skipped=skipped, errors=errors),
                         ensure_ascii=False, indent=2))
    else:
        for hit in findings:
            print("{file}:{line} DS001 {function}: unused value of {variable}".format(**hit))
        for gap in skipped:
            print("{file}:{line} SKIP {function}: {reason}".format(**gap))
        for error in errors:
            print(error)
        print(f"{len(findings)} findings, {len(skipped)} skipped, {len(errors)} errors")
    return 2 if errors else int(bool(findings))


if __name__ == "__main__":
    raise SystemExit(main())
