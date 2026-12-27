#!/bin/sh
# 文件功能：按向导字段读取飞牛配置，拒绝执行持久化目录中的 Shell 语句。

# 已通过格式检查的公开地址只按主机名比较，端口和大小写不能提供隔离。
fnos_hostname() {
    authority=${1#*://}
    printf '%s' "${authority%%[:/]*}" | tr 'A-Z' 'a-z'
}

# 只接收向导生成的配置，旧版允许缺少服务端口。检查全部字段后再导出。
read_fnos_config() {
    BACKEND_PUBLIC_BASE_URL=
    RUNTIME_PUBLIC_BASE_URL=
    PREVIEW_ORIGIN_ISOLATION_ENABLED=
    SESSION_SECURE=
    APP_TIMEZONE=
    CORS_ORIGINS=
    WP_FNOS_SERVICE_PORT=18080
    while IFS='=' read -r key value || [ -n "$key" ]; do
        case "$key" in
            BACKEND_PUBLIC_BASE_URL) BACKEND_PUBLIC_BASE_URL=$value ;;
            RUNTIME_PUBLIC_BASE_URL) RUNTIME_PUBLIC_BASE_URL=$value ;;
            PREVIEW_ORIGIN_ISOLATION_ENABLED) PREVIEW_ORIGIN_ISOLATION_ENABLED=$value ;;
            SESSION_SECURE) SESSION_SECURE=$value ;;
            APP_TIMEZONE) APP_TIMEZONE=$value ;;
            WP_FNOS_SERVICE_PORT) WP_FNOS_SERVICE_PORT=$value ;;
            CORS_ORIGINS) CORS_ORIGINS=$value ;;
            ''|'#'*) continue ;;
            *) printf '%s\n' '飞牛配置包含未知字段，请核对 web-presentation.env。' >&2; return 1 ;;
        esac
    done < "$1"

    # 业务地址会写入 Nginx 配置，禁止变量展开、路径、额外指令及控制字符。
    origin='https?://[a-zA-Z0-9.-]+(:[0-9]{1,5})?'
    if ! printf '%s\n' "$BACKEND_PUBLIC_BASE_URL" | grep -Eq "^$origin$" ||
       ! printf '%s\n' "$RUNTIME_PUBLIC_BASE_URL" | grep -Eq "^$origin/runtime$" ||
       ! printf '%s\n' "$APP_TIMEZONE" | grep -Eq '^[A-Za-z][A-Za-z0-9_+/-]*$' ||
       ! printf '%s\n' "$WP_FNOS_SERVICE_PORT" | grep -Eq '^[1-9][0-9]{0,4}$' ||
       [ "$WP_FNOS_SERVICE_PORT" -gt 65535 ] ||
       [ "$CORS_ORIGINS" != "'[\"$BACKEND_PUBLIC_BASE_URL\"]'" ]; then
        printf '%s\n' '飞牛地址、时区、端口或跨域配置无效。' >&2
        return 1
    fi
    # 无论预览方式如何，两个地址必须使用相同协议，HTTPS 必须开启安全会话。
    case "$BACKEND_PUBLIC_BASE_URL,$RUNTIME_PUBLIC_BASE_URL,$SESSION_SECURE" in
        https://*,https://*,true|http://*,http://*,false) ;;
        *) printf '%s\n' '飞牛访问协议或会话配置无效。' >&2; return 1 ;;
    esac
    case "$PREVIEW_ORIGIN_ISOLATION_ENABLED" in
        false)
            if [ "$RUNTIME_PUBLIC_BASE_URL" != "$BACKEND_PUBLIC_BASE_URL/runtime" ]; then
                printf '%s\n' '共用地址时预览必须使用工作台的 /runtime 路径。' >&2
                return 1
            fi ;;
        true)
            if [ "$(fnos_hostname "$BACKEND_PUBLIC_BASE_URL")" = "$(fnos_hostname "$RUNTIME_PUBLIC_BASE_URL")" ]; then
                printf '%s\n' '独立预览必须使用与工作台不同的主机名。' >&2
                return 1
            fi ;;
        *) printf '%s\n' '飞牛预览方式无效。' >&2; return 1 ;;
    esac
    CORS_ORIGINS="[\"$BACKEND_PUBLIC_BASE_URL\"]"
    export BACKEND_PUBLIC_BASE_URL RUNTIME_PUBLIC_BASE_URL PREVIEW_ORIGIN_ISOLATION_ENABLED
    export SESSION_SECURE APP_TIMEZONE WP_FNOS_SERVICE_PORT CORS_ORIGINS
}
