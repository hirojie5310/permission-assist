from __future__ import annotations

import re
import subprocess
import tempfile
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

from bs4 import BeautifulSoup
from bs4.element import Tag


ROOT = Path(__file__).resolve().parents[1]
BASE_DIR = ROOT / "data" / "rag_sources" / "kinzoku"
PDF_DIR = BASE_DIR / "pdf"
MD_DIR = BASE_DIR / "md"


PDF_SOURCES = [
    (
        "npa_law_outline_youkou.pdf",
        "https://www.npa.go.jp/laws/kaisei/02_youkou_kinzokutou.pdf",
        "盗難特定金属製物品の処分の防止等に関する法律（令和7年法律第75号）法律要綱",
    ),
    (
        "mie_law_overview.pdf",
        "https://www.police.pref.mie.jp/pdf/kizoku_bousi.pdf",
        "三重県警察 金属盗対策法（概要）",
    ),
    (
        "mie_npa_leaflet.pdf",
        "https://www.police.pref.mie.jp/pdf/kizoku_satukouhou.pdf",
        "三重県警察掲載 警察庁広報チラシ",
    ),
    (
        "mie_tool_regulation_leaflet_en.pdf",
        "https://www.police.pref.mie.jp/pdf/kizoku_bousienglish.pdf",
        "三重県警察掲載 犯行用具規制の概要チラシ",
    ),
    (
        "mie_todokede_kojin_example.pdf",
        "https://www.police.pref.mie.jp/pdf/eigyokaisi_kojin.pdf",
        "届出書（様式）個人 記載例",
    ),
    (
        "mie_todokede_hojin_example.pdf",
        "https://www.police.pref.mie.jp/pdf/eigyokaisi_hojin.pdf",
        "届出書（様式）法人 記載例",
    ),
    (
        "mie_haishi_example.pdf",
        "https://www.police.pref.mie.jp/pdf/haisi_kisairei.pdf",
        "営業廃止届出書 記載例",
    ),
    (
        "mie_henkou_example.pdf",
        "https://www.police.pref.mie.jp/pdf/henkou_kisairei.pdf",
        "届出事項変更届出書 記載例",
    ),
    (
        "npa_report_main.pdf",
        "https://www.npa.go.jp/bureau/safetylife/scrap/report.pdf",
        "金属盗対策に関する検討会報告書（本文）",
    ),
    (
        "npa_report_summary.pdf",
        "https://www.npa.go.jp/bureau/safetylife/scrap/summary.pdf",
        "金属盗対策に関する検討会報告書（概要）",
    ),
]


LOCAL_MD_SOURCES = [
    {
        "filename": "盗難特定金属製物品の処分の防止等に関する法律等の解釈運用基準（茨城）.md",
        "source_url": "https://www.pref.ibaraki.jp/kenkei/a06_shinsei/metal/documents/metal-standard.pdf",
        "title": "茨城県警察 解釈運用基準",
    },
]


HTML_SOURCES = [
    {
        "filename": "npa_scrap_overview.md",
        "url": "https://www.npa.go.jp/bureau/safetylife/scrap/scrap.html",
        "title": "警察庁 金属盗対策",
        "kind": "html",
    },
    {
        "filename": "egov_houhonbun.md",
        "url": "https://laws.e-gov.go.jp/law/507AC0000000075",
        "title": "盗難特定金属製物品の処分の防止等に関する法律（e-Gov）",
        "kind": "egov",
        "api_url": "https://laws.e-gov.go.jp/api/1/lawdata/507AC0000000075",
    },
    {
        "filename": "egov_seikorei.md",
        "url": "https://laws.e-gov.go.jp/law/507CO0000000301",
        "title": "施行令（e-Gov）",
        "kind": "egov",
        "api_url": "https://laws.e-gov.go.jp/api/1/lawdata/507CO0000000301",
    },
    {
        "filename": "egov_shikoukisoku.md",
        "url": "https://laws.e-gov.go.jp/law/508M60400000008",
        "title": "施行規則（e-Gov）",
        "kind": "egov",
        "api_url": "https://laws.e-gov.go.jp/api/1/lawdata/508M60400000008",
    },
    {
        "filename": "mie_kinzoku_bousi.md",
        "preserve_existing": True,
        "url": "https://www.police.pref.mie.jp/information/kinzoku_bousi.html",
        "title": "三重県警察 各種手続き 金属盗対策法について",
        "kind": "html",
    },
]


