#!/bin/sh
# 文件功能：读取飞牛安装配置、初始化管理员，并为桌面入口提供工作台跳转。
set -eu

# 只在首次安装时使用密码文件，保留 Lite 自带的数据库初始化和管理员创建逻辑。
initialize_admin() {
    password_file=/app/backend/data/.fnos-admin-password
    # 切换过数据版本的实例由 Lite 入口核对活动指针，不再对历史卷根播种。
    if [ -s /app/backend/data/.wp-active.json ]; then
        rm -f -- "$password_file"
        return
    fi
    db=/app/backend/data/web_presentation.db
    if [ -e "$password_file" ] || [ ! -s "$db" ]; then
        if [ ! -s "$password_file" ]; then
            printf '%s\n' '缺少首启管理员密码，请检查安装向导是否完成。' >&2
            exit 1
        fi
        export DATABASE_URL="sqlite+aiosqlite:///$db"
        alembic upgrade head
        DEFAULT_ADMIN_PASSWORD="$(cat "$password_file")" python -m app.scripts.seed_admin
        rm -f -- "$password_file"
        export PLATFORM_LITE_RUN_MIGRATIONS=false
    fi
}

# 统一网关仅提供跳转，工作台、预览和 API 继续通过各自的浏览器入口访问。
configure_desktop_redirect() {
    socket=/fnos-entry/workbench.sock
    if [ -S "$socket" ]; then
        rm -f -- "$socket"
    fi
    cat > /etc/nginx/conf.d/fnos-desktop.conf <<EOF
server {
    listen unix:$socket;
    server_name _;
    access_log off;
    add_header Cache-Control "no-store" always;
    return 302 "${BACKEND_PUBLIC_BASE_URL%/}/";
}
EOF
}

config=/fnos/web-presentation.env
if [ ! -s "$config" ]; then
    printf '%s\n' 'Web Presentation 的安装配置缺失。' >&2
    exit 1
fi
. /fnos-entry/docker/read-config.sh
read_fnos_config "$config"
# 静态说明随签名包提供，登录前可离线阅读。
install -m 0644 /fnos-entry/docker/fnos-privacy.html /usr/share/nginx/html/fnos-privacy.html
initialize_admin
configure_desktop_redirect
exec /app/docker/entrypoints/start_lite.sh
