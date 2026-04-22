"""
自动浏览引擎

定时刷小红书推荐和搜索感兴趣的内容，模拟真人浏览行为。
支持自动点赞、收藏，并记录浏览历史供分享使用。
"""

import asyncio
import json
import logging
import os
import random
import time
from dataclasses import dataclass, field
from typing import Any

from .xhs_bridge import XhsBridge, XhsBridgeError

logger = logging.getLogger("xhs_auto_browser")


@dataclass
class BrowseRecord:
    """一条浏览记录"""
    feed_id: str = ""
    xsec_token: str = ""
    title: str = ""
    author: str = ""
    liked_count: str = ""
    collected_count: str = ""
    cover: str = ""
    note_type: str = ""
    browse_time: float = 0.0
    liked: bool = False
    collected: bool = False
    interest_score: float = 0.0

    def to_dict(self) -> dict:
        return {
            "feed_id": self.feed_id,
            "xsec_token": self.xsec_token,
            "title": self.title,
            "author": self.author,
            "liked_count": self.liked_count,
            "collected_count": self.collected_count,
            "note_type": self.note_type,
            "browse_time": self.browse_time,
            "liked": self.liked,
            "collected": self.collected,
            "interest_score": self.interest_score,
        }

    def brief(self) -> str:
        """简短描述"""
        t = self.title[:25] if self.title else "(无标题)"
        actions = []
        if self.liked:
            actions.append("赞")
        if self.collected:
            actions.append("藏")
        action_str = f" [{'|'.join(actions)}]" if actions else ""
        return f"{t} (by {self.author}){action_str}"


@dataclass
class BrowseSession:
    """一次浏览会话的结果"""
    records: list[BrowseRecord] = field(default_factory=list)
    total_liked: int = 0
    total_collected: int = 0
    strategy: str = ""  # "feed" | "search:关键词"
    error: str = ""


