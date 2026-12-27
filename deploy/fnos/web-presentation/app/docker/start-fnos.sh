#!/bin/sh
# 文件功能：读取飞牛安装配置、初始化管理员，并为桌面入口提供工作台跳转。
set -eu

# 应用文件由宿主应用账号维护。只从私有安装记录取得 UID/GID，禁止共享内容指定身份。
WP_FNOS_UID=$(stat -c %u /fnos/.wp-layout/current)
WP_FNOS_GID=$(stat -c %g /fnos/.wp-layout/current)
export WP_FNOS_UID WP_FNOS_GID
# 限制私有数据库、签名密钥和会话文件的默认权限。
umask 077

# 初始化、接管和日常 Backend 使用相同身份，保留宿主卸载时的目录清理权限。
as_package() {
    setpriv --reuid "$WP_FNOS_UID" --regid "$WP_FNOS_GID" --clear-groups -- "$@"
}

# 按 Backend 的真实身份只读诊断挂载。仓库暂时离线时仍可进入工作台排查。
diagnose_backup_mount() {
    if [ ! -d "$BACKUP_ROOT" ]; then
        echo '飞牛备份挂载中找不到登记仓库。请核对 /fnos-backups 是否指向安装卷的 @appshare/web-presentation/backups。' >&2
    elif ! as_package test -r "$BACKUP_ROOT/.wp-repository" || ! as_package test -w "$BACKUP_ROOT"; then
        echo '飞牛应用账号无权读取仓库标记或写入备份目录，请检查应用文件授权。' >&2
    elif [ "$(stat -c '%d:%i' "$BACKUP_ROOT")" != "$(cat "/fnos/.wp-layout/backups-$repository")" ]; then
        echo '飞牛备份目录身份与安装记录不符。请核对原挂载，勿新建或清空仓库。' >&2
    fi
}

# 只在首次安装时使用密码文件，保留 Lite 自带的数据库初始化和管理员创建逻辑。
initialize_admin() {
    password_file=/app/backend/data/.fnos-admin-password
    # 切换过数据版本的实例由 Lite 入口核对活动指针，不再对历史卷根播种。
    if [ -s /app/backend/data/.wp-active.json ]; then
        rm -f -- "$password_file"
        return
    fi
    if [ -e /app/backend/data/.wp-active.copy.json ] || [ -e /app/backend/data/.wp-ever-active ] || [ -e /app/backend/data/.wp-versions ]; then
        echo '活动指针缺失，停止启动以保护已有版本。' >&2
        exit 1
    fi
    db=/app/backend/data/web_presentation.db
    if [ -e "$password_file" ] || [ ! -s "$db" ]; then
        if [ ! -s "$password_file" ]; then
            printf '%s\n' '缺少首启管理员密码，请检查安装向导是否完成。' >&2
            exit 1
        fi
        export DATABASE_URL="sqlite+aiosqlite:///$db"
        as_package alembic upgrade head
        DEFAULT_ADMIN_PASSWORD="$(cat "$password_file")" as_package python -m app.scripts.seed_admin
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
# 只接收私有清单中的固定长度编号，绝不把共享文件内容当作脚本执行。
[ ! -e /fnos/.wp-layout/removing ] || exit 1
read -r instance repository < /fnos/.wp-layout/current
[ "$(cat /app/backend/data/.wp-instance)" = "$instance" ] || exit 1
export WP_FNOS_REPOSITORY="$repository"
export WP_FNOS_INSTANCE="$instance"
for id in "$instance" "$repository"; do
    printf '%s\n' "$id" | grep -Eq '^[a-f0-9]{32}$' || exit 1
done
export OBJECT_STORAGE_LOCAL_ROOT="/fnos-objects/$instance"
export WP_OBJECT_MARKER="$instance"
export BACKUP_ROOT="/fnos-backups/$repository"
if [ -L "$BACKUP_ROOT" ] || [ -L "$OBJECT_STORAGE_LOCAL_ROOT" ]; then
    printf '%s\n' '共享目录不能是软链接。' >&2
    exit 1
fi
diagnose_backup_mount
if [ -f /app/backend/data/.wp-takeover ]; then
    as_package python -m app.scripts.fnos_takeover
fi
initialize_admin
rm -f -- /app/backend/data/.wp-first-start
configure_desktop_redirect
# 还原网关及 Runtime 所需的默认权限。
umask 022
exec /app/docker/entrypoints/start_lite.sh
