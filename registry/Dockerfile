# Registry 定制镜像：根据 /data/registry-config.env 生成存储配置后启动
# 基座用 Distribution 3（必需）：R2 等「要求 multipart part 等长」的 S3 兼容存储
# 的 InvalidPart 问题仅在 v3 修复（distribution#4424），2.8.x 官方不 backport。
FROM registry:3.1.2

COPY entrypoint.sh /wib-entrypoint.sh
RUN chmod +x /wib-entrypoint.sh

# /data 由 compose 挂载（只读），用于读取平台下发的 registry-config.env
ENTRYPOINT ["/wib-entrypoint.sh"]
