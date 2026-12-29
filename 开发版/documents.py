"""本地文本提取。所有文件内容均由调用方传入，文件名仅用于选择格式。"""
from io import BytesIO
from pathlib import PurePath
from zipfile import ZipFile

from defusedxml.ElementTree import fromstring


MAX_BYTES = 12 * 1024 * 1024
MAX_TEXT = 2_000_000
MAX_PAGES = 500


def _result(texts, notice):
    if not texts or len(texts) > MAX_PAGES:
        raise ValueError("没有可用页面或超过 500 页，请分册导入。")
    if sum(map(len, texts)) > MAX_TEXT:
        raise ValueError("正文超过 200 万字，请分册导入。")
    return {"pages": [{"page": i, "text": t} for i, t in enumerate(texts, 1)],
            "notice": notice, "ocr": False}


def _plain(data):
    if data.startswith((b'\xff\xfe', b'\xfe\xff')):
        text = data.decode("utf-16")
    else:
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = data.decode("gb18030")
    if "\x00" in text or not text.strip():
        raise ValueError("未读取到有效文本，请核实编码。")
    return _result(text.replace("\r\n", "\n").replace("\r", "\n").split("\f"),
                   "TXT 按换页符分段，段号不代表排版页码。")


def _docx(data):
    with ZipFile(BytesIO(data)) as archive:
        main = archive.getinfo("word/document.xml")
        if main.file_size > 16 * 1024 * 1024:
            raise ValueError("Word 正文过大，请分册导入。")
        root = fromstring(archive.read(main), forbid_dtd=True)
    ns = root.tag.partition("}")[0] + "}"
    body = root.find(ns + "body")
    if body is None:
        raise ValueError("DOCX 缺少正文。")
    lines = []
    # 顺序遍历正文与表格，保留单元格和行界限。跳过修订中删除的文本。
    def read(node, depth=0):
        if depth > 100:
            raise ValueError("Word 文档嵌套过深。")
        if node.tag in (ns+"del", ns+"moveFrom", ns+"drawing", ns+"pict"):
            return
        if node.tag == ns+"t":
            lines.append(node.text or "")
        elif node.tag in (ns+"tab", ns+"br", ns+"cr"):
            lines.append("\t" if node.tag == ns+"tab" else "\n")
        else:
            for child in node:
                read(child, depth + 1)
            if node.tag in (ns+"tc", ns+"tr"):
                if lines and lines[-1] in ("\n", "\t"):
                    lines.pop()
                lines.append("\t" if node.tag == ns+"tc" else "\n")
            elif node.tag == ns+"p":
                lines.append("\n")

    read(body)
    text = "".join(lines).strip()
    notice = "DOCX 正文及表格按顺序合并为一个逻辑段。未识别版面页码、图片、页眉页脚或批注。"
    if not text:
        notice = "未找到可用文字，图片或扫描件请手工核对。"
    return _result([text], notice)


def _pdf(data):
    from pypdf import PdfReader
    doc = PdfReader(BytesIO(data))
    if doc.is_encrypted:
        raise ValueError("该 PDF 已加密，请提供未加密副本。")
    if len(doc.pages) > MAX_PAGES:
        raise ValueError("PDF 超过 500 页，请分册导入。")
    texts, blank, size = [], [], 0
    for i, page in enumerate(doc.pages, 1):
        text = (page.extract_text() or "").strip()
        size += len(text)
        if size > MAX_TEXT:
            raise ValueError("正文超过 200 万字，请分册导入。")
        if not text:
            blank.append(str(i))
        texts.append(text)
    notice = "已按 PDF 页码提取文字层，图片内容与多栏顺序需核对。"
    if blank:
        notice += "第 " + "、".join(blank) + " 页无可提取文字，可能为空白页或扫描件，需手工核对。"
    return _result(texts, notice)


def extract_document(filename: str, data: bytes) -> dict:
    """返回按页排列的文本、提取范围提示、OCR 实际使用标志。"""
    if not isinstance(data, bytes) or not data or len(data) > MAX_BYTES:
        raise ValueError("请选择非空文件，单个文件最大 12 MB。")
    ext = PurePath(filename).suffix.lower()
    if ext in (".png", ".jpg", ".jpeg", ".tif", ".tiff"):
        return _result([""], "当前未启用本机图片识别，请核对原图并手工补录。")
    parser = {".docx": _docx, ".pdf": _pdf, ".txt": _plain}.get(ext)
    if not parser:
        raise ValueError("请使用 DOCX、TXT 或 PDF 文件。")
    try:
        return parser(data)
    except ModuleNotFoundError as exc:
        raise RuntimeError("缺少本地解析依赖，请安装 requirements-docs.txt。") from exc
    except ValueError as exc:
        if str(exc).endswith("。"):
            raise
        raise ValueError("无法提取正文，请检查文件格式或编码。") from exc
    except Exception as exc:
        raise ValueError("无法提取正文，请检查文件是否损坏或加密。") from exc