class AutoBrowser:
    """自动浏览引擎"""

    def __init__(
        self,
        bridge: XhsBridge,
        interests: list[str],
        like_probability: float = 0.3,
        collect_probability: float = 0.1,
        max_likes_per_session: int = 3,
        max_collects_per_session: int = 1,
        data_dir: str = "",
    ):
        self.bridge = bridge
        self.interests = interests
        self.like_probability = like_probability
        self.collect_probability = collect_probability
        self.max_likes_per_session = max_likes_per_session
        self.max_collects_per_session = max_collects_per_session
        self.data_dir = data_dir

        # 状态
        self._seen_ids: set[str] = set()
        self._browse_history: list[BrowseRecord] = []
        self._total_stats = {
            "total_browsed": 0,
            "total_liked": 0,
            "total_collected": 0,
            "sessions": 0,
        }

        # 加载持久化数据
        self._load_data()

    # ==================== 浏览逻辑 ====================

    async def browse_once(self, mood: str = "neutral") -> BrowseSession:
        """执行一次浏览会话。

        随机选择策略：刷推荐 or 搜索关键词。
        """
        # 随机选择策略
        if random.random() < 0.4 and self.interests:
            keyword = random.choice(self.interests)
            return await self._browse_by_search(keyword, mood)
        else:
            return await self._browse_feed(mood)

    async def _browse_feed(self, mood: str) -> BrowseSession:
        """浏览推荐 Feed"""
        session = BrowseSession(strategy="feed")

        try:
            result = await self.bridge.list_feeds()
        except XhsBridgeError as e:
            session.error = str(e)
            logger.error("获取推荐失败: %s", e)
            return session

        feeds = result.get("feeds", [])
        if not feeds:
            session.error = "推荐列表为空"
            return session

        await self._process_feeds(feeds, session, mood)
        return session

    async def _browse_by_search(self, keyword: str, mood: str) -> BrowseSession:
        """搜索关键词浏览"""
        session = BrowseSession(strategy=f"search:{keyword}")

        try:
            result = await self.bridge.search_feeds(keyword)
        except XhsBridgeError as e:
            session.error = str(e)
            logger.error("搜索 '%s' 失败: %s", keyword, e)
            return session

        feeds = result.get("feeds", [])
        if not feeds:
            session.error = f"搜索 '{keyword}' 无结果"
            return session

        await self._process_feeds(feeds, session, mood)
        return session

    async def _process_feeds(
        self, feeds: list[dict], session: BrowseSession, mood: str
    ) -> None:
        """处理一批 feed，过滤、评分、互动。"""
        for feed_data in feeds:
            feed_id = feed_data.get("id", "")
            if not feed_id or feed_id in self._seen_ids:
                continue

            self._seen_ids.add(feed_id)

            record = BrowseRecord(
                feed_id=feed_id,
                xsec_token=feed_data.get("xsecToken", ""),
                title=feed_data.get("displayTitle", ""),
                author=feed_data.get("user", {}).get("nickname", ""),
                liked_count=feed_data.get("interactInfo", {}).get("likedCount", "0"),
                collected_count=feed_data.get("interactInfo", {}).get("collectedCount", "0"),
                cover=feed_data.get("cover", ""),
                note_type=feed_data.get("type", ""),
                browse_time=time.time(),
            )

            # 计算兴趣分
            record.interest_score = self._calculate_interest(record)

            # 根据兴趣分和概率决定互动
            if record.interest_score > 0.5:
                # 点赞
                if (
                    session.total_liked < self.max_likes_per_session
                    and random.random() < self.like_probability * record.interest_score
                ):
                    try:
                        await self.bridge.like_feed(feed_id, record.xsec_token)
                        record.liked = True
                        session.total_liked += 1
                        logger.info("自动点赞: %s", record.brief())
                        # 点赞后随机等待，模拟真人
                        await asyncio.sleep(random.uniform(2, 5))
                    except XhsBridgeError as e:
                        logger.warning("点赞失败: %s", e)

                # 收藏
                if (
                    session.total_collected < self.max_collects_per_session
                    and random.random() < self.collect_probability * record.interest_score
                ):
                    try:
                        await self.bridge.favorite_feed(feed_id, record.xsec_token)
                        record.collected = True
                        session.total_collected += 1
                        logger.info("自动收藏: %s", record.brief())
                        await asyncio.sleep(random.uniform(2, 5))
                    except XhsBridgeError as e:
                        logger.warning("收藏失败: %s", e)

            session.records.append(record)
            self._browse_history.append(record)

            # 每看一篇帖子之间随机等待
            await asyncio.sleep(random.uniform(1, 3))

        # 更新统计
        self._total_stats["total_browsed"] += len(session.records)
        self._total_stats["total_liked"] += session.total_liked
        self._total_stats["total_collected"] += session.total_collected
        self._total_stats["sessions"] += 1

        # 保存数据
        self._save_data()

    def _calculate_interest(self, record: BrowseRecord) -> float:
        """根据兴趣关键词计算帖子兴趣分 (0-1)。"""
        if not self.interests:
            return 0.5

        title = (record.title or "").lower()
        score = 0.3  # 基础分

        for interest in self.interests:
            if interest.lower() in title:
                score += 0.4
                break

        # 热度加成
        try:
            likes = int(record.liked_count) if record.liked_count.isdigit() else 0
            if likes > 1000:
                score += 0.2
            elif likes > 100:
                score += 0.1
        except (ValueError, AttributeError):
            pass

        return min(1.0, score)

    # ==================== 历史记录 ====================

    def get_recent_records(self, count: int = 10) -> list[BrowseRecord]:
        """获取最近的浏览记录。"""
        return self._browse_history[-count:]

    def get_shareable_records(self, count: int = 3) -> list[BrowseRecord]:
        """获取适合分享的高质量浏览记录。"""
        scored = [
            r for r in self._browse_history[-50:]
            if r.interest_score > 0.5
        ]
        scored.sort(key=lambda r: r.interest_score, reverse=True)
        return scored[:count]

    def get_stats(self) -> dict:
        """获取统计数据。"""
        return dict(self._total_stats)

    # ==================== 持久化 ====================

    def _load_data(self) -> None:
        """加载持久化数据。"""
        if not self.data_dir:
            return

        # 加载已浏览 ID
        seen_file = os.path.join(self.data_dir, "seen_ids.json")
        if os.path.exists(seen_file):
            try:
                with open(seen_file, "r", encoding="utf-8") as f:
                    self._seen_ids = set(json.load(f))
                # 只保留最近 5000 个
                if len(self._seen_ids) > 5000:
                    self._seen_ids = set(list(self._seen_ids)[-5000:])
            except Exception as e:
                logger.warning("加载 seen_ids 失败: %s", e)

        # 加载统计
        stats_file = os.path.join(self.data_dir, "stats.json")
        if os.path.exists(stats_file):
            try:
                with open(stats_file, "r", encoding="utf-8") as f:
                    self._total_stats.update(json.load(f))
            except Exception as e:
                logger.warning("加载 stats 失败: %s", e)

        # 加载最近浏览历史（只保留最近 100 条）
        history_file = os.path.join(self.data_dir, "browse_history.json")
        if os.path.exists(history_file):
            try:
                with open(history_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                for item in data[-100:]:
                    record = BrowseRecord(
                        feed_id=item.get("feed_id", ""),
                        xsec_token=item.get("xsec_token", ""),
                        title=item.get("title", ""),
                        author=item.get("author", ""),
                        liked_count=item.get("liked_count", "0"),
                        collected_count=item.get("collected_count", "0"),
                        note_type=item.get("note_type", ""),
                        browse_time=item.get("browse_time", 0),
                        liked=item.get("liked", False),
                        collected=item.get("collected", False),
                        interest_score=item.get("interest_score", 0),
                    )
                    self._browse_history.append(record)
            except Exception as e:
                logger.warning("加载 browse_history 失败: %s", e)

    def _save_data(self) -> None:
        """保存持久化数据。"""
        if not self.data_dir:
            return

        os.makedirs(self.data_dir, exist_ok=True)

        # 保存已浏览 ID（只保留最近 5000 个）
        seen_file = os.path.join(self.data_dir, "seen_ids.json")
        try:
            ids = list(self._seen_ids)[-5000:]
            with open(seen_file, "w", encoding="utf-8") as f:
                json.dump(ids, f, ensure_ascii=False)
        except Exception as e:
            logger.warning("保存 seen_ids 失败: %s", e)

        # 保存统计
        stats_file = os.path.join(self.data_dir, "stats.json")
        try:
            with open(stats_file, "w", encoding="utf-8") as f:
                json.dump(self._total_stats, f, ensure_ascii=False)
        except Exception as e:
            logger.warning("保存 stats 失败: %s", e)

        # 保存浏览历史（只保留最近 200 条）
        history_file = os.path.join(self.data_dir, "browse_history.json")
        try:
            data = [r.to_dict() for r in self._browse_history[-200:]]
            with open(history_file, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
        except Exception as e:
            logger.warning("保存 browse_history 失败: %s", e)
