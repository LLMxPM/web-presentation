# 飞牛 fnOS 应用包

`web-presentation/` 是飞牛 Docker 应用包模板。清单的 `appname` 为开发者中心登记的 `com.llmxpm.web-presentation`，打包脚本据此生成桌面入口和默认安装路径。GitHub 正式 Release 标签是版本来源。以 `v1.2.3` 为例，FPK 清单的 `version` 是 `1.2.3`，容器使用阿里云杭州仓库的 `sqlite-lite-v1.2.3` 标签和该次构建的多架构镜像摘要。安装要求 fnOS `1.2.1200` 或以上，以便从向导读取服务端口。

## 生成测试包

在 Linux 安装 `fnpack` 1.3.4 或兼容版本，并加入 `PATH`。在仓库根目录运行，在 `release_tag` 中填入待测镜像对应的 GitHub Release 标签。[飞牛 fnpack 文档](https://developer.fnnas.com/docs/cli/fnpack/)

```sh
release_tag=v1.2.3
image="registry.cn-hangzhou.aliyuncs.com/llmxpm/web-presentation:sqlite-lite-${release_tag}"
digest=$(docker buildx imagetools inspect "$image" --format '{{.Manifest.Digest}}')
bash deploy/fnos/build-fpk.sh "$release_tag" "$digest" .tmp/fnos/dist --nosign
```

将 `.tmp/fnos/dist/web-presentation-v1.2.3-test.fpk` 上传到飞牛应用中心的「手动安装」。[飞牛部署指南](../../docs/deployment/lite/fnos.md)

需要在测试设备上重复验证生命周期时，可通过 SSH 使用设备自带的 [`appcenter-cli`](https://developer.fnnas.com/docs/cli/appcentercli/)。`install-fpk` 可用 `--env` 提供安装向导值，含测试密码的环境文件应留在测试设备的私有目录。向导样式和返回行为在应用中心界面验收。

## 验证桌面入口

打包脚本从 `manifest.appname` 派生[统一网关](https://developer.fnnas.com/docs/core-concepts/gateway-registration/)路径。仅在公开路径中将点号替换为连字符。x86 和 ARM 共用同一份 FPK，解包后应核对以下值。

| 位置 | 预期值 |
| --- | --- |
| `desktop_applaunchname` 和 `ui/config` 的入口 ID | `com.llmxpm.web-presentation.main` |
| `gatewayPrefix` 和桌面 `url` | `/app/com-llmxpm-web-presentation` |
| `gatewaySocket` | `workbench.sock` |
| 宿主机与容器中的同一个 Socket | `${TRIM_APPDEST}/workbench.sock` 挂载为 `/fnos-entry/workbench.sock` |

容器健康检查会通过 Socket 请求桌面路径，要求返回 `302`。在 NAS 上可用以下命令从挂载目录一侧复查响应。

```sh
curl -sS -D - -o /dev/null \
  --unix-socket /var/apps/com.llmxpm.web-presentation/target/workbench.sock \
  http://localhost/app/com-llmxpm-web-presentation
```

`Location` 应指向安装向导配置的工作台根地址。若 Socket 无法连接，检查容器日志和 `TRIM_APPDEST` 挂载。若 Socket 返回正确的 `302`，但桌面首个请求为 `404`，检查应用中心登记的前缀和桌面实际打开的路径。容器内探测无法验证 fnOS 注册结果，提交审核前应在两种架构上分别用管理员从桌面打开，确认工作台可登录。

## 验证素材和备份挂载

Compose 直接绑定安装卷的 `@appshare/web-presentation/objects` 和 `@appshare/web-presentation/backups`。卷根优先取 `TRIM_APPDEST_VOL`，缺失时从飞牛提供的绝对路径 `TRIM_PKGVAR` 上溯两级。请从应用中心执行安装或升级，避免脱离应用环境重新部署。两个绑定均禁止 Docker 自动创建宿主目录。安装和升级脚本核对实际授权目录与这两个目录的身份。

在 Docker 容器详情核对目标为 `/fnos-objects` 和 `/fnos-backups` 且可读写。升级后如果仍显示旧的 `/var/apps/.../share/` 路径，先确认应用中心已按新 Compose 重建容器。不要手动清空旧目录。检查启动日志中的备份目录、授权和身份提示，再从平台管理执行「重新检测」。分别验证空仓库首次备份及已有仓库升级后恢复点可读。

## 配置开发者证书

1. 申请并激活飞牛开发者账号。在仓库外的私有目录生成 RSA 私钥和证书签名请求。[飞牛开发者中心](https://developer.fnnas.com/console)

   ```sh
   umask 077
   openssl req -new -newkey rsa:2048 -nodes \
     -keyout developer.key -out developer.csr \
     -subj '/CN=fnOS Development/O=fnOS/OU=P1'
   ```

2. 在开发者中心的「开发者证书」上传 `developer.csr`，下载 `developer.crt`。保管对应的 `developer.key`，切勿提交到 Git。[应用签名文档](https://developer.fnnas.com/docs/quick-started/app-signing/)
3. 本地签名时，将上面的 `--nosign` 替换为 `--key /path/to/developer.key --cert /path/to/developer.crt`，产物为 `web-presentation-v1.2.3.fpk`。也可用 `fnpack cert import -key /path/to/developer.key -crt /path/to/developer.crt` 和 `fnpack cert status` 校验证书配置。
4. 私有仓库自动签名时，在 GitHub 仓库 `Settings → Environments → fnos-release` 添加两个 Environment Secrets。`FNOS_DEVELOPER_KEY` 保存 `developer.key` 全文，`FNOS_DEVELOPER_CERT` 保存 `developer.crt` 全文，均保留 PEM 首尾行和换行。[GitHub Environment 配置文档](https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments)

公开仓库跳过签名附件任务，请在本地按上文签名后直接提交开发者中心。仅私有仓库会将签名包附加到内部 Release。[飞牛测试指南](https://developer.fnnas.com/docs/quick-started/test-application/)将手动安装限定于本地验证。对外分发请使用应用中心。[飞牛应用上架文档](https://developer.fnnas.com/docs/quick-started/publish-application/)

## 数据与验证

- 私有路径由 TRIM_PKGVAR 提供，保留配置、实例清单和 data/。通过[飞牛资源声明](https://developer.fnnas.com/docs/core-concepts/resource/)创建 objects 与 backups，共享路径通过 TRIM_DATA_SHARE_PATHS 和应用 share 软链定位。容器从私有清单取得实例与仓库编号。首次启动按向导初始化管理员并删除一次性密码，保留数据重装沿用原密码。初始化、数据库迁移及 Backend 通过 setpriv 使用私有安装记录所属 UID/GID，避免容器创建仅 root 可清理的目录。
- 参照[应用文件和卸载说明](../../docs/deployment/lite/fnos.md)分别验证三档卸载、保留数据重装、重置后默认隔离及授权接管、密钥不符和重新启用计划。核对打包后的 `cmd/storage_checks` 与 Compose 指向同一镜像摘要，确认应用账号能查询 Docker 停机状态并运行只读验仓容器。实机检查应用账号 ACL、容器写入、重建后的版本绑定、共享目录中无关文件保留，以及权限不足时的失败提示。
- 从 v0.5.3 的标准私有目录升级时，`upgrade_init` 仅预检原配置。等新共享目录就绪，`upgrade_callback` 在停机状态通过一次性 Lite 容器运行随包的 `docker/upgrade_053.py`。容器断网、根文件系统和原数据只读，只写新实例目录。保留新包脚本和新镜像的配对关系，勿用旧镜像执行迁移。确认 `TRIM_OLD_APPVER`、`TRIM_APPDEST`、共享目录授权和创建时序。测试普通卷、已恢复版本、空仓库和多恢复点，核对升级前后数据、账号、计划和凭据，并验证中断重试、拒绝其他旧版及保留旧原件时的重置和彻底卸载。
- 覆盖升级时在向导中确认当前服务端口。早期测试包使用 `18080`。直连端口为 `80` 时，升级会从工作台、预览和 CORS 的 HTTP 地址中去除默认端口，保留端口映射、预览模式、账号和业务数据。
- 旧地址包含非标准 IPv4 时，升级会在写入前停止。先停服并备份 `web-presentation.env`，将报错项改为标准点分十进制 IPv4 或有效主机名。同步核对 `CORS_ORIGINS` 与工作台地址一致，启用隔离时确保预览主机名独立，然后重新升级。
- 包名为 `web-presentation` 的早期测试包属于另一个应用。切换到正式包名前，先停止旧应用并备份其私有目录，避免容器名称和监听端口冲突。
- 启动后在 Docker 管理器检查 `web-presentation-fnos` 的健康状态，并核对容器网络仅接入 Docker 内置 `bridge`、未新增 `web-presentation_default` 自定义网络。分别用直连和 HTTPS 验收独立与共用地址的桌面跳转、登录、上传素材、打开预览、保存截图和下载构建 ZIP。共用时检查预览地址为工作台地址加 `/runtime`，独立时检查仅改端口无法通过安装校验。两种 HTTPS 配置均须验证登录 Cookie 带 `Secure` 和 AI 流式输出。升级和卸载演练使用测试数据。
- 卸载验收同时检查应用中心和 Docker 管理器。如果应用及容器已移除，Compose 文件已消失，而 Docker 管理器仍标记 `web-presentation` 为孤立项目，可在 Docker 管理器单独移除该孤立记录，并保留数据卷和目录。

## 上架前复核

按[飞牛上架指南](https://developer.fnnas.com/docs/quick-started/publish-application/)和[应用上架协议及审核规则附件](https://developer.fnnas.com/app-publishing/)检查最终签名包。以下是本项目的复核方法。

每次发布前按实际改动更新 [Manifest](./web-presentation/manifest) 中的 `changelog`。包内声明两个应用共享目录，私有数据独立保存，不申请其他用户目录。容器的 Backend、Runtime 和 Renderer 只监听回环地址，Docker 标准输出日志按每份 10 MiB、最多 3 份轮转，业务数据和备份另行管理。

容器仅解析向导生成的配置字段。曾手动扩展 `web-presentation.env` 的实例，升级前应备份并核对[允许的字段和格式](./web-presentation/app/docker/read-config.sh)。不支持额外 Shell 命令。安装和升级后应在未登录时访问工作台的 `/fnos-privacy.html`，确认能看到随包提供的说明。

- 分别全新安装和覆盖升级，核对桌面入口、登录、预览、数据保留和卸载行为。在 NAS 上执行 `docker port web-presentation-fnos`，默认仅应有 `80/tcp -> 0.0.0.0:18080`，自定义端口按实际值核对。用 `ss -lnt6` 排查同端口的 IPv6 监听，再从可达 NAS 的双栈设备确认 IPv4 可用、直连 NAS IPv6 的该端口失败。升级后若仍有旧映射，检查容器是否已按新模板重建。
- 仅发布工作台 HTTP 端口。Compose 必须显式指定 IPv4 地址，省略地址可能同时发布 IPv6。检查未登录访问、跨账号隔离及私有素材权限。
- 核对用户协议、隐私政策和第三方服务说明。说明模型请求可能发送的内容、服务商及费用，验证模型未配置、不可用和首次拉取镜像失败时的提示。
- 核对签名、平台、系统版本、素材授权、真实截图和更新说明。审核说明写明端口用途、验证步骤、外部依赖及本次整改内容。
