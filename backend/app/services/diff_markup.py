"""差异摘要的无害增删标记、段落切分与锚点严格定位。

设计约定
--------
1. 差异摘要里的增删标记使用**纯文本全角记号**：

   - 删除：``〔删〕被删文字〔/删〕``
   - 增加：``〔增〕新增文字〔/增〕``

   它们不是 HTML/XML 标签，前端只能按文字解析后用文本节点渲染，
   因此合同原文中本来写下的尖括号（``<合同>``）、实体（``&amp;``）、
   普通标签示例（``<p>``）都只会作为普通文字出现，不可能被当成节点执行。

2. 同一段带标记文字同时用于：比对报告列表 ``差异摘要``、差异摘录列表、
   复制结果与 CSV 导出，保证四处文字与顺序完全一致。

3. 圈选锚点按“段落身份 + 段内出现序号”严格定位；在当前版本中找不到
   同一处时返回 ``待核`` 与候选片段，调用方不得退而选择其它同文片段。
"""
from __future__ import annotations

import hashlib
import re
from difflib import SequenceMatcher
from typing import Any

# 纯文本标记（刻意使用全角括号，避免与合同里的半角尖括号混淆）。
DEL_OPEN = "〔删〕"
DEL_CLOSE = "〔/删〕"
ADD_OPEN = "〔增〕"
ADD_CLOSE = "〔/增〕"

_TOKEN_RE = re.compile(r"〔(?:删|增)(?:/)?〕")
# 中文条款编号：第一条 / 一、 / 1. / 1） 等，用于没有换行的合同文本兜底切分。
_CLAUSE_SPLIT_RE = re.compile(
    r"(?=(?:第[一二三四五六七八九十百零]+[条章节]|[一二三四五六七八九十]+[、.．]|\d+[.．、)）]))"
)

# 比对分词：实体、尖括号示例、ASCII 词、中文数量短语（如“三日”“三十日”）优先成词，
# 其余字符逐字成 token，保证整篇文本被完整覆盖且差异粒度贴合合同用语。
_DIFF_TOKEN_RE = re.compile(
    r"&[A-Za-z#][A-Za-z0-9]*;"          # 实体示例，如 &amp;
    r"|<[^<>]{0,120}>"                  # 尖括号/普通标签示例，如 <整改标签>、<p>
    r"|[A-Za-z0-9]+"                    # ASCII 单词与数字
    r"|[一二三四五六七八九十百千万零两]+"  # 中文数词
    r"[日天月年时分秒条款项%]?"          # 可带一个单位字（三日 / 五日 / 第三条）
)


def tokenize_for_diff(text: str) -> list[dict[str, Any]]:
    """把文本切成覆盖全文的 token 列表，每个 token 带原文字符偏移。"""
    tokens: list[dict[str, Any]] = []
    pos = 0
    for match in _DIFF_TOKEN_RE.finditer(text or ""):
        if match.start() > pos:
            for ch in text[pos:match.start()]:
                tokens.append({"text": ch, "start": pos, "end": pos + 1})
                pos += 1
        tokens.append({"text": match.group(0), "start": match.start(), "end": match.end()})
        pos = match.end()
    if pos < len(text or ""):
        for ch in text[pos:]:
            tokens.append({"text": ch, "start": pos, "end": pos + 1})
            pos += 1
    return tokens


def text_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def split_paragraphs(text: str) -> list[dict[str, Any]]:
    """把合同全文切为自然段，返回 ``[{pid, index, text}]``。

    优先按换行（空行也算分隔）切分；若整段没有换行，再按中文条款编号兜底。
    段落文本做首尾空白清理，但保留内部全部字符（含尖括号、实体与标签示例）。
    """
    normalized = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    chunks = [chunk.strip() for chunk in re.split(r"\n+", normalized) if chunk.strip()]
    if len(chunks) <= 1 and normalized.strip():
        parts = [p.strip() for p in _CLAUSE_SPLIT_RE.split(normalized) if p.strip()]
        if len(parts) > 1:
            chunks = parts
    paragraphs = [
        {"pid": f"P{index + 1}", "index": index, "text": chunk}
        for index, chunk in enumerate(chunks)
    ]
    return paragraphs


