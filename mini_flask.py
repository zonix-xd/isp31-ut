import ast
import base64
import contextvars
import hashlib
import hmac
import html
import json
import keyword
import mimetypes
import os
import re
import secrets
import sqlite3
import threading
import urllib.parse
from http import cookies
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

_req_var = contextvars.ContextVar("mini_flask_request", default=None)
_sess_var = contextvars.ContextVar("mini_flask_session", default=None)
_g_var = contextvars.ContextVar("mini_flask_g", default=None)
_app_var = contextvars.ContextVar("mini_flask_app", default=None)


class _UndefinedType:
    def __bool__(self):
        return False

    def __str__(self):
        return ""

    def __len__(self):
        return 0

    def __iter__(self):
        return iter(())

    def __getattr__(self, _name):
        return self

    def __getitem__(self, _key):
        return self

    def get(self, _key, default=None):
        return default


_UNDEFINED = _UndefinedType()


class _ContextProxy:
    def __init__(self, getter):
        object.__setattr__(self, "_getter", getter)

    def _obj(self):
        obj = object.__getattribute__(self, "_getter")()
        if obj is None:
            raise RuntimeError("Working outside of request context.")
        return obj

    def __getattr__(self, name):
        return getattr(self._obj(), name)

    def __setattr__(self, name, value):
        return setattr(self._obj(), name, value)

    def __delattr__(self, name):
        return delattr(self._obj(), name)

    def __getitem__(self, key):
        return self._obj()[key]

    def __setitem__(self, key, value):
        self._obj()[key] = value

    def __delitem__(self, key):
        del self._obj()[key]

    def __contains__(self, key):
        return key in self._obj()

    def __iter__(self):
        return iter(self._obj())

    def __len__(self):
        return len(self._obj())

    def __bool__(self):
        return bool(self._obj())


request = _ContextProxy(_req_var.get)
session = _ContextProxy(_sess_var.get)
g = _ContextProxy(_g_var.get)


class MultiDict(dict):
    def __init__(self, items=None):
        super().__init__()
        self._lists = {}
        if items:
            for k, v in items:
                self.add(k, v)

    def add(self, key, value):
        self._lists.setdefault(key, []).append(value)
        if key not in self:
            super().__setitem__(key, value)

    def get(self, key, default=None, type=None):
        vals = self._lists.get(key)
        if not vals:
            return default
        raw = vals[0]
        if type is not None:
            try:
                return type(raw)
            except (ValueError, TypeError):
                return default
        return raw

    def getlist(self, key):
        return list(self._lists.get(key, []))


class _CombinedValues:
    def __init__(self, args, form):
        self.args = args
        self.form = form

    def get(self, key, default=None, type=None):
        if key in self.args:
            return self.args.get(key, default=default, type=type)
        if key in self.form:
            return self.form.get(key, default=default, type=type)
        return default

    def getlist(self, key):
        return self.args.getlist(key) + self.form.getlist(key)


class RequestObj:
    def __init__(self, method, path, args, form, headers, endpoint=None):
        self.method = method
        self.path = path
        self.args = args
        self.form = form
        self.values = _CombinedValues(args, form)
        self.headers = headers
        self.endpoint = endpoint
        self.referrer = headers.get("Referer") or headers.get("referer")


class SessionDict(dict):
    def __init__(self, initial=None):
        super().__init__(initial or {})
        self.modified = False

    def __setitem__(self, key, value):
        self.modified = True
        super().__setitem__(key, value)

    def __delitem__(self, key):
        self.modified = True
        super().__delitem__(key)

    def pop(self, key, *args):
        if key in self:
            self.modified = True
        return super().pop(key, *args)

    def clear(self):
        if self:
            self.modified = True
        super().clear()

    def setdefault(self, key, default=None):
        if key not in self:
            self.modified = True
        return super().setdefault(key, default)


class Namespace:
    def __init__(self):
        self._data = {}

    def __getattr__(self, name):
        try:
            return self._data[name]
        except KeyError as exc:
            raise AttributeError(name) from exc

    def __setattr__(self, name, value):
        if name == "_data":
            super().__setattr__(name, value)
        else:
            self._data[name] = value

    def __contains__(self, name):
        return name in self._data

    def get(self, name, default=None):
        return self._data.get(name, default)

    def pop(self, name, *args):
        return self._data.pop(name, *args)


