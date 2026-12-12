import os
import re
import time
import tempfile
from typing import Optional, Dict, List, Tuple

import aiohttp
from bilibili_api import video, comment

from ErisPulse import sdk
from ErisPulse.Core.Bases import BaseModule
from ErisPulse.Core.Event import command, message

from .Cards import build_card
from .Parsers import BiliContentParser
from .Renderer import MoeRenderer
from .utils import _format_count, _format_duration


_BILI_LINK_REGEX = re.compile(
    r"(?:https?://)?(?:www\.|m\.)?bilibili\.com/video/(?P<full_video>BV\w+|av\d+)"
    r"|(?:https?://)?(?:www\.|m\.)?bilibili\.com/opus/(?P<opus>\d+)"
    r"|(?:https?://)?(?:www\.)?bilibili\.com/dynamic/(?P<dynamic>\d+)"
    r"|(?:https?://)?t\.bilibili\.com/(?P<t_dynamic>\d+)"
    r"|(?:https?://)?(?:www\.)?bilibili\.com/read/cv(?P<article>\d+)"
    r"|(?:https?://)?live\.bilibili\.com/(?P<live>\d+)"
    r"|(?:https?://)?(?:www\.)?bilibili\.com/bangumi/play/ep(?P<bangumi_ep>\d+)"
    r"|(?:https?://)?(?:www\.)?bilibili\.com/bangumi/play/ss(?P<bangumi_ss>\d+)"
    r"|(?:https?://)?b23\.tv/(?P<short>[\w]+)"
    r"|(?<!\w)(?P<bare_video>BV\w{6,12}|av\d+)(?!\w)"
    r"|(?<!\w)(?P<bare_article>cv\d+)(?!\w)",
    re.IGNORECASE,
)


