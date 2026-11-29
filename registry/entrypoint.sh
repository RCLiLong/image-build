#!/bin/sh
# Wolfi Builder · Registry 配置生成入口
# 优先读取 /data/registry-config.env（平台界面「平台设置 → 存储后端」生成），
# 未提供时使用默认本地文件系统后端。
set -e

CONF=/etc/docker/registry/config.yml
ENV_FILE=/data/registry-config.env

# registry:3 基座不带 /etc/docker/registry 目录，2.8 带兼容
mkdir -p "$(dirname "$CONF")"

BACKEND="filesystem"
TRANSFER="relay"
S3_ENDPOINT=""
S3_REGION="us-east-1"
S3_BUCKET=""
S3_ACCESSKEY=""
S3_SECRETKEY=""
S3_PATHSTYLE="false"
S3_SECURE="true"
S3_PREFIX="/"

if [ -f "$ENV_FILE" ]; then
    # shellcheck disable=SC1090
    . "$ENV_FILE"
    echo "[entrypoint] loaded $ENV_FILE"
fi

cat > "$CONF" <<EOF
version: 0.1
log:
  fields:
    service: registry
storage:
  cache:
    blobdescriptor: inmemory
  delete:
    enabled: true
EOF

if [ "$BACKEND" = "s3" ]; then
    cat >> "$CONF" <<EOF
  s3:
    accesskey: $S3_ACCESSKEY
    secretkey: $S3_SECRETKEY
    region: $S3_REGION
    bucket: $S3_BUCKET
    secure: $S3_SECURE
    v4auth: true
    chunksize: 5242880
    forcepathstyle: $S3_PATHSTYLE
    rootdirectory: $S3_PREFIX
EOF
    if [ -n "$S3_ENDPOINT" ]; then
        echo "    regionendpoint: $S3_ENDPOINT" >> "$CONF"
    fi
else
    cat >> "$CONF" <<EOF
  filesystem:
    rootdirectory: /var/lib/registry
EOF
fi

cat >> "$CONF" <<EOF
http:
  addr: :5000
  relativeurls: true
  headers:
    X-Content-Type-Options: [nosniff]
health:
  storagedriver:
    enabled: true
    interval: 10s
    threshold: 3
EOF

# 直连模式：blob 下载（pull）重定向到对象存储签名 URL，不经 registry 容器
if [ "$BACKEND" = "s3" ] && [ "$TRANSFER" = "direct" ]; then
    SCHEME="https"
    [ "$S3_SECURE" = "false" ] && SCHEME="http"
    cat >> "$CONF" <<EOF
middleware:
  storage:
    - name: redirect
      options:
        scheme: $SCHEME
EOF
fi

echo "[entrypoint] registry starting: backend=$BACKEND transfer=${TRANSFER}"

exec /entrypoint.sh serve "$CONF"