class Response:
    def __init__(self, body="", status=200, headers=None, content_type="text/html; charset=utf-8"):
        if isinstance(body, bytes):
            self.body = body
        else:
            self.body = str(body).encode("utf-8")
        self.status = status
        self.headers = dict(headers or {})
        self.headers.setdefault("Content-Type", content_type)


def _ensure_response(result):
    if isinstance(result, Response):
        return result
    if isinstance(result, tuple):
        body = result[0]
        status = result[1] if len(result) > 1 else 200
        headers = result[2] if len(result) > 2 else None
        if isinstance(body, Response):
            body.status = status
            if headers:
                body.headers.update(headers)
            return body
        return Response(body, status=status, headers=headers)
    return Response(result, status=200)


def generate_password_hash(password, method="pbkdf2:sha256:260000"):
    alphabet = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
    salt = "".join(secrets.choice(alphabet) for _ in range(16))
    parts = method.split(":")
    algo = parts[1] if len(parts) > 1 else "sha256"
    iterations = int(parts[2]) if len(parts) > 2 else 260000
    digest = hashlib.pbkdf2_hmac(algo, password.encode("utf-8"), salt.encode("utf-8"), iterations).hex()
    return f"pbkdf2:{algo}:{iterations}${salt}${digest}"


def check_password_hash(pwhash, password):
    if not pwhash or "$" not in pwhash:
        return False
    try:
        method, salt, expected = pwhash.split("$", 2)
        parts = method.split(":")
        kind = parts[0]
        if kind == "pbkdf2":
            algo = parts[1] if len(parts) > 1 else "sha256"
            iterations = int(parts[2]) if len(parts) > 2 else 260000
            calc = hashlib.pbkdf2_hmac(
                algo, password.encode("utf-8"), salt.encode("utf-8"), iterations
            ).hex()
            return hmac.compare_digest(calc, expected)
        if kind == "scrypt":
            n = int(parts[1])
            r = int(parts[2])
            p = int(parts[3])
            calc = hashlib.scrypt(
                password.encode("utf-8"),
                salt=salt.encode("utf-8"),
                n=n,
                r=r,
                p=p,
                maxmem=max(128 * 1024 * 1024, 256 * n * r * p),
                dklen=len(expected) // 2,
            ).hex()
            return hmac.compare_digest(calc, expected)
    except (ValueError, TypeError):
        return False
    return False


def flash(message, category="message"):
    sess = _sess_var.get()
    if sess is None:
        return
    flashes = list(sess.get("_flashes", []))
    flashes.append([category, str(message)])
    sess["_flashes"] = flashes


def get_flashed_messages(with_categories=False):
    sess = _sess_var.get()
    if sess is None:
        return []
    flashes = sess.pop("_flashes", [])
    if with_categories:
        return [(item[0], item[1]) for item in flashes]
    return [item[1] for item in flashes]


def redirect(location, code=302):
    return Response("", status=code, headers={"Location": location})


def jsonify(*args, **kwargs):
    data = args[0] if len(args) == 1 and not kwargs else (dict(kwargs) if not args else list(args))
    return Response(
        json.dumps(data, ensure_ascii=False),
        status=200,
        content_type="application/json; charset=utf-8",
    )


def url_for(endpoint, **values):
    app = _app_var.get()
    if app is None:
        raise RuntimeError("Working outside of application context.")
    anchor = values.pop("_anchor", None)
    if endpoint == "static":
        filename = values.pop("filename", "").lstrip("/")
        url = f"/static/{filename}"
    else:
        route = app._endpoints.get(endpoint)
        if route is None:
            raise KeyError(f"Unknown endpoint: {endpoint}")
        url = route["rule"]
        for param_name in route["params"]:
            if param_name not in values:
                raise KeyError(f"Missing parameter {param_name} for {endpoint}")
            val = values.pop(param_name)
            url = re.sub(rf"<(?:int:)?{re.escape(param_name)}>", urllib.parse.quote(str(val)), url)
        query_items = [(k, str(v)) for k, v in values.items() if v is not None]
        if query_items:
            url = f"{url}?{urllib.parse.urlencode(query_items)}"
    if anchor:
        url = f"{url}#{anchor}"
    return url


