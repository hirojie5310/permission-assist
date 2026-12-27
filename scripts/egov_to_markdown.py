from __future__ import annotations

import argparse
import re
import urllib.parse
import xml.etree.ElementTree as ET
from pathlib import Path

if __package__:
    from .fetch_kinzoku_sources import egov_xml_to_markdown, fetch_bytes
else:
    from fetch_kinzoku_sources import egov_xml_to_markdown, fetch_bytes


def convert(url: str, output: Path | None = None) -> Path:
    parsed = urllib.parse.urlsplit(url)
    match = re.fullmatch(r"/(?:law|api/1/lawdata)/([A-Za-z0-9]+)/?", parsed.path)
    if parsed.scheme != "https" or parsed.netloc.lower() != "laws.e-gov.go.jp" or not match:
        raise ValueError("https://laws.e-gov.go.jp/law/法令ID の形式で指定してください。")
    if parsed.query:
        raise ValueError("時点指定などのクエリには対応していません。法令IDまでのURLを指定してください。")

    law_id = match.group(1)
    source = f"https://laws.e-gov.go.jp/law/{law_id}"
    xml = fetch_bytes(f"https://laws.e-gov.go.jp/api/1/lawdata/{law_id}")
    markdown = egov_xml_to_markdown(law_id, source, xml.decode("utf-8"))
    path = output or Path(f"{law_id}.md")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(markdown, encoding="utf-8")
    return path


def main() -> None:
    parser = argparse.ArgumentParser(description="e-Gov 法令検索の法令を Markdown に変換します。")
    parser.add_argument("url", help="e-Gov の法令ページの URL")
    parser.add_argument("-o", "--output", type=Path, help="保存先（既定は現在のフォルダーの 法令ID.md）")
    args = parser.parse_args()
    try:
        path = convert(args.url, args.output)
    except (ValueError, OSError, RuntimeError, ET.ParseError) as exc:
        parser.exit(1, f"変換に失敗しました: {exc}\n")
    print(f"保存しました: {path.resolve()}")


if __name__ == "__main__":
    main()
