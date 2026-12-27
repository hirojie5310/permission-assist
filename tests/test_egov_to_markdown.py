import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import egov_to_markdown as egov


URL = "https://laws.e-gov.go.jp/law/507AC0000000075"
XML = """<DataRoot><Law><LawNum>法律第一号</LawNum><LawBody>
<LawTitle>試験法</LawTitle><MainProvision><Chapter><Article>
<ArticleTitle>第一条</ArticleTitle><Paragraph>
<ParagraphSentence><Sentence>本文</Sentence></ParagraphSentence>
<Item><ItemTitle>一</ItemTitle><ItemSentence>
<Column><Sentence>用語</Sentence></Column><Column><Sentence>説明</Sentence></Column>
</ItemSentence><Subitem1><Subitem1Title>イ</Subitem1Title>
<Subitem1Sentence><Sentence>詳細</Sentence></Subitem1Sentence></Subitem1></Item>
</Paragraph></Article></Chapter></MainProvision></LawBody></Law></DataRoot>"""


class ConversionTests(unittest.TestCase):
    @patch.object(egov, "fetch_bytes", return_value=XML.encode())
    def test_convert(self, fetch):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "md" / "law.md"
            egov.convert(URL + "#Mp-At_1", path)
            result = path.read_text(encoding="utf-8")
        fetch.assert_called_once_with("https://laws.e-gov.go.jp/api/1/lawdata/507AC0000000075")
        self.assertIn(f"# 試験法\n\n- Source: {URL}\n- Law Number: 法律第一号", result)
        self.assertIn("## 第一条\n\n本文\n\n- 一 用語　説明\n  - イ 詳細", result)

    @patch.object(egov, "fetch_bytes")
    def test_invalid_url(self, fetch):
        for url in (URL.replace("laws.e-gov.go.jp", "example.org"), URL + "?date=20200101"):
            with self.assertRaises(ValueError):
                egov.convert(url)
        fetch.assert_not_called()

    @patch.object(egov, "fetch_bytes", return_value=b"<DataRoot/>")
    def test_missing_law_preserves_file(self, fetch):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "existing.md"
            path.write_bytes(b"original")
            with self.assertRaises(RuntimeError):
                egov.convert(URL, path)
            self.assertEqual(path.read_bytes(), b"original")