def _attr_or_key(obj, name):
    if obj is _UNDEFINED:
        return _UNDEFINED
    if isinstance(obj, sqlite3.Row):
        try:
            return obj[name]
        except (IndexError, KeyError):
            return _UNDEFINED
    if isinstance(obj, dict):
        if name in obj:
            return obj[name]
        if hasattr(obj, name):
            return getattr(obj, name)
        return _UNDEFINED
    if hasattr(obj, name):
        return getattr(obj, name)
    return _UNDEFINED


def _replace_jinja_literals(expr):
    out = []
    i = 0
    n = len(expr)
    in_quote = None
    while i < n:
        ch = expr[i]
        if in_quote:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(expr[i + 1])
                i += 2
                continue
            if ch == in_quote:
                in_quote = None
            i += 1
            continue
        if ch in ("'", '"'):
            in_quote = ch
            out.append(ch)
            i += 1
            continue
        if ch.isalpha() or ch == "_":
            j = i
            while j < n and (expr[j].isalnum() or expr[j] == "_"):
                j += 1
            word = expr[i:j]
            prev_ch = expr[i - 1] if i > 0 else ""
            if prev_ch == "." and keyword.iskeyword(word):
                out.pop()
                out.append(f"[{word!r}]")
                i = j
                continue
            if prev_ch != "." and word in ("true", "false", "none"):
                word = {"true": "True", "false": "False", "none": "None"}[word]
            out.append(word)
            i = j
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _rewrite_pipes(expr):
    expr = expr.strip()
    parts = []
    buf = []
    depth = 0
    in_quote = None
    i = 0
    n = len(expr)
    while i < n:
        ch = expr[i]
        if in_quote:
            buf.append(ch)
            if ch == "\\" and i + 1 < n:
                buf.append(expr[i + 1])
                i += 2
                continue
            if ch == in_quote:
                in_quote = None
            i += 1
            continue
        if ch in ("'", '"'):
            in_quote = ch
            buf.append(ch)
            i += 1
            continue
        if ch in "([{":
            depth += 1
            buf.append(ch)
            i += 1
            continue
        if ch in ")]}":
            depth -= 1
            buf.append(ch)
            i += 1
            continue
        if ch == "|" and depth == 0:
            if i + 1 < n and expr[i + 1] == "|":
                buf.append("||")
                i += 2
                continue
            parts.append("".join(buf).strip())
            buf = []
            i += 1
            continue
        buf.append(ch)
        i += 1
    parts.append("".join(buf).strip())

    def rewrite_subparens(text):
        res = []
        idx = 0
        q = None
        while idx < len(text):
            c = text[idx]
            if q:
                res.append(c)
                if c == "\\" and idx + 1 < len(text):
                    res.append(text[idx + 1])
                    idx += 2
                    continue
                if c == q:
                    q = None
                idx += 1
                continue
            if c in ("'", '"'):
                q = c
                res.append(c)
                idx += 1
                continue
            if c == "(" and (idx == 0 or not (text[idx - 1].isalnum() or text[idx - 1] == "_")):
                d = 1
                k = idx + 1
                iq = None
                while k < len(text) and d > 0:
                    ck = text[k]
                    if iq:
                        if ck == "\\" and k + 1 < len(text):
                            k += 2
                            continue
                        if ck == iq:
                            iq = None
                    else:
                        if ck in ("'", '"'):
                            iq = ck
                        elif ck == "(":
                            d += 1
                        elif ck == ")":
                            d -= 1
                    k += 1
                inner = text[idx + 1 : k - 1]
                res.append("(" + _rewrite_pipes(inner) + ")")
                idx = k
                continue
            res.append(c)
            idx += 1
        return "".join(res)

    acc = rewrite_subparens(parts[0])
    for flt in parts[1:]:
        flt = flt.strip()
        m = re.match(r"^([a-zA-Z_]\w*)(?:\((.*)\))?$", flt, re.DOTALL)
        if not m:
            raise ValueError(f"Unsupported filter syntax: {flt}")
        fname = m.group(1)
        fargs = (m.group(2) or "").strip()
        if fargs:
            acc = f"_apply_filter({acc}, {fname!r}, {fargs})"
        else:
            acc = f"_apply_filter({acc}, {fname!r})"
    return acc


