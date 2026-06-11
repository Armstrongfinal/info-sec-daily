#!/usr/bin/env bash
# ============================================================
# 每日信息安全意识提示 - 一键部署脚本
# 用法：bash run.sh [--install|--once|--schedule|--test-crop IMG]
# ============================================================
set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

VENV_DIR="$SCRIPT_DIR/venv"
PYTHON_CMD="${VENV_DIR}/bin/python"

# 颜色输出
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

info()  { echo -e "${GREEN}[INFO]${NC} $1"; }
warn()  { echo -e "${YELLOW}[WARN]${NC} $1"; }
error() { echo -e "${RED}[ERROR]${NC} $1"; }

# ---------- 安装依赖 ----------
install() {
    info "创建 Python 虚拟环境..."
    python3 -m venv "$VENV_DIR"
    info "激活虚拟环境并安装依赖..."
    "$VENV_DIR/bin/pip" install --upgrade pip
    "$VENV_DIR/bin/pip" install -r requirements.txt
    info "✓ 依赖安装完成"

    # 检查配置文件
    if [ ! -f config/settings.json ]; then
        if [ -f config/settings.example.json ]; then
            cp config/settings.example.json config/settings.json
            warn "已创建 config/settings.json 模板，请手动填入钉钉 Webhook 和微信参数"
        else
            error "缺少 config/settings.json，请参考 AUTO_PROMPT.md 创建"
        fi
    else
        info "配置文件已存在：config/settings.json"
    fi

    info "部署完成！"
    echo ""
    echo "后续步骤："
    echo "  1. 编辑 config/settings.json，填入钉钉 Webhook URL 和加签密钥"
    echo "  2. 使用 wechatDownload 获取微信参数（_biz/uin/key），填入配置"
    echo "  3. 测试：bash run.sh --once"
    echo "  4. 定时：bash run.sh --schedule"
}

# ---------- 执行一次 ----------
run_once() {
    info "执行一次任务..."
    "$PYTHON_CMD" -m src.main "$@"
}

# ---------- 定时模式 ----------
run_schedule() {
    info "启动定时任务（每天按计划执行，Ctrl+C 停止）..."
    "$PYTHON_CMD" -m src.main --schedule
}

# ---------- 测试裁剪 ----------
test_crop() {
    local img="$1"
    if [ -z "$img" ]; then
        error "请指定图片路径：bash run.sh --test-crop /path/to/image.png"
        exit 1
    fi
    info "测试图片裁剪：$img"
    "$PYTHON_CMD" -m src.main --test-crop "$img"
}

# ---------- 主入口 ----------
case "${1:-}" in
    --install)
        install
        ;;
    --once|--force)
        run_once "$@"
        ;;
    --schedule)
        run_schedule
        ;;
    --test-crop)
        test_crop "$2"
        ;;
    *)
        echo "用法：bash run.sh [选项]"
        echo ""
        echo "选项："
        echo "  --install           安装虚拟环境和依赖（首次使用）"
        echo "  --once              立即执行一次任务"
        echo "  --force             强制执行（忽略今日去重检查）"
        echo "  --schedule          启动定时任务（每天定时执行）"
        echo "  --test-crop IMG     测试本地图片裁剪效果"
        echo ""
        echo "示例："
        echo "  bash run.sh --install       # 首次部署"
        echo "  bash run.sh --once          # 测试运行"
        echo "  bash run.sh --schedule      # 启动定时任务"
        ;;
esac
