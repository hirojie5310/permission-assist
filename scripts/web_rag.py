"""Browser interface for local_rag, loopback only unless --lan is set."""
from __future__ import annotations

import argparse
import ipaddress
import json
import secrets
import sqlite3
import threading
import urllib.request
from collections import OrderedDict
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import TYPE_CHECKING, TypedDict, cast

if TYPE_CHECKING or __package__:
    from . import lan_access
    from . import local_rag as rag
else:
    import lan_access
    import local_rag as rag

CHECKS = rag.ROOT / "checks"
WEB = rag.ROOT / "web"
MAX_BYTES = 8 * 1024 * 1024
BUSY = threading.Lock()
SOURCE_LOCK = threading.Lock()
SOURCE_FILES: OrderedDict[str, tuple[Path, str]] = OrderedDict()


def defaults():
    parser, _ = rag.make_parser()
    return parser.parse_args(["ask"])


def businesses(db):
    root = rag.DATA_DIR
    if db.is_file():
        with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as conn:
            if rag.table_exists(conn, "index_config"):
                row = conn.execute("SELECT root FROM index_config").fetchone()
                if row:
                    root = Path(row[0])
    base = rag.business_base(root)
    return sorted({p.relative_to(base).parts[0] for p in rag.find_source_files(base)
                   if p.parent != base})


def catalog(selected, folder):
    files = {}
    for business in selected:
        directory = CHECKS / business / folder
        if directory.resolve() != CHECKS.resolve() / business / folder:
            continue
        for path in sorted(directory.rglob("*")):
            if (path.suffix.lower() in {".txt", ".md"} and path.is_file()
                    and path.resolve().is_relative_to(directory.resolve())):
                files[path.relative_to(CHECKS).as_posix()] = path
    return files


class WebOptions(TypedDict):
    businesses: list[str]
    instructions: list[str]
    submissions: list[str]
    models: list[str]
    topK: int
    host: str
    fixedModel: bool


def options() -> WebOptions:
    args = defaults()
    try:
        with urllib.request.urlopen(args.host.rstrip("/") + "/api/tags", timeout=3) as res:
            models = [m["name"] for m in json.load(res)["models"] if m["name"] != args.embed_model
                      and m["name"] != args.embed_model + ":latest"]
    except (OSError, ValueError, KeyError):
        models = []
    if args.model in models or not models:
        models = [args.model] + [m for m in models if m != args.model]
    available = businesses(Path(args.db))
    return WebOptions(
        businesses=available,
        instructions=list(catalog(available, "instructions")),
        submissions=list(catalog(available, "submissions")),
        models=models, topK=args.top_k, host=args.host, fixedModel=False,
    )


def registered_document(files, item):
    if not isinstance(item, str) or item not in files:
        raise ValueError("書類が見つかりません。画面を更新してください。")
    path = files[item]
    if path.stat().st_size > MAX_BYTES:
        raise ValueError("書類は1件8 MBまでです。")
    try:
        return path.name, path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        raise ValueError(f"{path.name} をUTF-8で保存してください。") from None


def review_sources(db: Path, chunks):
    """Give the browser opaque handles only for documents used in this review."""
    if not chunks:
        return []
    documents = {}
    with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as conn:
        root = Path(conn.execute("SELECT root FROM index_config").fetchone()[0])
        base = rag.business_base(root).resolve()
        for key in dict.fromkeys(chunk["path"] for chunk in chunks):
            path = rag.ROOT / key
            row = conn.execute("SELECT digest FROM source_files WHERE path=?", (key,)).fetchone()
            if (not row or path.suffix.lower() not in {".pdf", ".md"}
                    or not path.resolve().is_relative_to(base) or path.resolve() != path):
                continue
            token = secrets.token_urlsafe(24)
            documents[key] = token
            with SOURCE_LOCK:
                SOURCE_FILES[token] = (path, row[0])
                while len(SOURCE_FILES) > 500:
                    SOURCE_FILES.popitem(last=False)
    return [dict(token=documents.get(c["path"]), path=c["path"], name=Path(c["path"]).name,
                 excerpt=c["content"],
                 title=c.get("law_name") or c.get("document_title"),
                 location=c.get("provision") or c.get("heading_path") or c.get("chapter"))
            for c in chunks]


