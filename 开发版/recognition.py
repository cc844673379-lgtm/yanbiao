import os
import subprocess
from pathlib import Path
from io import BytesIO
from base64 import b64encode
import re
from threading import Lock
from PIL import Image
from documents import extract_document

lock=Lock()


def recognize(image):
    if os.name!="nt":
        return ""
    image.thumbnail((2800,2800))
    data=BytesIO()
    image.convert("RGB").save(data,format="PNG")
    proc=subprocess.run(["powershell.exe","-NoProfile","-NonInteractive","-Command",
                         Path(__file__).with_name("recognize.ps1").read_text(encoding="utf8")],
                        input=b64encode(data.getvalue())+b"\n", capture_output=True,
                        creationflags=subprocess.CREATE_NO_WINDOW,timeout=22)
    if proc.returncode:
        raise RuntimeError(proc.stderr.decode("utf8",errors="replace")[:350])
    return re.sub(r"(?<=[一-鿿]) +(?=[一-鿿])","",proc.stdout.decode("utf-8-sig").strip())


def read_local(name, data):
    result=extract_document(name,data)
    pdf=name.lower().endswith(".pdf")
    if not pdf and not name.lower().endswith((".png",".jpg",".jpeg",".tif",".tiff")):
        return result
    blank=[page for page in result["pages"] if not page["text"]]
    if not blank:
        return result
    with lock:
        doc=None
        try:
            if pdf:
                import pypdfium2
                doc=pypdfium2.PdfDocument(data)
            for row in blank[:8]:
                if pdf:
                    page=doc[row["page"]-1]
                    scale=min(2.5,2400/max(page.get_size()))
                    bitmap=page.render(scale=scale)
                    image=bitmap.to_pil().copy()
                    bitmap.close()
                    page.close()
                else:
                    image=Image.open(BytesIO(data))
                    if image.width*image.height>26000000:
                        raise ValueError("图片超过 2600 万像素，请压缩后再试。")
                row["text"]=recognize(image)
        except Exception:
            pass
        finally:
            if doc is not None:
                doc.close()
    done=[str(p["page"]) for p in blank if p["text"]]
    missed=[str(p["page"]) for p in blank if not p["text"]]
    result["ocr"]=bool(done)
    result["notice"]=("仅读取文字层，含文字页中的图片需人工复核。" if pdf else "")
    if done:
        result["notice"]+="第 "+"、".join(done)+" 页使用本机 OCR，请核对识别结果。"
    if missed:
        result["notice"]+="第 "+"、".join(missed)+" 页无可用文字，请手工补录。最多尝试前 8 个无文字页。"
    return result