class BiliTemplates:
    PRIMARY_COLOR = "#fb7299"
    PRIMARY_BG = "rgba(251, 114, 153, 0.05)"
    SECONDARY_COLOR = "#666"

    @classmethod
    def build_video_card(cls, info: dict, config: dict) -> Dict[str, str]:
        comments_text = info.get("_comments_text", "")

        html = cls._build_html(info, config, comments_text)
        markdown = cls._build_markdown(info, config, comments_text)
        text = cls._build_text(info, config, comments_text)

        return {"html": html, "markdown": markdown, "text": text}

    @classmethod
    def _build_html(cls, info: dict, config: dict, comments_text: str) -> str:
        stat = info.get("stat", {})
        owner = info.get("owner", {})
        bvid = info.get("bvid", "")

        stat_items = (
            f'<span style="margin-right: 12px;">播放 {_format_count(stat.get("view", 0))}</span>'
            f'<span style="margin-right: 12px;">弹幕 {_format_count(stat.get("danmaku", 0))}</span>'
            f"<span>点赞 {_format_count(stat.get('like', 0))}</span>"
        )

        interact_items = (
            f'<span style="margin-right: 12px;">投币 {_format_count(stat.get("coin", 0))}</span>'
            f'<span style="margin-right: 12px;">收藏 {_format_count(stat.get("favorite", 0))}</span>'
            f"<span>分享 {_format_count(stat.get('share', 0))}</span>"
        )

        duration_line = ""
        if info.get("duration") and info["duration"] != "0:00":
            duration_line = f'<div style="font-size: 12px; color: {cls.SECONDARY_COLOR}; margin-bottom: 4px;">时长: {info["duration"]}</div>'

        pages_line = ""
        if info.get("videos", 1) > 1:
            pages_line = f'<div style="font-size: 12px; color: {cls.SECONDARY_COLOR}; margin-bottom: 4px;">共 {info["videos"]} P</div>'

        tags_line = ""
        if info.get("tags"):
            tags_html = " ".join(
                f'<code style="font-size: 11px; background: rgba(0,0,0,0.04); padding: 1px 5px; border-radius: 3px;">{t}</code>'
                for t in info["tags"]
            )
            tags_line = (
                f'<div style="font-size: 12px; margin-top: 6px;">{tags_html}</div>'
            )

        desc_section = ""
        if config.get("show_description", False) and info.get("description"):
            max_len = config.get("max_desc_length", 100)
            desc = info["description"][:max_len]
            if len(info["description"]) > max_len:
                desc += "..."
            desc_section = (
                f'<details style="margin-top: 8px;">'
                f'<summary style="cursor: pointer; font-size: 12px; color: {cls.SECONDARY_COLOR};">简介</summary>'
                f'<div style="padding: 6px; font-size: 12px; color: {cls.SECONDARY_COLOR};">{desc}</div>'
                f"</details>"
            )

        comments_section = ""
        if comments_text:
            comments_section = (
                f'<div style="margin-top: 8px; border-top: 1px solid rgba(0,0,0,0.06); padding-top: 8px;">'
                f'<div style="font-size: 13px; font-weight: bold; color: {cls.PRIMARY_COLOR}; margin-bottom: 6px;">热门评论</div>'
                f"{comments_text}"
                f"</div>"
            )

        cover_section = ""

        link_line = ""
        if bvid:
            link_line = (
                f'<div style="margin-top: 8px;">'
                f'<a href="https://www.bilibili.com/video/{bvid}" style="font-size: 12px; color: {cls.PRIMARY_COLOR};">https://www.bilibili.com/video/{bvid}</a>'
                f"</div>"
            )

        return (
            f'<div style="padding: 12px; border-radius: 8px;">'
            f"{cover_section}"
            f'<div style="color: {cls.PRIMARY_COLOR}; font-size: 15px; font-weight: bold; margin-bottom: 8px;">{info["title"]}</div>'
            f'<div style="font-size: 13px; margin-bottom: 10px;">UP主: <span style="color: {cls.PRIMARY_COLOR}; font-weight: bold;">{owner.get("name", "未知")}</span></div>'
            f'<div style="padding: 8px; background: {cls.PRIMARY_BG}; border-radius: 6px; margin-bottom: 8px;">'
            f'<div style="font-size: 13px; margin-bottom: 4px;">{stat_items}</div>'
            f'<div style="font-size: 13px;">{interact_items}</div>'
            f"{duration_line}{pages_line}"
            f"{tags_line}"
            f"</div>"
            f"{desc_section}"
            f"{comments_section}"
            f"{link_line}"
            f"</div>"
        )

    @classmethod
    def _build_markdown(cls, info: dict, config: dict, comments_text: str) -> str:
        stat = info.get("stat", {})
        owner = info.get("owner", {})
        bvid = info.get("bvid", "")

        lines = [
            f"**{info['title']}**",
            f"UP主: {owner.get('name', '未知')}",
            "",
            f"播放: {_format_count(stat.get('view', 0))} | "
            f"弹幕: {_format_count(stat.get('danmaku', 0))} | "
            f"点赞: {_format_count(stat.get('like', 0))}",
            f"投币: {_format_count(stat.get('coin', 0))} | "
            f"收藏: {_format_count(stat.get('favorite', 0))} | "
            f"分享: {_format_count(stat.get('share', 0))}",
        ]

        if info.get("duration") and info["duration"] != "0:00":
            lines.append(f"时长: {info['duration']}")
        if info.get("videos", 1) > 1:
            lines.append(f"共 {info['videos']} P")
        if info.get("tags"):
            lines.append(f"标签: {' | '.join(info['tags'])}")

        if config.get("show_description", False) and info.get("description"):
            max_len = config.get("max_desc_length", 100)
            desc = info["description"][:max_len]
            if len(info["description"]) > max_len:
                desc += "..."
            lines.extend(["", f"> {desc}"])

        if comments_text:
            lines.extend(["", "**热门评论**", comments_text])

        if bvid:
            lines.extend(["", f"[查看原视频](https://www.bilibili.com/video/{bvid})"])

        return "\n".join(lines)

    @classmethod
    def _build_text(cls, info: dict, config: dict, comments_text: str) -> str:
        stat = info.get("stat", {})
        owner = info.get("owner", {})
        bvid = info.get("bvid", "")

        lines = [
            info["title"],
            f"UP主: {owner.get('name', '未知')}",
            "----------",
            f"播放: {_format_count(stat.get('view', 0))}  "
            f"弹幕: {_format_count(stat.get('danmaku', 0))}  "
            f"点赞: {_format_count(stat.get('like', 0))}",
            f"投币: {_format_count(stat.get('coin', 0))}  "
            f"收藏: {_format_count(stat.get('favorite', 0))}  "
            f"分享: {_format_count(stat.get('share', 0))}",
        ]

        if info.get("duration") and info["duration"] != "0:00":
            lines.append(f"时长: {info['duration']}")
        if info.get("videos", 1) > 1:
            lines.append(f"共 {info['videos']} P")
        if info.get("tags"):
            lines.append(f"标签: {' | '.join(info['tags'])}")

        if config.get("show_description", False) and info.get("description"):
            max_len = config.get("max_desc_length", 100)
            desc = info["description"][:max_len]
            if len(info["description"]) > max_len:
                desc += "..."
            lines.extend(["", desc])

        if comments_text:
            lines.extend(["", "── 热门评论 ──", comments_text])

        if bvid:
            lines.extend(["", f"https://www.bilibili.com/video/{bvid}"])

        return "\n".join(lines)

    @classmethod
    def build_comments_html(cls, comments: list) -> str:
        items = []
        for i, c in enumerate(comments, 1):
            content = c["content"]
            if len(content) > 80:
                content = content[:80] + "..."
            content = content.replace("\n", "<br>")
            like_text = (
                f' <span style="color: {cls.SECONDARY_COLOR};">({_format_count(c["like"])})</span>'
                if c["like"] > 0
                else ""
            )
            items.append(
                f'<div style="margin-bottom: 4px; font-size: 12px;">'
                f'<span style="font-weight: bold;">{i}. {c["user"]}</span>: '
                f"{content}{like_text}"
                f"</div>"
            )
        return "".join(items)

    @classmethod
    def build_comments_markdown(cls, comments: list) -> str:
        lines = []
        for i, c in enumerate(comments, 1):
            content = c["content"]
            if len(content) > 80:
                content = content[:80] + "..."
            content = content.replace("\n", " ")
            like_text = f" ({_format_count(c['like'])})" if c["like"] > 0 else ""
            lines.append(f"{i}. **{c['user']}**: {content}{like_text}")
        return "\n".join(lines)

    @classmethod
    def build_comments_text(cls, comments: list) -> str:
        lines = []
        for i, c in enumerate(comments, 1):
            content = c["content"]
            if len(content) > 80:
                content = content[:80] + "..."
            content = content.replace("\n", " ")
            like_text = f" ({_format_count(c['like'])})" if c["like"] > 0 else ""
            lines.append(f"{i}. {c['user']}: {content}{like_text}")
        return "\n".join(lines)