def _apply_filter(value, name, *args, **kwargs):
    app = _app_var.get()
    if app and name in app._filters:
        return app._filters[name](value, *args, **kwargs)
    if name == "length":
        return len(value) if value is not None else 0
    if name == "max":
        seq = list(value)
        return max(seq) if seq else 0
    if name == "map":
        attr = kwargs.get("attribute")
        if attr:
            return [_attr_or_key(item, attr) for item in value]
        return list(value)
    if name == "int":
        return int(value)
    raise KeyError(f"Unknown template filter: {name}")


def _eval_ast(node, env):
    if isinstance(node, ast.Expression):
        return _eval_ast(node.body, env)
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.Name):
        if node.id in env:
            return env[node.id]
        return _UNDEFINED
    if isinstance(node, ast.List):
        return [_eval_ast(e, env) for e in node.elts]
    if isinstance(node, ast.Tuple):
        return tuple(_eval_ast(e, env) for e in node.elts)
    if isinstance(node, ast.Dict):
        return {_eval_ast(k, env): _eval_ast(v, env) for k, v in zip(node.keys, node.values)}
    if isinstance(node, ast.Attribute):
        base = _eval_ast(node.value, env)
        return _attr_or_key(base, node.attr)
    if isinstance(node, ast.Subscript):
        base = _eval_ast(node.value, env)
        if isinstance(node.slice, ast.Slice):
            lo = _eval_ast(node.slice.lower, env) if node.slice.lower is not None else None
            hi = _eval_ast(node.slice.upper, env) if node.slice.upper is not None else None
            st = _eval_ast(node.slice.step, env) if node.slice.step is not None else None
            return base[slice(lo, hi, st)]
        idx = _eval_ast(node.slice, env)
        if base is _UNDEFINED:
            return _UNDEFINED
        return base[idx]
    if isinstance(node, ast.Call):
        fn = _eval_ast(node.func, env)
        args = [_eval_ast(a, env) for a in node.args]
        kwargs = {kw.arg: _eval_ast(kw.value, env) for kw in node.keywords}
        return fn(*args, **kwargs)
    if isinstance(node, ast.UnaryOp):
        v = _eval_ast(node.operand, env)
        if isinstance(node.op, ast.Not):
            return not v
        if isinstance(node.op, ast.USub):
            return -v
        if isinstance(node.op, ast.UAdd):
            return +v
    if isinstance(node, ast.BoolOp):
        if isinstance(node.op, ast.And):
            res = True
            for v in node.values:
                res = _eval_ast(v, env)
                if not res:
                    return res
            return res
        if isinstance(node.op, ast.Or):
            res = False
            for v in node.values:
                res = _eval_ast(v, env)
                if res:
                    return res
            return res
    if isinstance(node, ast.BinOp):
        left = _eval_ast(node.left, env)
        right = _eval_ast(node.right, env)
        if isinstance(node.op, ast.Add):
            return left + right
        if isinstance(node.op, ast.Sub):
            return left - right
        if isinstance(node.op, ast.Mult):
            return left * right
        if isinstance(node.op, ast.Div):
            return left / right
        if isinstance(node.op, ast.FloorDiv):
            return left // right
        if isinstance(node.op, ast.Mod):
            return left % right
    if isinstance(node, ast.IfExp):
        return _eval_ast(node.body if _eval_ast(node.test, env) else node.orelse, env)
    if isinstance(node, ast.Compare):
        left = _eval_ast(node.left, env)
        for op, comp in zip(node.ops, node.comparators):
            right = _eval_ast(comp, env)
            ok = False
            if isinstance(op, ast.Eq):
                ok = left == right
            elif isinstance(op, ast.NotEq):
                ok = left != right
            elif isinstance(op, ast.Lt):
                ok = left < right
            elif isinstance(op, ast.LtE):
                ok = left <= right
            elif isinstance(op, ast.Gt):
                ok = left > right
            elif isinstance(op, ast.GtE):
                ok = left >= right
            elif isinstance(op, ast.In):
                ok = left in right
            elif isinstance(op, ast.NotIn):
                ok = left not in right
            if not ok:
                return False
            left = right
        return True
    raise ValueError(f"Unsupported AST node: {type(node).__name__}")


