"""
AstrBot 小红书浏览器插件 - 让机器人刷小红书

基于 xiaohongshu-skills 项目的 Bridge 模式，通过浏览器扩展控制用户真实浏览器。

命令:
  /xhs          - 查看帮助
  /xhs_status   - 查看状态和统计
  /xhs_login    - 检查/触发登录
  /xhs_logout   - 退出登录
  /xhs_browse   - 手动刷一次小红书
  /xhs_search   - 搜索小红书
  /xhs_detail   - 查看笔记详情
  /xhs_like     - 点赞笔记
  /xhs_collect  - 收藏笔记
  /xhs_comment  - 评论笔记
  /xhs_history  - 查看浏览历史
  /xhs_toggle   - 开关自动浏览
"""

import asyncio
import logging
import os
import random
import time

from astrbot.api.star import Context, Star
from astrbot.api.event import AstrMessageEvent
from astrbot.core.star.register import register_command

from .core.xhs_bridge import XhsBridge, XhsBridgeError
from .core.auto_browser import AutoBrowser, BrowseSession

logger = logging.getLogger("xhs_browser_plugin")


class XhsBrowserPlugin(Star):
    """小红书浏览器插件 - 让机器人像真人一样刷小红书

    /xhs          - 查看帮助
    /xhs_status   - 查看状态
    /xhs_login    - 登录小红书
    /xhs_browse   - 刷一次小红书
    /xhs_search   - 搜索小红书
    /xhs_toggle   - 开关自动浏览
    """

    def __init__(self, context: Context, config: dict = None):
        super().__init__(context, config)

        self.config = config or {}

        # 数据目录
        plugin_dir = os.path.dirname(os.path.abspath(__file__))
        self.data_dir = os.path.join(plugin_dir, "data")
        os.makedirs(self.data_dir, exist_ok=True)

        # 读取配置
        self.xhs_skills_path = self.config.get("xhs_skills_path", "")
        self.bridge_url = self.config.get("bridge_url", "ws://localhost:9333")
        self.python_path = self.config.get("python_path", "")
        self.auto_browse_enabled = self.config.get("auto_browse_enabled", False)
        self.browse_interval_min = self.config.get("browse_interval_min", 30)
        self.browse_interval_max = self.config.get("browse_interval_max", 90)
        self.share_to_chat = self.config.get("share_to_chat", True)
        self.owner_session_id = self.config.get("owner_session_id", "")

        # 兴趣列表
        interests_str = self.config.get("interests", "美食,旅行,摄影,音乐,穿搭")
        if isinstance(interests_str, str):
            self.interests = [i.strip() for i in interests_str.split(",") if i.strip()]
        else:
            self.interests = interests_str or []

        # 初始化 Bridge
        self.bridge: XhsBridge | None = None
        self.auto_browser: AutoBrowser | None = None
        self._browse_task: asyncio.Task | None = None
        self._running = False

        if self.xhs_skills_path:
            try:
                self.bridge = XhsBridge(
                    xhs_skills_path=self.xhs_skills_path,
                    bridge_url=self.bridge_url,
                    python_path=self.python_path,
                )
                self.auto_browser = AutoBrowser(
                    bridge=self.bridge,
                    interests=self.interests,
                    like_probability=self.config.get("auto_like_probability", 0.3),
                    collect_probability=self.config.get("auto_collect_probability", 0.1),
                    max_likes_per_session=self.config.get("max_likes_per_session", 3),
                    max_collects_per_session=self.config.get("max_collects_per_session", 1),
                    data_dir=self.data_dir,
                )
                logger.info("[XHS] 插件初始化完成，skills路径: %s", self.xhs_skills_path)
            except FileNotFoundError as e:
                logger.error("[XHS] 初始化失败: %s", e)
        else:
            logger.warning("[XHS] 未配置 xhs_skills_path，请在插件配置中填写")

    # ==================== 生命周期 ====================

    async def initialize(self):
        """插件激活"""
        logger.info("[XHS] 小红书浏览器插件已激活")

        if self.bridge and self.auto_browse_enabled:
            self._running = True
            self._browse_task = asyncio.create_task(self._auto_browse_loop())
            logger.info("[XHS] 自动浏览已启动")

    async def terminate(self):
        """插件停用"""
        self._running = False
        if self._browse_task:
            self._browse_task.cancel()
        if self.auto_browser:
            self.auto_browser._save_data()
        logger.info("[XHS] 小红书浏览器插件已停用")

    # ==================== 自动浏览循环 ====================

    async def _auto_browse_loop(self):
        """自动浏览主循环"""
        await asyncio.sleep(random.uniform(30, 120))

        while self._running:
            try:
                if self.auto_browse_enabled and self.auto_browser:
                    session = await self.auto_browser.browse_once()
                    if session.records:
                        logger.info(
                            "[XHS] 自动浏览完成: 策略=%s, 看了%d篇, 赞%d, 藏%d",
                            session.strategy,
                            len(session.records),
                            session.total_liked,
                            session.total_collected,
                        )

                interval = random.uniform(
                    self.browse_interval_min * 60,
                    self.browse_interval_max * 60,
                )
                logger.info("[XHS] 下次自动浏览在 %.0f 分钟后", interval / 60)
                await asyncio.sleep(interval)

            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error("[XHS] 自动浏览异常: %s", e, exc_info=True)
                await asyncio.sleep(300)

    # ==================== 辅助方法 ====================

    def _check_configured(self) -> str | None:
        """检查是否已配置，返回错误信息或 None。"""
        if not self.bridge:
            return (
                "插件未配置！请在 AstrBot 管理面板中设置:\n"
                "  xhs_skills_path = xiaohongshu-skills 项目路径\n\n"
                "例如: D:\\xiaohongshu\n\n"
                "还需要:\n"
                "1. 安装 xiaohongshu-skills 依赖: cd 项目目录 && uv sync\n"
                "2. 安装 Chrome 扩展: 加载 extension/ 目录\n"
                "3. 启动 Bridge Server: python scripts/bridge_server.py"
            )
        return None

    def _format_feeds(self, feeds: list[dict], max_count: int = 10) -> str:
        """格式化 feed 列表为可读文本。"""
        lines = []
        for i, feed in enumerate(feeds[:max_count], 1):
            title = feed.get("displayTitle", "(无标题)")[:30]
            user = feed.get("user", {}).get("nickname", "?")
            interact = feed.get("interactInfo", {})
            likes = interact.get("likedCount", "0")
            collects = interact.get("collectedCount", "0")
            feed_id = feed.get("id", "")
            note_type = "视频" if feed.get("video") else "图文"

            lines.append(
                f"  {i}. [{note_type}] {title}\n"
                f"     {user} | ♥{likes} 📁{collects}\n"
                f"     ID: {feed_id}"
            )
        return "\n".join(lines)

    def _format_session(self, session: BrowseSession) -> str:
        """格式化浏览会话结果。"""
        if session.error:
            return f"浏览出错了: {session.error}"

        if not session.records:
            return "这次没看到什么有意思的..."

        lines = [f"刷完了（{session.strategy}），看到了这些:"]
        for r in session.records[:8]:
            star = "★" if r.interest_score > 0.7 else "☆" if r.interest_score > 0.5 else "·"
            actions = []
            if r.liked:
                actions.append("已赞")
            if r.collected:
                actions.append("已藏")
            action_str = f" [{','.join(actions)}]" if actions else ""
            lines.append(f"  {star} {r.title[:25]} (by {r.author}){action_str}")

        lines.append(
            f"\n共浏览 {len(session.records)} 篇"
            f"，点赞 {session.total_liked}"
            f"，收藏 {session.total_collected}"
        )
        return "\n".join(lines)

    # ==================== 命令：帮助 ====================

    @register_command("xhs", alias={"小红书"})
    async def cmd_help(self, event: AstrMessageEvent):
        """小红书浏览器帮助"""
        help_text = (
            "小红书浏览器 - 让机器人也能刷小红书\n"
            "━━━━━━━━━━━━━━\n"
            "基础命令:\n"
            "  /xhs_login   - 登录小红书\n"
            "  /xhs_logout  - 退出登录\n"
            "  /xhs_status  - 查看状态\n"
            "━━━━━━━━━━━━━━\n"
            "浏览互动:\n"
            "  /xhs_browse  - 刷一次小红书\n"
            "  /xhs_search <关键词> - 搜索\n"
            "  /xhs_detail <笔记ID> <token> - 看详情\n"
            "  /xhs_like <笔记ID> <token> - 点赞\n"
            "  /xhs_collect <笔记ID> <token> - 收藏\n"
            "  /xhs_comment <笔记ID> <token> <内容> - 评论\n"
            "━━━━━━━━━━━━━━\n"
            "自动化:\n"
            "  /xhs_toggle  - 开关自动浏览\n"
            "  /xhs_history - 浏览历史\n"
            "━━━━━━━━━━━━━━\n"
            "前置条件:\n"
            "  1. 安装 xiaohongshu-skills 项目\n"
            "  2. Chrome 安装 XHS Bridge 扩展\n"
            "  3. 运行 bridge_server.py"
        )
        yield event.plain_result(help_text)

    # ==================== 命令：登录 ====================

    @register_command("xhs_login", alias={"小红书登录", "登录小红书"})
    async def cmd_login(self, event: AstrMessageEvent):
        """登录小红书（检查状态 / 获取二维码）"""
        err = self._check_configured()
        if err:
            yield event.plain_result(err)
            return

        yield event.plain_result("正在检查登录状态...")

        try:
            result = await self.bridge.check_login()
            if result.get("logged_in"):
                yield event.plain_result("已经登录小红书了！")
                return
        except XhsBridgeError as e:
            if e.exit_code == 1:
                # 未登录，继续获取二维码
                pass
            else:
                yield event.plain_result(f"检查登录失败: {e}")
                return

        # 获取二维码
        yield event.plain_result(
            "未登录，正在获取二维码...\n"
            "请确保:\n"
            "1. Bridge Server 已运行\n"
            "2. Chrome 已打开并安装了 XHS Bridge 扩展"
        )

        try:
            result = await self.bridge.get_qrcode()
            if result.get("logged_in"):
                yield event.plain_result("已经登录了！")
                return

            qrcode_path = result.get("qrcode_path", "")
            image_url = result.get("qrcode_image_url", "")
            login_url = result.get("qr_login_url", "")

            msg = "请用小红书 App 扫描二维码登录\n"
            if qrcode_path:
                msg += f"二维码文件: {qrcode_path}\n"
            if image_url and not image_url.startswith("data:"):
                msg += f"在线查看: {image_url}\n"
            if login_url:
                msg += f"或打开链接: {login_url}\n"
            msg += "\n扫码后发 /xhs_login 再次检查登录状态"

            yield event.plain_result(msg)

        except XhsBridgeError as e:
            yield event.plain_result(f"获取二维码失败: {e}")

    # ==================== 命令：登出 ====================

    @register_command("xhs_logout", alias={"小红书登出"})
    async def cmd_logout(self, event: AstrMessageEvent):
        """退出小红书登录"""
        err = self._check_configured()
        if err:
            yield event.plain_result(err)
            return

        try:
            result = await self.bridge.logout()
            yield event.plain_result(result.get("message", "已退出登录"))
        except XhsBridgeError as e:
            yield event.plain_result(f"退出失败: {e}")

    # ==================== 命令：状态 ====================

    @register_command("xhs_status", alias={"小红书状态", "xhs状态"})
    async def cmd_status(self, event: AstrMessageEvent):
        """查看小红书状态"""
        err = self._check_configured()
        if err:
            yield event.plain_result(err)
            return

        # 检查登录
        login_str = "未知"
        try:
            result = await self.bridge.check_login()
            login_str = "已登录" if result.get("logged_in") else "未登录"
        except XhsBridgeError:
            login_str = "未登录"

        # 统计
        stats = self.auto_browser.get_stats() if self.auto_browser else {}
        auto_str = "开启" if self.auto_browse_enabled else "关闭"

        info = (
            f"小红书浏览器状态\n"
            f"━━━━━━━━━━━━━━\n"
            f"登录状态: {login_str}\n"
            f"自动浏览: {auto_str}\n"
            f"浏览频率: {self.browse_interval_min}-{self.browse_interval_max} 分钟\n"
            f"兴趣关键词: {', '.join(self.interests)}\n"
            f"━━━━━━━━━━━━━━\n"
            f"累计浏览: {stats.get('total_browsed', 0)} 篇\n"
            f"累计点赞: {stats.get('total_liked', 0)}\n"
            f"累计收藏: {stats.get('total_collected', 0)}\n"
            f"浏览次数: {stats.get('sessions', 0)}"
        )
        yield event.plain_result(info)

    # ==================== 命令：浏览 ====================

    @register_command("xhs_browse", alias={"刷小红书", "看小红书", "xhs刷"})
    async def cmd_browse(self, event: AstrMessageEvent):
        """手动刷一次小红书"""
        err = self._check_configured()
        if err:
            yield event.plain_result(err)
            return

        if not self.auto_browser:
            yield event.plain_result("自动浏览引擎未初始化")
            return

        yield event.plain_result("好，我去刷一会儿小红书...")

        try:
            session = await self.auto_browser.browse_once()
            yield event.plain_result(self._format_session(session))
        except Exception as e:
            logger.error("[XHS] 浏览异常: %s", e, exc_info=True)
            yield event.plain_result(f"刷小红书出错了: {e}")

    # ==================== 命令：搜索 ====================

    @register_command("xhs_search", alias={"搜小红书", "xhs搜索"})
    async def cmd_search(self, event: AstrMessageEvent):
        """搜索小红书"""
        err = self._check_configured()
        if err:
            yield event.plain_result(err)
            return

        msg = event.get_message_str().strip()
        keyword = msg
        for prefix in ["/xhs_search", "/搜小红书", "/xhs搜索"]:
            keyword = keyword.replace(prefix, "").strip()

        if not keyword:
            yield event.plain_result("搜什么呢？用法: /xhs_search 关键词")
            return

        yield event.plain_result(f"搜一下「{keyword}」...")

        try:
            result = await self.bridge.search_feeds(keyword)
            feeds = result.get("feeds", [])
            count = result.get("count", len(feeds))

            if not feeds:
                yield event.plain_result(f"没搜到关于「{keyword}」的内容")
                return

            text = f"搜到了 {count} 条关于「{keyword}」的笔记:\n{self._format_feeds(feeds)}"
            yield event.plain_result(text)

        except XhsBridgeError as e:
            yield event.plain_result(f"搜索失败: {e}")

    # ==================== 命令：详情 ====================

    @register_command("xhs_detail", alias={"xhs详情"})
    async def cmd_detail(self, event: AstrMessageEvent):
        """查看笔记详情"""
        err = self._check_configured()
        if err:
            yield event.plain_result(err)
            return

        msg = event.get_message_str().strip()
        parts = msg.split()
        # 去掉命令本身
        args = [p for p in parts if not p.startswith("/")]

        if len(args) < 2:
            yield event.plain_result(
                "用法: /xhs_detail <笔记ID> <xsec_token>\n"
                "（可从搜索结果的 ID 字段获取）"
            )
            return

        feed_id, xsec_token = args[0], args[1]

        yield event.plain_result("正在获取笔记详情...")

        try:
            result = await self.bridge.get_feed_detail(feed_id, xsec_token)
            note = result.get("note", {})
            comments = result.get("comments", [])

            title = note.get("title", "(无标题)")
            desc = note.get("desc", "")[:200]
            user = note.get("user", {}).get("nickname", "?")
            interact = note.get("interactInfo", {})

            text = (
                f"『{title}』\n"
                f"作者: {user}\n"
                f"━━━━━━━━━━━━━━\n"
                f"{desc}\n"
                f"━━━━━━━━━━━━━━\n"
                f"♥ {interact.get('likedCount', '0')} | "
                f"📁 {interact.get('collectedCount', '0')} | "
                f"💬 {interact.get('commentCount', '0')}\n"
            )

            if comments:
                text += f"\n热门评论 ({len(comments)} 条):\n"
                for c in comments[:5]:
                    c_user = c.get("user", {}).get("nickname", "?")
                    c_content = c.get("content", "")[:50]
                    text += f"  {c_user}: {c_content}\n"

            yield event.plain_result(text)

        except XhsBridgeError as e:
            yield event.plain_result(f"获取详情失败: {e}")

    # ==================== 命令：点赞 ====================

    @register_command("xhs_like", alias={"xhs点赞"})
    async def cmd_like(self, event: AstrMessageEvent):
        """点赞笔记"""
        err = self._check_configured()
        if err:
            yield event.plain_result(err)
            return

        msg = event.get_message_str().strip()
        parts = msg.split()
        args = [p for p in parts if not p.startswith("/")]

        if len(args) < 2:
            yield event.plain_result("用法: /xhs_like <笔记ID> <xsec_token>")
            return

        feed_id, xsec_token = args[0], args[1]

        try:
            result = await self.bridge.like_feed(feed_id, xsec_token)
            yield event.plain_result(f"点赞结果: {result.get('message', '已执行')}")
        except XhsBridgeError as e:
            yield event.plain_result(f"点赞失败: {e}")

    # ==================== 命令：收藏 ====================

    @register_command("xhs_collect", alias={"xhs收藏"})
    async def cmd_collect(self, event: AstrMessageEvent):
        """收藏笔记"""
        err = self._check_configured()
        if err:
            yield event.plain_result(err)
            return

        msg = event.get_message_str().strip()
        parts = msg.split()
        args = [p for p in parts if not p.startswith("/")]

        if len(args) < 2:
            yield event.plain_result("用法: /xhs_collect <笔记ID> <xsec_token>")
            return

        feed_id, xsec_token = args[0], args[1]

        try:
            result = await self.bridge.favorite_feed(feed_id, xsec_token)
            yield event.plain_result(f"收藏结果: {result.get('message', '已执行')}")
        except XhsBridgeError as e:
            yield event.plain_result(f"收藏失败: {e}")

    # ==================== 命令：评论 ====================

    @register_command("xhs_comment", alias={"xhs评论"})
    async def cmd_comment(self, event: AstrMessageEvent):
        """评论笔记"""
        err = self._check_configured()
        if err:
            yield event.plain_result(err)
            return

        msg = event.get_message_str().strip()
        parts = msg.split()
        args = [p for p in parts if not p.startswith("/")]

        if len(args) < 3:
            yield event.plain_result("用法: /xhs_comment <笔记ID> <xsec_token> <评论内容>")
            return

        feed_id, xsec_token = args[0], args[1]
        content = " ".join(args[2:])

        try:
            result = await self.bridge.post_comment(feed_id, xsec_token, content)
            yield event.plain_result(f"评论结果: {result.get('message', '已发送')}")
        except XhsBridgeError as e:
            yield event.plain_result(f"评论失败: {e}")

    # ==================== 命令：历史 ====================

    @register_command("xhs_history", alias={"小红书历史", "xhs历史"})
    async def cmd_history(self, event: AstrMessageEvent):
        """查看浏览历史"""
        if not self.auto_browser:
            yield event.plain_result("自动浏览引擎未初始化")
            return

        records = self.auto_browser.get_recent_records(10)
        if not records:
            yield event.plain_result("还没有浏览记录")
            return

        lines = ["最近浏览的帖子:"]
        for r in records:
            t = time.strftime("%m-%d %H:%M", time.localtime(r.browse_time))
            star = "★" if r.interest_score > 0.7 else "☆" if r.interest_score > 0.5 else "·"
            actions = []
            if r.liked:
                actions.append("赞")
            if r.collected:
                actions.append("藏")
            action_str = f" [{','.join(actions)}]" if actions else ""
            lines.append(f"  {star} {r.title[:25]} ({t}){action_str}")
            lines.append(f"     by {r.author} | ♥{r.liked_count}")

        yield event.plain_result("\n".join(lines))

    # ==================== 命令：开关 ====================

    @register_command("xhs_toggle", alias={"小红书开关", "xhs开关"})
    async def cmd_toggle(self, event: AstrMessageEvent):
        """开关自动浏览"""
        err = self._check_configured()
        if err:
            yield event.plain_result(err)
            return

        self.auto_browse_enabled = not self.auto_browse_enabled

        if self.auto_browse_enabled:
            if not self._running:
                self._running = True
                self._browse_task = asyncio.create_task(self._auto_browse_loop())
            yield event.plain_result(
                f"自动浏览已开启\n"
                f"浏览间隔: {self.browse_interval_min}-{self.browse_interval_max} 分钟\n"
                f"兴趣关键词: {', '.join(self.interests)}"
            )
        else:
            self._running = False
            if self._browse_task:
                self._browse_task.cancel()
                self._browse_task = None
            yield event.plain_result("自动浏览已关闭")

    # ==================== 命令：推荐 Feed ====================

    @register_command("xhs_feed", alias={"xhs推荐", "小红书推荐"})
    async def cmd_feed(self, event: AstrMessageEvent):
        """获取小红书推荐 Feed"""
        err = self._check_configured()
        if err:
            yield event.plain_result(err)
            return

        yield event.plain_result("正在获取推荐内容...")

        try:
            result = await self.bridge.list_feeds()
            feeds = result.get("feeds", [])

            if not feeds:
                yield event.plain_result("推荐列表为空，可能需要先登录")
                return

            text = f"推荐了 {len(feeds)} 条笔记:\n{self._format_feeds(feeds)}"
            yield event.plain_result(text)

        except XhsBridgeError as e:
            if e.exit_code == 1:
                yield event.plain_result("未登录，请先 /xhs_login")
            else:
                yield event.plain_result(f"获取推荐失败: {e}")
