#!/usr/bin/env bash
# 文件功能：以仓库 Release 标签和 Lite 镜像摘要生成飞牛 FPK，支持本地调试与开发者证书签名。
set -euo pipefail

if [[ $# -lt 4 ]]; then
  echo "用法：$0 <vX.Y.Z> <sha256:摘要> <输出目录> --nosign | --key <私钥路径> --cert <证书路径>" >&2
  exit 2
fi

release_tag=$1
lite_digest=$2
output_dir=$3
shift 3

# fnpack 1.3.4 只接受数字版本段。采用正式版标签，保证 FPK 与镜像版本一一对应。
if [[ ! $release_tag =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
  echo "飞牛包版本须使用正式 Release 标签 vX.Y.Z。" >&2
  exit 2
fi
if [[ ! $lite_digest =~ ^sha256:[a-f0-9]{64}$ ]]; then
  echo "Lite 镜像摘要须使用 sha256: 加 64 位小写十六进制字符。" >&2
  exit 2
fi

package_name="web-presentation-${release_tag}"
if [[ $# -eq 1 && $1 == --nosign ]]; then
  package_name+="-test"
elif [[ $# -eq 4 && $1 == --key && $3 == --cert ]]; then
  # 打包器在临时目录中运行，先从调用方目录解析证书路径。
  key_path=$(realpath -e -- "$2")
  cert_path=$(realpath -e -- "$4")
  set -- --key "$key_path" --cert "$cert_path"
else
  echo "请传入 --nosign，或传入 --key <私钥路径> --cert <证书路径>。" >&2
  exit 2
fi

source_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/web-presentation" && pwd)
# 使用飞牛登记的包名生成桌面入口、默认安装路径，并定位 fnpack 产物。
app_name=$(sed -nE 's/^appname[[:space:]]*=[[:space:]]*([^[:space:]]+)[[:space:]]*$/\1/p' "$source_dir/manifest")
if [[ ! $app_name =~ ^[a-zA-Z0-9][a-zA-Z0-9._-]*$ ]]; then
  echo '飞牛模板的 manifest 必须包含一个有效的 appname。' >&2
  exit 2
fi
# 统一网关按点号替换为连字符后的包名匹配路径。桌面 ID 和磁盘目录仍用原包名。
gateway_prefix="/app/${app_name//./-}"

mkdir -p -- "$output_dir"
output_dir=$(cd -- "$output_dir" && pwd)
stage=$(mktemp -d)
trap 'rm -rf -- "$stage"' EXIT

cp -R -- "$source_dir" "$stage/web-presentation"
package_dir="$stage/web-presentation"
chmod 0755 "$package_dir"/cmd/*
sed -i -e "s/@APP_NAME@/$app_name/g" -e "s|@GATEWAY_PREFIX@|$gateway_prefix|g" \
  "$package_dir/manifest" "$package_dir/app/ui/config" "$package_dir/app/docker/docker-compose.yaml"
sed -i "s/@RELEASE_VERSION@/${release_tag#v}/g" "$package_dir/manifest"
sed -i -e "s/@RELEASE_TAG@/$release_tag/g" -e "s/@LITE_DIGEST@/$lite_digest/g" \
  "$package_dir/app/docker/docker-compose.yaml" "$package_dir/cmd/storage_checks"

# fnpack 把输出写到进程工作目录，从临时目录取得完整产物后再移到目标目录。
cd -- "$stage"
fnpack build --directory "$package_dir" "$@"
mv -- "$app_name.fpk" "$output_dir/$package_name.fpk"
printf '已生成 %s\n' "$output_dir/$package_name.fpk"