_TOKEN_RE = re.compile(r"(\{\{.*?\}\}|\{%.*?%\}|\{#.*?#\})", re.DOTALL)


def _eval_expr(expr_str, env):
    py_expr = _replace_jinja_literals(_rewrite_pipes(expr_str))
    tree = ast.parse(py_expr, mode="eval")
    return _eval_ast(tree, env)


class _LoopHelper:
    def __init__(self, idx, total):
        self.index0 = idx
        self.index = idx + 1
        self.first = idx == 0
        self.last = idx == total - 1
        self.length = total


def _parse_tokens(source):
    tokens = []
    pos = 0
    for m in _TOKEN_RE.finditer(source):
        if m.start() > pos:
            tokens.append(("text", source[pos : m.start()]))
        tok = m.group(0)
        if tok.startswith("{{"):
            tokens.append(("var", tok[2:-2].strip()))
        elif tok.startswith("{%"):
            tokens.append(("tag", tok[2:-2].strip()))
        pos = m.end()
    if pos < len(source):
        tokens.append(("text", source[pos:]))
    return tokens


def _parse_block(tokens, idx=0, stop_tags=()):
    nodes = []
    n = len(tokens)
    while idx < n:
        kind, val = tokens[idx]
        if kind in ("text", "var"):
            nodes.append((kind, val))
            idx += 1
            continue
        tag_name = val.split()[0]
        if tag_name in stop_tags:
            return nodes, idx, val
        if tag_name in ("extends", "include", "set"):
            nodes.append((tag_name, val[len(tag_name) :].strip()))
            idx += 1
            continue
        if tag_name == "block":
            bname = val.split()[1]
            body, idx, _ = _parse_block(tokens, idx + 1, ("endblock",))
            idx += 1
            nodes.append(("block", bname, body))
            continue
        if tag_name == "with":
            expr = val[4:].strip()
            body, idx, _ = _parse_block(tokens, idx + 1, ("endwith",))
            idx += 1
            nodes.append(("with", expr, body))
            continue
        if tag_name == "if":
            branches = []
            cond = val[2:].strip()
            body, idx, end_val = _parse_block(tokens, idx + 1, ("elif", "else", "endif"))
            branches.append((cond, body))
            while end_val.startswith("elif"):
                cond = end_val[4:].strip()
                body, idx, end_val = _parse_block(tokens, idx + 1, ("elif", "else", "endif"))
                branches.append((cond, body))
            else_body = []
            if end_val == "else":
                else_body, idx, _ = _parse_block(tokens, idx + 1, ("endif",))
            idx += 1
            nodes.append(("if", branches, else_body))
            continue
        if tag_name == "for":
            header = val[3:].strip()
            body, idx, end_val = _parse_block(tokens, idx + 1, ("else", "endfor"))
            else_body = []
            if end_val == "else":
                else_body, idx, _ = _parse_block(tokens, idx + 1, ("endfor",))
            idx += 1
            nodes.append(("for", header, body, else_body))
            continue
        raise ValueError(f"Unexpected template tag: {val}")
    return nodes, idx, ""


