import asyncio
import time
from typing import Dict, List, Optional

import aiohttp

from . import Cards
from .utils import image_dims


class MoeRenderer:
    _MAX_IMAGES = 10
    _MAX_IMG_BYTES = 8 * 1024 * 1024
    _HEADERS = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Referer": "https://www.bilibili.com",
    }
    _PAGE_PAD = 36
    _CARD_PAD_X = 20
    _HERO_MIN_H = 220
    _HERO_MAX_H = 480

    LIGHT = {
        "page": "#ffe9f3", "card": "#ffffff", "ink": "#5c4a55",
        "slate": "#8f7c87", "steel": "#b6a2ad", "muted": "#d9c8d1",
        "sep": "#f9e6ef", "border": "#ffd9ea", "soft": "#fff2f8",
        "codebg": "#f6f1fb", "numbg": "#ff9ec6", "numfg": "#ffffff",
        "err": "#f27d98", "accent": "#ff8fbf",
        "scrim": "rgba(255,255,255,0.78)",
    }
    DARK = {
        "page": "#171216", "card": "#251c22", "ink": "#f7edf3",
        "slate": "#cdb4c0", "steel": "#9c8791", "muted": "#74626c",
        "sep": "rgba(255,158,198,0.10)", "border": "rgba(255,158,198,0.18)",
        "soft": "rgba(255,158,198,0.08)", "codebg": "rgba(170,190,255,0.10)",
        "numbg": "#ff9ec6", "numfg": "#3a2530", "err": "#ff9fb4",
        "accent": "#ff8fbf", "scrim": "rgba(23,18,22,0.72)",
    }

    _FONTS = (
        '"Noto Sans SC", "Roboto", "PingFang SC", "Microsoft YaHei", sans-serif'
    )

    _CSS_TPL = """
* { margin: 0; padding: 0; box-sizing: border-box; }
body { font-family: __FONTS__; color: __INK__; -webkit-font-smoothing: antialiased; }
.page { background: __PAGE__; padding: __PAGEPAD__px; }
.card {
    background: __CARD__; border: 1px solid __BORDER__; border-radius: 22px;
    padding: 18px 20px; margin-bottom: 14px;
}
.hero-card { padding: 0; overflow: hidden; }
.hero { position: relative; }
.hero > img {
    position: absolute; left: 0; top: 0; width: 100%; height: 100%;
    object-fit: cover; object-position: center top;
}
.hero-bar {
    position: absolute; left: 0; right: 0; bottom: 0;
    background: __SCRIM__; padding: 12px 18px;
    display: flex; align-items: center; gap: 10px;
}
.hero-text { min-width: 0; flex: 1; }
.title { font-size: 20px; font-weight: 700; color: __INK__; line-height: 1.35; }
.subtitle { font-size: 13px; color: __SLATE__; margin-top: 3px; }
.head-row { display: flex; align-items: center; gap: 12px; }
.badge {
    flex: 0 0 auto; padding: 4px 12px; border-radius: 9999px;
    background: __NUMBG__; color: __NUMFG__;
    font-size: 12px; font-weight: 700; letter-spacing: 1px;
}
.chips { display: flex; flex-wrap: wrap; gap: 8px; justify-content: center; }
.chip {
    padding: 5px 13px; border-radius: 9999px; font-size: 13px;
    background: __SOFT__; color: __STEEL__; border: 1px solid __BORDER__;
}
.chip b { color: __ACCENT__; font-weight: 700; margin-right: 4px; font-variant-numeric: tabular-nums; }
.chip.soft { color: __SLATE__; }
.content { font-size: 14.5px; color: __INK__; line-height: 1.75; word-break: break-word; }
.img-grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; }
.img-grid img {
    width: 100%; height: 170px; object-fit: cover;
    border-radius: 12px; border: 1px solid __BORDER__;
}
.section-label {
    font-size: 13px; font-weight: 700; color: __ACCENT__;
    margin-bottom: 8px; letter-spacing: 0.5px;
}
.comments { font-size: 13px; color: __SLATE__; line-height: 1.7; }
.comments .cm { margin-bottom: 6px; }
.comments .cm b { color: __INK__; }
.foot { font-size: 12.5px; color: __MUTED__; text-align: center; margin-top: 4px; line-height: 1.8; }
"""

    def __init__(self, sdk, logger, config: dict):
        self.sdk = sdk
        self.logger = logger
        self.config = config
        self._takumi_inst = None

    @property
    def takumi(self):
        if self._takumi_inst is None:
            inst = None
            try:
                inst = self.sdk.module.get("Takumi")
            except Exception:
                inst = None
            if inst is None:
                inst = getattr(self.sdk, "Takumi", None)
            self._takumi_inst = inst
        return self._takumi_inst

    def _theme(self) -> dict:
        mode = self.config.get("theme_mode", "auto")
        if mode not in ("light", "dark"):
            hour = int((time.time() / 3600 + 8) % 24)
            mode = "dark" if (hour >= 19 or hour < 7) else "light"
        return dict(self.DARK if mode == "dark" else self.LIGHT)

    def _css(self, theme: dict, page_pad: int) -> str:
        css = self._CSS_TPL
        replacements = {
            "__FONTS__": self._FONTS,
            "__PAGEPAD__": str(page_pad),
        }
        for key in (
            "page", "card", "ink", "slate", "steel", "muted", "sep",
            "border", "soft", "codebg", "numbg", "numfg", "err",
            "accent", "scrim",
        ):
            replacements[f"__{key.upper()}__"] = theme[key]
        for name, value in replacements.items():
            css = css.replace(name, value)
        return css

    async def _fetch_image(self, session: aiohttp.ClientSession, url: str) -> Optional[bytes]:
        try:
            async with session.get(
                url,
                headers=self._HEADERS,
                timeout=aiohttp.ClientTimeout(total=10),
            ) as resp:
                if resp.status != 200:
                    return None
                length = resp.headers.get("Content-Length")
                if length and int(length) > self._MAX_IMG_BYTES:
                    return None
                data = await resp.read()
                if not data or len(data) > self._MAX_IMG_BYTES:
                    return None
                return data
        except Exception as e:
            self.logger.debug(f"抓取图片失败 {url}: {e}")
            return None

    async def render(
        self,
        info: dict,
        comments_html: str = "",
        download_hint: bool = False,
    ) -> Optional[bytes]:
        takumi = self.takumi
        if takumi is None or not hasattr(takumi, "render_html"):
            self.logger.debug("Takumi 不可用，跳过渲染")
            return None

        render_width = int(self.config.get("render_width", 880))
        urls: List[str] = []
        cover = info.get("cover") or ""
        if cover:
            urls.append(cover)
        for u in info.get("images") or []:
            if u and u not in urls:
                urls.append(u)
        urls = urls[: self._MAX_IMAGES]

        img_map: Dict[str, str] = {}
        resources: List[tuple] = []
        fetched: List[Optional[bytes]] = []
        if urls:
            async with aiohttp.ClientSession() as session:
                fetched = await asyncio.gather(
                    *[self._fetch_image(session, u) for u in urls]
                )
        for url, data in zip(urls, fetched):
            if data:
                name = f"memory://bili_{len(resources)}"
                img_map[url] = name
                resources.append((name, data))

        hero_height = 400
        if cover and cover in img_map:
            data_by_name = {name: data for name, data in resources}
            dims = image_dims(data_by_name.get(img_map[cover], b""))
            if dims:
                w, h = dims
                content_w = (
                    render_width
                    - self._PAGE_PAD * 2
                    - self._CARD_PAD_X * 2
                    - 2
                )
                hero_height = int(
                    min(
                        max(content_w * h / w, self._HERO_MIN_H),
                        self._HERO_MAX_H,
                    )
                )

        try:
            body_html = Cards.build_render_html(
                info,
                self.config,
                img_map=img_map,
                comments_html=comments_html,
                download_hint=download_hint,
                hero_height=hero_height,
            )
            full_html = f"<div class='page'>{body_html}</div>"
            css = self._css(self._theme(), self._PAGE_PAD)
            result = takumi.render_html(
                full_html,
                stylesheets=[css],
                width=render_width,
                height=None,
                lang="zh-CN",
                images=resources if resources else None,
            )
            if asyncio.iscoroutine(result):
                result = await result
            return result if isinstance(result, (bytes, bytearray)) else None
        except Exception as e:
            self.logger.warning(f"渲染卡片失败: {e}")
            return None