def fetch_bytes(url: str) -> bytes:
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0",
        },
    )
    with urllib.request.urlopen(request) as response:
        return response.read()


def clean_text(text: str) -> str:
    text = text.replace("\xa0", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def absolutize(url: str, href: str) -> str:
    return urllib.parse.urljoin(url, href)


def prepare_html_fragment(main: Tag, base_url: str) -> str:
    fragment = BeautifulSoup(str(main), "html.parser")

    for tag in fragment.find_all(["div", "section", "span"]):
        tag.unwrap()

    for anchor in fragment.find_all("a", href=True):
        href = anchor.get("href")
        if isinstance(href, str):
            anchor["href"] = absolutize(base_url, href)
        for attr in ["class", "target", "rel"]:
            anchor.attrs.pop(attr, None)

    for image in fragment.find_all("img", src=True):
        src = image.get("src")
        if isinstance(src, str):
            image["src"] = absolutize(base_url, src)
        for attr in ["class", "style", "width", "height"]:
            image.attrs.pop(attr, None)

    for tag in fragment.find_all(True):
        for attr in ["class", "style", "id", "target"]:
            tag.attrs.pop(attr, None)

    return str(fragment)


def html_fragment_to_markdown(fragment_html: str) -> str:
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".html", delete=False) as temp:
        temp.write(fragment_html)
        temp_path = Path(temp.name)

    try:
        result = subprocess.run(
            ["pandoc", "-f", "html", "-t", "gfm", str(temp_path)],
            check=True,
            capture_output=True,
            text=True,
        )
    finally:
        temp_path.unlink(missing_ok=True)

    return result.stdout.strip()


def html_to_markdown(title: str, url: str, html: str) -> str:
    soup = BeautifulSoup(html, "html.parser")

    if "npa.go.jp" in url:
        main = soup.select_one("article.contBlock")
    elif "police.pref.mie.jp" in url:
        main = soup.select_one("#content-detail")
    else:
        main = soup

    if main is None:
        raise RuntimeError(f"本文抽出に失敗しました: {url}")

    fragment_html = prepare_html_fragment(main, url)
    markdown_body = html_fragment_to_markdown(fragment_html)

    body_lines = [f"# {title}", "", f"- Source: {url}", ""]
    if markdown_body:
        body_lines.append(markdown_body)

    text = "\n".join(body_lines)
    text = re.sub(r"\n{3,}", "\n\n", text).strip() + "\n"
    return text


def sentence_text(node: ET.Element | None) -> str:
    if node is None:
        return ""
    parts = [text.strip() for text in node.itertext() if text.strip()]
    return "".join(parts)


