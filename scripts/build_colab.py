"""Generate a standalone Colab notebook and a Markdown starter pack."""
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

if __package__:
    from . import local_rag
else:
    import local_rag


OUT = local_rag.ROOT / "colab"
SOURCE = Path(local_rag.__file__).read_text(encoding="utf-8")


WEB = Path(__file__).with_name("web_rag.py").read_text(encoding="utf-8")


def section(start, end, source=SOURCE):
    offset = source.index(start)
    return source[offset:source.index(end, offset)].strip()


def build():
    cells = []

    def add(kind, body):
        cell = dict(cell_type=kind, metadata={}, source=body.strip().splitlines(True))
        if kind == "code":
            cell.update(outputs=[], execution_count=None)
        cells.append(cell)

    def step(title, description, body):
        add("markdown", f"## {title}\n\n{description}")
        if "def " in body:
            body = "from __future__ import annotations\n\n" + body
        add("code", body)

    add("markdown", """# Permission Assist ｜ 業務に質問・書類を審査
上から順に実行します。初回は手順 1 の後で資料を配置してください。GPU ランタイムを推奨します。
最後の画面で設定を変更し、何度でも実行できます。Python ファイルのアップロードは不要です。

**取扱注意**　Colab と Drive で利用を許可された資料と匿名化した書類を使ってください。
入力や出力が残る場合があります。共有前に確認し、回答は必ず原資料と照合してください。""")

    step("1　Google ドライブに接続", """マイドライブの `permission-assist` に、手元の `data` と `checks` をフォルダごとコピーします。
先にコピーしておいても構いません。空の場合は下記のフォルダを作成します。
```
permission-assist/
  data/rag_sources/kinzoku/   ← 参考資料（.md、.pdf、サブフォルダ可）
  checks/kinzoku/instructions/ ← 審査指示書（UTF-8 の .txt、.md）
  checks/kinzoku/submissions/  ← 申請書・届出書・添付資料（同上）
```
業務ごとに `kinzoku` の部分を同じ名前にそろえます。SQLite ファイルは不要です。
旧版の資料は `rag_sources` を `data` 内に、`checks` 直下の書類は上記の各用途のフォルダに移してください。""",
         '''from pathlib import Path
from google.colab import drive

drive.mount("/content/drive")
ROOT = Path("/content/drive/MyDrive/permission-assist")
DATA_DIR = ROOT / "data"
CHECKS = ROOT / "checks"
DEFAULT_DB_PATH = Path("/content/permission-assist.sqlite3")
for folder in (DATA_DIR / "rag_sources/kinzoku", CHECKS / "kinzoku/instructions",
               CHECKS / "kinzoku/submissions"):
    folder.mkdir(parents=True, exist_ok=True)
    print(folder)''')

    step("2　ライブラリと共通設定", "PDF の読み込み、操作画面、検索・審査の共通設定を準備します。",
         section("import argparse", "ROOT =") + '''
from contextlib import closing

subprocess.run([sys.executable, "-m", "pip", "install", "-q", "pypdf>=5,<7", "ipywidgets>=7.7,<9"], check=True)

''' + section("@dataclass", "def parse_args"))

    step("3　資料の読み込みと分割", "法令の条文、Markdown の見出し、PDF の本文を検索単位に分けます。",
         section("def ensure_parent", "def connect_db"))
    step("4　索引の作成・更新", "検索用の SQLite データベースはランタイム内だけに作成します。資料の追加や変更は実行時にも反映します。",
         section("def connect_db", "def search_chunks") + '''

sync_index(DEFAULT_DB_PATH, DATA_DIR)
with closing(sqlite3.connect(DEFAULT_DB_PATH)) as db:
    count = db.execute("SELECT count(*) FROM chunks").fetchone()[0]
if not count:
    raise ValueError("検索できる本文がありません。手順 1 の資料配置を確認して、このセルを再実行してください。")
print("検索単位数", count)''')
    step("5　根拠資料の検索", "業務で絞り込み、キーワード検索とベクトル検索の結果を統合します。",
         section("def search_chunks", "def ask_ollama"))
    step("6　質問・審査の処理", "入力チェック、プロンプトの作成、Ollama への問い合わせを定義します。",
         section("def ask_ollama", "def main()") + "\n\n" + section("def run_command", "if __name__"))

    # Reuse the web application's file validation and input mapping without its HTTP server.
    web_helpers = "\n\n".join(section(start, end, WEB) for start, end in [
        ("MAX_BYTES =", "BUSY ="), ("def defaults", "class WebOptions"),
        ("def registered_document", "def review_sources"), ("def review(data)", "    result = rag.run_command"),
    ]).replace("rag.", "").replace("def execute(data):", "def input_args(data):")
    step("7　業務と審査書類の選択処理", "Web 版と同じフォルダを参照し、書類の重複や空欄を確認します。",
         web_helpers + "\n    return args")

    step("8　Ollama の準備処理", """初回の質問・審査時に Colab 内で Ollama 公式インストーラーを実行し、必要なモデルを取得します。
数 GB の通信と空き容量が必要です。接続先はランタイム内です。""",
         '''import shutil
import time

HOST = "http://127.0.0.1:11434"

def ollama_ready():
    try:
        with urllib.request.urlopen(HOST + "/api/version", timeout=2) as response:
            return response.status == 200
    except OSError:
        return False

def prepare_models(args):
    if not shutil.which("ollama"):
        if not shutil.which("zstd"):
            subprocess.run(["apt-get", "update", "-qq"], check=True)
            subprocess.run(["apt-get", "install", "-y", "zstd"], check=True)
        installer = subprocess.check_output(["curl", "-fsSL", "https://ollama.com/install.sh"])
        subprocess.run(["sh"], input=installer, check=True)
    env = dict(os.environ, OLLAMA_HOST=HOST, OLLAMA_CONTEXT_LENGTH="8192")
    if not ollama_ready():
        with open("/content/ollama.log", "a") as log:
            server = subprocess.Popen(["ollama", "serve"], env=env, stdout=log, stderr=log)
        for _ in range(60):
            if ollama_ready():
                break
            time.sleep(1)
        else:
            raise RuntimeError("起動できません。/content/ollama.log を確認してください。")
    with urllib.request.urlopen(HOST + "/api/tags", timeout=5) as response:
        installed = {item["name"] for item in json.load(response)["models"]}
    models = [args.model]
    if args.search_mode == "hybrid":
        models.append(args.embed_model)
    for name in models:
        if name not in installed and name + ":latest" not in installed:
            print("モデルを取得中", name, flush=True)
            subprocess.run(["ollama", "pull", name], env=env, check=True)''')

    step("9　業務に質問 ／ 書類を審査", """質問は業務の選択を省略すると全資料を検索します。審査では業務と指示書・申請書類をそれぞれ選択します。
端末から追加した書類は Drive に保存しません。業務を変更すると書類選択がリセットされます。
新しい業務や書類を追加したときはこのセルを再実行してください。""",
         Path(__file__).with_name("colab_ui.py.txt").read_text(encoding="utf-8-sig"))

    OUT.mkdir(exist_ok=True)
    notebook = dict(nbformat=4, nbformat_minor=0, cells=cells, metadata={
        "kernelspec": {"name": "python3", "display_name": "Python 3", "language": "python"},
        "colab": {"name": "local_rag.ipynb", "provenance": []},
    })
    (OUT / "local_rag.ipynb").write_text(json.dumps(notebook, ensure_ascii=False, indent=1), encoding="utf-8")
    with ZipFile(OUT / "kinzoku_md.zip", "w", ZIP_DEFLATED) as archive:
        for path in local_rag.find_source_files(local_rag.DATA_DIR / "rag_sources/kinzoku/md"):
            if path.suffix.lower() == ".md":
                archive.write(path, path.name)


if __name__ == "__main__":
    build()