def find_occurrences(text: str, token: str) -> list[dict[str, Any]]:
    """返回 token 在 text 中的全部非重叠出现位置（序号从 1 开始）。"""
    if not token:
        return []
    occurrences: list[dict[str, Any]] = []
    start = 0
    while True:
        pos = text.find(token, start)
        if pos < 0:
            break
        occurrences.append(
            {"ordinal": len(occurrences) + 1, "start": pos, "end": pos + len(token), "text": token}
        )
        start = pos + max(1, len(token))
    return occurrences


def global_ordinal(paragraphs: list[dict[str, Any]], paragraph_index: int, token: str) -> int:
    """token 在整篇合同（按段落顺序）中的出现序号。"""
    total = 0
    for para in paragraphs:
        occs = find_occurrences(para["text"], token)
        if para["index"] == paragraph_index:
            return total + (occs[0]["ordinal"] if occs else 1)
        total += len(occs)
    return total + 1


def inline_opcodes(original: str, revised: str) -> list[dict[str, Any]]:
    """对两段文字做分词级比对，返回有序片段（equal/del/add）。

    比对在 token 序列上进行（中文数量短语如“三日”整体成词），
    再把 token 区间映射回原文字符偏移；replace 拆成先删后增，
    保证输出顺序与阅读顺序一致。
    """
    original = original or ""
    revised = revised or ""
    old_tokens = tokenize_for_diff(original)
    new_tokens = tokenize_for_diff(revised)
    matcher = SequenceMatcher(
        None, [t["text"] for t in old_tokens], [t["text"] for t in new_tokens], autojunk=False
    )
    segments: list[dict[str, Any]] = []

    def old_span(i1: int, i2: int) -> tuple[int, int, str]:
        start = old_tokens[i1]["start"]
        end = old_tokens[i2 - 1]["end"]
        return start, end, original[start:end]

    def new_span(j1: int, j2: int) -> tuple[int, int, str]:
        start = new_tokens[j1]["start"]
        end = new_tokens[j2 - 1]["end"]
        return start, end, revised[start:end]

    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            start, end, text = old_span(i1, i2)
            segments.append({"type": "text", "text": text, "start": start, "end": end})
        elif tag == "delete":
            start, end, text = old_span(i1, i2)
            segments.append({"type": "del", "text": text, "start": start, "end": end})
        elif tag == "insert":
            start, end, text = new_span(j1, j2)
            segments.append({"type": "add", "text": text, "start": start, "end": end})
        else:  # replace：保留原段范围与新段范围
            o_start, o_end, o_text = old_span(i1, i2)
            n_start, n_end, n_text = new_span(j1, j2)
            segments.append({"type": "del", "text": o_text, "start": o_start, "end": o_end})
            segments.append({"type": "add", "text": n_text, "start": n_start, "end": n_end})
    return segments


def mark_segments(segments: list[dict[str, Any]]) -> str:
    """把有序片段渲染成带纯文本标记的规范摘要字符串。"""
    parts: list[str] = []
    for seg in segments:
        if seg["type"] == "del":
            parts.append(f"{DEL_OPEN}{seg['text']}{DEL_CLOSE}")
        elif seg["type"] == "add":
            parts.append(f"{ADD_OPEN}{seg['text']}{ADD_CLOSE}")
        else:
            parts.append(seg["text"])
    return "".join(parts)