class BiliVideoParser:
    def __init__(self, logger, config: dict):
        self.logger = logger
        self.config = config
        self._cache: Dict[str, Tuple[dict, float]] = {}
        self._cache_ttl = config.get("cache_ttl", 600)

    async def resolve_short_url(self, short_code: str) -> Optional[tuple]:
        url = f"https://b23.tv/{short_code}"
        try:
            async with aiohttp.ClientSession(
                timeout=aiohttp.ClientTimeout(total=10),
            ) as session:
                async with session.get(url, allow_redirects=False) as resp:
                    if resp.status in (301, 302):
                        redirect_url = resp.headers.get("Location", "")
                        return self._classify_url(redirect_url)
            return None
        except Exception as e:
            self.logger.warning(f"解析短链接失败: {url} - {e}")
            return None

    @staticmethod
    def _classify_url(url: str) -> Optional[tuple]:
        match = re.search(
            r"bilibili\.com/video/(BV\w+|av\d+)", url, re.IGNORECASE
        )
        if match:
            return ("video", BiliVideoParser._normalize_video_id(match.group(1)))
        match = re.search(r"bilibili\.com/opus/(\d+)", url)
        if match:
            return ("opus", match.group(1))
        match = re.search(r"bilibili\.com/dynamic/(\d+)", url)
        if match:
            return ("opus", match.group(1))
        match = re.search(r"t\.bilibili\.com/(\d+)", url)
        if match:
            return ("opus", match.group(1))
        match = re.search(r"bilibili\.com/read/cv(\d+)", url, re.IGNORECASE)
        if match:
            return ("article", match.group(1))
        match = re.search(r"live\.bilibili\.com/(\d+)", url)
        if match:
            return ("live", match.group(1))
        match = re.search(r"bangumi/play/ep(\d+)", url, re.IGNORECASE)
        if match:
            return ("bangumi", f"ep:{match.group(1)}")
        match = re.search(r"bangumi/play/ss(\d+)", url, re.IGNORECASE)
        if match:
            return ("bangumi", f"ss:{match.group(1)}")
        return None

    @staticmethod
    def _normalize_video_id(vid: str) -> str:
        if vid[:2].lower() == "bv":
            return "BV" + vid[2:]
        return vid

    def extract_ids(self, text: str) -> List[tuple]:
        results = []
        seen = set()

        def add(item):
            if item not in seen:
                seen.add(item)
                results.append(item)

        for match in _BILI_LINK_REGEX.finditer(text):
            gd = match.groupdict()
            if gd.get("full_video"):
                add(("video", self._normalize_video_id(gd["full_video"])))
            elif gd.get("opus"):
                add(("opus", gd["opus"]))
            elif gd.get("dynamic"):
                add(("opus", gd["dynamic"]))
            elif gd.get("t_dynamic"):
                add(("opus", gd["t_dynamic"]))
            elif gd.get("article"):
                add(("article", gd["article"]))
            elif gd.get("live"):
                add(("live", gd["live"]))
            elif gd.get("bangumi_ep"):
                add(("bangumi", f"ep:{gd['bangumi_ep']}"))
            elif gd.get("bangumi_ss"):
                add(("bangumi", f"ss:{gd['bangumi_ss']}"))
            elif gd.get("short"):
                add(("short", gd["short"]))
            elif gd.get("bare_video"):
                add(("video", self._normalize_video_id(gd["bare_video"])))
            elif gd.get("bare_article"):
                add(("article", gd["bare_article"][2:]))
        return results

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

    async def parse_video(self, video_id: str) -> Optional[dict]:
        cached = self._get_cache(video_id)
        if cached:
            return cached

        try:
            if video_id[:2].upper() == "BV":
                v = video.Video(bvid="BV" + video_id[2:])
            elif video_id.startswith("av"):
                v = video.Video(aid=int(video_id[2:]))
            else:
                return None

            info = await v.get_info()
            stat = info.get("stat", {})

            result = {
                "bvid": info.get("bvid", ""),
                "aid": info.get("aid", 0),
                "title": info.get("title", "未知标题"),
                "cover": info.get("pic", ""),
                "duration": _format_duration(info.get("duration", 0)),
                "description": info.get("desc", ""),
                "pubdate": info.get("pubdate", 0),
                "owner": {
                    "name": info.get("owner", {}).get("name", "未知UP主"),
                    "face": info.get("owner", {}).get("face", ""),
                    "mid": info.get("owner", {}).get("mid", 0),
                },
                "stat": {
                    "view": stat.get("view", 0),
                    "danmaku": stat.get("danmaku", 0),
                    "like": stat.get("like", 0),
                    "coin": stat.get("coin", 0),
                    "favorite": stat.get("favorite", 0),
                    "share": stat.get("share", 0),
                    "reply": stat.get("reply", 0),
                },
                "tid": info.get("tid", 0),
                "videos": info.get("videos", 1),
            }

            try:
                tag_result = await v.get_tags()
                if isinstance(tag_result, list):
                    result["tags"] = [t.get("tag_name", "") for t in tag_result[:5]]
                else:
                    result["tags"] = []
            except Exception:
                result["tags"] = []

            self._set_cache(video_id, result)
            return result

        except Exception as e:
            self.logger.error(f"解析视频 {video_id} 失败: {e}")
            return None

    async def get_hot_comments(self, aid: int, count: int = 3) -> List[dict]:
        cache_key = f"comments_{aid}"
        cached = self._get_cache(cache_key)
        if cached:
            return cached[:count]

        try:
            comments_data = await comment.get_comments(
                oid=aid,
                type_=comment.CommentResourceType.VIDEO,
                order=comment.OrderType.LIKE,
            )

            comments = []
            for c in comments_data.get("replies", []) or []:
                member = c.get("member", {})
                content = c.get("content", {})
                comments.append(
                    {
                        "user": member.get("uname", "匿名"),
                        "content": content.get("message", ""),
                        "like": c.get("like", 0),
                    }
                )
                if len(comments) >= 10:
                    break

            self._set_cache(cache_key, comments)
            return comments[:count]

        except Exception as e:
            self.logger.warning(f"获取视频 av{aid} 评论失败: {e}")
            return []


