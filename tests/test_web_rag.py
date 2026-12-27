import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from scripts import web_rag as web


class WebRagTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        checks = root / "checks"
        for business in ("alpha", "beta"):
            for role, name in [("instructions", "指示.txt"), ("submissions", "申請.md")]:
                directory = checks / business / role
                directory.mkdir(parents=True)
                (directory / name).write_text("氏名を確認", encoding="utf-8-sig")
            folder = root / "rag_sources" / business
            folder.mkdir(parents=True)
            (folder / "rule.md").write_text("氏名の記載が必要です。", encoding="utf8")
        for module, name, value in [(web, "CHECKS", checks), (web.rag, "DATA_DIR", root),
                                    (web.rag, "DEFAULT_DB_PATH", root / "test.db")]:
            change = patch.object(module, name, value)
            change.start()
            self.addCleanup(change.stop)
        self.data = dict(mode="review", businesses=["alpha"], model="test", topK=2,
                         keyword=True, instructions=["alpha/instructions/指示.txt"],
                         notices=[dict(name="申請.md", text="氏名 テスト")])

    @patch.object(web.rag, "ask_ollama", return_value="回答")
    def test_review_and_question(self, ask):
        self.assertEqual(web.businesses(web.rag.DEFAULT_DB_PATH), ["alpha", "beta"])
        result = web.execute(self.data)
        self.assertEqual(result["answer"], "回答")
        self.assertEqual(len(result["sources"]), 1)
        self.assertIn("alpha", result["sources"][0])
        ref = result["references"][0]
        self.assertEqual(ref["name"], "rule.md")
        self.assertIn(ref["excerpt"], result["sources"][0])
        self.assertEqual(web.preview(dict(role="source", token=ref["token"]))["text"], "氏名の記載が必要です。")
        request = ask.call_args.args[2]
        self.assertEqual(request.instructions, [("指示.txt", "氏名を確認")])
        self.assertEqual(request.notices, [("申請.md", "氏名 テスト")])
        result = web.execute(dict(self.data, mode="ask", businesses=[], question="氏名の記載"))
        self.assertEqual(ask.call_args.args[2], "氏名の記載")
        self.assertEqual(len(result["sources"]), 2)
        self.assertEqual(result["references"], [])

    @patch.object(web.rag, "ask_ollama", return_value="回答")
    def test_review_sources_only_allow_unchanged_hits(self, _):
        ref = web.execute(self.data)["references"][0]
        chunk = dict(path=ref["path"], content="氏名")
        refs = web.review_sources(web.rag.DEFAULT_DB_PATH, [chunk, chunk])
        self.assertEqual(refs[0]["token"], refs[1]["token"])
        self.assertEqual(web.review_sources(web.rag.DEFAULT_DB_PATH, []), [])
        path = web.rag.DATA_DIR / "rag_sources" / "alpha" / "rule.md"
        path.write_text("更新後", encoding="utf8")
        for token in [None, str(path), ref["token"]]:
            with self.assertRaises(ValueError):
                web.preview(dict(role="source", token=token))

    @patch.object(web.urllib.request, "urlopen", side_effect=OSError)
    def test_catalog_by_business_and_role(self, _):
        options = web.options()
        self.assertEqual(options["instructions"], ["alpha/instructions/指示.txt", "beta/instructions/指示.txt"])
        self.assertEqual(options["submissions"], ["alpha/submissions/申請.md", "beta/submissions/申請.md"])
        data = dict(self.data, notices=["beta/submissions/申請.md"], businesses=["alpha", "beta"])
        self.assertEqual(web.review(data).notices, [("申請.md", "氏名を確認")])

    def test_preview(self):
        data = dict(business="alpha", role="instructions", path="alpha/instructions/指示.txt")
        self.assertEqual(web.preview(data), dict(name="指示.txt", text="氏名を確認"))
        notice = dict(data, role="notices", path="alpha/submissions/申請.md")
        self.assertEqual(web.preview(notice)["text"], "氏名を確認")
        for change in [dict(role="notices"), dict(business="beta"), dict(role="../"),
                       dict(path="../other.txt"), dict(path="beta/instructions/指示.txt"),
                       dict(path="alpha/instructions/../../other.txt"), dict(path=None)]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                web.preview(dict(data, **change))
        with patch.object(web, "MAX_BYTES", 1), self.assertRaises(ValueError):
            web.preview(data)

    def test_invalid_requests(self):
        for change in [dict(businesses=[]), dict(businesses=["unknown"]), dict(instructions=[]),
                       dict(notices=["alpha/instructions/指示.txt"]), dict(instructions=["../other.txt"]),
                       dict(instructions=["beta/instructions/指示.txt"]),
                       dict(notices=["beta/submissions/申請.md"]),
                       dict(notices=[dict(name="blank.txt", text=" ")]),
                       dict(mode="ask", question=" "), dict(topK=0)]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                web.execute(dict(self.data, **change))
