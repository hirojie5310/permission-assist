import io
import json
import os
import sqlite3
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from scripts import local_rag


START_NOTICE = """\
開始届出
届出内容
- 届出年月日: （空欄）
- 営業を開始しようとする年月日: 2026/09/01
"""

ABOLITION_NOTICE = """\
廃止届出
届出内容
- 届出年月日: 2026/08/06
- 廃止年月日: 2026/08/01
- 届出番号等: （空欄）
"""


class FakeResponse:
    def __init__(self, answer: str = "確認結果です。根拠に基づいて要確認事項を示します。") -> None:
        self.answer = answer

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        return False

    def read(self) -> bytes:
        return json.dumps({"message": {"content": self.answer}}, ensure_ascii=False).encode("utf-8")


class AskInputTests(unittest.TestCase):
    def parse_question(self, *args):
        with patch("sys.argv", ["local_rag.py", "ask", *args]):
            return local_rag.parse_args().question

    def test_direct_question(self):
        self.assertEqual(self.parse_question("質問文"), "質問文")

    def test_top_k_settings(self):
        with patch.dict(os.environ):
            os.environ.pop("RAG_TOP_K", None)
            with patch("sys.argv", ["local_rag.py", "ask", "質問"]):
                self.assertEqual(local_rag.parse_args().top_k, 8)
                os.environ["RAG_TOP_K"] = "5"
                self.assertEqual(local_rag.parse_args().top_k, 5)
            with patch("sys.argv", ["local_rag.py", "ask", "質問", "--top-k", "3"]):
                self.assertEqual(local_rag.parse_args().top_k, 3)

    def test_invalid_top_k(self):
        for value in ("0", "-1", "1.5"):
            with self.subTest(value=value), patch("sys.stderr"), self.assertRaises(SystemExit):
                self.parse_question("質問", "--top-k", value)

    def test_separate_files(self):
        with TemporaryDirectory() as directory:
            instructions = Path(directory) / "指示.txt"
            notice = Path(directory) / "申請.txt"
            instructions.write_text("確認してください。\n", encoding="utf-8-sig")
            for content in (START_NOTICE, ABOLITION_NOTICE):
                notice.write_text(content, encoding="utf-8")
                question = self.parse_question(
                    "--notice-file", str(notice), "--instructions-file", str(instructions)
                )
                self.assertEqual(question.instructions, [("指示.txt", "確認してください。")])
                self.assertEqual(question.notices, [("申請.txt", content.strip())])

    def test_review_multiple_files_without_notice_markers(self):
        with TemporaryDirectory() as directory:
            paths = [Path(directory) / f"{i}.txt" for i in range(4)]
            texts = ["施設利用料を確認", "回答は表形式", "会議室利用申請", "利用時間 2時間"]
            for path, text in zip(paths, texts):
                path.write_text(text, encoding="utf-8")
            request = self.parse_question("--instruction-files", *map(str, paths[:2]),
                                          "--notice-files", str(paths[2]), "--notice-files", str(paths[3]))
            self.assertEqual(local_rag.build_search_queries(request), texts)
            prompt = local_rag.build_user_prompt(request, "利用規程")
            self.assertIn("[審査指示書 2 | 1.txt]\n回答は表形式", prompt)
            self.assertIn("[申請書 2 | 3.txt]\n利用時間 2時間", prompt)
            self.assertIn("[RAGコンテキスト]\n利用規程", prompt)
            self.assertNotIn("開始届出", prompt)
            with self.assertRaises(ValueError):
                local_rag.read_review_files(paths[:2], paths[1:])

    def test_invalid_input_combinations(self):
        for args in ([], ["--notice-file", "n"], ["--instructions-file", "i"],
                     ["質問", "--instructions-file", "i", "--notice-file", "n"]):
            with self.subTest(args=args), patch("sys.stderr"), self.assertRaises(SystemExit):
                self.parse_question(*args)


class IncrementalIndexTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "sources"
        self.db = Path(tmp.name) / "custom.db"
        self.a = self.root / "alpha" / "md" / "policy.md"
        self.b = self.root / "alpha2" / "policy.md"
        for path, text in [(self.a, "deadline 会議室"), (self.b, "deadline 会議室 会議室")]:
            path.parent.mkdir(parents=True)
            path.write_text(text, encoding="utf8")
        for name in ("stdout", "stderr"):
            stream = patch("sys." + name, new_callable=io.StringIO)
            stream.start()
            self.addCleanup(stream.stop)

    def run_cli(self, *args):
        with patch("sys.argv", ["local_rag.py", *args, "--db", str(self.db)]):
            local_rag.main()

    @patch("scripts.local_rag.embed_texts", side_effect=lambda h, m, texts, t: [[1, 0] for _ in texts])
    def test_incremental_embedding_status_and_deletion(self, embed):
        self.run_cli("status", "--data-dir", str(self.root))
        self.assertFalse(self.db.exists())
        self.run_cli("update", "--data-dir", str(self.root))
        self.assertEqual(len(embed.call_args.args[2]), 2)
        embed.reset_mock()
        self.run_cli("update")
        embed.assert_not_called()
        self.a.write_text("xyzzy", encoding="utf8")
        self.b.unlink()
        self.run_cli("status")
        import sys
        self.assertIn("変更  ", sys.stdout.getvalue())
        self.assertIn("削除  ", sys.stdout.getvalue())
        embed.assert_not_called()
        self.run_cli("update")
        self.assertEqual(embed.call_args.args[2], ["xyzzy"])
        conn = sqlite3.connect(self.db)
        self.addCleanup(conn.close)
        for table in ("documents", "chunks", "chunks_fts", "embeddings", "source_files"):
            self.assertEqual(conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0], 1)
        self.assertEqual(local_rag.search_chunks(conn, "deadline", 3), [])

    def test_scope_before_limit(self):
        self.run_cli("update", "--data-dir", str(self.root), "--search-mode", "keyword")
        conn = sqlite3.connect(self.db)
        self.addCleanup(conn.close)
        with patch.object(local_rag, "embed_texts", return_value=[[1, 0], [0, 1]]):
            local_rag.index_embeddings(conn, "", "model", 1)
        with patch.object(local_rag, "embed_texts", return_value=[[0, 1]]):
            for q in ("deadline", "会議室", "unmatched"):
                hits = local_rag.search_chunks(conn, q, 5, businesses=["alpha"], embed_model="model")
                self.assertEqual([h["content"] for h in hits], ["deadline 会議室"])
                self.assertIn("vector_rank", hits[0])
                if q != "unmatched":
                    self.assertIn("keyword_rank", hits[0])
        self.assertEqual(len(local_rag.search_chunks(conn, "deadline", 5, businesses=["alpha", "alpha2"])), 2)
        with self.assertRaises(ValueError):
            local_rag.search_chunks(conn, "deadline", 5, businesses=["unknown"])

    @patch("scripts.local_rag.ask_ollama", return_value="確認")
    def test_auto_update_and_opt_out(self, ask):
        args = ("ask", "deadline", "--search-mode", "keyword")
        self.run_cli(*args, "--data-dir", str(self.root))
        self.assertIn("会議室", ask.call_args.args[3])
        self.a.write_text("deadline revised", encoding="utf8")
        self.run_cli(*args, "--no-auto-update")
        self.assertNotIn("revised", ask.call_args.args[3])
        self.run_cli(*args)
        self.assertIn("revised", ask.call_args.args[3])

    def test_failed_update_rolls_back(self):
        local_rag.sync_index(self.db, self.root)
        self.a.unlink()
        self.b.write_text("changed", encoding="utf8")
        with patch.object(local_rag, "read_markdown", side_effect=OSError), self.assertRaises(OSError):
            local_rag.sync_index(self.db)
        conn = sqlite3.connect(self.db)
        self.addCleanup(conn.close)
        self.assertEqual(len(local_rag.search_chunks(conn, "deadline", 5)), 2)
        with self.assertRaises(ValueError):
            local_rag.sync_index(self.db, self.b.parent)


class HybridSearchTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        local_rag.init_db(self.db)
        local_rag.store_document(self.db, [
            local_rag.Chunk("a.md", "md", 1, "deadline", heading_path="期限"),
            local_rag.Chunk("a.md", "md", 2, "closure", heading_path="廃止"),
        ], "")
        self.db.commit()

    def index(self):
        with patch.object(local_rag, "embed_texts", return_value=[[3, 4], [1, 0]]), patch("sys.stdout"):
            local_rag.index_embeddings(self.db, "host", "test", 5)

    def test_cosine_metadata_and_fusion_before_top_k(self):
        self.index()
        with patch.object(local_rag, "embed_texts", return_value=[[1, 0]]):
            hit, = local_rag.search_chunks(self.db, "unmatched", 1, embed_model="test")
            self.assertEqual(hit["heading_path"], "廃止")
            hit, = local_rag.search_chunks(self.db, "deadline", 1, embed_model="test")
            self.assertEqual((hit["keyword_rank"], hit["vector_rank"]), ("1", "2"))
            self.assertAlmostEqual(float(hit["score"]), 1/61 + 1/62)

    def test_each_input_searches_both_indexes(self):
        self.index()
        review = local_rag.ReviewRequest([("policy", "deadline")], [("form", "closure")])
        with patch.object(local_rag, "embed_texts", return_value=[[0, 1], [1, 0]]) as embed:
            hits = local_rag.search_chunks(self.db, review, 2, embed_model="test")
            self.assertEqual(embed.call_args.args[2], ["deadline", "closure"])
            self.assertEqual({h["content"] for h in hits}, {"deadline", "closure"})
            self.assertTrue(all("keyword_rank" in h and "vector_rank" in h for h in hits))

    def test_fallback_preserves_keyword_results(self):
        expected = local_rag.search_chunks(self.db, "deadline", 2)
        with patch.object(local_rag, "embed_texts", side_effect=OSError), patch("sys.stderr"):
            self.assertEqual(local_rag.search_chunks(self.db, "deadline", 2, embed_model="test"), expected)
        self.index()
        with patch("sys.stderr"), patch.object(local_rag, "embed_texts", side_effect=OSError) as embed:
            self.assertEqual(local_rag.search_chunks(self.db, "deadline", 2, embed_model="other"), expected)
            embed.assert_not_called()
            self.assertEqual(local_rag.search_chunks(self.db, "deadline", 2, embed_model="test"), expected)
            embed.assert_called_once()

    def test_failed_refresh_preserves_previous_vectors(self):
        self.index()
        with patch.object(local_rag, "embed_texts", side_effect=OSError), self.assertRaises(OSError):
            local_rag.index_embeddings(self.db, "host", "new", 5)
        self.assertEqual(self.db.execute("SELECT model, count(*) FROM embeddings GROUP BY model").fetchall(),
                         [("test", 2)])

    def test_invalid_vectors(self):
        for values in ([], [0, 0], [float("nan")], ["bad"]):
            with self.assertRaises(ValueError):
                local_rag.unit_vector(values)


class ContextOutputTests(unittest.TestCase):
    def test_only_console_content_is_shortened(self):
        chunks = [
            dict(path="a.md", file_type="md", chunk_index="1", content="例\n  " + "文" * 23 + "続き"),
            dict(path="b.md", file_type="md", chunk_index="2", content="短い本文"),
        ]
        with TemporaryDirectory() as directory, patch.object(local_rag, "ROOT", Path(directory)):
            with patch.object(local_rag, "search_chunks", return_value=chunks), \
                 patch.object(local_rag, "ask_ollama", return_value="回答") as ask, \
                 patch("sys.stdout", new_callable=io.StringIO) as console:
                db = Path(directory) / "test.db"
                db.touch()
                local_rag.ask_question(db, "", "", START_NOTICE, 2, True, "ja")
            context = local_rag.build_context(chunks)
            self.assertEqual(ask.call_args.args[3], context)
            saved, = (Path(directory) / "outputs").glob("retrieved_context_*.txt")
            self.assertEqual(saved.read_text(encoding="utf-8"), f"=== Retrieved Context ===\n{context}\n")
            output = console.getvalue()
            self.assertIn("content: 例 " + "文" * 23 + "…", output)
            self.assertNotIn("続き", output)
            self.assertIn("content: 短い本文\n", output)
            self.assertIn(str(saved), output)