class BiliVideoDownloader:
    _HEADERS = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Referer": "https://www.bilibili.com",
    }

    def __init__(self, logger, config: dict):
        self.logger = logger
        self.config = config

    async def download_video(self, video_id: str, page_index: int = 0) -> Optional[str]:
        try:
            if video_id[:2].upper() == "BV":
                v = video.Video(bvid=video_id)
            elif video_id.startswith("av"):
                v = video.Video(aid=int(video_id[2:]))
            else:
                return None

            download_url_data = await v.get_download_url(
                page_index=page_index, html5=True
            )
            detector = video.VideoDownloadURLDataDetecter(download_url_data)
            streams = detector.detect_all()

            download_url = None
            for stream in streams:
                if isinstance(stream, video.MP4StreamDownloadURL):
                    download_url = stream.url
                    break

            if not download_url:
                for stream in streams:
                    if isinstance(stream, video.FLVStreamDownloadURL):
                        download_url = stream.url
                        break

            if not download_url:
                if streams:
                    first = streams[0]
                    download_url = first.url if hasattr(first, "url") else None

            if not download_url:
                self.logger.error(f"未找到可用的视频流: {video_id}")
                return None

            max_file_size = self.config.get("max_file_size", 104857600)

            try:
                async with aiohttp.ClientSession(
                    timeout=aiohttp.ClientTimeout(total=10),
                    headers=self._HEADERS,
                ) as session:
                    async with session.head(download_url) as resp:
                        if resp.status == 200:
                            content_length = int(resp.headers.get("Content-Length", 0))
                            if content_length > max_file_size:
                                self.logger.warning(
                                    f"视频文件过大: {content_length} > {max_file_size}"
                                )
                                return "TOO_LARGE"
            except Exception:
                pass

            fd, temp_path = tempfile.mkstemp(suffix=".mp4", prefix="bili_")
            os.close(fd)

            try:
                async with aiohttp.ClientSession(
                    timeout=aiohttp.ClientTimeout(total=300),
                    headers=self._HEADERS,
                ) as session:
                    async with session.get(download_url) as resp:
                        if resp.status != 200:
                            self.logger.error(f"下载视频流失败: HTTP {resp.status}")
                            os.unlink(temp_path)
                            return None

                        total_size = 0
                        with open(temp_path, "wb") as f:
                            async for chunk in resp.content.iter_chunked(8192):
                                total_size += len(chunk)
                                if total_size > max_file_size:
                                    self.logger.warning(
                                        f"视频文件超过大小限制: {total_size} > {max_file_size}"
                                    )
                                    f.close()
                                    os.unlink(temp_path)
                                    return None
                                f.write(chunk)

                self.logger.info(f"视频下载完成: {video_id} ({total_size} bytes)")
                return temp_path

            except Exception:
                if os.path.exists(temp_path):
                    os.unlink(temp_path)
                raise

        except Exception as e:
            self.logger.error(f"下载视频 {video_id} 失败: {e}")
            return None