def build_marked_paragraph(original: str, revised: str) -> dict[str, Any]:
    """生成一段的标记文字与结构化片段。"""
    segments = inline_opcodes(original, revised)
    marked = mark_segments(segments)
    # 汇总变更跨度（相邻的 del/add 视为同一次 replace）。
    spans: list[dict[str, Any]] = []
    i = 0
    while i < len(segments):
        seg = segments[i]
        if seg["type"] == "text":
            i += 1
            continue
        if seg["type"] == "del":
            deleted = seg["text"]
            orig_range = [seg.get("start", 0), seg.get("end", len(deleted))]
            added = ""
            rev_range: list[int] = []
            op = "delete"
            if i + 1 < len(segments) and segments[i + 1]["type"] == "add":
                add_seg = segments[i + 1]
                added = add_seg["text"]
                rev_range = [add_seg.get("start", 0), add_seg.get("end", len(added))]
                op = "replace"
                i += 1
            spans.append(
                {
                    "op": op,
                    "original_span": deleted,
                    "revised_span": added,
                    "original_range": orig_range,
                    "revised_range": rev_range,
                }
            )
        elif seg["type"] == "add":
            spans.append(
                {
                    "op": "insert",
                    "original_span": "",
                    "revised_span": seg["text"],
                    "original_range": [],
                    "revised_range": [seg.get("start", 0), seg.get("end", len(seg["text"]))],
                }
            )
        i += 1
    return {"marked_text": marked, "segments": segments, "spans": spans}


def parse_markers(marked: str) -> list[dict[str, str]]:
    """把规范标记文字解析回有序节点（供前端安全渲染/核对顺序）。"""
    result: list[dict[str, str]] = []
    pos = 0
    for match in _TOKEN_RE.finditer(marked or ""):
        if match.start() > pos:
            result.append({"type": "text", "text": marked[pos:match.start()]})
        token = match.group(0)
        if token == DEL_OPEN:
            result.append({"type": "del_open", "text": token})
        elif token == DEL_CLOSE:
            result.append({"type": "del_close", "text": token})
        elif token == ADD_OPEN:
            result.append({"type": "add_open", "text": token})
        else:
            result.append({"type": "add_close", "text": token})
        pos = match.end()
    if pos < len(marked or ""):
        result.append({"type": "text", "text": marked[pos:]})

    # 把开/闭记号之间的内容折叠成 del/add 内容段（同时保留记号节点）。
    folded: list[dict[str, str]] = []
    stack: list[str] = []
    buffer: list[str] = []

    def flush_text() -> None:
        if buffer and not stack:
            folded.append({"type": "text", "text": "".join(buffer)})
        buffer.clear()

    for node in result:
        if node["type"] in ("del_open", "add_open"):
            flush_text()
            folded.append(node)
            stack.append("del" if node["type"] == "del_open" else "add")
            buffer = []
        elif node["type"] in ("del_close", "add_close"):
            kind = stack.pop() if stack else "text"
            folded.append({"type": kind, "text": "".join(buffer)})
            folded.append(node)
            buffer = []
        elif stack:
            buffer.append(node["text"])
        else:
            folded.append(node)
    flush_text()
    return folded


def strip_markers(marked: str) -> str:
    """去掉标记记号、保留全部正文（用于纯文本核对）。"""
    return _TOKEN_RE.sub("", marked or "")


def normalize(text: str) -> str:
    """归一化空白，用于段落同一性比较。"""
    return re.sub(r"\s+", "", text or "")