class ArticleChunkTests(unittest.TestCase):
    def test_articles_ignore_size_and_overlap(self):
        first = "# 法律\n\n## 第一章　総則\n\n## 第一条\n\n（目的）\n\n" + "本文" * 800
        second = "## 第一条の二\n\n第二条を参照。\n\n２ 第二項"
        third = "## 第二章\n\n## 第二条\n\n規定"
        text = "\n\n".join([first, second, third])
        chunks = local_rag.chunk_text(local_rag.ROOT / "law.md", "md", text, 1200, 150)
        self.assertEqual([c.content for c in chunks], [
            first[first.index("## 第一条"):], second, "## 第二条\n\n規定",
        ])
        self.assertEqual([c.chapter for c in chunks], ["第一章　総則", "第一章　総則", "第二章"])
        self.assertEqual([c.chunk_index for c in chunks], [0, 1, 2])

    def test_supplements(self):
        text = "## 第一条\n本則\n\n## 附　則\n\n## 第一条\n施行日\n\n## 第二条\n経過措置\n\n## 附則\n改正"
        self.assertEqual(local_rag.split_legal_articles(text), [
            ("## 第一条\n本則", "本則", ""), ("## 第一条\n施行日", "附則", ""),
            ("## 第二条\n経過措置", "附則", ""), ("改正", "附則", ""),
        ])

    def test_metadata_is_only_attached_after_search(self):
        text = """# テスト法
- Source: https://example.org/metadataonly
- Law Number: テスト法律第一号
- Effective Date: 2026-06-01

## 第一章　総則
## 第一条
目的
## 第二条
届出 sampleword
## 附　則
## 第一条
施行期日
"""
        conn = sqlite3.connect(":memory:")
        self.addCleanup(conn.close)
        local_rag.init_db(conn)
        chunks = local_rag.chunk_text(local_rag.ROOT / "law.md", "md", text, 1200, 150)
        local_rag.store_document(conn, chunks, text)
        for table in ("chunks", "chunks_fts"):
            self.assertEqual(conn.execute(f"SELECT content FROM {table} WHERE chunk_index=0").fetchone()[0],
                             "## 第一条\n目的")
        self.assertEqual(local_rag.search_chunks(conn, "metadataonly", 5), [])
        for query in ("sampleword", "届出"):
            hits = local_rag.search_chunks(conn, query, 1)
            context = local_rag.build_context(hits)
            for line in ("法令名: テスト法", "法令番号: テスト法律第一号", "施行日: 2026-06-01",
                         "出典URL: https://example.org/metadataonly", "区分: 本則", "章: 第一章　総則",
                         "content:\n## 第二条\n届出 sampleword"):
                self.assertIn(line, context)
        supplemental = local_rag.build_context(local_rag.search_chunks(conn, "施行期日", 1))
        self.assertIn("区分: 附則", supplemental)
        self.assertNotIn("章:", supplemental)

    def test_general_markdown_keeps_character_overlap(self):
        chunks = local_rag.chunk_text(local_rag.ROOT / "guide.md", "md", "第一条を参照。", 4, 1)
        self.assertEqual([c.content for c in chunks], ["第一条を", "を参照。"])