def source_preview(token):
    with SOURCE_LOCK:
        entry = SOURCE_FILES.get(token) if isinstance(token, str) else None
    if not entry:
        raise ValueError("文書の参照期限が切れました。再度審査してください。")
    path, digest = entry
    if path.resolve() != path or not path.is_file() or rag.file_digest(path) != digest:
        raise ValueError("検索後に文書が変更または削除されました。再度審査してください。")
    text = rag.read_pdf(path) if path.suffix.lower() == ".pdf" else rag.read_markdown(path)
    return dict(name=path.name, text=text)


def preview(data):
    if isinstance(data, dict) and data.get("role") == "source":
        return source_preview(data.get("token"))
    folders = {"instructions": "instructions", "notices": "submissions"}
    if not isinstance(data, dict) or not isinstance(data.get("role"), str) or data["role"] not in folders:
        raise ValueError("書類の種類を確認してください。")
    business = data.get("business")
    if business not in businesses(Path(defaults().db)):
        raise ValueError("業務を選び直してください。")
    files = catalog([business], folders[data["role"]])
    name, text = registered_document(files, data.get("path"))
    return dict(name=name, text=text)


def review(data):
    seen = set()

    def read(role):
        files = catalog(data["businesses"], "instructions" if role == "instructions" else "submissions")
        items = data.get(role)
        if not isinstance(items, list) or not items:
            raise ValueError("審査指示書と申請書類をそれぞれ選択してください。")
        result = []
        for item in items:
            if isinstance(item, str):
                name, body = registered_document(files, item)
            elif isinstance(item, dict):
                name, body = item.get("name"), item.get("text")
                if not isinstance(name, str) or not name or any(c in name for c in "/\\\r\n"):
                    raise ValueError("ファイル名が不正です。")
            else:
                raise ValueError("書類が見つかりません。画面を更新してください。")
            if not isinstance(body, str) or not body.strip() or "\x00" in body:
                raise ValueError(f"{name} の本文を確認してください。")
            entry = (name, body.strip())
            if entry in seen:
                raise ValueError(f"{name} が重複しています。")
            seen.add(entry)
            result.append(entry)
        return result

    return rag.ReviewRequest(read("instructions"), read("notices"))


def execute(data):
    if not isinstance(data, dict):
        raise ValueError("入力形式が不正です。")
    args = defaults()
    args.model = data.get("model")
    args.top_k = data.get("topK")
    if not isinstance(args.model, str) or not args.model.strip():
        raise ValueError("モデルを指定してください。")
    if type(args.top_k) is not int or not 1 <= args.top_k <= 50:
        raise ValueError("検索件数は1〜50で指定してください。")
    selected = data.get("businesses", [])
    available = businesses(Path(args.db))
    if not isinstance(selected, list) or any(b not in available for b in selected):
        raise ValueError("業務を選び直してください。")
    args.business = selected
    if data.get("mode") == "review":
        if not selected:
            raise ValueError("審査する業務を選択してください。")
        args.question = review(data)
    elif data.get("mode") == "ask":
        args.question = data.get("question")
        if not isinstance(args.question, str) or not args.question.strip():
            raise ValueError("質問を入力してください。")
    else:
        raise ValueError("モードが不正です。")
    if data.get("keyword") is True:
        args.search_mode = "keyword"
    result = rag.run_command(args, console=False)
    if result is None:
        raise RuntimeError("回答を取得できませんでした。")
    answer, chunks = result
    references = review_sources(Path(args.db), chunks) if data["mode"] == "review" else []
    return dict(answer=answer, references=references,
                sources=[rag.build_context([chunk]).split("\n", 1)[1] for chunk in chunks])


class WebServer(ThreadingHTTPServer):
    def __init__(self, address, *, network=None, context=None, password=None):
        if network is None:
            if address[0] != "127.0.0.1":
                raise ValueError("ローカル専用モードです。")
        elif not context or not password:
            raise ValueError("LAN では HTTPS と認証が必要です。")
        self.network = network
        self.context = context
        self.authorization = lan_access.credentials(password) if network else None
        super().__init__(address, Handler)

    def verify_request(self, request, client_address):
        return self.network is None or ipaddress.IPv4Address(client_address[0]) in self.network

    def get_request(self):
        sock, address = super().get_request()
        sock.settimeout(30)
        if self.context:
            # Handshake in the request thread after checking the client IP.
            sock = self.context.wrap_socket(sock, server_side=True, do_handshake_on_connect=False)
        return sock, address


