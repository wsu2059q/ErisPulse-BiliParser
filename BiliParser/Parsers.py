import time
from typing import Dict, List, Optional, Tuple

from bilibili_api import article as bili_article
from bilibili_api import bangumi as bili_bangumi
from bilibili_api import live as bili_live
from bilibili_api import opus as bili_opus


class BiliContentParser:
    _TYPE_BADGES = {
        "opus": "动态",
        "article": "专栏",
        "live": "直播",
        "bangumi": "番剧",
    }

    def __init__(self, logger, config: dict):
        self.logger = logger
        self.config = config
        self._cache: Dict[str, Tuple[dict, float]] = {}
        self._cache_ttl = config.get("cache_ttl", 600)

    def _get_cache(self, key: str) -> Optional[dict]:
        if key in self._cache:
            data, ts = self._cache[key]
            if time.time() - ts < self._cache_ttl:
                return data
            del self._cache[key]
        return None

    def _set_cache(self, key: str, data: dict):
        self._cache[key] = (data, time.time())
        now = time.time()
        expired = [
            k for k, (_, ts) in self._cache.items() if now - ts > self._cache_ttl
        ]
        for k in expired:
            del self._cache[k]

    async def parse(self, content_type: str, content_id: str) -> Optional[dict]:
        cache_key = f"{content_type}:{content_id}"
        cached = self._get_cache(cache_key)
        if cached:
            return cached

        dispatch = {
            "opus": self.parse_opus,
            "article": self.parse_article,
            "live": self.parse_live,
            "bangumi": self.parse_bangumi,
        }
        fn = dispatch.get(content_type)
        if fn is None:
            return None

        try:
            info = await fn(content_id)
        except Exception as e:
            self.logger.warning(
                f"解析 {content_type} {content_id} 失败: {e}"
            )
            return None

        if info:
            info["type"] = content_type
            info["badge"] = self._TYPE_BADGES.get(content_type, content_type)
            self._set_cache(cache_key, info)
        return info

    async def parse_opus(self, opus_id: str) -> Optional[dict]:
        o = bili_opus.Opus(int(opus_id))
        raw = await o.get_info()
        item = (raw or {}).get("item") or {}
        if not item:
            return None

        title = ""
        author_name = ""
        author_face = ""
        images: List[str] = []
        paragraphs: List[str] = []
        stat: List[Tuple[str, int]] = []

        for module in item.get("modules", []) or []:
            mtype = module.get("module_type", "")
            if mtype == "MODULE_TYPE_TITLE":
                title = ((module.get("module_title") or {}).get("text")) or ""
            elif mtype == "MODULE_TYPE_TOP":
                top = module.get("module_top") or {}
                display = top.get("display") or {}
                album = display.get("album") or {}
                for pic in album.get("pics", []) or []:
                    url = pic.get("url") or ""
                    if url:
                        images.append(url)
            elif mtype == "MODULE_TYPE_AUTHOR":
                author = module.get("module_author") or {}
                author_name = author.get("name") or ""
                author_face = author.get("face") or ""
            elif mtype == "MODULE_TYPE_CONTENT":
                for para in (module.get("module_content") or {}).get(
                    "paragraphs", []
                ) or []:
                    para_type = para.get("para_type")
                    if para_type == 1:
                        nodes = (para.get("text") or {}).get("nodes", []) or []
                        parts = []
                        for node in nodes:
                            ntype = node.get("type", "")
                            if ntype == "TEXT_NODE_TYPE_WORD":
                                parts.append(
                                    (node.get("word") or {}).get("words") or ""
                                )
                            elif ntype == "TEXT_NODE_TYPE_RICH":
                                parts.append(
                                    (node.get("rich") or {}).get("text") or ""
                                )
                            elif ntype == "TEXT_NODE_TYPE_USER":
                                parts.append("@" + ((node.get("user") or {}).get("name") or ""))
                        line = "".join(parts).strip()
                        if line:
                            paragraphs.append(line)
                    elif para_type == 2:
                        pic = para.get("pic") or {}
                        for p in pic.get("pics", []) or [pic]:
                            url = (p or {}).get("url") or ""
                            if url:
                                images.append(url)
            elif mtype == "MODULE_TYPE_STAT":
                ms = module.get("module_stat") or {}
                for key, label in (
                    ("like", "点赞"),
                    ("comment", "评论"),
                    ("forward", "转发"),
                    ("favorite", "收藏"),
                    ("coin", "投币"),
                ):
                    count = (ms.get(key) or {}).get("count", 0)
                    stat.append((label, count or 0))

        if not title:
            title = f"{author_name or '用户'}的动态"
        text = "\n".join(paragraphs)[:2000]
        if not text and not images:
            return None

        return {
            "id": str(opus_id),
            "title": title,
            "subtitle": "",
            "cover": images[0] if images else "",
            "images": images[:9],
            "text": text,
            "author_name": author_name,
            "author_face": author_face,
            "stat": stat,
            "extra_chips": [],
            "link": f"https://t.bilibili.com/{opus_id}",
        }

    async def parse_article(self, cvid: str) -> Optional[dict]:
        a = bili_article.Article(int(cvid))
        raw = await a.get_info()
        if not raw or not raw.get("title"):
            return None

        cover = raw.get("banner_url") or ""
        if not cover:
            origins = raw.get("origin_image_urls") or []
            cover = origins[0] if origins else ""

        text = ""
        try:
            content = await a.fetch_content()
            parts = []
            for node in content or []:
                if isinstance(node, dict):
                    parts.append(str(node.get("text") or ""))
                elif isinstance(node, str):
                    parts.append(node)
            text = "\n".join(p for p in parts if p.strip())
        except Exception as e:
            self.logger.debug(f"获取专栏正文失败 cv{cvid}: {e}")

        s = raw.get("stats") or {}
        stat = [
            ("阅读", s.get("view", 0)),
            ("点赞", s.get("like", 0)),
            ("投币", s.get("coin", 0)),
            ("收藏", s.get("favorite", 0)),
            ("评论", s.get("reply", 0)),
            ("分享", s.get("share", 0)),
        ]

        return {
            "id": str(cvid),
            "title": raw.get("title", "未知专栏"),
            "subtitle": "",
            "cover": cover,
            "images": (raw.get("origin_image_urls") or [])[:9],
            "text": text[:800],
            "author_name": raw.get("author_name", ""),
            "author_face": "",
            "stat": stat,
            "extra_chips": [],
            "link": f"https://www.bilibili.com/read/cv{cvid}",
        }

    async def parse_live(self, room_id: str) -> Optional[dict]:
        lr = bili_live.LiveRoom(int(room_id))
        raw = await lr.get_room_info()
        room = raw.get("room_info") or {}
        if not room:
            return None

        anchor = ((raw.get("anchor_info") or {}).get("base_info")) or {}
        status_map = {0: "未开播", 1: "直播中", 2: "轮播中"}
        live_status = room.get("live_status", 0)
        status_text = status_map.get(live_status, "未知状态")

        area = " / ".join(
            x
            for x in (
                room.get("parent_area_name") or "",
                room.get("area_name") or "",
            )
            if x
        )

        watched = (raw.get("watched_show") or {}).get("num", 0)
        stat = [
            ("人气", room.get("online", 0)),
            ("看过", watched),
        ]

        return {
            "id": str(room_id),
            "title": room.get("title", "未知直播间"),
            "subtitle": area,
            "cover": room.get("keyframe") or room.get("cover") or "",
            "images": [],
            "text": room.get("description") or "",
            "author_name": anchor.get("uname", ""),
            "author_face": anchor.get("face") or "",
            "stat": stat,
            "extra_chips": [status_text],
            "link": f"https://live.bilibili.com/{room_id}",
        }

    async def parse_bangumi(self, ep_or_ss: str) -> Optional[dict]:
        kind, _, num = ep_or_ss.partition(":")
        if kind == "ss":
            return await self._parse_bangumi_ss(int(num))
        return await self._parse_bangumi_ep(int(num))

    async def _parse_bangumi_ep(self, epid: int) -> Optional[dict]:
        ep = bili_bangumi.Episode(epid)
        result = await ep.get_episode_info()
        data = result[0] if isinstance(result, tuple) else result
        if isinstance(data, dict) and "props" in data:
            try:
                data = data["props"]["pageProps"]["dehydratedState"][
                    "queries"
                ][0]["state"]["data"]
            except (KeyError, IndexError, TypeError):
                data = None
        if not data:
            return None
        return await self._normalize_bangumi(
            data,
            epid=epid,
            link=f"https://www.bilibili.com/bangumi/play/ep{epid}",
        )

    async def _parse_bangumi_ss(self, ssid: int) -> Optional[dict]:
        b = bili_bangumi.Bangumi(ssid=ssid)
        try:
            episodes = await b.get_episode_list()
            first_ep = None
            for e in episodes or []:
                if isinstance(e, dict) and e.get("id"):
                    first_ep = e["id"]
                    break
            if first_ep:
                return await self._parse_bangumi_ep(int(first_ep))
        except Exception as e:
            self.logger.debug(f"通过 ss{ssid} 获取剧集列表失败: {e}")
        return None

    async def _normalize_bangumi(
        self, data: dict, epid: Optional[int], link: str
    ) -> Optional[dict]:
        title = data.get("title") or "未知番剧"
        ep_title = ""
        if epid:
            for e in data.get("positive") or []:
                if isinstance(e, dict) and e.get("id") == epid:
                    ep_title = e.get("long_title") or e.get("title") or ""
                    break

        styles = []
        for s in data.get("styles") or []:
            if isinstance(s, dict):
                styles.append(s.get("name") or "")
            elif isinstance(s, str):
                styles.append(s)
        styles = [s for s in styles if s]

        rating = data.get("rating") or {}
        extra = []
        score = rating.get("score")
        if score:
            score_text = f"评分 {score}"
            count = rating.get("count")
            if count:
                score_text += f" ({count}人)"
            extra.append(score_text)
        extra.extend(styles[:3])

        ssid = data.get("season_id")
        stat = []
        if ssid:
            try:
                st = await bili_bangumi.Bangumi(ssid=int(ssid)).get_stat()
            except Exception as e:
                self.logger.debug(f"获取番剧统计失败 ss{ssid}: {e}")
                st = {}
            if st:
                stat = [
                    ("播放", st.get("views", 0)),
                    ("追番", st.get("follow", 0)),
                    ("弹幕", st.get("danmakus", 0)),
                    ("点赞", st.get("likes", 0)),
                    ("投币", st.get("coins", 0)),
                    ("分享", st.get("shares", 0)),
                ]

        return {
            "id": str(epid or ssid or ""),
            "title": title,
            "subtitle": ep_title,
            "cover": data.get("cover") or data.get("square_cover") or "",
            "images": [],
            "text": (data.get("evaluate") or "")[:800],
            "author_name": "",
            "author_face": "",
            "stat": stat,
            "extra_chips": extra,
            "link": link,
        }