class MarkdownSectionTests(unittest.TestCase):
    def test_heading_hierarchy_and_context(self):
        text = """# 資料名サンプル

- Source: [資料](https://example.org/guide)

前書き

## 手続
### 開始
#### 添付資料
住民票を提出。

補足事項。

### 廃止
届出書を提出。

## 付録
様式"""
        chunks = local_rag.chunk_text(local_rag.ROOT / "guide.md", "md", text, 5, 2)
        self.assertEqual([c.heading_path for c in chunks],
                         ["", "手続 > 開始 > 添付資料", "手続 > 廃止", "付録"])
        self.assertEqual(chunks[1].content, "住民票を提出。\n\n補足事項。")
        conn = sqlite3.connect(":memory:")
        self.addCleanup(conn.close)
        local_rag.init_db(conn)
        local_rag.store_document(conn, chunks, text)
        self.assertEqual(local_rag.search_chunks(conn, "添付資料", 3), [])
        result = local_rag.search_chunks(conn, "住民票", 1)
        context = local_rag.build_context(result)
        self.assertIn("資料名: 資料名サンプル", context)
        self.assertIn("出典URL: https://example.org/guide", context)
        self.assertIn("見出し: 手続 > 開始 > 添付資料", context)
        self.assertNotIn("法令名:", context)

    def test_anchors_and_fenced_code(self):
        text = """# 資料
- Source: https://example.org/test.pdf
## 本文
<a id="s1"></a>
###### 詳細
~~~
## 見出しではない
~~~"""
        chunk, = local_rag.chunk_text(local_rag.ROOT / "guide.md", "md", text, 20, 2)
        self.assertEqual(chunk.source_url, "https://example.org/test.pdf")
        self.assertEqual(chunk.heading_path, "本文 > 詳細")
        self.assertEqual(chunk.content, "~~~\n## 見出しではない\n~~~")


class SearchTests(unittest.TestCase):
    def test_japanese_titles_with_other_fts_hits(self):
        conn = sqlite3.connect(":memory:")
        self.addCleanup(conn.close)
        local_rag.init_db(conn)
        for title in (
            "金属盗対策に関する検討会報告書",
            "盗難特定金属製物品の処分の防止等に関する法律等の解釈運用基準（茨城）",
        ):
            with self.subTest(title=title):
                path = title + ".md"
                sources = (
                    ("other.md", local_rag.extract_root_terms(title)[0]),
                    (path, title.removesuffix("（茨城）") + "の概要"),
                )
                for name, content in sources:
                    doc = conn.execute("INSERT INTO documents(path, file_type) VALUES (?, 'md')", (name,))
                    conn.execute("INSERT INTO chunks(document_id, chunk_index, content) VALUES (?, 0, ?)", (doc.lastrowid, content))
                    conn.execute("INSERT INTO chunks_fts VALUES (?, ?, 'md', 0)", (content, name))
                results = local_rag.search_chunks(conn, title, 8)
                self.assertEqual(results[0]["path"], path)


