from typing import Dict, Optional

from .utils import _format_count, esc


def _normalize(info: dict, config: dict) -> dict:
    ctype = info.get("type", "opus")
    n = {
        "badge": info.get("badge", ctype),
        "title": info.get("title", ""),
        "subtitle": info.get("subtitle", ""),
        "author": info.get("author_name", ""),
        "cover": info.get("cover", ""),
        "images": info.get("images", []) or [],
        "text": info.get("text", ""),
        "link": info.get("link", ""),
        "chips": [],
        "extra": list(info.get("extra_chips", []) or []),
    }

    stat = info.get("stat", []) or []
    if isinstance(stat, dict):
        stat = list(stat.items())

    if ctype == "video":
        n["badge"] = "视频"
        owner = info.get("owner", {}) or {}
        n["author"] = owner.get("name", "")
        n["cover"] = info.get("cover", "")
        s = info.get("stat", {}) or {}
        n["chips"] = [
            ("播放", s.get("view", 0)),
            ("弹幕", s.get("danmaku", 0)),
            ("点赞", s.get("like", 0)),
            ("投币", s.get("coin", 0)),
            ("收藏", s.get("favorite", 0)),
            ("分享", s.get("share", 0)),
        ]
        if info.get("bvid"):
            n["link"] = f"https://www.bilibili.com/video/{info['bvid']}"
        if info.get("duration") and info["duration"] != "0:00":
            n["extra"].insert(0, f"时长 {info['duration']}")
        if info.get("videos", 1) > 1:
            n["extra"].insert(1, f"共 {info['videos']} P")
        for t in (info.get("tags") or [])[:3]:
            n["extra"].append(t)
    elif ctype == "live":
        if n["subtitle"]:
            n["extra"].append(n["subtitle"])
        n["subtitle"] = ""
    else:
        n["chips"] = [(label, v) for label, v in stat]

    return n


def _src(url: str, img_map: Optional[Dict[str, str]]) -> str:
    if img_map and url in img_map:
        return img_map[url]
    return url


def _text_html(text: str) -> str:
    return esc(text).replace("\n", "<br>")


def build_card(
    info: dict,
    config: dict,
    img_map: Optional[Dict[str, str]] = None,
    comments_html: str = "",
    download_hint: bool = False,
) -> Dict[str, str]:
    return {
        "html": build_render_html(
            info, config, img_map, comments_html, download_hint
        ),
        "markdown": build_markdown(info, config),
        "text": build_text(info, config),
    }


def build_render_html(
    info: dict,
    config: dict,
    img_map: Optional[Dict[str, str]] = None,
    comments_html: str = "",
    download_hint: bool = False,
    hero_height: int = 400,
) -> str:
    n = _normalize(info, config)
    parts = []

    if n["cover"]:
        parts.append(
            "<div class='card hero-card'><div class='hero'"
            f" style='height:{hero_height}px'>"
            f"<img src='{esc(_src(n['cover'], img_map))}'/>"
            "<div class='hero-bar'><span class='badge'>"
            f"{esc(n['badge'])}</span>"
            "<div class='hero-text'>"
            f"<div class='title'>{esc(n['title'])}</div>"
            f"<div class='subtitle'>{esc(n['author'])}"
        )
        sub_bits = []
        if n["subtitle"]:
            sub_bits.append(esc(n["subtitle"]))
        parts.append(
            (" · " + " · ".join(sub_bits)) if sub_bits else ""
        )
        parts.append("</div></div></div></div></div>")
    else:
        sub_line = esc(n["author"])
        if n["subtitle"]:
            sub_line += " · " + esc(n["subtitle"])
        parts.append(
            "<div class='card'><div class='head-row'>"
            f"<span class='badge'>{esc(n['badge'])}</span>"
            "<div class='hero-text'>"
            f"<div class='title'>{esc(n['title'])}</div>"
            f"<div class='subtitle'>{sub_line}</div>"
            "</div></div></div>"
        )

    chips_html = ""
    for label, value in n["chips"]:
        chips_html += (
            f"<div class='chip'><b>{_format_count(value)}</b>{esc(label)}</div>"
        )
    for extra in n["extra"]:
        chips_html += f"<div class='chip soft'>{esc(extra)}</div>"
    if chips_html:
        parts.append(f"<div class='card'><div class='chips'>{chips_html}</div></div>")

    if n["text"]:
        parts.append(
            f"<div class='card'><div class='content'>{_text_html(n['text'])}</div></div>"
        )

    if len(n["images"]) > 0 and info.get("type") == "opus":
        grid = "".join(
            f"<img src='{esc(_src(u, img_map))}'/>" for u in n["images"]
        )
        parts.append(f"<div class='card'><div class='img-grid'>{grid}</div></div>")

    if comments_html:
        parts.append(
            "<div class='card'><div class='section-label'>热门评论</div>"
            f"<div class='comments'>{comments_html}</div></div>"
        )

    foot_bits = []
    if download_hint:
        foot_bits.append("回复「我要看这个」获取视频文件")
    if n["link"]:
        foot_bits.append(esc(n["link"]))
    if foot_bits:
        parts.append(
            "<div class='foot'>"
            + "<br>".join(foot_bits)
            + "</div>"
        )

    return "".join(parts)


def build_markdown(info: dict, config: dict) -> str:
    n = _normalize(info, config)
    lines = [f"**{n['title']}**"]

    head_bits = []
    if n["author"]:
        head_bits.append(f"作者: {n['author']}")
    for extra in n["extra"]:
        head_bits.append(extra)
    if head_bits:
        lines.append(" | ".join(head_bits))
    if n["subtitle"]:
        lines.append(n["subtitle"])

    if n["chips"]:
        lines.append("")
        lines.append(
            " | ".join(
                f"{label}: {_format_count(v)}" for label, v in n["chips"]
            )
        )

    if n["text"]:
        max_len = config.get("max_desc_length", 100)
        text = n["text"][:max_len]
        if len(n["text"]) > max_len:
            text += "..."
        lines.extend(["", f"> {text.replace(chr(10), chr(10) + '> ')}"])

    if info.get("type") == "opus" and n["images"]:
        lines.extend(["", f"图片: {len(n['images'])} 张"])

    if n["link"]:
        lines.extend(["", f"[查看原文]({n['link']})"])

    return "\n".join(lines)


def build_text(info: dict, config: dict) -> str:
    n = _normalize(info, config)
    lines = [n["title"]]

    head_bits = []
    if n["author"]:
        head_bits.append(f"作者: {n['author']}")
    for extra in n["extra"]:
        head_bits.append(extra)
    if head_bits:
        lines.append(" | ".join(head_bits))
    if n["subtitle"]:
        lines.append(n["subtitle"])

    lines.append("----------")

    if n["chips"]:
        lines.append(
            "  ".join(f"{label} {_format_count(v)}" for label, v in n["chips"])
        )

    if n["text"]:
        max_len = config.get("max_desc_length", 100)
        text = n["text"][:max_len]
        if len(n["text"]) > max_len:
            text += "..."
        lines.extend(["", text])

    if info.get("type") == "opus" and n["images"]:
        lines.extend(["", f"图片: {len(n['images'])} 张"])

    if n["link"]:
        lines.extend(["", n["link"]])

    return "\n".join(lines)
