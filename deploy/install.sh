#!/bin/bash
# ============================================================
# 小红书浏览器一键部署脚本
# 在宝塔服务器上运行此脚本即可完成部署
# ============================================================

set -e

DEPLOY_DIR="/opt/xhs-deploy"
VNC_PASSWORD="${1:-xhs123456}"

echo "============================================"
echo "  小红书浏览器 - 一键部署"
echo "============================================"
echo ""

# 1. 创建目录
echo "[1/5] 创建部署目录..."
mkdir -p "$DEPLOY_DIR"
cd "$DEPLOY_DIR"

# 2. 克隆 xiaohongshu-skills
echo "[2/5] 下载 xiaohongshu-skills..."
if [ -d "xiaohongshu-skills" ]; then
    echo "  已存在，跳过（如需更新请手动 git pull）"
else
    git clone https://github.com/tanhan8023-ux/xiaohongshu.git xiaohongshu-skills
fi

# 3. 写入 docker-compose.yml
echo "[3/5] 生成 Docker 配置..."
cat > docker-compose.yml << 'COMPOSE_EOF'
version: "3.8"

services:
  xhs-chrome:
    image: kasmweb/chrome:1.16.1
    container_name: xhs-chrome
    restart: unless-stopped
    ports:
      - "6901:6901"
    environment:
      - VNC_PW=${VNC_PASSWORD:-xhs123456}
    shm_size: "2g"
    volumes:
      - ./xiaohongshu-skills/extension:/home/kasm-user/xhs-extension:ro
    networks:
      - xhs-net

  xhs-bridge:
    image: python:3.12-slim
    container_name: xhs-bridge
    restart: unless-stopped
    ports:
      - "9333:9333"
    volumes:
      - ./xiaohongshu-skills:/app/xiaohongshu-skills:ro
    command: >
      bash -c "
        pip install --no-cache-dir requests websockets &&
        cd /app/xiaohongshu-skills &&
        python scripts/bridge_server.py --port 9333
      "
    networks:
      - xhs-net

networks:
  xhs-net:
    driver: bridge
COMPOSE_EOF

# 写入环境变量
echo "VNC_PASSWORD=$VNC_PASSWORD" > .env

# 4. 启动容器
echo "[4/5] 启动 Docker 容器..."
docker compose up -d

echo ""
echo "[5/5] 等待服务启动..."
sleep 10

# 检查状态
echo ""
echo "============================================"
echo "  部署完成！"
echo "============================================"
echo ""
echo "远程桌面地址: https://你的服务器IP:6901"
echo "VNC 密码: $VNC_PASSWORD"
echo "Bridge 地址: ws://你的服务器IP:9333"
echo ""
echo "接下来请手动操作:"
echo "  1. 浏览器打开 https://服务器IP:6901"
echo "  2. 输入密码 $VNC_PASSWORD 进入远程桌面"
echo "  3. 在远程桌面的 Chrome 地址栏输入 chrome://extensions/"
echo "  4. 开启「开发者模式」"
echo "  5. 点击「加载已解压的扩展程序」"
echo "  6. 选择目录 /home/kasm-user/xhs-extension/"
echo "  7. 在 Chrome 中打开 xiaohongshu.com 扫码登录"
echo ""
echo "AstrBot 插件配置:"
echo "  xhs_skills_path = /opt/xhs-deploy/xiaohongshu-skills"
echo "  bridge_url = ws://xhs-bridge:9333"
echo "  （如果 AstrBot 不在同一 docker network，用 ws://宿主机IP:9333）"
echo ""