class ReviewEngineTests(unittest.TestCase):
    @patch("scripts.local_rag.urllib.request.urlopen", return_value=FakeResponse())
    def test_review_without_sources_marks_missing_evidence(self, urlopen):
        request = local_rag.ReviewRequest([("criteria", "対象費用を確認")], [("form", "助成金申請")])
        with TemporaryDirectory() as directory, patch("sys.stderr"), patch("sys.stdout", new_callable=io.StringIO):
            db = Path(directory) / "index.db"
            conn = local_rag.connect_db(db)
            local_rag.init_db(conn)
            conn.close()
            local_rag.ask_question(db, "http://localhost", "model", request, 3, False, "ja", embed_model=None)
        prompt = json.loads(urlopen.call_args.args[0].data)["messages"][1]["content"]
        self.assertIn("根拠不足", prompt)
        self.assertIn("助成金申請", prompt)

    def test_unresolved_placeholders_stop_review(self) -> None:
        with self.assertRaisesRegex(RuntimeError, "未置換のプレースホルダー"):
            local_rag.ensure_no_unresolved_placeholders("開始届出 {{届出年月日}} {{営業所所在地}}")

    def test_only_llm_is_accepted(self):
        for engine in ("rules", "hybrid"):
            with patch("sys.argv", ["local_rag.py", "ask", START_NOTICE, "--review-engine", engine]), patch("sys.stderr"):
                with self.assertRaises(SystemExit):
                    local_rag.parse_args()
        for options in ([], ["--review-engine", "llm"]):
            with patch("sys.argv", ["local_rag.py", "ask", START_NOTICE, *options]):
                self.assertEqual(local_rag.parse_args().review_engine, "llm")

    @patch("scripts.local_rag.urllib.request.urlopen", return_value=FakeResponse("届出を確認しました。"))
    def test_changed_notice_is_sent_with_instructions_and_context(self, urlopen):
        for value in ("2026/08/01", "2026/08/31"):
            question = local_rag.ReviewRequest([("指示", "回答は箇条書きで。")],
                                               [("申請", START_NOTICE.replace("（空欄）", value))])
            result = local_rag.ask_ollama("http://localhost", "model", question, "検索資料")
            self.assertEqual(result, "届出を確認しました。")
            payload = json.loads(urlopen.call_args.args[0].data)
            self.assertNotIn("format", payload)
            self.assertIn("審査指示書", payload["messages"][0]["content"])
            prompt = payload["messages"][1]["content"]
            self.assertIn(question.render(), prompt)
            self.assertIn("検索資料", prompt)
            self.assertIn(f"届出年月日: {value}", prompt)

    @patch("scripts.local_rag.urllib.request.urlopen", return_value=FakeResponse())
    def test_general_question(self, urlopen):
        local_rag.ask_ollama("http://localhost", "model", "一般質問", "資料")
        prompt = json.loads(urlopen.call_args.args[0].data)["messages"][1]["content"]
        self.assertIn("[質問]", prompt)
        self.assertNotIn("[優先確認観点]", prompt)

    @patch("scripts.local_rag.urllib.request.urlopen", side_effect=TimeoutError())
    def test_ollama_timeout_has_actionable_error(self, urlopen) -> None:
        with self.assertRaisesRegex(RuntimeError, "12秒以内に完了しなかった"):
            local_rag.ask_ollama(
                "http://localhost:11434",
                "gemma4:12b",
                "一般的な質問です",
                "RAGコンテキスト",
                timeout_seconds=12,
            )

        self.assertEqual(12, urlopen.call_args.kwargs["timeout"])

    @patch("scripts.local_rag.urllib.request.urlopen", return_value=FakeResponse())
    def test_llm_engine_omits_preliminary_findings(self, urlopen) -> None:
        local_rag.ask_ollama(
            "http://localhost:11434",
            "gemma4:12b",
            START_NOTICE,
            "RAGコンテキスト",
        )

        request = urlopen.call_args.args[0]
        payload = json.loads(request.data.decode("utf-8"))
        self.assertNotIn("形式チェックによる事前チェック結果", payload["messages"][1]["content"])
        self.assertNotIn("届出年月日が未記載です", payload["messages"][1]["content"])

    @patch("scripts.local_rag.urllib.request.urlopen", return_value=FakeResponse())
    def test_abolition_review(self, urlopen) -> None:
        local_rag.ask_ollama(
            "http://localhost:11434",
            "gemma4:12b",
            local_rag.ReviewRequest([("指示", "日付を確認")], [("申請", ABOLITION_NOTICE)]),
            "廃止届出のRAGコンテキスト",
        )

        request = urlopen.call_args.args[0]
        payload = json.loads(request.data.decode("utf-8"))
        self.assertIn("審査指示書", payload["messages"][0]["content"])
        self.assertNotIn("届出番号等が未記載です", payload["messages"][1]["content"])
        self.assertIn(ABOLITION_NOTICE, payload["messages"][1]["content"])


if __name__ == "__main__":
    unittest.main()