def append_law_children(node: ET.Element, lines: list[str], depth: int = 0) -> None:
    for child in node:
        tag = child.tag

        if tag == "Article":
            title = sentence_text(child.find("ArticleTitle")) if child.find("ArticleTitle") is not None else ""
            caption = sentence_text(child.find("ArticleCaption")) if child.find("ArticleCaption") is not None else ""
            if title:
                lines.append(f"## {title}")
                lines.append("")
            if caption:
                lines.append(caption)
                lines.append("")
            append_law_children(child, lines, depth)
            continue

        if tag in {"MainProvision", "AppdxTable", "AppdxNote", "AppdxStyle", "Appdx"}:
            append_law_children(child, lines, depth)
            continue

        if tag == "Paragraph":
            number = sentence_text(child.find("ParagraphNum")) if child.find("ParagraphNum") is not None else ""
            caption = sentence_text(child.find("ParagraphCaption")) if child.find("ParagraphCaption") is not None else ""
            if caption:
                lines.append(f"### {caption}")
                lines.append("")
            paragraph_sentence = child.find("ParagraphSentence")
            if paragraph_sentence is not None:
                text = sentence_text(paragraph_sentence)
                if number:
                    text = f"{number} {text}"
                if text:
                    lines.append(text)
                    lines.append("")
            append_law_children(child, lines, depth)
            continue

        if re.fullmatch(r"(Item|Subitem[1-9]|Subitem10)", tag):
            title_node_name = f"{tag}Title"
            sentence_node_name = f"{tag}Sentence"
            item_title = sentence_text(child.find(title_node_name)) if child.find(title_node_name) is not None else ""
            sentence = child.find(sentence_node_name)
            columns = child.findall(f"{sentence_node_name}/Column")
            item_sentence = "　".join(map(sentence_text, columns)) if columns else sentence_text(sentence)
            prefix = "  " * depth + "- "
            content = " ".join(part for part in [item_title, item_sentence] if part).strip()
            if content:
                lines.append(f"{prefix}{content}")
            append_law_children(child, lines, depth + 1)
            continue

        if tag == "Table":
            lines.append("### 表")
            lines.append("")
            append_law_children(child, lines, depth)
            continue

        if tag in {"TableRow", "TableHeaderRow", "TableStruct"}:
            append_law_children(child, lines, depth)
            continue

        if tag in {"TableHeaderColumn", "TableColumn"}:
            text = sentence_text(child)
            if text:
                prefix = "  " * depth + "- "
                lines.append(f"{prefix}{text}")
            continue

        if tag in {"TableColumn", "Part", "Chapter", "Section", "Subsection", "Division", "SupplProvision"}:
            label = ""
            for label_tag in [
                "PartTitle",
                "ChapterTitle",
                "SectionTitle",
                "SubsectionTitle",
                "DivisionTitle",
                "SupplProvisionLabel",
            ]:
                label_node = child.find(label_tag)
                if label_node is not None:
                    label = sentence_text(label_node)
                    break
            if label:
                lines.append(f"## {label}")
                lines.append("")
            append_law_children(child, lines, depth)
            continue

    if lines and lines[-1] != "":
        lines.append("")


def egov_xml_to_markdown(title: str, url: str, xml_text: str) -> str:
    root = ET.fromstring(xml_text)
    law = root.find(".//Law")
    if law is None:
        raise RuntimeError(f"法令XMLの解析に失敗しました: {url}")

    law_num_node = law.find("./LawNum")
    law_num = sentence_text(law_num_node) if law_num_node is not None else ""
    law_title = sentence_text(law.find(".//LawTitle")) if law.find(".//LawTitle") is not None else title
    enact_statement = sentence_text(law.find(".//EnactStatement")) if law.find(".//EnactStatement") is not None else ""

    lines = [
        f"# {law_title}",
        "",
        f"- Source: {url}",
    ]
    if law_num:
        lines.append(f"- Law Number: {law_num}")
    lines.append("")

    if enact_statement:
        lines.append(enact_statement)
        lines.append("")

    law_body = law.find("LawBody")
    if law_body is None:
        raise RuntimeError(f"法令本文が見つかりませんでした: {url}")

    append_law_children(law_body, lines)
    return "\n".join(lines).strip() + "\n"


def normalize_pdf_text(text: str) -> str:
    text = text.replace("\f", "\n\n")
    text = re.sub(r"(?m)^[ \t]*- +\d+ +-[ \t]*$", "", text)
    text = re.sub(r"(?m)^[ \t]*\d+[ \t]*$", "", text)
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    lines = text.strip().splitlines()
    return reflow_pdf_lines(lines)


def is_pdf_heading(line: str) -> bool:
    stripped = line.strip()
    if not stripped:
        return False
    return bool(
        re.match(r"^(目次|第[０-９0-9一二三四五六七八九十]+)", stripped)
        or re.match(r"^[0-9０-９]+[\s　]+", stripped)
        or re.match(r"^\([0-9０-９]+\)", stripped)
        or re.match(r"^[ア-ン]\s+", stripped)
        or re.match(r"^[○●]", stripped)
        or re.match(r"^(別添|別紙|別記様式第[０-９0-9]+号|備考)$", stripped)
        or stripped.endswith("解釈運用基準")
    )


