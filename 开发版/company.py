"""本机从有明确字段名的文档中提取候选值，交由用户核对。"""
from datetime import date
from pathlib import PureWindowsPath
import re
import unicodedata

MAX_FACTS = 100
ALIASES = {
    "投标人全称": ("投标人全称", "投标单位全称", "投标人名称", "投标单位名称", "投标人", "供应商名称",
                 "供应商全称", "企业名称", "企业全称", "单位名称", "单位全称", "公司名称", "公司全称", "名称"),
    "统一社会信用代码": ("统一社会信用代码", "社会信用代码", "统一信用代码", "统一社会信用代码证号"),
    "法定代表人": ("法定代表人姓名", "法定代表人", "法人代表", "法人姓名"),
    "授权代理人": ("委托代理人姓名", "授权代理人姓名", "授权委托代理人", "被授权人姓名", "被授权人",
                 "授权代理人", "委托代理人", "授权代表姓名", "授权代表", "受托人"),
    "联系电话": ("联系电话", "联系手机", "办公电话", "固定电话", "手机号码", "手机号", "移动电话", "电话"),
    "企业地址": ("企业注册地址", "注册地址", "公司地址", "企业地址", "办公地址", "通讯地址", "经营场所", "住所", "地址"),
    "资质证书编号": ("资质证书编号", "资质证书号码", "资质证书号", "证书编号", "资质编号", "许可证编号", "证书号码"),
}
LOOKUP = {label: key for key, labels in ALIASES.items() for label in labels}
LOOKUP.update(dict.fromkeys(("证书有效期至", "有效期至", "有效期限", "有效期", "到期日期", "有效日期至"), "期限"))
# 切断紧随候选值的其他字段，以免将相邻内容并入候选值。
LOOKUP.update(dict.fromkeys(("经营范围", "成立日期", "注册资本", "类型", "登记机关", "营业期限", "发证日期",
                              "签发日期", "联系人", "性别", "身份证号码", "电子邮箱", "邮编", "传真"), "忽略"))
LABEL = re.compile(r"(?:^|(?<=[\s|,;。]))(" +
                   "|".join(r" *".join(key) for key in sorted(LOOKUP, key=len, reverse=True)) +
                   r")(?=\s|[:|]|$)")
PLACEHOLDER = re.compile(r"_{2,}|[<>{}【】□×＊*]|待(?:填|补|确认|定)|请(?:填|输|提供)|按要求|详见|不得|必须|应当|须提供|[某Xx]{2,}")
DATE = re.compile(r"(?<!\d)(\d{4})\s*[-年/.]\s*(\d{1,2})\s*[-月/.]\s*(\d{1,2})日?(?!\d)")


def _clean(key, raw):
    value = raw.strip(" |:;,\t。")
    if not value or len(value) > 140 or PLACEHOLDER.search(value):
        return ""
    if value in {"不适用", "未知", "暂无", "无", "同上", "未提供", "未填写", "签名", "签字", "盖章", "签章"}:
        return ""
    if key == "统一社会信用代码":
        value = re.sub(r"\s+", "", value).upper()
        return value if re.fullmatch(r"[0-9A-Z]{18}", value) else ""
    if key == "联系电话":
        if not re.fullmatch(r"\+?[\d\s()\-转]{7,30}", value) or not 7 <= sum(c.isdigit() for c in value) <= 18:
            return ""
    if key == "资质证书编号" and (not re.search(r"\d", value) or len(value) > 55):
        return ""
    if key == "投标人全称" and not re.search(r"公司|厂|中心|集团|企业|事务所|合作社|协会|研究院|大学|医院|商行|工作室|分行|院所|学校|有限合伙|分支机构|办事处|服务部|银行|[Ll]td\.?", value):
        return ""
    if key in ("法定代表人", "授权代理人"):
        value = re.sub(r"\s*\((?:签字|签名|盖章|签章)\)$", "", value)
        if not re.fullmatch(r"[\u3400-\u9fff·]{2,12}|[a-zA-Z .'-]{2,48}", value):
            return ""
    if key == "企业地址" and (len(value) < 4 or not re.search(r"省|市|区|县|镇|乡|路|道|街|村|园|号|楼|室|巷", value)):
        return ""
    return value


def _until(text):
    hits = DATE.findall(text)
    if not hits or (len(hits) == 1 and re.search(r"长期|至今|至\s*$|起\s*$", text)):
        return ""
    try:
        return date(*map(int, hits[-1])).isoformat()
    except ValueError:
        return ""


def _pairs(line):
    found = list(LABEL.finditer(line))
    if not found or line[:found[0].start()].strip(" \t|0123456789、.()"):
        return []
    pairs = []
    for i, hit in enumerate(found):
        label = hit.group(1).replace(" ", "")
        end = found[i+1].start() if i+1 < len(found) else len(line)
        raw = line[hit.end():end].strip(" \t|:;,。")
        pairs.append((LOOKUP[label], raw))
    return pairs


def extract_facts(pages: list[dict], filename: str) -> list[dict]:
    """同一文件内保留同名不同值；有效期只绑定明确关联的证书。"""
    results, seen = [], set()
    basename = PureWindowsPath(str(filename)).name[:120]
    for index, page in enumerate(pages, 1):
        page_num = page.get("page", index)
        lines = str(page.get("text") or "").splitlines()
        previous_cert = None
        for n, original in enumerate(lines, 1):
            if len(original) > 2048:
                continue
            line = unicodedata.normalize("NFKC", original).strip()
            pairs = _pairs(line)
            if not pairs:
                continue
            excerpt = original.strip()
            row = n
            # 表头与下一行数据按列对应，也接受独占一行的字段名。
            if not any(raw for _, raw in pairs) and n < len(lines):
                following = unicodedata.normalize("NFKC", lines[n][:2048]).strip()
                cells = re.split(r"[\t|]", following.strip("|"))
                if len(cells) == len(pairs) and not _pairs(following):
                    pairs = [(key, raw.strip()) for (key, _), raw in zip(pairs, cells)]
                    excerpt += "\n" + lines[n].strip()
                    row = n+1
            dates = [_until(v) for key,v in pairs if key == "期限"]
            expires = dates[0] if len(dates) == 1 else ""
            if expires and len(pairs)==1 and previous_cert and previous_cert[0]+1==n:
                cert = previous_cert[1]
                cert["until"] = expires
                cert["excerpt"] = (cert["excerpt"] + "\n" + excerpt)[:360]
            for key, raw in pairs:
                if key not in ALIASES:
                    continue
                value = _clean(key, raw)
                if not value:
                    continue
                until = expires if key == "资质证书编号" and sum(k==key for k,_ in pairs)==1 else ""
                identity = key, value, until, page_num
                if identity in seen:
                    continue
                seen.add(identity)
                location = str(n) if row==n else f"{n}–{row}"
                result = {"key": key, "value": value, "until": until, "excerpt": excerpt[:360],
                          "source": f"{basename} · 第 {page_num} 页 · 第 {location} 行"}
                results.append(result)
                if key == "资质证书编号":
                    previous_cert = (row, result)
                if len(results) >= MAX_FACTS:
                    return results
    return results