def locate_anchor(
    target_paragraphs: list[dict[str, Any]],
    *,
    anchor_token: str,
    source_paragraph_text: str,
    source_paragraph_index: int,
    para_ordinal: int | None = None,
) -> dict[str, Any]:
    """在目标版本中严格定位圈选的同一处。

    匹配优先级：
      1. 目标段与圈选段全文完全一致（允许移位：第二段被移到第 1 段）；
      2. 同索引且锚点序号一致；
      3. 锚点词 + 段落相似度唯一高匹配。

    任何歧义或找不到都返回 ``status=待核`` 并附候选；绝不自动选中
    “剩下的同文片段”。
    """
    candidates: list[dict[str, Any]] = []
    source_norm = normalize(source_paragraph_text)

    for para in target_paragraphs:
        occs = find_occurrences(para["text"], anchor_token) if anchor_token else []
        sim = SequenceMatcher(None, source_norm, normalize(para["text"]), autojunk=False).ratio()
        candidates.append(
            {
                "paragraph_index": para["index"],
                "pid": para.get("pid"),
                "text": para["text"],
                "similarity": round(sim, 3),
                "token_occurrences": occs,
                "same_text": normalize(anchor_token) in normalize(para["text"])
                if anchor_token
                else False,
            }
        )

    # 1) 全文一致（移位场景的正解）。
    exact = [c for c in candidates if normalize(c["text"]) == source_norm and source_norm]
    if len(exact) == 1:
        c = exact[0]
        occ = (
            c["token_occurrences"][min((para_ordinal or 1) - 1, len(c["token_occurrences"]) - 1)]
            if c["token_occurrences"]
            else None
        )
        return {
            "status": "已对应",
            "match": "moved-exact" if c["paragraph_index"] != source_paragraph_index else "exact",
            "location": _location(c, occ),
            "candidates": candidates,
            "reason": "目标版本存在与圈选段完全一致的段落"
            + ("（位置已移动）" if c["paragraph_index"] != source_paragraph_index else ""),
        }
    if len(exact) > 1:
        return {
            "status": "待核",
            "match": "ambiguous-exact",
            "location": None,
            "candidates": candidates,
            "reason": "目标版本存在多段与圈选段完全相同的文字，无法确认同一处",
        }

    # 2) 同段落索引 + 锚点序号。
    same_index = [c for c in candidates if c["paragraph_index"] == source_paragraph_index]
    for c in same_index:
        occs = c["token_occurrences"]
        if occs:
            ordinal = para_ordinal or 1
            occ = occs[ordinal - 1] if ordinal <= len(occs) else occs[0]
            if c["similarity"] >= 0.5:
                return {
                    "status": "已对应",
                    "match": "index-ordinal",
                    "location": _location(c, occ),
                    "candidates": candidates,
                    "reason": "按原段落位置与锚点出现序号对应",
                }

    # 3) 锚点词 + 高相似度唯一候选（不允许只凭同文词跳转）。
    with_token = [c for c in candidates if c["token_occurrences"]]
    strong = [c for c in with_token if c["similarity"] >= 0.6]
    strong.sort(key=lambda c: c["similarity"], reverse=True)
    if len(strong) == 1 and (len(strong) == 1 and strong[0]["similarity"] - (
        strong[1]["similarity"] if len(strong) > 1 else 0
    ) >= 0.1):
        c = strong[0]
        occ = c["token_occurrences"][0]
        return {
            "status": "已对应",
            "match": "similarity-unique",
            "location": _location(c, occ),
            "candidates": candidates,
            "reason": "按段落相似度唯一对应（非仅凭同文词）",
        }

    # 找不到同一处：待核。把仅含同文词的其它段落作为候选展示，但不定位。
    return {
        "status": "待核",
        "match": "none",
        "location": None,
        "candidates": candidates,
        "reason": (
            "当前版本无法确认圈选的同一处；发现的同文片段可能属于其它段落，"
            "已转待核，未自动跳转"
        ),
    }


def _location(candidate: dict[str, Any], occ: dict[str, Any] | None) -> dict[str, Any]:
    anchor = dict(occ) if occ else None
    if anchor is not None:
        anchor["token"] = anchor.get("text", "")
    return {
        "version_id": candidate.get("version_id"),
        "paragraph_index": candidate["paragraph_index"],
        "pid": candidate.get("pid"),
        "paragraph_text": candidate["text"],
        "anchor": anchor,
        "description": (
            f"新版第{candidate['paragraph_index'] + 1}段"
            + (f"「{occ['text']}」" if occ else "")
            + (f"（第{occ['ordinal']}处）" if occ else "")
        ),
    }
