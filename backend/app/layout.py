"""First-page layout and teaching material evidence. Coordinates are normalized."""
import re

TEACHING = {"slides": "课件", "lecture": "讲义", "textbook": "教材", "lab": "实验指南"}
LAB = re.compile(r"(?:实验(?:指导书|指南|介绍|手册|教程)|实践指南|实训指导书)$")
BOOK = re.compile(r"教材|教科书|课后(?:习题|复习题)|习题(?:集|解答)|参考答案")
OFFICIAL = re.compile(r"(?:通知|批复|意见|通告|函|请示|决定|规定|办法|细则|条例|方案|报告|清单|表|册)$|[〔【]\d{4}[〕】]\d+号")
META = re.compile(r"^\d{4}年|^(?:主编|作者|编著|出版)|(?:学院|大学|出版社|主编|编著)$|^第.+章|^[-—\d]+$")


def text(line):
    return "".join(line["text"].split())


def center(line):
    x, _, z, _ = line["bbox"]
    return (x + z) / 2


def inspect_page(lines, orientation):
    sparse = (0 < len(lines) <= 12 and sum(len(text(l)) for l in lines) <= 180
              and not any(len(text(l)) > 55 or text(l).endswith("。") for l in lines))
    core = [l for l in lines[:20] if .06 <= l["bbox"][1] < .78 and not META.search(text(l))]
    peak = max((l["size"] for l in core), default=0)
    cover = sparse and any(l["size"] == peak and l["bbox"][1] >= .14
                           and abs(center(l)-.5) <= .22 for l in core)
    label = orientation + (" · 独立封面" if cover else " · 正文首页" if lines else " · 无文字")
    return label, cover, core


def teaching(lines, orientation, mode):
    label, cover, core = inspect_page(lines, orientation)
    info = dict(layout=label)
    if not lines or mode not in ("auto", *TEACHING):
        return info, []
    first = text(lines[0])
    head = [text(l) for l in lines[:12] if l["bbox"][1] < (.8 if cover else .24)]
    if mode == "auto" and any(OFFICIAL.search(s) and not re.match(r"^\d+[.、]", s) for s in [first,*head]):
        return info, []
    kind = mode
    reason = "手动指定"
    if mode == "auto":
        if LAB.search(first) or cover and any(LAB.search(text(l)) for l in core):
            kind, reason = "lab", "首行或封面含实验、实践指导题名"
        elif "讲义" in first or cover and any("讲义" in text(l) for l in core):
            kind, reason = "lecture", "题名含讲义标记"
        elif BOOK.search(first) or cover and any(BOOK.search(text(l)) for l in core):
            kind, reason = "textbook", "教材或课后习题标记"
        elif first.endswith("课件") or (orientation == "横版" and cover and
                any(re.search("课程|课件|教学|授课|讲师|主讲", text(l)) for l in lines)):
            kind, reason = "slides", "课件题名或横版封面含课程标记"
        elif cover and (len(core) > 1 and any(text(l).endswith(("：", ":")) or text(l).startswith(("——","--")) for l in core)):
            kind = "cover"
        else:
            return info, []
    if kind != "cover":
        info.update(teaching=kind, evidence=reason)
    if not cover:
        if lines[0]["bbox"][1] > .25 or not (LAB.search(first) or BOOK.search(first)
                                              or first.endswith(("课件", "讲义"))):
            return info, []
        return info, [[lines[0]]]
    # Keep separate groups as opponents. Never merge the footer or author into the title.
    groups = []
    peak = max(l["size"] for l in core)
    for line in core:
        raw = text(line)
        marker = raw in ("讲义", "课件", "教材") or LAB.fullmatch(raw)
        if not marker and line["size"] < peak * .48:
            continue
        if groups:
            last = groups[-1][-1]
            gap = line["bbox"][1] - last["bbox"][3]
            aligned = (abs(center(last)-center(line)) < .115 or
                       abs(line["bbox"][0]-last["bbox"][0]) < .045)
            if (aligned and -.035 <= gap <= .16 and len(groups[-1]) < 4 and
                    (marker or raw.startswith(("——","--")) or text(last).endswith(("：", ":")) or
                     (gap <= .06 and abs(line["size"]-last["size"]) <= peak*.25)
                     or kind == "lecture" and line["size"] < last["size"])):
                groups[-1].append(line)
                continue
        groups.append([line])
    return info, groups


def combine(group):
    value = text(group[0])
    for prev, line in zip(group, group[1:]):
        raw = text(line)
        if raw in ("讲义", "课件", "教材"):
            value += "（" + raw + "）"
        elif raw.startswith(("——","--")):
            value += raw
        elif line["size"] < prev["size"]*.78 and not LAB.fullmatch(raw) and not value.endswith(("：", ":")):
            value += "｜" + raw
        else:
            value += raw
    return value