def reflow_pdf_lines(lines: list[str]) -> str:
    out: list[str] = []
    buffer: list[str] = []

    def flush_buffer() -> None:
        nonlocal buffer
        if buffer:
            out.append("".join(part.strip() for part in buffer))
            buffer = []

    for raw_line in lines:
        line = raw_line.rstrip()
        stripped = line.strip()

        if not stripped:
            flush_buffer()
            if out and out[-1] != "":
                out.append("")
            continue

        if is_pdf_heading(line):
            flush_buffer()
            out.append(stripped)
            continue

        if buffer:
            buffer.append(stripped)
        else:
            buffer = [stripped]

    flush_buffer()
    out = postprocess_reflowed_lines(out)
    text = "\n".join(out)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def postprocess_reflowed_lines(lines: list[str]) -> list[str]:
    merged: list[str] = []
    i = 0

    while i < len(lines):
        line = lines[i]

        if (
            line
            and i + 2 < len(lines)
            and lines[i + 1] == ""
            and lines[i + 2]
            and not is_pdf_heading(lines[i + 2])
            and not line.endswith(("。", "）", "」", "』", "】", "："))
            and not re.match(r"^[\(（]?[0-9０-９一二三四五六七八九十]+[\)）]?", line.strip())
        ):
            merged.append(line + lines[i + 2].strip())
            i += 3
            continue

        merged.append(line)
        i += 1

    return merged


def pdf_to_markdown(title: str, source_url: str, pdf_path: Path, pdf_reference: str | None = None) -> str:
    result = subprocess.run(
        ["pdftotext", "-layout", str(pdf_path), "-"],
        check=True,
        capture_output=True,
        text=True,
    )
    body = normalize_pdf_text(result.stdout)
    lines = [
        f"# {title}",
        "",
        f"- Source: {source_url}",
        "",
    ]
    if pdf_reference:
        lines.insert(3, f"- PDF: {pdf_reference}")
    if body:
        lines.append("```text")
        lines.append(body)
        lines.append("```")
        lines.append("")
    return "\n".join(lines)


def save_pdf(filename: str, url: str) -> None:
    PDF_DIR.mkdir(parents=True, exist_ok=True)
    path = PDF_DIR / filename
    path.write_bytes(fetch_bytes(url))


def save_markdown(filename: str, content: str) -> None:
    MD_DIR.mkdir(parents=True, exist_ok=True)
    path = MD_DIR / filename
    path.write_text(content, encoding="utf-8")


def build_index() -> str:
    lines = [
        "# 金属盗対策 RAGソース",
        "",
        "## PDF",
        "",
    ]
    for filename, url, label in PDF_SOURCES:
        lines.append(f"- [{label}](pdf/{filename})")
        lines.append(f"  - Source: {url}")
    lines.extend(["", "## Markdown", ""])
    for source in LOCAL_MD_SOURCES:
        lines.append(f"- [{source['title']}](md/{source['filename']})")
        lines.append(f"  - Source: {source['source_url']}")
    for source in HTML_SOURCES:
        lines.append(f"- [{source['title']}](md/{source['filename']})")
        lines.append(f"  - Source: {source['url']}")
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    for filename, url, _label in PDF_SOURCES:
        save_pdf(filename, url)

    for source in HTML_SOURCES:
        if source.get("preserve_existing") and (MD_DIR / source["filename"]).is_file():
            # Keep the manually structured headings and table.
            continue
        if source["kind"] == "html":
            html = fetch_bytes(source["url"]).decode("utf-8", errors="ignore")
            content = html_to_markdown(source["title"], source["url"], html)
        else:
            xml_text = fetch_bytes(source["api_url"]).decode("utf-8", errors="ignore")
            content = egov_xml_to_markdown(source["title"], source["url"], xml_text)
        save_markdown(source["filename"], content)

    (BASE_DIR / "README.md").write_text(build_index(), encoding="utf-8")


if __name__ == "__main__":
    main()