class _TemplateEngine:
    def __init__(self, template_dir):
        self.template_dir = template_dir
        self._cache = {}
        self._lock = threading.Lock()

    def _load_ast(self, name):
        full = os.path.join(self.template_dir, name)
        mtime = os.path.getmtime(full)
        with self._lock:
            cached = self._cache.get(name)
            if cached and cached[0] == mtime:
                return cached[1]
        with open(full, "r", encoding="utf-8") as f:
            src = f.read()
        nodes, _, _ = _parse_block(_parse_tokens(src))
        with self._lock:
            self._cache[name] = (mtime, nodes)
        return nodes

    def _collect_blocks(self, nodes, blocks):
        for node in nodes:
            if node[0] == "block":
                blocks[node[1]] = node[2]

    def render(self, name, env):
        nodes = self._load_ast(name)
        extends_node = next((n for n in nodes if n[0] == "extends"), None)
        blocks = {}
        if extends_node:
            parent_name = _eval_expr(extends_node[1], env)
            child_blocks = {}
            self._collect_blocks(nodes, child_blocks)
            cur_name = parent_name
            chain = [child_blocks]
            root_nodes = None
            while cur_name:
                p_nodes = self._load_ast(cur_name)
                p_ext = next((n for n in p_nodes if n[0] == "extends"), None)
                if p_ext:
                    pb = {}
                    self._collect_blocks(p_nodes, pb)
                    chain.append(pb)
                    cur_name = _eval_expr(p_ext[1], env)
                else:
                    root_nodes = p_nodes
                    cur_name = None
            for bdict in reversed(chain):
                blocks.update(bdict)
            nodes = root_nodes

        out = []
        self._exec_nodes(nodes, env, blocks, out)
        return "".join(out)

    def _exec_nodes(self, nodes, env, blocks, out):
        for node in nodes:
            kind = node[0]
            if kind == "text":
                out.append(node[1])
            elif kind == "var":
                val = _eval_expr(node[1], env)
                if val is not None and val is not _UNDEFINED:
                    out.append(html.escape(str(val), quote=True))
            elif kind == "extends":
                continue
            elif kind == "block":
                bname, default_body = node[1], node[2]
                body = blocks.get(bname, default_body)
                self._exec_nodes(body, env, blocks, out)
            elif kind == "include":
                inc_name = _eval_expr(node[1], env)
                out.append(self.render(inc_name, env))
            elif kind == "set":
                lhs, rhs = node[1].split("=", 1)
                env[lhs.strip()] = _eval_expr(rhs.strip(), env)
            elif kind == "with":
                lhs, rhs = node[1].split("=", 1)
                local_env = dict(env)
                local_env[lhs.strip()] = _eval_expr(rhs.strip(), env)
                self._exec_nodes(node[2], local_env, blocks, out)
            elif kind == "if":
                branches, else_body = node[1], node[2]
                matched = False
                for cond, body in branches:
                    if _eval_expr(cond, env):
                        self._exec_nodes(body, env, blocks, out)
                        matched = True
                        break
                if not matched and else_body:
                    self._exec_nodes(else_body, env, blocks, out)
            elif kind == "for":
                header, body, else_body = node[1], node[2], node[3]
                target_str, iter_expr = header.split(" in ", 1)
                targets = [t.strip() for t in target_str.split(",")]
                seq = list(_eval_expr(iter_expr.strip(), env) or [])
                if not seq:
                    if else_body:
                        self._exec_nodes(else_body, env, blocks, out)
                else:
                    total = len(seq)
                    for idx, item in enumerate(seq):
                        local_env = dict(env)
                        local_env["loop"] = _LoopHelper(idx, total)
                        if len(targets) == 1:
                            local_env[targets[0]] = item
                        else:
                            for t_name, t_val in zip(targets, item):
                                local_env[t_name] = t_val
                        self._exec_nodes(body, local_env, blocks, out)


def render_template(template_name_or_list, **context):
    app = _app_var.get()
    if app is None:
        raise RuntimeError("Working outside of application context.")
    env = {
        "url_for": url_for,
        "get_flashed_messages": get_flashed_messages,
        "request": _req_var.get(),
        "session": _sess_var.get(),
        "g": _g_var.get(),
        "_apply_filter": _apply_filter,
        "True": True,
        "False": False,
        "None": None,
    }
    for proc in app._context_processors:
        env.update(proc())
    env.update(context)
    return app._templates.render(template_name_or_list, env)


class _TestResponse:
    def __init__(self, resp):
        self.status_code = resp.status
        self.headers = resp.headers
        self.data = resp.body

    def get_data(self, as_text=False):
        return self.data.decode("utf-8") if as_text else self.data

    def get_json(self):
        return json.loads(self.data.decode("utf-8"))


