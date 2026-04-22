"""
xiaohongshu-skills CLI 调用封装层

通过子进程调用 xiaohongshu-skills 的 cli.py，所有操作都通过 Bridge 模式
与用户真实浏览器通信。返回值统一为 Python dict（JSON 解析后）。
"""

import asyncio
import json
import logging
import os
import sys
from typing import Any

logger = logging.getLogger("xhs_bridge")


class XhsBridgeError(Exception):
    """CLI 调用异常"""

    def __init__(self, message: str, exit_code: int = 2):
        self.exit_code = exit_code
        super().__init__(message)


class XhsBridge:
    """xiaohongshu-skills CLI 封装，所有方法均为异步。"""

    def __init__(
        self,
        xhs_skills_path: str,
        bridge_url: str = "ws://localhost:9333",
        python_path: str = "",
    ):
        self.xhs_skills_path = xhs_skills_path
        self.bridge_url = bridge_url
        self.python_path = python_path or sys.executable
        self._cli_path = os.path.join(xhs_skills_path, "scripts", "cli.py")

        if not os.path.exists(self._cli_path):
            raise FileNotFoundError(
                f"找不到 cli.py: {self._cli_path}\n"
                f"请确认 xhs_skills_path 配置正确"
            )

    async def _run_cli(self, *args: str, timeout: float = 120.0) -> dict[str, Any]:
        """执行 CLI 命令并返回 JSON 结果。"""
        cmd = [
            self.python_path,
            self._cli_path,
            "--bridge-url", self.bridge_url,
            *args,
        ]

        logger.info("执行: %s", " ".join(cmd))

        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=self.xhs_skills_path,
                env={**os.environ, "PYTHONPATH": os.path.join(self.xhs_skills_path, "scripts")},
            )

            stdout, stderr = await asyncio.wait_for(
                proc.communicate(), timeout=timeout
            )
        except asyncio.TimeoutError:
            proc.kill()
            raise XhsBridgeError("CLI 执行超时", exit_code=2)

        stdout_text = stdout.decode("utf-8", errors="replace").strip()
        stderr_text = stderr.decode("utf-8", errors="replace").strip()

        if stderr_text:
            logger.debug("CLI stderr: %s", stderr_text[:500])

        if not stdout_text:
            if proc.returncode != 0:
                raise XhsBridgeError(
                    f"CLI 退出码 {proc.returncode}，无输出\nstderr: {stderr_text[:300]}",
                    exit_code=proc.returncode or 2,
                )
            return {"success": True}

        try:
            result = json.loads(stdout_text)
        except json.JSONDecodeError:
            raise XhsBridgeError(
                f"CLI 输出不是有效 JSON:\n{stdout_text[:500]}",
                exit_code=proc.returncode or 2,
            )

        if proc.returncode == 1:
            raise XhsBridgeError(
                result.get("hint", result.get("message", "未登录")),
                exit_code=1,
            )
        if proc.returncode == 2:
            raise XhsBridgeError(
                result.get("error", result.get("message", "执行失败")),
                exit_code=2,
            )

        return result

    # ==================== 登录相关 ====================

    async def check_login(self) -> dict:
        """检查登录状态。返回包含 logged_in 字段的 dict。"""
        return await self._run_cli("check-login")

    async def login(self) -> dict:
        """扫码登录（阻塞等待）。"""
        return await self._run_cli("login", timeout=180.0)

    async def get_qrcode(self) -> dict:
        """获取登录二维码（非阻塞）。"""
        return await self._run_cli("get-qrcode")

    async def wait_login(self, timeout: float = 120.0) -> dict:
        """等待扫码登录完成。"""
        return await self._run_cli(
            "wait-login", "--timeout", str(timeout),
            timeout=timeout + 30,
        )

    async def logout(self) -> dict:
        """退出登录。"""
        return await self._run_cli("delete-cookies")

    # ==================== 浏览相关 ====================

    async def list_feeds(self) -> dict:
        """获取首页推荐 Feed。"""
        return await self._run_cli("list-feeds")

    async def search_feeds(
        self,
        keyword: str,
        sort_by: str = "",
        note_type: str = "",
        publish_time: str = "",
    ) -> dict:
        """搜索笔记。"""
        args = ["search-feeds", "--keyword", keyword]
        if sort_by:
            args.extend(["--sort-by", sort_by])
        if note_type:
            args.extend(["--note-type", note_type])
        if publish_time:
            args.extend(["--publish-time", publish_time])
        return await self._run_cli(*args)

    async def get_feed_detail(
        self,
        feed_id: str,
        xsec_token: str,
        load_all_comments: bool = False,
    ) -> dict:
        """获取笔记详情。"""
        args = ["get-feed-detail", "--feed-id", feed_id, "--xsec-token", xsec_token]
        if load_all_comments:
            args.append("--load-all-comments")
        return await self._run_cli(*args)

    async def get_user_profile(self, user_id: str, xsec_token: str) -> dict:
        """获取用户主页。"""
        return await self._run_cli(
            "user-profile", "--user-id", user_id, "--xsec-token", xsec_token
        )

    # ==================== 互动相关 ====================

    async def like_feed(self, feed_id: str, xsec_token: str) -> dict:
        """点赞。"""
        return await self._run_cli(
            "like-feed", "--feed-id", feed_id, "--xsec-token", xsec_token
        )

    async def unlike_feed(self, feed_id: str, xsec_token: str) -> dict:
        """取消点赞。"""
        return await self._run_cli(
            "like-feed", "--feed-id", feed_id, "--xsec-token", xsec_token, "--unlike"
        )

    async def favorite_feed(self, feed_id: str, xsec_token: str) -> dict:
        """收藏。"""
        return await self._run_cli(
            "favorite-feed", "--feed-id", feed_id, "--xsec-token", xsec_token
        )

    async def unfavorite_feed(self, feed_id: str, xsec_token: str) -> dict:
        """取消收藏。"""
        return await self._run_cli(
            "favorite-feed", "--feed-id", feed_id, "--xsec-token", xsec_token, "--unfavorite"
        )

    async def post_comment(self, feed_id: str, xsec_token: str, content: str) -> dict:
        """发表评论。"""
        return await self._run_cli(
            "post-comment",
            "--feed-id", feed_id,
            "--xsec-token", xsec_token,
            "--content", content,
        )

    # ==================== 状态检查 ====================

    def is_configured(self) -> bool:
        """检查是否已配置 xiaohongshu-skills 路径。"""
        return bool(self.xhs_skills_path) and os.path.exists(self._cli_path)