class Handler(BaseHTTPRequestHandler):
    @property
    def web_server(self) -> WebServer:
        return cast(WebServer, self.server)

    def respond(self, status, body, mime="application/json"):
        if not isinstance(body, bytes):
            body = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(status)
        if status == 401:
            self.send_header("WWW-Authenticate", 'Basic realm="Permission Assist"')
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'; base-uri 'none'")
        self.end_headers()
        self.wfile.write(body)

    def authorized(self):
        server = self.web_server
        host = f"{server.server_address[0]}:{server.server_port}"
        origin = ("https://" if server.network else "http://") + host
        origins = self.headers.get_all("Origin", [])
        if (self.headers.get_all("Host") != [host]
                or (origins != [origin] and (origins or self.command == "POST"))):
            self.respond(403, {})
            return False
        if server.authorization is not None and not secrets.compare_digest(
                self.headers.get("Authorization", "").encode(), server.authorization.encode()):
            self.respond(401, dict(error="認証が必要です。ページを開き直してください。"))
            return False
        return True

    def do_GET(self):
        if not self.authorized():
            return
        pages = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
                 "/style.css": ("style.css", "text/css")}
        if self.path in pages:
            name, mime = pages[self.path]
            return self.respond(200, (WEB / name).read_bytes(), mime)
        if self.path == "/options":
            try:
                result = options()
                if self.web_server.network:
                    result["models"] = [defaults().model]
                    result["fixedModel"] = True
            except (OSError, sqlite3.Error) as exc:
                return self.respond(500, dict(error="設定を読み込めません。" if self.web_server.network else str(exc)))
            return self.respond(200, result)
        self.respond(404, {})

    def do_POST(self):
        if not self.authorized():
            return
        if self.path not in ("/run", "/preview") or self.headers.get_content_type() != "application/json":
            return self.respond(403, {})
        running = self.path == "/run"
        if running and not BUSY.acquire(blocking=False):
            return self.respond(409, dict(error="別の処理が実行中です。終了後に再実行してください。"))
        try:
            size = int(self.headers.get("Content-Length", 0))
            if not 0 < size <= MAX_BYTES:
                return self.respond(413, dict(error="送信できるデータは合計8 MBまでです。"))
            data = json.loads(self.rfile.read(size))
            if not running:
                return self.respond(200, preview(data))
            if self.web_server.network and isinstance(data, dict) and data.get("model") != defaults().model:
                return self.respond(403, dict(error="LAN ではサーバー指定のモデルを使用してください。"))
            result = execute(data)
        except Exception as exc:
            if self.web_server.network and not isinstance(exc, ValueError):
                return self.respond(500, dict(error="処理に失敗しました。サーバーの設定や Ollama を確認してください。"))
            return self.respond(400, dict(error=str(exc)))
        finally:
            if running:
                BUSY.release()
        self.respond(200, result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lan", metavar="IP/PREFIX", help="例 192.168.1.10/24")
    parser.add_argument("--allow", action="append", default=[], metavar="IP", help="許可する端末 IPv4（複数可）")
    args = parser.parse_args()
    if args.allow and not args.lan:
        parser.error("--allow には --lan が必要です。")
    try:
        if args.lan:
            lan = lan_access.interface(args.lan)
            allowed = {ipaddress.IPv4Address(ip) for ip in args.allow}
            if any(ip not in lan.network for ip in allowed):
                parser.error("--allow は指定した LAN 内の IPv4 に限定してください。")
            if defaults().host.rstrip("/") not in ("http://localhost:11434", "http://127.0.0.1:11434"):
                parser.error("LAN モードでは OLLAMA_HOST をローカルの既定値に戻してください。")
            directory = Path.home() / ".permission-assist" / str(lan.ip)
            context = lan_access.tls_context(directory, lan.ip)
            password = secrets.token_urlsafe(15)
            server = WebServer((str(lan.ip), 8765), network=allowed or lan.network,
                               context=context, password=password)
            print(f"HTTPS 証明書（端末に登録） {directory / 'ca.cer'}")
            print(f"許可範囲 {', '.join(args.allow) or lan.network}  モデル {defaults().model}")
            print(f"ユーザー名 rag  パスワード {password}")
            url = f"https://{lan.ip}:8765/"
        else:
            server = WebServer(("127.0.0.1", 8765))
            url = "http://127.0.0.1:8765/"
    except ImportError as exc:
        parser.error(f'{exc}  LAN 用に python -m pip install "cryptography>=44" を実行してください。')
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    with server:
        print(f"{url}  (Ctrl+C to stop)", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