class _TestClient:
    def __init__(self, app):
        self.app = app
        self.cookie_jar = {}

    def _request(self, method, path, data=None, follow_redirects=False):
        hops = 0
        cur_method = method
        cur_path = path
        cur_data = data
        while True:
            parsed = urllib.parse.urlsplit(cur_path)
            headers = {}
            if "roma_session" in self.cookie_jar:
                headers["Cookie"] = f"roma_session={self.cookie_jar['roma_session']}"
            body = b""
            if cur_method == "POST" and cur_data is not None:
                items = []
                for k, v in cur_data.items():
                    if isinstance(v, (list, tuple)):
                        for sub in v:
                            items.append((k, str(sub)))
                    else:
                        items.append((k, str(v)))
                body = urllib.parse.urlencode(items).encode("utf-8")
                headers["Content-Type"] = "application/x-www-form-urlencoded"
            resp = self.app._dispatch(cur_method, parsed.path, parsed.query, body, headers)
            set_cookie = resp.headers.get("Set-Cookie", "")
            if "roma_session=" in set_cookie:
                val = set_cookie.split("roma_session=", 1)[1].split(";", 1)[0]
                self.cookie_jar["roma_session"] = val
            if follow_redirects and resp.status in (301, 302, 303, 307, 308) and hops < 10:
                loc = resp.headers.get("Location", "/")
                cur_method = "GET"
                cur_path = loc
                cur_data = None
                hops += 1
                continue
            return _TestResponse(resp)

    def get(self, path, follow_redirects=False):
        return self._request("GET", path, follow_redirects=follow_redirects)

    def post(self, path, data=None, follow_redirects=False):
        return self._request("POST", path, data=data, follow_redirects=follow_redirects)


