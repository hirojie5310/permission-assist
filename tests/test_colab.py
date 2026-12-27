import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from scripts import build_colab


class ColabTests(unittest.TestCase):
    def test_standalone_notebook(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            with patch.object(build_colab, "OUT", root):
                build_colab.build()
            notebook = json.loads((root / "local_rag.ipynb").read_text(encoding="utf8"))
            cells = [compile("".join(c["source"]), "colab", "exec")
                     for c in notebook["cells"] if c["cell_type"] == "code"]
            data = root / "data"
            checks = root / "checks"
            for business in ("a", "b"):
                folder = data / "rag_sources" / business
                folder.mkdir(parents=True)
                (folder / "rule.md").write_text("届出には氏名が必要です。", encoding="utf8")
                for role in ("instructions", "submissions"):
                    folder = checks / business / role
                    folder.mkdir(parents=True)
                    (folder / "file.txt").write_text(role + " 氏名", encoding="utf8")
            ns = dict(ROOT=root, DATA_DIR=data, CHECKS=checks, DEFAULT_DB_PATH=root / "index.db")
            # Skip the Drive mount and widget display. Run all intermediate cells in order.
            with patch("subprocess.run"):
                for cell in cells[1:-1]:
                    exec(cell, ns)
            ns["ask_ollama"] = lambda *args, **kwargs: "回答"
            common = dict(model="test", topK=2, keyword=True, businesses=["a"])
            for request in [dict(mode="ask", question="氏名"),
                            dict(mode="review", instructions=["a/instructions/file.txt"],
                                 notices=["a/submissions/file.txt"])]:
                args = ns["input_args"](dict(common, **request))
                answer, hits = ns["run_command"](args, console=False)
                self.assertEqual(answer, "回答")
                self.assertEqual([hit["path"] for hit in hits], ["data/rag_sources/a/rule.md"])