class Main(BaseModule):
    min_sdk_version = "2.10.0"

    def __init__(self):
        self.sdk = sdk
        self.logger = sdk.logger.get_child("BiliParser")
        self.config = self._load_config()
        self.parser = BiliVideoParser(self.logger, self.config)
        self.content_parser = BiliContentParser(self.logger, self.config)
        self.renderer = MoeRenderer(sdk, self.logger, self.config)

    @staticmethod
    def get_load_strategy():
        from ErisPulse.loaders import ModuleLoadStrategy

        return ModuleLoadStrategy(
            lazy_load=False,
            priority=0,
        )

    def _load_config(self) -> dict:
        config = sdk.config.getConfig("BiliParser")
        if not config:
            default_config = {
                "auto_parse": True,
                "show_cover": True,
                "show_comments": True,
                "comment_count": 3,
                "show_description": False,
                "max_desc_length": 100,
                "cache_ttl": 600,
                "max_videos_per_message": 3,
                "enable_download": True,
                "download_cooldown": 60,
                "max_file_size": 104857600,
                "download_retries": 3,
                "render_mode": "auto",
                "render_width": 880,
                "theme_mode": "auto",
            }
            sdk.config.setConfig("BiliParser", default_config, immediate=True)
            self.logger.info("已创建默认配置")
            return default_config
        return config

    async def on_load(self, event):
        self._register_commands()
        self._register_settings_command()

        if self.config.get("auto_parse", True):
            self._register_auto_parse()

        self.logger.info("BiliParser 模块已加载")

    async def on_unload(self, event):
        self.logger.info("BiliParser 模块已卸载")

    def _register_commands(self):
        @command(
            "bili",
            help="解析B站链接（视频/动态/专栏/直播/番剧）",
        )
        async def bili_cmd(event):
            event.mark_processed()
            args = event.get_command_args()
            if not args:
                await event.reply("用法: /bili <BV号/AV号/链接>")
                return

            text = " ".join(args)
            ids = self.parser.extract_ids(text)

            resolved_ids = await self._resolve_all_ids(ids)
            if not resolved_ids:
                await event.reply("未找到有效的B站链接")
                return

            await self._send_content(event, resolved_ids[0])

    _SEND_MODE_MAP = {
        "only_info": "只发详情",
        "only_video": "只发视频",
        "both": "都发送",
    }

    def _register_settings_command(self):
        @command("bili_set", help="Bili解析姬设置")
        async def bili_set_cmd(event):
            conv = event.conversation(timeout=60)
            chat_key = self._chat_key(event)

            while True:
                settings = self._get_chat_settings(chat_key)
                auto_dl = settings.get("auto_download", False)
                send_mode = settings.get("send_mode", "only_info")
                dl_status = "开启" if auto_dl else "关闭"
                mode_label = self._SEND_MODE_MAP.get(send_mode, send_mode)

                choice = await conv.choose(
                    "Bili解析姬设置",
                    ["返回", f"自动下载: {dl_status}", f"发送模式: {mode_label}"],
                )

                if choice is None or choice == 0:
                    return

                if choice == 1:
                    new_val = not auto_dl
                    settings["auto_download"] = new_val
                    self.sdk.storage.set(f"biliparser_settings:{chat_key}", settings)
                    new_status = "开启" if new_val else "关闭"
                    await conv.say(f"自动下载已切换为: {new_status}")

                elif choice == 2:
                    mode_choice = await conv.choose(
                        "选择发送模式\n自动下载关闭时: 始终只发详情\n自动下载开启时生效",
                        ["只发详情", "只发视频", "都发送"],
                    )
                    if mode_choice is None:
                        continue
                    mode_keys = ["only_info", "only_video", "both"]
                    new_mode = mode_keys[mode_choice]
                    settings["send_mode"] = new_mode
                    self.sdk.storage.set(f"biliparser_settings:{chat_key}", settings)
                    await conv.say(f"发送模式已设置为: {self._SEND_MODE_MAP[new_mode]}")

    def _chat_key(self, event) -> str:
        platform = event.get_platform()
        if event.is_private_message():
            return f"{platform}:user:{event.get_user_id()}"
        return f"{platform}:group:{event.get_group_id()}"

    def _get_chat_settings(self, chat_key: str) -> dict:
        return self.sdk.storage.get(f"biliparser_settings:{chat_key}", {})

    def _register_auto_parse(self):
        @message.on_message(priority=50)
        async def auto_parse_handler(event):
            if event.is_command():
                return

            text = event.get_text()
            if not text:
                return

            ids = self.parser.extract_ids(text)
            if not ids:
                return

            chat_key = self._chat_key(event)
            chat_settings = self._get_chat_settings(chat_key)
            auto_download = chat_settings.get("auto_download", False)
            send_mode = chat_settings.get("send_mode", "only_info")

            resolved_ids = await self._resolve_all_ids(ids)
            max_count = self.config.get("max_videos_per_message", 3)

            for content_id in resolved_ids[:max_count]:
                if content_id[0] == "video" and auto_download:
                    if send_mode == "only_video":
                        await self._send_video_file(event, content_id[1])
                    elif send_mode == "both":
                        await self._send_video_info(
                            event, content_id[1], skip_download_hint=True
                        )
                        await self._send_video_file(event, content_id[1])
                    else:
                        await self._send_video_info(
                            event, content_id[1], skip_download_hint=True
                        )
                        await self._send_video_file(event, content_id[1])
                else:
                    await self._send_content(event, content_id)

    _WATCH_KEYWORDS = frozenset(
        {
            "看看",
            "想看",
            "我要看",
            "我想看",
            "看这个",
            "看看这个",
            "看视频",
            "播放",
            "下载",
            "发视频",
            "发来",
            "watch",
            "play",
            "download",
            "video",
        }
    )

    def _is_watch_intent(self, text: str) -> bool:
        cleaned = _BILI_LINK_REGEX.sub("", text)
        text_lower = cleaned.lower()
        return any(kw in text_lower for kw in self._WATCH_KEYWORDS)

    async def _send_video_file(self, event, video_id: str):
        user_key = f"{event.get_platform()}:{event.get_user_id()}"
        cooldown = self.config.get("download_cooldown", 60)
        now = time.time()
        if not hasattr(self, "_download_cooldowns"):
            self._download_cooldowns = {}
        last = self._download_cooldowns.get(user_key, 0)
        if now - last < cooldown:
            remaining = int(cooldown - (now - last))
            await event.reply(f"操作太频繁，请 {remaining} 秒后再试")
            return
        self._download_cooldowns[user_key] = now

        await event.reply("正在下载视频，请稍候...")

        max_retries = self.config.get("download_retries", 3)

        for attempt in range(max_retries):
            if attempt > 0:
                self.logger.info(f"下载重试 ({attempt + 1}/{max_retries}): {video_id}")

            downloader = BiliVideoDownloader(self.logger, self.config)
            result = await downloader.download_video(video_id)

            if result == "TOO_LARGE":
                size_mb = self.config.get("max_file_size", 104857600) / 1024 / 1024
                await event.reply(
                    f"该视频文件过大（超过 {size_mb:.0f}MB），无法下载发送"
                )
                return

            if not result:
                if attempt < max_retries - 1:
                    continue
                await event.reply("视频下载失败，请稍后重试")
                return

            sent = False
            try:
                await event.reply(result, method="Video")
                sent = True
            except Exception:
                try:
                    await event.reply(result, method="File")
                    sent = True
                except Exception as e:
                    self.logger.error(
                        f"发送视频文件失败 (尝试 {attempt + 1}/{max_retries}): {e}"
                    )
            finally:
                try:
                    os.unlink(result)
                except Exception:
                    pass

            if sent:
                return

        await event.reply("视频下载失败，请稍后重试")

    async def _handle_download_reply(self, reply_event, video_id: str):
        text = reply_event.get_text().strip()
        if "我要看" not in text and "看这个" not in text:
            return
        await self._send_video_file(reply_event, video_id)

    async def _resolve_all_ids(self, ids: list) -> List[tuple]:
        resolved = []
        for item in ids:
            if isinstance(item, tuple) and item[0] == "short":
                real_id = await self.parser.resolve_short_url(item[1])
                if real_id:
                    resolved.append(real_id)
            elif isinstance(item, tuple):
                resolved.append(item)
            else:
                resolved.append(("video", item))
        return resolved

    def _render_enabled(self) -> bool:
        return self.config.get("render_mode", "auto") != "off"

    async def _send_content(self, event, content_id: tuple):
        if content_id[0] == "video":
            await self._send_video_info(event, content_id[1])
        else:
            await self._send_generic_info(event, content_id)

    async def _send_generic_info(self, event, content_id: tuple):
        content_type, cid = content_id
        info = await self.content_parser.parse(content_type, cid)
        if not info:
            await event.reply("解析失败，该内容可能需要登录或已失效")
            return

        if self._render_enabled():
            png = await self.renderer.render(info)
            if png:
                try:
                    await event.reply(png, method="Image")
                    return
                except Exception as e:
                    self.logger.warning(f"发送渲染卡片失败: {e}")

        templates = build_card(info, self.config)
        platform = event.get_platform()
        fmt_name, content = self._select_best_format(platform, templates)

        if content_type == "opus":
            for url in info.get("images") or []:
                try:
                    await event.reply(url, method="Image")
                except Exception as e:
                    self.logger.debug(f"发送动态图片失败: {e}")
        elif info.get("cover"):
            try:
                await event.reply(info["cover"], method="Image")
            except Exception as e:
                self.logger.debug(f"发送封面图失败: {e}")

        try:
            await event.reply(content, method=fmt_name)
        except Exception:
            await event.reply(templates["text"])

    async def _register_download_wait(self, event, video_id: str):
        async def on_download_reply(reply_event):
            await self._handle_download_reply(reply_event, video_id)

        await event.wait_reply(
            timeout=60,
            callback=on_download_reply,
        )

    def _select_best_format(self, platform: str, templates: Dict[str, str]) -> tuple:
        try:
            supported_methods = sdk.adapter.list_sends(platform)
            if "Html" in supported_methods:
                return ("Html", templates["html"])
            elif "Markdown" in supported_methods:
                return ("Markdown", templates["markdown"])
            else:
                return ("Text", templates["text"])
        except Exception:
            return ("Text", templates["text"])

    async def _send_video_info(
        self, event, video_id: str, skip_download_hint: bool = False
    ):
        info = await self.parser.parse_video(video_id)
        if not info:
            return

        comments = []
        show_comments = self.config.get("show_comments", True)
        comment_count = self.config.get("comment_count", 3)

        if show_comments and info.get("aid"):
            comments = await self.parser.get_hot_comments(info["aid"], comment_count)

        comments_html = BiliTemplates.build_comments_html(comments) if comments else ""
        comments_md = (
            BiliTemplates.build_comments_markdown(comments) if comments else ""
        )
        comments_text = BiliTemplates.build_comments_text(comments) if comments else ""

        download_enabled = (
            not skip_download_hint and self.config.get("enable_download", True)
        )

        if self._render_enabled():
            png = await self.renderer.render(
                {**info, "type": "video"},
                comments_html=comments_html,
                download_hint=download_enabled,
            )
            if png:
                try:
                    await event.reply(png, method="Image")
                except Exception as e:
                    self.logger.warning(f"发送渲染卡片失败: {e}")
                else:
                    if download_enabled:
                        await self._register_download_wait(event, video_id)
                    return

        templates_set = {
            "html": BiliTemplates._build_html(info, self.config, comments_html),
            "markdown": BiliTemplates._build_markdown(info, self.config, comments_md),
            "text": BiliTemplates._build_text(info, self.config, comments_text),
        }

        platform = event.get_platform()
        fmt_name, content = self._select_best_format(platform, templates_set)

        if self.config.get("show_cover", True) and info.get("cover"):
            try:
                await event.reply(info["cover"], method="Image")
            except Exception as e:
                self.logger.debug(f"发送封面图失败: {e}")

        if download_enabled:
            download_hint = "\n\n想看这个视频吗？回复：`我要看这个`"
            content += download_hint

        try:
            await event.reply(content, method=fmt_name)
        except Exception:
            await event.reply(templates_set["text"])

        if download_enabled:
            await self._register_download_wait(event, video_id)