class Flask:
    def __init__(self, import_name):
        self.import_name = import_name
        self.root_path = os.path.dirname(os.path.abspath(import_name))
        if not os.path.isdir(os.path.join(self.root_path, "templates")):
            self.root_path = os.getcwd()
        self.static_folder = os.path.join(self.root_path, "static")
        self.template_folder = os.path.join(self.root_path, "templates")
        self.secret_key = "dev-key"
        self.config = {}
        self._routes = []
        self._endpoints = {}
        self._before_request_funcs = []
        self._teardown_funcs = []
        self._context_processors = []
        self._filters = {}
        self._templates = _TemplateEngine(self.template_folder)

    def route(self, rule, methods=None):
        allowed = tuple(m.upper() for m in (methods or ["GET"]))

        def decorator(func):
            endpoint = func.__name__
            params = []
            regex_parts = ["^"]
            pos = 0
            for m in re.finditer(r"<(?:(int):)?([a-zA-Z_]\w*)>", rule):
                regex_parts.append(re.escape(rule[pos : m.start()]))
                conv = m.group(1)
                pname = m.group(2)
                params.append(pname)
                if conv == "int":
                    regex_parts.append(f"(?P<{pname}>\\d+)")
                else:
                    regex_parts.append(f"(?P<{pname}>[^/]+)")
                pos = m.end()
            regex_parts.append(re.escape(rule[pos:]) + "$")
            pattern = re.compile("".join(regex_parts))
            entry = {
                "rule": rule,
                "pattern": pattern,
                "params": params,
                "convs": {m.group(2): (int if m.group(1) == "int" else str) for m in re.finditer(r"<(?:(int):)?([a-zA-Z_]\w*)>", rule)},
                "methods": allowed,
                "endpoint": endpoint,
                "func": func,
            }
            self._routes.append(entry)
            self._endpoints[endpoint] = entry
            return func

        return decorator

    def before_request(self, func):
        self._before_request_funcs.append(func)
        return func

    def teardown_appcontext(self, func):
        self._teardown_funcs.append(func)
        return func

    def context_processor(self, func):
        self._context_processors.append(func)
        return func

    def template_filter(self, name):
        def decorator(func):
            self._filters[name] = func
            return func

        return decorator

    def _sign(self, payload_b64):
        key = str(self.secret_key).encode("utf-8")
        return hmac.new(key, payload_b64.encode("ascii"), "sha256").hexdigest()

    def _load_session(self, cookie_header):
        if not cookie_header:
            return SessionDict()
        jar = cookies.SimpleCookie()
        try:
            jar.load(cookie_header)
        except cookies.CookieError:
            return SessionDict()
        morsel = jar.get("roma_session")
        if not morsel or "." not in morsel.value:
            return SessionDict()
        payload_b64, sig = morsel.value.rsplit(".", 1)
        if not hmac.compare_digest(self._sign(payload_b64), sig):
            return SessionDict()
        try:
            pad = "=" * (-len(payload_b64) % 4)
            raw = base64.urlsafe_b64decode(payload_b64 + pad).decode("utf-8")
            return SessionDict(json.loads(raw))
        except Exception:
            return SessionDict()

    def _save_session(self, sess):
        raw = json.dumps(dict(sess), ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        payload_b64 = base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")
        sig = self._sign(payload_b64)
        return f"roma_session={payload_b64}.{sig}; Path=/; HttpOnly; SameSite=Lax"

    def _serve_static(self, rel_path):
        safe_rel = os.path.normpath(urllib.parse.unquote(rel_path)).lstrip("\\/")
        if safe_rel.startswith(".."):
            return Response("Forbidden", status=403, content_type="text/plain; charset=utf-8")
        full = os.path.join(self.static_folder, safe_rel)
        if not os.path.isfile(full):
            return Response("Not Found", status=404, content_type="text/plain; charset=utf-8")
        ctype, _ = mimetypes.guess_type(full)
        if full.endswith(".svg"):
            ctype = "image/svg+xml"
        elif full.endswith(".css"):
            ctype = "text/css; charset=utf-8"
        with open(full, "rb") as f:
            return Response(f.read(), status=200, content_type=ctype or "application/octet-stream")

    def _dispatch(self, method, path, query_str, body_bytes, headers):
        if path.startswith("/static/"):
            return self._serve_static(path[len("/static/") :])

        matched = None
        kwargs = {}
        method_mismatch = False
        for r in self._routes:
            m = r["pattern"].match(path)
            if m:
                if method in r["methods"] or (method == "HEAD" and "GET" in r["methods"]):
                    matched = r
                    for k, v in m.groupdict().items():
                        kwargs[k] = r["convs"][k](v)
                    break
                method_mismatch = True

        if matched is None:
            if method_mismatch:
                return Response("Method Not Allowed", status=405, content_type="text/plain; charset=utf-8")
            return Response("Not Found", status=404, content_type="text/plain; charset=utf-8")

        args = MultiDict(urllib.parse.parse_qsl(query_str, keep_blank_values=True))
        form_items = []
        if method == "POST" and body_bytes:
            ctype = headers.get("Content-Type") or headers.get("content-type") or ""
            if "application/x-www-form-urlencoded" in ctype or ctype == "":
                form_items = urllib.parse.parse_qsl(body_bytes.decode("utf-8", errors="replace"), keep_blank_values=True)
        form = MultiDict(form_items)

        req_obj = RequestObj(method, path, args, form, headers, endpoint=matched["endpoint"])
        sess_obj = self._load_session(headers.get("Cookie") or headers.get("cookie") or "")
        g_obj = Namespace()

        t_app = _app_var.set(self)
        t_req = _req_var.set(req_obj)
        t_sess = _sess_var.set(sess_obj)
        t_g = _g_var.set(g_obj)
        exc = None
        try:
            for fn in self._before_request_funcs:
                res = fn()
                if res is not None:
                    resp = _ensure_response(res)
                    break
            else:
                resp = _ensure_response(matched["func"](**kwargs))
            if sess_obj.modified:
                resp.headers["Set-Cookie"] = self._save_session(sess_obj)
            return resp
        except Exception as err:
            exc = err
            raise
        finally:
            for fn in self._teardown_funcs:
                fn(exc)
            _g_var.reset(t_g)
            _sess_var.reset(t_sess)
            _req_var.reset(t_req)
            _app_var.reset(t_app)

    def test_client(self):
        return _TestClient(self)

    def run(self, debug=False, host="127.0.0.1", port=5000):
        app_ref = self

        class _Handler(BaseHTTPRequestHandler):
            def _handle(self):
                parsed = urllib.parse.urlsplit(self.path)
                length = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(length) if length > 0 else b""
                resp = app_ref._dispatch(self.command, parsed.path, parsed.query, body, self.headers)
                self.send_response(resp.status)
                for k, v in resp.headers.items():
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(resp.body)))
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(resp.body)

            def do_GET(self):
                self._handle()

            def do_POST(self):
                self._handle()

            def do_HEAD(self):
                self._handle()

            def log_message(self, fmt, *args):
                print(f"{self.address_string()} - [{self.log_date_time_string()}] {fmt % args}")

        server = ThreadingHTTPServer((host, int(port)), _Handler)
        print(f" * Running on http://{host}:{port} (встроенный режим Python, без внешних зависимостей)")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            server.server_close()
